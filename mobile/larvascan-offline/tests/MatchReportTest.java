package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Rect;
import android.os.Handler;
import android.os.Looper;
import android.os.Message;
import android.os.Messenger;
import android.util.Base64;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import javax.crypto.spec.SecretKeySpec;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.util.ReflectionHelpers;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,qualifiers="w800dp-h435dp-land-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class MatchReportTest {
    private static void advance(int ms) {
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(ms,TimeUnit.MILLISECONDS);
    }

    @Test public void exactTargetRequiresTwoDifferentFramesAndRearmsAfterAbsence() {
        PlateSearch p=new PlateSearch("tst-1a23");
        assertEquals("TST1A23",p.target);
        assertFalse(p.observe("TST1A28",1,20));
        assertFalse(p.observe("TST1A23",2,50));
        assertTrue(p.awaitingSecond(50));
        assertFalse(p.awaitingSecond(10051));
        assertFalse(p.observe("TST1A23",2,1800));
        assertTrue(p.observe("TST1A23",3,2300));
        assertFalse(p.awaitingSecond(2300));
        for(int i=4;i<=80;i++) assertFalse(p.observe("TST1A23",i,i*1400));
        assertFalse(p.observe("TST1A23",81,140000));
        assertTrue(p.observe("TST1A23",82,142000));
        p.resetReadings();
        assertFalse(p.observe("TST1A23",1,205000));
        assertFalse(p.observe("TST1A23",2,219000));
        assertFalse(p.observe("TST1A23",1,220000));
        assertTrue(p.observe("TST1A23",3,221800));
    }

    @Test public void recheckFollowsTheSameRegionWhenOtherCarsChangeOrder() {
        Rect original=new Rect(210,35,380,210);
        Rect moved=new Rect(186,45,365,222);
        Rect other=new Rect(35,32,190,207);
        assertSame(moved,VehicleClient.nearest(Arrays.asList(other,moved),original));
        assertSame(moved,VehicleClient.nearest(Arrays.asList(moved,other),original));
        assertNull(VehicleClient.nearest(Collections.singletonList(other),original));
    }

    @Test public void noFallbackToFullFrameOrSharedBitmap() {
        Bitmap b=Bitmap.createBitmap(320,180,Bitmap.Config.ARGB_8888);
        b.eraseColor(Color.BLUE);
        assertNull(MatchReport.crop(b,new Rect(0,0,320,180)));
        assertNull(MatchReport.crop(b,new Rect(-1,0,35,15)));
        assertNull(MatchReport.crop(b,new Rect(100,100,60,130)));
        Bitmap crop=MatchReport.crop(b,new Rect(12,22,130,70));
        b.eraseColor(Color.YELLOW);
        assertEquals(118,crop.getWidth());assertEquals(48,crop.getHeight());
        assertEquals(Color.BLUE,crop.getPixel(10,10));
        crop.recycle();b.recycle();
    }

    // Capture only synthetic messages. Tests never connect to an external service.
    static final class Sink extends ReportGateway {
        final BlockingQueue<JSONObject> posts=new LinkedBlockingQueue<>();
        @Override Response live(ReportQueue.Device device,String session,String action,byte[] bytes)
                throws org.json.JSONException {
            return new Response(200,new JSONObject().put("assistindo",false));
        }
        @Override Response post(String base,String path,String token,byte[] bytes) throws org.json.JSONException {
            JSONObject payload=new JSONObject(new String(bytes,StandardCharsets.UTF_8));
            posts.add(payload);
            return new Response(201,new JSONObject().put("id",payload.getString("id")));
        }
    }

    private static Bitmap image(JSONObject body) throws Exception {
        byte[] bytes=Base64.decode(body.getString("imagem"),Base64.DEFAULT);
        return BitmapFactory.decodeByteArray(bytes,0,bytes.length);
    }

    private static void waitForDisk(ReportSync sync) throws Exception {
        java.util.concurrent.ExecutorService disk=ReflectionHelpers.getField(sync,"disk");
        disk.submit(()->{}).get(5,TimeUnit.SECONDS);
    }

    @Test public void linkedLocalCaptureAndLateOcrKeepAlertsWithoutSharingCrops() throws Exception {
        Context app=RuntimeEnvironment.getApplication();
        ReportQueue queue=new ReportQueue(app,new SecretKeySpec(new byte[32],"AES"));
        queue.clear(true);
        queue.pair(new ReportQueue.Device("https://example.invalid","Teste","test"));
        Sink sink=new Sink();
        ReportSync sync=new ReportSync(app,queue,sink);
        waitForDisk(sync);
        ReportSync old=ReflectionHelpers.getStaticField(ReportSync.class,"current");
        ReflectionHelpers.setStaticField(ReportSync.class,"current",sync);
        java.util.concurrent.ExecutorService requests=ReflectionHelpers.getField(sync,"requests");
        org.robolectric.android.controller.ServiceController<LiveService> controller=
                Robolectric.buildService(LiveService.class).create();
        LiveService service=controller.get();
        Bitmap frame=Bitmap.createBitmap(400,200,Bitmap.Config.ARGB_8888);
        try {
            LiveService.running=LiveService.cameraRequested=true;
            assertNotNull(sync.device);
            ReflectionHelpers.callInstanceMethod(service,"startStreaming");
            assertNull(ReflectionHelpers.getField(service,"stream"));
            MatchReport reports=ReflectionHelpers.getField(service,"reports");
            FrameAnalyzer.Result face=new FrameAnalyzer.Result(Collections.singletonList(
                    new Detector.Box(4,.99f,.2f,.2f,.4f,.6f)),20,false,Detector.FACES);
            reports.face(service,frame,face.withFace(FaceSearch.State.REVIEW,0),1000);
            FrameAnalyzer.Result cars=new FrameAnalyzer.Result(Collections.singletonList(
                    new Detector.Box(Detector.CAR_BOX,.8f,.1f,.1f,.9f,.9f)),30,false,Detector.CARS);
            List<Message> jobs=new ArrayList<>();
            Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),msg->{
                jobs.add(Message.obtain(msg));return true;
            }));
            Shadows.shadowOf(RuntimeEnvironment.getApplication()).setComponentNameAndServiceForBindService(
                    new ComponentName(app,VehicleService.class),worker.getBinder());
            for(boolean stopBeforeReply:new boolean[]{false,true}) {
                if(stopBeforeReply) {
                    ReflectionHelpers.setField(service,"grant",new LiveSetup.Grant(sync.device,false,false));
                    ReflectionHelpers.setField(service,"stream",new AgroLive(sync.device,s->{},true,sink));
                    assertTrue(reports.allowed(sync.device));
                }
                List<String> alerts=new ArrayList<>();
                try(VehicleClient client=new VehicleClient(app,alerts::add,new PlateSearch("TST1234"),reports)) {
                    for(int i=0;i<2;i++) {
                        client.offer(frame,cars,"Ao vivo",i);
                        advance(120);
                        Message request=jobs.remove(0);
                        if(stopBeforeReply && i==1) {
                            service.onStartCommand(new Intent(LiveService.STOP_STREAM),0,2);
                            assertTrue(LiveService.running);
                            assertFalse(reports.allowed(sync.device));
                        }
                        Message reply=Message.obtain(null,1,request.arg1,0);
                        reply.getData().putString("plate","TST1234");
                        reply.getData().putIntArray("plateArea",new int[]{20,30,110,55});
                        request.replyTo.send(reply);
                        advance(1450);
                    }
                    assertEquals(1,alerts.size());
                    assertTrue(client.latest().target);
                }
            }
            waitForDisk(sync);
            requests.submit(()->{}).get(5,TimeUnit.SECONDS);
            waitForDisk(sync);
            assertTrue(sink.posts.isEmpty());
            assertEquals(0,queue.size());
            assertNotNull(sync.device);
        } finally {
            controller.destroy();
            LiveService.lastReport=null;
            frame.recycle();
            ReflectionHelpers.setStaticField(ReportSync.class,"current",old);
            requests.shutdownNow();
            ((java.util.concurrent.ExecutorService)ReflectionHelpers.getField(sync,"disk")).shutdownNow();
            queue.close();
        }
    }

    @Test public void onlySelectedReviewFaceAndConfirmedOcrCropCanReachTheQueue() throws Exception {
        Context app=RuntimeEnvironment.getApplication();
        app.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
        ReportQueue queue=new ReportQueue(app,new SecretKeySpec(new byte[32],"AES"));
        queue.clear(true);
        Sink sink=new Sink();
        ReportSync sync=new ReportSync(app,queue,sink);
        waitForDisk(sync);
        ReportSync old=ReflectionHelpers.getStaticField(ReportSync.class,"current");
        ReflectionHelpers.setStaticField(ReportSync.class,"current",sync);
        try {
            Bitmap frame=Bitmap.createBitmap(400,200,Bitmap.Config.ARGB_8888);
            frame.eraseColor(Color.BLUE);
            android.graphics.Paint green=new android.graphics.Paint();
            green.setColor(Color.GREEN);
            new android.graphics.Canvas(frame).drawRect(200,40,280,120,green);
            Detector.Box first=new Detector.Box(4,.99f,.1f,.2f,.3f,.6f);
            Detector.Box selected=new Detector.Box(4,.91f,.5f,.2f,.7f,.6f);
            FrameAnalyzer.Result faces=new FrameAnalyzer.Result(Arrays.asList(first,selected),20,false,Detector.FACES);
            FrameAnalyzer.Result review=faces.withFace(FaceSearch.State.REVIEW,1);
            new MatchReport().face(app,frame,review,10);
            waitForDisk(sync);
            assertTrue(sink.posts.isEmpty());
            sync.device=new ReportQueue.Device("https://example.invalid","Controle de teste","test");
            LiveSetup.Grant grant=new LiveSetup.Grant(sync.device,false,false);
            MatchReport reports=new MatchReport(()->grant);
            reports.face(app,frame,faces,100);
            reports.face(app,frame,faces.withFace(FaceSearch.State.CANDIDATE,1),500);
            reports.face(app,frame,faces.withFace(FaceSearch.State.AMBIGUOUS),800);
            reports.face(app,frame,review,1200);
            reports.face(app,frame,review,1700);
            frame.eraseColor(Color.RED);
            JSONObject face=sink.posts.poll(5,TimeUnit.SECONDS);
            assertNotNull(face);
            assertEquals("rosto",face.getString("tipo"));
            assertEquals("ao_vivo",face.getString("origem"));
            assertEquals(5,face.length());
            Bitmap head=image(face);
            assertEquals(80,head.getWidth());assertEquals(80,head.getHeight());
            assertTrue(Color.green(head.getPixel(40,40))>240);
            head.recycle();
            List<Message> jobs=new ArrayList<>();
            Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),msg->{
                jobs.add(Message.obtain(msg));return true;
            }));
            Shadows.shadowOf(RuntimeEnvironment.getApplication()).setComponentNameAndServiceForBindService(
                    new ComponentName(app,VehicleService.class),worker.getBinder());
            List<String> alerts=new ArrayList<>();
            FrameAnalyzer.Result cars=new FrameAnalyzer.Result(Collections.singletonList(
                    new Detector.Box(Detector.CAR_BOX,.8f,.1f,.1f,.9f,.9f)),30,false,Detector.CARS);
            try(VehicleClient client=new VehicleClient(app,alerts::add,new PlateSearch("TST1234"),new MatchReport())) {
                for(int i=0;i<4;i++) {
                    client.offer(frame,cars,"Vídeo",i);
                    advance(120);
                    assertEquals(i+1,jobs.size());
                    Message request=jobs.get(i);
                    assertTrue(request.getData().getBoolean("plateOnly"));
                    Message reply=Message.obtain(null,1,request.arg1,0);
                    reply.getData().putString("plate",i==0?"TST1235":"TST1234");
                    reply.getData().putIntArray("plateArea",new int[]{20,30,110,55});
                    request.replyTo.send(reply);
                    advance(1450);
                    if(i<2) assertTrue(alerts.isEmpty());
                }
                assertEquals(1,alerts.size());
                assertTrue(client.latest().target);
                assertTrue(alerts.get(0).contains("TST1234"));
            }
            JSONObject plate=sink.posts.poll(5,TimeUnit.SECONDS);
            assertNotNull(plate);
            assertEquals("TST1234",plate.getString("placa"));
            assertEquals("video",plate.getString("origem"));
            assertEquals("placa",plate.getString("tipo"));
            assertEquals(6,plate.length());
            Bitmap crop=image(plate);
            assertEquals(90,crop.getWidth());assertEquals(25,crop.getHeight());
            assertTrue(Color.red(crop.getPixel(41,10))>240);
            crop.recycle();frame.recycle();
            assertTrue(sink.posts.isEmpty());
            assertEquals(0,VehicleBook.entries(app).length());
        } finally {
            ReflectionHelpers.setStaticField(ReportSync.class,"current",old);
            java.util.concurrent.ExecutorService requests=ReflectionHelpers.getField(sync,"requests");
            requests.submit(()->{}).get(5,TimeUnit.SECONDS);
            waitForDisk(sync);
            queue.close();
        }
    }

    private static View find(View view,String label) {
        if(label==null && view instanceof EditText) return view;
        if(view instanceof Button && ((Button)view).getText().toString().equals(label)) return view;
        if(view instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)view;
            for(int i=0;i<group.getChildCount();i++) {
                View result=find(group.getChildAt(i),label);
                if(result!=null) return result;
            }
        }
        return null;
    }

    @Test @Config(qualifiers="w540dp-h275dp-land-mdpi")
    public void startStopAndTransferToLiveOnCompactControl() {
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View root=a.getWindow().getDecorView();
            find(root,"Carros").performClick();
            assertTrue(find(root,"Relatos").isShown());
            for(int i=0;i<2;i++) {
                find(root,"Buscar placa").performClick();
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                EditText field=(EditText)find(dialog.getWindow().getDecorView(),null);
                field.setText("ABC133");
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
                assertNotNull(field.getError());
                assertTrue(dialog.isShowing());
                field.setText("tst-1234");
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
                assertTrue(find(root,"Encerrar busca").isShown());
                if(i==0) {
                    find(root,"Pessoas").performClick();
                    assertNull(ReflectionHelpers.getField(a,"plateSearch"));
                    find(root,"Carros").performClick();
                }
            }
            a.onActivityResult(12,Activity.RESULT_OK,new Intent());
            Intent service=Shadows.shadowOf(a).getNextStartedService();
            assertEquals("TST1234",service.getStringExtra(PlateSearch.EXTRA));
        }
    }
}
