package br.com.ijadrones.larvascan;

import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Dedicated aerial person detector, with four-pixel subcells at all scales. */
final class AerialPeople {
    static final int WIDTH=1216, HEIGHT=688;
    private static final int COLS=WIDTH/8, PLANE=COLS*(HEIGHT/8);
    private static final float VOTE_LOGIT=(float)Math.log(.30/.70);
    static final int CHANNELS=40;
    private static final float MIN_SUPPORT=1.55f;
    private static final float BOOST=.30f, MAX_SUPPORT=3.8f;

    static double fit(int w,int h) {
        return Math.min(WIDTH/(double)w,HEIGHT/(double)h);
    }

    static void normalize(int[] frame,float[] channel,FloatBuffer target) {
        for(int shift=16;shift>=0;shift-=8) {
            for(int i=0;i<channel.length;i++) channel[i]=((frame[i]>>shift)&255)/255f;
            target.put(channel);
        }
    }

    static List<Detector.Box> decode(FloatBuffer raw,int width,int height) {
        return decode(raw,width,height,null);
    }

    static List<Detector.Box> decode(FloatBuffer raw,int width,int height,VerticalPeople vertical) {
        if(raw.limit()!=CHANNELS*PLANE) throw new IllegalArgumentException("Saída do detector de pessoas");
        double scale=fit(width,height);
        int w=Math.max(1,(int)Math.round(width*scale)),h=Math.max(1,(int)Math.round(height*scale));
        int padX=(WIDTH-w)/2,padY=(HEIGHT-h)/2;
        List<Detector.Box> votes=new ArrayList<>();
        // Two heads share the encoder. Each 8px cell in each head has four
        // subcells with (logit, dx, dy, log width, log height).
        for(int group=0;group<CHANNELS/5;group++) {
            int sub=group%4,start=group*5*PLANE;
            for(int i=0;i<PLANE;i++) {
                int at=start+i;
                float logit=raw.get(at);
                if(!(logit>=VOTE_LOGIT && logit<Float.POSITIVE_INFINITY)) continue;
                float x=(i%COLS)*8+(sub%2)*4+2+4*raw.get(at+PLANE)-padX;
                float y=(i/COLS)*8+(sub/2)*4+2+4*raw.get(at+2*PLANE)-padY;
                float dx=5*(float)Math.exp(raw.get(at+3*PLANE));
                float dy=7*(float)Math.exp(raw.get(at+4*PLANE));
                float l=Math.max(0,x-dx),t=Math.max(0,y-dy),r=Math.min(w,x+dx),b=Math.min(h,y+dy);
                if(!(r-l>2 && b-t>2 && dx<w && dy<h)) continue;
                votes.add(new Detector.Box(Detector.PERSON_BOX,(float)(1/(1+Math.exp(-logit))),l/w,t/h,r/w,b/h));
            }
        }
        List<Detector.Box> boxes=new ArrayList<>();
        fuse(votes,boxes,vertical);
        List<Detector.Box> kept=Detector.suppress(boxes,.40f,Aerial.PEOPLE_LIMIT);
        if(vertical!=null) vertical.fitMargins(kept);
        return kept;
    }

    // Each target can train several subcells. Sum their support, with a cap
    // so a cluster of very weak guesses cannot create a detection on its own.
    static void fuse(List<Detector.Box> votes,List<Detector.Box> result) {
        fuse(votes,result,null);
    }

    static void fuse(List<Detector.Box> votes,List<Detector.Box> result,VerticalPeople vertical) {
        Collections.sort(votes,(a,b)->Float.compare(b.score,a.score));
        int count=Math.min(votes.size(),Aerial.PEOPLE_LIMIT*6);
        for(int i=0;i<count;i++) {
            Detector.Box seed=votes.get(i);
            if(seed==null) continue;
            if(seed.score<(vertical==null?MIN_SUPPORT-BOOST*MAX_SUPPORT:VerticalPeople.MIN_SEED)) break;
            float support=0,sum=0,l=0,t=0,r=0,b=0;
            for(int j=i;j<count;j++) {
                Detector.Box v=votes.get(j);
                if(v==null || seed.iou(v)<.40f) continue;
                votes.set(j,null);
                float weight=v.score*v.score;
                sum+=weight;support+=v.score;
                l+=v.left*weight;t+=v.top*weight;r+=v.right*weight;b+=v.bottom*weight;
            }
            float evidence=seed.score+BOOST*Math.min(support,MAX_SUPPORT);
            if(vertical!=null)
                vertical.accept(result,seed.score,evidence,l/sum,t/sum,r/sum,b/sum);
            else if(evidence>=MIN_SUPPORT)
                result.add(new Detector.Box(Detector.PERSON_BOX,seed.score,l/sum,t/sum,r/sum,b/sum));
        }
    }
}
