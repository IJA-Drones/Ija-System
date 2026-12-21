package br.com.ijadrones.larvascan;

import android.content.Context;
import android.graphics.*;
import android.view.MotionEvent;
import android.view.View;

/** Same normalized coordinates in the video player and the touch-through display layer. */
final class ScanView extends View {
    private final Paint ink=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    private final float unit;
    private final boolean overlay;
    private Bitmap frame;
    private FrameAnalyzer.Result result;
    private String badge,streamStatus;
    private VehicleOverlay numbered;
    private VehicleClient.Reading reading;
    private FaceHistory history;
    private final Rect lastPanel=new Rect();
    private final int[] origin=new int[2];
    private Rect zoom;
    private Detector.Box focusedPerson;
    private final RectF picture=new RectF();
    private float tapX,tapY;
    private int tapped=-1;
    private static final int[] COLORS={0xff57d7ff,0xffffcb63,0xffff8585,VehicleOverlay.TURQUOISE,0xffffcd68,0xffb4f966};

    ScanView(Context context,boolean overlay) {
        this(context,overlay,context.getResources().getDisplayMetrics().density);
    }

    ScanView(Context context,boolean overlay,float density) {
        super(context);
        this.overlay=overlay;
        unit=density;
        ink.setTypeface(Typeface.DEFAULT_BOLD);
        if(!overlay) setBackgroundColor(0xff06141b);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    void show(Bitmap b, FrameAnalyzer.Result r, String status) {
        frame=b;result=r;badge=status;zoom=null;focusedPerson=null;invalidate();
    }

    void streaming(String status) {
        streamStatus=status;
        invalidate();
    }

    void reading(VehicleClient.Reading value) {
        reading=value;invalidate();
    }

    void remember(Bitmap source,FrameAnalyzer.Result r,long at,String stamp) {
        if(r==null || r.face!=FaceSearch.State.REVIEW || source==null) return;
        if(history==null) history=new FaceHistory(unit);
        if(history.remember(source,r,at,stamp)) invalidate();
    }
    int historySize() {return history==null?0:history.size();}
    void clearHistory() {
        if(history!=null) {history.clear();history=null;invalidate();}
    }

    // A shared display may include our own window. Never compare the thumbnails
    // with the reference. Mask the last position for one extra frame on removal.
    void excludeHistory(Bitmap capture,int displayWidth,int displayHeight) {
        if(historySize()==0 && lastPanel.isEmpty()) return;
        int w=capture.getWidth(),h=capture.getHeight();
        Rect current=new Rect();
        if(historySize()>0 && getWidth()>0 && getHeight()>0) {
            getLocationOnScreen(origin);
            RectF p=history.bounds(getWidth(),getHeight());
            float sx=w/(float)displayWidth,sy=h/(float)displayHeight;
            current.set((int)((origin[0]+p.left)*sx)-3,(int)((origin[1]+p.top)*sy)-3,
                    (int)((origin[0]+p.right)*sx)+4,(int)((origin[1]+p.bottom)*sy)+4);
        }
        lastPanel.union(current);
        if(!lastPanel.isEmpty()) {
            Canvas c=new Canvas(capture);
            c.clipRect(lastPanel);
            c.drawColor(0xff555555);
        }
        lastPanel.set(current);
    }

    // Only the frozen review dialog enables clicks. The live overlay stays touch-through.
    void zoomCar(int index) {
        focusedPerson=null;
        if(index<0) zoom=null;
        else if(result.stage==Detector.PEOPLE) {
            // Keep some surroundings and limit magnification of tiny distant people to 4x.
            Detector.Box box=result.boxes.get(index);
            focusedPerson=box;
            centerZoom((box.left+box.right)*.5f,(box.top+box.bottom)*.5f,
                Math.round(frame.getWidth()*Math.max(.25f,1.6f*(box.right-box.left))),
                Math.round(frame.getHeight()*Math.max(.25f,1.6f*(box.bottom-box.top))));
        } else zoom=VehicleClient.region(result.boxes.get(index),frame.getWidth(),frame.getHeight());
        invalidate();
    }
    boolean zoomed() {return zoom!=null;}
    // Map the tap through the letterbox before taking the region from the source.
    boolean zoomArea(boolean center) {
        if(!center && !picture.contains(tapX,tapY)) return false;
        float x=center?.5f:(tapX-picture.left)/picture.width();
        float y=center?.5f:(tapY-picture.top)/picture.height();
        focusedPerson=null;
        centerZoom(x,y,frame.getWidth()/3,frame.getHeight()/3);
        invalidate();
        return true;
    }
    private void centerZoom(float x,float y,int width,int height) {
        int w=frame.getWidth(),h=frame.getHeight();
        width=Math.max(1,Math.min(w,width));height=Math.max(1,Math.min(h,height));
        int left=Math.max(0,Math.min(w-width,Math.round(x*w-width*.5f)));
        int top=Math.max(0,Math.min(h-height,Math.round(y*h-height*.5f)));
        zoom=new Rect(left,top,left+width,top+height);
    }
    int tappedCar() {return tapped;}
    @Override public boolean onTouchEvent(MotionEvent event) {
        if(isClickable() && event.getActionMasked()==MotionEvent.ACTION_UP) {
            tapX=event.getX();tapY=event.getY();
            tapped=zoom==null && numbered!=null && result!=null?
                numbered.hit(tapX,tapY,result.boxes.size()):-1;
        }
        return super.onTouchEvent(event);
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
        drawScan(c);
        // Always visible to the pilot, including the gaps between analysis frames.
        if(overlay && streamStatus!=null) tag(c,"● "+streamStatus,getWidth(),5*unit,0xffffa799);
    }

    private void drawScan(Canvas c) {
        float x=0,y=0,w=getWidth(),h=getHeight();
        boolean boxes=result!=null && (result.stage==Detector.CARS || result.stage==Detector.PEOPLE);
        if(boxes && numbered==null) numbered=new VehicleOverlay(unit);
        if(frame!=null) {
            int fw=zoom==null?frame.getWidth():zoom.width(),fh=zoom==null?frame.getHeight():zoom.height();
            float scale=Math.min(w/fw,h/fh);
            w=scale*fw;h=scale*fh;
            x=(getWidth()-w)/2;y=(getHeight()-h)/2;
            ink.setColor(Color.WHITE);ink.setStyle(Paint.Style.FILL);
            picture.set(x,y,x+w,y+h);
            c.drawBitmap(frame,zoom,picture,ink);
            if(focusedPerson!=null) numbered.drawFocus(c,focusedPerson,frame,zoom,picture);
            if(zoom!=null) return;
        }
        if(boxes) {
            numbered.draw(c,result.boxes,x,y,w,h);
            boolean cars=result.stage==Detector.CARS;
            if(cars) numbered.drawReading(c,reading,getWidth(),getHeight());
            if(badge!=null) tag(c,badge,8*unit,cars && reading!=null?8*unit:getHeight()-36*unit,0xff8ff9d3);
            return;
        }
        int tags=0,seen=0;
        int selected=result!=null && result.face==FaceSearch.State.REVIEW?result.faceIndex:-1;
        if(result!=null) for(int i=0;i<result.boxes.size();i++) {
            if(i==selected) continue;
            Detector.Box b=result.boxes.get(i);
            // Keep at least one label for each class even when water has many boxes.
            boolean label=selected<0 && (tags<(overlay?3:5) || (seen & (1<<b.kind))==0);
            drawBox(c,b,x,y,w,h,false,label);
            if(label) {
                seen|=1<<b.kind;tags++;
            }
        }
        if(badge!=null) tag(c,badge,12*unit,getHeight()-44*unit,0xff8ff9d3);
        if(LarvaAlert.present(result)) tag(c,"Possível larva",8*unit,6*unit,0xffffb08e);
        // The selected box and its caption take priority even if detected last.
        if(selected>=0) drawBox(c,result.boxes.get(selected),x,y,w,h,true,true);
        if(history!=null) history.draw(c,getWidth(),getHeight());
    }

    private void drawBox(Canvas c,Detector.Box box,float x,float y,float w,float h,boolean match,boolean label) {
        int color=match?0xff74ff88:COLORS[box.kind];
        float l=x+w*box.left,t=y+h*box.top;
        ink.setStyle(Paint.Style.STROKE);ink.setStrokeWidth((match?3:2)*unit);ink.setColor(color);
        c.drawRect(l,t,x+w*box.right,y+h*box.bottom,ink);
        if(!label) return;
        String text=result.face==FaceSearch.State.OFF?Detector.LABELS[box.kind]+" "+Math.round(box.score*100)+"%":
                match?"Possível correspondência":
                result.face.candidate() && box==result.boxes.get(result.faceIndex)?"Verificando…":"Rosto";
        tag(c,text,l,t>25*unit?t-25*unit:t+2*unit,color);
    }
}
