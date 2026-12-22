package br.com.ijadrones.larvascan;

import java.io.*;
import java.nio.FloatBuffer;
import java.nio.file.*;
import java.util.*;
import java.util.zip.ZipFile;
import javax.imageio.ImageIO;

/** Local annotated data stay outside the APK. Each suite.tsv line identifies
 * group, source, image stem, previous frame gap (ms) and normalized L T R B tuples.
 * The same network weights and input geometry are used for the two comparisons.
 */
public final class LarvaEvidenceTest {
    static List<Detector.Box> infer(IjaEngine engine,Path file,float threshold,int epoch,int at) throws IOException {
        var img=ImageIO.read(file.toFile());
        int w=img.getWidth(),h=img.getHeight();
        return engine.fast(img.getRGB(0,0,w,h,null,0,w),w,h,Detector.LARVAE,threshold,epoch,at);
    }
    static int count(List<Detector.Box> guesses,List<Detector.Box> labels) {
        List<Detector.Box> remaining=new ArrayList<>(labels);
        int n=0;
        for(var guess:guesses) {
            if(remaining.isEmpty()) break;
            var best=Collections.max(remaining,Comparator.comparingDouble(guess::iou));
            if(guess.iou(best)>=.20f) {remaining.remove(best);n++;}
        }
        return n;
    }
    public static void main(String[] args) throws Exception {
        nu.pattern.OpenCV.loadLocally();
        Path folder=Path.of(args[1]);
        var field=IjaEngine.class.getDeclaredField("scores");
        field.setAccessible(true);
        Map<String,int[]> total=new TreeMap<>();
        try(ZipFile apk=new ZipFile(args[0]);
            IjaEngine engine=new IjaEngine(name->PlaybackBench.asset(apk,name.equals("larvas.onnx")?"larvas-cv.onnx":name))) {
            Properties cfg=new Properties();
            cfg.load(new ByteArrayInputStream(PlaybackBench.asset(apk,"modelos.properties")));
            float threshold=Float.parseFloat(cfg.getProperty("limiarLarvas"));
            int epoch=0;
            for(String line:Files.readAllLines(folder.resolve("suite.tsv"))) {
                String[] f=line.split("\t",-1);
                if(args.length>2 && !f[0].matches(args[2])) continue;
                int gap=Integer.parseInt(f[3]);
                List<Detector.Box> refs=new ArrayList<>();
                try(Scanner s=new Scanner(f[4]).useLocale(Locale.ROOT)) {
                    while(s.hasNextFloat()) refs.add(new Detector.Box(2,1,s.nextFloat(),s.nextFloat(),s.nextFloat(),s.nextFloat()));
                }
                Path file=folder.resolve(f[2]+".png");
                var img=ImageIO.read(file.toFile());
                var result=infer(engine,file,threshold,++epoch,-1);
                // Inspect the original, unmodified single-frame prediction before any motion tiles.
                var original=Detector.decode(FloatBuffer.wrap((float[])field.get(engine),0,8400*6),
                    Detector.LARVAE,img.getWidth(),img.getHeight(),threshold);
                if(gap>0) {
                    infer(engine,folder.resolve(f[2]+"-pre.png"),threshold,epoch,0);
                    result=infer(engine,file,threshold,epoch,gap);
                }
                int before=count(original,refs),after=count(result,refs);
                int[] sum=total.computeIfAbsent(f[0],k->new int[8]);
                sum[0]++;sum[1]+=refs.size();sum[2]+=before;sum[3]+=after;
                if(!original.isEmpty()) sum[4]++;
                if(!result.isEmpty()) sum[5]++;
                sum[6]+=original.size();sum[7]+=result.size();
                System.out.printf("%s %s id=%s targets=%d matches=%d/%d proposals=%d/%d",f[0],f[1],f[2],
                    refs.size(),before,after,original.size(),result.size());
                if(gap>0) for(var box:result) System.out.printf(Locale.ROOT," %.2f@%.3f,%.3f-%.3f,%.3f",
                    box.score,box.left,box.top,box.right,box.bottom);
                System.out.println();
            }
        }
        assert !total.isEmpty();
        total.forEach((k,v)->System.out.println("SUMMARY "+k+" "+Arrays.toString(v)));
    }
}
