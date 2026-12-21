package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import java.io.Closeable;

/** Per-stream choice of one detector for the next real sample. */
final class AutoPeople implements Closeable {
    enum Profile {
        LIGHT("Leve"), VERTICAL("Vertical"), AERIAL("Aéreo");
        final String label;
        Profile(String label) {this.label=label;}
    }
    static boolean valid(String label) {
        return Profile.LIGHT.label.equals(label) || Profile.VERTICAL.label.equals(label)
                || Profile.AERIAL.label.equals(label);
    }

    private final PeopleScene scene=new PeopleScene();
    private Profile active,airborne,proposal,shape;
    private int votes,misses;
    private boolean close,changed,largeBox;
    private long last,entered,checkedNear,lastVote;

    void reset() {
        active=airborne=proposal=shape=null;
        votes=misses=0;
        close=changed=largeBox=false;
        scene.reset();
    }
    @Override public void close() {scene.close();}

    Profile choose(Bitmap frame,long time) {
        if(active!=null && (time<last || time-last>4000)) reset();
        int movement=scene.update(frame);
        return select(time,scene.perspective(),movement);
    }

    Profile select(long time,Profile perspective,int movement) {
        last=time;
        // Start cheaply. A large person can be completely invisible to both small-object models.
        if(active==null) return use(Profile.LIGHT,time);
        if(active==Profile.LIGHT) {
            if(misses==0 || (close && misses<2)) return active;
            return use(perspective!=null?perspective:airborne!=null?airborne:Profile.VERTICAL,time);
        }
        if(movement>=4) changed=true;
        // Retest near range on a changed scene only, with a cooldown even during a continuous pan.
        if(time-checkedNear>=3500 && time-entered>=1400
                && (largeBox || movement>=25 || (changed && misses>=3))) return use(Profile.LIGHT,time);

        // The active detector biases the shapes it finds. It must not be able
        // to lock itself in against a sustained change of perspective.
        Profile hint=perspective!=null?perspective:shape;
        if(time-lastVote>1200) {votes=0;proposal=null;}
        if(hint==null) return active;
        if(hint==active) {votes=0;proposal=null;return active;}
        lastVote=time;
        if(proposal!=hint) {proposal=hint;votes=0;}
        if(++votes>=3 && time-entered>=1600) return use(hint,time);
        return active;
    }

    private Profile use(Profile next,long time) {
        entered=time;
        active=next;
        if(next==Profile.LIGHT) checkedNear=time;
        else airborne=next;
        proposal=shape=null;
        votes=misses=0;
        close=changed=largeBox=false;
        return next;
    }

    void observe(FrameAnalyzer.Result result,int width,int height) {
        if(result.dark) {votes=0;shape=null;largeBox=false;return;}
        int upright=0,compact=0;
        boolean near=false;
        for(Detector.Box box:result.boxes) {
            float w=box.right-box.left,h=box.bottom-box.top;
            if(h>=.12f || w>=.09f) near=true;
            if(box.score<.45f || w<=0 || h<=0) continue;
            float aspect=(h*height)/(w*width);
            if(aspect>=1.5f) upright++;
            else if(aspect<=1.2f) compact++;
        }
        largeBox=near;
        if(active==Profile.LIGHT && near) close=true;
        boolean hit=active==Profile.LIGHT?near:!result.boxes.isEmpty();
        misses=hit?0:misses+1;
        shape=upright>=3 && upright>2*compact?Profile.AERIAL:
                compact>=3 && compact>2*upright?Profile.VERTICAL:null;
    }
}
