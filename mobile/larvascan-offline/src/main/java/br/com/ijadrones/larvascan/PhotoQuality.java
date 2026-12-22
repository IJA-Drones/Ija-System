package br.com.ijadrones.larvascan;

/** One-time checks on the selected photo, never on the camera thread. */
final class PhotoQuality {
    private PhotoQuality() {}

    static void checkPose(Detector.Box face,int width,int height) throws FrameAnalyzer.PhotoError {
        if(face.left<=0 || face.top<=0 || face.right>=1 || face.bottom>=1)
            throw new FrameAnalyzer.PhotoError("O rosto está cortado. Escolha uma foto com o rosto inteiro.");
        if(FaceVerifier.size(face,width,height)<80)
            throw new FrameAnalyzer.PhotoError("Rosto pequeno na foto. Escolha um retrato mais próximo.");
        float[] p=face.landmarks;
        if(p==null || p.length!=10) throw new FrameAnalyzer.PhotoError("Não consegui localizar os olhos. Escolha outra foto.");
        // Measure nose position along the eye line, independent of camera roll.
        float dx=(p[2]-p[0])*width,dy=(p[3]-p[1])*height;
        float baseline=dx*dx+dy*dy;
        if(!(baseline>=28*28)) throw new FrameAnalyzer.PhotoError("Use uma foto mais próxima com os dois olhos visíveis.");
        float nose=((p[4]-p[0])*width*dx+(p[5]-p[1])*height*dy)/baseline;
        if(!(nose>=.20f && nose<=.80f))
            throw new FrameAnalyzer.PhotoError("Rosto de lado. Escolha uma foto de frente com os dois olhos visíveis.");
    }

    // Use the central face in SFace alignment. A bright background or sharp border
    // elsewhere in the photo must not make an unusable reference look good.
    static void checkPixels(int[] pixels) throws FrameAnalyzer.PhotoError {
        int count=0,dark=0,bright=0;
        long sum=0,squared=0,detail=0,near=0,far=0;
        for(int y=32;y<100;y++) for(int x=24;x<88;x++) {
            int i=y*112+x;
            int v=light(pixels[i]);
            if(v<16) dark++;
            if(v>244) bright++;
            sum+=v;
            squared+=v*v;
            int lap=4*v-light(pixels[i-1])-light(pixels[i+1])-light(pixels[i-112])-light(pixels[i+112]);
            detail+=Math.min(32,Math.abs(lap));
            // An enlarged low-resolution portrait has smooth ramps even when
            // the overall contrast and the two descriptors look consistent.
            near+=Math.abs(v-light(pixels[i+1]))+Math.abs(v-light(pixels[i+112]));
            far+=Math.abs(v-light(pixels[i+3]))+Math.abs(v-light(pixels[i+336]));
            count++;
        }
        if(dark*5>count*2) throw new FrameAnalyzer.PhotoError("Rosto muito escuro. Escolha uma foto com mais luz.");
        if(bright*5>count*2) throw new FrameAnalyzer.PhotoError("Rosto claro demais. Evite reflexos e excesso de luz.");
        if(squared*count-sum*sum<100L*count*count)
            throw new FrameAnalyzer.PhotoError("Pouco contraste no rosto. Use uma foto com iluminação uniforme.");
        if(detail<4L*count || 100*near<38*far)
            throw new FrameAnalyzer.PhotoError("Rosto sem nitidez. Escolha uma foto em que os olhos estejam em foco.");
    }
    private static int light(int c) {return (((c>>16)&255)+2*((c>>8)&255)+(c&255))>>2;}
}
