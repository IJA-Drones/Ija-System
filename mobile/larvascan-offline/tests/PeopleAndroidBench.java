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

/** Full-frame RGB images, paired with class-0 YOLO person annotations. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class PeopleAndroidBench {
    @Test public void peopleImages() throws Exception {
        String path=System.getProperty("people.images");
        assertNotNull("Set -Dpeople.images to the directory of paired images and YOLO files",path);
        File[] images=new File(path).listFiles(f->f.isFile() && f.getName().matches("(?i).*\\.(jpe?g|png)"));
        assertNotNull(images);
        assertTrue(images.length>0);
        Arrays.sort(images);
        if(Boolean.getBoolean("people.vertical")) {
            measure(images,true);
            return;
        }
        boolean first=Boolean.getBoolean("people.aerialFirst");
        measure(images,first);
        measure(images,!first);
    }

    private static Bitmap readFrame(File image,boolean aerial) {
        Bitmap original=BitmapFactory.decodeFile(image.getAbsolutePath());
        assertNotNull(image.getAbsolutePath(),original);
        int w=original.getWidth(),h=original.getHeight();
        double ratio=Math.min(1.,aerial?AerialPeople.fit(w,h):
                Math.min(640./Math.max(w,h),Math.sqrt(125000./((double)w*h))));
        // Model VideoReader's texture sample without distorting the original aspect ratio.
        int sw=Math.max(1,(int)(aerial?Math.round(w*ratio):w*ratio));
        int sh=Math.max(1,(int)(aerial?Math.round(h*ratio):h*ratio));
        Bitmap frame=Bitmap.createScaledBitmap(original,sw,sh,true);
        if(frame!=original) original.recycle();
        return frame;
    }

    private static void measure(File[] images,boolean aerial) throws Exception {
        boolean vertical=Boolean.getBoolean("people.vertical");
        String previous=System.getProperty("people.previous");
        long[] times=new long[images.length];
        int tp=0,fp=0,fn=0;
        VehicleClient.AerialPreview transport=new VehicleClient.AerialPreview();
        try(FrameAnalyzer analyzer=new FrameAnalyzer(RuntimeEnvironment.getApplication().getAssets())) {
            for(int i=0;i<images.length;i++) {
                File image=images[i];
                List<Detector.Box> targets=AerialBench.targets(image.toPath(),Detector.PEOPLE);
                Bitmap frame=readFrame(image,aerial);
                try {
                    // Synthetic times keep warm-up and independent pairs beyond the history window.
                    long frameTimeMs=5000L*i+1000;
                    if(i==0) for(int j=0;j<4;j++) analyzer.analyze(
                            aerial?transport.draw(frame,true):frame,Detector.PEOPLE,aerial,vertical,
                            frameTimeMs-5000+300L*j);
                    if(previous!=null) {
                        Bitmap prior=readFrame(new File(previous,image.getName()),aerial);
                        try {
                            analyzer.analyze(aerial?transport.draw(prior,true):prior,
                                    Detector.PEOPLE,aerial,vertical,frameTimeMs-300);
                        } finally {prior.recycle();}
                    }
                    long start=System.nanoTime();
                    FrameAnalyzer.Result result=analyzer.analyze(
                            aerial?transport.draw(frame,true):frame,Detector.PEOPLE,aerial,vertical,frameTimeMs);
                    times[i]=System.nanoTime()-start;
                    for(Detector.Box box:result.boxes) assertEquals(Detector.PERSON_BOX,box.kind);
                    int hits=AerialBench.matches(result.boxes,targets);
                    if(Boolean.getBoolean("people.details")) System.out.printf(Locale.ROOT,
                            "FRAME %s %s %d %d %d%n",vertical?"vertical":aerial?"aerial":"light",image.getName(),
                            hits,result.boxes.size()-hits,targets.size()-hits);
                    tp+=hits;
                    fp+=result.boxes.size()-hits;
                    fn+=targets.size()-hits;
                } finally {frame.recycle();}
            }
        }
        Arrays.sort(times);
        double median=(times[(images.length-1)/2]+times[images.length/2])/2e6;
        System.out.printf(Locale.ROOT,
                "%s frames=%d IoU>=0.50 TP=%d FP=%d FN=%d precision=%.2f%% recall=%.2f%% preview+analysis_p50=%.2fms%n",
                vertical?"Vertical":aerial?"Aéreo":"Leve",images.length,tp,fp,fn,100.*tp/Math.max(1,tp+fp),100.*tp/Math.max(1,tp+fn),median);
    }
}
