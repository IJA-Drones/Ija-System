package br.com.ijadrones.larvascan;

import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import javax.imageio.ImageIO;

/** CPU-only benchmark for paired Songdo image/YOLO files. Width 800 selects the aerial model. */
public final class AerialBench {
    private static void draw(BufferedImage src,BufferedImage dst,int width,int height,Color background) {
        int w=dst.getWidth(),h=dst.getHeight();
        Graphics2D g=dst.createGraphics();
        try {
            if(background!=null) {
                g.setColor(background);
                g.fillRect(0,0,w,h);
            }
            g.setRenderingHint(RenderingHints.KEY_INTERPOLATION,RenderingHints.VALUE_INTERPOLATION_BILINEAR);
            g.drawImage(src,(w-width)/2,(h-height)/2,width,height,null);
        } finally {g.dispose();}
    }

    private static BufferedImage scaled(BufferedImage src,int maxWidth,boolean rgb565) {
        int width=Math.min(src.getWidth(),maxWidth);
        if(width==src.getWidth() && !rgb565) return src;
        int height=Math.max(1,Math.round(src.getHeight()*((float)width/src.getWidth())));
        BufferedImage dest=new BufferedImage(width,height,
                rgb565?BufferedImage.TYPE_USHORT_565_RGB:BufferedImage.TYPE_INT_RGB);
        draw(src,dest,width,height,null);
        return dest;
    }

    // Match FrameAnalyzer's centering and model-specific rounding.
    private static int[] letterbox(BufferedImage src,boolean aerial) {
        int w=src.getWidth(),h=src.getHeight();
        int tw=aerial?Aerial.WIDTH:People.SIZE,th=aerial?Aerial.HEIGHT:People.SIZE;
        double scale=aerial?Aerial.fit(w,h):People.SIZE/(double)Math.max(w,h);
        int sw=aerial?(int)Math.round(w*scale):(int)(w*scale);
        int sh=aerial?(int)Math.round(h*scale):(int)(h*scale);
        BufferedImage input=new BufferedImage(tw,th,BufferedImage.TYPE_INT_RGB);
        draw(src,input,Math.max(1,sw),Math.max(1,sh),aerial?new Color(114,114,114):Color.BLACK);
        return input.getRGB(0,0,tw,th,null,0,tw);
    }

    static List<Detector.Box> targets(Path image) throws IOException {
        return targets(image,Detector.CARS);
    }

    static List<Detector.Box> targets(Path image,int stage) throws IOException {
        String name=image.getFileName().toString();
        Path labels=image.resolveSibling(name.substring(0,name.lastIndexOf('.'))+".txt");
        List<Detector.Box> boxes=new ArrayList<>();
        for(String line:Files.readAllLines(labels)) {
            if(line.isBlank()) continue;
            String[] f=line.trim().split("\\s+");
            if(f.length!=5) throw new IOException("Invalid YOLO box in "+labels+": "+line);
            // Songdo uses car/van (0) and truck (2). People fixtures use only person (0).
            int kind=Integer.parseInt(f[0]);
            if(kind!=0 && !(stage==Detector.CARS && kind==2)) continue;
            float x=Float.parseFloat(f[1]),y=Float.parseFloat(f[2]);
            float dx=Float.parseFloat(f[3])/2,dy=Float.parseFloat(f[4])/2;
            int label=stage==Detector.PEOPLE?Detector.PERSON_BOX:Detector.CAR_BOX;
            boxes.add(new Detector.Box(label,1,x-dx,y-dy,x+dx,y+dy));
        }
        return boxes;
    }

    // Match each prediction in confidence order to the best remaining target in its frame.
    static int matches(List<Detector.Box> predictions,List<Detector.Box> targets) {
        List<Detector.Box> ordered=new ArrayList<>(predictions);
        ordered.sort((a,b)->Float.compare(b.score,a.score));
        boolean[] used=new boolean[targets.size()];
        int count=0;
        for(Detector.Box box:ordered) {
            int best=-1;
            float overlap=.50f;
            for(int i=0;i<targets.size();i++) {
                if(used[i]) continue;
                float iou=box.iou(targets.get(i));
                if(iou>=overlap) {overlap=iou;best=i;}
            }
            if(best>=0) {used[best]=true;count++;}
        }
        return count;
    }

    public static void main(String[] args) throws Exception {
        if(args.length<2 || args.length>3)
            throw new IllegalArgumentException("AerialBench <model.onnx> <Songdo directory> [width: 471 NanoDet, 800 aerial]");
        int width=args.length==3?Integer.parseInt(args[2]):471;
        if(width<1) throw new IllegalArgumentException("Width must be positive");
        boolean aerial=width==Aerial.WIDTH;
        List<Path> images;
        try(var paths=Files.list(Path.of(args[1]))) {
            images=paths.filter(Files::isRegularFile)
                    .filter(p->p.getFileName().toString().matches("(?i).*\\.(jpe?g|png)")).sorted().toList();
        }
        if(images.isEmpty()) throw new IOException("No images in "+args[1]);
        long[] times=new long[images.size()];
        int tp=0,fp=0,fn=0;
        try(Detector detector=new Detector(Files.readAllBytes(Path.of(args[0])),Detector.CARS,.27f,aerial)) {
            for(int i=0;i<images.size();i++) {
                Path path=images.get(i);
                BufferedImage source=ImageIO.read(path.toFile());
                if(source==null) throw new IOException("Cannot read "+path);
                // 16:9 capture -> 1280x720 -> 471x265 or 800x450 (RGB565) -> model input.
                BufferedImage capture=scaled(source,1280,false);
                BufferedImage preview=scaled(capture,width,aerial);
                int w=preview.getWidth(),h=preview.getHeight();
                int[] pixels=letterbox(preview,aerial);
                List<Detector.Box> expected=targets(path);
                if(i==0) for(int j=0;j<4;j++) detector.run(pixels,w,h);
                long start=System.nanoTime();
                List<Detector.Box> predictions=detector.run(pixels,w,h);
                times[i]=System.nanoTime()-start;
                int hits=matches(predictions,expected);
                tp+=hits;
                fp+=predictions.size()-hits;
                fn+=expected.size()-hits;
            }
        }
        Arrays.sort(times);
        double p50=(times[(times.length-1)/2]+times[times.length/2])/2e6;
        System.out.printf(Locale.ROOT,
                "%s frames=%d maxWidth=%d IoU>=0.50 TP=%d FP=%d FN=%d precision=%.2f%% recall=%.2f%% run_p50=%.2fms%n",
                args[0],images.size(),width,tp,fp,fn,100.*tp/Math.max(1,tp+fp),100.*tp/Math.max(1,tp+fn),p50);
    }
}
