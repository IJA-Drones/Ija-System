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

/** User-initiated screen analysis. Full-screen preview needs a separate, session-only grant. */
public final class LiveService extends Service {
    static final String STOP="br.com.ijadrones.larvascan.STOP";
    static final String STOP_STREAM="br.com.ijadrones.larvascan.STOP_STREAM";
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
    private LivePeopleMarks peopleMarks;
    private boolean autoPeople;
    private volatile LiveSetup.Grant grant;
    private volatile AgroLive stream;
    // Constructed on the main thread. Capture and teardown run on the worker.
    private volatile VideoSession video;
    private final ScreenPreview preview=new ScreenPreview();
    private ScanView previewMarks;
    private volatile long reserveUntil,lastRaw;
    private volatile int reserveMs=110;
    private final Runnable powerCheck=this::checkPower;
    private Runnable pendingMarks;
    private String streamStatus,streamSummary;
    private boolean previewOnly;
    private AnalysisClient client;
    private VehicleClient vehicles;
    private String carCount="";
    private final LarvaAlert alert=new LarvaAlert();
    private FaceSearch faceSearch;
    // Re-read the current grant on delayed OCR replies and on the storage
    // worker. Stopping the stream immediately leaves only local alerts.
    private final MatchReport reports=new MatchReport(
            ()->cameraRequested && !this.stopped && stream!=null?grant:null);
    private PlateSearch plateSearch;
    private int plateAlerts;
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
    private Bitmap frame,capture,previewSource;
    private int[] pixels;
    private int mode,waterFilter,frames,valid,marks;
    private long millis;
    private volatile boolean stopped;
    private int width,height,modelWidth,modelHeight,displayWidth,displayHeight;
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
        if(stream!=null && !previewOnly) {
            PendingIntent halt=PendingIntent.getService(this,3,new Intent(this,LiveService.class).setAction(STOP_STREAM),flags);
            b.addAction(new Notification.Action.Builder(R.drawable.ic_status,"Parar transmissão",halt).build());
        }
        String title=streamStatus==null?"IJA Drones":streamStatus;
        return b.setSmallIcon(R.drawable.ic_status).setOngoing(true).setOnlyAlertOnce(true)
            .setContentTitle(title+"  ·  Toque para parar").setContentText(body)
            .setContentIntent(stop).setCategory(Notification.CATEGORY_SERVICE).build();
    }
    @Override public int onStartCommand(Intent intent,int flags,int id) {
        if(intent==null || STOP.equals(intent.getAction())) {
            end("Análise interrompida"); return START_NOT_STICKY;
        }
        if(STOP_STREAM.equals(intent.getAction())) {
            if(!running) stopSelf();
            else if(previewOnly) end("Transmissão encerrada.");
            else stopStreaming("Transmissão encerrada. IA local ativa.");
            return START_NOT_STICKY;
        }
        if(CLEAR.equals(intent.getAction())) {
            if(!running) stopSelf();
            else if(faceSearch!=null && overlay!=null) {
                cancelPendingMarks();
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
                cancelPendingMarks();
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
            if(intent.hasExtra(LiveSetup.GRANT)) {
                IBinder handle=intent.getExtras().getBinder(LiveSetup.GRANT);
                if(!(handle instanceof LiveSetup.Grant) || !((LiveSetup.Grant)handle).valid()) {
                    end("Vínculo alterado. Confira o drone em Relatos.");return START_NOT_STICKY;
                }
                grant=(LiveSetup.Grant)handle;
                previewOnly=grant.only;
            }
            mode=intent.getIntExtra("mode",Detector.WATER);
            if(!previewOnly && mode==Detector.CARS && intent.hasExtra(PlateSearch.EXTRA)) {
                String target=VehicleVision.plate(intent.getStringExtra(PlateSearch.EXTRA));
                if(target.isEmpty()) {end("Placa inválida.");return START_NOT_STICKY;}
                plateSearch=new PlateSearch(target);
            }
            if(!previewOnly && mode==Detector.FACES && intent.hasExtra(FaceSearch.SESSION)) {
                IBinder handle=intent.getExtras().getBinder(FaceSearch.SESSION);
                if(!(handle instanceof FaceSearch) || !FaceVerifier.valid(((FaceSearch)handle).reference())) {
                    end("Referência indisponível. Selecione a foto novamente.");
                    return START_NOT_STICKY;
                }
                faceSearch=(FaceSearch)handle;
                faceSearch.reset();
            }
            autoPeople=!previewOnly && mode==Detector.PEOPLE && intent.getBooleanExtra("autoPeople",false);
            aerial=autoPeople || Detector.nano(mode) && intent.getBooleanExtra("aerial",true);
            vertical=!autoPeople && mode==Detector.PEOPLE && aerial && intent.getBooleanExtra("vertical",false);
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
            modelWidth=2*Math.max(1,(int)(dm.widthPixels*shrink/2));
            modelHeight=2*Math.max(1,(int)(dm.heightPixels*shrink/2));
            // The shared screen can be sharper than a small detector input.
            // Use one projection and preserve the original detector dimensions.
            if(grant!=null) shrink=screenScale(shrink,dm.widthPixels,dm.heightPixels,previewOnly);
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

    static double screenScale(double detectorScale,int w,int h,boolean only) {
        double share=Math.min(1.,(double)LivePace.MAX_EDGE/Math.max(w,h));
        return only?share:Math.max(detectorScale,share);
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
        try {addOverlay();} catch(RuntimeException | OutOfMemoryError e) {overlay=null;}
        if(grant!=null) main.postDelayed(this::startStreaming,1500);
        if(previewOnly) {
            updateNotice("Aguardando a câmera para transmitir ao Agro");
            return;
        }
        if(mode==Detector.PEOPLE && overlay!=null)
            peopleMarks=new LivePeopleMarks(main,overlay,getResources().getDisplayMetrics().density);
        client=new AnalysisClient(this,new AnalysisClient.Callback() {
            public void result(int job,int at,FrameAnalyzer.Result result) {
                if(stopped || !cameraRequested) return;
                if(result.stage!=mode) {sample();return;}
                if(aerial && client.backup()) {
                    aerial=false;vertical=false;autoPeople=false;
                    toast("Detector aéreo indisponível. Usando Leve.");
                }
                report(result.filtered(waterFilter));
            }
            public void failure(String reason) {end("I02 · "+reason);}
        });
        updateNotice(Detector.TITLES[mode]+" · Aguardando imagem da câmera");
        if(overlay==null) toast("IA sem caixas no controle. Confira a permissão de marcações em Ao vivo.");
        main.postDelayed(this::sample,1500);
    }

    private void startStreaming() {
        if(stopped || !cameraRequested || grant==null || stream!=null) return;
        if(!grant.valid()) {stopStreaming("Vínculo removido. Transmissão encerrada.");return;}
        try {
            stream=new AgroLive(grant.device,this::streamState,!previewOnly);
            checkPower();
            startVideo(reader.getSurface());
            if(overlay==null) toast(previewOnly?"Tela compartilhada com o Agro. Volte ao IJA Drones para parar.":
                    "Tela compartilhada. As caixas estão indisponíveis no controle e no vídeo H.264.");
        } catch(RuntimeException | OutOfMemoryError error) {
            stopStreaming("Não foi possível iniciar a transmissão.");
        }
    }

    // Permission to draw on top of Pilot 2 only affects visible annotations.
    // Screen sharing still requires the session grant checked above.
    private void startVideo(Surface source) {
        video=new VideoSession(worker,mirror,source,stream,width,height,grant.prefer60,
                previewOnly?null:new VideoMirror.Samples(modelWidth,modelHeight) {
                    public boolean requested() {return !stopped && cameraRequested && wantsImage;}
                    public void accept(ByteBuffer image) {
                        if(requested()) analyze(image,modelWidth*4,4,true);
                    }
                });
    }

    private void checkPower() {
        AgroLive active=stream;
        if(active==null || stopped) return;
        try {
            PowerManager power=(PowerManager)getSystemService(POWER_SERVICE);
            int thermal=Build.VERSION.SDK_INT>=29?power.getCurrentThermalStatus():0;
            active.limit(power.isPowerSaveMode() || thermal>=PowerManager.THERMAL_STATUS_MODERATE,
                    thermal>=PowerManager.THERMAL_STATUS_SEVERE);
        } catch(RuntimeException ignored) { /* Some controller firmwares omit the thermal service. */ }
        main.postDelayed(powerCheck,5000);
    }

    private void streamState(String label) {
        if(stopped || stream==null) return;
        if(AgroLive.ENDED.equals(label)) {
            stopStreaming("Vínculo removido. Transmissão encerrada.");
            return;
        }
        streamStatus=label;
        if(overlay!=null) overlay.streaming(label);
        updateNotice(previewOnly?"Transmissão de tela sem IA":Detector.TITLES[mode]+" · Transmissão de tela");
    }

    private void stopStreaming(String message) {
        grant=null;
        AgroLive active=stream;
        stream=null;
        if(active!=null) {
            streamSummary=active.diagnostic();
            active.close();
        }
        streamStatus=null;
        previewMarks=null;
        main.removeCallbacks(powerCheck);
        cancelPendingMarks();
        if(stopped) return;
        if(previewOnly) {end(message);return;}
        if(overlay!=null) overlay.streaming(null);
        worker.post(()->{
            releaseVideo();
            preview.release();
        });
        updateNotice(message);
        toast(message);
    }

    private void releaseVideo() {
        if(video!=null) video.close();
        video=null;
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

    // People annotations are removed from the detector copy instead of blinking on screen.
    private void sample() {
        if(stopped || !cameraRequested) return;
        cancelPendingMarks();
        if(overlay!=null && peopleMarks==null) overlay.show(null,null,null);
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
            if(!cameraRequested) return;
            if(!wantsImage) {
                offerPreview(image);
                return;
            }
            Image.Plane plane=image.getPlanes()[0];
            analyze(plane.getBuffer(),plane.getRowStride(),plane.getPixelStride(),false);
        } catch(RuntimeException | LinkageError | OutOfMemoryError e) {fail(e);}
    }

    private void analyze(ByteBuffer buffer,int pitch,int step,boolean modelSized) {
        long captured=SystemClock.elapsedRealtime();
        // Reserve the next upload slot for this exact frame, with a bounded
        // wait so a slow model cannot stall the pilot's shared screen.
        if(stream!=null) reserveUntil=captured+reserveMs;
        if(frame==null) frame=Bitmap.createBitmap(modelWidth,modelHeight,Bitmap.Config.ARGB_8888);
        if(!modelSized && capture==null) capture=width==modelWidth && height==modelHeight?frame:
                Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        Bitmap source=modelSized?frame:capture;
        int w=source.getWidth(),h=source.getHeight();
        if((stream==null && mode!=Detector.FACES && !(mode==Detector.PEOPLE && aerial)) ||
                !copyPackedRgba(buffer,pitch,step,source)) {
            if(pixels==null || pixels.length<w*h) pixels=new int[w*h];
            readRgba(buffer,pitch,step,w,h,pixels);
            source.setPixels(pixels,0,w,0,0,w,h);
        }
        if(frame!=source && faceSearch==null) ScreenPreview.scale(source,w,frame);
        boolean changed=peopleMarks!=null && peopleMarks.prepare(frame);
        // Leave the request pending if a GPU read fails and the ImageReader takes over.
        wantsImage=false;
        main.post(()->{
            if(stopped || !cameraRequested) return;
            main.removeCallbacks(noFrame);
            try {
                capturedAt=captured;
                if(changed) peopleMarks.clear();
                previewSource=peopleMarks==null?source:frame;
                if(faceSearch!=null) {
                    if(overlay!=null) overlay.excludeHistory(source,displayWidth,displayHeight);
                    if(frame!=source) ScreenPreview.scale(source,w,frame);
                    client.compare(frames+1,(int)captured,frame,false,faceSearch);
                }
                else if(autoPeople) client.submitAuto(frames+1,0,frame,false,false,fast);
                else client.submit(frames+1,0,mode,frame,false,false,fast,aerial,vertical);
            } catch(RuntimeException | OutOfMemoryError e) {fail(e);}
        });
    }

    // Between inferences, use fresh screen frames at the network cadence. No extra detector calls.
    private void offerPreview(Image image) {
        AgroLive active=stream;
        if(active==null) return;
        long now=SystemClock.elapsedRealtime();
        if(now<reserveUntil || !active.ready()) return;
        try {
            Image.Plane plane=image.getPlanes()[0];
            Bitmap copy=preview.copy(width,height,plane.getBuffer(),plane.getRowStride(),plane.getPixelStride(),active.edge());
            if(copy==null) return;
            if(stopped || !cameraRequested || active!=stream) copy.recycle();
            else if(active.offer(copy,preview,now)) lastRaw=now;
        } catch(RuntimeException | OutOfMemoryError unavailable) {
            main.post(()->{if(active==stream) stopStreaming("Transmissão interrompida. Falha na prévia.");});
        }
    }

    private void cancelPendingMarks() {
        if(pendingMarks!=null) main.removeCallbacks(pendingMarks);
        pendingMarks=null;
        reserveUntil=0;
    }

    // Only the model's own input can be annotated. It is valid until sample()
    // starts the next capture. Do not rewind the stream after sending a newer image.
    private void offerAnalysis(FrameAnalyzer.Result result) {
        AgroLive active=stream;
        if(active==null || !cameraRequested || frame==null) return;
        long now=SystemClock.elapsedRealtime();
        long age=now-capturedAt;
        reserveMs=(int)Math.min(125,Math.max(75,age+20));
        if(capturedAt<=lastRaw || age>450) {reserveUntil=0;return;}
        long delay=active.waitMs();
        if(delay>0 && delay<=125 && age+delay<=450) {
            reserveUntil=now+delay+15;
            pendingMarks=()->{
                pendingMarks=null;
                sendAnalysis(active,result);
            };
            main.postDelayed(pendingMarks,delay);
        } else if(delay==0) sendAnalysis(active,result);
        else reserveUntil=0;
    }

    private void sendAnalysis(AgroLive active,FrameAnalyzer.Result result) {
        long started=SystemClock.elapsedRealtime();
        try {
            if(active!=stream || !cameraRequested || capturedAt<=lastRaw || started-capturedAt>450
                    || !active.ready()) return;
            if(previewMarks==null) previewMarks=new ScanView(this,true,1f);
            Bitmap copy=preview.marked(previewSource,result,previewMarks,active.edge());
            active.offer(copy,preview,started);
        } catch(RuntimeException | OutOfMemoryError unavailable) {
            stopStreaming("Transmissão interrompida. Falha na prévia.");
        } finally {reserveUntil=0;}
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
        if(faceSearch!=null) {
            result=faceSearch.observe(result,capturedAt);
            reports.face(this,frame,result,capturedAt);
        }
        offerAnalysis(result);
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
            if(plateSearch!=null) label=(plateSearch.awaitingSecond(SystemClock.elapsedRealtime())?"Conferindo placa":"Buscando placa")+" · "+label;
            carCount=label;
            if(vehicles==null) vehicles=new VehicleClient(this,s->{
                if(stopped || !cameraRequested) return;
                VehicleClient.Reading reading=vehicles.latest();
                if(overlay!=null) overlay.reading(reading);
                if(reading!=null && reading.target) {
                    plateAlerts++;
                    if(sound) alert.beep();
                    if(overlay==null) toast("Placa compatível · Confira a leitura");
                    updateNotice("Placa compatível · Confira a leitura");
                } else updateNotice(s.isEmpty()?carCount:"Recorte · "+s+" · "+carCount);
            },plateSearch,reports);
            if(overlay!=null) overlay.show(null,result,label);
            vehicles.offer(frame,result,"Ao vivo");
            if(vehicles.latest()!=null) label=vehicles.latest().target?"Placa compatível · Confira a leitura":
                    "Recorte · "+vehicles.latest().title()+" · "+label;
        } else {
            if(mode==Detector.PEOPLE) {
                String profile=autoPeople && result.peopleProfile!=null?"Auto · "+result.peopleProfile:
                        vertical?"Vertical":aerial?"Aéreo":"Leve";
                label=profile+" · "+label;
            }
            if(overlay!=null) {
                String badge="IJA Drones  ·  "+label;
                if(peopleMarks!=null) peopleMarks.show(result,badge,capturedAt);
                else overlay.show(null,visibility>0?result:null,badge);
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
        String detail=stream==null?streamSummary:stream.diagnostic();
        String report=analysisSummary(reason);
        if(!previewOnly && client!=null && overlay==null)
            report+="\nSem caixas no controle · Confira a permissão de marcações em Ao vivo.";
        return detail==null?report:report+"\n"+detail;
    }
    private String analysisSummary(String reason) {
        if(previewOnly) return reason;
        if(frames==0) return reason+"  ·  Sem quadros analisados";
        if(valid==0) return "Tela escura. O sistema pode ter ocultado o vídeo da câmera.";
        if(plateSearch!=null) return reason+" · "+valid+" quadros · "+plateAlerts+
                (plateAlerts==1?" aviso de placa":" avisos de placa");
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
        stopStreaming(null);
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
            releaseVideo();
            if(peopleMarks!=null) peopleMarks.release();
            if(reader!=null) {
                try {reader.close();} catch(RuntimeException ignored) {}
            }
            preview.release();
            if(frame!=null && frame!=capture) frame.recycle();
            if(capture!=null) capture.recycle();
            thread.quitSafely();
        });
        stopForeground(true);
    }
    @Override public void onDestroy() {
        if(!stopped) lastReport=summary("Análise encerrada");
        stopCapture();unregisterReceiver(sleep);super.onDestroy();
    }
}
