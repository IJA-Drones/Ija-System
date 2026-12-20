package br.com.ijadrones.larvascan;

import android.app.Service;
import android.content.Intent;
import android.graphics.Bitmap;
import android.os.*;
import java.util.ArrayList;
import java.util.List;

/** Bound only while local detection is enabled. The player never loads ONNX native code. */
public class AnalysisService extends Service {
    private final HandlerThread thread=new HandlerThread("LarvaScan-inference",android.os.Process.THREAD_PRIORITY_BACKGROUND);
    private Handler worker;
    private FrameAnalyzer analyzer;
    private int lastGeneration;
    private boolean lastRecorded;
    private Messenger receiver;
    // Only the inference thread reads or recycles this destination.
    private Bitmap peoplePreview;

    @Override public void onCreate() {
        super.onCreate();
        thread.start();
        worker=new Handler(thread.getLooper(),this::infer);
        receiver=new Messenger(worker);
    }
    @Override public IBinder onBind(Intent intent) {return receiver.getBinder();}

    private void releasePreview() {
        if(peoplePreview!=null) {peoplePreview.recycle();peoplePreview=null;}
    }

    @SuppressWarnings("deprecation")
    Bitmap readInput(Message request) throws Exception {
        Bundle data=request.getData();
        if(request.what!=2 && request.arg2==Detector.PEOPLE && VehicleClient.AerialPreview.highResolution()
                && data.containsKey(PeopleFrameBuffer.KEY)) {
            Bitmap frame=PeopleFrameBuffer.read(data,peoplePreview);
            if(frame!=peoplePreview) {
                releasePreview();
                peoplePreview=frame;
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
        try {
            int stage=request.arg2;
            Bundle source=request.getData();
            input=readInput(request);
            if(input==null) throw new IllegalArgumentException("Imagem indisponível");
            if(analyzer==null) analyzer=new FrameAnalyzer(getAssets());
            boolean recorded=source.getBoolean("recorded");
            int generation=source.getInt("generation");
            // Live tickets advance on every sample. In a recording they change
            // on seeks and playback transitions, including short forward seeks.
            if(recorded!=lastRecorded || (recorded && generation!=lastGeneration))
                analyzer.resetMotion();
            lastRecorded=recorded;
            lastGeneration=generation;
            boolean primary=!(this instanceof BackupService) && !Detector.directOnnx(stage);
            result.setData(encode(primary ?
                analyzer.system(input,stage,source.getInt("at"),generation,
                    request.what==2 || source.getBoolean("detail"),recorded,source.getBoolean("fast",true)) :
                analyzer.analyze(input,stage,source.getBoolean("aerial",true),source.getBoolean("vertical"),
                    recorded?source.getInt("at"):SystemClock.elapsedRealtime())));
        } catch(Exception | LinkageError | OutOfMemoryError error) {
            result.getData().putString("error",FrameAnalyzer.explain(error));
        } finally {
            if(input!=null && input!=peoplePreview) input.recycle();
        }
        try {request.replyTo.send(result);} catch(RemoteException ignored) {}
        return true;
    }

    static Bundle encode(FrameAnalyzer.Result result) {
        Bundle reply=new Bundle();
        reply.putLong("ms",result.ms);reply.putBoolean("dark",result.dark);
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
        return new FrameAnalyzer.Result(boxes,data.getLong("ms"),data.getBoolean("dark"),stage);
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
