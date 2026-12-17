package br.com.ijadrones.larvascan;

import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.*;
import java.util.*;
import java.util.List;
import java.util.zip.ZipFile;
import javax.imageio.ImageIO;

/** Desktop integration harness; all evaluation frames stay outside the APK. */
public final class VehicleBench {
    static byte[] read(ZipFile apk,String name) throws IOException {
        try(InputStream in=apk.getInputStream(apk.getEntry("assets/"+name))) {return in.readAllBytes();}
    }
    static BufferedImage size(BufferedImage in,int w,int h) {
        BufferedImage dst=new BufferedImage(w,h,BufferedImage.TYPE_INT_RGB);
        Graphics2D g=dst.createGraphics();
        g.setRenderingHint(RenderingHints.KEY_INTERPOLATION,RenderingHints.VALUE_INTERPOLATION_BILINEAR);
        g.drawImage(in,0,0,w,h,null);g.dispose();
        return dst;
    }
    static BufferedImage limit(BufferedImage in,int edge,int area) {
        int w=in.getWidth(),h=in.getHeight();
        double scale=Math.min(1.,Math.min(edge/(double)Math.max(w,h),Math.sqrt(area/((double)w*h))));
        return scale>=1?in:size(in,(int)(w*scale),(int)(h*scale));
    }
    static int[] pixels(BufferedImage in) {
        return in.getRGB(0,0,in.getWidth(),in.getHeight(),null,0,in.getWidth());
    }
    static List<Detector.Box> detect(Detector detector,BufferedImage image,boolean central) throws Exception {
        int w=image.getWidth(),h=image.getHeight();
        double scale=416./Math.max(w,h);
        int sw=(int)(w*scale),sh=(int)(h*scale);
        BufferedImage input=new BufferedImage(416,416,BufferedImage.TYPE_INT_RGB);
        Graphics2D g=input.createGraphics();
        g.drawImage(size(image,sw,sh),(416-sw)/2,(416-sh)/2,null);
        g.dispose();
        return detector.run(pixels(input),w,h,central);
    }
    static List<Detector.Box> candidates(Detector detector,BufferedImage full) throws Exception {
        BufferedImage image=limit(full,640,125000);
        List<Detector.Box> result=detect(detector,image,false);
        int h=image.getHeight(),t=h/4,d=h/2;
        if(result.isEmpty() && h>image.getWidth())
            for(Detector.Box b:detect(detector,image.getSubimage(0,t,image.getWidth(),d),true))
                result.add(new Detector.Box(b.kind,b.score,b.left,(t+d*b.top)/h,b.right,(t+d*b.bottom)/h));
        return result;
    }
    static BufferedImage crop(BufferedImage frame,Detector.Box b) {
        int w=frame.getWidth(),h=frame.getHeight();
        float mx=(b.right-b.left)*.05f,my=(b.bottom-b.top)*.05f;
        int l=Math.max(0,Math.round((b.left-mx)*w)),t=Math.max(0,Math.round((b.top-my)*h));
        int r=Math.min(w,Math.round((b.right+mx)*w)),a=Math.min(h,Math.round((b.bottom+my)*h));
        return limit(frame.getSubimage(l,t,r-l,a-t),720,175000);
    }
    public static void main(String[] args) throws Exception {
        int total=0,match=0,possible=0;
        try(ZipFile apk=new ZipFile(args[0]);
            Detector detector=new Detector(read(apk,"pessoas.onnx"),Detector.CARS,.27f);
            VehicleVision vision=new VehicleVision(name->read(apk,"veiculos/"+name),true)) {
            for(int i=1;i<args.length;i++) {
                File file=new File(args[i]);
                BufferedImage image=ImageIO.read(file);
                boolean catalog=file.getName().startsWith("carval");
                var boxes=candidates(detector,image);
                if(catalog) {
                    var res=vision.analyze(pixels(image),image.getWidth(),image.getHeight());
                    int idx=Integer.parseInt(file.getName().substring(6,file.getName().indexOf('.')));
                    String label=new String(read(apk,"veiculos/catalogo.txt"),"UTF-8").split("\n")[idx];
                    assert res.company==0 && !res.model.isEmpty() && label.startsWith(res.model):label+" "+res.model;
                }
                int exact=0,visual=0;
                for(Detector.Box b:boxes) {
                    assert b.kind==Detector.CAR_BOX;
                    var roi=crop(image,b);
                    if(roi.getWidth()<64 || roi.getHeight()<40) continue;
                    var res=vision.analyze(pixels(roi),roi.getWidth(),roi.getHeight());
                    if(res.company==VehicleVision.MATCH) exact++;
                    if(res.company==VehicleVision.POSSIBLE) visual++;
                    if(catalog) assert res.company==0;
                }
                total++;match+=exact;possible+=visual;
                System.out.println(file.getName()+" boxes="+boxes.size()+" plate="+exact+" visual="+visual);
            }
        }
        System.out.printf("Tested %d, exact %d, possible %d%n",total,match,possible);
    }
}
