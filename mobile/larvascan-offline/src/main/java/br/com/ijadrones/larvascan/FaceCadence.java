package br.com.ijadrones.larvascan;

/** Short confirmation bursts for live video, only while the candidate needs more evidence. */
final class FaceCadence {
    private long window=-1;
    private int expedited;

    long waitMs(FrameAnalyzer.Result result,long capturedAt,long elapsed,int clearMs) {
        int normal=FaceSearch.gapMs(result);
        int interval=interval(result,capturedAt);
        return Math.max(interval<normal?65:150,interval-elapsed-clearMs);
    }

    int interval(FrameAnalyzer.Result result,long capturedAt) {
        int normal=FaceSearch.gapMs(result);
        if(!result.face.candidate()) return normal;
        if(window<0 || capturedAt-window>=3500) {
            window=capturedAt;
            expedited=0;
        }
        if(expedited>=2) return normal;
        // Respect the four-times-inference budget even with four visible faces.
        long quicker=Math.max(180,4*Math.min(1000,result.ms));
        if(quicker>=normal) return normal;
        expedited++;
        return (int)quicker;
    }
}
