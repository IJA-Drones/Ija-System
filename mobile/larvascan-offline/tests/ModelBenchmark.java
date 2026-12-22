package br.com.ijadrones.larvascan;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.ZipFile;
import javax.imageio.ImageIO;

/** Paired benchmark of two signed APKs, using the real Java code on a desktop. */
public final class ModelBenchmark {
    static final class Runner implements AutoCloseable {
        final IjaEngine larvae;
        final Detector people;
        final float threshold;
        final List<Long> latency=new ArrayList<>();
        final Map<String,int[]> metrics=new TreeMap<>();
        Runner(ZipFile apk,boolean person) throws Exception {
            Properties cfg=new Properties();
            cfg.load(new ByteArrayInputStream(PlaybackBench.asset(apk,"modelos.properties")));
            threshold=Float.parseFloat(cfg.getProperty("limiarLarvas"));
            people=person ? new Detector(PlaybackBench.asset(apk,"pessoas.onnx"),Detector.PEOPLE,threshold) : null;
            larvae=person ? null : new IjaEngine(name->PlaybackBench.asset(apk,name.equals("larvas.onnx")?"larvas-cv.onnx":name));
        }
        void measure(String[] f,int[] frame,int index) throws Exception {
            int w=Integer.parseInt(f[3]),h=Integer.parseInt(f[4]);
            long start=System.nanoTime();
            var boxes=people!=null ? people.run(frame,w,h) : larvae.fast(frame,w,h,Detector.LARVAE,threshold,index,-1);
            long elapsed=System.nanoTime()-start;
            if(index<0) return;
            latency.add(elapsed);
            int[] stats=metrics.computeIfAbsent(f[1],key->new int[6]);
            List<Detector.Box> remaining=new ArrayList<>();
            try(Scanner s=new Scanner(f[5]).useLocale(Locale.ROOT)) {
                while(s.hasNextFloat()) remaining.add(new Detector.Box(people==null?2:3,1,
                        s.nextFloat(),s.nextFloat(),s.nextFloat(),s.nextFloat()));
            }
            stats[0]+=remaining.size();
            if(remaining.isEmpty()) {
                stats[3]++;
                if(!boxes.isEmpty()) stats[4]++;
                stats[5]+=boxes.size();
            }
            stats[2]+=boxes.size();
            for(var guess:boxes) {
                if(remaining.isEmpty()) break;
                var best=Collections.max(remaining,Comparator.comparingDouble(guess::iou));
                if(guess.iou(best)>=(people==null?.20f:.40f)) {
                    stats[1]++;
                    remaining.remove(best);
                }
            }
        }
        void report(String label) {
            Collections.sort(latency);
            int n=latency.size();
            double median=(latency.get((n-1)/2)+latency.get(n/2))/2e6;
            System.out.printf(Locale.ROOT,"%s n=%d median=%.2f p90=%.2f ms%n",label,n,median,latency.get((9*n-1)/10)/1e6);
            metrics.forEach((k,v)->System.out.println(k+" "+Arrays.toString(v)));
        }
        public void close() throws Exception {
            if(people!=null) people.close();
            if(larvae!=null) larvae.close();
        }
    }
    public static void main(String[] args) throws Exception {
        nu.pattern.OpenCV.loadLocally();
        Path folder=Path.of(args[2]);
        for(String key:new String[]{"larvas","pessoas"}) {
            boolean person=key.equals("pessoas");
            try(ZipFile a=new ZipFile(args[0]); ZipFile b=new ZipFile(args[1]);
                Runner before=new Runner(a,person); Runner after=new Runner(b,person)) {
                int i=0;
                for(String line:Files.readAllLines(folder.resolve("pairs.tsv"))) {
                    String[] f=line.split("\t",-1);
                    if(!key.equals(f[0])) continue;
                    var img=ImageIO.read(folder.resolve(f[2]).toFile());
                    int w=img.getWidth(),h=img.getHeight();
                    int[] frame=img.getRGB(0,0,w,h,null,0,w);
                    for(int j=i==0?-4:i;j<=i;j++) {
                        ((j&1)==0?before:after).measure(f,frame,j);
                        ((j&1)==0?after:before).measure(f,frame,j);
                    }
                    i++;
                }
                before.report(key+" baseline");
                after.report(key+" candidate");
            }
        }
    }
}
