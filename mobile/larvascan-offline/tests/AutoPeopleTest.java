package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.util.Arrays;
import java.util.concurrent.TimeUnit;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.util.ReflectionHelpers;
import static br.com.ijadrones.larvascan.AutoPeople.Profile.*;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class AutoPeopleTest {
    private static final Detector.Box LARGE=new Detector.Box(Detector.PERSON_BOX,.9f,.32f,.18f,.68f,.78f);
    private static final Detector.Box SMALL=new Detector.Box(Detector.PERSON_BOX,.8f,.42f,.5f,.43f,.517f);
    private static FrameAnalyzer.Result people(Detector.Box... boxes) {
        return new FrameAnalyzer.Result(Arrays.asList(boxes),220,false,Detector.PEOPLE);
    }

    @Test public void nearRangeIgnoresOneMissAndReturnsAfterSceneChange() {
        try(AutoPeople a=new AutoPeople()) {
            assertEquals(LIGHT,a.select(0,VERTICAL,0));
            a.observe(people(LARGE),1280,720);
            assertEquals(LIGHT,a.select(400,VERTICAL,10));
            a.observe(people(),1280,720);
            assertEquals(LIGHT,a.select(800,AERIAL,50));
            a.observe(people(),1280,720);
            assertEquals(AERIAL,a.select(1200,AERIAL,10));
            a.observe(people(SMALL),1280,720);
            assertEquals(AERIAL,a.select(2200,VERTICAL,45));
            assertEquals(LIGHT,a.select(3900,null,30));
            a.observe(people(LARGE),1280,720);
            assertEquals(LIGHT,a.select(4500,VERTICAL,55));
        }
    }

    @Test public void retainVotesOverBriefAmbiguityAndAvoidSelfReinforcingShapes() {
        try(AutoPeople a=new AutoPeople()) {
            assertEquals(LIGHT,a.select(0,null,0));
            a.observe(people(),1280,720);
            assertEquals(VERTICAL,a.select(400,null,0));
            for(int i=1;i<=4;i++) {
                a.observe(people(SMALL,SMALL,SMALL),1280,720);
                assertEquals(i<4?VERTICAL:AERIAL,a.select(400+i*450,AERIAL,1));
            }
            a.observe(people(),1280,720);
            assertEquals(AERIAL,a.select(2650,VERTICAL,0));
            assertEquals(AERIAL,a.select(3100,null,0));
            assertEquals(AERIAL,a.select(3550,VERTICAL,0));
            assertEquals(VERTICAL,a.select(4000,VERTICAL,0));
            for(int i=0;i<40;i++) {
                a.observe(people(),1280,720);
                assertEquals(VERTICAL,a.select(4500+i*450,i%2==0?AERIAL:VERTICAL,0));
            }
        }
    }

    @Test public void blankFramesAbstainAndSeeksResetAuto() {
        Bitmap b=Bitmap.createBitmap(160,90,Bitmap.Config.RGB_565);
        PeopleScene scene=new PeopleScene();
        try(AutoPeople a=new AutoPeople()) {
            b.eraseColor(Color.GRAY);
            assertEquals(0,scene.update(b));
            assertNull(scene.perspective());
            assertEquals(LIGHT,a.choose(b,1000));
            a.observe(people(),160,90);
            assertEquals(VERTICAL,a.choose(b,1450));
            assertEquals(LIGHT,a.choose(b,100));
            a.observe(people(),160,90);
            assertEquals(VERTICAL,a.choose(b,450));
            assertEquals(LIGHT,a.choose(b,5000));
        } finally {scene.close();b.recycle();}
    }

    @Test public void horizonCueUsesCenterAndIgnoresPilotControls() {
        Bitmap b=Bitmap.createBitmap(80,45,Bitmap.Config.ARGB_8888);
        PeopleScene scene=new PeopleScene();
        try {
            for(int y=0;y<45;y++) for(int x=0;x<80;x++) {
                boolean outer=x<10 || x>=70 || y<6 || y>=39;
                if(outer || y<18) b.setPixel(x,y,(x+y)%2==0?Color.BLACK:Color.WHITE);
            }
            scene.update(b);
            assertEquals(AERIAL,scene.perspective());
            for(int y=18;y<39;y++) for(int x=10;x<70;x++)
                b.setPixel(x,y,(x+y)%2==0?Color.BLACK:Color.WHITE);
            scene.update(b);
            assertEquals(VERTICAL,scene.perspective());
        } finally {scene.close();b.recycle();}
    }

    @Test public void selectedProfileSurvivesOnlyPeopleIpc() {
        for(AutoPeople.Profile p:AutoPeople.Profile.values()) {
            Bundle b=AnalysisService.encode(new FrameAnalyzer.Result(people().boxes,150,false,Detector.PEOPLE,p.label));
            assertEquals(p.label,AnalysisService.decode(b,Detector.PEOPLE).peopleProfile);
            assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(b,Detector.CARS));
            b.putString("peopleProfile","outro");
            assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(b,Detector.PEOPLE));
        }
        assertNull(AnalysisService.decode(AnalysisService.encode(people()),Detector.PEOPLE).peopleProfile);
    }

    private static void advance(long ms) {
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(ms,TimeUnit.MILLISECONDS);
    }
    @Test public void liveServiceRequestsNewPixelsWithoutClearingThePeopleLayer() {
        LiveService service=Robolectric.buildService(LiveService.class).get();
        ScanView view=new ScanView(RuntimeEnvironment.getApplication(),true,1f);
        view.layout(0,0,640,360);
        Handler main=ReflectionHelpers.getField(service,"main");
        LivePeopleMarks marks=new LivePeopleMarks(main,view,1f);
        ReflectionHelpers.setField(service,"mode",Detector.PEOPLE);
        ReflectionHelpers.setField(service,"overlay",view);
        ReflectionHelpers.setField(service,"peopleMarks",marks);
        ReflectionHelpers.setField(service,"fast",true);
        LiveService.cameraRequested=true;
        try {
            FrameAnalyzer.Result r=people(LARGE);
            marks.show(r,"Auto · Leve",SystemClock.elapsedRealtime());
            advance(150);
            ReflectionHelpers.callInstanceMethod(service,"sample");
            assertSame(r,ReflectionHelpers.getField(view,"result"));
            advance(70);
            assertTrue((boolean)ReflectionHelpers.getField(service,"wantsImage"));
            advance(220);
            assertSame(r,ReflectionHelpers.getField(view,"result"));
        } finally {
            LiveService.cameraRequested=false;
            main.removeCallbacksAndMessages(null);
            marks.clear();
            marks.release();
        }
    }

    @Test public void samplingDoesNotBlinkOrKeepBoxesAfterNoDetectionPanOrTimeout() {
        ScanView view=new ScanView(RuntimeEnvironment.getApplication(),true,1f);
        view.layout(0,0,640,360);
        LivePeopleMarks marks=new LivePeopleMarks(new Handler(Looper.getMainLooper()),view,1f);
        Bitmap copy=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        try {
            copy.eraseColor(Color.GRAY);
            assertFalse(marks.prepare(copy));
            long time=SystemClock.elapsedRealtime();
            FrameAnalyzer.Result r=people(LARGE);
            advance(220);
            marks.show(r,"Auto · Leve",time);
            advance(220);
            view.draw(new Canvas(copy));
            assertFalse(marks.prepare(copy));
            assertSame(r,ReflectionHelpers.getField(view,"result"));
            advance(220);
            assertSame(r,ReflectionHelpers.getField(view,"result"));
            marks.show(people(),"Sem marcações",time+440);
            FrameAnalyzer.Result empty=ReflectionHelpers.getField(view,"result");
            assertTrue(empty.boxes.isEmpty());
            marks.show(r,"Auto · Leve",time+440);
            copy.eraseColor(Color.WHITE);
            assertTrue(marks.prepare(copy));
            marks.clear();
            assertNull(ReflectionHelpers.getField(view,"result"));
            marks.show(r,"Auto · Leve",SystemClock.elapsedRealtime());
            advance(LivePeopleMarks.MAX_AGE_MS-1);
            assertSame(r,ReflectionHelpers.getField(view,"result"));
            advance(1);
            assertNull(ReflectionHelpers.getField(view,"result"));
            marks.show(r,"Auto · Leve",time);
            assertNull(ReflectionHelpers.getField(view,"result"));
        } finally {marks.clear();marks.release();copy.recycle();}
    }
}
