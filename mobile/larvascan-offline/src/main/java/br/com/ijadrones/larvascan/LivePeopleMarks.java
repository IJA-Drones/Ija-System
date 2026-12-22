package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.os.Handler;
import android.os.SystemClock;

/** Keep the last result visible during inference, without adding it to the next input. */
final class LivePeopleMarks {
    static final long MAX_AGE_MS=900;
    private final Handler main;
    private final ScanView view;
    private final float density;
    private final PeopleOverlayCleaner cleaner=new PeopleOverlayCleaner();
    private final PeopleScene scene=new PeopleScene();
    private final Runnable expire=this::clear;
    private int width,height;
    private volatile FrameAnalyzer.Result drawn;

    LivePeopleMarks(Handler main,ScanView view,float density) {
        this.main=main;
        this.view=view;
        this.density=density;
    }

    // Capture worker only, before handing the bitmap to the inference client.
    boolean prepare(Bitmap frame) {
        FrameAnalyzer.Result previous=drawn;
        if(previous!=null) cleaner.clean(frame,previous,width,height,density);
        return scene.update(frame)>=18;
    }

    // Main thread. Replace in one invalidation, even if the new result is empty.
    void show(FrameAnalyzer.Result result,String badge,long capturedAt) {
        main.removeCallbacks(expire);
        long left=MAX_AGE_MS-(SystemClock.elapsedRealtime()-capturedAt);
        if(left<=0 || result.dark) {
            clear();
            view.show(null,null,result.dark?badge:"Pessoas · Aguardando nova imagem");
            return;
        }
        width=view.getWidth();
        height=view.getHeight();
        drawn=result.boxes.isEmpty()?null:result;
        view.show(null,result,badge);
        main.postDelayed(expire,left);
    }

    void clear() {
        main.removeCallbacks(expire);
        drawn=null;
        view.show(null,null,null);
    }

    void release() {scene.close();}
}
