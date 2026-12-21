(() => {
  'use strict';
  const BATCH_BYTES = 192 * 1024;
  const MAX_BATCHES = 8;
  const FRAMES_PER_BATCH = 10;
  const BASELINE = 'avc1.42E01F';

  // Each big-endian batch contains complete Annex B access units in PTS order.
  function unpack(buffer) {
    const view = new DataView(buffer);
    const batches = [];
    let pos = 0;
    while (pos < view.byteLength) {
      const seq = view.getUint32(pos);
      const length = view.getUint32(pos + 4);
      pos += 8;
      const end = pos + length;
      if (!seq || !length || length > BATCH_BYTES || end > view.byteLength
          || batches.length >= MAX_BATCHES) throw new RangeError('Lote inválido');
      const frames = [];
      while (pos < end) {
        const key = view.getUint8(pos);
        const timestamp = Number(view.getBigUint64(pos + 1));
        const size = view.getUint32(pos + 9);
        pos += 13;
        if (key > 1 || !Number.isSafeInteger(timestamp) || !size || pos + size > end
            || frames.length >= FRAMES_PER_BATCH) throw new RangeError('Quadro inválido');
        frames.push({ type: key ? 'key' : 'delta', timestamp, data: new Uint8Array(buffer, pos, size) });
        pos += size;
      }
      batches.push({ seq, frames });
    }
    if (!batches.length) throw new RangeError('Resposta vazia');
    return batches;
  }

  function codecFromSps(bytes) {
    for (let i = 0; i + 6 < bytes.length; i++) {
      if (!bytes[i] && !bytes[i + 1] && bytes[i + 2] === 1 && (bytes[i + 3] & 31) === 7) {
        return 'avc1.' + [...bytes.subarray(i + 4, i + 7)].map(b => b.toString(16).padStart(2, '0')).join('');
      }
    }
    return BASELINE;
  }

  class AgroLiveVideo {
    static async supported() {
      try {
        if (!window.isSecureContext || typeof VideoDecoder !== 'function'
            || typeof EncodedVideoChunk !== 'function') return false;
        return (await VideoDecoder.isConfigSupported({ codec: BASELINE, optimizeForLatency: true })).supported;
      } catch {
        return false;
      }
    }

    constructor(stream, paint, fallback) {
      this.stream = stream;
      this.paint = paint;
      this.fallback = fallback;
      this.after = null;
      this.newest = 0;
      this.pending = new Map();
      this.encoded = [];
      this.ready = [];
      this.nextPaint = 0;
      this.reset();
    }

    reset() {
      cancelAnimationFrame(this.tick);
      this.tick = null;
      clearTimeout(this.watchdog);
      this.watchdog = null;
      if (this.decoder && this.decoder.state !== 'closed') this.decoder.close();
      this.decoder = null;
      this.offset = null;
      this.preroll = null;
      this.lastPts = null;
      this.encoded.length = 0;
      for (const frame of this.ready) frame.close();
      this.ready.length = 0;
    }

    close() {
      this.closed = true;
      clearTimeout(this.gap);
      this.pending.clear();
      this.reset();
    }

    push(buffer) {
      const previous = this.newest;
      for (const batch of unpack(buffer)) {
        if (batch.seq <= this.after || this.pending.has(batch.seq)) continue;
        this.newest = Math.max(this.newest, batch.seq);
        // Do not retain an entire multi-batch response for a single missing reference.
        for (const frame of batch.frames) frame.data = frame.data.slice();
        this.pending.set(batch.seq, batch.frames);
      }
      if (this.pending.size > MAX_BATCHES) {
        const keep = [...this.pending.keys()].sort((a, b) => b - a).slice(0, MAX_BATCHES);
        for (const seq of this.pending.keys()) if (!keep.includes(seq)) this.pending.delete(seq);
        this.resync = true;
      }
      this.consume();
      return this.newest > previous;
    }

    consume() {
      if (this.closed) return;
      // If no IDR was available when the gap timer fired, the decoder still
      // holds its references. A late batch can now complete that same chain.
      if (this.resync && this.lastPts !== null && this.pending.has(this.after + 1)) {
        this.resync = false;
      }
      if (this.after === null || this.resync) {
        // Never continue a reference chain across a gap. Start at the newest IDR.
        const keys = [...this.pending.keys()].filter(seq => this.pending.get(seq).some(f => f.type === 'key'));
        if (!keys.length) return;
        this.reset();
        const start = Math.max(...keys);
        this.after = start - 1;
        this.resync = false;
        for (const seq of this.pending.keys()) if (seq < start) this.pending.delete(seq);
      }
      const previous = this.after;
      while (this.pending.has(this.after + 1)) {
        const frames = this.pending.get(++this.after);
        this.pending.delete(this.after);
        for (const frame of frames) {
          const pts = frame.timestamp;
          if (this.lastPts !== null && (pts <= this.lastPts || pts - this.lastPts > 500000
              || this.encoded.length >= MAX_BATCHES * FRAMES_PER_BATCH)) this.reset();
          if (this.lastPts === null && frame.type !== 'key') continue;
          this.encoded.push(frame);
          this.lastPts = pts;
        }
      }
      if (previous !== this.after) {
        clearTimeout(this.gap);
        this.gap = null;
        if (this.lastPts !== null) {
          // Buffer compressed data and decode only just ahead of display. A
          // long first batch is fast-forwarded without holding a second of pixels.
          const deadline = performance.now() + 330;
          const offset = deadline - this.lastPts / 1000;
          if (this.offset === null) {
            const first = this.encoded[0].timestamp;
            this.preroll = { pts: this.lastPts - first <= 500000 ? first : this.lastPts - 330000, deadline };
          }
          if (this.offset === null || (!this.preroll && Math.abs(offset - this.offset) > 400)) {
            this.offset = offset;
          }
          this.schedule();
        }
      }
      if (this.pending.size && !this.gap) {
        this.gap = setTimeout(() => {
          this.gap = null;
          this.resync = true;
          this.consume();
        }, 260);
      }
    }

    startDecoder(frame) {
      const decoder = new VideoDecoder({
        output: image => {
          if (this.closed || decoder !== this.decoder) return image.close();
          clearTimeout(this.watchdog);
          this.watchdog = null;
          if (this.preroll && image.timestamp < this.preroll.pts) return image.close();
          if (this.ready.length >= 8) this.ready.shift().close();
          this.ready.push(image);
          this.schedule();
        },
        error: () => { if (decoder === this.decoder) this.fallback(); },
      });
      this.decoder = decoder;
      decoder.configure({ codec: codecFromSps(frame.data), optimizeForLatency: true });
    }

    schedule() {
      if (this.tick !== null || this.closed || document.hidden) return;
      this.tick = requestAnimationFrame(() => {
        this.tick = null;
        if (this.closed || document.hidden) return;
        try {
          this.present();
        } catch {
          this.fallback();
        }
      });
    }

    present() {
      const now = performance.now();
      let pts = this.preroll ? this.preroll.pts : (now - this.offset) * 1000;
      while (this.encoded.length && this.encoded[0].timestamp <= pts + 90000) {
        if (!this.decoder) this.startDecoder(this.encoded[0]);
        if (this.decoder.decodeQueueSize >= 6) break;
        if (!this.watchdog) this.watchdog = setTimeout(this.fallback, 2000);
        this.decoder.decode(new EncodedVideoChunk(this.encoded.shift()));
      }
      // Start the decoder immediately, but anchor playback only after it has
      // produced a few frames. A cold decoder must not consume the jitter buffer.
      if (this.preroll) {
        const buffered = this.ready.length >= 3 && this.lastPts - pts >= 200000;
        if (!this.ready.length || (now < this.preroll.deadline && (!buffered || now < this.offset + pts / 1000))) {
          if (this.encoded.length || this.ready.length) this.schedule();
          return;
        }
        pts = this.ready[0].timestamp;
        this.offset = now - pts / 1000;
        this.preroll = null;
      }
      // Allow a delayed display refresh to catch up without skipping adjacent
      // 16 ms frames. Drop only when the player has fallen visibly behind.
      while (this.ready.length > 1 && this.ready[0].timestamp < pts - 45000) this.ready.shift().close();
      // Vsync callbacks can run a few ms early. Avoid waiting a full extra
      // refresh for a frame that is already due at the next display scan.
      if (this.ready.length && this.ready[0].timestamp <= pts + 4000 && now >= this.nextPaint - 1) {
        const frame = this.ready.shift();
        try {
          if (pts - frame.timestamp < 250000) {
            // Use the source PTS at up to 60 fps. Carry the fractional
            // interval to tolerate small variations in display refresh times.
            this.nextPaint = Math.max(now - 10, this.nextPaint) + 1000 / 60;
            this.paint(frame);
          }
        } finally {
          frame.close();
        }
      }
      if (this.encoded.length || this.ready.length) this.schedule();
    }
  }

  window.AgroLiveVideo = AgroLiveVideo;
})();
