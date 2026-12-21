package br.com.ijadrones.larvascan;

/** Bound preview CPU, upload bandwidth and latency independently of the detector. */
final class LivePace {
    static final int MAX_EDGE=1280, AI_EDGE=960;
    static final int WINDOW=4;
    private static final int BYTES_PER_SECOND=640*1024;
    private static final int[] EDGE={MAX_EDGE,AI_EDGE,800,640,480};
    private static final int[] QUALITY={70,68,64,60,55};
    private static final int[] PERIOD={84,84,100,167,334};
    private static final int[] WITH_AI={100,100,125,200,334};
    private final boolean analysis;
    private int level=1,stress,stable,floor;
    private boolean parallel;
    private long next;

    LivePace(boolean withAnalysis) {analysis=withAnalysis;}

    void negotiate(boolean sequenced) {
        parallel=sequenced;
        level=Math.max(minimum(),1);
        stable=stress=0;
    }

    private int minimum() {return Math.max(floor,parallel?(analysis?1:0):2);}
    int edge() {return EDGE[level];}
    int quality() {return QUALITY[level];}
    void limit(boolean saving,boolean hot) {
        floor=hot?4:saving?3:0;
        if(level<floor) {level=floor;stable=stress=0;}
    }
    int interval() {return (analysis?WITH_AI:PERIOD)[level];}
    long waitMs(long now) {return Math.max(0,next-now);}

    void failed() {
        level=Math.min(EDGE.length-1,level+1);
        stable=stress=0;
    }

    private static long cost(int bytes) {
        return (bytes*1000L+BYTES_PER_SECOND-1)/BYTES_PER_SECOND;
    }

    // Reserve at send time, not on ACK. There is only one encoder, even when
    // multiple HTTPS requests are waiting for the server to answer.
    void sent(long captured,int bytes) {
        next=captured+Math.max(interval(),cost(bytes));
    }

    void delivered(int sentEdge,long localMs,long totalMs,int bytes) {
        if(sentEdge!=edge()) return; // A later frame may have changed the profile.
        int period=interval();
        long budget=cost(bytes);
        int slots=parallel?WINDOW:1;
        boolean expensive=localMs>period/5 || totalMs>period*slots*5/4 || budget>period*5/4;
        if(expensive) {
            stable=0;
            if(++stress>=3 || totalMs>850 || localMs>60) failed();
        } else {
            stress=0;
            if(level<=minimum()) return;
            int faster=(analysis?WITH_AI:PERIOD)[level-1];
            // Leave room for the extra pixels of the next profile. Sustained
            // headroom is required to avoid cycling on a detailed scene.
            if(localMs<=faster/9 && totalMs<=faster*slots && budget*2<=faster) {
                if(++stable>=18) {level--;stable=0;}
            } else stable=0;
        }
    }
}
