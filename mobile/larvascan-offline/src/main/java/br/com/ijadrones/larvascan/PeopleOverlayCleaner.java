package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.graphics.RectF;

/** Removes our own numbered outlines from the detector copy, never from the shared screen. */
final class PeopleOverlayCleaner {
    private VehicleOverlay layout;
    private float unit;
    private int[] pixels=new int[0];

    // One instance per capture session. Coordinates and density refer to the original ScanView.
    void clean(Bitmap input,FrameAnalyzer.Result previous,int viewWidth,int viewHeight,float density) {
        if(previous==null || previous.stage!=Detector.PEOPLE || previous.boxes.isEmpty()
                || viewWidth<=0 || viewHeight<=0 || !(density>0)) return;
        if(layout==null || unit!=density) {
            layout=new VehicleOverlay(density);
            unit=density;
        }
        int w=input.getWidth(),h=input.getHeight();
        float sx=w/(float)viewWidth,sy=h/(float)viewHeight;
        RectF[] tags=layout.labelBounds(previous.boxes,viewWidth,viewHeight);
        int count=Math.min(tags.length,previous.boxes.size());
        float radius=VehicleOverlay.outlineWidth(unit,VehicleOverlay.crowded(count))*.5f;
        // Allow half a pixel for filtering from the full-size display.
        float rx=radius*sx+.5f,ry=radius*sy+.5f;
        for(int i=0;i<count;i++) {
            Detector.Box box=previous.boxes.get(i);
            if(box.kind!=Detector.PERSON_BOX) continue;
            // The tag and the outline can touch after downscaling. Sample across
            // the tag from beyond the stroke so a corner can't bleed into it.
            RectF tag=tags[i];
            boolean visible=!tag.isEmpty() && repair(input,(int)Math.floor(tag.left*sx-rx),
                    (int)Math.floor(tag.top*sy-.5f),(int)Math.ceil(tag.right*sx+rx),
                    (int)Math.ceil(tag.bottom*sy+.5f),true,false);
            float l=box.left*w,t=box.top*h,r=box.right*w,b=box.bottom*h;
            int x0=(int)Math.floor(l-rx),y0=(int)Math.floor(t-ry);
            int x1=(int)Math.ceil(r+rx),y1=(int)Math.ceil(b+ry);
            // Never fill the rectangle. Keep a center sample even on tiny distant targets.
            int cx=(int)((l+r)*.5f),cy=(int)((t+b)*.5f);
            visible|=repair(input,x0,y0,Math.min(cx,(int)Math.ceil(l+rx)),y1,true,visible);
            visible|=repair(input,Math.max(cx+1,(int)Math.floor(r-rx)),y0,x1,y1,true,visible);
            visible|=repair(input,x0,y0,x1,Math.min(cy,(int)Math.ceil(t+ry)),false,visible);
            repair(input,x0,Math.max(cy+1,(int)Math.floor(b-ry)),x1,y1,false,visible);
        }
    }

    // Read only a narrow band and one intact neighbor on each side. At screen edges
    // extend the sole available neighbor. Reuse the largest strip across samples.
    private boolean repair(Bitmap bitmap,int l,int t,int r,int b,boolean across,boolean confirmed) {
        int width=bitmap.getWidth(),height=bitmap.getHeight();
        l=Math.max(0,l);t=Math.max(0,t);
        r=Math.min(width,r);b=Math.min(height,b);
        if(l>=r || t>=b) return false;
        boolean before=across?l>0:t>0,after=across?r<width:b<height;
        if(!before && !after) return false;
        if(before) {if(across) l--;else t--;}
        if(after) {if(across) r++;else b++;}
        int w=r-l,h=b-t;
        if(pixels.length<w*h) pixels=new int[w*h];
        bitmap.getPixels(pixels,0,w,l,t,w,h);
        int lines=across?h:w,span=across?w:h;
        int next=across?w:1,step=across?1:w;
        int start=before?1:0,end=after?span-1:span;
        // The OS may omit the overlay. Require turquoise ink stronger than the
        // surrounding scene before touching an unconfirmed band.
        if(!confirmed) {
            int needed=Math.max(2,lines/8);
            for(int line=0;line<lines && needed>0;line++) {
                int base=line*next;
                int a=pixels[base+(before?0:span-1)*step],z=pixels[base+(after?span-1:0)*step];
                int threshold=Math.max(22,(turquoise(a)+turquoise(z))/2+16);
                for(int j=start;j<end;j++) {
                    if(turquoise(pixels[base+j*step])>=threshold) {needed--;break;}
                }
            }
            if(needed>0) return false;
        }
        for(int line=0;line<lines;line++) {
            int base=line*next;
            int a=pixels[base+(before?0:span-1)*step],z=pixels[base+(after?span-1:0)*step];
            for(int j=start;j<end;j++) {
                int f=j*256/(span-1);
                int rb=((a&0xff00ff)*(256-f)+(z&0xff00ff)*f)>>>8;
                int g=((a&0xff00)*(256-f)+(z&0xff00)*f)>>>8;
                pixels[base+j*step]=0xff000000|(rb&0xff00ff)|(g&0xff00);
            }
        }
        bitmap.setPixels(pixels,0,w,l,t,w,h);
        return true;
    }

    private static int turquoise(int color) {
        int r=(color>>16)&255,g=(color>>8)&255,b=color&255;
        // The 75% opacity window can put blue 41 levels above green over a blue scene.
        return g>=65 && b<=g+48?Math.min(g,b)-r:0;
    }
}
