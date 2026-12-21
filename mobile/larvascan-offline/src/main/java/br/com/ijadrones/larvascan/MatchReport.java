package br.com.ijadrones.larvascan;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;

/** Per-search debounce. The asynchronous queue only ever owns a small, independent crop. */
final class MatchReport {
    private long lastSeen=-1,lastReport=-1;

    // Continuing matches or brief flicker are one sighting, even after a minute.
    boolean firstInEpisode(long now) {
        long gap=now-lastSeen;
        boolean fresh=lastSeen<0 || (gap>=12000 && now-lastReport>=60000);
        lastSeen=now;
        if(fresh) lastReport=now;
        return fresh;
    }

    void face(Context c,Bitmap frame,FrameAnalyzer.Result result,boolean live,long now) {
        if(result.face!=FaceSearch.State.REVIEW || result.dark || frame==null ||
                result.faceIndex<0 || result.faceIndex>=result.boxes.size() ||
                !firstInEpisode(now) || !ReportSync.linked(c)) return;
        Detector.Box b=result.boxes.get(result.faceIndex);
        int w=frame.getWidth(),h=frame.getHeight();
        Rect region=new Rect(Math.round(w*b.left),Math.round(h*b.top),
                Math.round(w*b.right),Math.round(h*b.bottom));
        send(c,frame,region,null,live);
    }

    static Bitmap crop(Bitmap frame,Rect region) {
        if(frame==null || frame.isRecycled() || region==null || region.isEmpty()
                || region.left<0 || region.top<0 || region.right>frame.getWidth()
                || region.bottom>frame.getHeight() || region.width()<8 || region.height()<8
                || (region.width()==frame.getWidth() && region.height()==frame.getHeight())) return null;
        int w=region.width(),h=region.height();
        float scale=Math.min(1f,480f/Math.max(w,h));
        Bitmap copy=Bitmap.createBitmap(Math.max(1,Math.round(w*scale)),Math.max(1,Math.round(h*scale)),
                Bitmap.Config.ARGB_8888);
        new Canvas(copy).drawBitmap(frame,region,new Rect(0,0,copy.getWidth(),copy.getHeight()),
                new Paint(Paint.FILTER_BITMAP_FLAG));
        return copy;
    }

    static void send(Context c,Bitmap frame,Rect region,String plate,boolean live) {
        try {
            Bitmap image=crop(frame,region);
            if(image!=null) ReportSync.enqueue(c,plate==null?"rosto":"placa",plate,live,image);
        } catch(RuntimeException | OutOfMemoryError error) {
            // The pilot's local analysis must continue if saving an optional report fails.
            android.widget.Toast.makeText(c,"Não foi possível guardar o relato.",android.widget.Toast.LENGTH_SHORT).show();
        }
    }
}
