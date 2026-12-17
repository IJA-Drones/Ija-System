package br.com.ijadrones.larvascan;

import android.content.Context;
import android.graphics.*;
import android.view.View;

/** Same normalized coordinates in the video player and the touch-through display layer. */
final class ScanView extends View {
    private final Paint ink=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    private final float unit;
    private final boolean overlay;
    private Bitmap frame;
    private FrameAnalyzer.Result result;
    private String badge;
    private static final int[] COLORS={0xff57d7ff,0xffffcb63,0xffff8585,0xff4df3d4,0xffffcd68,0xffb4f966};

    ScanView(Context context,boolean overlay) {
        super(context);
        this.overlay=overlay;
        unit=getResources().getDisplayMetrics().density;
        ink.setTypeface(Typeface.DEFAULT_BOLD);
        if(!overlay) setBackgroundColor(0xff06141b);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    void show(Bitmap b, FrameAnalyzer.Result r, String status) {
        frame=b;result=r;badge=status; invalidate();
    }

    private void tag(Canvas c,String label,float left,float top,int color) {
        ink.setTextSize(12*unit);
        ink.setStyle(Paint.Style.FILL);
        float usable=Math.max(1,getWidth()-16*unit);
        if(ink.measureText(label)>usable) {
            int n=ink.breakText(label,true,Math.max(1,usable-ink.measureText("…")),null);
            label=label.substring(0,n)+"…";
        }
        float w=ink.measureText(label)+16*unit,h=24*unit;
        float x=Math.max(0,Math.min(getWidth()-w,left)), y=Math.max(0,Math.min(getHeight()-h,top));
        ink.setColor(0xed04181e);
        c.drawRoundRect(x,y,x+w,y+h,5*unit,5*unit,ink);
        ink.setColor(color);
        c.drawText(label,x+8*unit,y+16*unit,ink);
    }

    @Override protected void onDraw(Canvas c) {
        float x=0,y=0,w=getWidth(),h=getHeight();
        if(frame!=null) {
            float scale=Math.min(w/frame.getWidth(),h/frame.getHeight());
            w=scale*frame.getWidth();h=scale*frame.getHeight();
            x=(getWidth()-w)/2;y=(getHeight()-h)/2;
            ink.setColor(Color.WHITE);ink.setStyle(Paint.Style.FILL);
            c.drawBitmap(frame,null,new RectF(x,y,x+w,y+h),ink);
        }
        int tags=0,seen=0;
        if(result!=null) for(Detector.Box b:result.boxes) {
            int color=COLORS[b.kind];
            float l=x+w*b.left,t=y+h*b.top;
            ink.setStyle(Paint.Style.STROKE);ink.setStrokeWidth(2*unit);ink.setColor(color);
            c.drawRect(l,t,x+w*b.right,y+h*b.bottom,ink);
            // Keep at least one label for each class even when water has many boxes.
            if(tags<(overlay?3:5) || (seen & (1<<b.kind))==0) {
                tag(c,Detector.LABELS[b.kind]+" "+Math.round(b.score*100)+"%",
                    l,t>25*unit?t-25*unit:t+2*unit,color);
                seen|=1<<b.kind;tags++;
            }
        }
        if(badge!=null) tag(c,badge,12*unit,getHeight()-44*unit,0xff8ff9d3);
        if(LarvaAlert.present(result)) tag(c,"Possível larva",8*unit,6*unit,0xffffb08e);
    }
}
