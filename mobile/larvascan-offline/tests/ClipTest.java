package br.com.ijadrones.larvascan;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

/** Desktop smoke test. Read the signed APK, decode its footage and run its models on real frames.
 *  Usage with assertions enabled: ClipTest file.apk /path/to/ffmpeg
 */
public final class ClipTest {
    static Detector detector(ZipFile apk,int mode) throws Exception {
        Properties p=new Properties();
        try(InputStream in=apk.getInputStream(apk.getEntry("assets/modelos.properties"))) {p.load(in);}
        String file="assets/"+Detector.FILES[mode]+".onnx";
        try(InputStream in=apk.getInputStream(apk.getEntry(file))) {
            return new Detector(in.readAllBytes(),mode,Float.parseFloat(p.getProperty("limiarLarvas")));
        }
    }
    public static void main(String[] args) throws Exception {
        try(ZipFile apk=new ZipFile(args[0]);
            Detector water=detector(apk,Detector.WATER);
            Detector larvae=detector(apk,Detector.LARVAE)) {
            for(int id:new int[]{5237,6604,6920}) {
                ZipEntry clip=apk.getEntry("assets/os/os-"+id+".mp4");
                assert clip.getMethod()==ZipEntry.STORED;
                Path tmp=Files.createTempFile("larvascan-check-",".mp4");
                try(InputStream in=apk.getInputStream(clip)) {
                    Files.copy(in,tmp,StandardCopyOption.REPLACE_EXISTING);
                    Process decoder=new ProcessBuilder(args[1],"-nostdin","-loglevel","error","-xerror",
                        "-i",tmp.toString(),"-vf","select=not(mod(n\\,6)),scale=471:265:flags=bilinear,scale=640:360:flags=bilinear",
                        "-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo","pipe:1")
                        .redirectError(ProcessBuilder.Redirect.INHERIT).start();
                    int n=0,waterHits=0,containerHits=0,larvaHits=0;
                    int[] input=new int[Detector.PLANE];
                    Arrays.fill(input,0xff727272);
                    try(InputStream rgb=new BufferedInputStream(decoder.getInputStream())) {
                        for(;;n++) {
                            byte[] data=rgb.readNBytes(640*360*3);
                            if(data.length==0) break;
                            assert data.length==640*360*3;
                            for(int i=0,j=0;i<640*360;i++)
                                input[i]=0xff000000|((data[j++]&255)<<16)|((data[j++]&255)<<8)|(data[j++]&255);
                            List<Detector.Box> boxes=(n<20?water:larvae).run(input,471,265);
                            if(boxes.stream().anyMatch(b->b.kind==0)) waterHits++;
                            if(boxes.stream().anyMatch(b->b.kind==1)) containerHits++;
                            if(boxes.stream().anyMatch(b->b.kind==2)) larvaHits++;
                            if(n>=31 && n<=33) {
                                System.out.printf(Locale.ROOT,"%d %.2fs  %d boxes",id,n/4.,boxes.size());
                                for(Detector.Box box:boxes) System.out.printf(Locale.ROOT,"  %.02f @(%.02f,%.02f)",box.score,
                                    (box.left+box.right)/2,(box.top+box.bottom)/2);
                                System.out.println();
                            }
                        }
                    } finally {
                        if(decoder.waitFor()!=0) throw new IOException("Video decode failed");
                    }
                    if(n!=48) throw new IOException("Unexpected length: "+n);
                    System.out.printf("%d alerts in samples: water %d/20, containers %d/20, larvae %d/28%n",
                            id,waterHits,containerHits,larvaHits);
                } finally {Files.deleteIfExists(tmp);}
            }
        }
    }
}
