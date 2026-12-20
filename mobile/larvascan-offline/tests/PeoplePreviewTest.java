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
        job.replyTo.send(reply);
        idle();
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
