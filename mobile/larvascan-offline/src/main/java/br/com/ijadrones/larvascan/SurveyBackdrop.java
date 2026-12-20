package br.com.ijadrones.larvascan;

import android.content.Context;
import android.graphics.*;
import android.graphics.drawable.Drawable;
import android.view.View;

/** Static illustration for the source picker. No animation or drawing over the video. */
final class SurveyBackdrop extends View {
    private final Drawable drone;
    private final Paint ink=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path contours=new Path(), ticks=new Path(), corners=new Path();
    private float x,y,r;
    private Shader light,lines;

    SurveyBackdrop(Context context) {
        super(context);
        drone=context.getDrawable(R.drawable.drone);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    @Override protected void onSizeChanged(int w,int h,int oldWidth,int oldHeight) {
        if(w==0 || h==0) return;
        x=w*.75f;
        y=h*.5f;
        r=Math.min(w*.154f,h*.46f);
        // The product image includes transparent space above and below the aircraft.
        int d=Math.round(Math.min(.268f*w,.94f*h));
        drone.setBounds(Math.round(x)-d,Math.round(y)-d,Math.round(x)+d,Math.round(y)+d);
        light=new RadialGradient(x,y,2.1f*r,new int[]{0xff205366,0xff123343,0xff101e2c},
                new float[]{0,.5f,1},Shader.TileMode.CLAMP);
        lines=new LinearGradient(.32f*w,0,w,0,0x004287a1,0x604287a1,Shader.TileMode.CLAMP);
        contours.reset();
        for(int i=0;i<37;i++) {
            float offset=w*.24f+i*w*.025f;
            contours.moveTo(offset,-.1f*h);
            contours.cubicTo(offset+w*.11f,-.04f*h,offset-w*.13f,.27f*h,offset-w*.04f,.45f*h);
            contours.cubicTo(offset+w*.09f,.73f*h,offset-w*.15f,.8f*h,offset-w*.05f,1.1f*h);
        }
        ticks.reset();
        for(int i=0;i<120;i++) {
            double angle=i*Math.PI/60;
            float dx=(float)Math.cos(angle),dy=(float)Math.sin(angle);
            float len=r*(i%10==0?.061f:.021f);
            ticks.moveTo(x+r*dx,y+r*dy);
            ticks.lineTo(x+(r-len)*dx,y+(r-len)*dy);
        }
        corners.reset();
        for(int sx:new int[]{-1,1}) for(int sy:new int[]{-1,1}) {
            float a=x+sx*.212f*w,b=y+sy*r*.74f;
            corners.moveTo(a-sx*r*.105f,b);
            corners.lineTo(a,b);
            corners.lineTo(a,b-sy*r*.105f);
        }
    }

    @Override protected void onDraw(Canvas c) {
        float unit=getResources().getDisplayMetrics().density;
        ink.setStyle(Paint.Style.FILL);
        ink.setShader(light);
        c.drawPaint(ink);
        ink.setStyle(Paint.Style.STROKE);
        ink.setStrokeWidth(.7f*unit);
        ink.setShader(lines);
        c.drawPath(contours,ink);
        ink.setShader(null);
        ink.setColor(0x665fe0d0);
        c.drawCircle(x,y,.81f*r,ink);
        c.drawPath(ticks,ink);
        ink.setStrokeWidth(unit*1.6f);
        ink.setColor(0xcc55e5c4);
        c.drawPath(corners,ink);
        drone.draw(c);
    }
}
