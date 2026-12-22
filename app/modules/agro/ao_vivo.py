"""One transient preview per controller. Shared only within one Gunicorn instance."""

import io
import json
import os
import secrets
import struct
from contextlib import contextmanager
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, monotonic_ns, sleep
from typing import NamedTuple
from uuid import UUID

from flask import Response, abort, current_app, request
from PIL import Image


MAX_BYTES = 128 * 1024
FRAME_TTL = 4
SESSION_TTL = 12
MAX_FRAMES_PER_SECOND = 12
MAX_SEQUENCED_FRAMES_PER_SECOND = 16
MAX_VIDEO_BYTES = 192 * 1024
MAX_VIDEO_BATCHES = 8
VIDEO_TTL = 1.5
_RECORD = struct.Struct("!BQI")  # key flag, presentation time (us), access unit length
_BATCH = struct.Struct("!II")    # upload sequence, byte length
# Deadlines for any viewer and for JPEG-only viewers, then metadata and pixels.
# An ordinary refresh updates only these two timestamps under the worker lock.
_VIEWER = struct.Struct("!dd")


class VideoBatch(NamedTuple):
    seq: int
    received: float
    key: bool
    data: bytes


def _sequence(raw, minimum=1):
    if not (raw and len(raw) <= 10 and raw.isascii() and raw.isdecimal()
            and minimum <= int(raw) <= 2_147_483_647):
        abort(400, "Sequência inválida.")
    return int(raw)


def read_action():
    try:
        session = str(UUID(request.headers.get("X-Live-Session", "")))
    except ValueError:
        abort(409, "Sessão inválida.")
    action = request.headers.get("X-Live-Action")
    if action not in {"open", "ping", "frame", "video", "stop"}:
        abort(400, "Ação inválida.")
    sequence = None
    if action == "video":
        if request.headers.get("X-Live-Version") != "2":
            abort(400, "Versão inválida.")
        sequence = _sequence(request.headers.get("X-Live-Seq"))
        if request.mimetype != "application/octet-stream":
            abort(415)
    elif action == "frame" and "X-Live-Seq" in request.headers:
        sequence = _sequence(request.headers["X-Live-Seq"])
    limit = {"frame": MAX_BYTES, "video": MAX_VIDEO_BYTES}.get(action, 0)
    if (request.content_length or 0) > limit:
        abort(413)
    if action == "frame" and request.mimetype != "image/jpeg":
        abort(415)
    body = request.stream.read(limit + 1)
    if len(body) > limit:
        abort(413)
    return session, action, body, sequence


def _check_video(body):
    """Validate the envelope without decoding or copying AVC access units."""
    offset = count = 0
    previous = -1
    key = False
    while offset < len(body):
        if count == 10 or len(body) - offset < _RECORD.size:
            abort(400, "Lote de vídeo inválido.")
        flag, pts, size = _RECORD.unpack_from(body, offset)
        offset += _RECORD.size
        end = offset + size
        # WebCodecs consumes integer microseconds via JavaScript Number.
        if flag > 1 or not previous < pts <= 2**53 - 1 or end > len(body):
            abort(400, "Registro de vídeo inválido.")
        if body.startswith(b"\x00\x00\x00\x01", offset, end):
            nal = offset + 4
        elif body.startswith(b"\x00\x00\x01", offset, end):
            nal = offset + 3
        else:
            abort(400, "Vídeo sem prefixo Annex B.")
        if nal >= end or body[nal] & 0x80 or not 1 <= (body[nal] & 31) <= 23:
            abort(400, "Unidade de vídeo inválida.")
        key = key or flag == 1
        offset, previous = end, pts
        count += 1
    if not count:
        abort(400, "Lote de vídeo vazio.")
    return key


def _check_jpeg(body, max_side):
    # Only inspect the JPEG header. No full decode, scaling or encoding per frame.
    if not body.endswith(b"\xff\xd9"):
        abort(400, "Quadro inválido.")
    try:
        with Image.open(io.BytesIO(body), formats=["JPEG"]) as image:
            if max(image.size) > max_side:
                abort(413)
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(400, "Quadro inválido.")


def preview():
    return current_app.extensions["agro_live"]


class LivePreview:
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory else None
        self.memory = {}
        self.lock = Lock()
        self.cleaning = False

    @contextmanager
    def _locked(self):
        # No database calls, network reads or image decoding inside this section.
        with self.lock:
            if not self.directory:
                yield
                return
            import fcntl

            fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                os.close(fd)

    def _load(self, device, *, skip_pixels=False, known=None):
        if not self.directory:
            return self.memory.get(device, {}).copy()
        path = self.directory / device
        try:
            with path.open("rb") as source:
                viewer, jpeg_until = _VIEWER.unpack(source.read(_VIEWER.size))
                state = json.loads(source.readline())
                if viewer:
                    state["viewer"] = viewer
                if jpeg_until:
                    state["jpeg_until"] = jpeg_until
                length = state.pop("length")
                # Do not copy pixels about to be replaced or already in the browser.
                if length and not skip_pixels and not (known and known.contains(state["tag"])):
                    jpeg = source.read()
                    if len(jpeg) != length:
                        raise ValueError
                    state["jpeg"] = jpeg
                if "batches" in state:
                    batches = []
                    for seq, received, key, size in state["batches"]:
                        data = source.read(size)
                        if len(data) != size:
                            raise ValueError
                        batches.append(VideoBatch(seq, received, key, data))
                    state["batches"] = batches
                return state
        except FileNotFoundError:
            return {}
        except (ValueError, KeyError, struct.error):
            # A worker may have been terminated mid-write. Never serve a partial frame.
            path.unlink(missing_ok=True)
            return {}

    def _save(self, device, state, *, renew_only=False):
        if self.directory:
            path = self.directory / device
            if not state:
                path.unlink(missing_ok=True)
                return
            viewer = _VIEWER.pack(state.pop("viewer", 0.0), state.pop("jpeg_until", 0.0))
            if renew_only:
                with path.open("r+b") as target:
                    target.write(viewer)
                return
            jpeg = state.pop("jpeg", b"")
            metadata = dict(state, length=len(jpeg))
            batches = state.get("batches", ())
            if batches:
                metadata["batches"] = [[b.seq, b.received, b.key, len(b.data)] for b in batches]
            header = json.dumps(metadata).encode("ascii")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as target:
                target.write(viewer + header + b"\n")
                target.write(jpeg)
                for batch in batches:
                    target.write(batch.data)
        elif state:
            self.memory[device] = state
            # In dev without a scheduler, discard frames even if no request follows.
            if not self.cleaning:
                self.cleaning = True
                Thread(target=self._clean_local, name="agro-preview", daemon=True).start()
        else:
            self.memory.pop(device, None)

    @staticmethod
    def _drop_video(state):
        for key in ("stream", "batches", "video_floor"):
            state.pop(key, None)

    @staticmethod
    def _drop_jpeg(state):
        for key in ("at", "jpeg", "tag", "interval"):
            state.pop(key, None)

    @staticmethod
    def _expire(state, now):
        if state.get("viewer", 0) <= now:
            state.pop("viewer", None)
        if state.get("jpeg_until", 0) <= now:
            state.pop("jpeg_until", None)
        if "pilot" in state and state["until"] <= now:
            state.setdefault("closed", {})[state.pop("pilot")] = now + 60
            del state["until"]
            state.pop("sequence", None)
        if "pilot" not in state or "viewer" not in state or state.get("at", 0) + FRAME_TTL <= now:
            LivePreview._drop_jpeg(state)
        batches = state.get("batches")
        if batches:
            if "pilot" not in state or "viewer" not in state or batches[-1].received + VIDEO_TTL <= now:
                LivePreview._drop_video(state)
            else:
                # A retry of an expired batch must not reinsert its bytes.
                for batch in batches:
                    if batch.received + VIDEO_TTL <= now:
                        state["video_floor"] = max(state["video_floor"], batch.seq)
                state["batches"] = [batch for batch in batches if batch.received + VIDEO_TTL > now]
        if "rates" in state and now - state["rates"][-1] >= 1:
            del state["rates"]
        closed = {sid: end for sid, end in state.get("closed", {}).items() if end > now}
        if closed:
            state["closed"] = closed
        else:
            state.pop("closed", None)

    def _clean_local(self):
        while True:
            sleep(0.5)
            self.sweep()
            with self.lock:
                if not self.memory:
                    self.cleaning = False
                    return

    def sweep(self):
        with self._locked():
            devices = os.listdir(self.directory) if self.directory else list(self.memory)
            now = monotonic()
            for device in devices:
                state = self._load(device, skip_pixels=True)
                old = state.copy()
                self._expire(state, now)
                # A valid frame will be replaced or expired within four seconds.
                # Do not rewrite its pixels just to trim old rate timestamps.
                if state != old and "tag" not in state:
                    self._save(device, state)

    def clear(self, device):
        with self._locked():
            self._save(str(UUID(device)), {})

    def publish(self, device, session, action, body, sequence=None):
        """Return the common format for all active viewers, or None."""
        device = str(UUID(device))
        with self._locked():
            state = self._load(device, skip_pixels=action == "frame")
            now = monotonic()
            self._expire(state, now)
            if action == "open" and state.get("pilot") is None and session not in state.get("closed", {}):
                state["pilot"] = session
            if state.get("pilot") != session:
                abort(409, "Sessão indisponível.")
            demand = None
            if "viewer" in state:
                demand = "jpeg" if "jpeg_until" in state else "avc"

            # A late JPEG cannot replace a more recent picture or a video.
            # A late video batch may fill a gap only in its current series.
            highest = state.get("sequence", 0)
            if action == "frame" and highest and (sequence is None or sequence <= highest):
                return demand
            late = action == "video" and sequence <= highest
            if late and ("batches" not in state or sequence <= state["video_floor"]
                         or any(batch.seq == sequence for batch in state["batches"])):
                return demand
            if action == "stop":
                state["until"] = now
                self._expire(state, now)
            elif not late:
                state["until"] = now + SESSION_TTL

            if action in {"frame", "video"}:
                recent = [at for at in state.get("rates", []) if now - at < 1]
                limit = MAX_SEQUENCED_FRAMES_PER_SECOND if sequence is not None else MAX_FRAMES_PER_SECOND
                if len(recent) >= limit:
                    abort(429)
                state["rates"] = recent + [now]
                if sequence is not None:
                    state["sequence"] = max(sequence, highest)
                if action == "video":
                    key = _check_video(body)
                    if demand == "avc":
                        self._drop_jpeg(state)
                        if "stream" not in state:
                            state.update(stream=secrets.token_hex(12), batches=[], video_floor=highest)
                        floor = max(state["video_floor"], state["sequence"] - MAX_VIDEO_BATCHES)
                        state["video_floor"] = floor
                        batches = [b for b in state["batches"] if b.seq > floor]
                        batches.append(VideoBatch(sequence, now, key, body))
                        state["batches"] = sorted(batches, key=lambda b: b.seq)
                else:
                    _check_jpeg(body, 1280 if sequence is not None else 800)
                    self._drop_video(state)
                    if demand:
                        delta = now - state.get("at", now)
                        if 0 < delta <= 1:
                            state["interval"] = max(1, round(delta * 1000))
                        else:
                            state.pop("interval", None)
                        state.update(at=now, jpeg=body, tag=secrets.token_hex(12))
            self._save(device, state)
            return demand

    @staticmethod
    def _video_response(response, batches, stream, after):
        now = monotonic()
        current = [b for b in batches if b.received + VIDEO_TTL > now]
        if not current or current[-1].seq != batches[-1].seq:
            return response
        response.headers["X-Live-Stream"] = stream
        response.headers["X-Frame-Age-Ms"] = str(int((now - current[-1].received) * 1000))
        if after and request.headers.get("X-Live-Stream") == stream:
            selected = [b for b in current if b.seq > after]
        else:
            # A new decoder must start at an independently decodable access unit.
            first = next((i for i in reversed(range(len(current))) if current[i].key), len(current))
            selected = current[first:]
        if selected:
            # At most 8 * (192 KiB + 8). Preserve the producer's record bytes.
            response.status_code = 200
            response.mimetype = "application/octet-stream"
            response.set_data(b"".join(part for b in selected for part in (_BATCH.pack(b.seq, len(b.data)), b.data)))
        return response

    def watch(self, device):
        device = str(UUID(device))
        known = request.if_none_match
        wants_avc = request.headers.get("X-Live-Video") == "avc"
        after = _sequence(request.headers.get("X-Live-After", "0"), minimum=0) if wants_avc else 0
        with self._locked():
            state = self._load(device, known=known)
            # The host monotonic clock orders snapshots across workers, even
            # when the browser receives their HTTP responses in reverse order.
            revision = monotonic_ns()
            now = monotonic()
            previous = state.get("batches")
            self._expire(state, now)
            state["viewer"] = now + FRAME_TTL
            # One upload serves every browser. An AVC-capable viewer can also
            # render JPEG, so its polls must never cancel a peer's JPEG lease.
            if not wants_avc:
                state["jpeg_until"] = state["viewer"]
                self._drop_video(state)
            tag, at, jpeg = state.get("tag"), state.get("at"), state.get("jpeg")
            stream, batches = state.get("stream"), state.get("batches")
            renew_only = bool(tag) or (bool(batches) and previous == batches)
            self._save(device, state, renew_only=renew_only)
        response = Response(status=204)
        response.headers["X-Live-Revision"] = str(revision)
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if batches:
            return self._video_response(response, batches, stream, after)
        if tag:
            age = int((monotonic() - at) * 1000)
            if age < FRAME_TTL * 1000:
                response.set_etag(tag)
                response.headers["X-Frame-Age-Ms"] = str(age)
                if "interval" in state:
                    response.headers["X-Frame-Interval-Ms"] = str(state["interval"])
                if not known.contains(tag):
                    response.status_code = 200
                    response.mimetype = "image/jpeg"
                    response.set_data(jpeg)
        return response
