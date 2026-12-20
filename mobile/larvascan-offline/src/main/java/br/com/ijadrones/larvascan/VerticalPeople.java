package br.com.ijadrones.larvascan;

import java.util.List;

/** Postprocessing for a near-vertical view. Owned by one local analysis session. */
final class VerticalPeople {
    static final float MIN_SEED=.32f;
    private static final float REQUIRED=1.72f, MIN_EVIDENCE=.51f;
    private static final int STRIDE=AerialPeople.WIDTH;
    // A single luminance plane, never retained across detector changes.
    private final byte[] previous=new byte[STRIDE*AerialPeople.HEIGHT];
    private int[] pixels;
    private int w,h,left,top,offset;
    private long lastTime;
    private boolean valid,stable,textured;

    void reset() {valid=false;stable=false;}

    void begin(int[] frame,int width,int height,long timeMs,boolean dark) {
        long delta=timeMs-lastTime;
        stable=valid && !dark && width==w && height==h && delta>0 && delta<=1500;
        pixels=frame;
        w=width;h=height;
        left=(STRIDE-w)/2;top=(AerialPeople.HEIGHT-h)/2;
        offset=0;
        // Sample both spatial texture and temporal change on one sparse grid.
        // Cap each gradient so a few high-contrast edges cannot dominate.
        int changes=0,gradient=0,n=0;
        for(int y=top+8;y<top+h-1;y+=16) {
            for(int x=left+8;x<left+w-1;x+=16) {
                int i=y*STRIDE+x,light=luma(pixels[i]);
                gradient+=Math.min(24,Math.abs(light-luma(pixels[i+1])));
                gradient+=Math.min(24,Math.abs(light-luma(pixels[i+STRIDE])));
                if(stable) changes+=Math.abs(light-(previous[i]&255));
                n++;
            }
        }
        textured=gradient>18*n;
        if(stable) {
            // Dense repeating patterns can give a misleading translation.
            if(!textured && changes>6*n && changes<18*n) compensateJitter();
            stable=n>0 && (changes<9*n || offset!=0);
        }
        lastTime=timeMs;
        valid=false;
    }

    // Try small whole-frame translations only when the camera may have drifted.
    // A sparse grid bounds the cost. Read the previous buffer at an offset
    // instead of allocating or resampling a stabilized image.
    private void compensateJitter() {
        int count=0,original=0,best=Integer.MAX_VALUE,shift=0;
        for(int dy=-2;dy<=2;dy++) for(int dx=-2;dx<=2;dx++) {
            int delta=dy*STRIDE+dx;
            int error=0;
            for(int y=top+12;y<top+h-8;y+=24) for(int x=left+12;x<left+w-8;x+=24) {
                int i=y*STRIDE+x;
                error+=Math.abs(luma(pixels[i])-(previous[i+delta]&255));
                if(delta==0) count++;
            }
            if(delta==0) original=error;
            if(error<best) {best=error;shift=delta;}
        }
        if(best<9*count && 5*best<4*original) offset=shift;
    }

    void remember() {
        for(int i=0;i<previous.length;i++) previous[i]=(byte)luma(pixels[i]);
        valid=true;
    }

    private static int luma(int rgb) {
        return (((rgb>>16)&255)+2*((rgb>>8)&255)+(rgb&255))>>2;
    }

    private static float unit(float value) {
        return Math.min(1,Math.max(0,value));
    }

    void accept(List<Detector.Box> boxes,float score,float evidence,float l,float t,float r,float b) {
        if(evidence<MIN_EVIDENCE) return;
        float cx=(l+r)*.5f,cy=(t+b)*.5f,motion=0;
        float width=(r-l)*w,height=(b-t)*h;
        float mean=.5f*(width+height);
        int x=left+(int)(cx*w),y=top+(int)(cy*h);
        int edge=offset==0?12:14;
        if(stable && x>=left+edge && y>=top+edge && x<left+w-edge && y<top+h-edge) {
            // Compare the central 5x5 and 7x7 regions against the surrounding
            // 25x25 window. A passing vehicle usually changes the surround too.
            int inner=0,outer=0,core=0,signed=0,centerLight=0,ringLight=0;
            for(int dy=-12;dy<=12;dy++) {
                int row=(y+dy)*STRIDE+x;
                for(int dx=-12;dx<=12;dx++) {
                    int i=row+dx,light=luma(pixels[i]),diff=light-(previous[i+offset]&255);
                    int radius=Math.max(Math.abs(dx),Math.abs(dy));
                    if(radius<=3) {
                        inner+=Math.abs(diff);
                        if(radius<=2) {
                            core+=Math.abs(diff);
                            signed+=diff;
                            centerLight+=light;
                        }
                    } else {
                        outer+=Math.abs(diff);
                        if(radius<=6) ringLight+=light;
                    }
                }
            }
            float surround=outer/576f,background=ringLight/120f;
            float localized=unit(((inner/49f+core/25f)*.5f-1.55f*surround-5)/16);
            // Changes in opposite directions in the core are less reliable
            // than a coherent change with contrast against the background.
            float coherence=Math.abs(signed)/(core+25f);
            float contrast=unit((Math.abs(centerLight/25f-background)-5)/35);
            float change=unit((inner/49f-1.25f*surround)/15);
            evidence+=1.55f*localized*(.70f+.30f*coherence)+.5f*change*(contrast-.55f);
            evidence-=.15f*unit((9-mean)*.5f)*(1-localized);
            if(evidence<REQUIRED) return;
            motion=unit((inner/49f-1.7f*surround-6)/17);
            if(mean<14) {
                // Refine the center of a tiny target by at most one pixel
                // per axis. The weights are squared local contrast.
                float sx=0,sy=0,sum=0;
                for(int dy=-3;dy<=3;dy++) {
                    int row=(y+dy)*STRIDE+x;
                    for(int dx=-3;dx<=3;dx++) {
                        float q=luma(pixels[row+dx])-background;
                        float weight=q*q;
                        sx+=dx*weight;sy+=dy*weight;sum+=weight;
                    }
                }
                if(sum>49) {
                    cx+=Math.max(-1,Math.min(1,x-left+.5f+sx/sum-cx*w))/w;
                    cy+=Math.max(-1,Math.min(1,y-top+.5f+sy/sum-cy*h))/h;
                }
            }
        } else if(evidence<REQUIRED) return;
        // Keep margins small until duplicate removal.
        float dx=(.65f*width+.35f*mean+1+motion)/(2*w);
        float dy=(.65f*height+.35f*mean+1+motion)/(2*h);
        boxes.add(new Detector.Box(Detector.PERSON_BOX,score,
                Math.max(0,cx-dx),Math.max(0,cy-dy),Math.min(1,cx+dx),Math.min(1,cy+dy)));
    }

    // Give isolated marks half a grid step of clearance on each side.
    // In a crowd the extra margin can cover another person's position.
    void fitMargins(List<Detector.Box> boxes) {
        if(textured) {
            // Avoid expanding tiny marks into a highly textured background.
            // Remove only the provisional one-pixel allowance after suppression.
            for(int i=0;i<boxes.size();i++) {
                Detector.Box a=boxes.get(i);
                float dx=Math.min(.5f/w,.1f*(a.right-a.left));
                float dy=Math.min(.5f/h,.1f*(a.bottom-a.top));
                boxes.set(i,new Detector.Box(a.kind,a.score,a.left+dx,a.top+dy,a.right-dx,a.bottom-dy));
            }
            return;
        }
        int close=0;
        for(Detector.Box a:boxes) {
            float span=.5f*((a.right-a.left)*w+(a.bottom-a.top)*h);
            float radius=6*span;
            for(Detector.Box b:boxes) {
                if(a==b) continue;
                float dx=.5f*(a.left+a.right-b.left-b.right)*w;
                float dy=.5f*(a.top+a.bottom-b.top-b.bottom)*h;
                if(dx*dx+dy*dy<radius*radius) {close++;break;}
            }
        }
        boolean crowd=close>=(stable?8:4) && 2*close>=boxes.size();
        if(crowd && !stable) return;
        for(int i=0;i<boxes.size();i++) {
            Detector.Box a=boxes.get(i);
            float width=(a.right-a.left)*w,height=(a.bottom-a.top)*h;
            // Small isolated boxes are sensitive to subcell rounding. Soften
            // size variation near the 14-pixel anchor, leaving large boxes alone.
            float blend=stable?.5f*unit((18-.5f*(width+height))/6):0;
            float dx=(crowd?-.09f*width:4+blend*(10-width))/(2*w);
            float dy=(crowd?-.16f*height:4+blend*(10-height))/(2*h);
            boxes.set(i,new Detector.Box(a.kind,a.score,Math.max(0,a.left-dx),Math.max(0,a.top-dy),
                    Math.min(1,a.right+dx),Math.min(1,a.bottom+dy)));
        }
        if(stable && !crowd) {
            // A pair of weak peaks may cover one person after padding.
            for(int i=0;i<boxes.size();i++) {
                for(int j=boxes.size()-1;j>i;j--)
                    if(boxes.get(i).iou(boxes.get(j))>=.34f) boxes.remove(j);
            }
        }
    }
}
