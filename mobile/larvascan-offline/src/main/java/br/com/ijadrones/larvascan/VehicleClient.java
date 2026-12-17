package br.com.ijadrones.larvascan;

import android.content.*;
import android.graphics.*;
import android.os.*;
import java.io.Closeable;
import java.util.*;

/** Send one just-detected crop at a time. Never queue screenshots or block the main detector. */
final class VehicleClient implements Closeable {
    private final Context context;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final Listener listener;
    interface Listener {void update(String text);}
    private final Runnable timeout=this::fail;
    private Messenger rpc;
    private Bitmap pending;
    private ServiceConnection connection;
    private String source;
    private int turn,ticket;
    private long next;
    private boolean busy,closed;
    VehicleClient(Context c,Listener notify) {context=c;listener=notify;}
    boolean ready() {return !closed && !busy && SystemClock.uptimeMillis()>=next;}
    static Bitmap preview(Bitmap original) {
        int w=original.getWidth(),h=original.getHeight();
        double ratio=Math.min(1.,Math.min(640./Math.max(w,h),Math.sqrt(125000./((double)w*h))));
        if(ratio>=1.) return original;
        return Bitmap.createScaledBitmap(original,Math.max(1,(int)(w*ratio)),Math.max(1,(int)(h*ratio)),true);
    }
    static Rect region(Detector.Box b,int w,int h) {
        float mx=(b.right-b.left)*.05f,my=(b.bottom-b.top)*.05f;
        return new Rect(Math.max(0,Math.round((b.left-mx)*w)),Math.max(0,Math.round((b.top-my)*h)),
                Math.min(w,Math.round((b.right+mx)*w)),Math.min(h,Math.round((b.bottom+my)*h)));
    }
    void offer(Bitmap frame,FrameAnalyzer.Result result,String origin) {
        if(!ready() || frame==null || frame.isRecycled() || result.stage!=Detector.CARS || result.dark) return;
        int w=frame.getWidth(), h=frame.getHeight();
        List<Rect> choices=new ArrayList<>();
        for(Detector.Box b:result.boxes) {
            if(b.kind!=Detector.CAR_BOX) continue;
            Rect rect=region(b,w,h);
            if(rect.width()>=64 && rect.height()>=40) choices.add(rect);
        }
        if(choices.isEmpty()) return;
        Rect r=choices.get(turn%choices.size());
        turn=(turn+1)&0x7fffffff;
        int a=r.width(),d=r.height();
        double z=Math.min(1.,Math.min(720./Math.max(a,d),Math.sqrt(175000./((double)a*d))));
        try {
            pending=Bitmap.createBitmap(Math.max(1,(int)(a*z)),Math.max(1,(int)(d*z)),Bitmap.Config.ARGB_8888);
            new Canvas(pending).drawBitmap(frame,r,new Rect(0,0,pending.getWidth(),pending.getHeight()),new Paint(Paint.FILTER_BITMAP_FLAG));
            busy=true;source=origin;ticket++;
            next=SystemClock.uptimeMillis()+1400;
            ui.postDelayed(timeout,20000);
            if(rpc!=null) send();else connect();
        } catch(RuntimeException | OutOfMemoryError problem) {fail();}
    }
    private void connect() {
        connection=new ServiceConnection() {
            public void onServiceConnected(ComponentName n,IBinder b) {
                if(connection!=this || closed) return;
                rpc=new Messenger(b);
                send();
            }
            public void onServiceDisconnected(ComponentName n) {if(connection==this) fail();}
        };
        if(!context.bindService(new Intent(context,VehicleService.class),connection,Context.BIND_AUTO_CREATE)) fail();
    }
    private void send() {
        if(!busy || pending==null || closed) return;
        final int id=ticket;
        Message request=Message.obtain(null,1,id,0);
        request.getData().putParcelable("crop",pending);
        request.replyTo=new Messenger(new Handler(Looper.getMainLooper(),msg->{
            if(closed || id!=ticket || msg.arg1!=id || !busy) return true;
            ui.removeCallbacks(timeout);
            busy=false;
            Bundle b=msg.getData();
            if(b.getBoolean("failed")) {fail();return true;}
            String plate=b.getString("plate",""),model=b.getString("model","");
            int company=b.getInt("company",0);
            if(company==VehicleVision.POSSIBLE || !plate.isEmpty() || !model.isEmpty()) {
                VehicleBook.add(context,plate,model,company,source);
                listener.update(VehicleBook.title(plate,model,company));
            } else listener.update("Sem leitura confiável");
            return true;
        }));
        try {rpc.send(request);pending=null;}
        catch(RemoteException | RuntimeException | OutOfMemoryError e) {fail();}
    }
    private void fail() {
        if(closed) return;
        close();
        listener.update("Leitura indisponível · detecção ativa");
    }
    public void close() {
        closed=true;ticket++;busy=false;pending=null;
        ui.removeCallbacks(timeout);
        if(connection!=null) try {context.unbindService(connection);} catch(RuntimeException ignored) {}
        connection=null;rpc=null;
    }
}
