package br.com.ijadrones.larvascan;

import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.SystemClock;
import java.io.Closeable;

/** One cue per nearby sequence, with a minimum of eight seconds between sounds. */
final class LarvaAlert implements Closeable {
    private ToneGenerator tone;
    private long last=-1;
    private boolean active;
    private int empty;
    static boolean present(FrameAnalyzer.Result result) {
        if(result==null || result.dark || result.stage!=Detector.LARVAE) return false;
        for(Detector.Box box:result.boxes) if(box.kind==2) return true;
        return false;
    }
    boolean trigger(FrameAnalyzer.Result result,long now) {
        boolean face=result!=null && result.stage==Detector.FACES && !result.dark
                && result.face==FaceSearch.State.REVIEW;
        if(!present(result) && !face) {
            if(++empty>=2) active=false;
            return false;
        }
        empty=0;
        if(active || (last>=0 && now-last<8000)) return false;
        active=true;last=now;return true;
    }
    void update(FrameAnalyzer.Result result,boolean sound) {
        if(sound && trigger(result,SystemClock.elapsedRealtime())) beep();
    }
    void beep() {
        try {
            if(tone==null) tone=new ToneGenerator(AudioManager.STREAM_MUSIC,65);
            tone.startTone(ToneGenerator.TONE_PROP_BEEP2,300);
        } catch(RuntimeException ignored) {close();}
    }
    public void close() {
        if(tone!=null) {tone.release();tone=null;}
        active=false;empty=0;last=-1;
    }
}
