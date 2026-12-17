package br.com.ijadrones.larvascan;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.zip.ZipFile;

/** Replay the signed package's silent 24 fps clips at 1x on a wall clock, independently of inference.
 * FFmpeg replaces the Android texture. Report source PTS as well as the frame visible at completion.
 * Run with assertions enabled and arguments APK, ffmpeg. Append 'motion' for the 7.0–8.5s replay.
 * Fixed rates 1x, 0.5x and 0.25x are selectable. 0.125x is the floor for adaptive playback.
 */
public final class PlaybackBench {
    static final int W=471,H=265,FRAMES=288;
    static byte[] asset(ZipFile apk,String name) throws IOException {
        try(InputStream in=apk.getInputStream(apk.getEntry("assets/"+name))) {return in.readAllBytes();}
    }
    static final class Result {
        final int source;
        final long finished;
        final List<Detector.Box> boxes;
        Result(int frame,List<Detector.Box> detections) {
            source=frame;boxes=detections;finished=System.nanoTime();
        }
    }
    static Result analyze(IjaEngine engine,float threshold,byte[] rgb,int frame) {
        int[] pixels=new int[W*H];
        for(int i=0,j=0;i<pixels.length;i++)
            pixels[i]=0xff000000 | ((rgb[j++]&255)<<16) | ((rgb[j++]&255)<<8) | (rgb[j++]&255);
        return new Result(frame,engine.fast(pixels,W,H,Detector.LARVAE,threshold,1,(int)(pts(frame)/1_000_000)));
    }
    static long pts(int frame) {return frame*1_000_000_000L/24;}
    static void pauseUntil(long deadline) throws InterruptedException {
        long ns=deadline-System.nanoTime();
        if(ns>0) TimeUnit.NANOSECONDS.sleep(ns);
    }
    static void replay(ZipFile apk,String ffmpeg,int os,float threshold) throws Exception {
        Path clip=Files.createTempFile("ls-pace-",".mp4");
        ExecutorService worker=Executors.newSingleThreadExecutor();
        List<Result> results=new ArrayList<>();
        try(IjaEngine engine=new IjaEngine(name->asset(apk,name.equals("larvas.onnx")?"larvas-cv.onnx":name))) {
            Files.write(clip,asset(apk,"os/os-"+os+".mp4"));
            Process ff=new ProcessBuilder(ffmpeg,"-nostdin","-loglevel","error","-xerror","-i",clip.toString(),
                "-vf","scale=471:265:flags=bilinear","-fps_mode","passthrough","-pix_fmt","rgb24",
                "-f","rawvideo","pipe:1").redirectError(ProcessBuilder.Redirect.INHERIT).start();
            long start,decodeLate=0;
            try(InputStream in=new BufferedInputStream(ff.getInputStream())) {
                byte[] first=in.readNBytes(W*H*3);
                assert first.length==W*H*3;
                long warm=System.nanoTime();
                worker.submit(()->analyze(engine,threshold,first,0)).get();
                warm=System.nanoTime()-warm;
                // A submitted task exclusively owns its sample. The producer never blocks on a busy worker.
                Future<Result> pending=null;
                long last=-100_000_000L;
                start=System.nanoTime();
                for(int f=1;f<FRAMES;f++) {
                    final byte[] rgb=in.readNBytes(W*H*3);
                    if(rgb.length!=W*H*3) throw new EOFException();
                    pauseUntil(start+pts(f));
                    decodeLate=Math.max(decodeLate,System.nanoTime()-start-pts(f));
                    if(pending!=null && pending.isDone()) {results.add(pending.get());pending=null;}
                    if(pending==null && System.nanoTime()-start-last>=100_000_000L) {
                        final int index=f;
                        last=System.nanoTime()-start;
                        pending=worker.submit(()->analyze(engine,threshold,rgb,index));
                    }
                }
                pauseUntil(start+pts(FRAMES));
                if(pending!=null) results.add(pending.get());
                assert in.read()==-1;
                System.out.printf(Locale.ROOT,"OS %d, %d frames, warmup %.1fms, max decode slip %.1fms%n",
                    os,FRAMES,warm/1e6,decodeLate/1e6);
            } finally {if(ff.waitFor()!=0) throw new IOException("FFmpeg");}
            long[] ages=new long[results.size()];
            int hits=0,late=0,post=0,zoom=0;
            for(int i=0;i<results.size();i++) {
                Result r=results.get(i);
                long age=r.finished-start-pts(r.source);
                ages[i]=age;
                if(age>=400_000_000L) late++;
                if(r.finished-start>=pts(FRAMES)) post++;
                if(r.source>=120) {zoom++;if(!r.boxes.isEmpty()) hits++;}
                System.out.printf(Locale.ROOT,"sample %d %d %.2f %.2f %d",os,r.source,age/1e6,(r.finished-start)/1e6,r.boxes.size());
                for(var box:r.boxes) System.out.printf(Locale.ROOT," %.5f,%.5f,%.5f,%.5f",box.left,box.top,box.right,box.bottom);
                System.out.println();
            }
            Arrays.sort(ages);
            System.out.printf(Locale.ROOT,
                "OS %d: n=%d, %.2f/s p50=%.1f p95=%.1f max=%.1f ms, >=400ms:%d, after end:%d, with boxes in zoom:%d/%d%n",
                os,ages.length,ages.length/12.0,ages[ages.length/2]/1e6,ages[(int)Math.ceil(.95*ages.length)-1]/1e6,
                ages[ages.length-1]/1e6,late,post,hits,zoom);
        } finally {worker.shutdownNow();Files.deleteIfExists(clip);}
    }
    // Replay the same rapid movement at the fixed low speeds and the Auto floor. Emit the media time
    // when each result first becomes available, to compare against independent annotations.
    static void motion(ZipFile apk,String ffmpeg,float threshold) throws Exception {
        Path clip=Files.createTempFile("ls-motion-",".mp4");
        ExecutorService worker=Executors.newSingleThreadExecutor();
        try(IjaEngine engine=new IjaEngine(name->asset(apk,name.equals("larvas.onnx")?"larvas-cv.onnx":name))) {
            Files.write(clip,asset(apk,"os/os-5237.mp4"));
            Process ff=new ProcessBuilder(ffmpeg,"-nostdin","-loglevel","error","-xerror","-i",clip.toString(),
                "-vf","trim=start_frame=168:end_frame=204,scale=471:265:flags=bilinear","-fps_mode","passthrough",
                "-pix_fmt","rgb24","-f","rawvideo","pipe:1").redirectError(ProcessBuilder.Redirect.INHERIT).start();
            byte[][] frames=new byte[36][];
            try(InputStream in=new BufferedInputStream(ff.getInputStream())) {
                for(int i=0;i<frames.length;i++) {
                    frames[i]=in.readNBytes(W*H*3);
                    if(frames[i].length!=W*H*3) throw new EOFException();
                }
                assert in.read()==-1;
            } finally {if(ff.waitFor()!=0) throw new IOException();}
            worker.submit(()->analyze(engine,threshold,frames[0],168)).get();
            for(int slow:new int[]{1,2,4,8}) {
                List<Result> predictions=new ArrayList<>();
                Future<Result> busy=null;
                long start=System.nanoTime(),last=start-100_000_000L;
                for(int f=0;f<frames.length;f++) {
                    pauseUntil(start+pts(f)*slow);
                    if(busy!=null && busy.isDone()) {predictions.add(busy.get());busy=null;}
                    if(busy==null && System.nanoTime()-last>=100_000_000L) {
                        int index=f;
                        last=System.nanoTime();
                        busy=worker.submit(()->analyze(engine,threshold,frames[index],index+168));
                    }
                }
                pauseUntil(start+pts(frames.length)*slow);
                if(busy!=null) predictions.add(busy.get());
                for(Result r:predictions) {
                    double mediaTime=7000+(r.finished-start)/1e6/slow;
                    System.out.printf(Locale.ROOT,"sample %d %d %.2f %.2f %d",slow,r.source,
                        mediaTime-r.source*1000.0/24,mediaTime,r.boxes.size());
                    for(var b:r.boxes) System.out.printf(Locale.ROOT," %.5f,%.5f,%.5f,%.5f",b.left,b.top,b.right,b.bottom);
                    System.out.println();
                }
                System.out.printf("motion speed 1/%d: %d samples%n",slow,predictions.size());
            }
        } finally {worker.shutdownNow();Files.deleteIfExists(clip);}
    }
    public static void main(String[] args) throws Exception {
        nu.pattern.OpenCV.loadLocally();
        try(ZipFile apk=new ZipFile(args[0])) {
            Properties cfg=new Properties();
            cfg.load(new ByteArrayInputStream(asset(apk,"modelos.properties")));
            if(args.length>2 && "motion".equals(args[2])) {
                motion(apk,args[1],Float.parseFloat(cfg.getProperty("limiarLarvas")));return;
            }
            for(int os:new int[]{5237,6604,6920}) replay(apk,args[1],os,Float.parseFloat(cfg.getProperty("limiarLarvas")));
        }
    }
}
