package br.com.ijadrones.larvascan;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Surface;

import java.io.Closeable;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;

/** Hardware only. The caller detaches the surface before closing this encoder. */
final class AvcEncoder implements Closeable {
    interface Sink {
        /** Called on the drain thread. Return false instead of waiting for upload capacity. */
        boolean send(byte[] batch);
        void failed();
    }

    private static final String MIME="video/avc";
    private static final int MAX=192*1024;
    private final AtomicBoolean closed=new AtomicBoolean(),sync=new AtomicBoolean();
    private final Sink sink;
    private final MediaCodec codec;
    private final Surface input;
    private final int rate;

    AvcEncoder(int width,int height,Sink sink) throws Exception {
        this(width,height,sink,false);
    }

    AvcEncoder(int width,int height,Sink sink,boolean prefer60) throws Exception {
        if(Build.VERSION.SDK_INT<29) throw new UnsupportedOperationException("AVC hardware requires API 29");
        this.sink=sink;
        MediaCodec encoder=null;
        Surface surface=null;
        int selected=0;
        try {
            MediaCodecInfo[] candidates=new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos();
            // Try slower rates even if the driver advertises a mode but rejects configure/start.
            search: for(int fps:rates(prefer60)) {
                for(MediaCodecInfo candidate:candidates) {
                    if(!candidate.isEncoder() || candidate.isAlias() || !candidate.isHardwareAccelerated()
                            || candidate.isSoftwareOnly()) continue;
                    try {
                        MediaCodecInfo.CodecCapabilities caps=candidate.getCapabilitiesForType(MIME);
                        MediaFormat format=format(width,height,fps);
                        if(!caps.getVideoCapabilities().areSizeAndRateSupported(width,height,fps)
                                || !caps.getEncoderCapabilities().isBitrateModeSupported(
                                MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR)
                                || (fps>30 && !caps.isFormatSupported(format))) continue;
                        encoder=MediaCodec.createByCodecName(candidate.getName());
                        encoder.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);
                        surface=encoder.createInputSurface();
                        encoder.start();
                        selected=fps;
                        break search;
                    } catch(IOException | RuntimeException unsupported) {
                        release(encoder,surface);
                        encoder=null;
                        surface=null;
                    }
                }
            }
            if(encoder==null) throw new IOException("No supported AVC encoder");
            codec=encoder;
            input=surface;
            rate=selected;
            new Thread(this::drain,"Agro-AVC").start();
        } catch(Exception | Error error) {
            release(encoder,surface);
            throw error;
        }
    }

    static int[] rates(boolean prefer60) {
        return prefer60?new int[]{60,36,30}:new int[]{36,30};
    }

    static MediaFormat format(int width,int height,int fps) {
        MediaFormat format=MediaFormat.createVideoFormat(MIME,width,height);
        format.setInteger(MediaFormat.KEY_COLOR_FORMAT,MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        int bitRate=(Math.max(width,height)>960?80000:60000)*fps;
        format.setInteger(MediaFormat.KEY_BIT_RATE,Math.min(4800000,bitRate));
        format.setInteger(MediaFormat.KEY_BITRATE_MODE,MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR);
        format.setInteger(MediaFormat.KEY_PROFILE,MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline);
        format.setInteger(MediaFormat.KEY_LEVEL,fps>30?MediaCodecInfo.CodecProfileLevel.AVCLevel32:
                MediaCodecInfo.CodecProfileLevel.AVCLevel31);
        format.setInteger(MediaFormat.KEY_MAX_B_FRAMES,0);
        format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1);
        format.setInteger(MediaFormat.KEY_FRAME_RATE,fps);
        format.setFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER,fps);
        return format;
    }

    Surface surface() {return input;}
    int fps() {return rate;}
    void keyframe() {sync.set(true);}
    @Override public void close() {closed.set(true);}

    private static void release(MediaCodec encoder,Surface surface) {
        if(encoder!=null) {
            try {encoder.stop();} catch(RuntimeException ignored) {}
            try {encoder.release();} catch(RuntimeException ignored) {}
        }
        if(surface!=null) try {surface.release();} catch(RuntimeException ignored) {}
    }

    private void drain() {
        try {
            Packets packets=new Packets(sink,this::keyframe,rate);
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            long start=SystemClock.elapsedRealtime();
            while(!closed.get()) {
                if(sync.getAndSet(false)) {
                    packets.reset();
                    Bundle options=new Bundle();
                    options.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME,0);
                    codec.setParameters(options);
                }
                long now=SystemClock.elapsedRealtime();
                int index=codec.dequeueOutputBuffer(info,packets.waitMs(now)*1000L);
                now=SystemClock.elapsedRealtime();
                if(index>=0) {
                    try {
                        if((info.flags&(MediaCodec.BUFFER_FLAG_END_OF_STREAM|MediaCodec.BUFFER_FLAG_PARTIAL_FRAME))!=0)
                            throw new IllegalStateException("Incomplete AVC output");
                        if(info.size>0 && info.size<=MAX) {
                            ByteBuffer buffer=codec.getOutputBuffer(index);
                            buffer.limit(info.offset+info.size).position(info.offset);
                            buffer.get(packets.source,0,info.size);
                        }
                    } finally {
                        codec.releaseOutputBuffer(index,false);
                    }
                    if(closed.get() || sync.get()) continue;
                    if(info.size>0) packets.accept(info.size,info.presentationTimeUs,now);
                } else if(index==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat output=codec.getOutputFormat();
                    if(output.containsKey("csd-0")) packets.configuration(output.getByteBuffer("csd-0"));
                    if(output.containsKey("csd-1")) packets.configuration(output.getByteBuffer("csd-1"));
                }
                if(!closed.get() && !sync.get()) packets.tick(now);
                if(!packets.started && now-start>4000) throw new IllegalStateException("No AVC keyframe");
            }
        } catch(RuntimeException | OutOfMemoryError ignored) {
            if(closed.compareAndSet(false,true)) sink.failed();
        } finally {
            release(codec,input);
        }
    }

    /** One reusable access unit and one batch. No video is queued while waiting for an IDR. */
    static final class Packets {
        private static final int INTERVAL_MS=160,HEADER=13;
        // Fit one 60-frame GOP into seven uploads. A fixed eight would split the last batch at the IDR.
        private static final int[] COUNTS_60={9,8,9,8,9,8,9},COUNTS_36={6},COUNTS_30={5};
        final byte[] source=new byte[MAX];
        private final ByteBuffer frame=ByteBuffer.allocate(MAX),batch=ByteBuffer.allocate(MAX);
        private final Sink sink;
        private final Runnable request;
        private final int[] counts;
        private byte[] sps,pps;
        private int count,group,lengthSize=4;
        private long deadline,lastPts;
        private boolean idr,vcl,waiting=true,started;

        Packets(Sink sink,Runnable request) {
            this(sink,request,30);
        }

        Packets(Sink sink,Runnable request,int fps) {
            this.sink=sink;
            this.request=request;
            counts=fps==60?COUNTS_60:fps==36?COUNTS_36:COUNTS_30;
        }

        void configuration(ByteBuffer config) {
            if(config==null || !config.hasRemaining()) return;
            int size=config.remaining();
            config.duplicate().get(source,0,size);
            accept(size,0,0);
        }

        void reset() {
            batch.clear();
            count=0;
            waiting=true;
        }

        private void lost() {
            reset();
            request.run();
        }

        long waitMs(long now) {return count==0?80:Math.max(0,Math.min(80,deadline-now));}
        void tick(long now) {if(count!=0 && now>=deadline) flush();}

        private boolean flush() {
            byte[] bytes=Arrays.copyOf(batch.array(),batch.position());
            batch.clear();
            count=0;
            group=(group+1)%counts.length;
            if(sink.send(bytes)) return true;
            lost();
            return false;
        }

        private void oversized() {
            if(count==0 || flush()) lost();
        }

        void accept(int size,long pts,long now) {
            if(size<=0) return;
            if(size>MAX-HEADER) {oversized();return;}
            frame.clear();
            idr=vcl=false;
            try {
                parse(size);
            } catch(java.nio.BufferOverflowException overflow) {
                oversized();
                return;
            }
            if(!vcl) return;
            if(!idr && waiting) return;
            if(idr && (sps==null || pps==null)) {lost();return;}
            int bytes=frame.position()+(idr?sps.length+pps.length+8:0);
            // Keep a valid reference chain when just the combined batch is too large.
            if(count!=0 && (idr || bytes+HEADER>batch.remaining()) && !flush()) return;
            if(bytes+HEADER>MAX) {lost();return;}
            if(idr) {
                group=0;
                waiting=false;
            }
            if(count==0) deadline=now+INTERVAL_MS;
            lastPts=Math.max(lastPts+1,pts);
            batch.put((byte)(idr?1:0)).putLong(lastPts).putInt(bytes);
            if(idr) {
                batch.putInt(1).put(sps).putInt(1).put(pps);
                started=true;
            }
            batch.put(frame.array(),0,frame.position());
            if(++count>=counts[group] || now>=deadline) flush();
        }

        // Normalize three/four-byte Annex B start codes, length-prefixed AVC and avcC.
        private void parse(int end) {
            if(end>=7 && source[0]==1 && (source[4]&252)==252 && (source[5]&224)==224) {
                lengthSize=1+(source[4]&3);
                int pos=6;
                for(int group=0;group<2;group++) {
                    int n=group==0?source[5]&31:source[pos++]&255;
                    for(int i=0;i<n;i++) {
                        int bytes=length(pos,2);
                        pos+=2;
                        if(bytes<=0 || bytes>end-pos) throw new IllegalArgumentException();
                        nal(pos,pos+bytes);
                        pos+=bytes;
                    }
                }
                return;
            }
            if(lengthPrefixed(end)) {
                for(int pos=0;pos<end;) {
                    int bytes=length(pos,lengthSize);
                    pos+=lengthSize;
                    nal(pos,pos+bytes);
                    pos+=bytes;
                }
                return;
            }
            int start=0;
            for(int i=2;i<end;i++) {
                if(source[i]!=1 || source[i-1]!=0 || source[i-2]!=0) continue;
                int stop=i-2;
                while(stop>start && source[stop-1]==0) stop--;
                if(stop>start) nal(start,stop);
                start=i+1;
                i+=2;
            }
            if(start<end) nal(start,end);
        }

        private int length(int pos,int width) {
            int n=0;
            for(int i=0;i<width;i++) n=(n<<8)|(source[pos+i]&255);
            return n;
        }

        private boolean lengthPrefixed(int end) {
            for(int pos=0;pos<end;) {
                if(end-pos<=lengthSize) return false;
                int n=length(pos,lengthSize);
                pos+=lengthSize;
                if(n<=0 || n>end-pos) return false;
                pos+=n;
            }
            return true;
        }

        private void nal(int start,int end) {
            int kind=source[start]&31;
            if(kind==7) {
                if(end-start<4 || source[start+1]!=66) throw new IllegalArgumentException("Not baseline AVC");
                sps=Arrays.copyOfRange(source,start,end);
            } else if(kind==8) {
                pps=Arrays.copyOfRange(source,start,end);
            } else {
                if(kind==5) idr=true;
                if(kind==5 || kind==1) vcl=true;
                frame.putInt(1).put(source,start,end-start);
            }
        }
    }
}
