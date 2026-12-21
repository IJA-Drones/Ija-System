package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.os.Handler;
import android.view.PixelCopy;
import android.view.Surface;

import java.io.Closeable;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/** Alternate path for a controller that cannot share its recording surface via EGL. */
final class DirectSamples implements Closeable, Runnable {
    private final Handler worker;
    private final Surface screen;
    private final VideoMirror.Samples samples;
    private final Runnable failure;
    private final Runnable timeout=this::failed;
    private volatile boolean pending,closed;
    private Bitmap small;
    private ByteBuffer pixels;

    DirectSamples(Handler worker,Surface screen,VideoMirror.Samples samples,Runnable failure) {
        this.worker=worker;
        this.screen=screen;
        this.samples=samples;
        this.failure=failure;
    }

    // Single producer (codec drain). Never block it or sample a static screen on a timer.
    void onFrame() {
        if(closed || pending || !samples.requested()) return;
        pending=true;
        worker.post(this);
    }

    @Override public void run() {
        if(closed || !samples.requested()) {pending=false;return;}
        try {
            if(small==null) {
                small=Bitmap.createBitmap(samples.width,samples.height,Bitmap.Config.ARGB_8888);
                pixels=ByteBuffer.allocateDirect(small.getByteCount()).order(ByteOrder.nativeOrder());
            }
            worker.postDelayed(timeout,1000);
            PixelCopy.request(screen,small,this::copied,worker);
        } catch(RuntimeException | LinkageError | OutOfMemoryError problem) {failed();}
    }

    private void copied(int result) {
        if(closed) return;
        worker.removeCallbacks(timeout);
        if(result!=PixelCopy.SUCCESS) {failed();return;}
        try {
            if(samples.requested()) {
                pixels.clear();
                small.copyPixelsToBuffer(pixels);
                pixels.flip();
                samples.accept(pixels);
            }
        } catch(RuntimeException | LinkageError | OutOfMemoryError problem) {failed();}
        finally {pending=false;}
    }

    private void failed() {
        close();
        failure.run();
    }

    @Override public void close() {
        closed=true;
        worker.removeCallbacks(this);
        worker.removeCallbacks(timeout);
        // PixelCopy may still own the bitmap. A late callback must not deliver it.
        small=null;
        pixels=null;
    }
}
