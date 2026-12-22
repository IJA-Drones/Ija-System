package br.com.ijadrones.larvascan;

import ai.onnxruntime.*;
import java.io.Closeable;
import java.nio.*;
import java.util.*;

/** One active session. All calls, including close, run on the same worker. */
final class Detector implements Closeable {
    static final int SIZE = 640, PLANE = SIZE * SIZE;
    static final int WATER=0, NEAR=1, SHALLOW=2, LARVAE=3, PEOPLE=4, FACES=5, CARS=6;
    static final int PERSON_BOX=3, CAR_BOX=5;
    static final int BOTH=0,WATER_ONLY=1,CONTAINERS_ONLY=2;
    static final int[] DISPLAY_ORDER={WATER,LARVAE,NEAR,SHALLOW,PEOPLE,CARS,FACES};
    // Experimental screening threshold only for the main water model's "possivel_acumulo" class.
    private static final float POSSIBLE_CONTAINER=.12f;
    static boolean nano(int stage) {return stage==PEOPLE || stage==CARS;}
    static boolean directOnnx(int stage) {return nano(stage) || stage==FACES;}
    static final String[] TITLES = {"Água", "Aproximação", "Água rasa", "Larvas", "Pessoas", "Rostos", "Carros"};
    static final String[] FILES = {"areas", "aproximacao", "agua-rasa", "larvas", "pessoas", "rostos", "pessoas"};
    static final String[] LABELS = {"Água visível", "Recipiente?", "Larva?", "Pessoa", "Rosto", "Carro"};
    static final class Box {
        final int kind;
        final float score, left, top, right, bottom;
        final float[] landmarks;
        Box(int k, float p, float x, float y, float r, float b) {
            this(k,p,x,y,r,b,null);
        }
        Box(int k,float p,float x,float y,float r,float b,float[] points) {
            kind=k; score=p; left=x; top=y; right=r; bottom=b;
            landmarks=points;
        }
        float iou(Box other) {
            float overlap = Math.max(0, Math.min(right,other.right)-Math.max(left,other.left))
                    * Math.max(0, Math.min(bottom,other.bottom)-Math.max(top,other.top));
            return overlap/((right-left)*(bottom-top)
                    +(other.right-other.left)*(other.bottom-other.top)-overlap);
        }
    }

    private final OrtSession session;
    private final OnnxTensor input;
    private final int mode;
    private final Aerial.Outputs aerialOutputs;
    private final Faces faces;
    private final boolean dynamicFaces;
    private Faces wideFaces;
    private Faces currentFaces;

    Box takePossiblePeer() {
        return currentFaces==null?null:currentFaces.takePossiblePeer();
    }
    private OnnxTensor wideInput;
    private final float larvaScore;
    private final FloatBuffer pixels;
    private final float[] channel;

    Detector(byte[] model, int stage, float threshold) throws OrtException {
        this(model,stage,threshold,false);
    }
    Detector(byte[] model, int stage, float threshold,boolean overhead) throws OrtException {
        mode=stage;
        boolean aerial=overhead && nano(mode);
        int edge=nano(mode)?People.SIZE:SIZE;
        int width=aerial?Aerial.WIDTH:edge,height=aerial?Aerial.HEIGHT:edge;
        if(aerial && mode==PEOPLE) {width=AerialPeople.WIDTH;height=AerialPeople.HEIGHT;}
        pixels=ByteBuffer.allocateDirect(width*height*3*4).order(ByteOrder.nativeOrder()).asFloatBuffer();
        channel=new float[mode==FACES?Faces.SCRATCH_SIZE:width*height];
        larvaScore=threshold;
        OrtEnvironment env=OrtEnvironment.getEnvironment();
        env.setTelemetry(false);
        try (OrtSession.SessionOptions options = new OrtSession.SessionOptions()) {
            options.setIntraOpNumThreads(aerial?2:1);
            options.setCPUArenaAllocator(false);
            options.setInterOpNumThreads(1);
            options.setSessionLogLevel(OrtLoggingLevel.ORT_LOGGING_LEVEL_ERROR);
            session = env.createSession(model,options);
        }
        OnnxTensor tensor=null;
        try {
            tensor=OnnxTensor.createTensor(env,pixels,new long[]{1,3,height,width});
            input=tensor;
            aerialOutputs=aerial?new Aerial.Outputs(env,input,mode==PEOPLE):null;
            faces=mode==FACES?new Faces(input):null;
            dynamicFaces=faces!=null && ((TensorInfo)session.getInputInfo().get("input").getInfo()).getShape()[2]<0;
        } catch (OrtException | RuntimeException | Error e) {
            if(tensor!=null) tensor.close();
            session.close(); throw e;
        }
    }

    List<Box> run(int[] argb, int width, int height) throws OrtException {
        return run(argb,width,height,false);
    }
    List<Box> run(int[] argb, int width, int height,boolean centralCrop) throws OrtException {
        return run(argb,width,height,centralCrop,null);
    }
    List<Box> run(int[] argb, int width, int height,boolean centralCrop,VerticalPeople vertical) throws OrtException {
        return run(argb,width,height,centralCrop,vertical,false);
    }
    List<Box> run(int[] argb,int width,int height,boolean centralCrop,VerticalPeople vertical,
                  boolean landmarks) throws OrtException {
        return run(argb,width,height,centralCrop,vertical,landmarks,false);
    }
    List<Box> run(int[] argb,int width,int height,boolean centralCrop,VerticalPeople vertical,
                  boolean landmarks,boolean shortPreview) throws OrtException {
        if (argb.length < pixels.capacity()/3 || width<1 || height<1) throw new IllegalArgumentException();
        if(aerialOutputs!=null) {
            pixels.clear();
            if(mode==PEOPLE) AerialPeople.normalize(argb,channel,pixels);
            else Aerial.normalize(argb,channel,pixels,width,height);
            pixels.rewind();
            return aerialOutputs.decode(session,width,height,vertical);
        }
        if(nano(mode)) {
            pixels.clear();
            People.normalize(argb,channel,pixels);
            pixels.rewind();
            try (OrtSession.Result result=session.run(Collections.singletonMap("input.1",input))) {
                return People.decode(result,width,height,mode,centralCrop);
            }
        }
        if(faces!=null) {
            if(shortPreview && landmarks && dynamicFaces) {
                // Reuse the direct input without creating a second session or resizing the image.
                if(wideInput==null) {
                    FloatBuffer view=pixels.duplicate();
                    view.clear();
                    view.limit(3*SIZE*Faces.SEARCH_ROWS);
                    wideInput=OnnxTensor.createTensor(OrtEnvironment.getEnvironment(),view.slice(),
                            new long[]{1,3,Faces.SEARCH_ROWS,SIZE});
                }
                if(wideFaces==null) wideFaces=new Faces(wideInput,Faces.SEARCH_ROWS);
                currentFaces=wideFaces;
                faces.resetPadding();
                wideFaces.prepare(argb,channel,pixels);
                return wideFaces.run(session,width,height,true);
            }
            if(wideFaces!=null) wideFaces.resetPadding();
            currentFaces=faces;
            faces.prepare(argb,channel,pixels);
            return faces.run(session,width,height,landmarks);
        }
        // The web detector uses planar, unnormalized BGR with padding on the bottom/right.
        pixels.clear();
        for (int shift=0;shift<=16;shift+=8) {
            for (int i=0;i<PLANE;i++) channel[i]=(argb[i] >>> shift) & 255;
            pixels.put(channel);
        }
        pixels.rewind();
        try (OrtSession.Result result=session.run(Collections.singletonMap("images",input))) {
            OnnxTensor out=(OnnxTensor)result.get(0);
            long[] dims=out.getInfo().getShape();
            if (dims.length!=3 || dims[0]!=1 || dims[1]!=8400 || dims[2]!=(mode==3?6:7))
                throw new IllegalStateException("Modelo incompatível");
            return decode(out.getFloatBuffer(),mode,width,height,larvaScore);
        }
    }

    static List<Box> decode(FloatBuffer data,int mode,int w,int h,float larvaThreshold) {
        boolean larvae=mode==3;
        int stride=larvae ? 6:7;
        float ratio=Math.min(SIZE/(float)w,SIZE/(float)h);
        List<Box> candidates=new ArrayList<>();
        for (int i=0; i+stride<=data.limit();i+=stride) {
            for(int j=0;j<stride-5;j++) {
                float score=data.get(i+4)*data.get(i+5+j);
                float min=larvae?larvaThreshold:(j==0 && mode!=NEAR?.22f:.29f);
                if(mode==WATER && j==1) min=POSSIBLE_CONTAINER;
                if (!(score>=min && score<=1)) continue;
                float cx=data.get(i),cy=data.get(i+1),bw=data.get(i+2),bh=data.get(i+3);
                if (!(Math.abs(cx)<Float.MAX_VALUE && Math.abs(cy)<Float.MAX_VALUE
                        && bw<Float.MAX_VALUE && bh<Float.MAX_VALUE)) continue;
                float l=Math.max(0,(cx-bw/2)/ratio), t=Math.max(0,(cy-bh/2)/ratio);
                float r=Math.min(w,(cx+bw/2)/ratio), b=Math.min(h,(cy+bh/2)/ratio);
                if (r-l>=2 && b-t>=2) candidates.add(new Box(larvae?2:j,score,l/w,t/h,r/w,b/h));
            }
        }
        if(mode==WATER) {
            List<Box> water=new ArrayList<>(), structures=new ArrayList<>();
            for(Box b:candidates) (b.kind==0?water:structures).add(b);
            List<Box> boxes=suppress(water,.30f,8);
            boxes.addAll(suppress(structures,.30f,8));
            return boxes;
        }
        return suppress(candidates,larvae?.45f:.30f,larvae?24:8);
    }

    static List<Box> suppress(List<Box> candidates,float overlap,int limit) {
        Collections.sort(candidates,(a,b)->Float.compare(b.score,a.score));
        List<Box> kept=new ArrayList<>();
        next: for(Box candidate:candidates) {
            for(Box other:kept) if(candidate.kind==other.kind &&
                    candidate.iou(other)>=overlap) continue next;
            kept.add(candidate);
            if(kept.size()==limit) break;
        }
        return kept;
    }

    @Override public void close() {
        if(wideFaces!=null) wideFaces.close();
        if(wideInput!=null) wideInput.close();
        if(faces!=null) faces.close();
        if(aerialOutputs!=null) aerialOutputs.close();
        input.close();
        try {session.close();} catch (OrtException ignored) {}
    }
}
