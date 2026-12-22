package br.com.ijadrones.larvascan;

import java.util.Arrays;

/** One voluntary test per session. Only distinct, consecutive samples can raise a cue. */
final class FaceSearch extends android.os.Binder implements java.io.Closeable {
    // MainActivity and LiveService share a process. Pass a local handle, not a photo or vector.
    static final String SESSION="faceSession";
    static final int MAX_FACES=4;
    static final int BASE_GAP_MS=250;
    static final int MOVING_TTL_MS=350;
    // Preserve detail for the 112px face crop without enlarging the YuNet input.
    static double captureScale(int width,int height) {
        boolean shared=VehicleClient.AerialPreview.highResolution();
        return Math.min(1.,Math.min((shared?960.:640.)/width,(shared?540.:360.)/height));
    }
    enum State {
        OFF(""), EMPTY("Buscando · Mostre o rosto de frente"),
        GROUP("Busca pausada · Enquadre até "+MAX_FACES+" rostos"),
        UNCLEAR("Pouco detalhe no rosto · Confira o foco e o enquadramento"),
        AMBIGUOUS("Rostos parecidos · Aproxime a imagem para conferir"),
        DIFFERENT("Buscando · Sem correspondência"),
        CANDIDATE("Verificando semelhança…"),
        DISTANT("Rosto pequeno · Verificando em três quadros…"),
        CAUTIOUS("Conferindo o grupo em três quadros…"),
        REVIEW("Possível correspondência · Confira a imagem");

        final String text;
        State(String text) {this.text=text;}
        boolean needsThree() {return this==DISTANT || this==CAUTIOUS;}
        boolean candidate() {return this==CANDIDATE || needsThree();}
    }

    private final float[] reference;
    private Detector.Box previous;
    private long lastTime;
    private int consecutive;
    private boolean previousNeedsThree;
    private long ambiguousAt=-1;
    FaceSearch(float[] reference) {
        if(!FaceVerifier.valid(reference)) throw new IllegalArgumentException("Referência inválida");
        this.reference=reference;
    }
    float[] reference() {return reference;}
    // Space out samples as the cost of the frame rises. At 2x playback even
    // four faces still fit inside the two-second confirmation window.
    static int gapMs(FrameAnalyzer.Result result) {
        int count=Math.min(MAX_FACES,result.boxes.size());
        int normal=BASE_GAP_MS+200*Math.max(0,count-1);
        // Leave headroom for the pilot app on slow frames, keeping a bounded gap.
        int budget=4*(int)Math.min(210,result.ms);
        return Math.max(normal,budget);
    }
    void reset() {
        previous=null;
        consecutive=0;
        previousNeedsThree=false;
        ambiguousAt=-1;
    }
    FrameAnalyzer.Result observe(FrameAnalyzer.Result result,long time) {
        if(!result.face.candidate()) {
            reset();
            if(result.face==State.AMBIGUOUS) ambiguousAt=time;
            return result;
        }
        // Detection order can change with the score. Check the chosen location each time.
        Detector.Box box=result.boxes.get(result.faceIndex);
        boolean recent=previous!=null && time>lastTime && time-lastTime<=2000;
        boolean continuous=recent && result.shift.overlaps(previous,box);
        // A jump to another person in the group requires a fresh three-frame sequence.
        boolean changed=recent && !continuous && result.boxes.size()>1;
        consecutive=continuous?Math.min(3,consecutive+1):1;
        // A change of size or quality cannot shorten a pending three-frame check.
        boolean confirmed=consecutive>=(result.face.needsThree() || previousNeedsThree?3:2);
        previous=box;
        boolean afterConflict=ambiguousAt>=0 && time>ambiguousAt && time-ambiguousAt<=2000;
        previousNeedsThree=result.face.needsThree() || changed || afterConflict;
        lastTime=time;
        return confirmed?result.withFace(State.REVIEW,result.faceIndex,result.shift):result;
    }
    @Override public void close() {
        reset();
        Arrays.fill(reference,0f);
    }
}
