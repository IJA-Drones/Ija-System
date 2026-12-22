package br.com.ijadrones.larvascan;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Mayaku Nano Street FP32. One selected target per inference. */
final class Aerial {
    static final int WIDTH=800, HEIGHT=480, LIMIT=96, PEOPLE_LIMIT=64;
    private static final int CLASSES=22,CAR=4,TRUCK=5,BINS=16;
    private static final float LOGIT_MIN=(float)Math.log(.45/.55);
    private static final float EDGE_MIN=(float)Math.log(.60/.40);
    private static final float VOTE_MIN=(float)Math.log(.20/.80);
    private static final int MAX_VOTES=2*LIMIT;
    // Precompute the exact rounded 0.15 sharpening result once (about 20 KiB).
    private static final float[] SHARP=new float[255*20+1];
    static {
        for(int i=0;i<SHARP.length;i++) SHARP[i]=((i+10)/20)/255f;
    }

    static double fit(int w,int h) {
        return Math.min(WIDTH/(double)w, HEIGHT/(double)h);
    }

    // Recover small roof edges lost in downsampling. Apply 0.15 times the
    // four-neighbour Laplacian while packing RGB, without sharpening the padding.
    static void normalize(int[] pixels,float[] channel,FloatBuffer input,int width,int height) {
        double scale=fit(width,height);
        int w=Math.max(1,(int)Math.round(width*scale)),h=Math.max(1,(int)Math.round(height*scale));
        int x0=(WIDTH-w)/2,y0=(HEIGHT-h)/2;
        for(int shift=16;shift>=0;shift-=8) {
            int i=0;
            for(int y=y0+1;y<y0+h-1 && w>2;y++) {
                int start=y*WIDTH+x0+1,end=start+w-2;
                for(;i<start;i++) channel[i]=((pixels[i]>>shift)&255)/255f;
                for(;i<end;i++) {
                    int center=(pixels[i]>>shift)&255;
                    int neighbours=((pixels[i-1]>>shift)&255)+((pixels[i+1]>>shift)&255)
                            +((pixels[i-WIDTH]>>shift)&255)+((pixels[i+WIDTH]>>shift)&255);
                    channel[i]=SHARP[Math.max(0,Math.min(255*20,32*center-3*neighbours))];
                }
            }
            for(;i<WIDTH*HEIGHT;i++) channel[i]=((pixels[i]>>shift)&255)/255f;
            input.put(channel);
        }
    }

    // Each of the four distances is a distribution over 16 bins in feature units.
    private static float distance(FloatBuffer offsets,int start,int plane,int stride) {
        float max=Float.NEGATIVE_INFINITY;
        for(int i=0;i<BINS;i++) max=Math.max(max,offsets.get(start+i*plane));
        double sum=0,weighted=0;
        for(int i=0;i<BINS;i++) {
            double p=Math.exp(offsets.get(start+i*plane)-max);
            sum+=p;weighted+=i*p;
        }
        return (float)(stride*weighted/sum);
    }

    // One set per detector. ORT writes directly into these buffers, avoiding
    // getFloatBuffer()'s copy of all six feature maps on every frame.
    static final class Outputs implements AutoCloseable {
        private final Map<String,OnnxTensor> inputs;
        private final Map<String,OnnxTensor> pinned=new LinkedHashMap<>();
        private final FloatBuffer[] buffers;
        private final OnnxTensor[] tensors;

        Outputs(OrtEnvironment env,OnnxTensor input,boolean people) throws OrtException {
            inputs=Collections.singletonMap("images",input);
            buffers=new FloatBuffer[people?1:6];
            tensors=new OnnxTensor[buffers.length];
            try {
                for(int i=0;i<buffers.length;i++) {
                    int level=i/2,stride=8<<level;
                    int rows=(people?AerialPeople.HEIGHT:HEIGHT)/stride,cols=(people?AerialPeople.WIDTH:WIDTH)/stride;
                    boolean classes=i%2==0;
                    int channels=people?AerialPeople.CHANNELS:classes?CLASSES:4*BINS;
                    buffers[i]=ByteBuffer.allocateDirect(4*channels*rows*cols)
                            .order(ByteOrder.nativeOrder()).asFloatBuffer();
                    tensors[i]=OnnxTensor.createTensor(env,buffers[i],new long[]{1,channels,rows,cols});
                    pinned.put(people?"people/small":(classes?"cls":"box")+level,tensors[i]);
                }
            } catch(OrtException | RuntimeException | Error e) {
                close();
                throw e;
            }
        }

        List<Detector.Box> decode(OrtSession session,int width,int height,VerticalPeople vertical) throws OrtException {
            try(OrtSession.Result result=session.run(inputs,pinned)) {
                if(result.size()!=buffers.length) throw new IllegalArgumentException("Saídas do detector aéreo");
                if(buffers.length==1) return AerialPeople.decode(buffers[0],width,height,vertical);
                List<Detector.Box> proposals=new ArrayList<>(),votes=new ArrayList<>();
                for(int k=0;k<3;k++)
                    level(proposals,votes,buffers[2*k],buffers[2*k+1],8<<k,width,height);
                List<Detector.Box> cars=distinct(proposals);
                recover(cars,votes,width,height);
                return cars;
            }
        }

        // Pinned tensors belong to the caller, even after Result.close().
        @Override public void close() {
            for(OnnxTensor tensor:tensors) if(tensor!=null) tensor.close();
        }
    }

    // An overhead pickup may produce a second box for the cab, entirely inside
    // the first. IoU alone misses this case. Keep neighbouring vehicles separate.
    static List<Detector.Box> distinct(List<Detector.Box> proposals) {
        List<Detector.Box> result=new ArrayList<>();
        next: for(Detector.Box b:Detector.suppress(proposals,.50f,LIMIT)) {
            float area=(b.right-b.left)*(b.bottom-b.top);
            for(int j=0;j<result.size();j++) {
                Detector.Box a=result.get(j);
                float other=(a.right-a.left)*(a.bottom-a.top);
                float smaller=Math.min(area,other);
                if(smaller<.25f*Math.max(area,other)) continue;
                float w=Math.min(a.right,b.right)-Math.max(a.left,b.left);
                float h=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
                if(w>0 && h>0 && w*h>=.9f*smaller) {
                    if(area>other) result.set(j,b);
                    continue next;
                }
            }
            result.add(b);
        }
        return result;
    }

    // Weak predictions cannot suppress an accepted vehicle or support a chain
    // of new ones. Only add a box when this frame contains both kinds of evidence.
    static void recover(List<Detector.Box> cars,List<Detector.Box> votes,int width,int height) {
        if(cars.size()<3 || cars.size()>=LIMIT || votes.size()<3 || votes.size()>MAX_VOTES) return;
        int strong=0;
        for(Detector.Box car:cars) if(car.score>=.70f) strong++;
        if(strong<3) return;
        Collections.sort(votes,(a,b)->Float.compare(b.score,a.score));
        for(Detector.Box box:votes) {
            if(box.score<.35f || cars.size()>=LIMIT) break;
            // Only rescue complete roofs with a margin of half a box on all sides.
            float dx=(box.right-box.left)*.5f,dy=(box.bottom-box.top)*.5f;
            if(box.left<dx || box.top<dy || 1-box.right<dx || 1-box.bottom<dy) continue;
            if(inGroup(box,cars,width,height) && corroborated(box,votes)) cars.add(box);
        }
    }

    // All three anchors must agree on the same footprint. The votes are
    // ordered by confidence and already meet the 0.20 minimum.
    private static boolean corroborated(Detector.Box box,List<Detector.Box> votes) {
        int matches=0;
        for(Detector.Box other:votes) {
            if(matches==0 && other.score<.30f) return false;
            if(other!=box && box.iou(other)>=.70f && ++matches==2) return true;
        }
        return false;
    }

    // Require three confident vehicles of similar size within eight vehicle
    // lengths and at least one within two. Use pixels to preserve aspect ratio.
    private static boolean inGroup(Detector.Box box,List<Detector.Box> cars,int w,int h) {
        float bw=box.right-box.left,bh=box.bottom-box.top;
        float length=Math.max(bw*w,bh*h);
        boolean adjacent=false;
        int nearby=0;
        for(Detector.Box car:cars) {
            float cw=car.right-car.left,ch=car.bottom-car.top;
            float overlapW=Math.min(box.right,car.right)-Math.max(box.left,car.left);
            float overlapH=Math.min(box.bottom,car.bottom)-Math.max(box.top,car.top);
            if(overlapW>0 && overlapH>0) {
                // Veto IoU above 0.10 and small fragments inside much larger vehicles.
                float overlap=overlapW*overlapH;
                if(overlap>.10f*(bw*bh+cw*ch-overlap) || overlap>=.90f*Math.min(bw*bh,cw*ch)) return false;
            }
            if(car.score<.70f || (nearby>=3 && adjacent)) continue;
            if(Math.max(bw,cw)>1.20f*Math.min(bw,cw) || Math.max(bh,ch)>1.20f*Math.min(bh,ch)) continue;
            float dx=(box.left+box.right-car.left-car.right)*w*.5f;
            float dy=(box.top+box.bottom-car.top-car.bottom)*h*.5f;
            float distance2=dx*dx+dy*dy;
            if(distance2<=4*length*length) adjacent=true;
            if(distance2<=64*length*length) nearby++;
        }
        return nearby>=3 && adjacent;
    }

    static void level(List<Detector.Box> boxes,List<Detector.Box> votes,FloatBuffer classes,FloatBuffer offsets,
                      int stride,int width,int height) {
        int columns=WIDTH/stride,plane=columns*(HEIGHT/stride);
        if(classes.limit()!=CLASSES*plane || offsets.limit()!=4*BINS*plane)
            throw new IllegalArgumentException("Dimensões do detector aéreo");
        double scale=fit(width,height);
        int w=Math.max(1,(int)Math.round(width*scale)),h=Math.max(1,(int)Math.round(height*scale));
        int padX=(WIDTH-w)/2,padY=(HEIGHT-h)/2;
        // Check the winning class before decoding the box.
        anchors: for(int i=0;i<plane;i++) {
            float logit=Math.max(classes.get(i+CAR*plane),classes.get(i+TRUCK*plane));
            if(!(logit>=VOTE_MIN && logit<Float.POSITIVE_INFINITY)) continue;
            if(logit<LOGIT_MIN && votes.size()>MAX_VOTES) continue;
            for(int c=0;c<CLASSES;c++) if(classes.get(i+c*plane)>logit) continue anchors;
            float x=(i%columns+.5f)*stride-padX,y=(i/columns+.5f)*stride-padY;
            int side=BINS*plane;
            float left=Math.max(0,x-distance(offsets,i,plane,stride));
            float top=Math.max(0,y-distance(offsets,i+side,plane,stride));
            float right=Math.min(w,x+distance(offsets,i+2*side,plane,stride));
            float bottom=Math.min(h,y+distance(offsets,i+3*side,plane,stride));
            float bw=right-left,bh=bottom-top;
            // A clipped roof has less context. Require a stronger prediction
            // only at the image boundary, before removing overlapping boxes.
            boolean clipped=left<=1 || top<=1 || right>=w-1 || bottom>=h-1;
            // Ignore narrow slivers at the edge. Keep tiny vehicles, for which
            // a single pixel changes the aspect ratio substantially.
            if((left<=1 || right>=w-1) && bh>20 && bh>3.2f*bw) continue;
            if((top<=1 || bottom>=h-1) && bw>20 && bw>3.2f*bh) continue;
            if(!(bw>=3 && bh>=3)) continue;
            boolean accepted=logit>=(clipped?EDGE_MIN:LOGIT_MIN);
            // Keep one overflow entry to skip recovery on saturated feature maps.
            if(!accepted && votes.size()>MAX_VOTES) continue;
            (accepted?boxes:votes).add(new Detector.Box(Detector.CAR_BOX,(float)(1/(1+Math.exp(-logit))),
                left/w,top/h,right/w,bottom/h));
        }
    }
}
