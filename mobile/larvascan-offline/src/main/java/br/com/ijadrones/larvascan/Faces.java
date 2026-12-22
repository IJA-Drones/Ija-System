package br.com.ijadrones.larvascan;

import ai.onnxruntime.*;
import java.nio.*;
import java.util.*;

/** YuNet at width 640. Five landmarks are requested only for an opt-in photo comparison. */
final class Faces implements AutoCloseable {
    private static final int BLOCK=4096;
    static final int SCRATCH_SIZE=3*BLOCK;
    private static final String[] PREFIX={"cls_","obj_","bbox_","kps_"};
    private static final int[] CHANNELS={1,1,4,10};
    static final int SEARCH_ROWS=480;
    private static final float DETECT=.70f, CHECK_ONLY=.30f;
    private Detector.Box possiblePeer;
    private final int rows;
    private int previousEnd;
    private final Map<String,OnnxTensor> inputs;
    private final Map<String,OnnxTensor> boxesOnly=new LinkedHashMap<>();
    private final Map<String,OnnxTensor> withPoints=new LinkedHashMap<>();
    private final FloatBuffer[] buffers=new FloatBuffer[12];

    Faces(OnnxTensor input) {
        this(input,Detector.SIZE);
    }

    Faces(OnnxTensor input,int rows) {
        inputs=Collections.singletonMap("input",input);
        this.rows=rows;
        resetPadding();
    }

    // Both tensor shapes share the same memory, but their channel offsets differ.
    void resetPadding() { previousEnd=Detector.SIZE*rows; }

    // Split ARGB into planar BGR in small blocks, reading each color pixel once.
    // A shorter frame must also clear the pixels left by a previous taller photo.
    void prepare(int[] argb,float[] scratch,FloatBuffer pixels) {
        int plane=Detector.SIZE*rows,end=plane;
        while(end>0 && (argb[end-1]&0x00ffffff)==0) end--;
        int count=Math.max(previousEnd,end);
        pixels.clear();
        for(int pos=0;pos<count;pos+=BLOCK) {
            int size=Math.min(BLOCK,count-pos);
            for(int i=0;i<size;i++) {
                int rgb=argb[pos+i];
                scratch[i]=rgb&255;
                scratch[BLOCK+i]=(rgb>>>8)&255;
                scratch[2*BLOCK+i]=(rgb>>>16)&255;
            }
            for(int c=0;c<3;c++) {
                pixels.position(c*plane+pos);
                pixels.put(scratch,c*BLOCK,size);
            }
        }
        pixels.rewind();
        previousEnd=end;
    }

    // The first nine tensors are shared. Allocate the three landmark planes only
    // if comparison is requested, and never read them on a detection-only pass.
    private void allocate(int count) throws OrtException {
        OrtEnvironment env=OrtEnvironment.getEnvironment();
        for(int i=withPoints.size();i<count;i++) {
            int stride=8<<(i%3),grid=Detector.SIZE/stride,points=grid*(rows/stride);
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
        possiblePeer=null;
        withPoints.clear();
        boxesOnly.clear();
    }

    private static float clip(float p) {return Math.min(1f,Math.max(0f,p));}

    private List<Detector.Box> decode(int width,int height,boolean usePoints) {
        double ratio=Detector.SIZE/(double)Math.max(width,height);
        int w=Math.max(1,(int)(ratio*width)),h=Math.max(1,(int)(ratio*height));
        List<Detector.Box> boxes=new ArrayList<>();
        for(int k=0;k<3;k++) {
            int stride=8<<k,grid=Detector.SIZE/stride,points=grid*(rows/stride);
            FloatBuffer cls=buffers[k],obj=buffers[k+3],offsets=buffers[k+6];
            FloatBuffer marks=usePoints?buffers[k+9]:null;
            for(int i=0;i<points;i++) {
                float score=(float)Math.sqrt(clip(cls.get(i))*clip(obj.get(i)));
                if(!(score>=(usePoints?CHECK_ONLY:DETECT))) continue;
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
        List<Detector.Box> kept=Detector.suppress(boxes,.3f,24);
        possiblePeer=separatePeer(kept,width,height);
        return kept;
    }

    // NMS is score ordered. Keep the highest scoring distinct, large proposal
    // below the display threshold for a veto only. Never expose it as a match.
    static Detector.Box separatePeer(List<Detector.Box> kept,int width,int height) {
        Detector.Box peer=null;
        for(int i=kept.size()-1;i>=0;i--) {
            Detector.Box b=kept.get(i);
            if(b.score>=DETECT) break;
            kept.remove(i);
            if(b.score<CHECK_ONLY || FaceVerifier.size(b,width,height)<40) continue;
            boolean overlap=false;
            for(Detector.Box other:kept) {
                if(other.score<DETECT) break;
                float x=(other.left+other.right)/2,y=(other.top+other.bottom)/2;
                if(x>=b.left && x<=b.right && y>=b.top && y<=b.bottom) {overlap=true;break;}
            }
            if(!overlap) peer=b;
        }
        return peer;
    }

    // Only for a sub-threshold proposal that conflicts with a strong match.
    // Sample the interior of the unpadded detector image. A clipped patch or
    // a patch near the UI edge cannot safely be dismissed as background.
    static boolean lowTexture(int[] pixels,Detector.Box b,int width,int height) {
        if(!(b.left>=.05f && b.top>=.05f && b.right<=.95f && b.bottom<=.95f)) return false;
        double scale=Detector.SIZE/(double)Math.max(width,height);
        int w=(int)(width*scale),h=(int)(height*scale),detailed=0;
        for(int j=0;j<10;j++) {
            int y=(int)(h*(b.top+(b.bottom-b.top)*(.14f+.08f*j)));
            for(int i=0;i<10;i++) {
                int x=(int)(w*(b.left+(b.right-b.left)*(.14f+.08f*i)));
                if(x<=0 || y<=0 || x>=w-1 || y>=h-1) return false;
                int k=y*Detector.SIZE+x;
                int dx=light(pixels[k+1])-light(pixels[k-1]);
                int dy=light(pixels[k+Detector.SIZE])-light(pixels[k-Detector.SIZE]);
                if(Math.min(Math.abs(dx),Math.abs(dy))>=5 && ++detailed>=35) return false;
            }
        }
        return true;
    }
    private static int light(int c) {return (((c>>16)&255)+2*((c>>8)&255)+(c&255))>>2;}

    Detector.Box takePossiblePeer() {
        Detector.Box peer=possiblePeer;
        possiblePeer=null;
        return peer;
    }
}
