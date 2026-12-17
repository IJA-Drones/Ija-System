package br.com.ijadrones.larvascan;

import java.io.Closeable;
import java.util.*;
import org.opencv.core.*;
import org.opencv.imgproc.Imgproc;
import org.opencv.video.Video;

/** Auxiliary evidence for the local YOLOX detector. Never returns a box from motion alone. */
final class LarvaRefiner implements Closeable {
    private static final int PATCH=192, ROW=416;
    private static final Size GAUSS=new Size(5,5), LOCAL=new Size(19,19);
    private static final TermCriteria STOP=new TermCriteria(TermCriteria.COUNT|TermCriteria.EPS,18,.0002);
    private final List<Mat> storage=new ArrayList<>();
    private Mat buffer() {Mat m=new Mat();storage.add(m);return m;}
    private final Mat gray=buffer(),anchor=buffer(),newSmall=buffer(),oldSmall=buffer(),aligned=buffer(),
        delta=buffer(),dark=buffer(),avg=buffer(),response=buffer(),mask=buffer(),label=buffer(),
        stats=buffer(),centers=buffer(),motionImage=buffer(),patch=buffer(),transform=buffer();
    private final int[] inner=new int[256],outer=new int[256];
    private final int[] dimensions=new int[5];
    private final List<Region> regions=new ArrayList<>();
    private byte[] luma=new byte[0];
    private float[] diff=new float[0],intensity=new float[0];
    private int[] components=new int[0];
    private int w,h,epoch,stamp=-1;
    private boolean registered;
    private static final class Region {
        int x,y,width,height,u,left,top,size;
        float strength;
        Region(int x,int y,int width,int height,float strength) {
            this.x=x;this.y=y;this.width=width;this.height=height;this.strength=strength;
        }
        int cx() {return x+width/2;}
        int cy() {return y+height/2;}
        Detector.Box box(int w,int h,float score) {
            int margin=Math.max(2,Math.round(Math.max(width,height)*.32f));
            return new Detector.Box(2,score,Math.max(0,x-margin)/(float)w,Math.max(0,y-margin)/(float)h,
                Math.min(w,x+width+margin)/(float)w,Math.min(h,y+height+margin)/(float)h);
        }
    }

    void reset() {stamp=-1;regions.clear();registered=false;}
    void prepare(Mat source,Mat canvas,int imageHeight,int generation,int at) {
        int width=source.cols(),height=source.rows();
        if(width!=w || height!=h || epoch!=generation || at<stamp || at-stamp>850) reset();
        w=width;h=height;epoch=generation;registered=false;regions.clear();
        Imgproc.cvtColor(source,gray,Imgproc.COLOR_BGR2GRAY);
        if(luma.length!=w*h) luma=new byte[w*h];
        gray.get(0,0,luma);
        if(at<0 || w<150 || h<96 || imageHeight>ROW-24) {reset();return;}
        int age=at-stamp;
        if(stamp>=0 && age>=75) {
            try {
                if(align()) {
                    registered=true;
                    propose();
                    fill(canvas);
                }
            } catch(CvException noMatch) {
                // Low texture and scene cuts can make ECC fail. The untreated frame remains valid.
                reset();
            }
        }
        if(stamp<0 || age>=205) {gray.copyTo(anchor);stamp=at;}
    }
    private boolean align() {
        Size small=new Size(w/2,h/2);
        Imgproc.resize(gray,newSmall,small,0,0,Imgproc.INTER_AREA);
        Imgproc.resize(anchor,oldSmall,small,0,0,Imgproc.INTER_AREA);
        transform.create(2,3,CvType.CV_32F);
        float[] m={1,0,0,0,1,0};
        transform.put(0,0,m);
        double quality=Video.findTransformECC(newSmall,oldSmall,transform,Video.MOTION_EUCLIDEAN,STOP);
        if(!(quality>=.925)) return false;
        transform.get(0,0,m);
        if(!(Math.abs(m[1])<.12 && Math.abs(m[2])<w*.06 && Math.abs(m[5])<h*.06)) return false;
        m[2]*=w/small.width;m[5]*=h/small.height;transform.put(0,0,m);
        Imgproc.warpAffine(anchor,aligned,transform,gray.size(),Imgproc.INTER_LINEAR|Imgproc.WARP_INVERSE_MAP,
                Core.BORDER_REPLICATE,Scalar.all(0));
        return true;
    }
    private void propose() {
        Core.subtract(gray,aligned,delta,noMask,CvType.CV_32F);
        Imgproc.GaussianBlur(delta,delta,GAUSS,.9);
        Imgproc.blur(delta,avg,LOCAL);
        Core.subtract(delta,avg,delta);
        gray.convertTo(dark,CvType.CV_32F);
        Imgproc.GaussianBlur(dark,dark,GAUSS,.9);
        Imgproc.blur(dark,avg,LOCAL);
        Core.subtract(avg,dark,dark);
        Core.multiply(delta,Scalar.all(-1),response);
        Core.min(response,dark,response);
        Core.compare(response,Scalar.all(4),mask,Core.CMP_GT);
        int count=Imgproc.connectedComponentsWithStats(mask,label,stats,centers,8,CvType.CV_32S);
        if(count>2800) return;
        if(diff.length!=w*h) {
            diff=new float[w*h];intensity=new float[w*h];components=new int[w*h];
        }
        delta.get(0,0,diff);response.get(0,0,intensity);label.get(0,0,components);
        List<Region> candidates=new ArrayList<>();
        for(int j=1;j<count;j++) {
            stats.get(j,0,dimensions);
            int x=dimensions[0],y=dimensions[1],bw=dimensions[2],bh=dimensions[3],area=dimensions[4];
            int span=Math.max(bw,bh);
            if(area<7 || area>260 || span<5 || span>32 || x<6 || y<6 || x+bw>=w-6 || y+bh>=h-6) continue;
            float sum=0;
            for(int yy=y;yy<y+bh;yy++) for(int xx=x;xx<x+bw;xx++)
                if(components[yy*w+xx]==j) sum+=intensity[yy*w+xx];
            float strength=sum/(float)Math.sqrt(area);
            if(strength<38) continue;
            int cx=x+bw/2,cy=y+bh/2,left=Math.max(0,cx-20),right=Math.min(w,cx+21),
                top=Math.max(0,cy-20),bottom=Math.min(h,cy+21),light=0,other=0;
            for(int yy=top;yy<bottom;yy++) for(int xx=left;xx<right;xx++) {
                float value=diff[yy*w+xx];
                if(value>5) light++;
                if(Math.abs(value)>5) other++;
            }
            float clutter=other/(float)((right-left)*(bottom-top));
            if(light<Math.max(4,area*.08f) || clutter>.45f) continue;
            strength/=1+3*clutter;
            if(strength>=42) candidates.add(new Region(x,y,bw,bh,strength));
        }
        Collections.sort(candidates,(a,b)->Float.compare(b.strength,a.strength));
        outer: for(Region r:candidates) {
            for(Region q:regions) if(Math.hypot(q.cx()-r.cx(),q.cy()-r.cy())<22) continue outer;
            regions.add(r);
            if(regions.size()==3) break;
        }
    }
    private final Mat noMask=buffer();

    // Reuse the previously empty letterbox below a landscape frame. One network pass sees
    // the original image and at most three stabilized, contrast-enhanced differences.
    private void fill(Mat canvas) {
        if(regions.isEmpty()) return;
        delta.convertTo(motionImage,CvType.CV_8U,4,114);
        for(int i=0;i<regions.size();i++) {
            Region r=regions.get(i);
            r.u=16+208*i;
            r.size=Math.min(Math.min(w,h),Math.max(40,5*Math.max(r.width,r.height)));
            r.left=Math.min(w-r.size,Math.max(0,r.cx()-r.size/2));
            r.top=Math.min(h-r.size,Math.max(0,r.cy()-r.size/2));
            Mat crop=motionImage.submat(r.top,r.top+r.size,r.left,r.left+r.size);
            Mat dest=canvas.submat(ROW,ROW+PATCH,r.u,r.u+PATCH);
            try {
                Imgproc.resize(crop,patch,new Size(PATCH,PATCH),0,0,Imgproc.INTER_LINEAR);
                Imgproc.cvtColor(patch,dest,Imgproc.COLOR_GRAY2BGR);
            } finally {dest.release();crop.release();}
        }
    }
    private static int percentile(int[] hist,int size,int percent) {
        int rank=Math.max(1,(size*percent+99)/100);
        for(int i=0;i<hist.length;i++) if((rank-=hist[i])<=0) return i;
        return 255;
    }
    // Compare the body to its immediate background. Bright glints can have high YOLOX scores.
    private boolean plausible(Detector.Box b,float threshold) {
        int x=(int)(b.left*w),y=(int)(b.top*h),r=Math.min(w,(int)(b.right*w)+1),t=Math.min(h,(int)(b.bottom*h)+1);
        int dx=(r-x)/2,dy=(t-y)/2,inside=0,outside=0;
        if(dx<1 || dy<1) return false;
        Arrays.fill(inner,0);Arrays.fill(outer,0);
        int endX=Math.min(w,r+dx),endY=Math.min(h,t+dy);
        for(int yy=Math.max(0,y-dy);yy<endY;yy++) for(int xx=Math.max(0,x-dx);xx<endX;xx++) {
            int gray=luma[yy*w+xx]&255;
            if(xx>=x && xx<r && yy>=y && yy<t) {inner[gray]++;inside++;}
            else {outer[gray]++;outside++;}
        }
        if(outside<6) return false;
        int lo=percentile(outer,outside,5),hi=percentile(outer,outside,95),mid=percentile(outer,outside,50);
        int dip=mid-percentile(inner,inside,5),bright=percentile(inner,inside,95)-mid;
        if(dip<5 || dip<1.05f*bright || dip<.95f*(2+mid-lo) || hi-lo>150) return false;
        return b.score>=threshold || (dip>=12 && dip>=1.7f*bright && dip>=1.5f*(2+mid-lo)
                && hi-lo<=100 && dip+bright>=1.25f*(2+hi-lo));
    }
    // A change may only cover a moving tip. Recover the body from the current image,
    // stopping at the border, another large structure or an unrelated dark patch.
    private Detector.Box silhouette(Region seed,float score) {
        int margin=Math.min(60,Math.max(18,3*Math.max(seed.width,seed.height)));
        int l=Math.max(0,seed.cx()-margin),t=Math.max(0,seed.cy()-margin);
        int right=Math.min(w,seed.cx()+margin),bottom=Math.min(h,seed.cy()+margin);
        Mat piece=dark.submat(t,bottom,l,right);
        try {Core.compare(piece,Scalar.all(10),mask,Core.CMP_GT);} finally {piece.release();}
        int n=Imgproc.connectedComponentsWithStats(mask,label,stats,centers,8,CvType.CV_32S);
        label.get(0,0,components);
        int[] shared=new int[n];
        int best=0;
        for(int y=seed.y;y<seed.y+seed.height;y++) for(int x=seed.x;x<seed.x+seed.width;x++) {
            int id=components[(y-t)*(right-l)+x-l];
            if(id!=0 && ++shared[id]>shared[best]) best=id;
        }
        if(best==0 || shared[best]<6) return null;
        stats.get(best,0,dimensions);
        int x=dimensions[0]+l,y=dimensions[1]+t,bw=dimensions[2],bh=dimensions[3];
        int area=dimensions[4],span=Math.max(bw,bh);
        if(x==l || y==t || x+bw>=right || y+bh>=bottom || span<5 || span>50 ||
                area<9 || area>360 || area>bw*bh*.89f || area>shared[best]*6) return null;
        int pad=Math.max(2,Math.round(span*.10f));
        return new Detector.Box(2,score,Math.max(0,x-pad)/(float)w,Math.max(0,y-pad)/(float)h,
                Math.min(w,x+bw+pad)/(float)w,Math.min(h,y+bh+pad)/(float)h);
    }
    List<Detector.Box> refine(List<Detector.Box> main,float[] scores,float threshold) {
        List<Detector.Box> accepted=new ArrayList<>();
        for(Detector.Box b:main) {
            if(!plausible(b,threshold)) continue;
            if(registered && b.score<threshold) {
                boolean moved=false;
                for(Region r:regions) if(b.iou(r.box(w,h,0))>=.15f) {moved=true;break;}
                if(!moved) continue;
            }
            accepted.add(b);
        }
        if(registered) for(Region r:regions) {
            float confidence=0;
            Detector.Box roi=r.box(w,h,0);
            for(int i=0;i<8400*6;i+=6) {
                float s=scores[i+4]*scores[i+5];
                if(!(s>=Math.max(.30f,threshold) && s<=1 && s>confidence)) continue;
                float x=scores[i],y=scores[i+1],a=scores[i+2],b=scores[i+3];
                if(!(x-a/2>r.u && x+a/2<r.u+PATCH && y-b/2>ROW && y+b/2<ROW+PATCH)) continue;
                float scale=r.size/(float)PATCH;
                float cx=r.left+(x-r.u)*scale,cy=r.top+(y-ROW)*scale;
                if(Math.abs(cx-r.cx())>r.width*.65f || Math.abs(cy-r.cy())>r.height*.65f) continue;
                Detector.Box candidate=new Detector.Box(2,s,(cx-a*scale/2)/w,(cy-b*scale/2)/h,
                    (cx+a*scale/2)/w,(cy+b*scale/2)/h);
                if(candidate.iou(roi)>=.18f) confidence=s;
            }
            if(confidence>0) {
                Detector.Box body=silhouette(r,confidence);
                if(body==null) continue;
                boolean overlap=false;
                for(Detector.Box b:accepted) if(b.iou(body)>.15f || b.iou(roi)>.15f) {overlap=true;break;}
                if(!overlap) accepted.add(body);
            }
        }
        return Detector.suppress(accepted,.40f,24);
    }
    @Override public void close() {for(Mat m:storage) m.release();reset();}
}
