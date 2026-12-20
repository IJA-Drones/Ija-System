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
    // The secondary worker can finish several frames later. Always show its own
    // crop, never an annotation attached to a car in the current frame.
    static final class Reading {
        final Bitmap crop;
        final String plate,model,source;
        final int company;
        Reading(Bitmap crop,String plate,String model,int company,String source) {
            this.crop=crop;this.plate=plate;this.model=model;this.company=company;this.source=source;
        }
        String title() {return VehicleBook.title(plate,model,company);}
        String detail() {
            if(company==VehicleVision.MATCH) return "Placa IJA · "+model;
            if(company==VehicleVision.POSSIBLE) return "Possível frota IJA";
            return model.isEmpty()?"Modelo incerto":"Sugestão · "+model;
        }
        int priority() {
            if(!plate.isEmpty()) return 2;
            return company==VehicleVision.POSSIBLE || !model.isEmpty()?1:0;
        }
    }
    private Reading latest;
    Reading latest() {return latest;}
    private final Runnable expire=this::clearReading;
    private void clearReading() {
        latest=null;
        listener.update("");
    }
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
    // The original frame stays available for review and vehicle crops.
    static final class AerialPreview {
        private final Paint paint=new Paint(Paint.FILTER_BITMAP_FLAG);
        private final Rect bounds=new Rect();
        private Bitmap preview;
        private Canvas canvas;

        static boolean highResolution() {return Build.VERSION.SDK_INT>=27;}
        static double captureScale(int w,int h) {
            return Math.min(1.,highResolution()?AerialPeople.fit(w,h):Aerial.fit(w,h));
        }
        Bitmap draw(Bitmap frame) {return draw(frame,false);}
        Bitmap draw(Bitmap frame,boolean people) {
            int w=frame.getWidth(),h=frame.getHeight();
            double ratio=people?captureScale(w,h):Math.min(1.,Aerial.fit(w,h));
            int width=Math.max(1,(int)Math.round(w*ratio)),height=Math.max(1,(int)Math.round(h*ratio));
            if(preview==null || preview.isRecycled() || preview.getWidth()!=width || preview.getHeight()!=height) {
                preview=Bitmap.createBitmap(width,height,Bitmap.Config.RGB_565);
                canvas=new Canvas(preview);
                bounds.set(0,0,width,height);
            } else if(frame.hasAlpha()) {
                canvas.drawColor(Color.BLACK);
            }
            canvas.drawBitmap(frame,null,bounds,paint);
            return preview;
        }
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
        final Bitmap crop=pending;
        Message request=Message.obtain(null,1,id,0);
        request.getData().putParcelable("crop",crop);
        request.replyTo=new Messenger(new Handler(Looper.getMainLooper(),msg->{
            if(closed || id!=ticket || msg.arg1!=id || !busy) return true;
            ui.removeCallbacks(timeout);
            busy=false;
            Bundle b=msg.getData();
            if(b.getBoolean("failed")) {fail();return true;}
            String plate=b.getString("plate",""),model=b.getString("model","");
            int company=b.getInt("company",0);
            VehicleBook.add(context,plate,model,company,source);
            Reading reading=new Reading(crop,plate,model,company,source);
            if(latest==null || reading.priority()>=latest.priority()) {
                latest=reading;
                ui.removeCallbacks(expire);
                ui.postDelayed(expire,plate.isEmpty()?3200:5500);
                listener.update(reading.title());
            }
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
        closed=true;ticket++;busy=false;pending=null;latest=null;
        ui.removeCallbacks(expire);
        ui.removeCallbacks(timeout);
        if(connection!=null) try {context.unbindService(connection);} catch(RuntimeException ignored) {}
        connection=null;rpc=null;
    }
}
