package br.com.ijadrones.larvascan;

/** Move two live observations earlier and return the time on the next pause. */
final class FaceCadence {
    private static final int WINDOW_MS=3500, MAX_ADVANCE_MS=360;
    private long window=-1;
    private int expedited,advanceMs;

    // The five-second display timeout is longer than the entire burst window.
    void onFrameTimeout() {
        window=-1;
        expedited=advanceMs=0;
    }

    long waitMs(FrameAnalyzer.Result result,long capturedAt,long elapsed,int clearMs) {
        int normal=FaceSearch.gapMs(result);
        boolean checking=result.face.candidate();
        if(checking && (window<0 || capturedAt-window>=WINDOW_MS)) {
            window=capturedAt;
            expedited=0;
        }
        long wait=Math.max(150,normal-elapsed-clearMs);
        if(checking && expedited<2) {
            // The original confirmation pace, including the slower-device budget.
            long interval=Math.max(180,4*Math.min(1000,result.ms));
            if(interval<normal) wait=Math.max(65,interval-elapsed-clearMs);

            // Small faces need three readings. Groups of three or four also
            // have a long default gap, even for a well resolved face.
            boolean group=result.boxes.size()>=3;
            // Protect the pilot UI during the most demanding three-frame check.
            boolean fullCheck=result.face.needsThree() && result.boxes.size()==FaceSearch.MAX_FACES;
            if((result.face.needsThree() || group) && result.ms<=120 && elapsed<=(fullCheck?140:165)) {
                long earliest=Math.max(65,Math.max(180,5*result.ms/2)-elapsed-clearMs);
                int advance=(int)Math.min(MAX_ADVANCE_MS-advanceMs,Math.max(0,wait-earliest));
                if(interval<normal || advance>0) expedited++;
                advanceMs+=advance;
                return wait-advance;
            }
            if(interval<normal) expedited++;
        }
        // Recover even after a miss, so a busy scene cannot sustain the faster rate.
        wait+=advanceMs;
        advanceMs=0;
        return wait;
    }
}
