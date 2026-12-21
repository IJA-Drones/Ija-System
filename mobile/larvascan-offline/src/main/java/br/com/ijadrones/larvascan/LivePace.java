package br.com.ijadrones.larvascan;

/** Feedback from the previous upload. No extra timers or speed probes on the controller. */
final class LivePace {
    static final int MAX_EDGE=640;
    private static final int BYTES_PER_SECOND=256*1024;
    private final int fastInterval;
    private int level,stress,stable,floor;
    private long next;

    LivePace(boolean withAnalysis) {fastInterval=withAnalysis?125:100;}

    int edge() {return level==0?MAX_EDGE:level==1?544:480;}
    int quality() {return level==2?46:level==0 && fastInterval==125?58:52;}
    void limit(boolean saving,boolean hot) {
        floor=hot?2:saving?1:0;
        if(level<floor) {level=floor;stable=stress=0;}
    }
    int interval() {return level==0?fastInterval:level==1?200:334;}
    long waitMs(long now) {return Math.max(0,next-now);}

    void failed() {
        level=Math.min(2,level+1);
        stable=stress=0;
    }

    // Count the request duration as part of the interval. Throttle large JPEGs
    // proportionally, including the first frame after a change of scene.
    void delivered(long captured,long localMs,long totalMs,int bytes) {
        int period=interval();
        long budget=(bytes*1000L+BYTES_PER_SECOND-1)/BYTES_PER_SECOND;
        boolean expensive=localMs>period/7 || totalMs>period*5/4 || budget>period*5/4;
        if(expensive) {
            stable=0;
            if(++stress>=3 || totalMs>400 || localMs>60) failed();
        } else {
            stress=0;
            int faster=level==2?200:fastInterval;
            if(level>floor && localMs<=faster/9 && totalMs<=faster && budget<=faster) {
                if(++stable>=15) {level--;stable=0;}
            } else stable=0;
        }
        next=captured+Math.max(interval(),budget);
    }
}
