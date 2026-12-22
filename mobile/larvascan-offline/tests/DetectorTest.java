package br.com.ijadrones.larvascan;

import java.util.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import java.nio.FloatBuffer;
import java.util.zip.ZipFile;
import javax.imageio.ImageIO;

/** Run using a desktop ONNX Runtime with the same version, with -ea. */
public final class DetectorTest {
    static void checkBoxes() {
        float[] rows={
            160,100,160,100, .8f,.5f,0,
            160,100,160,100, .9f,.6f,.6f,
            150,550,110,50, 1,1,1,
            180,150,3,20, 1,Float.NaN,0,
            Float.NaN,200,60,60, 1,1,1};
        java.util.List<Detector.Box> boxes=Detector.decode(FloatBuffer.wrap(rows),0,1280,720,.27f);
        assert boxes.size()==2;
        assert boxes.get(0).kind==0 && boxes.get(1).kind==1;
        assert Math.abs(boxes.get(0).left-.125f)<1e-6;
        assert Math.abs(boxes.get(0).bottom-300f/720)<1e-6;
        float[] larva={130,170,30,40,.5f,.55f};
        assert Detector.decode(FloatBuffer.wrap(larva),3,640,640,.27f).size()==1;
        assert Detector.decode(FloatBuffer.wrap(larva),3,640,640,.28f).isEmpty();
    }

    public static void main(String[] args) throws Exception {
        checkBoxes();
        try(ZipFile apk=new ZipFile(args[0])) {
            Properties p=new Properties();
            p.load(apk.getInputStream(apk.getEntry("assets/modelos.properties")));
            for(int mode=0;mode<Detector.FILES.length;mode++) {
                String name=Detector.FILES[mode];
                byte[] model=apk.getInputStream(apk.getEntry("assets/"+name+".onnx")).readAllBytes();
                try (Detector engine=new Detector(model,mode,Float.parseFloat(p.getProperty("limiarLarvas")))) {
                    for(int i=1;i<args.length;i++) {
                        boolean positive=new File(args[i]).getName().startsWith("person");
                        boolean people=Detector.nano(mode);
                        boolean car=new File(args[i]).getName().startsWith("car-");
                        if((car && mode!=Detector.CARS) || (positive && mode==Detector.CARS)) continue;
                        if(positive && !Detector.directOnnx(mode)) continue;
                        BufferedImage in=ImageIO.read(new File(args[i]));
                        int size=people?People.SIZE:640;
                        BufferedImage image=new BufferedImage(size,size,BufferedImage.TYPE_INT_RGB);
                        Graphics2D g=image.createGraphics();
                        g.setColor(Detector.directOnnx(mode)?Color.BLACK:new Color(114,114,114));
                        g.fillRect(0,0,size,size);
                        g.setRenderingHint(RenderingHints.KEY_INTERPOLATION,RenderingHints.VALUE_INTERPOLATION_BILINEAR);
                        double scale=(double)size/Math.max(in.getWidth(),in.getHeight());
                        int w=(int)(scale*in.getWidth()),h=(int)(scale*in.getHeight());
                        g.drawImage(in,people?(size-w)/2:0,people?(size-h)/2:0,w,h,null);
                        g.dispose();
                        java.util.List<Detector.Box> boxes=engine.run(image.getRGB(0,0,size,size,null,0,size),in.getWidth(),in.getHeight());
                        for(Detector.Box b:boxes) assert b.left>=0 && b.right<=1 && b.top>=0 && b.bottom<=1;
                        if (Detector.directOnnx(mode)) {
                            if(positive || car) assert !boxes.isEmpty();
                            else assert boxes.isEmpty();
                            for(Detector.Box b:boxes) assert b.kind==(car?Detector.CAR_BOX:people?3:4);
                            if (args[i].endsWith("person000.png")) for(Detector.Box b:boxes) {
                                System.out.printf("box %.2f %.0f %.0f %.0f %.0f%n",b.score,b.left*640,b.top*360,b.right*640,b.bottom*360);
                            }
                        }
                        System.out.println(name+" / "+i+" / "+boxes.size()+" caixas");
                    }
                }
            }
        }
        System.out.println("OK");
    }
}
