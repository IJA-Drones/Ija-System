package br.com.ijadrones.larvascan;

import android.graphics.*;
import java.util.List;

/** Shared by the camera overlay, recorded video and the frozen review frame. */
final class VehicleOverlay {
    static final int TURQUOISE=0xff4df3d4;
    private static final int GREEN=0xffaff765, DARK=0xf2081e24;
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    private final Path corners=new Path();
    private final float dp;
    private final RectF[] boxes=new RectF[Aerial.LIMIT],tags=new RectF[Aerial.LIMIT];
    private final RectF image=new RectF();

    VehicleOverlay(float unit) {
        dp=unit;
        paint.setTypeface(Typeface.DEFAULT_BOLD);
        for(int i=0;i<boxes.length;i++) {boxes[i]=new RectF();tags[i]=new RectF();}
    }

    // Layout only, on the cleaner's own instance. The first detections.size()
    // slots are valid until the next layout. An empty slot means no tag fit.
    RectF[] labelBounds(List<Detector.Box> detections,int width,int height) {
        draw(null,detections,0,0,width,height);
        return tags;
    }

    static boolean crowded(int count) {return count>24;}
    static float outlineWidth(float dp,boolean crowded) {return (crowded?2:3)*dp;}

    void draw(Canvas canvas,List<Detector.Box> detections,float x,float y,float w,float h) {
        int count=Math.min(boxes.length,detections.size());
        boolean crowded=crowded(count);
        for(int i=0;i<count;i++) {
            Detector.Box box=detections.get(i);
            RectF r=boxes[i];
            r.set(x+w*box.left,y+h*box.top,x+w*box.right,y+h*box.bottom);
            tags[i].setEmpty();
            if(canvas!=null) outline(canvas,r,box.kind,crowded);
        }
        // Draw text last. Try a smaller label if neighbours leave too little space.
        paint.setStyle(Paint.Style.FILL);
        paint.setTextSize(11*dp);
        for(int i=0;i<count;i++) {
            Detector.Box box=detections.get(i);
            if(crowded && box.kind!=Detector.PERSON_BOX && Math.max(boxes[i].width(),boxes[i].height())<58*dp) continue;
            String number=String.valueOf(i+1), score=Math.round(box.score*100)+"%";
            float tab=paint.measureText(number)+12*dp;
            boolean full=boxes[i].width()>=44*dp && place(i,count,tab+paint.measureText(score)+11*dp,x,y,w,h);
            if(!full && !place(i,count,tab,x,y,w,h)) continue;
            if(canvas==null) continue;
            RectF tag=tags[i];
            if(full) {
                paint.setColor(DARK);
                canvas.drawRoundRect(tag,4*dp,4*dp,paint);
                paint.setColor(Color.WHITE);
                canvas.drawText(score,tag.left+tab+5*dp,tag.top+14*dp,paint);
            }
            paint.setColor(box.kind==Detector.PERSON_BOX?TURQUOISE:GREEN);
            canvas.drawRoundRect(tag.left,tag.top,tag.left+tab,tag.bottom,4*dp,4*dp,paint);
            paint.setColor(DARK);
            canvas.drawText(number,tag.left+6*dp,tag.top+14*dp,paint);
        }
    }

    // Context can include several people. Mark only the one selected in the overview.
    void drawFocus(Canvas canvas,Detector.Box box,Bitmap frame,Rect crop,RectF picture) {
        float sx=picture.width()/crop.width(),sy=picture.height()/crop.height();
        float x=picture.left-crop.left*sx,y=picture.top-crop.top*sy;
        float w=frame.getWidth()*sx,h=frame.getHeight()*sy;
        image.set(x+w*box.left,y+h*box.top,x+w*box.right,y+h*box.bottom);
        outline(canvas,image,box.kind,false);
    }

    private void outline(Canvas canvas,RectF r,int kind,boolean crowded) {
        float size=Math.min(r.width(),r.height());
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(outlineWidth(dp,crowded));paint.setColor(0xb0051d22);
        canvas.drawRect(r,paint);
        paint.setStrokeWidth((crowded?.85f:1.25f)*dp);paint.setColor(kind==Detector.PERSON_BOX?TURQUOISE:GREEN);
        canvas.drawRect(r,paint);
        if(size<(crowded?32:20)*dp) return;
        float len=Math.min(11*dp,.26f*size);
        corners.rewind();
        corner(r.left,r.top,len,len);
        corner(r.right,r.top,-len,len);
        corner(r.left,r.bottom,len,-len);
        corner(r.right,r.bottom,-len,-len);
        paint.setStrokeWidth(outlineWidth(dp,crowded));
        canvas.drawPath(corners,paint);
    }

    private void corner(float x,float y,float dx,float dy) {
        corners.moveTo(x+dx,y);corners.lineTo(x,y);corners.lineTo(x,y+dy);
    }

    int hit(float x,float y,int count) {
        int best=-1;
        float distance=Float.MAX_VALUE;
        for(int i=0;i<Math.min(count,boxes.length);i++) {
            if(tags[i].contains(x,y)) return i;
            RectF r=boxes[i];
            if(!r.contains(x,y)) continue;
            float dx=x-r.centerX(),dy=y-r.centerY(),d=dx*dx+dy*dy;
            if(d<distance) {best=i;distance=d;}
        }
        return best;
    }

    // Keep every tag outside the detections and clear of other tags.
    private boolean place(int i,int count,float width,float x,float y,float w,float h) {
        RectF box=boxes[i],tag=tags[i];
        if(w<width) return false;
        float left=Math.max(x,Math.min(x+w-width,box.left));
        for(int side=0;side<2;side++) {
            float top=side==0?box.top-22*dp:box.bottom+2*dp;
            if(top<y || top+20*dp>y+h) continue;
            tag.set(left,top,left+width,top+20*dp);
            boolean clear=true;
            for(int j=0;j<count && clear;j++)
                if((j<i && RectF.intersects(tags[j],tag)) || RectF.intersects(boxes[j],tag)) clear=false;
            if(clear) return true;
        }
        tag.setEmpty();
        return false;
    }

    void drawReading(Canvas c,VehicleClient.Reading reading,int width,int height) {
        if(reading==null || width<198*dp || height<150*dp) return;
        Bitmap crop=reading.crop;
        if(crop==null || crop.isRecycled()) return;
        float w=Math.min(width-16*dp,222*dp),x=8*dp,y=height-74*dp;
        paint.setStyle(Paint.Style.FILL);paint.setColor(DARK);
        c.drawRoundRect(x,y,x+w,y+66*dp,7*dp,7*dp,paint);
        float scale=Math.min(74*dp/crop.getWidth(),54*dp/crop.getHeight());
        float halfW=crop.getWidth()*scale/2,halfH=crop.getHeight()*scale/2;
        image.set(x+43*dp-halfW,y+33*dp-halfH,x+43*dp+halfW,y+33*dp+halfH);
        paint.setColor(Color.WHITE);
        c.drawBitmap(crop,null,image,paint);
        float left=x+87*dp,space=w-94*dp;
        line(c,reading.target?"Placa compatível":"Recorte analisado",left,y+16*dp,space,10,reading.target?GREEN:0xffb2d0d6);
        boolean plate=!reading.plate.isEmpty();
        line(c,plate?reading.plate:"Placa ilegível",left,y+37*dp,space,plate?19:14,GREEN);
        line(c,reading.detail(),left,y+55*dp,space,11,Color.WHITE);
    }
    private void line(Canvas c,String text,float left,float baseline,float space,int size,int color) {
        paint.setColor(color);paint.setTextSize(size*dp);
        if(paint.measureText(text)>space) {
            int n=paint.breakText(text,true,space-paint.measureText("…"),null);
            text=text.substring(0,n)+"…";
        }
        c.drawText(text,left,baseline,paint);
    }
}
