package br.com.ijadrones.larvascan;

import android.app.Application;
import android.content.ComponentName;
import android.graphics.SurfaceTexture;
import android.os.*;
import android.view.View;
import java.util.*;
import java.util.concurrent.TimeUnit;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowMediaPlayer;
import org.robolectric.util.ReflectionHelpers;
import static org.junit.Assert.*;

/** Exercise the real activity, Binder request/reply controller, Auto menu and frame scheduler.
 * Only the clocked texture/decoder and the response delay are simulated. No native models here.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=22, qualifiers="w800dp-h480dp-land-mdpi",shadows=ScreenTest.SimulatedTexture.class)
public class PlaybackTimingTest {
    static void advance(long ms) {
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(ms,TimeUnit.MILLISECONDS);
    }
    private static final class Trace {
        final List<Integer> ages=new ArrayList<>();
        int frame,requested,inFlight,late,received;
        long started;
        boolean finished;
    }

    @Test public void compareFixedAndAdaptivePlayback() throws Exception {
        for(int delay:new int[]{100,300,500,900,1500,2500,3500}) {
            scenario(delay,false);
            scenario(delay,true);
        }
    }
    private void scenario(int delay,boolean auto) throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(12000,10));
        Handler ui=new Handler(Looper.getMainLooper());
        Trace trace=new Trace();
        Messenger service=new Messenger(new Handler(Looper.getMainLooper(),msg->{
            assertTrue(msg.getData().getBoolean("fast"));
            assertEquals(1,++trace.inFlight);
            int f=trace.frame;
            boolean warm=trace.requested++==0;
            Messenger client=msg.replyTo;
            int ticket=msg.arg1,stage=msg.arg2;
            ui.postDelayed(()->{
                trace.inFlight--;
                if(!warm && !trace.finished) {
                    int age=(trace.frame-f)*1000/24;
                    trace.ages.add(age);
                    if(age>=400) trace.late++;
                }
                var box=new Detector.Box(2,.8f,.3f,.1f,.5f,.4f);
                Message reply=Message.obtain(null,1,ticket,stage);
                reply.setData(AnalysisService.encode(new FrameAnalyzer.Result(
                    Collections.singletonList(box),delay,false,stage)));
                try {client.send(reply);} catch(RemoteException e) {throw new AssertionError(e);}
                trace.received++;
            },warm?20:delay);
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(
            new ComponentName(app,AnalysisService.class),service.getBinder());
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            ScreenTest controls=new ScreenTest();
            View top=a.getWindow().getDecorView();
            controls.lookup(top,"Larvas").performClick();
            if(controls.lookup(top,"Som ligado")!=null) controls.lookup(top,"Som ligado").performClick();
            controls.lookup(top,"Vídeos de OS").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(0);
            advance(100);
            VideoReader video=ReflectionHelpers.getField(a,"video");
            SurfaceTexture surface=new SurfaceTexture(0);
            video.onSurfaceTextureAvailable(surface,640,360);
            advance(500);
            // Drive the texture ourselves, with the multiplier requested by the actual Activity.
            ReflectionHelpers.setField(video,"custom",true);
            VideoReader.Listener listener=ReflectionHelpers.getField(video,"listener");
            video.onSurfaceTextureUpdated(surface);advance(30);
            assertTrue(controls.lookup(top,"Pausar").isShown());
            if(auto) {
                controls.lookup(top,"1×").performClick();
                Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(5);
                assertTrue(controls.lookup(top,"Auto").isShown());
            }
            trace.started=SystemClock.uptimeMillis();
            double elapsed=0;
            for(int i=1;i<=288;i++) {
                float speed=ReflectionHelpers.getField(video,"speed");
                elapsed+=1000.0/(24*speed);
                advance(Math.round(elapsed)-(SystemClock.uptimeMillis()-trace.started));
                trace.frame=i;
                if(i<288) {
                    if(i%2==0) listener.progress(i*1000/24);
                    video.onSurfaceTextureUpdated(surface);
                    advance(0);
                }
            }
            trace.finished=true;
            ReflectionHelpers.callInstanceMethod(video,"complete");
            advance(delay+100);
            assertEquals(0,trace.inFlight);
            assertEquals(trace.requested,trace.received);
            assertTrue(controls.lookup(top,"Repetir").isShown());
            assertTrue(controls.lookup(top,"Ver detecção").isShown());
            float speed=ReflectionHelpers.getField(video,"speed");
            List<Integer> ages=trace.ages;
            assertFalse(ages.isEmpty());
            int last=ages.get(ages.size()-1);
            Collections.sort(ages);
            System.out.printf(Locale.ROOT,
                "delay %d %s speed %.3f duration %.2fs results %d median %dms last %dms >=400ms %d%n",
                delay,auto?"auto":"1x",speed,elapsed/1000,ages.size(),ages.get(ages.size()/2),last,trace.late);
            if(!auto) assertEquals(1f,speed,0);
            if(auto && delay<=2500) assertTrue(last<400);
            if(auto && delay>=500) assertTrue(speed<1);
            surface.release();
        } finally {ShadowMediaPlayer.resetStaticState();}
    }
}
