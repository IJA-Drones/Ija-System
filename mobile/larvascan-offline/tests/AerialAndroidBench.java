package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import java.io.File;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import static org.junit.Assert.*;

/** Exercise Android RGB565, letterboxing, and the real ONNX model on the host CPU. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class AerialAndroidBench {
    @Test public void aerialImages() throws Exception {
        String path=System.getProperty("aerial.images");
        assertNotNull("Set -Daerial.images to the directory of paired JPEG and YOLO files",path);
        File[] images=new File(path).listFiles(file->file.isFile()
                && file.getName().matches("(?i).*\\.jpe?g"));
        assertNotNull(images);
        assertTrue(images.length>0);
        Arrays.sort(images);
        long[] nanos=new long[images.length];
        int tp=0,fp=0,fn=0;
        VehicleClient.AerialPreview transport=new VehicleClient.AerialPreview();
        try(FrameAnalyzer analyzer=new FrameAnalyzer(RuntimeEnvironment.getApplication().getAssets())) {
            for(int i=0;i<images.length;i++) {
                File image=images[i];
                List<Detector.Box> targets=AerialBench.targets(image.toPath());
                Bitmap original=BitmapFactory.decodeFile(image.getAbsolutePath());
                assertNotNull(image.getName(),original);
                assertEquals("Expected 16:9 capture",original.getWidth()*9,original.getHeight()*16);
                Bitmap screen=Bitmap.createScaledBitmap(original,1280,720,true);
                if(original!=screen) original.recycle();
                try {
                    if(i==0) for(int j=0;j<4;j++) analyzer.analyze(transport.draw(screen),Detector.CARS);
                    long start=System.nanoTime();
                    FrameAnalyzer.Result result=analyzer.analyze(transport.draw(screen),Detector.CARS);
                    nanos[i]=System.nanoTime()-start;
                    int hits=AerialBench.matches(result.boxes,targets);
                    tp+=hits;
                    fp+=result.boxes.size()-hits;
                    fn+=targets.size()-hits;
                } finally {screen.recycle();}
            }
        }
        Arrays.sort(nanos);
        double p50=(nanos[(nanos.length-1)/2]+nanos[nanos.length/2])/2e6;
        System.out.printf(Locale.ROOT,
                "frames=%d IoU>=0.50 TP=%d FP=%d FN=%d precision=%.2f%% recall=%.2f%% preview+analysis_p50=%.2fms%n",
                images.length,tp,fp,fn,100.*tp/Math.max(1,tp+fp),100.*tp/Math.max(1,tp+fn),p50);
    }
}
