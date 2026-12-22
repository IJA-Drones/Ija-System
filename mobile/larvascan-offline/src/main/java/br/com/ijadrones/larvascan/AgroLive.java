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

/** Optional live preview. One encoder, bounded uploads and no queue of captured images. */
final class AgroLive implements Closeable {
    interface Status {void update(String message);}
    static final String ENDED="Agro · encerrado";
    private static final byte[] EMPTY=new byte[0];
    private static final long HEARTBEAT=1500, VIEWER_WINDOW=4000;
    private final ReportQueue.Device device;
    private final Status listener;
    private final ReportGateway gateway;
    private final LivePace pace;
    private final ByteArrayOutputStream jpeg=new ByteArrayOutputStream(64*1024);
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final ScheduledThreadPoolExecutor network=new ScheduledThreadPoolExecutor(1);
    private ScheduledFuture<?> timer;
    private boolean encoding,closed,notifyStop,opened,sequenced;
    private boolean avcRequested,video,conserving,hot,videoConfirmed;
    private long retryVideoAt;
    private int videoGeneration;
    private String fallback,videoLabel,encoder,lastMedia,lastProblem;
    private int saturated;
    private int inFlight,sequence,issued,answered,failures;
    private long viewerUntil,retry=HEARTBEAT;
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

    synchronized void limit(boolean saving,boolean hot) {
        if(this.hot==hot && conserving==(saving || hot)) return;
        this.hot=hot;
        conserving=saving || hot;
        pace.limit(saving,hot);
        if(hot) lastProblem="temperatura alta";
        if(!closed && SystemClock.elapsedRealtime()<viewerUntil) showMedia();
    }

    // Keep the dedicated encoder available at a lower data rate under
    // moderate pressure. Severe heat always suspends video.
    synchronized boolean reduced() {return conserving;}

    synchronized boolean wantsVideo() {
        return !closed && !hot && SystemClock.elapsedRealtime()>=retryVideoAt && sequenced && avcRequested
                && opened && SystemClock.elapsedRealtime()<viewerUntil && bound();
    }

    synchronized boolean beginVideo() {
        if(video || !wantsVideo() || encoding) return false;
        video=true;
        videoGeneration++;
        videoConfirmed=false;
        videoLabel=null;
        fallback=null;
        saturated=0;
        showMedia();
        return true;
    }

    synchronized void configured(String name,int width,int height,int fps,boolean reduced) {
        if(closed || !video) return;
        encoder=name+" · "+width+" × "+height+" · alvo "+fps+" fps";
        videoLabel="Agro · H.264 "+Math.min(width,height)+"p"+(reduced?" · leve":"");
        if(SystemClock.elapsedRealtime()<viewerUntil) showMedia();
    }

    synchronized void pauseVideo(String reason,long cooldown) {
        video=false;
        videoConfirmed=false;
        if(reason!=null) {
            lastProblem=fallback=reason;
            retryVideoAt=cooldown==Long.MAX_VALUE?Long.MAX_VALUE:SystemClock.elapsedRealtime()+cooldown;
        }
        if(!closed && SystemClock.elapsedRealtime()<viewerUntil) showMedia();
    }

    private void showMedia() {
        String label;
        if(hot) label="Agro · JPEG · temperatura";
        else if(!sequenced) label="Agro · JPEG · servidor";
        else if(!avcRequested) label="Agro · JPEG · visor";
        else if(fallback!=null) label="Agro · JPEG · "+fallback;
        else if(video && videoConfirmed && videoLabel!=null) label=videoLabel;
        else label="Agro · iniciando H.264";
        if(!label.equals("Agro · iniciando H.264")) lastMedia=label;
        announce(label);
    }

    // Kept in memory only. Never include a URL, device id, image or token.
    synchronized String diagnostic() {
        return (lastMedia==null?"Agro · sem envio confirmado":lastMedia)
                +(encoder==null?"":"\n"+encoder)
                +(lastProblem==null?"":"\nÚltima ocorrência · "+lastProblem);
    }

    synchronized boolean congested() {return saturated>=3;}

    // A batch is already compressed by the hardware encoder. Never enqueue
    // more than the upload window or store/retry data from a missed batch.
    synchronized boolean offerVideo(byte[] batch) {
        if(!video || !wantsVideo() || batch.length==0 || batch.length>192*1024) return false;
        if(congested()) return false;
        if(inFlight>=LivePace.WINDOW) {
            saturated++;
            return false;
        }
        if(saturated>0) saturated--;
        int number=++sequence,order=++issued,generation=videoGeneration;
        String id=session;
        inFlight++;
        timer.cancel(false);
        network.execute(()->{
            long start=SystemClock.elapsedRealtime();
            synchronized(this) {
                if(generation!=videoGeneration || !video || !wantsVideo() || !id.equals(session)) {complete();return;}
            }
            ReportGateway.Response result=null;
            try {result=gateway.video(device,id,number,batch);}
            catch(Exception | OutOfMemoryError ignored) {}
            synchronized(this) {
                try {
                    if(video && generation==videoGeneration && id.equals(session) && order>answered && result!=null) {
                        int code=result.status;
                        if(code==400 || code==413 || code==415) {
                            pauseVideo("servidor "+code,code==415?Long.MAX_VALUE:15000);
                        } else if(code==200 && result.data!=null && result.data.optBoolean("avc")) {
                            videoConfirmed=true;
                        }
                    }
                    received(result,id,order,start,start,0,0);
                } finally {complete();}
            }
        });
        return true;
    }
    synchronized int edge() {return pace.edge();}
    synchronized boolean ready() {return waitMs()==0;}
    synchronized long waitMs() {
        long now=SystemClock.elapsedRealtime();
        if(video || closed || now>=viewerUntil || !bound()) return Long.MAX_VALUE;
        boolean full=encoding || inFlight>=(sequenced?LivePace.WINDOW:1);
        return Math.max(full?15:0,pace.waitMs(now));
    }

    /** Takes ownership of the caller's independent preview, including dropped frames. */
    synchronized boolean offer(Bitmap image,ScreenPreview pool,long started) {
        if(image==null || image.isRecycled()) return false;
        int edge=pace.edge();
        if(image.getWidth()>edge || image.getHeight()>edge || !ready()) {
            image.recycle();
            return false;
        }
        encoding=true;
        inFlight++;
        timer.cancel(false);
        int quality=pace.quality();
        network.execute(()->exchange(image,pool,started,quality,edge));
        return true;
    }

    private void schedule(long delay) {
        timer=network.schedule(()->{
            synchronized(AgroLive.this) {
                if(closed || inFlight!=0) return;
                inFlight++;
                // A heartbeat may overlap a static scene resuming. Do not
                // interrupt the codec while the viewer lease is still valid.
            }
            exchange(null,null,0,0,0);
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

    private void exchange(Bitmap image,ScreenPreview pool,long started,int quality,int edge) {
        byte[] bytes=EMPTY;
        if(image!=null) {
            try {
                if(bound()) bytes=encode(image,quality,jpeg);
            } catch(RuntimeException | OutOfMemoryError ignored) {
                // Drop only this frame. The local detector and heartbeat stay alive.
            } finally {pool.reclaim(image);}
        }
        String id,action;
        int number=0,order;
        long start=SystemClock.elapsedRealtime();
        synchronized(this) {
            if(image!=null) encoding=false;
            if(!bound()) end(false);
            if(closed) {complete();return;}
            if(image!=null) {
                if(!opened || start>=viewerUntil) {complete();return;}
                if(bytes.length==0 || start-started>=250) {
                    pace.failed();
                    if(inFlight>1) {complete();return;}
                    viewerUntil=0;
                    action="ping";
                    bytes=EMPTY;
                } else {
                    action="frame";
                    if(sequenced) number=++sequence;
                    pace.sent(started,bytes.length);
                }
            } else action=opened?"ping":"open";
            if(session==null) session=UUID.randomUUID().toString();
            id=session;
            order=++issued;
        }
        ReportGateway.Response response=null;
        try {
            response=number>0?gateway.frame(device,id,number,bytes):gateway.live(device,id,action,bytes);
        } catch(Exception | OutOfMemoryError ignored) {}
        synchronized(this) {
            try {received(response,id,order,start,started,bytes.length,edge);}
            finally {complete();}
        }
    }

    private void received(ReportGateway.Response response,String id,int order,long start,long started,int bytes,int edge) {
        int code=response==null?0:response.status;
        if(code==401 || code==403) {
            ReportSync.revoked(device);
            end(false);
            return;
        }
        if(closed) return;
        if(!bound()) {end(false);return;}
        // An older ACK must never resume capture after viewer loss or a new session.
        // Include idle heartbeats in ACK ordering without introducing gaps in video sequences.
        if(!id.equals(session) || order<=answered) return;
        answered=order;
        viewerUntil=0;
        if(code==409 || code==429) {
            if(code==429) pace.failed();
            if(code==409) {
                opened=false;
                session=null;
            }
            retry=HEARTBEAT;
            announce("Agro · aguardando");
        } else if(code==200 && response.data!=null && response.data.opt("assistindo") instanceof Boolean) {
            failures=0;
            if(!opened) {
                // Old servers can only store frames in arrival order.
                sequenced=Boolean.TRUE.equals(response.data.opt("sequencia"));
                sequence=0;
                pace.negotiate(sequenced);
                network.setCorePoolSize(sequenced?LivePace.WINDOW:1);
                opened=true;
            }
            avcRequested=Boolean.TRUE.equals(response.data.opt("avc"));
            if(response.data.optBoolean("assistindo")) viewerUntil=start+VIEWER_WINDOW;
            long now=SystemClock.elapsedRealtime();
            if(bytes>0) pace.delivered(edge,start-started,now-started,bytes);
            if(now<viewerUntil) showMedia();
            else announce("Agro · aguardando");
            retry=Math.max(250,HEARTBEAT-(now-start));
        } else {
            pace.failed();
            announce("Agro · sem rede");
            retry=HEARTBEAT << Math.min(failures++,2);
        }
    }

    // Only the last worker may schedule an idle ping or the final stop.
    private void complete() {
        if(--inFlight!=0) return;
        if(closed) finish();
        else schedule(retry);
    }

    @Override public synchronized void close() {end(true);}

    private void end(boolean notifyServer) {
        if(closed) return;
        closed=true;
        notifyStop=notifyServer;
        viewerUntil=0;
        if(timer!=null) timer.cancel(false);
        announce(ENDED);
        if(inFlight==0) finish();
    }

    private void finish() {
        if(notifyStop && session!=null) network.execute(()->{
            if(!bound()) return;
            try {
                int code=gateway.live(device,session,"stop",EMPTY).status;
                if(code==401 || code==403) ReportSync.revoked(device);
            } catch(Exception ignored) {}
        });
        network.shutdown();
    }
}
