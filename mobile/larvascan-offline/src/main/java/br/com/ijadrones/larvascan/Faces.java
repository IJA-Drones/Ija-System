package br.com.ijadrones.larvascan;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtSession;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/** YuNet at 640x640. Only score and box outputs are requested. */
final class Faces {
    static final Set<String> OUTPUTS=new LinkedHashSet<>();
    static {
        for (String prefix:new String[]{"cls_","obj_","bbox_"}) {
            for(int stride:new int[]{8,16,32}) OUTPUTS.add(prefix+stride);
        }
    }
    private static float clip(float p) {return Math.min(1f,Math.max(0f,p));}

    static List<Detector.Box> decode(OrtSession.Result outputs,int width,int height) {
        double ratio=Detector.SIZE/(double)Math.max(width,height);
        int w=Math.max(1,(int)(ratio*width)),h=Math.max(1,(int)(ratio*height));
        List<Detector.Box> boxes=new ArrayList<>();
        if(outputs.size()!=9) throw new IllegalStateException("Saídas do YuNet");
        for(int k=0;k<3;k++) {
            int stride=8<<k,grid=Detector.SIZE/stride,points=grid*grid;
            FloatBuffer cls=((OnnxTensor)outputs.get(k)).getFloatBuffer();
            FloatBuffer obj=((OnnxTensor)outputs.get(k+3)).getFloatBuffer();
            FloatBuffer offsets=((OnnxTensor)outputs.get(k+6)).getFloatBuffer();
            if(cls.limit()!=points || obj.limit()!=points || offsets.limit()!=4*points)
                throw new IllegalStateException("Dimensões do YuNet");
            for(int i=0;i<points;i++) {
                float score=(float)Math.sqrt(clip(cls.get(i))*clip(obj.get(i)));
                if(!(score>=.70f)) continue;
                int p=4*i;
                float x=(i%grid+offsets.get(p))*stride,y=(i/grid+offsets.get(p+1))*stride;
                float hw=(float)Math.exp(offsets.get(p+2))*stride*.5f;
                float hh=(float)Math.exp(offsets.get(p+3))*stride*.5f;
                float left=clip((x-hw)/w),right=clip((x+hw)/w);
                float top=clip((y-hh)/h),bottom=clip((y+hh)/h);
                if((right-left)*w>=6 && (bottom-top)*h>=6) boxes.add(new Detector.Box(4,score,left,top,right,bottom));
            }
        }
        return Detector.suppress(boxes,.3f,24);
    }
}
