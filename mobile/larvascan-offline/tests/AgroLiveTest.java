package br.com.ijadrones.larvascan;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Looper;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import javax.crypto.KeyGenerator;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.util.ReflectionHelpers;
import static org.junit.Assert.*;

/** Local-only fake API. No capture, network connection or real control credentials. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class AgroLiveTest {
    private static class Fake extends ReportGateway {
        final List<String> sessions=new ArrayList<>(),actions=new ArrayList<>();
        final List<byte[]> data=new ArrayList<>();
        volatile int response=200;
        volatile boolean viewer,version2,avc;
        final LinkedBlockingQueue<Integer> starts=new LinkedBlockingQueue<>();
        final CountDownLatch[] gates={null,new CountDownLatch(1),new CountDownLatch(1),
                new CountDownLatch(1),new CountDownLatch(1)};
        final boolean[] watch={false,true,true,true,true};

        @Override Response frame(ReportQueue.Device device,String session,int number,byte[] bytes)
                throws IOException,JSONException {
            assertTrue(version2);
            assertEquals(sessions.get(0),session);
            assertTrue(bytes.length>0 && bytes.length<=ReportGateway.MAX_BYTES);
            starts.add(number);
            try {
                if(!gates[number].await(5,TimeUnit.SECONDS)) throw new IOException();
            } catch(InterruptedException e) {throw new IOException(e);}
            return new Response(response,new JSONObject().put("assistindo",watch[number]).put("sequencia",true)
                    .put("avc",avc));
        }

        @Override Response video(ReportQueue.Device device,String session,int number,byte[] bytes)
                throws IOException,JSONException {
            assertTrue(avc);
            return frame(device,session,number,bytes);
        }
        CountDownLatch block,started=new CountDownLatch(1);

        @Override Response live(ReportQueue.Device device,String session,String action,byte[] bytes)
                throws IOException,JSONException {
            actions.add(action);
            sessions.add(session);
            data.add(bytes);
            UUID.fromString(session);
            if(block!=null && "frame".equals(action)) {
                started.countDown();
                try {block.await(5,TimeUnit.SECONDS);}
                catch(InterruptedException error) {throw new IOException();}
            }
            if(response==0) throw new IOException();
            JSONObject ack=new JSONObject().put("assistindo",viewer);
            if(version2) ack.put("sequencia",true);
            if(avc) ack.put("avc",true);
            return new Response(response,ack);
        }
    }

    private ReportSync sync;
    private ReportQueue queue;
    private final Fake fake=new Fake();
    private AgroLive live;
    private final ScreenPreview pool=new ScreenPreview();
    private boolean submit(Bitmap frame) {
        return live.offer(frame,pool,android.os.SystemClock.elapsedRealtime());
    }
    private ExecutorService disk,network;
    private final List<String> status=new ArrayList<>();
    @Before public void start() throws Exception {
        Context context=RuntimeEnvironment.getApplication();
        queue=new ReportQueue(context,KeyGenerator.getInstance("AES").generateKey());
        queue.pair(new ReportQueue.Device("https://test.invalid","Teste","synthetic"));
        sync=new ReportSync(context,queue,fake);
        disk=ReflectionHelpers.getField(sync,"disk");
        flush(disk);
        ReflectionHelpers.setStaticField(ReportSync.class,"current",sync);
    }
    private static void flush(ExecutorService service) throws Exception {
        service.submit(()->{}).get(5,TimeUnit.SECONDS);
        Shadows.shadowOf(Looper.getMainLooper()).idle();
    }
    private void open(boolean watching) throws Exception {
        fake.viewer=watching;
        live=new AgroLive(sync.device,message->{
            assertSame(Looper.getMainLooper(),Looper.myLooper());
            status.add(message);
        },false,fake);
        network=ReflectionHelpers.getField(live,"network");
        flush(network);
        assertEquals(Arrays.asList("open"),fake.actions);
        assertEquals(0,fake.data.get(0).length);
    }
    private void cycle() throws Exception {
        // Trigger the scheduled heartbeat on its worker without sleeping for real time.
        ScheduledFuture<?> timer=ReflectionHelpers.getField(live,"timer");
        assertTrue(timer.cancel(false));
        ReflectionHelpers.callInstanceMethod(live,"schedule",ReflectionHelpers.ClassParameter.from(long.class,0L));
        flush(network);
    }
    private void advance(long ms) {
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(ms,TimeUnit.MILLISECONDS);
    }
    private static Bitmap sample() {
        Bitmap image=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        image.eraseColor(0xff357990);
        return image;
    }
    @After public void release() throws Exception {
        if(fake.block!=null) fake.block.countDown();
        for(int i=1;i<fake.gates.length;i++) fake.gates[i].countDown();
        if(live!=null) live.close();
        if(network!=null) assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        ReflectionHelpers.setStaticField(ReportSync.class,"current",null);
        flush(disk);
        disk.shutdownNow();
        ((ExecutorService)ReflectionHelpers.getField(sync,"requests")).shutdownNow();
        pool.release();
        queue.close();
    }

    @Test public void chargeEachFrameBeforeItsReplyAndDoNotPunishLatencyAlone() {
        LivePace only=new LivePace(false),withAi=new LivePace(true);
        for(LivePace pace:new LivePace[]{only,withAi}) {
            pace.negotiate(true);
            for(int i=0;i<100;i++) {
                long at=i*(pace==only?84:100);
                assertEquals(0,pace.waitMs(at));
                pace.sent(at,50000);
                assertEquals(pace==only?9:25,pace.waitMs(at+75));
                pace.delivered(960,4,320,50000);
                assertEquals(960,pace.edge());
            }
            pace.sent(13000,128*1024);
            assertEquals(200,pace.waitMs(13000));
        }
    }

    @Test public void backsOffForBandwidthLoadOrHeatAndRecoversGradually() {
        LivePace pace=new LivePace(false);
        pace.negotiate(true);
        for(int i=0;i<3;i++) pace.delivered(960,4,100,90000);
        assertEquals(800,pace.edge());
        pace.delivered(960,99,960,90000);
        assertEquals(800,pace.edge()); // late report from the previous profile
        for(int i=0;i<3;i++) pace.delivered(800,28,78,12000);
        assertEquals(640,pace.edge());
        for(int i=0;i<3;i++) pace.delivered(640,3,845,10000);
        assertEquals(480,pace.edge());
        for(int i=0;i<17;i++) pace.delivered(480,3,55,10000);
        assertEquals(334,pace.interval());
        pace.delivered(480,3,55,10000);
        assertEquals(167,pace.interval());
        pace.limit(true,false);
        for(int i=0;i<45;i++) pace.delivered(640,3,50,10000);
        assertEquals(640,pace.edge());
        pace.limit(false,true);
        assertEquals(480,pace.edge());
        pace.limit(false,false);
        for(int i=0;i<72;i++) pace.delivered(pace.edge(),3,50,10000);
        assertEquals(1280,pace.edge());
        assertEquals(70,pace.quality());
    }

    @Test public void highResolutionRequiresNegotiationAndHeadroom() {
        for(boolean ai:new boolean[]{false,true}) {
            LivePace pace=new LivePace(ai);
            pace.negotiate(false);
            for(int i=0;i<100;i++) pace.delivered(pace.edge(),1,45,11000);
            assertEquals(800,pace.edge());
            pace.negotiate(true);
            for(int i=0;i<100;i++) pace.delivered(pace.edge(),1,45,11000);
            assertEquals(ai?960:1280,pace.edge());
        }
    }

    private void sendBlocked(int seq) throws Exception {
        if(seq>1) advance(84);
        assertTrue(submit(sample()));
        assertEquals(Integer.valueOf(seq),fake.starts.poll(4,TimeUnit.SECONDS));
    }

    private void startVideo() throws Exception {
        fake.version2=fake.avc=true;
        open(true);
        assertTrue(live.beginVideo());
        assertFalse(live.beginVideo());
        assertFalse(live.ready());
        assertFalse(live.offerVideo(new byte[0]));
        assertFalse(live.offerVideo(new byte[192*1024+1]));
    }

    private void sendVideo(int seq) throws Exception {
        assertTrue(live.offerVideo(new byte[]{1,2,3}));
        assertEquals(Integer.valueOf(seq),fake.starts.poll(4,TimeUnit.SECONDS));
    }

    @Test public void avcRequiresNegotiationAndPowerHeadroom() throws Exception {
        fake.version2=true;
        open(true);
        assertFalse(live.beginVideo());
        assertTrue(live.ready());
        fake.avc=true;
        cycle();
        for(int i=0;i<400 && !live.wantsVideo();i++) Thread.sleep(5);
        assertTrue(live.beginVideo());
        live.limit(false,true);
        assertFalse(live.offerVideo(new byte[]{1}));
        live.endVideo(false);
        assertTrue(live.ready());
        live.limit(true,false);
        assertFalse(live.beginVideo());
        live.limit(false,false);
        assertTrue(live.beginVideo());
        advance(4001);
        assertFalse(live.wantsVideo());
        assertFalse(live.offerVideo(new byte[]{1}));
    }

    @Test public void videoRespectsBoundedWindowAndLossOfViewer() throws Exception {
        startVideo();
        fake.watch[4]=false;
        for(int i=1;i<=4;i++) sendVideo(i);
        for(int i=0;i<3;i++) assertFalse(live.offerVideo(new byte[]{1}));
        assertTrue(live.congested());
        for(int i=4;i>=1;i--) {
            releaseReply(i,i-1);
            assertFalse(live.wantsVideo());
        }
        live.endVideo(false);
        assertFalse(live.ready());
        assertEquals(0,queue.size());
    }

    @Test public void unsupportedVideoFallsBackToJpegWithoutAnotherVideoAttempt() throws Exception {
        startVideo();
        sendVideo(1);
        fake.response=415;
        releaseReply(1,0);
        live.endVideo(false);
        fake.response=200;
        cycle();
        for(int i=0;i<400 && !live.ready();i++) Thread.sleep(5);
        assertFalse(live.beginVideo());
        assertTrue(live.ready());
        sendBlocked(2);
        releaseReply(2,0);
        assertFalse(live.beginVideo());
    }

    @Test public void revocationOfVideoClearsBindingAndDisablesAllFrames() throws Exception {
        startVideo();
        sendVideo(1);
        fake.response=403;
        releaseReply(1,0);
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        flush(disk);
        assertNull(ReportSync.linkedDevice());
        assertFalse(live.wantsVideo());
        assertFalse(live.offerVideo(new byte[]{1}));
        assertFalse(live.ready());
        assertEquals(0,queue.size());
    }

    private void releaseReply(int seq,int remaining) throws Exception {
        fake.gates[seq].countDown();
        for(int i=0;i<400;i++) {
            synchronized(live) {
                if((int)ReflectionHelpers.getField(live,"inFlight")==remaining) return;
            }
            Thread.sleep(5);
        }
        fail("Reply not consumed");
    }

    @Test public void fourOverlappingUploadsCannotQueueImagesOrReverseViewerLoss() throws Exception {
        fake.version2=true;
        open(true);
        assertEquals(960,live.edge());
        fake.watch[4]=false;
        for(int number=1;number<=4;number++) sendBlocked(number);
        advance(200);
        assertFalse(live.ready());
        Bitmap dropped=sample();
        assertFalse(submit(dropped));
        assertTrue(dropped.isRecycled());
        for(int number=4;number>=1;number--) {
            releaseReply(number,number-1);
            assertFalse(live.ready());
        }
        assertEquals(0,queue.size());
        live.close();
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        assertEquals(Arrays.asList("open","stop"),fake.actions);
    }

    @Test public void closeDuringParallelUploadsDrainsBeforeStop() throws Exception {
        fake.version2=true;
        open(true);
        sendBlocked(1);
        sendBlocked(2);
        live.close();
        releaseReply(2,1);
        assertEquals(Arrays.asList("open"),fake.actions);
        assertFalse(live.ready());
        releaseReply(1,0);
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        assertEquals(Arrays.asList("open","stop"),fake.actions);
        assertEquals(fake.sessions.get(0),fake.sessions.get(1));
    }

    @Test public void evenAnEarlierUnauthorizedReplyEndsParallelCapture() throws Exception {
        fake.version2=true;
        open(true);
        sendBlocked(1);
        sendBlocked(2);
        releaseReply(2,1);
        fake.response=403;
        releaseReply(1,0);
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        flush(disk);
        assertNull(ReportSync.linkedDevice());
        assertFalse(live.ready());
    }

    @Test public void staleFrameIsDiscardedBeforePosting() throws Exception {
        open(true);
        assertTrue(live.offer(sample(),pool,android.os.SystemClock.elapsedRealtime()-350));
        flush(network);
        assertEquals(Arrays.asList("open","ping"),fake.actions);
        assertTrue(live.ready());
        assertEquals(0,queue.size());
    }

    @Test public void waitsForViewerAndStopsAsSoonAsDemandDisappears() throws Exception {
        open(false);
        assertFalse(live.ready());
        Bitmap ignored=sample();
        submit(ignored);
        assertTrue(ignored.isRecycled());
        fake.viewer=true;
        cycle();
        assertTrue(live.ready());
        assertEquals("Agro · ao vivo",status.get(status.size()-1));
        advance(4000);
        assertFalse(live.ready());
        fake.viewer=false;
        cycle();
        cycle();
        assertEquals(Arrays.asList("open","ping","ping","ping"),fake.actions);
        for(byte[] body:fake.data) assertEquals(0,body.length);
        assertEquals(Arrays.asList("Agro · aguardando","Agro · ao vivo","Agro · aguardando"),status);
    }

    @Test public void legacyServerGetsOneJpegAtATimeWithoutPersistence() throws Exception {
        open(true);
        fake.block=new CountDownLatch(1);
        Bitmap image=sample();
        submit(image);
        assertTrue(fake.started.await(5,TimeUnit.SECONDS));
        assertSame(image,ReflectionHelpers.getField(pool,"spare"));
        assertFalse(live.ready());
        Bitmap second=sample();
        submit(second);
        assertTrue(second.isRecycled());
        fake.block.countDown();
        flush(network);
        assertEquals(Arrays.asList("open","frame"),fake.actions);
        byte[] jpeg=fake.data.get(1);
        assertTrue(jpeg.length>0 && jpeg.length<=128*1024);
        Bitmap decoded=BitmapFactory.decodeByteArray(jpeg,0,jpeg.length);
        assertEquals(640,decoded.getWidth());
        assertEquals(360,decoded.getHeight());
        decoded.recycle();
        assertFalse(live.ready());
        advance(99);
        assertFalse(live.ready());
        advance(1);
        assertTrue(live.ready());
        Bitmap large=Bitmap.createBitmap(801,400,Bitmap.Config.ARGB_8888);
        submit(large);
        assertTrue(large.isRecycled());
        assertEquals(0,queue.size());
        fake.viewer=false;
        submit(sample());
        flush(network);
        assertFalse(live.ready());
    }

    @Test public void connectionFailureDropsFrameAndExpiredSessionReopensWithNewId() throws Exception {
        open(true);
        fake.response=0;
        submit(sample());
        flush(network);
        assertFalse(live.ready());
        assertEquals("Agro · sem rede",status.get(status.size()-1));
        fake.response=409;
        advance(1500);
        cycle();
        assertFalse(live.ready());
        fake.response=200;
        cycle();
        assertEquals(Arrays.asList("open","frame","ping","open"),fake.actions);
        assertEquals(fake.sessions.get(0),fake.sessions.get(2));
        assertNotEquals(fake.sessions.get(0),fake.sessions.get(3));
        assertTrue(live.ready());
        assertEquals(0,queue.size());
    }

    @Test public void throttledFrameIsDroppedThenPingsTheSameSession() throws Exception {
        open(true);
        fake.response=429;
        submit(sample());
        flush(network);
        assertFalse(live.ready());
        assertEquals("Agro · aguardando",status.get(status.size()-1));
        fake.response=200;
        advance(1500);
        cycle();
        assertEquals(Arrays.asList("open","frame","ping"),fake.actions);
        assertEquals(fake.sessions.get(0),fake.sessions.get(2));
        assertTrue(live.ready());
    }

    @Test public void closeReturnsWhileUploadingAndStopsOnceAfterIt() throws Exception {
        open(true);
        fake.block=new CountDownLatch(1);
        submit(sample());
        assertTrue(fake.started.await(5,TimeUnit.SECONDS));
        live.close();
        live.close();
        assertFalse(live.ready());
        Bitmap late=sample();
        submit(late);
        assertTrue(late.isRecycled());
        fake.block.countDown();
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        advance(0);
        assertEquals(Arrays.asList("open","frame","stop"),fake.actions);
        assertEquals(0,fake.data.get(2).length);
        assertEquals(fake.sessions.get(0),fake.sessions.get(2));
        assertEquals("Agro · encerrado",status.get(status.size()-1));
    }

    @Test @Config(sdk=22) @GraphicsMode(GraphicsMode.Mode.LEGACY)
    public void olderControllerStopsSendingWhenUnlinked() throws Exception {
        open(true);
        assertTrue(live.ready());
        sync.clear(true);
        flush(disk);
        assertFalse(live.ready());
        live.close();
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        assertEquals(Arrays.asList("open"),fake.actions);
    }

    @Test public void revocationClosesTheStreamAndClearsTheCurrentBinding() throws Exception {
        open(true);
        fake.response=403;
        submit(sample());
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        flush(disk);
        assertNull(ReportSync.linkedDevice());
        assertNull(queue.device());
        assertFalse(live.ready());
        assertEquals(Arrays.asList("open","frame"),fake.actions);
    }

    @Test public void aStaleUnauthorizedResponseCannotClearANewerPairing() throws Exception {
        open(true);
        ReportQueue.Device original=sync.device;
        fake.response=401;
        fake.block=new CountDownLatch(1);
        submit(sample());
        assertTrue(fake.started.await(5,TimeUnit.SECONDS));
        ReportQueue.Device replacement=new ReportQueue.Device("https://example.invalid","Outro","second");
        sync.device=replacement;
        fake.block.countDown();
        assertTrue(network.awaitTermination(5,TimeUnit.SECONDS));
        ReportSync.revoked(original);
        flush(disk);
        assertSame(replacement,ReportSync.linkedDevice());
        assertFalse(live.ready());
        assertEquals(Arrays.asList("open","frame"),fake.actions);
    }
}
