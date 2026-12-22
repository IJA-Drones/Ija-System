package br.com.ijadrones.larvascan;

/** Exact, local comparison of one authorized plate. Never query a registry or compare a fleet hint. */
final class PlateSearch {
    static final String EXTRA="plateTarget";
    final String target;
    private final MatchReport episodes=new MatchReport();
    private long priorFrame=-1,priorAt=-1;
    private boolean confirmed;

    PlateSearch(String value) {
        target=VehicleVision.plate(value);
        if(target.isEmpty()) throw new IllegalArgumentException("Placa inválida");
    }

    void resetReadings() {
        priorFrame=priorAt=-1;
        confirmed=false;
    }

    boolean awaitingSecond(long now) {
        return !confirmed && priorAt>=0 && now>=priorAt && now-priorAt<=10000;
    }

    // Other cars may be sampled in between. A repeated paused frame never counts twice.
    boolean observe(String value,long frame,long now) {
        if(priorAt>=0 && (now-priorAt>10000 || now<priorAt || frame<priorFrame)) resetReadings();
        if(!target.equals(value) || frame<0 || frame==priorFrame) return false;
        confirmed=priorAt>=0;
        priorFrame=frame;
        priorAt=now;
        if(!confirmed) return false;
        return episodes.firstInEpisode(now);
    }
}
