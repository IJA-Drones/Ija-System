package br.com.ijadrones.larvascan;

import android.content.*;
import android.graphics.Bitmap;
import android.os.*;
import java.io.Closeable;

/** Single in-flight request. A failed system worker is retried once in an independent process. */
final class AnalysisClient implements Closeable {
    interface Callback {
        void result(int ticket,int time,FrameAnalyzer.Result result);
        void failure(String reason);
        default void photoReady(float[] reference) {}
    }
    private final Context context;
    private final Callback callback;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private Messenger remote;
    private ServiceConnection connection;
    private boolean closed,backup,waiting,checking,detail,recorded,fast,aerial,vertical,autoPeople;
    private int ticket,time,stage,serial;
    private Bitmap input;
    private android.net.Uri photo;
    private float[] target;
    private VehicleClient.AerialPreview preview;
    private PeopleFrameBuffer shared;
    private boolean faceBitmapOnly;
    private String firstProblem;
    private final Runnable timeout=()->fail("I05 · Tempo de resposta esgotado.");

    AnalysisClient(Context context,Callback callback) {
        this.context=context;this.callback=callback;
    }
    boolean backup() {return backup;}
    void preparePhoto(android.net.Uri uri) {
        if(closed || waiting || uri==null) throw new IllegalStateException();
        photo=uri;
        queue(0,0,Detector.FACES,null,false,false,true,false,false);
    }
    void compare(int id,int at,Bitmap frame,boolean recorded,FaceSearch search) {
        if(closed || waiting) return;
        if(frame==null) throw new IllegalArgumentException("Quadro vazio");
        target=search.reference();
        submit(id,at,Detector.FACES,frame,false,recorded,true,false);
    }
    void submit(int id,int position,int stage,Bitmap image,boolean detail,boolean recorded,boolean fast,boolean overhead) {
        submit(id,position,stage,image,detail,recorded,fast,overhead,false);
    }
    void submit(int id,int position,int stage,Bitmap image,boolean detail,boolean recorded,boolean fast,
                boolean overhead,boolean straightDown) {
        if(image==null) throw new IllegalArgumentException("Quadro vazio");
        queue(id,position,stage,image,detail,recorded,fast,overhead,straightDown);
    }
    void submitAuto(int id,int position,Bitmap image,boolean detail,boolean recorded,boolean fast) {
        if(image==null) throw new IllegalArgumentException("Quadro vazio");
        queue(id,position,Detector.PEOPLE,image,detail,recorded,fast,true,false,true);
    }
    void checkModel(int id,int stage,boolean fast) {queue(id,0,stage,null,true,true,fast,false,false);}
    private boolean shareFrame() {
        return !checking && !backup && VehicleClient.AerialPreview.highResolution() &&
                ((aerial && stage==Detector.PEOPLE) || (target!=null && !faceBitmapOnly));
    }
    private void queue(int id,int at,int type,Bitmap image,boolean full,boolean file,boolean quick,boolean overhead,boolean straightDown) {
        queue(id,at,type,image,full,file,quick,overhead,straightDown,false);
    }
    private void queue(int id,int at,int type,Bitmap image,boolean full,boolean file,boolean quick,boolean overhead,boolean straightDown,boolean automatic) {
        if(closed || waiting) return;
        aerial=!backup && Detector.nano(type) && overhead;
        vertical=aerial && type==Detector.PEOPLE && straightDown;
        autoPeople=aerial && type==Detector.PEOPLE && automatic;
        ticket=id;time=at;stage=type;checking=image==null;
        detail=full;recorded=file;fast=quick;
        if(shared!=null && !shareFrame()) releaseShared();
        // Do not overwrite a preview until the worker (including any retry)
        // has replied. The original image stays with the player or live view.
        if((aerial || target!=null) && image!=null) {
            try {
                if(preview==null) preview=new VehicleClient.AerialPreview();
                image=preview.draw(image,type==Detector.PEOPLE || target!=null);
            } catch(RuntimeException | LinkageError | OutOfMemoryError error) {
                input=image;waiting=true;
                fail(target!=null?"I08 · Falha ao preparar o quadro da busca.":"I08 · Falha ao preparar a prévia aérea.");
                return;
            }
        } else {
            preview=null;
            if(Detector.nano(type) && image!=null) image=VehicleClient.preview(image);
        }
        input=image;waiting=true;
        attempt();
    }
    private void attempt() {
        ui.postDelayed(timeout,backup?20000:30000);
        if(remote!=null) {send();return;}
        ServiceConnection c=new ServiceConnection() {
            public void onServiceConnected(ComponentName name,IBinder binder) {
                if(closed || connection!=this) return;
                remote=new Messenger(binder);
                if(waiting) send();
            }
            public void onServiceDisconnected(ComponentName name) {
                if(connection==this) AnalysisClient.this.onServiceDisconnected(name);
            }
            public void onBindingDied(ComponentName name) {if(connection==this) fail("I06 · Conexão encerrada.");}
            public void onNullBinding(ComponentName name) {if(connection==this) fail("I07 · Conexão recusada.");}
        };
        connection=c;
        try {
            Intent intent=new Intent(context,backup?BackupService.class:AnalysisService.class);
            if(!context.bindService(intent,c,Context.BIND_AUTO_CREATE)) fail("I07 · O serviço não iniciou.");
        } catch(RuntimeException e) {fail("I07 · Permissão de serviço recusada.");}
    }
    // API 21–26 and devices where the shared mapping failed use a bounded RGB565
    // payload. The source used for playback/review is never sent or recycled here.
    private static Bitmap faceBitmap(Bitmap frame) {
        int w=frame.getWidth(),h=frame.getHeight();
        double scale=Math.min(640./w,360./h);
        if(scale<1.) frame=Bitmap.createScaledBitmap(frame,Math.max(1,(int)(w*scale)),
                Math.max(1,(int)(h*scale)),true);
        if(frame.getConfig()!=Bitmap.Config.RGB_565 || frame.getByteCount()>640*360*2)
            throw new IllegalArgumentException("Prévia inválida");
        return frame;
    }
    private boolean retryFaceBitmap() {
        if(target==null || !shareFrame()) return false;
        faceBitmapOnly=true;
        disconnect();
        attempt();
        return true;
    }
    private void send() {
        final int request=++serial;
        Message m=Message.obtain(null,photo!=null?AnalysisService.PHOTO:checking?2:1,ticket,stage);
        m.replyTo=new Messenger(new Handler(Looper.getMainLooper(),r->reply(request,r)));
        Bundle data=m.getData();
        if(photo!=null) data.putParcelable("photo",photo);
        data.putInt("at",time);data.putInt("generation",ticket);
        data.putBoolean("fast",fast);data.putBoolean("detail",detail);data.putBoolean("recorded",recorded);
        data.putBoolean("aerial",aerial && !backup);
        data.putBoolean("vertical",vertical && !backup);
        if(autoPeople && !backup) data.putBoolean("autoPeople",true);
        try {
            if(shareFrame()) {
                if(shared==null) shared=new PeopleFrameBuffer();
                shared.write(input,data);
            } else if(!checking) data.putParcelable("bitmap",target==null?input:faceBitmap(input));
            if(target!=null) data.putFloatArray(AnalysisService.REFERENCE,target.clone());
            remote.send(m);
        } catch(RemoteException | android.system.ErrnoException | RuntimeException | LinkageError | OutOfMemoryError e) {
            if(!retryFaceBitmap()) fail("I08 · Falha no envio do quadro.");
        }
    }
    public void onServiceDisconnected(ComponentName name) {
        if(!waiting) {disconnect();return;}
        fail("I06 · O Android encerrou o processo da IA.");
    }
    private boolean reply(int request,Message m) {
        if(closed || !waiting || request!=serial || ticket!=m.arg1) return true;
        ui.removeCallbacks(timeout);
        Bundle data=m.getData();
        if(data.getBoolean(AnalysisService.RETRY_FACE_BITMAP) && retryFaceBitmap()) return true;
        if(data.containsKey("error")) {
            fail((photo==null?"I09 · ":"")+data.getString("error"));
            return true;
        }
        if(photo!=null) {
            float[] reference=data.getFloatArray(AnalysisService.REFERENCE);
            if(!FaceVerifier.valid(reference)) {fail("Referência inválida. Escolha outra foto.");return true;}
            photo=null;
            waiting=false;
            callback.photoReady(reference);
            return true;
        }
        FrameAnalyzer.Result result;
        try {
            if(m.arg2!=stage) throw new IllegalArgumentException();
            result=AnalysisService.decode(data,m.arg2);
            if((target!=null)!=(result.face!=FaceSearch.State.OFF)) throw new IllegalArgumentException();
        }
        catch(RuntimeException e) {fail("I10 · Resposta inválida.");return true;}
        waiting=false;input=null;target=null;
        callback.result(ticket,time,result);
        return true;
    }
    private void fail(String reason) {
        if(closed) return;
        disconnect();
        if(!backup && waiting && (!Detector.directOnnx(stage) || aerial)) {
            backup=true;
            firstProblem=reason;
            // A failed send can itself be due to Binder pressure. Retry with
            // the smaller preview used by the light detector.
            if(aerial && input!=null) {
                try {input=VehicleClient.preview(input);preview=null;}
                catch(RuntimeException | OutOfMemoryError e) {
                    close();
                    callback.failure(reason+" Reserva · Falha ao reduzir a imagem.");
                    return;
                }
            }
            attempt();
            return;
        }
        close();
        callback.failure(firstProblem==null?reason:firstProblem+" Reserva · "+reason);
    }
    private void disconnect() {
        ui.removeCallbacks(timeout);
        releaseShared();
        serial++;
        ServiceConnection old=connection;
        connection=null;remote=null;
        if(old!=null) try {context.unbindService(old);} catch(RuntimeException ignored) {}
    }
    private void releaseShared() {
        if(shared!=null) {shared.close();shared=null;}
    }
    @Override public void close() {
        if(closed) return;
        closed=true;input=null;preview=null;waiting=false;
        photo=null;target=null;
        disconnect();
    }
}
