package br.com.ijadrones.larvascan;

import ai.onnxruntime.*;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.List;

/** NanoDet-Plus 416. One pass for people (0) or cars and trucks (2 and 7). */
final class People {
    static final int SIZE=416;
    private static final float[] AVG={103.53f,116.28f,123.675f};
    private static final float[] DEV={57.375f,57.12f,58.395f};
    private static final float MIN=.40f;

    static void normalize(int[] argb,float[] scratch,FloatBuffer target) {
        int count=SIZE*SIZE;
        for(int c=0;c<3;c++) {
            int shift=16-8*c;
            for(int i=0;i<count;i++) scratch[i]=(((argb[i]>>>shift)&255)-AVG[c])/DEV[c];
            target.put(scratch,0,count);
        }
    }

    private static float distance(FloatBuffer raw,int index,int stride) {
        float max=Float.NEGATIVE_INFINITY;
        for(int i=0;i<8;i++) max=Math.max(max,raw.get(index+i));
        double denom=0,weighted=0;
        for(int i=0;i<8;i++) {
            double weight=Math.exp(raw.get(index+i)-max);
            denom+=weight;
            weighted+=weight*i;
        }
        return (float)(stride*weighted/denom);
    }

    static List<Detector.Box> decode(OrtSession.Result outputs,int width,int height,int mode,boolean centralCrop) {
        boolean cars=mode==Detector.CARS;
        int kind=cars?Detector.CAR_BOX:Detector.PERSON_BOX;
        if(outputs.size()!=6) throw new IllegalStateException("Saídas do NanoDet");
        double scale=SIZE/(double)Math.max(width,height);
        int w=Math.max(1,(int)(width*scale)),h=Math.max(1,(int)(height*scale));
        int left=(SIZE-w)/2, top=(SIZE-h)/2;
        List<Detector.Box> boxes=new ArrayList<>(),trucks=new ArrayList<>();
        for(int level=0;level<3;level++) {
            int stride=8<<level,side=SIZE/stride,count=side*side;
            OnnxTensor classes=(OnnxTensor)outputs.get(level);
            OnnxTensor offsets=(OnnxTensor)outputs.get(level+3);
            FloatBuffer scores=classes.getFloatBuffer(), dist=offsets.getFloatBuffer();
            if(scores.limit()!=count*80 || dist.limit()!=count*32) throw new IllegalStateException("Dimensões do NanoDet");
            for(int i=0;i<count;i++) {
                // A pickup with a cargo box often scores as a truck. Suppress both together.
                float confidence=cars ? Math.max(scores.get(i*80+2),scores.get(i*80+7)):scores.get(i*80);
                boolean largeTruck=cars && centralCrop && scores.get(i*80+7)>=.25f;
                float truck=cars?scores.get(i*80+7):0;
                if(!((confidence>=MIN || largeTruck || truck>=.22f) && confidence<=1)) continue;
                float cx=(i%side)*stride+(stride-1)*.5f-left;
                float cy=(i/side)*stride+(stride-1)*.5f-top;
                int index=32*i;
                float l=Math.max(0,(cx-distance(dist,index,stride))/w);
                float t=Math.max(0,(cy-distance(dist,index+8,stride))/h);
                float r=Math.min(1,(cx+distance(dist,index+16,stride))/w);
                float b=Math.min(1,(cy+distance(dist,index+24,stride))/h);
                if(truck>=.22f && r-l>=.055f && b-t>=.05f && (r-l)*w<=2.2f*(b-t)*h)
                    trucks.add(new Detector.Box(kind,confidence,l,t,r,b));
                if(confidence<MIN && (!largeTruck || (r-l)<.22f || (b-t)<.32f || (r-l)*(b-t)<.12f)) continue;
                if((r-l)*w>=3 && (b-t)*h>=4) boxes.add(new Detector.Box(kind,confidence,l,t,r,b));
            }
        }
        return withRows(boxes,trucks);
    }

    // Weaker, independent truck proposals are useful when several vehicles sit side by side.
    // Require a row with three distinct cabs, a common ground line and a stronger anchor.
    static List<Detector.Box> withRows(List<Detector.Box> primary,List<Detector.Box> trucks) {
        if(trucks.size()<3) return Detector.suppress(primary,.50f,24);
        List<Detector.Box> distinct=Detector.suppress(trucks,.45f,24);
        java.util.Collections.sort(distinct,(a,b)->Float.compare(a.left,b.left));
        for(int i=0;i<distinct.size();i++) {
            Detector.Box first=distinct.get(i),prev=first;
            float w=first.right-first.left,h=first.bottom-first.top,top=first.top;
            int j=i+1;
            float strongest=first.score;
            for(;j<distinct.size();j++) {
                Detector.Box item=distinct.get(j);
                float iw=item.right-item.left,ih=item.bottom-item.top;
                if(iw<w*.55f || iw>w*1.8f || ih<h*.40f || ih>2.5f*h
                        || Math.abs(item.bottom-first.bottom)>.2f*Math.min(ih,h)
                        || item.left-prev.right<-.22f*iw || item.left-prev.right>.55f*iw) break;
                prev=item;top=Math.min(top,item.top);strongest=Math.max(strongest,item.score);
            }
            if(j-i<3 || strongest<.32f) continue;
            for(int k=i;k<j;k++) {
                Detector.Box item=distinct.get(k);
                if(item.score>=MIN) continue;
                // A pickup proposal may cover just the cab. Include the load above it.
                float upper=Math.max(top,item.bottom-2*(item.bottom-item.top));
                primary.add(new Detector.Box(Detector.CAR_BOX,item.score,item.left,upper,item.right,item.bottom));
            }
            i=j-1;
        }
        return Detector.suppress(primary,.50f,24);
    }
}
