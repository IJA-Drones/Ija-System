package br.com.ijadrones.larvascan;

import android.hardware.display.VirtualDisplay;
import android.os.Handler;
import android.os.SystemClock;
import android.view.Surface;
import java.io.Closeable;

/** One projection, one encoder and one bounded retry timer on the capture worker. */
final class VideoSession implements Closeable {
    private final Handler worker;
    private final VirtualDisplay display;
    private final Surface reader;
    private final AgroLive live;
    private final int width,height;
    private final VideoMirror.Samples samples;
    private final Runnable check=this::update;
    private AvcEncoder encoder;
    private VideoMirror mirror;
    private volatile DirectSamples direct;
    private boolean tryDirect;
    private volatile long lastBatch;
    private volatile int generation;
    private boolean closed,prefer60,reduced,backedOff,requestedSync;
    private int failedAttempts;
    private long started;

    VideoSession(Handler worker,VirtualDisplay display,Surface reader,AgroLive live,
                 int width,int height,boolean prefer60,VideoMirror.Samples samples) {
        this.worker=worker;
        this.display=display;
        this.reader=reader;
        this.live=live;
        this.width=width;
        this.height=height;
        this.samples=samples;
        this.prefer60=prefer60 && samples==null;
        worker.post(check);
    }

    private void update() {
        if(closed) return;
        if(encoder==null) {
            if(LiveService.cameraRequested && live.beginVideo()) attach();
        } else if(!live.wantsVideo() || !LiveService.cameraRequested) {
            detach(null,0);
        } else if(live.reduced() && !reduced) {
            // Reduce the bitrate once. Avoid cycling between presets as the device cools.
            backedOff=true;
            detach(null,0);
        } else if(live.congested()) {
            failed("rede lenta");
        } else {
            long now=SystemClock.elapsedRealtime();
            long quiet=now-lastBatch;
            if(quiet<2000) {
                requestedSync=false;
                if(now-started>15000) failedAttempts=0;
            } else if(!requestedSync) {
                // Static screens need no repeated frames. Ask for a clean
                // reference when the screen next changes.
                encoder.keyframe();
                requestedSync=true;
            } else if(quiet>8000) failed("sem quadros");
        }
        if(!closed) worker.postDelayed(check,250);
    }

    private void attach() {
        int id=++generation;
        lastBatch=started=SystemClock.elapsedRealtime();
        requestedSync=false;
        reduced=backedOff || live.reduced();
        String stage=null;
        try {
            encoder=new AvcEncoder(width,height,new AvcEncoder.Sink() {
                public void frame() {
                    DirectSamples active=direct;
                    if(active!=null && id==generation) active.onFrame();
                }
                public boolean send(byte[] batch) {
                    if(id!=generation || !LiveService.cameraRequested || !live.offerVideo(batch)) return false;
                    lastBatch=SystemClock.elapsedRealtime();
                    return true;
                }
                public void failed() {failed("codificador");}
                public void failed(String reason) {postFailure(id,reason);}
            },prefer60,reduced);
            Surface target=encoder.surface();
            // A direct recording surface needs the hardware rate limiter (API 29+).
            // On a GPU failure sample only on new frames, keeping analysis enabled.
            if(samples!=null && tryDirect && !encoder.needsPacing()) {
                direct=new DirectSamples(worker,target,samples,()->postFailure(id,"cópia da tela"));
            } else if(samples!=null || encoder.needsPacing()) {
                stage="GPU";
                mirror=new VideoMirror(width,height,target,worker,samples,encoder.fps(),
                        reason->postFailure(id,reason));
                target=mirror.surface();
            }
            if(!live.wantsVideo() || !LiveService.cameraRequested) {detach(null,0);return;}
            stage="captura Android";
            display.setSurface(target);
            String route=direct!=null?" · cópia direta":mirror!=null?" · GPU":"";
            live.configured(encoder.name()+route,width,height,encoder.fps(),reduced);
        } catch(Exception | LinkageError | OutOfMemoryError unsupported) {
            if("GPU".equals(stage)) stage=VideoMirror.reason(unsupported);
            failed(stage==null?AvcEncoder.reason(unsupported):stage);
        }
    }

    private void postFailure(int id,String reason) {
        worker.post(()->{if(!closed && generation==id) failed(reason);});
    }

    static long recoveryDelay(int attempts) {
        return attempts<=1?1500:attempts==2?5000:attempts==3?15000:60000;
    }

    private void failed(String reason) {
        if(samples!=null && encoder!=null && !encoder.needsPacing()) {
            if(direct!=null) tryDirect=false;
            else if(reason.startsWith("GPU") || "captura Android".equals(reason)
                    || "sem quadros".equals(reason)) tryDirect=true;
        }
        prefer60=false;
        backedOff=true;
        detach(reason,recoveryDelay(++failedAttempts));
    }

    private void detach(String reason,long cooldown) {
        generation++;
        live.pauseVideo(reason,cooldown);
        if(encoder!=null) {
            if(direct!=null) direct.close();
            direct=null;
            try {display.setSurface(reader);} catch(RuntimeException ignored) { /* Projection already closed. */ }
            if(mirror!=null) mirror.close();
            mirror=null;
            encoder.close();
            encoder=null;
        }
    }

    @Override public void close() {
        closed=true;
        worker.removeCallbacks(check);
        detach(null,0);
    }
}
