package br.com.ijadrones.larvascan;

import android.app.Service;
import android.content.Intent;
import android.graphics.Bitmap;
import android.os.*;
import java.io.*;

/** A separate low-priority process. A failed optional read must not stop the camera or boxes. */
public final class VehicleService extends Service {
    private final HandlerThread thread=new HandlerThread("LarvaScan-vehicles",android.os.Process.THREAD_PRIORITY_BACKGROUND);
    private Handler worker;
    private Messenger receiver;
    private VehicleVision vision;

    @Override public void onCreate() {
        super.onCreate();
        thread.start();
        worker=new Handler(thread.getLooper(),this::inspect);
        receiver=new Messenger(worker);
    }
    @Override public IBinder onBind(Intent ignored) {return receiver.getBinder();}

    private byte[] asset(String name) throws IOException {
        try(InputStream in=getAssets().open("veiculos/"+name)) {
            byte[] data=new byte[in.available()];
            new DataInputStream(in).readFully(data);
            return data;
        }
    }
    private boolean inspect(Message request) {
        if(request.replyTo==null) return true;
        Message reply=Message.obtain(null,1,request.arg1,0);
        Bundle b=reply.getData();
        Bitmap crop=null;
        try {
            crop=request.getData().getParcelable("crop");
            if(crop==null || (long)crop.getWidth()*crop.getHeight()>176000) throw new IOException();
            if(vision==null) {
                boolean fleet=java.util.Arrays.asList(getAssets().list("veiculos")).contains("frota.bin");
                vision=new VehicleVision(this::asset,fleet);
            }
            int w=crop.getWidth(),h=crop.getHeight();
            int[] rgb=new int[w*h];
            crop.getPixels(rgb,0,w,0,0,w,h);
            boolean plateOnly=request.getData().getBoolean("plateOnly");
            VehicleVision.Result value=vision.analyze(rgb,w,h,plateOnly);
            if(plateOnly && !value.plate.isEmpty())
                b.putIntArray("plateArea",new int[]{value.plateX,value.plateY,
                        value.plateX+value.plateWidth,value.plateY+value.plateHeight});
            b.putString("plate",value.plate);b.putString("model",value.model);
            b.putInt("company",value.company);
        } catch(Exception | LinkageError | OutOfMemoryError e) {
            b.putBoolean("failed",true);
        } finally {
            if(crop!=null) crop.recycle();
        }
        try {request.replyTo.send(reply);} catch(RemoteException ignored) {}
        return true;
    }
    @Override public void onDestroy() {
        worker.removeCallbacksAndMessages(null);
        worker.post(()->{if(vision!=null) vision.close();thread.quitSafely();});
        super.onDestroy();
    }
}
