package br.com.ijadrones.larvascan;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.ZipFile;
import javax.imageio.ImageIO;

/** Desktop-only check of the actual weights, two self-test images and three clips in the OS APK. */
public final class FastEngineTest {
    private static byte[] read(ZipFile apk,String name) throws IOException {
        try(InputStream in=apk.getInputStream(apk.getEntry("assets/"+name))) {return in.readAllBytes();}
    }

    public static void main(String[] args) throws Exception {
        nu.pattern.OpenCV.loadLocally();
        Set<String> loaded=new HashSet<>();
        try(ZipFile apk=new ZipFile(args[0]);IjaEngine engine=new IjaEngine(name->{
            loaded.add(name);
            return read(apk,name.equals("larvas.onnx")?"larvas-cv.onnx":name);
        })) {
            Properties cfg=new Properties();
            cfg.load(new ByteArrayInputStream(read(apk,"modelos.properties")));
            float threshold=Float.parseFloat(cfg.getProperty("limiarLarvas"));
            for(int stage:new int[]{Detector.LARVAE,Detector.WATER}) {
                String image=stage==Detector.LARVAE?"larvas":"agua";
                var bitmap=ImageIO.read(new ByteArrayInputStream(read(apk,"verificacao/"+image+".png")));
                var boxes=engine.fast(bitmap.getRGB(0,0,640,360,null,0,640),640,360,stage,threshold);
                int expected=stage==Detector.LARVAE?2:0;
                long count=boxes.stream().filter(b->b.kind==expected).count();
                System.out.printf("Self-test %s: %d proposals%n",image,count);
                assert count>0;
                if(stage==Detector.LARVAE) assert loaded.equals(Collections.singleton("larvas.onnx"));
            }
            assert loaded.size()==2 && loaded.contains("areas.onnx");
            for(int os:new int[]{5237,6604,6920}) {
                Path path=Files.createTempFile("ls-",".mp4");
                try {
                    Files.write(path,read(apk,"os/os-"+os+".mp4"));
                    Process ff=new ProcessBuilder(args[1],"-nostdin","-loglevel","error","-xerror","-i",
                        path.toString(),"-vf","select=not(mod(n\\,6)),scale=471:265:flags=bilinear",
                        "-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo","pipe:1")
                        .redirectError(ProcessBuilder.Redirect.INHERIT).start();
                    ArrayList<Long> times=new ArrayList<>();
                    int hits=0,water=0,at8=0;
                    try(InputStream rgb=new BufferedInputStream(ff.getInputStream())) {
                        int[] frame=new int[471*265];
                        for(int n=0;n<48;n++) {
                            byte[] data=rgb.readNBytes(frame.length*3);
                            if(data.length!=frame.length*3) throw new EOFException();
                            for(int i=0,j=0;i<frame.length;i++) frame[i]=0xff000000 |
                                ((data[j++]&255)<<16) | ((data[j++]&255)<<8) | (data[j++]&255);
                            int stage=n<20?Detector.WATER:Detector.LARVAE;
                            long start=System.nanoTime();
                            var boxes=engine.fast(frame,471,265,stage,threshold,os,n*250);
                            long ms=(System.nanoTime()-start)/1_000_000;
                            if(n>=20) times.add(ms);
                            if(boxes.stream().anyMatch(b->b.kind==0)) water++;
                            if(boxes.stream().anyMatch(b->b.kind==2)) hits++;
                            if(n==32) at8=boxes.size();
                        }
                        assert rgb.read()==-1;
                    } finally {
                        if(ff.waitFor()!=0) throw new IOException("Video decode failed");
                    }
                    Collections.sort(times);
                    System.out.printf("OS %d: water %d/20, larval proposals %d/28, at 8s: %d, median %d ms%n",
                        os,water,hits,at8,(times.get(13)+times.get(14))/2);
                    if(os==5237) assert hits>0 && water>0;
                } finally {Files.deleteIfExists(path);}
            }
            assert loaded.size()==2;
        }
    }
}
