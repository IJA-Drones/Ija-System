package br.com.ijadrones.larvascan;

import android.app.Service;
import android.content.Intent;
import android.graphics.Bitmap;
import android.os.*;
import java.util.ArrayList;
import java.util.List;

/** Bound only while local detection is enabled. The player never loads ONNX native code. */
public class AnalysisService extends Service {
    static final int PHOTO=3;
    static final String REFERENCE="faceReference";
    static final String RETRY_FACE_BITMAP="retryFaceBitmap";
    private final HandlerThread thread=new HandlerThread("LarvaScan-inference",android.os.Process.THREAD_PRIORITY_BACKGROUND);
    private Handler worker;
    private FrameAnalyzer analyzer;
    private int lastGeneration;
    private int lastSample;
    private boolean lastRecorded;
    private Messenger receiver;
    // Only the inference thread reads or recycles this destination.
    private Bitmap sharedPreview;

    @Override public void onCreate() {
        super.onCreate();
        thread.start();
        worker=new Handler(thread.getLooper(),this::infer);
        receiver=new Messenger(worker);
    }
    @Override public IBinder onBind(Intent intent) {return receiver.getBinder();}

    private void releasePreview() {
        if(sharedPreview!=null) {sharedPreview.recycle();sharedPreview=null;}
    }

    @SuppressWarnings("deprecation")
    Bitmap readInput(Message request) throws Exception {
        Bundle data=request.getData();
        if(request.what==PHOTO) {
            releasePreview();
            if(request.arg2!=Detector.FACES) throw new IllegalArgumentException();
            try {return LocalPhoto.read(this,data.getParcelable("photo"));}
            catch(java.io.IOException e) {throw new FrameAnalyzer.PhotoError("Falha ao ler a foto. Escolha um arquivo local de até 16 MiB.");}
        }
        boolean comparison=request.arg2==Detector.FACES && data.containsKey(REFERENCE);
        if(request.what==1 && (request.arg2==Detector.PEOPLE || comparison) && VehicleClient.AerialPreview.highResolution()
                && data.containsKey(PeopleFrameBuffer.KEY)) {
            Bitmap frame=PeopleFrameBuffer.read(data,sharedPreview,comparison);
            if(frame!=sharedPreview) {
                releasePreview();
                sharedPreview=frame;
            }
            return frame;
        }
        releasePreview();
        return request.what==2?ModelCheck.frame(getAssets(),request.arg2):data.getParcelable("bitmap");
    }

    private boolean infer(Message request) {
        if(request.replyTo==null) return true;
        Message result=Message.obtain(null,1,request.arg1,request.arg2);
        Bitmap input=null;
        float[] reference=null;
        try {
            int stage=request.arg2;
            Bundle source=request.getData();
            if(stage==Detector.FACES) reference=source.getFloatArray(REFERENCE);
            input=readInput(request);
            if(input==null) throw new IllegalArgumentException("Imagem indisponível");
            if(analyzer==null) analyzer=new FrameAnalyzer(getAssets());
            boolean recorded=source.getBoolean("recorded");
            int generation=source.getInt("generation"),at=source.getInt("at");
            // Live tickets change every frame. Recorded ones change on seeks or source changes.
            if(recorded!=lastRecorded || (recorded && generation!=lastGeneration)
                    || (stage==Detector.FACES && (at-lastSample<=0 || at-lastSample>2000
                    || (!recorded && generation!=lastGeneration+1)))) analyzer.resetMotion();
            lastRecorded=recorded;
            lastGeneration=generation;
            lastSample=at;
            if(request.what==PHOTO) {
                result.getData().putFloatArray(REFERENCE,analyzer.preparePhoto(input));
            } else if(stage==Detector.FACES && source.containsKey(REFERENCE)) {
                result.setData(encode(analyzer.compare(input,reference)));
            } else if(stage==Detector.PEOPLE && request.what==1 && !(this instanceof BackupService)
                    && source.getBoolean("autoPeople")) {
                result.setData(encode(analyzer.autoPeople(input,recorded?at:SystemClock.elapsedRealtime())));
            } else {
                boolean primary=!(this instanceof BackupService) && !Detector.directOnnx(stage);
                result.setData(encode(primary ?
                    analyzer.system(input,stage,source.getInt("at"),generation,
                        request.what==2 || source.getBoolean("detail"),recorded,source.getBoolean("fast",true)) :
                    analyzer.analyze(input,stage,source.getBoolean("aerial",true),source.getBoolean("vertical"),
                        recorded?source.getInt("at"):SystemClock.elapsedRealtime())));
            }
        } catch(FrameAnalyzer.PhotoError invalid) {
            result.getData().putString("error",invalid.getMessage());
        } catch(Exception | LinkageError | OutOfMemoryError error) {
            if(input==null && reference!=null && request.getData().containsKey(PeopleFrameBuffer.KEY))
                result.getData().putBoolean(RETRY_FACE_BITMAP,true);
            result.getData().putString("error",FrameAnalyzer.explain(error));
        } finally {
            if(reference!=null) java.util.Arrays.fill(reference,0f);
            if(input!=null && input!=sharedPreview) input.recycle();
            else if(input!=null && reference!=null) input.eraseColor(0xff000000);
        }
        try {request.replyTo.send(result);} catch(RemoteException ignored) {}
        return true;
    }

    static Bundle encode(FrameAnalyzer.Result result) {
        Bundle reply=new Bundle();
        reply.putLong("ms",result.ms);reply.putBoolean("dark",result.dark);
        if(result.peopleProfile!=null) reply.putString("peopleProfile",result.peopleProfile);
        if(result.face!=FaceSearch.State.OFF) reply.putString("comparison",result.face.name());
        if(result.faceIndex>=0) reply.putInt("faceIndex",result.faceIndex);
        if(result.shift!=FaceMotion.Shift.NONE) {
            reply.putFloat("panX",result.shift.x);
            reply.putFloat("panY",result.shift.y);
        }
        float[] boxes=new float[result.boxes.size()*6];
        int i=0;
        for(Detector.Box b:result.boxes) {
            boxes[i++]=b.kind;boxes[i++]=b.score;boxes[i++]=b.left;
            boxes[i++]=b.top;boxes[i++]=b.right;boxes[i++]=b.bottom;
        }
        reply.putFloatArray("boxes",boxes);
        return reply;
    }
    static FrameAnalyzer.Result decode(Bundle data,int stage) {
        List<Detector.Box> boxes=new ArrayList<>();
        float[] raw=data.getFloatArray("boxes");
        int limit=stage==Detector.CARS?Aerial.LIMIT:stage==Detector.PEOPLE?Aerial.PEOPLE_LIMIT:24;
        if(raw==null || raw.length%6!=0 || raw.length>limit*6) throw new IllegalArgumentException();
        for(int i=0;i<raw.length;i+=6) {
            int k=(int)raw[i];
            if(k<0 || k>=Detector.LABELS.length || (stage==Detector.PEOPLE && k!=Detector.PERSON_BOX))
                throw new IllegalArgumentException();
            boxes.add(new Detector.Box(k,raw[i+1],raw[i+2],raw[i+3],raw[i+4],raw[i+5]));
        }
        FrameAnalyzer.Result result=new FrameAnalyzer.Result(boxes,data.getLong("ms"),data.getBoolean("dark"),stage,
                data.getString("peopleProfile"));
        boolean pan=data.containsKey("panX") || data.containsKey("panY");
        if(!data.containsKey("comparison")) {
            if(data.containsKey("faceIndex") || pan) throw new IllegalArgumentException();
            return result;
        }
        FaceSearch.State state=FaceSearch.State.valueOf(data.getString("comparison"));
        if(state==FaceSearch.State.REVIEW || state==FaceSearch.State.OFF) throw new IllegalArgumentException();
        if(pan && !state.candidate()) throw new IllegalArgumentException();
        FaceMotion.Shift shift=pan?new FaceMotion.Shift(data.getFloat("panX",Float.NaN),data.getFloat("panY",Float.NaN))
                :FaceMotion.Shift.NONE;
        return result.withFace(state,data.getInt("faceIndex",-1),shift);
    }
    @Override public void onDestroy() {
        worker.removeCallbacksAndMessages(null);
        worker.post(()->{
            releasePreview();
            if(analyzer!=null) analyzer.close();
            thread.quitSafely();
        });
        super.onDestroy();
    }
}
