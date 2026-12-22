package br.com.ijadrones.larvascan;

import android.app.Application;
import android.content.ComponentName;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.os.*;
import android.system.ErrnoException;
import android.system.OsConstants;
import java.util.ArrayList;
import java.util.List;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowSharedMemory;
import org.robolectric.util.ReflectionHelpers;
import static org.junit.Assert.*;

/** Robolectric on JDK 17 requires --add-opens=java.base/java.io=ALL-UNNAMED for SharedMemory. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class PeoplePreviewTest {
    @Test public void tighterLandmarkChecksKeepSmallRivalsSeparateFromSingleCandidates() {
        float[] points={38.2946f,51.6963f,73.5318f,51.5014f,56.0252f,71.7366f,
                41.5493f,92.3655f,70.7299f,92.2041f};
        float[] large=new float[10],tiny=new float[10];
        for(int i=0;i<10;i++) {
            large[i]=(60+.38f*points[i])/200;
            tiny[i]=(62+.275f*points[i])/200;
        }
        Detector.Box single=new Detector.Box(4,.94f,.31f,.32f,.50f,.54f,large);
        assertNull(FaceVerifier.searchAlignment(single,200,200,38));
        assertNotNull(FaceVerifier.singleAlignment(single,200,200));
        assertNull(FaceVerifier.singleAlignment(new Detector.Box(4,.89f,.31f,.32f,.50f,.54f,large),200,200));
        assertNull(FaceVerifier.singleAlignment(new Detector.Box(4,.94f,.31f,.32f,.46f,.54f,large),200,200));
        Detector.Box tinyRival=new Detector.Box(4,.78f,.32f,.32f,.45f,.49f,tiny);
        assertTrue(FaceVerifier.canCheckPeer(tinyRival,200,200));
        assertTrue(FaceVerifier.canCheckPeer(single,200,200));
        assertFalse(FaceVerifier.canCheckPeer(new Detector.Box(4,.74f,.32f,.32f,.45f,.49f,tiny),200,200));
        assertFalse(FaceVerifier.canCheckPeer(new Detector.Box(4,.78f,.32f,.32f,.40f,.49f,tiny),200,200));
        assertFalse(FaceVerifier.canCheckPeer(new Detector.Box(4,.78f,.32f,.32f,.45f,.49f),200,200));
        assertNull(FaceVerifier.exclusionAlignment(tinyRival,200,200));
        assertNotNull(FaceVerifier.borderlineAlignment(tinyRival,200,200));
        assertNull(FaceVerifier.singleAlignment(tinyRival,200,200));
        assertNull(FaceVerifier.borderlineAlignment(new Detector.Box(4,.74f,.32f,.32f,.45f,.49f,tiny),200,200));
        assertNull(FaceVerifier.borderlineAlignment(new Detector.Box(4,.78f,.32f,.32f,.40f,.49f,tiny),200,200));
        large[4]+=.04f;
        tiny[4]+=.04f;
        assertNull(FaceVerifier.singleAlignment(single,200,200));
        assertNull(FaceVerifier.borderlineAlignment(tinyRival,200,200));
    }
    @Test public void subpixelToleranceRequiresASingleWellAlignedFaceAndNeverRelaxesSimilarity() {
        float[] p={38.2946f,51.6963f,73.5318f,51.5014f,56.0252f,71.7366f,
                41.5493f,92.3655f,70.7299f,92.2041f};
        for(int i=0;i<p.length;i++) p[i]=(61+.43f*p[i])/200f;
        Detector.Box face=new Detector.Box(4,.93f,.35f,.33f,.508f,.54f,p);
        float size=FaceVerifier.searchSize(face,200,200,true);
        assertEquals(32f,size,0);
        assertNotNull(FaceVerifier.searchAlignment(face,200,200,size));
        assertNull(FaceVerifier.searchAlignment(face,200,200,FaceVerifier.searchSize(face,200,200,false)));
        for(Detector.Box unsuitable:new Detector.Box[]{
                new Detector.Box(4,.86f,.35f,.33f,.508f,.54f,p),
                new Detector.Box(4,.93f,.35f,.33f,.502f,.54f,p),
                new Detector.Box(4,.93f,.35f,.33f,.508f,.488f,p)})
            assertTrue(FaceVerifier.searchSize(unsuitable,200,200,true)<32);
        Detector.Box weak=new Detector.Box(4,.82f,.35f,.33f,.508f,.54f,p);
        assertNull(FaceVerifier.searchAlignment(weak,200,200,FaceVerifier.searchSize(weak,200,200,true)));
        assertNotNull(FaceVerifier.exclusionAlignment(weak,200,200));
        assertNull(FaceVerifier.exclusionAlignment(new Detector.Box(4,.79f,.35f,.33f,.508f,.54f,p),200,200));
        p[4]+=.045f;
        assertNull(FaceVerifier.exclusionAlignment(weak,200,200));
        assertNull(FaceVerifier.searchAlignment(face,200,200,size));
        float[] original=new float[128],candidate=new float[128];
        original[0]=1;
        candidate[0]=.59f;
        candidate[1]=(float)Math.sqrt(1-.59*.59);
        FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
        ranking.consider(0,original,candidate,size);
        assertEquals(FaceSearch.State.UNCLEAR,ranking.state());
    }
    @Test public void narrowEyeSpacingRequiresAnAccurateFivePointFitInGroups() {
        float[] p={38.2946f,51.6963f,73.5318f,51.5014f,56.0252f,71.7366f,
                41.5493f,92.3655f,70.7299f,92.2041f};
        for(int i=0;i<p.length;i++) p[i]=(70+.31f*p[i])/200f;
        Detector.Box narrow=new Detector.Box(4,.91f,.35f,.33f,.50f,.54f,p);
        assertNull(FaceVerifier.groupAlignment(narrow,200,200));
        assertNotNull(FaceVerifier.groupProbe(narrow,200,200));
        assertNotNull(FaceVerifier.groupExclusion(new Detector.Box(4,.81f,.35f,.33f,.447f,.54f,p),200,200));
        assertNull(FaceVerifier.groupExclusion(new Detector.Box(4,.81f,.35f,.33f,.441f,.54f,p),200,200));
        p[5]+=.055f;
        assertNull(FaceVerifier.groupProbe(narrow,200,200));
    }
    @Test public void groupFallbackNeedsEnoughDetailAndAConfidentDetectionForSmallFaces() {
        float[] p={38.2946f,51.6963f,73.5318f,51.5014f,56.0252f,71.7366f,
                41.5493f,92.3655f,70.7299f,92.2041f};
        for(int i=0;i<p.length;i++) p[i]=(61+.45f*p[i])/200f;
        Detector.Box small=new Detector.Box(4,.91f,.35f,.33f,.50f,.54f,p);
        assertNotNull(FaceVerifier.groupProbe(small,200,200));
        assertNull(FaceVerifier.groupProbe(new Detector.Box(4,.88f,.35f,.33f,.50f,.54f,p),200,200));
        assertNull(FaceVerifier.groupProbe(new Detector.Box(4,.93f,.35f,.33f,.489f,.54f,p),200,200));
        Detector.Box peer=new Detector.Box(4,.72f,.32f,.33f,.53f,.54f,p);
        assertNotNull(FaceVerifier.groupProbe(peer,200,200));
        assertNotNull(FaceVerifier.groupExclusion(peer,200,200));
        Detector.Box weak=new Detector.Box(4,.42f,.32f,.33f,.53f,.54f,p);
        assertNull(FaceVerifier.weakAlignment(weak,200,200,1));
        assertNotNull(FaceVerifier.weakAlignment(weak,200,200,2));
        Detector.Box covered=new Detector.Box(4,.42f,.29f,.30f,.57f,.57f,p);
        assertNotNull(FaceVerifier.weakAlignment(covered,200,200,1));
        assertNotNull(FaceVerifier.weakAlignment(covered,200,200,3));
        assertNull(FaceVerifier.weakAlignment(covered,200,200,4));
        p[2]=p[0]+.04f;
        assertNull(FaceVerifier.groupProbe(small,200,200));
        assertNull(FaceVerifier.groupExclusion(peer,200,200));
    }
    @Test public void onlyAnIsolatedFaceCanUseTwoPixelsOfSizeTolerance() {
        float[] p={38.2946f,51.6963f,73.5318f,51.5014f,56.0252f,71.7366f,
                41.5493f,92.3655f,70.7299f,92.2041f};
        for(int i=0;i<p.length;i++) p[i]=(61+.45f*p[i])/200f;
        Detector.Box face=new Detector.Box(4,.91f,.35f,.33f,.502f,.54f,p);
        assertNotNull(FaceVerifier.isolatedAlignment(face,200,200));
        assertNull(FaceVerifier.groupAlignment(face,200,200));
        assertNull(FaceVerifier.isolatedAlignment(new Detector.Box(4,.91f,.35f,.33f,.499f,.54f,p),200,200));
        assertNull(FaceVerifier.isolatedAlignment(new Detector.Box(4,.91f,.35f,.33f,.502f,.49f,p),200,200));
        assertNull(FaceVerifier.isolatedAlignment(new Detector.Box(4,.87f,.35f,.33f,.502f,.54f,p),200,200));
        Detector.Box other=new Detector.Box(4,.80f,.32f,.33f,.53f,.54f,p);
        assertNull(FaceVerifier.groupAlignment(other,200,200));
        assertNotNull(FaceVerifier.borderlineAlignment(other,200,200));
        assertNull(FaceVerifier.detailedExclusion(other,200,200));
        Detector.Box small=new Detector.Box(4,.82f,.35f,.33f,.49f,.54f,p);
        assertNotNull(FaceVerifier.detailedExclusion(small,200,200));
        assertNull(FaceVerifier.groupAlignment(small,200,200));
        p[2]=p[0]+.04f;
        assertFalse(FaceVerifier.canCheckPeer(small,200,200));
        assertNull(FaceVerifier.detailedExclusion(small,200,200));
        assertNull(FaceVerifier.isolatedAlignment(face,200,200));
    }
    @Test public void faceStripOnlyStoresSelectedReviewsAndSurvivesClearingLiveBoxes() {
        Bitmap source=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        ScanView overlay=new ScanView(RuntimeEnvironment.getApplication(),true);
        overlay.layout(0,0,640,360);
        Bitmap screen=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        android.graphics.Canvas scene=new android.graphics.Canvas(source);
        FrameAnalyzer.Result result=new FrameAnalyzer.Result(java.util.Arrays.asList(
                new Detector.Box(4,.99f,.10f,.30f,.30f,.70f),
                new Detector.Box(4,.92f,.65f,.30f,.85f,.70f)),30,false,Detector.FACES);
        FrameAnalyzer.Result hit=result.withFace(FaceSearch.State.REVIEW,1);
        try {
            for(FaceSearch.State state:FaceSearch.State.values()) {
                if(state==FaceSearch.State.REVIEW) continue;
                overlay.remember(source,result.withFace(state,state.candidate()?1:-1),0,"00:00");
            }
            assertEquals(0,overlay.historySize());
            source.eraseColor(Color.RED);
            scene.clipRect(320,0,640,360);
            scene.drawColor(Color.GREEN);
            overlay.remember(source,hit,500,"00:01");
            source.eraseColor(Color.RED);
            overlay.remember(source,hit,1800,"00:02");
            assertEquals(1,overlay.historySize());
            overlay.show(null,null,null);
            overlay.draw(new android.graphics.Canvas(screen));
            FaceHistory history=ReflectionHelpers.getField(overlay,"history");
            android.graphics.RectF area=history.bounds(640,360);
            assertEquals(Color.GREEN,screen.getPixel((int)area.centerX(),(int)area.centerY()));
            int[] colors={Color.BLUE,Color.WHITE,Color.YELLOW};
            for(int i=0;i<colors.length;i++) {
                source.eraseColor(colors[i]);
                overlay.remember(source,hit,10000+i*10000,"00:1"+i);
            }
            assertEquals(3,overlay.historySize());
            Bitmap[] crops=ReflectionHelpers.getField(history,"crops");
            for(int i=0;i<3;i++) {
                assertEquals(colors[2-i],crops[i].getPixel(70,70));
                assertTrue(crops[i].getByteCount()<=144*144*2);
            }
            Bitmap last=crops[0];
            overlay.clearHistory();
            assertEquals(0,overlay.historySize());
            assertEquals(Color.BLACK,last.getPixel(70,70));
            assertFalse(overlay.isClickable());
        } finally {overlay.clearHistory();source.recycle();screen.recycle();}
    }
    @Test public void liveStripCannotBecomeItsOwnMatchAtEitherCaptureResolution() {
        ScanView overlay=new ScanView(RuntimeEnvironment.getApplication(),true);
        overlay.layout(0,0,1920,1080);
        FrameAnalyzer.Result hit=new FrameAnalyzer.Result(java.util.Collections.singletonList(
                new Detector.Box(4,.96f,.20f,.10f,.40f,.40f)),31,false,Detector.FACES)
                .withFace(FaceSearch.State.REVIEW,0);
        Bitmap source=Bitmap.createBitmap(960,540,Bitmap.Config.ARGB_8888);
        source.eraseColor(Color.RED);
        for(int width:new int[]{960,640}) {
            Bitmap capture=Bitmap.createBitmap(width,width*9/16,Bitmap.Config.ARGB_8888);
            try {
                for(int i=1;i<=3;i++) overlay.remember(source,hit,10000*i,"12:34:56");
                capture.eraseColor(Color.BLUE);
                android.graphics.Canvas canvas=new android.graphics.Canvas(capture);
                canvas.scale(width/1920f,width/1920f);
                overlay.draw(canvas);
                FaceHistory history=ReflectionHelpers.getField(overlay,"history");
                android.graphics.RectF p=history.bounds(1920,1080);
                int x=(int)(p.centerX()*width/1920),y=(int)(p.centerY()*width/1920);
                assertEquals(Color.RED,capture.getPixel(x,y));
                overlay.excludeHistory(capture,1920,1080);
                assertEquals(0xff555555,capture.getPixel(x,y));
                assertEquals(Color.BLUE,capture.getPixel(width/2,y));
                assertEquals(Color.BLUE,capture.getPixel(x,capture.getHeight()-1));
                int[] pixels=new int[width*capture.getHeight()];
                capture.getPixels(pixels,0,width,0,0,width,capture.getHeight());
                for(int color:pixels) assertTrue(color==Color.BLUE || color==0xff555555);
                overlay.clearHistory();
                capture.eraseColor(Color.BLUE);
                overlay.excludeHistory(capture,1920,1080);
                assertEquals(0xff555555,capture.getPixel(x,y));
                capture.eraseColor(Color.BLUE);
                overlay.excludeHistory(capture,1920,1080);
                assertEquals(Color.BLUE,capture.getPixel(x,y));
            } finally {overlay.clearHistory();capture.recycle();}
        }
        source.recycle();
    }
    @Test public void packedCapturePreservesColorAndRejectsPaddedRows() {
        Bitmap target=Bitmap.createBitmap(2,1,Bitmap.Config.ARGB_8888);
        java.nio.ByteBuffer rgba=java.nio.ByteBuffer.allocateDirect(8);
        rgba.put(new byte[]{(byte)255,0,0,(byte)255,0,0,(byte)255,(byte)255});
        rgba.rewind();
        assertFalse(LiveService.copyPackedRgba(rgba,12,4,target));
        assertFalse(LiveService.copyPackedRgba(rgba,8,3,target));
        assertEquals(0,rgba.position());
        assertTrue(LiveService.copyPackedRgba(rgba,8,4,target));
        assertEquals(Color.RED,target.getPixel(0,0));
        assertEquals(Color.BLUE,target.getPixel(1,0));
        target.recycle();
    }

    private final List<Message> jobs=new ArrayList<>();
    private static void idle() {Shadows.shadowOf(Looper.getMainLooper()).idle();}

    private AnalysisClient connect() {
        Application app=RuntimeEnvironment.getApplication();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{
            jobs.add(Message.obtain(m));
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(
                new ComponentName(app,AnalysisService.class),worker.getBinder());
        return new AnalysisClient(app,new AnalysisClient.Callback() {
            public void result(int id,int at,FrameAnalyzer.Result result) {}
            public void failure(String reason) {fail(reason);}
        });
    }

    private void finish(Message job) throws RemoteException {
        Message reply=Message.obtain(null,1,job.arg1,job.arg2);
        reply.getData().putFloatArray("boxes",new float[0]);
        if(job.getData().containsKey(AnalysisService.REFERENCE))
            reply.getData().putString("comparison",FaceSearch.State.EMPTY.name());
        job.replyTo.send(reply);
        idle();
    }

    private static FaceSearch search() {
        float[] reference=new float[FaceVerifier.DIMENSIONS];
        reference[0]=1f;
        return new FaceSearch(reference);
    }

    @SuppressWarnings("deprecation")
    private static void checkFaceBitmap(Message job,FaceSearch search) {
        assertEquals(Detector.FACES,job.arg2);
        Bundle data=job.getData();
        assertFalse(data.containsKey(PeopleFrameBuffer.KEY));
        assertArrayEquals(search.reference(),data.getFloatArray(AnalysisService.REFERENCE),0f);
        Bitmap small=data.getParcelable("bitmap");
        assertEquals(Bitmap.Config.RGB_565,small.getConfig());
        assertEquals(640,small.getWidth());
        assertEquals(360,small.getHeight());
        assertTrue(small.getByteCount()<=640*360*2);
    }

    @Test @Config(sdk=22) @GraphicsMode(GraphicsMode.Mode.LEGACY)
    public void olderControllersUseRgb565ForPhotoComparison() {
        Bitmap capture=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect();FaceSearch session=search()) {
            client.compare(1,0,capture,false,session);
            idle();
            checkFaceBitmap(jobs.get(0),session);
        } finally {capture.recycle();}
    }

    @Test public void onlyPhotoComparisonSharesFacePixelsAndReusesBothEnds() throws Exception {
        AnalysisService service=new AnalysisService();
        Bitmap capture=Bitmap.createBitmap(960,540,Bitmap.Config.ARGB_8888);
        Bitmap regular=Bitmap.createBitmap(470,264,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect();FaceSearch session=search()) {
            capture.eraseColor(Color.RED);
            client.compare(1,1000,capture,true,session);
            idle();
            Bundle first=jobs.get(0).getData();
            assertFalse(first.containsKey("bitmap"));
            assertFalse(first.getBoolean("aerial"));
            assertFalse(first.getBoolean("vertical"));
            assertNotSame(session.reference(),first.getFloatArray(AnalysisService.REFERENCE));
            SharedMemory memory=first.getParcelable(PeopleFrameBuffer.KEY,SharedMemory.class);
            assertEquals(960*540*2,memory.getSize());
            Bitmap dest=service.readInput(jobs.get(0));
            assertEquals(Bitmap.Config.RGB_565,dest.getConfig());
            assertEquals(Color.RED,dest.getPixel(5,5));
            finish(jobs.get(0));
            capture.eraseColor(Color.BLUE);
            client.compare(1,1300,capture,true,session);
            idle();
            assertSame(memory,jobs.get(1).getData().getParcelable(PeopleFrameBuffer.KEY,SharedMemory.class));
            assertSame(dest,service.readInput(jobs.get(1)));
            assertEquals(Color.BLUE,dest.getPixel(5,5));
            finish(jobs.get(1));
            client.submit(2,1700,Detector.FACES,regular,false,true,true,false);
            idle();
            Bundle plain=jobs.get(2).getData();
            assertFalse(plain.containsKey(AnalysisService.REFERENCE));
            assertFalse(plain.containsKey(PeopleFrameBuffer.KEY));
            assertNull(ReflectionHelpers.getField(client,"shared"));
            assertSame(regular,service.readInput(jobs.get(2)));
            assertTrue(dest.isRecycled());
            assertFalse(capture.isRecycled());
        } finally {capture.recycle();regular.recycle();}
    }

    @Test public void failedPhotoMappingRetriesComparisonWithoutSwitchingModels() throws Exception {
        Bitmap capture=Bitmap.createBitmap(960,540,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect();FaceSearch session=search()) {
            ShadowSharedMemory.setCreateShouldThrow(new ErrnoException("shared memory",OsConstants.ENOMEM));
            client.compare(7,500,capture,false,session);
            idle();
            assertEquals(1,jobs.size());
            assertFalse(client.backup());
            assertNull(ReflectionHelpers.getField(client,"shared"));
            checkFaceBitmap(jobs.get(0),session);
            finish(jobs.get(0));
            ShadowSharedMemory.setCreateShouldThrow(null);
            client.compare(8,800,capture,false,session);
            idle();
            checkFaceBitmap(jobs.get(1),session);
            finish(jobs.get(1));
            assertFalse(capture.isRecycled());
        } finally {
            ShadowSharedMemory.setCreateShouldThrow(null);
            capture.recycle();
        }
    }

    @Test public void unreadablePhotoMappingWipesWorkerCopyAndRetriesSameTicket() throws Exception {
        Bitmap capture=Bitmap.createBitmap(960,540,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect();FaceSearch session=search()) {
            client.compare(8,1220,capture,true,session);
            idle();
            Message original=jobs.get(0);
            Bundle data=original.getData();
            data.putInt("frameWidth",1080);
            data.putInt("frameHeight",480); // Same byte count, beyond the face search limit.
            float[] copy=data.getFloatArray(AnalysisService.REFERENCE);
            ReflectionHelpers.callInstanceMethod(new AnalysisService(),"infer",
                    ReflectionHelpers.ClassParameter.from(Message.class,original));
            idle();
            assertArrayEquals(new float[copy.length],copy,0f);
            assertTrue(FaceVerifier.valid(session.reference()));
            assertEquals(2,jobs.size());
            assertEquals(8,jobs.get(1).arg1);
            assertEquals(1220,jobs.get(1).getData().getInt("at"));
            checkFaceBitmap(jobs.get(1),session);
            finish(jobs.get(1));
        } finally {capture.recycle();}
    }

    @Test @Config(sdk=22) @GraphicsMode(GraphicsMode.Mode.LEGACY)
    @SuppressWarnings("deprecation")
    public void olderControllersSendTheBoundedBitmap() {
        Bitmap capture=Bitmap.createBitmap(1920,1080,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect()) {
            client.submit(1,0,Detector.PEOPLE,capture,false,false,true,true);
            idle();
            Bundle data=jobs.get(0).getData();
            assertTrue(data.getBoolean("aerial"));
            assertFalse(data.containsKey(PeopleFrameBuffer.KEY));
            Bitmap preview=data.getParcelable("bitmap");
            assertEquals(Bitmap.Config.RGB_565,preview.getConfig());
            assertEquals(800,preview.getWidth());
            assertEquals(450,preview.getHeight());
        } finally {capture.recycle();}
    }

    @Test public void onlyAerialPeopleSharePixelsAndReuseAfterReply() throws Exception {
        Bitmap capture=Bitmap.createBitmap(1920,1080,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect()) {
            capture.eraseColor(Color.RED);
            client.submit(1,0,Detector.PEOPLE,capture,false,false,true,true);
            idle();
            Bundle first=jobs.get(0).getData();
            assertFalse(first.containsKey("bitmap"));
            SharedMemory shared=first.getParcelable(PeopleFrameBuffer.KEY,SharedMemory.class);
            assertNotNull(shared);
            assertTrue(shared.getSize()>1024*1024);
            Bundle malformed=new Bundle(first);
            malformed.putInt("frameHeight",AerialPeople.HEIGHT+1);
            assertThrows(IllegalArgumentException.class,()->PeopleFrameBuffer.read(malformed));
            malformed.putInt("frameHeight",1);
            assertThrows(IllegalArgumentException.class,()->PeopleFrameBuffer.read(malformed));
            capture.eraseColor(Color.BLUE);
            client.submit(2,0,Detector.PEOPLE,capture,false,false,true,true);
            idle();
            assertEquals(1,jobs.size());
            Bitmap red=PeopleFrameBuffer.read(first);
            assertEquals(Bitmap.Config.RGB_565,red.getConfig());
            assertEquals(AerialPeople.WIDTH,red.getWidth());
            assertEquals(Math.round(1080*AerialPeople.fit(1920,1080)),red.getHeight());
            assertEquals(Color.RED,red.getPixel(10,10));
            finish(jobs.get(0));
            client.submit(3,0,Detector.PEOPLE,capture,false,false,true,true);
            idle();
            Bundle second=jobs.get(1).getData();
            assertSame(shared,second.getParcelable(PeopleFrameBuffer.KEY,SharedMemory.class));
            Bitmap blue=PeopleFrameBuffer.read(second);
            assertEquals(Color.BLUE,blue.getPixel(10,10));
            assertEquals(Color.RED,red.getPixel(10,10));
            red.recycle();blue.recycle();
            finish(jobs.get(1));
            client.submit(4,0,Detector.CARS,capture,false,false,true,true);
            idle();
            Bundle car=jobs.get(2).getData();
            assertFalse(car.containsKey(PeopleFrameBuffer.KEY));
            assertEquals(Aerial.WIDTH,car.getParcelable("bitmap",Bitmap.class).getWidth());
            assertNull(ReflectionHelpers.getField(client,"shared"));
        } finally {capture.recycle();}
    }

    @Test public void workerReusesDestinationUntilRotationOrModeChange() throws Exception {
        AnalysisService service=new AnalysisService();
        Message job=Message.obtain(null,1,0,Detector.PEOPLE);
        Bitmap wide=Bitmap.createBitmap(320,180,Bitmap.Config.RGB_565);
        Bitmap tall=Bitmap.createBitmap(180,320,Bitmap.Config.RGB_565);
        try(PeopleFrameBuffer writer=new PeopleFrameBuffer()) {
            wide.eraseColor(Color.RED);
            writer.write(wide,job.getData());
            Bitmap first=service.readInput(job);
            assertNotSame(wide,first);
            assertEquals(Color.RED,first.getPixel(0,0));
            wide.eraseColor(Color.BLUE);
            writer.write(wide,job.getData());
            assertSame(first,service.readInput(job));
            assertEquals(Color.BLUE,first.getPixel(0,0));

            // Equal byte counts are insufficient when the orientation changes.
            writer.write(tall,job.getData());
            Bitmap rotated=service.readInput(job);
            assertNotSame(first,rotated);
            assertTrue(first.isRecycled());
            assertEquals(180,rotated.getWidth());
            assertEquals(320,rotated.getHeight());
            job.arg2=Detector.CARS;
            job.setData(new Bundle());
            job.getData().putParcelable("bitmap",wide);
            assertSame(wide,service.readInput(job));
            assertTrue(rotated.isRecycled());
            assertFalse(wide.isRecycled());
        } finally {job.recycle();wide.recycle();tall.recycle();}
    }

    @Test public void failedBinderSendReleasesFrameAndRetriesLightweight() throws Exception {
        Bitmap capture=Bitmap.createBitmap(1920,1080,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect()) {
            client.submit(1,0,Detector.PEOPLE,capture,false,false,true,true);
            idle();
            finish(jobs.get(0));
            int[] bytes={0};
            ReflectionHelpers.setField(client,"remote",new Messenger(new Binder() {
                @Override protected boolean onTransact(int code,Parcel data,Parcel reply,int flags) throws RemoteException {
                    bytes[0]=data.dataSize();
                    throw new TransactionTooLargeException();
                }
            }));
            client.submit(2,0,Detector.PEOPLE,capture,false,false,true,true);
            idle();
            assertTrue(bytes[0]>0 && bytes[0]<4096);
            assertTrue(client.backup());
            assertNull(ReflectionHelpers.getField(client,"shared"));
            assertEquals(2,jobs.size());
            Bundle retry=jobs.get(1).getData();
            assertFalse(retry.containsKey(PeopleFrameBuffer.KEY));
            assertFalse(retry.getBoolean("aerial"));
            assertTrue(retry.getParcelable("bitmap",Bitmap.class).getByteCount()<=500000);
            finish(jobs.get(1));
        } finally {capture.recycle();}
    }

    @Test public void allocationFailureRetriesOnlyWithSmallBitmap() throws Exception {
        Bitmap capture=Bitmap.createBitmap(1920,1080,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=connect()) {
            ShadowSharedMemory.setCreateShouldThrow(new ErrnoException("shared memory",OsConstants.ENOMEM));
            client.submit(1,0,Detector.PEOPLE,capture,false,false,true,true);
            idle();
            assertTrue(client.backup());
            assertEquals(1,jobs.size());
            Bundle retry=jobs.get(0).getData();
            assertFalse(retry.getBoolean("aerial"));
            assertFalse(retry.containsKey(PeopleFrameBuffer.KEY));
            Bitmap light=retry.getParcelable("bitmap",Bitmap.class);
            assertTrue(light.getWidth()*light.getHeight()<=125000);
            finish(jobs.get(0));
            assertFalse(capture.isRecycled());
        } finally {
            ShadowSharedMemory.setCreateShouldThrow(null);
            capture.recycle();
        }
    }
}
