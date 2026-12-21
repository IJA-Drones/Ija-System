package br.com.ijadrones.larvascan;

import android.app.*;
import android.content.*;
import android.content.res.Configuration;
import android.graphics.*;
import android.hardware.display.*;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.*;
import android.os.*;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.*;
import android.widget.Toast;
import java.nio.ByteBuffer;
import java.util.Locale;

/** User-initiated sharing. No frames on disk, no network connection. */
public final class LiveService extends Service {
    static final String STOP="br.com.ijadrones.larvascan.STOP";
    static final String SWITCH="br.com.ijadrones.larvascan.SWITCH";
    static final String CLEAR="br.com.ijadrones.larvascan.CLEAR";
    static volatile String lastReport;
    static volatile boolean running;
    // Set only by the host's onStop after an explicit camera selection.
    static volatile boolean cameraRequested;
    static final int READY=1;
    private static final String CHANNEL="captura";
    private static final int NOTICE=41;
    private static final int CLEAR_MS=70;

    private final Handler main=new Handler(Looper.getMainLooper());
    private final HandlerThread thread=new HandlerThread("LarvaScan-screen");
    private Handler worker;
    private WindowManager windows;
    private MediaProjection projection;
    private VirtualDisplay mirror;
    private ImageReader reader;
    private ScanView overlay;
    private AnalysisClient client;
    private VehicleClient vehicles;
    private String carCount="";
    private final LarvaAlert alert=new LarvaAlert();
    private FaceSearch faceSearch;
    private final FaceCadence cadence=new FaceCadence();
    private boolean reviewActive;
    private int reviewFrames;
    private long capturedAt,clearedThrough=-1;
    private boolean sound,fast,aerial,vertical;
    private ResultReceiver reply;
    private boolean firstImage=true;
    private volatile boolean wantsImage;
    private final Runnable noFrame=this::missingFrame;
    private final Runnable noCamera=()->end("Tempo para abrir a câmera esgotado.");
    private Bitmap frame;
    private int[] pixels;
    private int mode,waterFilter,frames,valid,marks;
    private long millis;
    private volatile boolean stopped;
    private int width,height,displayWidth,displayHeight;
    private final MediaProjection.Callback endProjection=new MediaProjection.Callback() {
        @Override public void onStop() { end("Compartilhamento encerrado"); }
    };
    private final BroadcastReceiver sleep=new BroadcastReceiver() {
        @Override public void onReceive(Context c,Intent i) { end("Tela apagada"); }
    };

    @Override public IBinder onBind(Intent intent) {return null;}
    @Override public void onCreate() {
        super.onCreate();
        thread.start();
        worker=new Handler(thread.getLooper());
        windows=(WindowManager)getSystemService(WINDOW_SERVICE);
        if(Build.VERSION.SDK_INT>=26) {
            NotificationChannel ch=new NotificationChannel(CHANNEL,"Análise ao vivo",NotificationManager.IMPORTANCE_LOW);
            ((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).createNotificationChannel(ch);
        }
        IntentFilter filter=new IntentFilter(Intent.ACTION_SCREEN_OFF);
        if(Build.VERSION.SDK_INT>=33) registerReceiver(sleep,filter,Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(sleep,filter);
    }

    private Notification notification(String body) {
        int flags=PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT>=23) flags|=PendingIntent.FLAG_IMMUTABLE;
        PendingIntent stop=PendingIntent.getService(this,0,new Intent(this,LiveService.class).setAction(STOP),flags);
        Notification.Builder b=Build.VERSION.SDK_INT>=26?new Notification.Builder(this,CHANNEL):new Notification.Builder(this);
        if(cameraRequested && client!=null && !Detector.directOnnx(mode)) {
            PendingIntent change=PendingIntent.getService(this,1,new Intent(this,LiveService.class).setAction(SWITCH),flags);
            b.addAction(R.drawable.ic_status,mode==Detector.LARVAE?"Usar Água":"Usar Larvas",change);
        }
        if(faceSearch!=null && overlay!=null && overlay.historySize()>0) {
            PendingIntent clear=PendingIntent.getService(this,2,new Intent(this,LiveService.class).setAction(CLEAR),flags);
            b.addAction(new Notification.Action.Builder(R.drawable.ic_status,"Limpar rostos",clear).build());
        }
        return b.setSmallIcon(R.drawable.ic_status).setOngoing(true).setOnlyAlertOnce(true)
            .setContentTitle("IJA Drones  ·  Toque para parar").setContentText(body)
            .setContentIntent(stop).setCategory(Notification.CATEGORY_SERVICE).build();
    }
    @Override public int onStartCommand(Intent intent,int flags,int id) {
        if(intent==null || STOP.equals(intent.getAction())) {
            end("Análise interrompida"); return START_NOT_STICKY;
        }
        if(CLEAR.equals(intent.getAction())) {
            if(!running) stopSelf();
            else if(faceSearch!=null && overlay!=null) {
                clearedThrough=SystemClock.elapsedRealtime()+CLEAR_MS;
                overlay.clearHistory();
                overlay.show(null,null,null);
                faceSearch.reset();
                reviewActive=false;
                updateNotice("Miniaturas apagadas · Busca em andamento");
            }
            return START_NOT_STICKY;
        }
        if(SWITCH.equals(intent.getAction())) {
            if(!running) stopSelf();
            else if(cameraRequested && client!=null && !Detector.directOnnx(mode)) {
                mode=mode==Detector.LARVAE?Detector.WATER:Detector.LARVAE;
                if(overlay!=null) overlay.show(null,null,null);
                updateNotice("Mudando para "+Detector.TITLES[mode]+"…");
            }
            return START_NOT_STICKY;
        }
        if(running || stopped) return START_NOT_STICKY;
        try {
            reply=intent.getParcelableExtra("reply");
            Intent token=intent.getParcelableExtra("consent");
            if(token==null) throw new SecurityException();
            startForeground(NOTICE,notification("Aguardando a imagem da tela"));
            MediaProjectionManager manager=(MediaProjectionManager)getSystemService(MEDIA_PROJECTION_SERVICE);
            projection=manager.getMediaProjection(Activity.RESULT_OK,token);
            if(projection==null) throw new SecurityException();
            projection.registerCallback(endProjection,main);
            mode=intent.getIntExtra("mode",Detector.WATER);
            if(mode==Detector.FACES && intent.hasExtra(FaceSearch.SESSION)) {
                IBinder handle=intent.getExtras().getBinder(FaceSearch.SESSION);
                if(!(handle instanceof FaceSearch) || !FaceVerifier.valid(((FaceSearch)handle).reference())) {
                    end("Referência indisponível. Selecione a foto novamente.");
                    return START_NOT_STICKY;
                }
                faceSearch=(FaceSearch)handle;
                faceSearch.reset();
            }
            aerial=Detector.nano(mode) && intent.getBooleanExtra("aerial",true);
            vertical=mode==Detector.PEOPLE && aerial && intent.getBooleanExtra("vertical",false);
            sound=intent.getBooleanExtra("sound",true);
            fast=faceSearch!=null || intent.getBooleanExtra("fast",true);
            waterFilter=intent.getIntExtra("waterFilter",Detector.BOTH);
            DisplayMetrics dm=new DisplayMetrics();
            windows.getDefaultDisplay().getRealMetrics(dm);
            if(dm.widthPixels<=0 || dm.heightPixels<=0) throw new IllegalStateException();
            displayWidth=dm.widthPixels;
            displayHeight=dm.heightPixels;
            double edge=mode==Detector.CARS?1280.:640.;
            double area=mode==Detector.CARS?1250000.:125000.;
            double shrink=Math.min(1.,Math.min(edge/Math.max(dm.widthPixels,dm.heightPixels),
                    Math.sqrt(area/((double)dm.widthPixels*dm.heightPixels))));
            // People need the detector resolution only. No second full-size crop or OCR.
            if(mode==Detector.PEOPLE && aerial)
                shrink=VehicleClient.AerialPreview.captureScale(dm.widthPixels,dm.heightPixels);
            if(faceSearch!=null) shrink=FaceSearch.captureScale(dm.widthPixels,dm.heightPixels);
            width=2*Math.max(1,(int)(dm.widthPixels*shrink/2));
            height=2*Math.max(1,(int)(dm.heightPixels*shrink/2));
            reader=ImageReader.newInstance(width,height,PixelFormat.RGBA_8888,3);
            reader.setOnImageAvailableListener(this::received,worker);
            mirror=projection.createVirtualDisplay("IJA Drones",width,height,dm.densityDpi,
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,reader.getSurface(),null,main);
            if(mirror==null) throw new IllegalStateException();
            running=true;
            lastReport=null;
            main.postDelayed(noFrame,6000);
        } catch(RuntimeException | LinkageError | OutOfMemoryError e) {
            end("T02 · Captura indisponível ("+e.getClass().getSimpleName()+")");
        }
        return START_NOT_STICKY;
    }

    private void ready() {
        if(stopped) return;
        main.removeCallbacks(noFrame);
        if(reply!=null) reply.send(READY,Bundle.EMPTY);
        main.postDelayed(noCamera,30000);
        waitForCamera();
    }

    private void waitForCamera() {
        if(stopped) return;
        if(!cameraRequested) {
            main.postDelayed(this::waitForCamera,200);
            return;
        }
        main.removeCallbacks(noCamera);
        client=new AnalysisClient(this,new AnalysisClient.Callback() {
            public void result(int job,int at,FrameAnalyzer.Result result) {
                if(stopped || !cameraRequested) return;
                if(result.stage!=mode) {sample();return;}
                if(aerial && client.backup()) {
                    aerial=false;vertical=false;
                    toast("Detector aéreo indisponível. Usando Leve.");
                }
                report(result.filtered(waterFilter));
            }
            public void failure(String reason) {end("I02 · "+reason);}
        });
        updateNotice(Detector.TITLES[mode]+" · Aguardando imagem da câmera");
        try {addOverlay();} catch(RuntimeException | OutOfMemoryError e) {overlay=null;}
        if(overlay==null) toast("Sem marcações na tela. Volte ao app IJA Drones para ver o resultado.");
        main.postDelayed(this::sample,1500);
    }

    private void missingFrame() {
        if(stopped) return;
        if(client==null) {
            end("T03 · O monitor não entregou a primeira imagem da tela.");
            return;
        }
        // A static display may not produce another image. Stay armed for the
        // next real frame, without processing an old picture a second time.
        if(!cameraRequested) {end("Compartilhamento encerrado");return;}
        if(wantsImage) {
            if(faceSearch!=null) {
                faceSearch.reset();
                cadence.onFrameTimeout();
            }
            updateNotice("Aguardando nova imagem da câmera");
        }
    }

    private void addOverlay() {
        if(Build.VERSION.SDK_INT>=23 && !Settings.canDrawOverlays(this)) return;
        int type=Build.VERSION.SDK_INT>=26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY :
                WindowManager.LayoutParams.TYPE_SYSTEM_ALERT;
        int flags=WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                |WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN|WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS;
        WindowManager.LayoutParams p=new WindowManager.LayoutParams(-1,-1,type,flags,PixelFormat.TRANSLUCENT);
        p.gravity=Gravity.TOP|Gravity.LEFT;
        if(Build.VERSION.SDK_INT>=31) p.alpha=.75f;
        try {
            ScanView view=new ScanView(this,true);
            windows.addView(view,p);
            overlay=view;
        } catch(RuntimeException denied) { overlay=null; }
    }

    // Clear live boxes only. The persistent review strip is masked before inference.
    private void sample() {
        if(stopped || !cameraRequested) return;
        if(overlay!=null) overlay.show(null,null,null);
        main.postDelayed(()->{
            if(stopped || !cameraRequested) return;
            main.postDelayed(noFrame,5000);
            wantsImage=true;
        },fast?CLEAR_MS:135);
    }

    // Drain the display continuously. Never feed the initial host screen to the model.
    private void received(ImageReader source) {
        if(stopped) return;
        try (Image image=source.acquireLatestImage()) {
            if(image==null || stopped) return;
            if(firstImage) {
                firstImage=false;
                main.post(this::ready);
                return;
            }
            if(!wantsImage || !cameraRequested) return;
            wantsImage=false;
            long captured=SystemClock.elapsedRealtime();
            if(frame==null) frame=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
            Image.Plane plane=image.getPlanes()[0];
            ByteBuffer buffer=plane.getBuffer();
            if((mode!=Detector.FACES && !(mode==Detector.PEOPLE && aerial)) ||
                    !copyPackedRgba(buffer,plane.getRowStride(),plane.getPixelStride(),frame)) {
                if(pixels==null) pixels=new int[width*height];
                readRgba(buffer,plane.getRowStride(),plane.getPixelStride(),width,height,pixels);
                frame.setPixels(pixels,0,width,0,0,width,height);
            }
            main.post(()->{
                if(stopped || !cameraRequested) return;
                main.removeCallbacks(noFrame);
                try {
                    if(faceSearch!=null) {
                        capturedAt=captured;
                        if(overlay!=null) overlay.excludeHistory(frame,displayWidth,displayHeight);
                        client.compare(frames+1,(int)captured,frame,false,faceSearch);
                    }
                    else client.submit(frames+1,0,mode,frame,false,false,fast,aerial,vertical);
                } catch(RuntimeException | OutOfMemoryError e) {fail(e);}
            });
        } catch(RuntimeException | LinkageError | OutOfMemoryError e) {fail(e);}
    }

    // A packed RGBA display plane already has the native ARGB_8888 byte layout.
    // Avoid a full int[] and three Java buffer accesses per pixel when possible.
    static boolean copyPackedRgba(ByteBuffer raw,int pitch,int step,Bitmap target) {
        if(step!=4 || pitch!=target.getRowBytes() || raw.remaining()<target.getByteCount()
                || target.getConfig()!=Bitmap.Config.ARGB_8888) return false;
        target.setHasAlpha(false);
        target.copyPixelsFromBuffer(raw);
        return true;
    }

    static void readRgba(ByteBuffer raw,int pitch,int step,int w,int h,int[] pixels) {
        int base=raw.position();
        for(int y=0,i=0;y<h;y++) {
            int pos=base+y*pitch;
            for(int x=0;x<w;x++,pos+=step) {
                pixels[i++]=0xff000000 | (raw.get(pos)&255)<<16 | (raw.get(pos+1)&255)<<8 | (raw.get(pos+2)&255);
            }
        }
    }

    private void fail(Throwable problem) {
        main.post(()->end("T04 · Falha na leitura de tela ("+problem.getClass().getSimpleName()+")"));
    }
    private void report(FrameAnalyzer.Result result) {
        if(stopped) return;
        if(faceSearch!=null && capturedAt<=clearedThrough) {
            sample();
            return;
        }
        frames++;
        if(!result.dark) {
            valid++; millis+=result.ms;
            if(!result.boxes.isEmpty()) marks++;
        }
        if(faceSearch!=null) result=faceSearch.observe(result,capturedAt);
        boolean review=result.face==FaceSearch.State.REVIEW;
        if(review) {
            if(reviewFrames==0 && overlay==null) toast(result.label());
            reviewFrames++;
        }
        alert.update(result,sound);
        String label=result.label();
        long wait=fast?150:700;
        long visibility=wait;
        long nextSample=0;
        if(faceSearch!=null) {
            // Include thumbnail and notification work in the wait. The overlay
            // still gets its full CLEAR_MS before accepting a fresh frame.
            long now=SystemClock.uptimeMillis();
            long elapsed=SystemClock.elapsedRealtime()-capturedAt;
            wait=cadence.waitMs(result,capturedAt,elapsed,CLEAR_MS);
            nextSample=now+wait;
            if(review && overlay!=null && frame!=null) {
                String stamp=android.text.format.DateFormat.format("HH:mm:ss",System.currentTimeMillis()-elapsed).toString();
                try {overlay.remember(frame,result,capturedAt,stamp);}
                catch(OutOfMemoryError e) {end("I03 · Memória insuficiente para a miniatura.");return;}
            }
            // On a pan, don't leave an old box on a different person until the next sample.
            // A longer pause after confirmation must not prolong the live box.
            long normalVisibility=Math.max(150,FaceSearch.gapMs(result)-elapsed-CLEAR_MS);
            visibility=result.shift.moving()?FaceSearch.MOVING_TTL_MS-elapsed:Math.min(wait,normalVisibility);
        }
        if(mode==Detector.CARS && frame!=null) {
            label=(aerial?"Aéreo · ":"Leve · ")+label;
            carCount=label;
            if(vehicles==null) vehicles=new VehicleClient(this,s->{
                if(stopped || !cameraRequested) return;
                if(overlay!=null) overlay.reading(vehicles.latest());
                updateNotice(s.isEmpty()?carCount:"Recorte · "+s+" · "+carCount);
            });
            if(overlay!=null) overlay.show(null,result,label);
            vehicles.offer(frame,result,"Ao vivo");
            if(vehicles.latest()!=null) label="Recorte · "+vehicles.latest().title()+" · "+label;
        } else {
            if(mode==Detector.PEOPLE) label=(vertical?"Vertical · ":aerial?"Aéreo · ":"Leve · ")+label;
            if(overlay!=null) {
                String badge="IJA Drones  ·  "+label;
                overlay.show(null,visibility>0?result:null,badge);
                if(visibility>0 && visibility<wait) {
                    long at=capturedAt;
                    main.postDelayed(()->{
                        if(overlay!=null && capturedAt==at && at>clearedThrough) overlay.show(null,null,badge);
                    },visibility);
                }
            }
            label=Detector.TITLES[mode]+" · "+label;
        }
        if(review!=reviewActive || frames==1 || frames%3==0) updateNotice(label);
        reviewActive=review;
        if(faceSearch!=null) main.postAtTime(this::sample,nextSample);
        else main.postDelayed(this::sample,wait);
    }
    private void updateNotice(String label) {
        try {((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).notify(NOTICE,notification(label));}
        catch(RuntimeException ignored) {}
    }
    private void toast(String message) {
        try {Toast.makeText(this,message,Toast.LENGTH_LONG).show();} catch(RuntimeException ignored) {}
    }
    private String summary(String reason) {
        if(frames==0) return reason+"  ·  Sem quadros analisados";
        if(valid==0) return "Tela escura. O sistema pode ter ocultado o vídeo da câmera.";
        if(faceSearch!=null) return reason+" · "+valid+" quadros · "+marks+" com rosto · "
                +reviewFrames+" com possível correspondência · IA em "+millis/valid+" ms em média";
        return String.format(Locale.ROOT,"%s  ·  %d quadros  ·  %d com marcações  ·  %d ms em média",
            reason,valid,marks,millis/valid);
    }
    @Override public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        if(running && (width>height)!=(c.orientation==Configuration.ORIENTATION_LANDSCAPE)) end("Orientação alterada");
    }
    @Override public void onTrimMemory(int level) {
        super.onTrimMemory(level);
        if(running && (level==TRIM_MEMORY_RUNNING_CRITICAL || level==TRIM_MEMORY_RUNNING_LOW))
            end("I03 · Pouca memória. Compartilhamento encerrado.");
    }
    private void end(String reason) {
        if(stopped) return;
        lastReport=summary(reason);
        stopCapture();
        toast(lastReport);
        stopSelf();
    }
    private void stopCapture() {
        if(stopped) return;
        stopped=true;running=false;cameraRequested=false;wantsImage=false;
        if(faceSearch!=null) {faceSearch.close();faceSearch=null;}
        alert.close();
        if(reply!=null) {reply.send(0,Bundle.EMPTY);reply=null;}
        if(vehicles!=null) {vehicles.close();vehicles=null;}
        if(client!=null) {client.close();client=null;}
        main.removeCallbacksAndMessages(null);
        if(overlay!=null) {
            overlay.clearHistory();
            try {windows.removeViewImmediate(overlay);} catch(RuntimeException ignored) {}
            overlay=null;
        }
        if(mirror!=null) {
            try {mirror.release();} catch(RuntimeException ignored) {}
        }
        if(projection!=null) {
            try {projection.unregisterCallback(endProjection);} catch(RuntimeException ignored) {}
            try {projection.stop();} catch(RuntimeException ignored) {}
        }
        worker.removeCallbacksAndMessages(null);
        worker.post(()->{
            if(reader!=null) {
                try {reader.close();} catch(RuntimeException ignored) {}
            }
            if(frame!=null) frame.recycle();
            thread.quitSafely();
        });
        stopForeground(true);
    }
    @Override public void onDestroy() {
        if(!stopped) lastReport=summary("Análise encerrada");
        stopCapture();unregisterReceiver(sleep);super.onDestroy();
    }
}
