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
    private static final float MIN_MARGIN=.08f;
    private static final float REGULAR_SIZE=52f;
    private static final float DISTANT_SIZE=32f;
    private static final float DISTANT_SIMILARITY=.60f;
    private static final float DISTANT_MARGIN=.12f;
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
    // Least-squares similarity transform, preserving aspect ratio and handedness.
    static Matrix alignment(Detector.Box face,int width,int height,boolean photo) {
        return alignment(face,width,height,photo,false,size(face,width,height));
    }
    // Smaller bystanders may veto a match but can never be selected.
    static Matrix exclusionAlignment(Detector.Box face,int width,int height) {
        return alignment(face,width,height,false,true,size(face,width,height));
    }
    // A lone box can fluctuate by a pixel while the eyes and face area remain clear.
    // Only the distant tier gets this tolerance. Never enlarge a crop or a displayed box.
    static float searchSize(Detector.Box face,int width,int height,boolean alone) {
        float side=size(face,width,height);
        if(!alone || side>=DISTANT_SIZE || side<DISTANT_SIZE-1 || face.score<.88f) return side;
        float area=(face.right-face.left)*width*(face.bottom-face.top)*height;
        return area>=DISTANT_SIZE*DISTANT_SIZE?DISTANT_SIZE:side;
    }
    static Matrix searchAlignment(Detector.Box face,int width,int height,float size) {
        return alignment(face,width,height,false,false,size);
    }
    private static Matrix alignment(Detector.Box face,int width,int height,boolean photo,boolean exclusion,float size) {
        if(face.landmarks==null || face.landmarks.length!=10 || !(face.score>=.80f)) return null;
        // A weaker YuNet detection can only be checked for a competing match.
        boolean marginal=face.score<.85f;
        if(marginal && (!exclusion || size>=DISTANT_SIZE)) return null;
        if(!(size>=(photo?80:exclusion?20:DISTANT_SIZE))) return null;
        float[] p=face.landmarks.clone();
        float x=0,y=0,u=0,v=0;
        for(int i=0;i<10;i+=2) {
            if(!(p[i]>0 && p[i]<1 && p[i+1]>0 && p[i+1]<1)) return null;
            p[i]*=width;
            p[i+1]*=height;
            x+=p[i];y+=p[i+1];
            u+=TEMPLATE[i];v+=TEMPLATE[i+1];
        }
        if(Math.hypot(p[2]-p[0],p[3]-p[1])<(photo?28:exclusion?10:size<REGULAR_SIZE?14:18)) return null;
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
        // Halve the allowed RMS landmark error in either boundary case.
        boolean closeToLimit=size==DISTANT_SIZE && size(face,width,height)<DISTANT_SIZE;
        return squared<=5*(marginal || closeToLimit?9:36)?m:null;
    }

    private void align(Bitmap frame,Matrix transform) {
        aligned.eraseColor(Color.BLACK);
        canvas.drawBitmap(frame,transform,paint);
        aligned.getPixels(pixels,0,EDGE,0,0,EDGE,EDGE);
    }

    // Only the original descriptor survives enrollment. The low-resolution copy
    // tests whether this particular photo still gives consistent features.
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
            double length=Math.sqrt(dot(descriptor,descriptor));
            if(!(length>0 && length<Double.POSITIVE_INFINITY)) throw new IllegalStateException("Vetor facial inválido");
            for(int i=0;i<DIMENSIONS;i++) descriptor[i]/=length;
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
            if(!valid(reference) || !valid(observed)) unreadable=true;
            else if(dot(reference,observed)>=.40f) possibleRival=true;
        }
        FaceSearch.State state() {
            boolean distant=bestSize<REGULAR_SIZE;
            if(best<MIN_SIMILARITY)
                return unreadable?FaceSearch.State.UNCLEAR:FaceSearch.State.DIFFERENT;
            // The original cutoff still vetoes a competing face, including a smaller one.
            if(possibleRival || second>=MIN_SIMILARITY || best-second<(distant?DISTANT_MARGIN:MIN_MARGIN))
                return FaceSearch.State.AMBIGUOUS;
            if(distant && best<DISTANT_SIMILARITY) return FaceSearch.State.UNCLEAR;
            if(unreadable) return FaceSearch.State.UNCLEAR;
            return distant?FaceSearch.State.DISTANT:FaceSearch.State.CANDIDATE;
        }
        int candidate() {
            return state().candidate()?index:-1;
        }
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
