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
    }
    private final Context context;
    private final Callback callback;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private Messenger remote;
    private ServiceConnection connection;
    private boolean closed,backup,waiting,checking,detail,recorded,fast,aerial,vertical;
    private int ticket,time,stage,serial;
    private Bitmap input;
    private VehicleClient.AerialPreview preview;
    private PeopleFrameBuffer shared;
    private String firstProblem;
    private final Runnable timeout=()->fail("I05 · Tempo de resposta esgotado.");

    AnalysisClient(Context context,Callback callback) {
        this.context=context;this.callback=callback;
    }
    boolean backup() {return backup;}
    void submit(int id,int position,int stage,Bitmap image,boolean detail,boolean recorded,boolean fast,boolean overhead) {
        submit(id,position,stage,image,detail,recorded,fast,overhead,false);
    }
    void submit(int id,int position,int stage,Bitmap image,boolean detail,boolean recorded,boolean fast,
                boolean overhead,boolean straightDown) {
        if(image==null) throw new IllegalArgumentException("Quadro vazio");
        queue(id,position,stage,image,detail,recorded,fast,overhead,straightDown);
    }
    void checkModel(int id,int stage,boolean fast) {queue(id,0,stage,null,true,true,fast,false,false);}
    private void queue(int id,int at,int type,Bitmap image,boolean full,boolean file,boolean quick,boolean overhead,boolean straightDown) {
        if(closed || waiting) return;
        aerial=!backup && Detector.nano(type) && overhead;
        vertical=aerial && type==Detector.PEOPLE && straightDown;
        ticket=id;time=at;stage=type;checking=image==null;
        detail=full;recorded=file;fast=quick;
        if(shared!=null && (!aerial || type!=Detector.PEOPLE || checking)) releaseShared();
        // Do not overwrite a preview until the worker (including any retry)
        // has replied. The original image stays with the player or live view.
        if(aerial && image!=null) {
            try {
                if(preview==null) preview=new VehicleClient.AerialPreview();
                image=preview.draw(image,type==Detector.PEOPLE);
            } catch(RuntimeException | LinkageError | OutOfMemoryError error) {
                input=image;waiting=true;
                fail("I08 · Falha ao preparar a prévia aérea.");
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
    private void send() {
        final int request=++serial;
        Message m=Message.obtain(null,checking?2:1,ticket,stage);
        m.replyTo=new Messenger(new Handler(Looper.getMainLooper(),r->reply(request,r)));
        Bundle data=m.getData();
        data.putInt("at",time);data.putInt("generation",ticket);
        data.putBoolean("fast",fast);data.putBoolean("detail",detail);data.putBoolean("recorded",recorded);
        data.putBoolean("aerial",aerial && !backup);
        data.putBoolean("vertical",vertical && !backup);
        try {
            if(!checking && aerial && !backup && stage==Detector.PEOPLE && VehicleClient.AerialPreview.highResolution()) {
                if(shared==null) shared=new PeopleFrameBuffer();
                shared.write(input,data);
            } else if(!checking) data.putParcelable("bitmap",input);
            remote.send(m);
        } catch(RemoteException | android.system.ErrnoException | RuntimeException | LinkageError | OutOfMemoryError e) {
            fail("I08 · Falha no envio do quadro.");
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
        if(data.containsKey("error")) {fail("I09 · "+data.getString("error"));return true;}
        FrameAnalyzer.Result result;
        try {result=AnalysisService.decode(data,m.arg2);}
        catch(RuntimeException e) {fail("I10 · Resposta inválida.");return true;}
        waiting=false;input=null;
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
        disconnect();
    }
}
