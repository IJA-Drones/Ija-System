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
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;

/** Hardware only. The caller detaches the surface before closing this encoder. */
final class AvcEncoder implements Closeable {
    interface Sink {
        /** Called on the drain thread. Return false instead of waiting for upload capacity. */
        boolean send(byte[] batch);
        default void frame() {}
        void failed();
        default void failed(String reason) {failed();}
    }

    static final int MIN_API=21;
    private static final String MIME="video/avc";
    private static final int MAX=192*1024;
    private final AtomicBoolean closed=new AtomicBoolean(),sync=new AtomicBoolean();
    private final Sink sink;
    private final MediaCodec codec;
    private final Surface input;
    private final int rate;
    private final String name;
    private final boolean pace;

    // Only these fixed labels may reach the UI. Driver exceptions can contain
    // implementation details and arbitrary parameters of the session.
    private static final class Failure extends IllegalStateException {
        Failure(String message) {super(message);}
    }

    static String reason(Throwable error) {
        if(error instanceof Failure) return error.getMessage();
        if(error instanceof OutOfMemoryError) return "pouca memória";
        if(error instanceof LinkageError) return "API de vídeo";
        return "falha no codificador";
    }

    AvcEncoder(int width,int height,Sink sink) throws Exception {
        this(width,height,sink,false);
    }

    AvcEncoder(int width,int height,Sink sink,boolean prefer60) throws Exception {
        this(width,height,sink,prefer60,false);
    }

    AvcEncoder(int width,int height,Sink sink,boolean prefer60,boolean reduced) throws Exception {
        if(Build.VERSION.SDK_INT<MIN_API) throw new Failure("Android incompatível");
        this.sink=sink;
        MediaCodec encoder=null;
        Surface surface=null;
        int selected=0;
        String device=null,stage="sem H.264 físico";
        boolean pacing=false;
        try {
            MediaCodecInfo[] candidates=new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos();
            search: for(int fps:rates(prefer60 && !reduced)) {
                for(MediaCodecInfo candidate:candidates) {
                    try {
                        if(!eligible(candidate)) continue;
                        // Only 60 fps needs an advertised performance guarantee.
                        // Several OEMs underreport their ordinary AVC surface modes.
                        if(fps>30 && !candidate.getCapabilitiesForType(MIME).getVideoCapabilities()
                                .areSizeAndRateSupported(width,height,fps)) continue;
                    } catch(RuntimeException badMetadata) {continue;}
                    for(MediaFormat format:formats(width,height,fps,reduced)) {
                        try {
                            device=candidate.getName();
                            stage="abrir codificador";
                            encoder=MediaCodec.createByCodecName(device);
                            stage="configurar H.264";
                            encoder.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);
                            stage="entrada de vídeo";
                            surface=encoder.createInputSurface();
                            if(surface==null || !surface.isValid()) throw new IllegalStateException();
                            stage="iniciar H.264";
                            encoder.start();
                            selected=fps;
                            pacing=!format.containsKey(MediaFormat.KEY_MAX_FPS_TO_ENCODER);
                            break search;
                        } catch(IOException | RuntimeException unsupported) {
                            release(encoder,surface);
                            encoder=null;
                            surface=null;
                        }
                    }
                }
            }
            if(encoder==null) throw new Failure(stage);
            codec=encoder;
            input=surface;
            rate=selected;
            pace=pacing;
            name=safeName(device);
            new Thread(this::drain,"Agro-AVC").start();
        } catch(Exception | Error error) {
            release(encoder,surface);
            throw error;
        }
    }

    static String safeName(String raw) {
        return raw!=null && raw.matches("[a-zA-Z0-9_.-]{1,64}")?raw:"AVC";
    }

    private static boolean eligible(MediaCodecInfo info) {
        if(!info.isEncoder()) return false;
        boolean avc=false;
        for(String type:info.getSupportedTypes()) if(MIME.equalsIgnoreCase(type)) avc=true;
        if(!avc) return false;
        // On older releases there are no hardware/software classification APIs.
        // Never select an unrecognized encoder by MIME or use a software fallback.
        boolean modern=Build.VERSION.SDK_INT>=29;
        return hardware(info.getName(),modern && info.isHardwareAccelerated(),modern && info.isSoftwareOnly());
    }

    static boolean hardware(String name,boolean accelerated,boolean software) {
        if(name==null || software) return false;
        String id=name.toLowerCase(Locale.ROOT);
        if(id.startsWith("omx.google.") || id.startsWith("c2.android.") || id.startsWith("c2.google.")
                || id.contains(".sw.") || id.contains(".sw_") || id.contains(".software.")) return false;
        if(accelerated) return true;
        // Some vendor registries omit the acceleration flag. Match component
        // names exactly, so e.g. Qualcomm's software AVC component is excluded.
        switch(id) {
            case "omx.qcom.video.encoder.avc":
            case "c2.qti.avc.encoder":
            case "omx.exynos.avc.encoder":
            case "omx.mtk.video.encoder.avc":
            case "omx.rk.video_encoder.avc":
            case "omx.hisi.video.encoder.avc":
                return true;
            default:return false;
        }
    }

    static int[] rates(boolean prefer60) {
        return prefer60?new int[]{60,30}:new int[]{30};
    }

    static MediaFormat[] formats(int width,int height,int fps,boolean reduced) {
        // Try bounded-rate Baseline first, then allow the device default
        // profile/rate control. The final attempt uses only required keys.
        boolean limiter=Build.VERSION.SDK_INT>=29;
        MediaFormat[] choices=new MediaFormat[limiter?3:2];
        for(int i=0;i<choices.length;i++) {
            MediaFormat f=MediaFormat.createVideoFormat(MIME,width,height);
            f.setInteger(MediaFormat.KEY_COLOR_FORMAT,MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
            boolean hd=Math.max(width,height)>960;
            int bitrate=reduced?(hd?1600000:1200000):(hd?80000:60000)*fps;
            f.setInteger(MediaFormat.KEY_BIT_RATE,Math.min(4800000,bitrate));
            f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1);
            f.setInteger(MediaFormat.KEY_FRAME_RATE,fps);
            if(i==0) {
                f.setInteger(MediaFormat.KEY_BITRATE_MODE,MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR);
                f.setInteger(MediaFormat.KEY_PROFILE,MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline);
            }
            if(limiter && i<2) f.setFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER,fps);
            choices[i]=f;
        }
        return choices;
    }

    Surface surface() {return input;}
    int fps() {return rate;}
    String name() {return name;}
    boolean needsPacing() {return pace;}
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
                    try {codec.setParameters(options);}
                    catch(IllegalArgumentException ignored) { /* Wait for the next periodic IDR. */ }
                }
                long now=SystemClock.elapsedRealtime();
                int index=codec.dequeueOutputBuffer(info,packets.waitMs(now)*1000L);
                now=SystemClock.elapsedRealtime();
                if(index>=0) {
                    try {
                        if((info.flags&(MediaCodec.BUFFER_FLAG_END_OF_STREAM|MediaCodec.BUFFER_FLAG_PARTIAL_FRAME))!=0)
                            throw new Failure("quadro incompleto");
                        if(info.size>0 && info.size<=MAX) {
                            ByteBuffer buffer=codec.getOutputBuffer(index);
                            buffer.limit(info.offset+info.size).position(info.offset);
                            buffer.get(packets.source,0,info.size);
                        }
                    } finally {
                        codec.releaseOutputBuffer(index,false);
                    }
                    if(closed.get() || sync.get()) continue;
                    if(info.size>0) {
                        if((info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0) sink.frame();
                        packets.accept(info.size,info.presentationTimeUs,now);
                    }
                } else if(index==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat output=codec.getOutputFormat();
                    if(output.containsKey("csd-0")) packets.configuration(output.getByteBuffer("csd-0"));
                    if(output.containsKey("csd-1")) packets.configuration(output.getByteBuffer("csd-1"));
                }
                if(!closed.get() && !sync.get()) packets.tick(now);
                if(!packets.started && now-start>4000) throw new Failure("sem quadro-chave");
            }
        } catch(RuntimeException | LinkageError | OutOfMemoryError error) {
            if(closed.compareAndSet(false,true)) sink.failed(reason(error));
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
        private long deadline,lastPts=-1;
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
            if(size>MAX-HEADER) throw new Failure("configuração inválida");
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
            // WebCodecs receives presentation order. Never disguise B-frame
            // reordering or a broken driver clock by inventing timestamps.
            if(pts<=lastPts || pts>9007199254740991L) throw new Failure("tempo dos quadros");
            lastPts=pts;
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
                    if(pos>=end) throw new Failure("cabeçalho AVC");
                    int n=group==0?source[5]&31:source[pos++]&255;
                    for(int i=0;i<n;i++) {
                        if(pos+2>end) throw new Failure("cabeçalho AVC");
                        int bytes=length(pos,2);
                        pos+=2;
                        if(bytes<=0 || bytes>end-pos) throw new Failure("cabeçalho AVC");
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

        // Non-IDR slices begin with unsigned Exp-Golomb values first_mb_in_slice
        // and slice_type. Only inspect these short prefixes, never the pixels.
        private int sliceType(int start,int end) {
            int bit=start*8,limit=end*8;
            for(int i=0;i<2;i++) {
                int zeros=0;
                while(bit<limit && (source[bit/8]&(128>>(bit&7)))==0) {
                    bit++;
                    if(++zeros>15) throw new Failure("fatia AVC");
                }
                if(++bit+zeros>limit) throw new Failure("fatia AVC");
                if(i==0) {bit+=zeros;continue;}
                int code=1;
                while(zeros-->0) {
                    code=code*2+((source[bit/8]>>(7-(bit&7)))&1);
                    bit++;
                }
                if(code>10) throw new Failure("fatia AVC");
                return code-1;
            }
            throw new Failure("fatia AVC");
        }

        private void nal(int start,int end) {
            int kind=source[start]&31;
            if(kind==7) {
                if(end-start<4) throw new Failure("cabeçalho AVC");
                int profile=source[start+1]&255;
                if(profile!=66 && profile!=77 && profile!=100) throw new Failure("perfil AVC");
                sps=Arrays.copyOfRange(source,start,end);
            } else if(kind==8) {
                pps=Arrays.copyOfRange(source,start,end);
            } else {
                // Main and High are valid low-latency AVC profiles when the
                // encoder did not insert B slices. The browser only needs IP.
                if(kind==1 && sps!=null && sps[1]!=66 && sliceType(start+1,end)%5==1)
                    throw new Failure("quadros B");
                if(kind==5) idr=true;
                if(kind==5 || kind==1) vcl=true;
                frame.putInt(1).put(source,start,end-start);
            }
        }
    }
}
