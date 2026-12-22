package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.Context;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Looper;
import android.util.Base64;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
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

/** Synthetic bitmaps and an in-process fake transport. No server or user data involved. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,qualifiers="w540dp-h275dp-land-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class ReportSyncTest {
    private static final String BASE="https://example.invalid",CODE="TEST2345ABCD";
    private static final String TOKEN="ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890abcdefg";
    private Context app;
    private ReportQueue queue;
    private SecretKey key;
    private ReportSync sync;
    private ReportSync previous;
    private Fake server;

    private static class Fake extends ReportGateway {
        final List<byte[]> sent=new ArrayList<>();
        int result=201;
        int pairResult=200,pairCalls;
        CountDownLatch delay;
        String pairBody,token,endpoint;
        @Override Response post(String base,String path,String auth,byte[] bytes) throws IOException,JSONException {
            endpoint=base+path;
            token=auth;
            if(delay!=null) {
                try {delay.await(5,TimeUnit.SECONDS);}
                catch(InterruptedException failure) {throw new IOException();}
            }
            if(path.equals(PAIR)) {
                pairCalls++;
                pairBody=new String(bytes,StandardCharsets.UTF_8);
                if(pairResult==0) throw new IOException("simulated connection loss");
                if(pairResult!=200) return new Response(pairResult,null);
                return new Response(200,new JSONObject().put("token",TOKEN).put("nome","Controle teste"));
            }
            sent.add(bytes);
            if(result==0) throw new IOException("simulated connection loss");
            String id=new JSONObject(new String(bytes,StandardCharsets.UTF_8)).getString("id");
            return new Response(result==202?200:result,new JSONObject().put("id",result==202?"wrong":id));
        }
    }

    @Before public void setup() throws Exception {
        app=RuntimeEnvironment.getApplication();
        key=KeyGenerator.getInstance("AES").generateKey();
        server=new Fake();
        queue=new ReportQueue(app,key);
        sync=new ReportSync(app,queue,server);
        previous=ReflectionHelpers.getStaticField(ReportSync.class,"current");
        ReflectionHelpers.setStaticField(ReportSync.class,"current",sync);
        settle();
    }
    private ExecutorService worker(String name) {return ReflectionHelpers.getField(sync,name);}
    private void settle() throws Exception {
        for(String name:new String[]{"disk","requests","disk"}) worker(name).submit(()->{}).get(10,TimeUnit.SECONDS);
    }
    private void pair() throws Exception {
        sync.pair(BASE,CODE);
        settle();
        assertNotNull(sync.status,sync.device);
        assertEquals(BASE+ReportGateway.PAIR,server.endpoint);
        assertNull(server.token);
        assertEquals(CODE,new JSONObject(server.pairBody).getString("codigo"));
    }
    private static Bitmap sample() {
        Bitmap image=Bitmap.createBitmap(96,72,Bitmap.Config.ARGB_8888);
        image.eraseColor(0xff012345);
        return image;
    }
    private MatchReport live() {
        LiveSetup.Grant grant=new LiveSetup.Grant(sync.device,false,false);
        return new MatchReport(()->grant);
    }
    @After public void finish() {
        ReflectionHelpers.setStaticField(ReportSync.class,"current",previous);
        worker("requests").shutdownNow();
        worker("disk").shutdownNow();
        queue.close();
    }

    @Test public void onlyHttpsOriginsAndValidPairCodes() {
        assertEquals(BASE,ReportGateway.origin(" Example.Invalid/ "));
        assertEquals(BASE+":7443",ReportGateway.origin(BASE+":7443"));
        for(String invalid:new String[]{"","http://example.invalid","ftp://example.invalid",BASE+"/agro",
                "https://a@example.invalid",BASE+"?code=z",BASE+"#x",BASE+":88888","https://example.invalid\\@else.invalid"})
            assertEquals(invalid,"",ReportGateway.origin(invalid));
        assertEquals(CODE,ReportGateway.code("test-2345 abcd"));
        assertEquals(CODE,ReportGateway.code("test\u00a02345\u202fabcd"));
        for(char invalid:"01IOioſ".toCharArray()) assertEquals("",ReportGateway.code(invalid+CODE.substring(1)));
        assertEquals("",ReportGateway.code("0123"));
    }

    @Test public void rejectedCodeRequiresCorrectionAndTransientFailuresRemainRetryable() throws Exception {
        sync.pair(BASE,"TEST1234ABCD");
        settle();
        assertEquals(0,server.pairCalls);
        server.pairResult=401;
        sync.pair(BASE,CODE);
        settle();
        assertNull(sync.device);
        assertTrue(sync.status.contains("usado ou expirado"));
        assertFalse(sync.status.contains(CODE));
        sync.pair(BASE,CODE);
        settle();
        assertEquals(1,server.pairCalls);
        String corrected="TEST2345ABCE";
        for(int status:new int[]{0,429,503}) {
            server.pairResult=status;
            sync.pair(BASE,corrected);
            settle();
            assertNull(queue.device());
        }
        server.pairResult=200;
        sync.pair(BASE,corrected);
        settle();
        assertEquals(5,server.pairCalls);
        assertNotNull(queue.device());
    }

    @Test public void dismissedDialogForgetsTheRejectedCode() throws Exception {
        server.pairResult=401;
        sync.pair(BASE,CODE);
        settle();
        sync.cancelPair();
        sync.pair(BASE,CODE);
        settle();
        assertEquals(2,server.pairCalls);
        assertNull(queue.device());
    }

    @Test public void unpairedNeverStoresAndCancelledBindingCannotEnableUploads() throws Exception {
        Bitmap sample=sample();
        sync.save("rosto",null,live(),sample,System.currentTimeMillis());
        assertTrue(sample.isRecycled());
        server.delay=new CountDownLatch(1);
        sync.pair(BASE,CODE);
        sync.cancelPair();
        server.delay.countDown();
        settle();
        assertNull(sync.device);
        assertNull(queue.device());
        assertEquals(0,queue.size());
        assertTrue(server.sent.isEmpty());
    }

    @Test public void stoppingSharingBeforeDiskWriteCannotLeakAReportAtReconnection() throws Exception {
        pair();
        // An authorized report from a previous session is still offline.
        server.result=0;
        sync.save("rosto",null,live(),sample(),System.currentTimeMillis());
        settle();
        assertEquals(1,queue.size());
        AtomicReference<LiveSetup.Grant> active=new AtomicReference<>(new LiveSetup.Grant(sync.device,false,false));
        MatchReport reports=new MatchReport(active::get);
        CountDownLatch unblock=new CountDownLatch(1);
        worker("disk").submit(()->unblock.await(5,TimeUnit.SECONDS));
        Bitmap late=sample();
        try {
            sync.save("placa","TST1234",reports,late,System.currentTimeMillis());
            active.set(null);
        } finally {unblock.countDown();}
        settle();
        assertTrue(late.isRecycled());
        // No grant, screen-only grant, or a stale pairing with the same name.
        for(LiveSetup.Grant denied:new LiveSetup.Grant[]{null,new LiveSetup.Grant(sync.device,true,false),
                new LiveSetup.Grant(new ReportQueue.Device(BASE,sync.device.name,TOKEN),false,false)}) {
            active.set(denied);
            Bitmap local=sample();
            sync.save("rosto",null,reports,local,System.currentTimeMillis());
            assertTrue(local.isRecycled());
        }
        settle();
        assertEquals(1,queue.size());
        assertEquals(1,server.sent.size());
        server.result=201;
        sync.resume(null);
        settle();
        assertEquals(0,queue.size());
        assertEquals(2,server.sent.size());
        assertArrayEquals(server.sent.get(0),server.sent.get(1));
        assertNotNull(sync.device);
    }

    @SuppressWarnings("deprecation")
    @Test public void lostAcknowledgementResendsSameIdAndBytesAfterRestart() throws Exception {
        pair();
        server.result=0;
        Bitmap image=sample();
        sync.save("rosto","ABC1234",live(),image,System.currentTimeMillis());
        settle();
        assertTrue(image.isRecycled());
        assertEquals(1,sync.pending);
        assertEquals(BASE+ReportGateway.REPORT,server.endpoint);
        assertEquals(TOKEN,server.token);
        assertEquals(1,server.sent.size());
        JSONObject body=new JSONObject(new String(server.sent.get(0),StandardCharsets.UTF_8));
        assertEquals(5,body.length());
        assertEquals("rosto",body.getString("tipo"));
        assertEquals("ao_vivo",body.getString("origem"));
        assertTrue(body.getString("capturado_em").endsWith("Z"));
        UUID.fromString(body.getString("id"));
        byte[] jpeg=Base64.decode(body.getString("imagem"),Base64.NO_WRAP);
        assertTrue(jpeg.length<=ReportGateway.MAX_BYTES);
        Bitmap decoded=BitmapFactory.decodeByteArray(jpeg,0,jpeg.length);
        assertEquals(96,decoded.getWidth());
        assertEquals(72,decoded.getHeight());
        decoded.recycle();
        try(Cursor row=queue.getReadableDatabase().rawQuery("SELECT body,token FROM pending,device",null)) {
            assertTrue(row.moveToFirst());
            assertFalse(new String(row.getBlob(0),StandardCharsets.UTF_8).contains("capturado_em"));
            assertFalse(new String(row.getBlob(1),StandardCharsets.UTF_8).contains(TOKEN));
        }
        JobScheduler jobs=(JobScheduler)app.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        assertEquals(JobInfo.NETWORK_TYPE_ANY,jobs.getPendingJob(ReportSync.RETRY).getNetworkType());
        assertEquals(JobInfo.NETWORK_TYPE_NONE,jobs.getPendingJob(ReportSync.EXPIRE).getNetworkType());
        finish();
        server.result=200;
        queue=new ReportQueue(app,key);
        sync=new ReportSync(app,queue,server);
        sync.resume(null);
        settle();
        assertEquals(2,server.sent.size());
        assertArrayEquals(server.sent.get(0),server.sent.get(1));
        assertEquals(0,sync.pending);
        assertNull(jobs.getPendingJob(ReportSync.RETRY));
    }

    @Test public void plateIsOnlyAcceptedInTheAgreedFormatAndRevocationErasesTheQueue() throws Exception {
        pair();
        sync.save("placa","ABC12",new MatchReport(),sample(),System.currentTimeMillis());
        settle();
        assertEquals(0,server.sent.size());
        server.result=202; // The server replied with the wrong id.
        sync.save("placa","ABC1D23",new MatchReport(),sample(),System.currentTimeMillis());
        settle();
        assertEquals(1,sync.pending);
        JSONObject body=new JSONObject(new String(server.sent.get(0),StandardCharsets.UTF_8));
        assertEquals("placa",body.getString("tipo"));
        assertEquals("video",body.getString("origem"));
        assertEquals("ABC1D23",body.getString("placa"));
        server.result=401;
        sync.resume(null);
        settle();
        assertNull(sync.device);
        assertNull(queue.device());
        assertEquals(0,queue.size());
        assertEquals(0,sync.pending);
    }

    @Test public void capExpirationAndUnlinkPreventCrossAccountDelivery() throws Exception {
        pair();
        long now=System.currentTimeMillis();
        byte[] payload={1,2,3};
        for(int i=0;i<ReportQueue.LIMIT;i++) assertTrue(queue.add(payload,now+i));
        assertFalse(queue.add(payload,now+1000));
        assertEquals(1,queue.expire(now+ReportQueue.TTL));
        assertEquals(ReportQueue.LIMIT-1,queue.size());
        sync.clear(true);
        settle();
        assertNull(queue.device());
        assertEquals(0,queue.size());
        pair();
        assertTrue(server.sent.isEmpty());
    }

    @Test public void pairedQueueAcceptsCropsWhileAnotherIsBeingSent() throws Exception {
        pair();
        server.delay=new CountDownLatch(1);
        for(int i=0;i<2;i++) sync.save("rosto",null,live(),sample(),System.currentTimeMillis());
        worker("disk").submit(()->{}).get(5,TimeUnit.SECONDS);
        assertEquals(2,sync.pending);
        server.delay.countDown();
        settle();
        settle();
        assertEquals(0,sync.pending);
        assertEquals(2,server.sent.size());
    }

    @Test public void clearingLocalQueueKeepsTheBindingAndStopsRetries() throws Exception {
        pair();
        server.result=429;
        sync.save("placa","XYZ1234",live(),sample(),System.currentTimeMillis());
        settle();
        assertEquals(1,sync.pending);
        sync.clear(false);
        sync.resume(null);
        settle();
        assertEquals(0,sync.pending);
        assertNotNull(queue.device());
        assertEquals(1,server.sent.size());
    }

    @Test @Config(sdk=22) @GraphicsMode(GraphicsMode.Mode.LEGACY)
    public void olderControllerCanRememberAndRemoveALinkWithoutAesKeystore() throws Exception {
        finish();
        queue=new ReportQueue(app);
        sync=new ReportSync(app,queue,server);
        settle();
        pair();
        assertEquals(BASE,queue.device().base);
        sync.clear(true);
        settle();
        assertNull(queue.device());
    }

    @Test public void clearingWhileSendingIgnoresLateResponses() throws Exception {
        pair();
        server.result=0;
        server.delay=new CountDownLatch(1);
        sync.save("rosto",null,live(),sample(),System.currentTimeMillis());
        worker("disk").submit(()->{}).get(5,TimeUnit.SECONDS);
        assertTrue(sync.sending());
        sync.clear(false);
        worker("disk").submit(()->{}).get(5,TimeUnit.SECONDS);
        server.delay.countDown();
        settle();
        assertEquals(0,sync.pending);
        assertFalse(sync.sending());
        assertTrue(sync.status.contains("apagada"));
        server.result=201;
        sync.save("placa","ABC1234",new MatchReport(),sample(),System.currentTimeMillis());
        settle();
        assertEquals(0,sync.pending);
        assertTrue(sync.status.contains("confirmado"));
    }

    private static void collectInputs(View view,List<EditText> inputs) {
        if(view instanceof EditText) inputs.add((EditText)view);
        if(view instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)view;
            for(int i=0;i<group.getChildCount();i++) collectInputs(group.getChildAt(i),inputs);
        }
    }

    @Test public void pairingDialogOnlyNeedsTheCodeAndUsesTheAgroOrigin() throws Exception {
        try(ActivityController<Activity> controller=Robolectric.buildActivity(Activity.class).setup()) {
            ReportDialog.show(controller.get(),sync,null);
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            List<EditText> inputs=new ArrayList<>();
            collectInputs(dialog.getWindow().getDecorView(),inputs);
            assertEquals(1,inputs.size());
            EditText field=inputs.get(0);
            assertFalse(field.isSaveEnabled());
            field.setText("incompleto");
            field.onEditorAction(EditorInfo.IME_ACTION_DONE);
            settle();
            assertNull(server.endpoint);
            field.setText("TEST 2345 ABCD");
            field.onEditorAction(EditorInfo.IME_ACTION_DONE);
            settle();
            String origin="https://www.system.oceanoazuldrones.com.br";
            assertEquals(origin+"/api/mobile/agro/vincular",server.endpoint);
            assertEquals(CODE,new JSONObject(server.pairBody).getString("codigo"));
            assertEquals(origin,sync.device.base);
            assertEquals(origin,queue.device().base);
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(800,TimeUnit.MILLISECONDS);
            assertEquals(View.GONE,field.getVisibility());
            assertEquals(0,field.length());
            dialog.dismiss();
        }
    }

    @Test public void compactDialogCanDismissAndNotifyTheHomeScreen() throws Exception {
        try(ActivityController<Activity> controller=Robolectric.buildActivity(Activity.class).setup()) {
            CountDownLatch callback=new CountDownLatch(1);
            ReportDialog.show(controller.get(),sync,callback::countDown);
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            assertNotNull(dialog);
            assertTrue(dialog.isShowing());
            dialog.dismiss();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            settle();
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertEquals(0,callback.getCount());
        }
    }
}
