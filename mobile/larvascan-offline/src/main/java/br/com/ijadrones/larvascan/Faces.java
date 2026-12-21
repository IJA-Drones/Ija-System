package br.com.ijadrones.larvascan;

import ai.onnxruntime.*;
import java.nio.*;
import java.util.*;

/** YuNet at 640x640. Five landmarks are requested only for an opt-in photo comparison. */
final class Faces implements AutoCloseable {
    private static final String[] PREFIX={"cls_","obj_","bbox_","kps_"};
    private static final int[] CHANNELS={1,1,4,10};
    private final Map<String,OnnxTensor> inputs;
    private final Map<String,OnnxTensor> boxesOnly=new LinkedHashMap<>();
    private final Map<String,OnnxTensor> withPoints=new LinkedHashMap<>();
    private final FloatBuffer[] buffers=new FloatBuffer[12];

    Faces(OnnxTensor input) {
        inputs=Collections.singletonMap("input",input);
    }

    // The first nine tensors are shared. Allocate the three landmark planes only
    // if comparison is requested, and never read them on a detection-only pass.
    private void allocate(int count) throws OrtException {
        OrtEnvironment env=OrtEnvironment.getEnvironment();
        for(int i=withPoints.size();i<count;i++) {
            int stride=8<<(i%3),grid=Detector.SIZE/stride,points=grid*grid;
            int channels=CHANNELS[i/3];
            String name=PREFIX[i/3]+stride;
            buffers[i]=ByteBuffer.allocateDirect(4*points*channels).order(ByteOrder.nativeOrder()).asFloatBuffer();
            OnnxTensor tensor=OnnxTensor.createTensor(env,buffers[i],new long[]{1,points,channels});
            withPoints.put(name,tensor);
            if(i<9) boxesOnly.put(name,tensor);
        }
    }

    List<Detector.Box> run(OrtSession session,int width,int height,boolean landmarks) throws OrtException {
        int count=landmarks?12:9;
        if(withPoints.size()<count) allocate(count);
        try(OrtSession.Result result=session.run(inputs,landmarks?withPoints:boxesOnly)) {
            if(result.size()!=count) throw new IllegalStateException("Saídas do YuNet");
            return decode(width,height,landmarks);
        }
    }

    @Override public void close() {
        // Result.close() does not release caller-owned output tensors.
        for(OnnxTensor tensor:withPoints.values()) tensor.close();
        withPoints.clear();
        boxesOnly.clear();
    }

    private static float clip(float p) {return Math.min(1f,Math.max(0f,p));}

    private List<Detector.Box> decode(int width,int height,boolean usePoints) {
        double ratio=Detector.SIZE/(double)Math.max(width,height);
        int w=Math.max(1,(int)(ratio*width)),h=Math.max(1,(int)(ratio*height));
        List<Detector.Box> boxes=new ArrayList<>();
        for(int k=0;k<3;k++) {
            int stride=8<<k,grid=Detector.SIZE/stride,points=grid*grid;
            FloatBuffer cls=buffers[k],obj=buffers[k+3],offsets=buffers[k+6];
            FloatBuffer marks=usePoints?buffers[k+9]:null;
            for(int i=0;i<points;i++) {
                float score=(float)Math.sqrt(clip(cls.get(i))*clip(obj.get(i)));
                if(!(score>=.70f)) continue;
                int p=4*i;
                float x=(i%grid+offsets.get(p))*stride,y=(i/grid+offsets.get(p+1))*stride;
                float hw=(float)Math.exp(offsets.get(p+2))*stride*.5f;
                float hh=(float)Math.exp(offsets.get(p+3))*stride*.5f;
                float left=clip((x-hw)/w),right=clip((x+hw)/w);
                float top=clip((y-hh)/h),bottom=clip((y+hh)/h);
                if(!((right-left)*w>=6 && (bottom-top)*h>=6)) continue;
                float[] landmarks=null;
                if(marks!=null) {
                    landmarks=new float[10];
                    for(int j=0;j<10;j+=2) {
                        landmarks[j]=(i%grid+marks.get(10*i+j))*stride/w;
                        landmarks[j+1]=(i/grid+marks.get(10*i+j+1))*stride/h;
                    }
                }
                boxes.add(new Detector.Box(4,score,left,top,right,bottom,landmarks));
            }
        }
        return Detector.suppress(boxes,.3f,24);
    }
}
