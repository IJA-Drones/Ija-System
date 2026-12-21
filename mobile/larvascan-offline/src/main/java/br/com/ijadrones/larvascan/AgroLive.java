package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

import java.io.ByteArrayOutputStream;
import java.io.Closeable;
import java.util.UUID;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

/** Optional live preview. At most one in-flight image, never persisted or retried. */
final class AgroLive implements Closeable {
    interface Status {void update(String message);}
    static final String ENDED="Agro · encerrado";
    private static final byte[] EMPTY=new byte[0];
    private static final long HEARTBEAT=1500, VIEWER_WINDOW=4000;
    private final ReportQueue.Device device;
    private final Status listener;
    private final ReportGateway gateway;
    private final LivePace pace;
    private final ByteArrayOutputStream jpeg=new ByteArrayOutputStream(48*1024);
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final ScheduledThreadPoolExecutor network=new ScheduledThreadPoolExecutor(1);
    private ScheduledFuture<?> timer;
    private boolean busy,closed,opened;
    private long viewerUntil;
    private int failures;
    private String session;
    private volatile String last;

    AgroLive(ReportQueue.Device device,Status listener,boolean withAnalysis) {
        this(device,listener,withAnalysis,new ReportGateway());
    }
    AgroLive(ReportQueue.Device device,Status listener,boolean withAnalysis,ReportGateway gateway) {
        this.device=device;
        pace=new LivePace(withAnalysis);
        this.listener=listener;
        this.gateway=gateway;
        network.setRemoveOnCancelPolicy(true);
        if(!bound()) {end(false);return;}
        announce("Agro · aguardando");
        schedule(0);
    }

    private boolean bound() {return device!=null && device==ReportSync.linkedDevice();}

    private void announce(String message) {
        if(message.equals(last)) return;
        last=message;
        ui.post(()->{if(message.equals(last)) listener.update(message);});
    }

    synchronized void limit(boolean saving,boolean hot) {pace.limit(saving,hot);}
    synchronized int edge() {return pace.edge();}
    synchronized boolean ready() {return waitMs()==0;}
    synchronized long waitMs() {
        long now=SystemClock.elapsedRealtime();
        if(closed || now>=viewerUntil || !bound()) return Long.MAX_VALUE;
        return Math.max(busy?15:0,pace.waitMs(now));
    }

    /** Takes ownership of the caller's independent preview, including dropped frames. */
    synchronized boolean offer(Bitmap image,ScreenPreview pool,long started) {
        if(image==null || image.isRecycled()) return false;
        if(image.getWidth()>LivePace.MAX_EDGE || image.getHeight()>LivePace.MAX_EDGE || !ready()) {
            image.recycle();
            return false;
        }
        busy=true;
        timer.cancel(false);
        int quality=pace.quality();
        network.execute(()->exchange(image,pool,started,quality));
        return true;
    }

    private void schedule(long delay) {
        timer=network.schedule(()->{
            synchronized(AgroLive.this) {
                if(closed || busy) return;
                busy=true;
            }
            exchange(null,null,0,0);
        },delay,TimeUnit.MILLISECONDS);
    }

    static byte[] encode(Bitmap image,int quality,ByteArrayOutputStream out) {
        for(;quality>=20;quality-=20) {
            out.reset();
            if(!image.compress(Bitmap.CompressFormat.JPEG,quality,out)) break;
            if(out.size()>0 && out.size()<=ReportGateway.MAX_BYTES) return out.toByteArray();
        }
        return EMPTY;
    }

    private void exchange(Bitmap image,ScreenPreview pool,long started,int quality) {
        byte[] bytes=EMPTY;
        if(image!=null) {
            try {
                if(bound()) bytes=encode(image,quality,jpeg);
            } catch(RuntimeException | OutOfMemoryError ignored) {
                // Drop only this frame. The local detector and heartbeat stay alive.
            } finally {pool.reclaim(image);}
        }
        String action;
        long start=SystemClock.elapsedRealtime();
        synchronized(this) {
            if(closed) return;
            if(!bound()) {end(false);return;}
            if(session==null) session=UUID.randomUUID().toString();
            if(bytes.length!=0 && start<viewerUntil && start-started<250 && opened) {
                action="frame";
            } else {
                action=opened?"ping":"open";
                bytes=EMPTY;
            }
        }
        ReportGateway.Response response=null;
        try {response=gateway.live(device,session,action,bytes);}
        catch(Exception | OutOfMemoryError ignored) {}
        received(response,start,started,bytes.length);
    }

    private synchronized void received(ReportGateway.Response response,long start,long started,int bytes) {
        busy=false;
        int code=response==null?0:response.status;
        if(code==401 || code==403) {
            ReportSync.revoked(device);
            end(false);
            return;
        }
        if(closed) return;
        if(!bound()) {end(false);return;}
        viewerUntil=0;
        if(code==409 || code==429) {
            if(code==429) pace.failed();
            if(code==409) {
                opened=false;
                session=null;
            }
            announce("Agro · aguardando");
            schedule(HEARTBEAT);
        } else if(code==200 && response.data!=null && response.data.opt("assistindo") instanceof Boolean) {
            failures=0;
            opened=true;
            if(response.data.optBoolean("assistindo")) viewerUntil=start+VIEWER_WINDOW;
            long now=SystemClock.elapsedRealtime();
            if(bytes>0) pace.delivered(started,start-started,now-started,bytes);
            announce(now<viewerUntil?"Agro · ao vivo":"Agro · aguardando");
            schedule(Math.max(250,HEARTBEAT-(now-start)));
        } else {
            pace.failed();
            announce("Agro · sem rede");
            schedule(HEARTBEAT << Math.min(failures++,2));
        }
    }

    @Override public synchronized void close() {end(true);}

    private void end(boolean notifyServer) {
        if(closed) return;
        closed=true;
        viewerUntil=0;
        if(timer!=null) timer.cancel(false);
        announce(ENDED);
        // Serialize stop after a possible in-flight upload, without blocking the pilot.
        if(notifyServer && session!=null) network.execute(()->{
            if(!bound()) return;
            try {
                int code=gateway.live(device,session,"stop",EMPTY).status;
                if(code==401 || code==403) ReportSync.revoked(device);
            } catch(Exception ignored) {}
        });
        network.shutdown();
    }
}
