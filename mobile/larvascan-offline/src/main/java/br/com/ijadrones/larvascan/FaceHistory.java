package br.com.ijadrones.larvascan;

import android.graphics.*;

/** Three recent review events. All access is on the UI thread, including the crop. */
final class FaceHistory {
    static final int LIMIT=3;
    private static final int EDGE=144;
    private static final int GREEN=0xff88ffd0;
    private final Bitmap[] crops=new Bitmap[LIMIT];
    private final String[] stamps=new String[LIMIT];
    private final Rect target=new Rect(0,0,EDGE,EDGE);
    private final RectF bounds=new RectF(), tile=new RectF();
    private final Paint paint=new Paint(Paint.FILTER_BITMAP_FLAG|Paint.ANTI_ALIAS_FLAG);
    private final float unit;
    private int count;
    private long lastTime;
    private Detector.Box lastBox;
    private float bestSize;

    FaceHistory(float unit) {
        this.unit=unit;
        paint.setTypeface(Typeface.DEFAULT_BOLD);
        paint.setTextAlign(Paint.Align.CENTER);
    }
    int size() {return count;}

    boolean remember(Bitmap source,FrameAnalyzer.Result result,long at,String stamp) {
        if(source==null || source.isRecycled() || result==null || result.face!=FaceSearch.State.REVIEW)
            return false;
        Detector.Box b=result.boxes.get(result.faceIndex);
        int w=source.getWidth(),h=source.getHeight();
        float width=(b.right-b.left)*w,height=(b.bottom-b.top)*h;
        float detail=Math.min(width,height);
        if(!(detail>0)) return false;
        // Brief flicker must not evict the previous two events. Prefer a closer
        // view of the same event, without continuously refreshing the thumbnail.
        boolean same=lastBox!=null && at>=lastTime && at-lastTime<=4000 &&
                (b.iou(lastBox)>.10f || result.shift.overlaps(lastBox,b));
        lastTime=at;
        lastBox=b;
        if(same && detail<bestSize*1.20f) return false;
        if(!same) {
            Bitmap spare=crops[LIMIT-1];
            if(spare==null) spare=Bitmap.createBitmap(EDGE,EDGE,Bitmap.Config.RGB_565);
            for(int i=LIMIT-1;i>0;i--) {
                crops[i]=crops[i-1];
                stamps[i]=stamps[i-1];
            }
            crops[0]=spare;
            count=Math.min(LIMIT,count+1);
        }
        bestSize=detail;
        stamps[0]=stamp;
        int side=Math.min(Math.min(w,h),Math.round(1.18f*Math.max(width,height)));
        int x=Math.max(0,Math.min(w-side,Math.round(((b.left+b.right)*w-side)*.5f)));
        int y=Math.max(0,Math.min(h-side,Math.round(((b.top+b.bottom)*h-side)*.5f)));
        paint.setColor(Color.WHITE);
        new Canvas(crops[0]).drawBitmap(source,new Rect(x,y,x+side,y+side),target,paint);
        return true;
    }

    void clear() {
        for(int i=0;i<count;i++) {
            crops[i].eraseColor(Color.BLACK);
            crops[i]=null;
            stamps[i]=null;
        }
        count=0;
        lastBox=null;
    }

    // Keep space for the top instruments and the status line at the bottom.
    // The very same rectangle is excluded from screen capture before inference.
    RectF bounds(int w,int h) {
        float side=Math.min(100*unit,Math.min(.116f*w,.188f*h));
        float pad=side*.06f;
        float top=Math.max(.10f*h,(h-4.1f*side)*.5f);
        bounds.set(pad,top,pad+side+2*pad,top+(.26f+count*1.24f)*side);
        return bounds;
    }

    void draw(Canvas c,int w,int h) {
        if(count==0 || w<=0 || h<=0) return;
        RectF panel=bounds(w,h);
        float side=panel.width()/1.12f,pad=side*.06f;
        float left=panel.left+pad,center=panel.centerX();
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(0xf7081d22);
        c.drawRoundRect(panel,pad,pad,paint);
        paint.setColor(GREEN);
        paint.setTextSize(.145f*side);
        c.drawText("CONFERIR",center,panel.top+side*.185f,paint);
        for(int i=0;i<count;i++) {
            float y=panel.top+side*(.26f+i*1.24f);
            tile.set(left,y,left+side,y+side);
            paint.setColor(Color.WHITE);
            c.drawBitmap(crops[i],null,tile,paint);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(Math.max(1,side*.019f));
            paint.setColor(i==0?GREEN:0xff7b999c);
            c.drawRect(tile,paint);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(Color.WHITE);
            paint.setTextSize(.16f*side);
            c.drawText(stamps[i],center,tile.bottom+.175f*side,paint);
        }
    }
}
