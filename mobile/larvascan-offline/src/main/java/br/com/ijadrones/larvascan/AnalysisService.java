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
    private Messenger receiver;

    @Override public void onCreate() {
        super.onCreate();
        thread.start();
        worker=new Handler(thread.getLooper(),this::infer);
        receiver=new Messenger(worker);
    }
    @Override public IBinder onBind(Intent intent) {return receiver.getBinder();}

    private boolean infer(Message request) {
        if(request.replyTo==null) return true;
        Message result=Message.obtain(null,1,request.arg1,request.arg2);
        Bitmap input=null;
        try {
            int stage=request.arg2;
            Bundle source=request.getData();
            if(request.what==2) input=ModelCheck.frame(getAssets(),stage);
            else input=source.getParcelable("bitmap");
            if(input==null) throw new IllegalArgumentException("Imagem indisponível");
            if(analyzer==null) analyzer=new FrameAnalyzer(getAssets());
            boolean primary=!(this instanceof BackupService) && !Detector.directOnnx(stage);
            result.setData(encode(primary ?
                analyzer.system(input,stage,source.getInt("at"),source.getInt("generation"),
                    request.what==2 || source.getBoolean("detail"),source.getBoolean("recorded"),source.getBoolean("fast",true)) :
                analyzer.analyze(input,stage)));
        } catch(Exception | LinkageError | OutOfMemoryError error) {
            result.getData().putString("error",FrameAnalyzer.explain(error));
        } finally {
            if(input!=null) input.recycle();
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
        if(raw==null || raw.length%6!=0 || raw.length>24*6) throw new IllegalArgumentException();
        for(int i=0;i<raw.length;i+=6) {
            int k=(int)raw[i];
            if(k<0 || k>=Detector.LABELS.length) throw new IllegalArgumentException();
            boxes.add(new Detector.Box(k,raw[i+1],raw[i+2],raw[i+3],raw[i+4],raw[i+5]));
        }
        return new FrameAnalyzer.Result(boxes,data.getLong("ms"),data.getBoolean("dark"),stage);
    }
    @Override public void onDestroy() {
        worker.removeCallbacksAndMessages(null);
        worker.post(()->{
            if(analyzer!=null) analyzer.close();
            thread.quitSafely();
        });
        super.onDestroy();
    }
}
