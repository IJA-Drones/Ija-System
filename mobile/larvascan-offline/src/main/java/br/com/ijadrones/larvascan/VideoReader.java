package br.com.ijadrones.larvascan;

import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.graphics.Bitmap;
import android.graphics.SurfaceTexture;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.Surface;
import android.view.TextureView;
import android.widget.FrameLayout;
import java.io.Closeable;
import java.io.IOException;

/** The native Android player owns the clock. Analysis only samples the current texture. */
final class VideoReader extends FrameLayout implements Closeable, TextureView.SurfaceTextureListener {
    interface Listener {
        void prepared(int length);
        void progress(int at);
        void frameAvailable();
        void finished();
        void failed(String message);
    }
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final FrameLayout picture;
    private final ScanView marks,previous;
    private SpeedDecoder decoder;
    private float speed=1;
    private boolean custom;
    private int decoderId;
    private final Listener listener;
    private final TextureView texture;
    private MediaPlayer player;
    private Surface surface;
    private Uri uri;
    private String asset;
    static final int[] ORDERS={5237,6604,6920};
    static String clipPath(int index) {return "os/os-"+ORDERS[index]+".mp4";}
    private int width,height,position,length;
    private boolean prepared,running,closed,seeking,textureReady,done;
    private long lastProgress,frameSerial;
    private final Runnable tick=this::advance;
    private final Runnable openingTimeout=()->fail("V04 · O Android demorou para abrir o vídeo. Tente um MP4 H.264 em 720p.");

    VideoReader(Context context,Listener listener) {
        super(context);
        this.listener=listener;
        setBackgroundColor(0xff06141b);
        picture=new FrameLayout(context);
        addView(picture,new LayoutParams(-1,-1,Gravity.CENTER));
        texture=new TextureView(context);
        picture.addView(texture,new LayoutParams(-1,-1));
        texture.setSurfaceTextureListener(this);
        marks=new ScanView(context,true);
        picture.addView(marks,new LayoutParams(-1,-1));
        previous=new ScanView(context,false);
        previous.setVisibility(GONE);
        picture.addView(previous,new LayoutParams(1,1,Gravity.RIGHT|Gravity.BOTTOM));
    }

    void open(Uri selected) {
        if(selected==null || !("content".equals(selected.getScheme()) || "file".equals(selected.getScheme()))) {
            fail("V01 · Escolha um vídeo do armazenamento local.");return;
        }
        uri=selected;
        ui.postDelayed(openingTimeout,15000);
        prepareIfReady();
    }
    void openClip(int index) {
        asset=clipPath(index);
        ui.postDelayed(openingTimeout,15000);
        prepareIfReady();
    }
    private void prepareIfReady() {
        if((uri==null && asset==null) || surface==null || player!=null || closed) return;
        try {
            player=new MediaPlayer();
            player.setOnErrorListener((mp,what,extra)->{
                fail("V02 · O Android recusou o vídeo ("+what+"/"+extra+"). Tente MP4 H.264 em 720p.");
                return true;
            });
            player.setOnPreparedListener(mp->{
                if(closed) return;
                ui.removeCallbacks(openingTimeout);
                length=mp.getDuration();width=mp.getVideoWidth();height=mp.getVideoHeight();
                if(length<=0 || width<=0 || height<=0) {
                    fail("V03 · O Android não encontrou uma faixa de vídeo compatível.");return;
                }
                fit();
                prepared=true;
                listener.prepared(length);
            });
            player.setOnCompletionListener(mp->{if(running && !closed) complete();});
            player.setOnSeekCompleteListener(mp->{
                if(closed) return;
                seeking=false;
                lastProgress=SystemClock.uptimeMillis();
                position=mp.getCurrentPosition();
                listener.progress(position);
                if(textureReady) listener.frameAvailable();
            });
            try(AssetFileDescriptor fd=asset==null?
                    getContext().getContentResolver().openAssetFileDescriptor(uri,"r"):
                    getContext().getAssets().openFd(asset)) {
                if(fd==null) throw new IOException();
                if(fd.getDeclaredLength()<0) player.setDataSource(fd.getFileDescriptor());
                else player.setDataSource(fd.getFileDescriptor(),fd.getStartOffset(),fd.getDeclaredLength());
            }
            player.setSurface(surface);
            player.setVolume(0,0);
            player.prepareAsync();
        } catch(SecurityException e) {
            fail("V01 · O sistema não liberou a leitura. Escolha o arquivo pelo botão Abrir vídeo.");
        } catch(IOException | RuntimeException e) {
            fail("V01 · Falha na leitura. Verifique o arquivo e o cartão.");
        }
    }
    private void fit() {
        if(getWidth()==0 || getHeight()==0 || width==0 || height==0) return;
        float ratio=Math.min(getWidth()/(float)width,getHeight()/(float)height);
        int w=Math.max(1,Math.round(width*ratio)),h=Math.max(1,Math.round(height*ratio));
        picture.setLayoutParams(new LayoutParams(w,h,Gravity.CENTER));
        previous.setLayoutParams(new LayoutParams(Math.max(1,w*44/100),Math.max(1,h*44/100),Gravity.RIGHT|Gravity.BOTTOM));
    }
    @Override protected void onSizeChanged(int w,int h,int oldW,int oldH) {fit();}
    @Override public void onSurfaceTextureAvailable(SurfaceTexture st,int w,int h) {
        if(closed) return;
        surface=new Surface(st);
        if(custom) openDecoder();
        else if(player==null) prepareIfReady();
        else {
            try {player.setSurface(surface);}
            catch(RuntimeException e) {fail("V05 · Não foi possível retomar a imagem. Abra o vídeo novamente.");}
        }
    }
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture st,int w,int h) {}
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture st) {
        stopDecoder();
        try {if(player!=null) player.setSurface(null);} catch(RuntimeException ignored) {}
        if(surface!=null) surface.release();
        surface=null;textureReady=false;
        return true;
    }
    @Override public void onSurfaceTextureUpdated(SurfaceTexture st) {
        if(closed) return;
        frameSerial++;
        textureReady=true;
        if(prepared && !seeking) listener.frameAvailable();
    }
    long frameSerial() {return frameSerial;}
    void preview() {
        if(!prepared || closed || running) return;
        if(textureReady && !seeking) listener.frameAvailable();
        else if(!seeking) seek(position);
    }
    void speed(float value) {
        speed=value;
        if(closed || !prepared) return;
        if(custom) {
            if(decoder!=null) decoder.playback(running,speed);
            return;
        }
        if(speed!=1) switchDecoder();
    }
    void switchDecoder() {
        if(custom || closed || !prepared || surface==null) return;
        custom=true;
        ui.removeCallbacks(tick);
        if(player!=null) {
            player.setOnErrorListener(null);player.setOnCompletionListener(null);
            player.setOnSeekCompleteListener(null);player.release();player=null;
        }
        openDecoder();
    }
    private void stopDecoder() {
        decoderId++;
        if(decoder!=null) {decoder.close();decoder=null;}
    }
    private void openDecoder() {
        stopDecoder();
        final int id=decoderId;
        textureReady=false;seeking=true;
        decoder=new SpeedDecoder(getContext(),surface,uri,asset,new SpeedDecoder.Events() {
            public void shown(int at) {ui.post(()->{
                if(closed || decoderId!=id) return;
                position=at;seeking=false;listener.progress(at);
                if(textureReady) listener.frameAvailable();
            });}
            public void ended() {ui.post(()->{if(!closed && decoderId==id) complete();});}
            public void failed() {ui.post(()->{
                if(!closed && decoderId==id) fail("V11 · O monitor recusou este modo de reprodução. Abra o arquivo em 1×.");
            });}
        });
        decoder.open(position,running,speed);
    }
    void start() {
        if(closed || !prepared || running) return;
        if(done) seek(0);
        if(closed) return;
        try {
            if(custom) {
                running=true;setKeepScreenOn(true);
                if(decoder!=null) decoder.playback(true,speed);
                return;
            }
            player.start();running=true;
            lastProgress=SystemClock.uptimeMillis();
            setKeepScreenOn(true);
            advance();
        } catch(RuntimeException e) {fail("V06 · O player não iniciou. Tente MP4 H.264 em 720p.");}
    }
    void pause() {
        if(closed || !running) return;
        running=false;
        ui.removeCallbacks(tick);
        setKeepScreenOn(false);
        try {
            if(custom) {if(decoder!=null) decoder.playback(false,speed);return;}
            player.pause();
            if(!seeking) position=player.getCurrentPosition();
        } catch(RuntimeException e) {fail("V07 · Reprodução interrompida pelo Android.");}
    }
    void seek(int ms) {
        if(closed || !prepared) return;
        position=Math.max(0,Math.min(ms,length-1));
        done=false;
        lastProgress=SystemClock.uptimeMillis();
        textureReady=false;seeking=true;
        if(custom) {
            if(decoder!=null) decoder.seek(position);
            listener.progress(position);return;
        }
        try {player.seekTo(position);}
        catch(RuntimeException e) {fail("V08 · O Android recusou o salto no vídeo.");return;}
        listener.progress(position);
    }
    private void advance() {
        if(!running || closed) return;
        int now;
        try {now=seeking?position:player.getCurrentPosition();}
        catch(RuntimeException e) {fail("V09 · O player do Android foi interrompido.");return;}
        if(now!=position) lastProgress=SystemClock.uptimeMillis();
        else if(SystemClock.uptimeMillis()-lastProgress>9000) {
            fail("V10 · O player parou em "+(position/1000)+" s. Teste outro MP4 H.264 em 720p.");return;
        }
        position=now;
        listener.progress(position);
        if(running && !closed) ui.postDelayed(tick,125);
    }
    private void complete() {
        running=false;done=true;position=length;
        ui.removeCallbacks(tick);
        setKeepScreenOn(false);
        listener.progress(position);
        listener.finished();
    }

    Bitmap vehicleSample() {
        if(closed || !prepared || seeking || !textureReady || !texture.isAvailable()) return null;
        double k=Math.min(1.,Math.min(1280./Math.max(width,height),Math.sqrt(1250000./((double)width*height))));
        return texture.getBitmap(Math.max(1,(int)(width*k)),Math.max(1,(int)(height*k)));
    }
    Bitmap aerialSample(boolean people) {
        if(closed || !prepared || seeking || !textureReady || !texture.isAvailable()) return null;
        double k=people?VehicleClient.AerialPreview.captureScale(width,height):Math.min(1.,Aerial.fit(width,height));
        return texture.getBitmap(Math.max(1,(int)Math.round(width*k)),Math.max(1,(int)Math.round(height*k)));
    }
    Bitmap sample() {
        return sample(false);
    }
    Bitmap sample(boolean faceSearch) {
        if(closed || !prepared || seeking || !textureReady || !texture.isAvailable()) return null;
        double factor=faceSearch?FaceSearch.captureScale(width,height):
                Math.min(1.,Math.min(Math.sqrt(125000./((double)width*height)),640./Math.max(width,height)));
        return texture.getBitmap(Math.max(1,(int)(width*factor)),Math.max(1,(int)(height*factor)));
    }
    void remember(Bitmap frame,FrameAnalyzer.Result result,int at,String stamp) {
        marks.remember(frame,result,at,stamp);
    }
    void clearHistory() {marks.clearHistory();}
    void overlay(FrameAnalyzer.Result result) {
        previous.setVisibility(GONE);previous.show(null,null,null);
        marks.show(null,result,null);
    }
    // Only recorded footage can opt into this view. Never freeze the live camera feed.
    void synchronizedFrame(Bitmap frame,FrameAnalyzer.Result result,String stamp) {
        previous.setVisibility(GONE);previous.show(null,null,null);
        marks.show(frame,result,"Quadro da IA · "+stamp);
    }
    void delayed(Bitmap frame,FrameAnalyzer.Result result,String stamp) {
        marks.show(null,null,null);
        previous.show(frame,result,"Análise "+stamp);
        previous.setVisibility(VISIBLE);
    }
    private void fail(String detail) {if(!closed) listener.failed(detail);}
    @Override public void close() {
        if(closed) return;
        clearHistory();
        closed=true;running=false;
        ui.removeCallbacksAndMessages(null);
        setKeepScreenOn(false);
        texture.setSurfaceTextureListener(null);stopDecoder();
        if(player!=null) {player.release();player=null;}
        if(surface!=null) {surface.release();surface=null;}
    }
}
