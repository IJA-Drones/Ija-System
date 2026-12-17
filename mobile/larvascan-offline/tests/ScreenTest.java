package br.com.ijadrones.larvascan;
import android.app.*;
import android.content.*;
import android.view.*;
import android.widget.*;
import static org.junit.Assert.*;
import org.junit.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowMediaPlayer;
import org.robolectric.util.ReflectionHelpers;
import android.os.Looper;
import android.graphics.SurfaceTexture;
import java.util.concurrent.*;
import java.io.File;
import android.os.Messenger;
import android.os.Handler;
import android.os.Message;
import org.robolectric.annotation.Implements;
import org.robolectric.annotation.Implementation;
import android.graphics.Bitmap;

import java.nio.ByteBuffer;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=22, qualifiers="w800dp-h480dp-land-mdpi")
public class ScreenTest {
    Button lookup(View v,String label) {
        if(v instanceof Button && ((Button)v).getText().toString().equals(label)) return (Button)v;
        if(v instanceof ViewGroup) {
            ViewGroup g=(ViewGroup)v;
            for(int i=0;i<g.getChildCount();i++) {
                Button b=lookup(g.getChildAt(i),label);
                if(b!=null) return b;
            }
        }
        return null;
    }
    private void compactLayout() {
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            int w=a.getResources().getDisplayMetrics().widthPixels;
            int h=a.getResources().getDisplayMetrics().heightPixels;
            for(String name:new String[]{"Pessoas","Carros","Água","Larvas","Carros"}) {
                lookup(top,name).performClick();
                top.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
                top.layout(0,0,w,h);
                for(String text:new String[]{"Água","Larvas","Pessoas","Carros","Mais ▾","Ao vivo","Abrir vídeo"}) {
                    Button btn=lookup(top,text);
                    assertNotNull(text,btn);assertTrue(text,btn.isShown());
                    assertTrue(text+" width="+btn.getWidth(),btn.getWidth()>0);
                    assertTrue(text,btn.getMeasuredWidth()>=btn.getPaint().measureText(text)-1);
                    int[] at={0,0};btn.getLocationOnScreen(at);
                    assertTrue(text,at[0]>=0 && at[0]+btn.getWidth()<=w+1);
                }
            }
            assertTrue(lookup(top,"Carros").isSelected());
            assertFalse(lookup(top,"Rápido").isShown());
            lookup(top,"Registros").performClick();
            AlertDialog history=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(history.isShowing());history.dismiss();
            lookup(top,"Mais ▾").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(1);
            advance(80);
            assertEquals(Detector.SHALLOW,(int)ReflectionHelpers.getField(a,"mode"));
            lookup(top,"Carros").performClick();
            a.onActivityResult(12,Activity.RESULT_OK,new Intent());
            advance(50);
            Intent service=Shadows.shadowOf(a).getNextStartedService();
            assertEquals(Detector.CARS,service.getIntExtra("mode",-1));
            assertEquals(LiveService.class.getName(),service.getComponent().getClassName());
        }
    }
    @Test @Config(qualifiers="w640dp-h360dp-land-mdpi") public void compactToolbar640(){compactLayout();}
    @Test @Config(qualifiers="w960dp-h540dp-land-xhdpi") public void compactToolbar1080(){compactLayout();}
    @Test @Config(qualifiers="w540dp-h320dp-land-mdpi") public void compactToolbar540(){compactLayout();}
    @Test public void carsUseOneNetworkAndRoundTripTheCarBox() throws Exception {
        assertTrue(Detector.directOnnx(Detector.CARS));
        assertTrue(Detector.nano(Detector.CARS));
        assertEquals(Detector.FILES[Detector.PEOPLE],Detector.FILES[Detector.CARS]);
        Detector.Box b=new Detector.Box(Detector.CAR_BOX,.8f,.1f,.2f,.4f,.5f);
        FrameAnalyzer.Result r=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),41,false,Detector.CARS);
        FrameAnalyzer.Result out=AnalysisService.decode(AnalysisService.encode(r),Detector.CARS);
        assertEquals(Detector.CAR_BOX,out.boxes.get(0).kind);
        assertTrue(out.label().contains("1 carro"));
        assertFalse(LarvaAlert.present(out));
        android.graphics.Rect region=VehicleClient.region(b,1280,720);
        assertTrue(region.contains(129,145));
        assertTrue(region.width()>380 && region.height()>210);
        Bitmap shot=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
        Bitmap preview=VehicleClient.preview(shot);
        assertTrue(preview.getWidth()*preview.getHeight()<=125000);
        ScanView overlay=new ScanView(RuntimeEnvironment.getApplication(),true);
        overlay.layout(0,0,540,320);overlay.show(null,out,out.label());
        overlay.draw(new android.graphics.Canvas(shot));
        shot.recycle();preview.recycle();
    }
    @Test public void savedFleetRemainsSeparateFromHistory() throws Exception {
        if(!Boolean.getBoolean("withOS")) return;
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            a.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
            try(java.io.DataInputStream input=new java.io.DataInputStream(a.getAssets().open("veiculos/frota.bin"))) {
                java.util.List<VehicleVision.Vehicle> directory=VehicleVision.directory(input);
                assertEquals(3,directory.size());
                assertEquals("",VehicleVision.registered(directory,"ABC1234"));
                assertEquals("",VehicleVision.registered(directory,directory.get(0).suffix));
                assertEquals("Renault Master",directory.get(2).name);
            }
            VehicleBook.add(a,"","",VehicleVision.POSSIBLE,"Vídeo");
            assertEquals(1,VehicleBook.entries(a).length());
            assertFalse(VehicleBook.title("","Toyota Hilux",VehicleVision.POSSIBLE).contains("Hilux"));
            assertTrue(VehicleBook.title("ABC1234","Renault Master",VehicleVision.MATCH).contains("Renault"));
            a.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
            VehicleBook.show(a);
            AlertDialog menu=ShadowAlertDialog.getLatestAlertDialog();
            assertEquals("Frota",menu.getButton(AlertDialog.BUTTON_POSITIVE).getText().toString());
            menu.getButton(AlertDialog.BUTTON_POSITIVE).performClick();advance(100);
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            assertNotSame(menu,dialog);
            TextView roster=dialog.findViewById(android.R.id.message);
            assertTrue(roster.getText().toString().contains("Toyota Hilux"));
            assertTrue(roster.getText().toString().contains("Renault Master"));
            assertEquals(3,roster.getText().toString().split("\n").length);
            dialog.dismiss();
        }
    }
    @Test public void truckRowsRequireThreeSeparateBoxesAndAlignment() {
        java.util.List<Detector.Box> rows=new java.util.ArrayList<>();
        for(int i=0;i<3;i++)
            rows.add(new Detector.Box(Detector.CAR_BOX,i==0?.34f:.25f,.1f+i*.22f,i==0?.2f:.3f,.30f+i*.22f,.48f));
        assertEquals(3,People.withRows(new java.util.ArrayList<>(),new java.util.ArrayList<>(rows)).size());
        assertTrue(People.withRows(new java.util.ArrayList<>(),new java.util.ArrayList<>(rows.subList(0,2))).isEmpty());
        rows.set(2,new Detector.Box(Detector.CAR_BOX,.30f,.55f,.1f,.75f,.26f));
        assertTrue(People.withRows(new java.util.ArrayList<>(),rows).isEmpty());
    }
    @Test public void plateRulesAndNotes() throws Exception {
        assertEquals("ABC1D23",VehicleVision.plate("abc-1d23"));
        assertEquals("ABC1234",VehicleVision.plate("ABC-1234"));
        assertTrue(VehicleVision.plate("ABC12").isEmpty());
        assertTrue(VehicleVision.plate("A8C1D23").isEmpty());
        float[] matrix=new float[9*37];
        String sample="ABC1D23__";
        for(int i=0;i<9;i++) matrix[i*37+VehicleVision.ALPHABET.indexOf(sample.charAt(i))]=.97f;
        assertEquals("ABC1D23",VehicleVision.readText(java.nio.FloatBuffer.wrap(matrix)));
        matrix[VehicleVision.ALPHABET.indexOf('A')]=.41f;
        assertEquals("",VehicleVision.readText(java.nio.FloatBuffer.wrap(matrix)));
        Context context=RuntimeEnvironment.getApplication();
        context.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
        VehicleBook.add(context,"ABC1234","teste",0,"Vídeo");
        VehicleBook.add(context,"ABC1234","teste",0,"Vídeo");
        assertEquals(1,VehicleBook.entries(context).length());
        VehicleBook.add(context,"","",0,"Vídeo");
        assertEquals(1,VehicleBook.entries(context).length());
        for(int i=0;i<64;i++) VehicleBook.add(context,"","carro "+i,0,"Vídeo");
        assertEquals(60,VehicleBook.entries(context).length());
        assertTrue(VehicleBook.title("",VehicleVision.COMPANY,VehicleVision.POSSIBLE).contains("Possível"));
        assertTrue(VehicleBook.title("ABC1234",VehicleVision.COMPANY,VehicleVision.MATCH).contains("Placa IJA"));
        context.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
    }
    @Test public void boundedVehicleWorkerAndPrivateReview() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        app.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
        java.util.ArrayList<Message> jobs=new java.util.ArrayList<>();
        Messenger remote=new Messenger(new Handler(Looper.getMainLooper(),message->{
            jobs.add(Message.obtain(message));
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,VehicleService.class),remote.getBinder());
        java.util.ArrayList<String> labels=new java.util.ArrayList<>();
        Bitmap screen=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
        Detector.Box b=new Detector.Box(Detector.CAR_BOX,.8f,.08f,.08f,.91f,.88f);
        FrameAnalyzer.Result r=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),36,false,Detector.CARS);
        try(VehicleClient client=new VehicleClient(app,labels::add)) {
            client.offer(screen,r,"Ao vivo");
            client.offer(screen,r,"Ao vivo");
            advance(120);
            assertEquals(1,jobs.size());
            Bitmap crop=jobs.get(0).getData().getParcelable("crop");
            assertTrue(crop.getWidth()*crop.getHeight()<=175000);
            Message answer=Message.obtain(null,1,jobs.get(0).arg1,0);
            answer.getData().putString("plate","ABC1D23");
            answer.getData().putString("model","Exemplo");
            jobs.get(0).replyTo.send(answer);advance(100);
            assertEquals(1,labels.size());
            assertEquals("ABC1D23",VehicleBook.entries(app).getJSONObject(0).getString("plate"));
            client.offer(screen,r,"Ao vivo");advance(150);
            assertEquals(1,jobs.size());
            advance(1500);
            client.offer(screen,r,"Ao vivo");advance(100);
            assertEquals(2,jobs.size());
        }
        Message old=Message.obtain(null,1,jobs.get(1).arg1,0);
        old.getData().putString("plate","ZZZ4567");
        jobs.get(1).replyTo.send(old);advance(100);
        assertEquals(1,labels.size());
        assertEquals(1,VehicleBook.entries(app).length());
        screen.recycle();
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            VehicleBook.show(a);
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(0);
            AlertDialog editor=ShadowAlertDialog.getLatestAlertDialog();
            editor.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(100);
            assertTrue(VehicleBook.entries(app).getJSONObject(0).getBoolean("manual"));
            AlertDialog history=ShadowAlertDialog.getLatestAlertDialog();
            assertEquals("Limpar tudo",history.getButton(AlertDialog.BUTTON_NEUTRAL).getText().toString());
            history.getButton(AlertDialog.BUTTON_NEUTRAL).performClick();
            advance(100);
            AlertDialog confirm=ShadowAlertDialog.getLatestAlertDialog();
            assertNotSame(history,confirm);
            assertEquals("Apagar",confirm.getButton(AlertDialog.BUTTON_POSITIVE).getText().toString());
            assertEquals(1,VehicleBook.entries(app).length());
            confirm.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(100);assertEquals(0,VehicleBook.entries(app).length());
        }
    }
    @Test public void launchModePickerAndConsent() throws Exception {
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            assertEquals(22,android.os.Build.VERSION.SDK_INT);
            assertTrue(lookup(top,"Água").isSelected());
            assertTrue(lookup(top,"Rápido").isShown());
            lookup(top,"Rápido").performClick();
            assertTrue(lookup(top,"Detalhado").isShown());
            lookup(top,"Detalhado").performClick();
            assertTrue(lookup(top,"Abrir vídeo").isShown());
            for (String stage:Detector.TITLES) {
                Button b=lookup(top,stage);
                assertTrue(b.isShown());
                b.performClick();
                assertTrue(b.isSelected());
            }
            assertNull(lookup(top,"Testar com pedestres"));
            assertNull(lookup(top,"Testar com clipe integrado"));
            try(java.io.InputStream detector=a.getAssets().open("pessoas.onnx");
                java.io.InputStream f=a.getAssets().open("areas.onnx")) {
                assertTrue(detector.available()>3000000 && f.available()>3000000);
            }
            lookup(top,"Abrir vídeo").performClick();
            Intent file=Shadows.shadowOf(a).getNextStartedActivity();
            assertTrue(file.getBooleanExtra(Intent.EXTRA_LOCAL_ONLY,false));
            assertEquals("video/*",file.getType());
            lookup(top,"Ao vivo").performClick();
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(dialog.isShowing());
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
            assertFalse(LiveService.running);
            a.onActivityResult(12,Activity.RESULT_CANCELED,null);
            assertFalse(LiveService.running);
        }
    }
    @Implements(Activity.class)
    public static class NoMinimizeActivity extends org.robolectric.shadows.ShadowActivity {
        @Implementation protected boolean moveTaskToBack(boolean nonRoot) {
            throw new AssertionError("Sharing must never send the task to the launcher");
        }
    }
    private android.os.ResultReceiver authorize(MainActivity a) {
        a.onActivityResult(12,Activity.RESULT_OK,new Intent());
        advance(50);
        Intent request=Shadows.shadowOf(a).getNextStartedService();
        assertEquals(LiveService.class.getName(),request.getComponent().getClassName());
        assertNotNull(request.getParcelableExtra("consent"));
        assertNull(Shadows.shadowOf(a).getNextStartedActivity());
        assertTrue(ShadowAlertDialog.getLatestAlertDialog().isShowing());
        assertFalse(LiveService.cameraRequested);
        assertFalse(a.isFinishing());
        return request.getParcelableExtra("reply");
    }
    private AlertDialog sendReady(MainActivity a) {
        authorize(a).send(LiveService.READY,android.os.Bundle.EMPTY);
        advance(120);
        AlertDialog chooser=ShadowAlertDialog.getLatestAlertDialog();
        assertTrue(chooser.isShowing());
        assertEquals(3,chooser.getListView().getCount());
        assertNull(Shadows.shadowOf(a).getNextStartedActivity());
        assertFalse(LiveService.cameraRequested);
        return chooser;
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void consentStaysInAppAndCancelReleasesService() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            AlertDialog chooser=sendReady(a);
            chooser.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
            advance(400);
            assertNotNull(Shadows.shadowOf(a).getNextStoppedService());
            assertFalse(chooser.isShowing());
            assertFalse(a.isFinishing());
            assertTrue(lookup(a.getWindow().getDecorView(),"Abrir vídeo").isShown());
        }
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void missingDjiKeepsManualChoiceAndStopsOnReturn() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            AlertDialog chooser=sendReady(a);
            Shadows.shadowOf(chooser).clickOnItem(0);
            advance(100);
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            AlertDialog fallback=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(fallback.isShowing());
            Shadows.shadowOf(fallback).clickOnItem(2);
            advance(100);
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            assertFalse(LiveService.cameraRequested);
            c.pause().stop();
            assertTrue(LiveService.cameraRequested);
            c.restart().start().resume();
            advance(300);
            assertFalse(LiveService.cameraRequested);
            assertNotNull(Shadows.shadowOf(a).getNextStoppedService());
            assertFalse(a.isFinishing());
        }
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void opensPilotOnlyAfterUserSelectsIt() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            ComponentName pilot=new ComponentName("com.dji.industry.pilot","com.dji.industry.pilot.TestActivity");
            IntentFilter launcher=new IntentFilter(Intent.ACTION_MAIN);
            launcher.addCategory(Intent.CATEGORY_LAUNCHER);
            Shadows.shadowOf(a.getPackageManager()).addActivityIfNotPresent(pilot);
            Shadows.shadowOf(a.getPackageManager()).addIntentFilterForActivity(pilot,launcher);
            AlertDialog chooser=sendReady(a);
            Shadows.shadowOf(chooser).clickOnItem(0);
            advance(80);
            assertEquals(pilot,Shadows.shadowOf(a).getNextStartedActivity().getComponent());
            assertFalse(a.isFinishing());
        }
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void sharingTimeoutNeverLaunchesAnotherAppEvenIfLate() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            android.os.ResultReceiver delayed=authorize(a);
            advance(13000);
            delayed.send(LiveService.READY,android.os.Bundle.EMPTY);
            advance(100);
            assertFalse(ShadowAlertDialog.getLatestAlertDialog().isShowing());
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            assertNotNull(Shadows.shadowOf(a).getNextStoppedService());
            assertFalse(a.isFinishing());
            TextView status=ReflectionHelpers.getField(a,"status");
            assertTrue(status.getText().toString().contains("T01"));
        }
    }
    @Test @Config(shadows=SimulatedTexture.class)
    public void bundledOrdersRequireAClickAndSeekToEightSeconds() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        Messenger answers=new Messenger(new Handler(Looper.getMainLooper(),m->{
            Message r=Message.obtain(null,1,m.arg1,m.arg2);
            r.setData(AnalysisService.encode(new FrameAnalyzer.Result(java.util.Collections.emptyList(),1,false,m.arg2)));
            try {m.replyTo.send(r);} catch(android.os.RemoteException e) {fail();}
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),answers.getBinder());
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(12000,10));
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            if(Boolean.getBoolean("withOS")) assertEquals(3,a.getAssets().list("os").length);
            if(a.getAssets().list("os").length==0) {
                assertNull(lookup(top,"Vídeos de OS"));
                return;
            }
            for(int i=0;i<3;i++) {
                assertNull(ReflectionHelpers.getField(a,"video"));
                lookup(top,"Vídeos de OS").performClick();
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                assertTrue(dialog.getListView().getItemAtPosition(i).toString().contains(""+VideoReader.ORDERS[i]));
                assertNull(ReflectionHelpers.getField(a,"video"));
                Shadows.shadowOf(dialog).clickOnItem(i);
                advance(100);
                VideoReader reader=ReflectionHelpers.getField(a,"video");
                assertEquals(VideoReader.clipPath(i),ReflectionHelpers.getField(reader,"asset"));
                SurfaceTexture st=new SurfaceTexture(0);
                reader.onSurfaceTextureAvailable(st,640,360);
                advance(500);
                reader.onSurfaceTextureUpdated(st);
                advance(1000);
                SeekBar seek=ReflectionHelpers.getField(a,"seek");
                assertTrue(seek.getProgress()>700);
                assertTrue(lookup(top,"Ir a 8 s").isShown());
                lookup(top,"Ir a 8 s").performClick();
                advance(500);
                assertEquals(8000,seek.getProgress());
                assertTrue(lookup(top,"Continuar").isShown());
                lookup(top,"Larvas").performClick();
                advance(700);
                assertEquals(8000,seek.getProgress());
                assertNotNull(ReflectionHelpers.getField(a,"client"));
                a.onBackPressed();
                assertFalse(a.isFinishing());
                st.release();
            }
        } finally {ShadowMediaPlayer.resetStaticState();}
    }
    @Test public void liveFrameWithPaddingAndOffset() {
        ByteBuffer raw=ByteBuffer.allocate(30);
        raw.position(2);
        raw.put(new byte[]{10,20,30,0, 40,50,60,0, 0,0,0,0, 70,80,90,0, -1,0,0,0});
        raw.position(2);
        int[] result=new int[4];
        LiveService.readRgba(raw,12,4,2,2,result);
        assertArrayEquals(new int[]{0xff0a141e,0xff28323c,0xff46505a,0xffff0000},result);
    }
    @Test public void liveServiceRejectsMissingConsent() {
        org.robolectric.android.controller.ServiceController<LiveService> c=Robolectric.buildService(LiveService.class).create();
        LiveService s=c.get();
        assertEquals(Service.START_NOT_STICKY,s.onStartCommand(new Intent(),0,1));
        assertFalse(LiveService.running);
        assertTrue(Shadows.shadowOf(s).isStoppedBySelf());
        c.destroy();
        LiveService.lastReport=null;
    }
    private void advance(long ms) {
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(ms,TimeUnit.MILLISECONDS);
    }
    @Test public void fileUsesIndependentAndroidClock() throws Exception {
        Application a=RuntimeEnvironment.getApplication();
        int[] observed=new int[3];
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(10000,15));
        VideoReader.Listener sink=new VideoReader.Listener(){
            public void prepared(int length) {observed[0]=length;}
            public void progress(int pos) {observed[1]=pos;}
            public void failed(String msg) {fail(msg);}
            public void frameAvailable() {observed[2]++;}
            public void finished() {}
        };
        File placeholder=File.createTempFile("video",".mp4",a.getCacheDir());
        try(VideoReader reader=new VideoReader(a,sink)) {
            reader.open(android.net.Uri.fromFile(placeholder));
            reader.onSurfaceTextureAvailable(new SurfaceTexture(0),640,360);
            advance(100);
            assertEquals(10000,observed[0]);
            reader.start();
            advance(2500);
            assertTrue(observed[1]>=2400);
            reader.pause();
            int stopped=observed[1];
            advance(1000);
            assertEquals(stopped,observed[1]);
            reader.start();
            advance(1200);
            assertTrue(observed[1]>=stopped+1100);
        } finally {
            ShadowMediaPlayer.resetStaticState();
            placeholder.delete();
        }
    }
    @Implements(TextureView.class)
    public static class SimulatedTexture extends org.robolectric.shadows.ShadowView {
        @Implementation protected boolean isAvailable() {return true;}
        @Implementation protected Bitmap getBitmap(int w,int h) {
            assertTrue(w*h<=125000);
            return Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        }
    }

    @Test @Config(shadows=SimulatedTexture.class)
    public void playerWaitsAfterWorkerDisconnectAndTimeout() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",3840);
            ReflectionHelpers.setField(shadow,"videoHeight",2160);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(360000,10));
        ComponentName component=new ComponentName(app,AnalysisService.class);
        int[] requests={0};
        Messenger silent=new Messenger(new Handler(Looper.getMainLooper(),m->{requests[0]++;return true;}));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(component,silent.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SeekBar seek=ReflectionHelpers.getField(a,"seek");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(200);
            reader.onSurfaceTextureUpdated(st);
            advance(2000);
            assertEquals(0,seek.getProgress());
            assertFalse(lookup(top,"Aguardar").isEnabled());
            assertEquals(1,requests[0]);
            AnalysisClient client=ReflectionHelpers.getField(a,"client");
            client.onServiceDisconnected(component);
            advance(500);
            assertTrue(client.backup());
            assertEquals(2,requests[0]);
            advance(20500);
            assertNull(ReflectionHelpers.getField(a,"client"));
            assertTrue(lookup(top,"Tentar IA").isEnabled());
            assertEquals(0,seek.getProgress());
            lookup(top,"Tentar IA").performClick();
            advance(100);
            a.onTrimMemory(ComponentCallbacks2.TRIM_MEMORY_RUNNING_CRITICAL);
            assertNull(ReflectionHelpers.getField(a,"client"));
            assertEquals(0,seek.getProgress());
            assertFalse(a.isFinishing());
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void emptyPlayerCanSwitchWaterAndLarvaeWithoutStartingAnyService() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            for(int i=0;i<100;i++) {
                for(String label:new String[]{"Larvas","Água rasa","Água"}) {
                    Button b=lookup(top,label);
                    b.performClick();
                    assertTrue(b.isSelected());
                }
            }
            advance(2000);
            assertNull(ReflectionHelpers.getField(a,"client"));
            assertNull(ReflectionHelpers.getField(a,"video"));
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            assertNull(Shadows.shadowOf(a).getNextStartedService());
            assertFalse(a.isFinishing());
            assertTrue(lookup(top,"Abrir vídeo").isShown());
        }
    }

    private FrameAnalyzer.Result rendered(VideoReader reader) {
        ScanView marks=ReflectionHelpers.getField(reader,"marks");
        return ReflectionHelpers.getField(marks,"result");
    }

    @Test @Config(shadows=SimulatedTexture.class)
    public void fileWaterToLarvaeKeepsClockAndFiltersOnPause() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",1280);
            ReflectionHelpers.setField(shadow,"videoHeight",720);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(80000,10));
        java.util.ArrayList<Integer> seen=new java.util.ArrayList<>();
        Messenger answers=new Messenger(new Handler(Looper.getMainLooper(),m->{
            seen.add(m.arg2);
            java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
            if(m.arg2==Detector.LARVAE) boxes.add(new Detector.Box(2,.48f,.3f,.2f,.31f,.25f));
            else {
                boxes.add(new Detector.Box(0,.7f,.3f,.2f,.6f,.4f));
                boxes.add(new Detector.Box(1,.5f,.1f,.1f,.3f,.3f));
            }
            Message reply=Message.obtain(null,1,m.arg1,m.arg2);
            reply.setData(AnalysisService.encode(new FrameAnalyzer.Result(boxes,75,false,m.arg2)));
            try {m.replyTo.send(reply);} catch(android.os.RemoteException e) {fail();}
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),answers.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SeekBar seek=ReflectionHelpers.getField(a,"seek");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(1000);
            reader.onSurfaceTextureUpdated(st);
            assertEquals(0,seek.getProgress());
            advance(100);
            assertEquals(2,rendered(reader).boxes.size());
            reader.performClick();
            assertFalse(lookup(top,"Ao vivo").isShown());
            reader.performClick();
            assertTrue(lookup(top,"Ao vivo").isShown());
            assertEquals(Detector.WATER,(int)seen.get(0));
            int start=seek.getProgress();
            lookup(top,"Larvas").performClick();
            assertNull(rendered(reader));
            advance(500);
            assertTrue(seek.getProgress()>start);
            assertEquals(Detector.LARVAE,rendered(reader).stage);
            assertTrue(lookup(top,"Pausar").isShown());
            lookup(top,"Pausar").performClick();
            int stopped=seek.getProgress();
            advance(200);
            lookup(top,"Água rasa").performClick();
            lookup(top,"Larvas").performClick();
            lookup(top,"Água").performClick();
            advance(400);
            assertEquals(Detector.WATER,rendered(reader).stage);
            assertFalse(seen.contains(Detector.SHALLOW));
            lookup(top,"Água + recipientes ▾").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(2);
            advance(500);
            assertEquals(1,rendered(reader).boxes.size());
            assertEquals(1,rendered(reader).boxes.get(0).kind);
            lookup(top,"Só recipientes ▾").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(1);
            advance(500);
            assertEquals(1,rendered(reader).boxes.size());
            assertEquals(0,rendered(reader).boxes.get(0).kind);
            lookup(top,"Larvas").performClick();
            advance(400);
            assertEquals(2,rendered(reader).boxes.get(0).kind);
            assertEquals(stopped,seek.getProgress());
            assertSame(reader,ReflectionHelpers.getField(a,"video"));
            assertFalse(a.isFinishing());
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }

    @Test @Config(shadows=SimulatedTexture.class)
    public void synchronizedBoxesKeepTheSourceBitmapEvenAfterALateResponse() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(12000,10));
        java.util.ArrayList<Message> pending=new java.util.ArrayList<>();
        Messenger replies=new Messenger(new Handler(Looper.getMainLooper(),m->{
            pending.add(Message.obtain(m));return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(
            new ComponentName(app,AnalysisService.class),replies.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Larvas").performClick();
            if(lookup(top,"Som ligado")!=null) lookup(top,"Som ligado").performClick();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(500);ReflectionHelpers.setField(reader,"custom",true);
            reader.onSurfaceTextureUpdated(st);advance(20);
            completeInference(pending.get(0),-1);advance(40);
            lookup(top,"1×").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(6);
            assertTrue(lookup(top,"Quadros").isShown());
            reader.onSurfaceTextureUpdated(st);advance(20);
            Bitmap source=ReflectionHelpers.getField(a,"sentFrame");
            assertNotNull(source);
            advance(635);
            VideoReader.Listener listener=ReflectionHelpers.getField(reader,"listener");
            listener.progress(655);reader.onSurfaceTextureUpdated(st);
            completeInference(pending.get(1),2);advance(25);
            ScanView marks=ReflectionHelpers.getField(reader,"marks");
            assertTrue(LarvaAlert.present(rendered(reader)));
            assertSame(source,ReflectionHelpers.getField(marks,"frame"));
            assertNotSame(source,ReflectionHelpers.getField(a,"sentFrame"));
            assertEquals(.125f,(float)ReflectionHelpers.getField(reader,"speed"),.001f);
            lookup(top,"Quadros").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(2);
            assertNull(ReflectionHelpers.getField(marks,"frame"));
            assertEquals(1f,(float)ReflectionHelpers.getField(reader,"speed"),.001f);
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }

    @Test public void adaptivePlaybackFollowsTheInferenceBudget() {
        assertEquals(1f,SpeedDecoder.adaptive(0,1),0);
        assertEquals(1f,SpeedDecoder.adaptive(92,1),0);
        assertEquals(.5f,SpeedDecoder.adaptive(400,1),0);
        assertEquals(.5f,SpeedDecoder.adaptive(235,.5f),0);
        assertEquals(.25f,SpeedDecoder.adaptive(840,.5f),0);
        assertEquals(.125f,SpeedDecoder.adaptive(4200,.25f),0);
        assertEquals(1f,SpeedDecoder.adaptive(115,.125f),0);
    }
    @Test @Config(shadows=SimulatedTexture.class)
    public void fastPlayerUsesLatestFrameAndAcceptsEndOfStreamResult() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(12000,10));
        java.util.ArrayList<Message> pending=new java.util.ArrayList<>();
        Messenger replies=new Messenger(new Handler(Looper.getMainLooper(),m->{
            pending.add(Message.obtain(m));return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(
            new ComponentName(app,AnalysisService.class),replies.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Larvas").performClick();
            lookup(top,"Som ligado").performClick();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(500);reader.onSurfaceTextureUpdated(st);advance(25);
            assertEquals(1,pending.size());
            assertTrue(pending.get(0).getData().getBoolean("fast"));
            completeInference(pending.get(0),-1);
            advance(160);reader.onSurfaceTextureUpdated(st);advance(10);
            assertEquals(2,pending.size());
            for(int n=0;n<5;n++) {advance(45);reader.onSurfaceTextureUpdated(st);}
            assertEquals(2,pending.size());
            completeInference(pending.get(1),-1);advance(10);
            assertEquals(3,pending.size());
            assertTrue(pending.get(2).getData().getInt("at")>pending.get(1).getData().getInt("at"));
            ReflectionHelpers.callInstanceMethod(reader,"complete");
            completeInference(pending.get(2),2);advance(40);
            assertTrue(lookup(top,"Ver detecção").isShown());
            assertTrue(LarvaAlert.present(ReflectionHelpers.getField(a,"markedResult")));
            lookup(top,"Rápido").performClick();advance(40);
            assertEquals(4,pending.size());
            assertFalse(pending.get(3).getData().getBoolean("fast"));
            completeInference(pending.get(3),0);advance(40);
            assertTrue(LarvaAlert.present(ReflectionHelpers.getField(a,"markedResult")));
            assertTrue(lookup(top,"Detalhado").isShown());
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }
    private void completeInference(Message request,int kind) throws Exception {
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        if(kind>=0) boxes.add(new Detector.Box(kind,.35f,.2f,.3f,.4f,.5f));
        Message answer=Message.obtain(null,1,request.arg1,request.arg2);
        answer.setData(AnalysisService.encode(new FrameAnalyzer.Result(boxes,145,false,request.arg2)));
        request.replyTo.send(answer);
    }
    @Test public void speedClockAndLarvaeOnlyAlerts() {
        assertEquals(4000,SpeedDecoder.elapsed(1000000,.25f));
        assertEquals(2000,SpeedDecoder.elapsed(1000000,.5f));
        assertEquals(1000,SpeedDecoder.elapsed(1000000,1));
        assertEquals(667,SpeedDecoder.elapsed(1000000,1.5f));
        assertEquals(500,SpeedDecoder.elapsed(1000000,2));
        LarvaAlert a=new LarvaAlert();
        Detector.Box b=new Detector.Box(2,.39f,.12f,.15f,.77f,.91f);
        FrameAnalyzer.Result hit=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),94,false,Detector.LARVAE);
        FrameAnalyzer.Result clear=new FrameAnalyzer.Result(java.util.Collections.emptyList(),94,false,Detector.LARVAE);
        assertFalse(a.trigger(clear,0));
        assertTrue(a.trigger(hit,100));
        assertFalse(a.trigger(hit,400));
        assertFalse(a.trigger(clear,500));
        assertFalse(a.trigger(clear,600));
        assertFalse(a.trigger(hit,1000));
        assertTrue(a.trigger(hit,8300));
    }
    @Test public void binderResultPreservesDetectionCoordinatesAndScore() {
        Detector.Box b=new Detector.Box(4,.95f,.12f,.15f,.77f,.91f);
        FrameAnalyzer.Result r=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),94,false,Detector.FACES);
        FrameAnalyzer.Result out=AnalysisService.decode(AnalysisService.encode(r),Detector.FACES);
        assertEquals(1,out.boxes.size());
        assertEquals(b.left,out.boxes.get(0).left,.001);
        assertEquals(b.score,out.boxes.get(0).score,.001);
        assertEquals(b.kind,out.boxes.get(0).kind);
        assertEquals(94,out.ms);
        assertFalse(out.dark);
    }
}
