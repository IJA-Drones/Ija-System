package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import java.util.Arrays;
import java.util.Collections;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class PeopleOverlayCleanerTest {
    private final PeopleOverlayCleaner cleaner=new PeopleOverlayCleaner();

    private static FrameAnalyzer.Result people(Detector.Box... boxes) {
        return new FrameAnalyzer.Result(Arrays.asList(boxes),80,false,Detector.PEOPLE);
    }

    private static Bitmap blank(int w,int h) {
        Bitmap image=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        image.eraseColor(0xff646464);
        return image;
    }

    // Render the actual pilot overlay on a separate layer as Android does.
    private static void show(Bitmap image,FrameAnalyzer.Result result,float density,int alpha) {
        int w=image.getWidth(),h=image.getHeight();
        Bitmap layer=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        ScanView view=new ScanView(RuntimeEnvironment.getApplication(),true,density);
        view.layout(0,0,w,h);
        view.show(null,result,null);
        view.draw(new Canvas(layer));
        Paint paint=new Paint();
        paint.setAlpha(alpha);
        new Canvas(image).drawBitmap(layer,0,0,paint);
        layer.recycle();
    }

    @Test public void emptySceneAfterPersonLeavesHasNoResidualOutlineOrConfidenceLabel() {
        FrameAnalyzer.Result result=people(new Detector.Box(Detector.PERSON_BOX,.92f,.25f,.25f,.75f,.75f));
        Bitmap image=blank(640,360),original=blank(640,360);
        try {
            for(int alpha:new int[]{255,191}) {
                if(alpha==191) {image.eraseColor(Color.BLUE);original.eraseColor(Color.BLUE);}
                show(image,result,1f,alpha);
                assertNotEquals(original.getPixel(160,170),image.getPixel(160,170));
                assertNotEquals(original.getPixel(165,75),image.getPixel(165,75));
                cleaner.clean(image,result,640,360,1f);
                assertTrue("alpha="+alpha,original.sameAs(image));
            }
        } finally {image.recycle();original.recycle();}
    }

    @Test public void downscaledTranslucentOverlayPreservesSmallTargetsAndUnrelatedTurquoise() {
        FrameAnalyzer.Result result=people(new Detector.Box(Detector.PERSON_BOX,.8f,.25f,.25f,.27f,.30f));
        Bitmap screen=blank(1280,720);
        try {
            Paint paint=new Paint();
            paint.setColor(Color.RED);
            new Canvas(screen).drawRect(329,192,337,204,paint);
            paint.setColor(VehicleOverlay.TURQUOISE);
            new Canvas(screen).drawRect(540,280,600,320,paint);
            Bitmap expected=Bitmap.createScaledBitmap(screen,640,360,true);
            show(screen,result,2f,191);
            Bitmap input=Bitmap.createScaledBitmap(screen,640,360,true);
            assertFalse(expected.sameAs(input));
            cleaner.clean(input,result,1280,720,2f);
            assertEquals(Color.RED,input.getPixel(166,99));
            assertEquals(VehicleOverlay.TURQUOISE,input.getPixel(280,150));
            assertTrue(expected.sameAs(input));
            assertNotEquals(0xff646464,screen.getPixel(320,200));
            input.recycle();
            expected.recycle();
        } finally {screen.recycle();}
    }

    @Test public void clippedEdgesAndTagBelowBoxWorkWhenCaptureSizeChanges() {
        FrameAnalyzer.Result result=people(new Detector.Box(Detector.PERSON_BOX,.8f,.75f,0,1,.50f));
        for(int width:new int[]{640,960,480}) {
            Bitmap image=blank(width,360),expected=blank(width,360);
            float density=width/640f;
            try {
                show(image,result,density,255);
                assertFalse(expected.sameAs(image));
                cleaner.clean(image,result,width,360,density);
                assertTrue("width="+width,expected.sameAs(image));
            } finally {image.recycle();expected.recycle();}
        }
    }

    @Test public void absentProjectionAndUnrelatedModesLeaveTheSceneUntouched() {
        FrameAnalyzer.Result result=people(new Detector.Box(Detector.PERSON_BOX,.91f,.25f,.25f,.75f,.75f));
        Bitmap image=blank(640,360);
        try {
            Paint paint=new Paint();
            paint.setColor(Color.RED);
            new Canvas(image).drawRect(160,50,174,210,paint);
            image.setPixel(165,75,VehicleOverlay.TURQUOISE);
            Bitmap original=image.copy(Bitmap.Config.ARGB_8888,false);
            cleaner.clean(image,result,640,360,1f);
            assertTrue(original.sameAs(image));
            original.recycle();
            show(image,result,1f,255);
            original=image.copy(Bitmap.Config.ARGB_8888,false);
            cleaner.clean(image,null,640,360,1f);
            cleaner.clean(image,people(),640,360,1f);
            cleaner.clean(image,new FrameAnalyzer.Result(Collections.emptyList(),80,false,Detector.CARS),
                    640,360,1f);
            assertTrue(original.sameAs(image));
            original.recycle();
        } finally {image.recycle();}
    }
}
