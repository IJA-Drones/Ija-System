package br.com.ijadrones.larvascan;

import ai.onnxruntime.*;
import android.graphics.*;
import java.io.Closeable;
import java.nio.*;
import java.util.Arrays;
import java.util.Collections;
import java.util.Map;

/** Local comparisons against one reference on the analysis thread. No photo gallery. */
final class FaceVerifier implements Closeable {
    static final int DIMENSIONS=128;
    private static final int EDGE=112;
    private static final int PLANE=EDGE*EDGE;
    // Conservative starting value for a controlled test. This is not a likelihood.
    private static final float MIN_SIMILARITY=.50f;
    private static final float RIVAL_SIMILARITY=.40f;
    private static final float MIN_MARGIN=.08f;
    static final float REGULAR_SIZE=52f;
    static final float DISTANT_SIZE=32f;
    private static final float DISTANT_SIMILARITY=.60f;
    private static final float DISTANT_MARGIN=.12f;
    private static final float CLEARLY_DIFFERENT=.25f;
    private static final float BORDERLINE_MARGIN=.40f;
    private static final float MIN_PEER_SIZE=20, MIN_PEER_CONFIDENCE=.75f;
    private static final double MIN_PEER_EYES=9.5;
    // SFace's five canonical positions, in left-to-right image order.
    private static final float[] TEMPLATE={38.2946f,51.6963f,73.5318f,51.5014f,56.0252f,71.7366f,
            41.5493f,92.3655f,70.7299f,92.2041f};
    private final OrtSession session;
    private final OnnxTensor input;
    private final Map<String,OnnxTensor> inputs;
    private final Bitmap aligned=Bitmap.createBitmap(EDGE,EDGE,Bitmap.Config.ARGB_8888);
    private final Canvas canvas=new Canvas(aligned);
    private final Paint paint=new Paint(Paint.FILTER_BITMAP_FLAG);
    private final int[] pixels=new int[PLANE];
    private final float[] channel=new float[PLANE];
    private final FloatBuffer rgb=ByteBuffer.allocateDirect(PLANE*3*4).order(ByteOrder.nativeOrder()).asFloatBuffer();

    FaceVerifier(byte[] model) throws OrtException {
        try(OrtSession.SessionOptions opts=new OrtSession.SessionOptions()) {
            opts.setIntraOpNumThreads(1);
            opts.setInterOpNumThreads(1);
            opts.setCPUArenaAllocator(false);
            opts.setSessionLogLevel(OrtLoggingLevel.ORT_LOGGING_LEVEL_ERROR);
            session=OrtEnvironment.getEnvironment().createSession(model,opts);
        }
        try {
            input=OnnxTensor.createTensor(OrtEnvironment.getEnvironment(),rgb,new long[]{1,3,EDGE,EDGE});
        } catch(OrtException | RuntimeException | Error e) {
            session.close();
            throw e;
        }
        inputs=Collections.singletonMap("data",input);
    }

    static float size(Detector.Box face,int width,int height) {
        return Math.min((face.right-face.left)*width,(face.bottom-face.top)*height);
    }
    static Matrix alignment(Detector.Box face,int width,int height,boolean photo) {
        float side=size(face,width,height);
        if(!photo) return searchAlignment(face,width,height,side);
        return face.score>=.85f && side>=80?fit(face,width,height,28,6):null;
    }
    // Fast path for ordinary detections. Marginal peers need the stricter geometric check below.
    static boolean canCheckPeer(Detector.Box face,int width,int height) {
        float[] p=face.landmarks;
        if(p==null || p.length!=10 || !(face.score>=MIN_PEER_CONFIDENCE && size(face,width,height)>=MIN_PEER_SIZE))
            return false;
        return Math.hypot(p[2]*width-p[0]*width,p[3]*height-p[1]*height)>=MIN_PEER_EYES;
    }
    // Even an uncertain detection can block an alert. It cannot become a candidate.
    static Matrix weakAlignment(Detector.Box box,int width,int height,int visible) {
        // With just one detection, spend an extra descriptor only if the possible
        // occluded peer has at least the detail used by the 48 px reference check.
        if(visible<1 || visible>=FaceSearch.MAX_FACES || (visible==1 && size(box,width,height)<48)) return null;
        return fit(box,width,height,12,5);
    }
    // Fallback for a group only. The caller requires a higher similarity,
    // a larger margin, and three observations before showing a cue.
    static Matrix groupProbe(Detector.Box box,int w,int h) {
        if(!(box.score>=.70f)) return null;
        float size=size(box,w,h);
        if(size>=DISTANT_SIZE) return fit(box,w,h,13,3.5);
        if(size>=28 && box.score>=.89f) {
            // Eye spacing can fluctuate by a pixel at this scale. Only allow
            // a narrower baseline with a better fit of all five landmarks.
            Matrix m=fit(box,w,h,12,3.0);
            return m!=null?m:fit(box,w,h,10.5,2.5);
        }
        return null;
    }
    static Matrix groupExclusion(Detector.Box box,int w,int h) {
        float side=size(box,w,h);
        if(!(box.score>=.70f && side>=MIN_PEER_SIZE-1)) return null;
        if(side>=MIN_PEER_SIZE) {
            Matrix m=fit(box,w,h,9,box.score>=MIN_PEER_CONFIDENCE?6.5:5);
            if(m!=null) return m;
        }
        return fit(box,w,h,8.5,4);
    }
    // Exclusion crops can veto another face, never qualify as a candidate.
    static Matrix exclusionAlignment(Detector.Box face,int width,int height) {
        float side=size(face,width,height);
        if(!(side>=MIN_PEER_SIZE && face.score>=.80f)) return null;
        if(face.score>=.85f) return fit(face,width,height,10,6);
        return side<DISTANT_SIZE?fit(face,width,height,10,3):null;
    }
    // A larger, well resolved exclusion crop can also be ruled out by a
    // strong relative margin. It cannot be selected for a match.
    static Matrix detailedExclusion(Detector.Box face,int width,int height) {
        float side=size(face,width,height);
        if(!(side>=24 && side<DISTANT_SIZE && face.score>=.80f)) return null;
        return fit(face,width,height,12,6);
    }
    // Fallback crops can only rule out a clearly dissimilar bystander.
    static Matrix borderlineAlignment(Detector.Box face,int width,int height) {
        float side=size(face,width,height);
        if(!(side>=MIN_PEER_SIZE && face.score>=MIN_PEER_CONFIDENCE)) return null;
        if(side>=DISTANT_SIZE) return face.score<.85f?fit(face,width,height,13,4.5):null;
        if(side>=24 && face.score>=.80f) {
            Matrix m=fit(face,width,height,11,6.5);
            if(m!=null) return m;
        }
        return face.score<.85f?fit(face,width,height,MIN_PEER_EYES,4.5):null;
    }
    // The only viable box can fluctuate by a pixel while the eyes and area remain clear.
    // Only the distant tier gets this tolerance. Never enlarge a crop or a displayed box.
    static float searchSize(Detector.Box face,int width,int height,boolean alone) {
        float side=size(face,width,height);
        if(!alone || side>=DISTANT_SIZE || side<DISTANT_SIZE-1 || face.score<.88f) return side;
        float area=(face.right-face.left)*width*(face.bottom-face.top)*height;
        return area>=DISTANT_SIZE*DISTANT_SIZE?DISTANT_SIZE:side;
    }
    static Matrix searchAlignment(Detector.Box face,int width,int height,float size) {
        if(!(size>=DISTANT_SIZE && face.score>=.85f)) return null;
        boolean closeToLimit=size==DISTANT_SIZE && size(face,width,height)<DISTANT_SIZE;
        return fit(face,width,height,size<REGULAR_SIZE?14:18,closeToLimit?3:6);
    }
    // Isolated distant face: allow one pixel of eye jitter only if the box
    // clears the full size requirement and the five landmarks fit very well.
    static Matrix singleAlignment(Detector.Box face,int width,int height) {
        float side=size(face,width,height);
        if(!(side>=DISTANT_SIZE && side<REGULAR_SIZE && face.score>=.90f)) return null;
        return fit(face,width,height,13,2);
    }
    // A second pixel of jitter is allowed only for an isolated face, with
    // stronger similarity and enough area and detail for a 32 px crop.
    static Matrix isolatedAlignment(Detector.Box face,int width,int height) {
        float side=size(face,width,height);
        if(!(side>=DISTANT_SIZE-2 && side<DISTANT_SIZE-1 && face.score>=.88f)) return null;
        float area=(face.right-face.left)*width*(face.bottom-face.top)*height;
        return area>=DISTANT_SIZE*DISTANT_SIZE?fit(face,width,height,15,3.5):null;
    }
    // At most one face in a group may use the original one-pixel tolerance.
    static Matrix groupAlignment(Detector.Box face,int width,int height) {
        float size=searchSize(face,width,height,true);
        if(size>size(face,width,height)) {
            Matrix transform=searchAlignment(face,width,height,size);
            if(transform!=null) return transform;
            return face.score>=.90f?fit(face,width,height,13,2):null;
        }
        return singleAlignment(face,width,height);
    }
    // Least-squares similarity transform. Measure the landmark error in
    // canonical 112x112 pixels so it is independent of source resolution.
    private static Matrix fit(Detector.Box face,int width,int height,double minEyes,double maxRms) {
        if(face.landmarks==null || face.landmarks.length!=10) return null;
        float[] p=face.landmarks.clone();
        float x=0,y=0,u=0,v=0;
        for(int i=0;i<10;i+=2) {
            if(!(p[i]>0 && p[i]<1 && p[i+1]>0 && p[i+1]<1)) return null;
            p[i]*=width;
            p[i+1]*=height;
            x+=p[i];y+=p[i+1];
            u+=TEMPLATE[i];v+=TEMPLATE[i+1];
        }
        if(Math.hypot(p[2]-p[0],p[3]-p[1])<minEyes) return null;
        x/=5;y/=5;u/=5;v/=5;
        float a=0,b=0,den=0;
        for(int i=0;i<10;i+=2) {
            float dx=p[i]-x,dy=p[i+1]-y,du=TEMPLATE[i]-u,dv=TEMPLATE[i+1]-v;
            a+=dx*du+dy*dv;
            b+=dx*dv-dy*du;
            den+=dx*dx+dy*dy;
        }
        a/=den;b/=den;
        Matrix m=new Matrix();
        m.setValues(new float[]{a,-b,u-a*x+b*y,b,a,v-b*x-a*y,0,0,1});
        m.mapPoints(p);
        double squared=0;
        for(int i=0;i<10;i++) {
            double delta=p[i]-TEMPLATE[i];
            squared+=delta*delta;
        }
        return squared<=5*maxRms*maxRms?m:null;
    }

    private void align(Bitmap frame,Matrix transform) {
        aligned.eraseColor(Color.BLACK);
        canvas.drawBitmap(frame,transform,paint);
        aligned.getPixels(pixels,0,EDGE,0,0,EDGE,EDGE);
    }

    // Check the quality of the original before computing the scale-adjusted reference.
    float[] reference(Bitmap frame,Matrix transform) throws OrtException,FrameAnalyzer.PhotoError {
        Bitmap small=null;
        float[] original=null,probe=null;
        try {
            align(frame,transform);
            PhotoQuality.checkPixels(pixels);
            original=encode();
            small=Bitmap.createScaledBitmap(aligned,48,48,true);
            canvas.drawBitmap(small,null,new Rect(0,0,EDGE,EDGE),paint);
            aligned.getPixels(pixels,0,EDGE,0,0,EDGE,EDGE);
            probe=encode();
            if(dot(original,probe)<DISTANT_SIMILARITY)
                throw new FrameAnalyzer.PhotoError("O rosto perde detalhes quando a foto é reduzida. Use um retrato frontal mais nítido.");
            float[] reference=original;
            original=null;
            return reference;
        } finally {
            if(original!=null) Arrays.fill(original,0f);
            if(probe!=null) Arrays.fill(probe,0f);
            if(small!=null) small.recycle();
            clearInput();
        }
    }

    float[] describe(Bitmap frame,Matrix transform) throws OrtException {
        try {
            align(frame,transform);
            return encode();
        } finally {clearInput();}
    }

    void consider(Bitmap frame,Matrix transform,float[] target,Ranking ranking,int index,float size) throws OrtException {
        float[] observed=describe(frame,transform);
        try {ranking.consider(index,target,observed,size);}
        finally {Arrays.fill(observed,0f);}
    }

    private float[] encode() throws OrtException {
        rgb.clear();
        for(int shift=16;shift>=0;shift-=8) {
            for(int i=0;i<PLANE;i++) channel[i]=(pixels[i]>>>shift)&255;
            rgb.put(channel);
        }
        rgb.flip();
        try(OrtSession.Result result=session.run(inputs)) {
            FloatBuffer raw=((OnnxTensor)result.get(0)).getFloatBuffer();
            if(raw.remaining()!=DIMENSIONS) throw new IllegalStateException("Saída facial inválida");
            float[] descriptor=new float[DIMENSIONS];
            raw.get(descriptor);
            normalize(descriptor);
            return descriptor;
        }
    }
    private void clearInput() {
        aligned.eraseColor(Color.BLACK);
        Arrays.fill(pixels,0);
        Arrays.fill(channel,0f);
        rgb.clear();
        for(int c=0;c<3;c++) rgb.put(channel);
    }

    // Only the two highest scores are needed. Never keep a second face descriptor.
    static final class Ranking {
        private double best=-2,second=-2;
        private int index=-1;
        private float bestSize;
        private boolean unreadable,possibleRival;
        void consider(int box,float[] reference,float[] observed,float size) {
            if(!valid(reference) || !valid(observed)) {
                unreadable=true;
                return;
            }
            if(!(size>=DISTANT_SIZE)) {exclude(reference,observed);return;}
            double score=dot(reference,observed);
            if(score>best) {
                second=best;
                best=score;
                bestSize=size;
                index=box;
            } else if(score>second) second=score;
        }
        void exclude(float[] reference,float[] observed) {
            exclude(reference,observed,false);
        }
        void exclude(float[] reference,float[] observed,boolean borderline) {
            exclude(reference,observed,borderline,false);
        }
        void exclude(float[] reference,float[] observed,boolean borderline,boolean precise) {
            if(!valid(reference) || !valid(observed)) {unreadable=true;return;}
            double score=dot(reference,observed);
            if(score>=RIVAL_SIMILARITY) possibleRival=true;
            else if(borderline) {
                boolean clear=score<CLEARLY_DIFFERENT && best-score>=BORDERLINE_MARGIN;
                boolean separated=precise && score<.30f && best-score>=.50f;
                if(!clear && !separated) unreadable=true;
            }
        }
        boolean ambiguousPair() {
            return best>=MIN_SIMILARITY && second>=RIVAL_SIMILARITY;
        }
        boolean canTryGroup() {
            return best<RIVAL_SIMILARITY && !unreadable && !possibleRival;
        }
        boolean decisive() {
            return strongMatch() && best-second>=BORDERLINE_MARGIN;
        }
        boolean conflictsWithPeer(float[] target,float[] observed,float confidence) {
            return conflictsWithPeer(target,observed,confidence,false);
        }
        boolean conflictsWithPeer(float[] target,float[] observed,float confidence,boolean smallSoloPeer) {
            if(!valid(observed) || !valid(target)) return true;
            double score=dot(target,observed);
            if(confidence<.50f) return score>=(smallSoloPeer?.20:.15) || best-score<BORDERLINE_MARGIN;
            boolean clear=score<CLEARLY_DIFFERENT && best-score>=BORDERLINE_MARGIN;
            boolean separated=decisive() && score<.30f && best-score>=.50f;
            return !clear && !separated;
        }
        // Even a low-texture region must veto if it resembles the reference.
        boolean clearAgainst(float[] target,float[] observed) {
            if(!decisive() || !valid(target) || !valid(observed)) return false;
            double score=dot(target,observed);
            return score<RIVAL_SIMILARITY && best-score>=BORDERLINE_MARGIN;
        }
        boolean strongMatch() {
            return best>=.70f;
        }
        boolean allDissimilar() {
            return index>=0 && best<CLEARLY_DIFFERENT && !unreadable && !possibleRival;
        }
        FaceSearch.State state() {
            boolean distant=bestSize<REGULAR_SIZE;
            if(best<MIN_SIMILARITY)
                return unreadable?FaceSearch.State.UNCLEAR:FaceSearch.State.DIFFERENT;
            // Use the same veto for regular faces and exclusion-only crops.
            if(possibleRival || ambiguousPair() || best-second<(distant?DISTANT_MARGIN:MIN_MARGIN))
                return FaceSearch.State.AMBIGUOUS;
            if(distant && best<DISTANT_SIMILARITY) return FaceSearch.State.UNCLEAR;
            if(unreadable) return FaceSearch.State.UNCLEAR;
            return distant?FaceSearch.State.DISTANT:FaceSearch.State.CANDIDATE;
        }
        int candidate() {
            return state().candidate()?index:-1;
        }
    }
    // Never let a poor synthetic view move the reference away from the photo.
    static boolean consistent(float[] original,float[] view) {
        return valid(original) && valid(view) && dot(original,view)>=DISTANT_SIMILARITY;
    }
    static void normalize(float[] descriptor) {
        double length=Math.sqrt(dot(descriptor,descriptor));
        if(!(length>0 && length<Double.POSITIVE_INFINITY)) throw new IllegalStateException("Vetor facial inválido");
        for(int i=0;i<DIMENSIONS;i++) descriptor[i]/=length;
    }
    static boolean valid(float[] descriptor) {
        return descriptor!=null && descriptor.length==DIMENSIONS && Math.abs(dot(descriptor,descriptor)-1)<.001;
    }
    private static double dot(float[] a,float[] b) {
        double sum=0;
        for(int i=0;i<DIMENSIONS;i++) sum+=a[i]*b[i];
        return sum;
    }
    @Override public void close() {
        aligned.recycle();
        input.close();
        try {session.close();} catch(OrtException ignored) {}
    }
}
