package br.com.ijadrones.larvascan;

import android.hardware.display.VirtualDisplay;
import android.os.Build;
import android.os.Handler;
import android.os.SystemClock;
import android.view.Surface;
import java.io.Closeable;

/** Switch the original MediaProjection between the JPEG reader and a hardware
 * encoder. Run on the ImageReader's worker. No additional capture permission. */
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
    private volatile long lastBatch;
    private volatile int generation;
    private boolean closed,prefer60;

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
        if(Build.VERSION.SDK_INT>=29) worker.post(check);
    }

    private void update() {
        if(closed) return;
        if(encoder!=null) {
            if(!live.wantsVideo() || !LiveService.cameraRequested) detach(false);
            else if(live.congested() || SystemClock.elapsedRealtime()-lastBatch>4000) failed();
        } else if(LiveService.cameraRequested && live.beginVideo()) {
            try {
                int id=++generation;
                lastBatch=SystemClock.elapsedRealtime();
                encoder=new AvcEncoder(width,height,new AvcEncoder.Sink() {
                    public boolean send(byte[] batch) {
                        if(id!=generation || !LiveService.cameraRequested || !live.offerVideo(batch)) return false;
                        lastBatch=SystemClock.elapsedRealtime();
                        return true;
                    }
                    public void failed() {
                        worker.post(()->{if(!closed && generation==id) VideoSession.this.failed();});
                    }
                },prefer60);
                Surface target=encoder.surface();
                if(samples!=null) {
                    mirror=new VideoMirror(width,height,target,worker,samples);
                    target=mirror.surface();
                }
                if(live.wantsVideo() && LiveService.cameraRequested) display.setSurface(target);
                else detach(false);
            } catch(Exception | LinkageError | OutOfMemoryError unsupported) {
                detach(true);
            }
        }
        if(!closed) worker.postDelayed(check,250);
    }

    void failed() {
        if(closed || encoder==null) return;
        boolean retrySlower=encoder.fps()==60;
        prefer60=false;
        detach(!retrySlower);
    }

    private void detach(boolean failed) {
        generation++;
        live.endVideo(failed);
        if(encoder!=null) {
            try {display.setSurface(reader);} catch(RuntimeException ignored) { /* Projection already closed. */ }
            if(mirror!=null) mirror.close();
            mirror=null;
            encoder.close();
            encoder=null;
        }
        if(failed) closed=true;
    }

    @Override public void close() {
        closed=true;
        worker.removeCallbacks(check);
        detach(false);
    }
}
