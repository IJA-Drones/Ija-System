package br.com.ijadrones.larvascan;

import java.util.Arrays;
import java.util.List;

/** Sparse background translation between two consecutive candidate frames. */
final class FaceMotion {
    static final class Shift {
        static final Shift NONE=new Shift(0,0);
        final float x,y;
        Shift(float x,float y) {
            if(!(Math.abs(x)<=.1f && Math.abs(y)<=.1f)) throw new IllegalArgumentException("Deslocamento inválido");
            this.x=x;this.y=y;
        }
        boolean moving() {return Math.abs(x)>.015f || Math.abs(y)>.015f;}

        boolean overlaps(Detector.Box before,Detector.Box now) {
            if(before.iou(now)>=.35f) return true;
            if(x==0 && y==0) return false;
            Detector.Box predicted=new Detector.Box(before.kind,before.score,
                    before.left+x,before.top+y,before.right+x,before.bottom+y);
            return predicted.iou(now)>=.35f;
        }
    }

    // Reuse the 640px detector input, ignoring padding and the edges of the pilot UI.
    // Keep just a few hundred background samples, excluding all detected faces.
    private static final int STEP=4,SIDE=Detector.SIZE/STEP,SPACING=4;
    private static final int LIMIT=SIDE/10;
    private final byte[] grid=new byte[SIDE*SIDE];
    private final int[] point=new int[(SIDE/SPACING+1)*(SIDE/SPACING+1)];
    private final byte[] luma=new byte[point.length];
    private final int[] errors=new int[(2*LIMIT+1)*(2*LIMIT+1)];
    private final int[] votes=new int[4],support=new int[4];
    private int width,height,count,mean,exposure;

    void reset() {
        count=0;
        mean=exposure=0;
        Arrays.fill(luma,(byte)0);
    }

    Shift update(int[] pixels,int w,int h,List<Detector.Box> boxes) {
        int cols=w/STEP,rows=h/STEP;
        if(cols<32 || rows<32) {reset();return Shift.NONE;}
        int sum=0;
        for(int y=0;y<rows;y++) {
            for(int x=0;x<cols;x++) {
                int p=y*STEP*Detector.SIZE+x*STEP;
                int value=sample(pixels,p);
                grid[y*SIDE+x]=(byte)value;
                sum+=value;
            }
        }
        // Auto-exposure changes the whole preview. Remove a small global brightness
        // offset for motion estimation only, never for facial similarity.
        int current=sum/(rows*cols);
        exposure=Math.max(-16,Math.min(16,current-mean));
        Shift shift=width==w && height==h && count>=24?estimate(cols,rows,pixels):Shift.NONE;
        width=w;height=h;
        reset();
        mean=current;
        for(int y=rows/6;y<rows-rows/6;y+=SPACING) {
            for(int x=cols/6;x<cols-cols/6;x+=SPACING) {
                int p=y*SIDE+x;
                int gradient=difference(grid[p+1],grid[p-1])+difference(grid[p+SIDE],grid[p-SIDE]);
                if(gradient<8 || insideFace(boxes,(x+.5f)/cols,(y+.5f)/rows)) continue;
                point[count]=p;
                luma[count++]=grid[p];
            }
        }
        Arrays.fill(grid,(byte)0);
        return shift;
    }

    private static int light(int c) {return (((c>>16)&255)+2*((c>>8)&255)+(c&255))>>2;}
    private static int difference(byte a,byte b) {return Math.abs((a&255)-(b&255));}
    private static boolean insideFace(List<Detector.Box> boxes,float x,float y) {
        for(Detector.Box b:boxes)
            if(x>=b.left-.02f && x<=b.right+.02f && y>=b.top-.02f && y<=b.bottom+.02f) return true;
        return false;
    }

    private int error(int i,int offset) {
        return Math.min(36,Math.abs((luma[i]&255)+exposure-(grid[point[i]+offset]&255)));
    }
    private int cost(int offset,int cutoff) {
        // Once a shift exceeds the ambiguity margin, adding nonnegative
        // errors cannot make it win or invalidate a later (lower) minimum.
        int sum=0,i=0;
        while(i<count && sum<=cutoff) {
            int end=Math.min(i+16,count);
            for(;i<end;i++) sum+=error(i,offset);
        }
        return sum;
    }
    private static int sample(int[] pixels,int p) {
        int q=p+2*Detector.SIZE;
        return (light(pixels[p])+light(pixels[p+2])+light(pixels[q])+light(pixels[q+2]))>>2;
    }
    private int refinedError(int[] pixels,int i,int dx,int dy) {
        int p=(point[i]/SIDE*STEP+dy)*Detector.SIZE+point[i]%SIDE*STEP+dx;
        return Math.min(36,Math.abs((luma[i]&255)+exposure-sample(pixels,p)));
    }
    private Shift estimate(int cols,int rows,int[] pixels) {
        int baseline=cost(0,Integer.MAX_VALUE);
        if(baseline<6*count) return Shift.NONE;
        int best=baseline,dx=0,dy=0,k=0;
        int rx=cols/10,ry=rows/10;
        for(int y=-ry;y<=ry;y++) for(int x=-rx;x<=rx;x++) {
            int error=(x==0 && y==0)?baseline:cost(y*SIDE+x,best+count);
            errors[k++]=error;
            if(error<best) {best=error;dx=x;dy=y;}
        }
        // Check half-cell offsets around the best coarse translation. A small
        // displacement between grid points can otherwise break a valid sequence.
        int fineX=dx*STEP,fineY=dy*STEP;
        if(best>=3*count) {
            for(int y=dy*STEP-2;y<=dy*STEP+2;y+=2) for(int x=dx*STEP-2;x<=dx*STEP+2;x+=2) {
                if(Math.abs(x)>rx*STEP || Math.abs(y)>ry*STEP || x==dx*STEP && y==dy*STEP) continue;
                int error=0;
                for(int i=0;i<count;i++) error+=refinedError(pixels,i,x,y);
                if(error<best) {best=error;fineX=x;fineY=y;}
            }
        }
        // Reject cuts, repeated patterns and shifts with little improvement over a still frame.
        if(best>=16*count || 10*best>=7*baseline) return Shift.NONE;
        k=0;
        for(int y=-ry;y<=ry;y++) for(int x=-rx;x<=rx;x++) {
            int error=errors[k++];
            if((Math.abs(x-dx)>1 || Math.abs(y-dy)>1) && error<=best+count) return Shift.NONE;
        }
        // One moving foreground patch cannot establish camera motion.
        Arrays.fill(votes,0);
        Arrays.fill(support,0);
        for(int i=0;i<count;i++) {
            int p=point[i],quadrant=(p%SIDE<cols/2?0:1)+(p/SIDE<rows/2?0:2);
            support[quadrant]++;
            votes[quadrant]+=error(i,0)-refinedError(pixels,i,fineX,fineY);
        }
        int agree=0;
        for(int i=0;i<4;i++) if(support[i]>=5 && votes[i]>3*support[i]) agree++;
        return agree>=3?new Shift(fineX/(float)(cols*STEP),fineY/(float)(rows*STEP)):Shift.NONE;
    }
}
