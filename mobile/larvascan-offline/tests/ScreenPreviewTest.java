package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.os.Looper;
import android.provider.Settings;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import java.nio.ByteBuffer;
import java.util.Collections;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.TimeUnit;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowSettings;
import org.robolectric.util.ReflectionHelpers;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,qualifiers="w540dp-h275dp-land-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class ScreenPreviewTest {
    @Test public void oneProjectionCanFeedASmallerDetectorWithoutDownscalingTheStream() {
        assertEquals(1280./1920,LiveService.screenScale(.25,1920,1080,true),.00001);
        assertEquals(1280./1920,LiveService.screenScale(.25,1920,1080,false),.00001);
        assertEquals(1280./1920,LiveService.screenScale(.25,1080,1920,false),.00001);
        assertEquals(.75,LiveService.screenScale(.75,1920,1080,false),.00001);
        assertEquals(1.,LiveService.screenScale(.5,640,360,false),.00001);
        Bitmap source=Bitmap.createBitmap(960,540,Bitmap.Config.ARGB_8888);
        source.eraseColor(Color.BLUE);
        Bitmap model=Bitmap.createBitmap(470,264,Bitmap.Config.ARGB_8888);
        ScreenPreview.scale(source,960,model);
        assertEquals(Color.BLUE,model.getPixel(469,263));
        model.eraseColor(Color.RED);
        assertEquals(Color.BLUE,source.getPixel(959,539));
        model.recycle();
        source.recycle();
    }

    @Test public void gpuLimitsRealRefreshesAndDoesNotRepeatStaticFrames() {
        for(int fps:new int[]{30,60}) {
            VideoMirror.Pacer pacer=new VideoMirror.Pacer(fps);
            int frames=0;
            for(int i=0;i<600;i++) {
                long timestamp=1000000000L+i*1000000000L/60+(i%2==0?600000L:-600000L);
                if(pacer.due(timestamp)) frames++;
                assertFalse(pacer.due(timestamp));
            }
            assertEquals(fps*10,frames);
            assertTrue(pacer.due(999000000000L));
            assertFalse(pacer.due(999000000000L));
        }
    }

    @Test public void packedAndPaddedFramesAreIndependentAndPreserveLastRow() {
        ScreenPreview preview=new ScreenPreview();
        for(int pitch:new int[]{8,12}) {
            ByteBuffer raw=ByteBuffer.allocateDirect(3+pitch+8);
            raw.position(3);
            raw.put(new byte[]{-1,0,0,-1,0,-1,0,-1});
            raw.position(3+pitch);
            raw.put(new byte[]{0,0,-1,-1,-1,-1,0,-1});
            raw.position(3);
            Bitmap frame=preview.copy(2,2,raw,pitch,4,640);
            assertEquals(3,raw.position());
            raw.put(3,(byte)0);
            assertEquals(Color.RED,frame.getPixel(0,0));
            assertEquals(Color.GREEN,frame.getPixel(1,0));
            assertEquals(Color.BLUE,frame.getPixel(0,1));
            assertEquals(Color.YELLOW,frame.getPixel(1,1));
            frame.recycle();
            raw.limit(raw.limit()-1);
            assertNull(preview.copy(2,2,raw,pitch,4,640));
        }
        ByteBuffer large=ByteBuffer.allocateDirect(1280*720*4);
        Bitmap reduced=preview.copy(1280,720,large,1280*4,4,640);
        assertEquals(640,reduced.getWidth());
        assertEquals(360,reduced.getHeight());
        reduced.recycle();
        preview.release();
    }

    @Test public void scalingOmitsRowPaddingAndReusesOnlyReturnedImages() {
        ScreenPreview preview=new ScreenPreview();
        ByteBuffer frame=ByteBuffer.allocateDirect(6*4*2);
        for(int y=0;y<2;y++) {
            for(int x=0;x<6;x++) frame.put(x<4?new byte[]{-1,0,0,-1}:new byte[]{0,0,-1,-1});
        }
        frame.flip();
        Bitmap first=preview.copy(4,2,frame,24,4,2);
        assertEquals(Color.RED,first.getPixel(1,0));
        Bitmap second=preview.copy(4,2,frame,24,4,2);
        assertNotSame(first,second);
        preview.reclaim(first);
        Bitmap third=preview.copy(4,2,frame,24,4,2);
        assertSame(first,third);
        preview.reclaim(second);
        preview.release();
        preview.reclaim(third);
        assertTrue(second.isRecycled());
        assertTrue(third.isRecycled());
    }

    @Test public void sameFrameAnnotationDoesNotChangeDetectorInputOrLeakIntoNextFrame() {
        ScanView layer=new ScanView(RuntimeEnvironment.getApplication(),true,1f);
        Bitmap frame=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
        frame.eraseColor(Color.BLACK);
        Detector.Box box=new Detector.Box(0,.95f,.25f,.25f,.75f,.75f);
        FrameAnalyzer.Result detected=new FrameAnalyzer.Result(Collections.singletonList(box),80,false,Detector.WATER);
        ScreenPreview preview=new ScreenPreview();
        Bitmap marked=preview.marked(frame,detected,layer,640);
        assertEquals(640,marked.getWidth());
        assertEquals(360,marked.getHeight());
        assertTrue(Color.blue(marked.getPixel(160,184))>128);
        assertEquals(Color.BLACK,frame.getPixel(320,368));
        FrameAnalyzer.Result empty=new FrameAnalyzer.Result(Collections.emptyList(),65,false,Detector.WATER);
        Bitmap next=preview.marked(frame,empty,layer,640);
        assertEquals(Color.BLACK,next.getPixel(160,184));
        assertTrue(Color.blue(marked.getPixel(160,184))>128);
        frame.recycle();marked.recycle();next.recycle();
    }

    private static Button button(View v,String label) {
        if(v instanceof Button && label.contentEquals(((Button)v).getText())) return (Button)v;
        if(v instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)v;
            for(int i=0;i<group.getChildCount();i++) {
                Button match=button(group.getChildAt(i),label);
                if(match!=null) return match;
            }
        }
        return null;
    }

    @Test public void overlaySettingsNeverStartCaptureAndReturnToLocalByDefault() {
        ShadowSettings.setCanDrawOverlays(false);
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            button(a.getWindow().getDecorView(),"Ao vivo").performClick();
            AlertDialog setup=ShadowAlertDialog.getLatestAlertDialog();
            Button start=button(setup.getWindow().getDecorView(),"Iniciar IA local");
            start.performClick();
            AlertDialog prompt=ShadowAlertDialog.getLatestAlertDialog();
            assertNotSame(setup,prompt);
            prompt.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertTrue(setup.isShowing());
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());

            start.performClick();
            ShadowAlertDialog.getLatestAlertDialog().getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            Intent settings=Shadows.shadowOf(a).getNextStartedActivity();
            assertEquals(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,settings.getAction());
            assertEquals("package:"+a.getPackageName(),settings.getDataString());
            ShadowSettings.setCanDrawOverlays(true);
            a.onActivityResult(14,Activity.RESULT_OK,null);
            View panel=ShadowAlertDialog.getLatestAlertDialog().getWindow().getDecorView();
            assertTrue(button(panel,"Só no controle").isSelected());
            assertNull(button(panel,"Permitir marcações"));
            assertNull(ReflectionHelpers.getField(a,"pendingGrant"));
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            assertNull(Shadows.shadowOf(a).getNextStartedService());
        }
    }

    @Implements(Activity.class)
    public static class RestrictedSettings extends org.robolectric.shadows.ShadowActivity {
        static boolean blockList;
        static int attempts;
        @Implementation protected void startActivityForResult(Intent intent,int request) {
            assertEquals(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,intent.getAction());
            assertEquals(14,request);
            attempts++;
            if(intent.getData()!=null) throw new android.content.ActivityNotFoundException();
            if(blockList) throw new SecurityException();
        }
    }

    @Test @Config(shadows=RestrictedSettings.class)
    public void restrictedControllerTriesSpecialAccessListWithoutStartingCapture() {
        ShadowSettings.setCanDrawOverlays(false);
        for(boolean blocked:new boolean[]{false,true}) {
            RestrictedSettings.blockList=blocked;
            RestrictedSettings.attempts=0;
            try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
                MainActivity a=controller.get();
                button(a.getWindow().getDecorView(),"Ao vivo").performClick();
                AlertDialog setup=ShadowAlertDialog.getLatestAlertDialog();
                button(setup.getWindow().getDecorView(),"Permitir marcações").performClick();
                Shadows.shadowOf(Looper.getMainLooper()).idle();
                assertEquals(2,RestrictedSettings.attempts);
                assertEquals(!blocked,(boolean)ReflectionHelpers.getField(a,"pickingSource"));
                assertNull(ReflectionHelpers.getField(a,"pendingGrant"));
                assertNull(Shadows.shadowOf(a).getNextStartedService());
                if(blocked) {
                    AlertDialog notice=ShadowAlertDialog.getLatestAlertDialog();
                    assertTrue(notice.isShowing());
                    assertEquals("Entendi",notice.getButton(AlertDialog.BUTTON_POSITIVE).getText().toString());
                }
            }
        }
    }

    @Test public void localCaptureNeverPassesAnAgroGrantEvenAfterChangingTheSelection() throws Exception {
        for(boolean paired:new boolean[]{false,true}) {
            ShadowSettings.setCanDrawOverlays(paired);
            try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
                MainActivity activity=controller.get();
                ReportSync sync=ReflectionHelpers.getStaticField(ReportSync.class,"current");
                ExecutorService disk=ReflectionHelpers.getField(sync,"disk");
                disk.submit(()->{}).get(5,TimeUnit.SECONDS);
                ReportQueue.Device original=sync.device;
                sync.device=paired?new ReportQueue.Device("https://example.invalid","IJA 01","synthetic"):null;
                try {
                    button(activity.getWindow().getDecorView(),"Ao vivo").performClick();
                    View panel=ShadowAlertDialog.getLatestAlertDialog().getWindow().getDecorView();
                    assertTrue(button(panel,"Só no controle").isSelected());
                    assertEquals(paired,button(panel,"IA + Agro").isEnabled());
                    assertEquals(paired,button(panel,"Só transmitir").isEnabled());
                    if(paired) {
                        button(panel,"IA + Agro").performClick();
                        button(panel,"Só no controle").performClick();
                    }
                    button(panel,"Iniciar IA local").performClick();
                    if(!paired) {
                        assertNull(Shadows.shadowOf(activity).getNextStartedActivity());
                        ShadowAlertDialog.getLatestAlertDialog().getButton(AlertDialog.BUTTON_NEUTRAL).performClick();
                        Shadows.shadowOf(Looper.getMainLooper()).idle();
                    }
                    assertNotNull(Shadows.shadowOf(activity).getNextStartedActivity());
                    assertNull(ReflectionHelpers.getField(activity,"pendingGrant"));
                    assertNull(Shadows.shadowOf(activity).getNextStartedService());
                    activity.onActivityResult(12,Activity.RESULT_OK,new Intent());
                    Shadows.shadowOf(Looper.getMainLooper()).idle();
                    Intent next=Shadows.shadowOf(activity).getNextStartedService();
                    assertEquals(LiveService.class.getName(),next.getComponent().getClassName());
                    assertFalse(next.hasExtra(LiveSetup.GRANT));
                    assertFalse((boolean)ReflectionHelpers.getField(activity,"previewOnly"));
                } finally {sync.device=original;}
            }
        }
    }

    @Test public void sharingRequiresANewChoiceAndSameLinkedDeviceEveryTime() throws Exception {
        ShadowSettings.setCanDrawOverlays(false);
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            ReportSync sync=ReflectionHelpers.getStaticField(ReportSync.class,"current");
            ExecutorService disk=ReflectionHelpers.getField(sync,"disk");
            disk.submit(()->{}).get(5,TimeUnit.SECONDS);
            ReportQueue.Device original=sync.device;
            ReportQueue.Device drone=new ReportQueue.Device("https://example.invalid","IJA 01","synthetic");
            sync.device=drone;
            try {
                Button live=button(a.getWindow().getDecorView(),"Ao vivo");
                live.performClick();
                AlertDialog first=ShadowAlertDialog.getLatestAlertDialog();
                View panel=first.getWindow().getDecorView();
                assertTrue(button(panel,"Só no controle").isSelected());
                String fast="Até 60 fps na tela · maior consumo de bateria e dados";
                assertEquals(View.GONE,button(panel,fast).getVisibility());
                button(panel,"Só transmitir").performClick();
                CheckBox toggle=(CheckBox)button(panel,fast);
                assertEquals(View.VISIBLE,toggle.getVisibility());
                assertFalse(toggle.isChecked());
                toggle.performClick();
                button(panel,"IA + Agro").performClick();
                assertFalse(toggle.isChecked());
                assertEquals(View.GONE,toggle.getVisibility());
                button(panel,"Transmitir ao Agro").performClick();
                assertNull(ReflectionHelpers.getField(a,"pendingGrant"));
                assertNull(Shadows.shadowOf(a).getNextStartedActivity());
                AlertDialog prompt=ShadowAlertDialog.getLatestAlertDialog();
                assertNotSame(first,prompt);
                prompt.getButton(AlertDialog.BUTTON_NEUTRAL).performClick();
                Shadows.shadowOf(Looper.getMainLooper()).idle();
                assertNotNull(Shadows.shadowOf(a).getNextStartedActivity());
                LiveSetup.Grant grant=ReflectionHelpers.getField(a,"pendingGrant");
                assertTrue(grant.valid());assertFalse(grant.only);assertFalse(grant.prefer60);
                a.onActivityResult(12,Activity.RESULT_CANCELED,null);
                assertNull(ReflectionHelpers.getField(a,"pendingGrant"));
                assertNull(Shadows.shadowOf(a).getNextStartedService());

                live.performClick();
                panel=ShadowAlertDialog.getLatestAlertDialog().getWindow().getDecorView();
                assertTrue(button(panel,"Só no controle").isSelected());
                button(panel,"Só transmitir").performClick();
                button(panel,"Transmitir ao Agro").performClick();
                assertNotNull(Shadows.shadowOf(a).getNextStartedActivity());
                sync.device=new ReportQueue.Device("https://example.invalid","IJA 02","other");
                a.onActivityResult(12,Activity.RESULT_OK,new Intent());
                assertNull(Shadows.shadowOf(a).getNextStartedService());
                assertFalse(grant.valid());

                live.performClick();
                panel=ShadowAlertDialog.getLatestAlertDialog().getWindow().getDecorView();
                button(panel,"Só transmitir").performClick();
                assertFalse(((CheckBox)button(panel,fast)).isChecked());
                button(panel,fast).performClick();
                button(panel,"Transmitir ao Agro").performClick();
                a.onActivityResult(12,Activity.RESULT_OK,new Intent());
                Shadows.shadowOf(Looper.getMainLooper()).idle();
                Intent next=Shadows.shadowOf(a).getNextStartedService();
                LiveSetup.Grant sent=(LiveSetup.Grant)next.getExtras().getBinder(LiveSetup.GRANT);
                assertTrue(sent.valid());assertTrue(sent.only);assertTrue(sent.prefer60);
                assertFalse(next.hasExtra(PlateSearch.EXTRA));
                assertFalse(next.hasExtra(FaceSearch.SESSION));
                assertNull(ReflectionHelpers.getField(a,"pendingGrant"));
            } finally {sync.device=original;}
        }
    }
}
