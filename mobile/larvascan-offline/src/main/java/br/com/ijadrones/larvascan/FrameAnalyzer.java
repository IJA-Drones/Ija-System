package br.com.ijadrones.larvascan;

import android.content.res.AssetManager;
import android.graphics.*;
import android.os.SystemClock;
import java.io.*;
import java.util.*;

final class FrameAnalyzer implements Closeable {
    static final class Result {
        final List<Detector.Box> boxes;
        final long ms;
        final boolean dark;
        final int stage;
        Result(List<Detector.Box> list,long cost,boolean low,int mode) {
            // Stable order within this frame for drawing, crop selection and review.
            // An index describes a position, never an identity across frames.
            if(Detector.nano(mode) && list.size()>1) {
                list=new ArrayList<>(list);
                Collections.sort(list,(a,b)->Float.compare(a.left+a.right,b.left+b.right));
            }
            boxes=list;ms=cost;dark=low;stage=mode;
        }
        Result filtered(int filter) {
            if(stage!=Detector.WATER || filter==Detector.BOTH) return this;
            List<Detector.Box> visible=new ArrayList<>();
            int desired=filter==Detector.WATER_ONLY?0:1;
            for(Detector.Box box:boxes) if(box.kind==desired) visible.add(box);
            return new Result(visible,ms,dark,stage);
        }
        String label() {
            if (dark) return "Imagem escura ou bloqueada";
            if (stage==Detector.FACES) return (boxes.size()==1?"1 rosto":boxes.size()+" rostos")+"   ·   "+ms+" ms";
            if (stage==Detector.CARS) return (boxes.isEmpty()?"Nenhum carro detectado":
                    boxes.size()==1?"1 carro":boxes.size()+" carros")+"   ·   "+ms+" ms";
            if (stage==Detector.PEOPLE) return (boxes.isEmpty()?"Sem marcações":
                    boxes.size()==1?"1 possível pessoa":boxes.size()+" possíveis pessoas")+"   ·   "+ms+" ms";
            if(stage==Detector.WATER && !boxes.isEmpty()) {
                int water=0,containers=0;
                for(Detector.Box box:boxes) {if(box.kind==0) water++;else if(box.kind==1) containers++;}
                String a=water==0?"":"Água visível "+water;
                String b=containers==0?"":"Recipientes? "+containers;
                return a+(water>0 && containers>0?"   ·   ":"")+b+"   ·   "+ms+" ms";
            }
            if(stage==Detector.LARVAE && !boxes.isEmpty())
            {
                int n=0;
                for(Detector.Box box:boxes) if(box.kind==2) n++;
                return (n==0?"Só água ou recipiente":n==1?"1 possível larva":n+" possíveis larvas")+"   ·   "+ms+" ms";
            }
            return (boxes.isEmpty()?"Sem marcações":boxes.size()==1?"1 marcação":boxes.size()+" marcações")
                    +"   ·   "+ms+" ms";
        }
    }
    private final Paint scale=new Paint(Paint.FILTER_BITMAP_FLAG);
    private Bitmap scaled;
    private Canvas canvas;
    private int[] pixels=new int[0];
    private final AssetManager assets;
    private int mode=-1;
    private boolean usingAerial;
    private VerticalPeople vertical;
    private Detector engine;
    private IjaEngine system;
    private float larvaThreshold;
    private int[] sourcePixels=new int[0];

    FrameAnalyzer(AssetManager assets) { this.assets=assets; }
    void resetMotion() {
        if(vertical!=null) vertical.reset();
    }
    private byte[] asset(String name) throws IOException {
        return readAsset("larvas.onnx".equals(name)?"larvas-cv.onnx":name);
    }
    private byte[] readAsset(String path) throws IOException {
        try(InputStream stream=assets.open(path)) {
            byte[] bytes=new byte[stream.available()];
            new DataInputStream(stream).readFully(bytes);
            return bytes;
        }
    }

    Result system(Bitmap frame,int stage,int at,int gen,boolean detail,boolean recorded,boolean fast) throws Exception {
        long start=SystemClock.elapsedRealtime();
        if(system==null) {
            if(engine!=null) {engine.close();engine=null;vertical=null;mode=-1;}
            System.loadLibrary("c++_shared");
            System.loadLibrary("opencv_java4");
            Properties config=new Properties();
            try(InputStream file=assets.open("modelos.properties")) {config.load(file);}
            larvaThreshold=Float.parseFloat(config.getProperty("limiarLarvas"));
            system=new IjaEngine(this::asset);
        }
        int w=frame.getWidth(),h=frame.getHeight();
        if(sourcePixels.length!=w*h) sourcePixels=new int[w*h];
        frame.getPixels(sourcePixels,0,w,0,0,w,h);
        int max=0;
        for(int i=0;i<sourcePixels.length;i+=17) {
            int c=sourcePixels[i];
            max=Math.max(max,Math.max(c&255,Math.max((c>>8)&255,(c>>16)&255)));
            if(max>24) break;
        }
        List<Detector.Box> boxes=fast?system.fast(sourcePixels,w,h,stage,larvaThreshold,
                recorded?gen:0,recorded?at:(int)(start&0x7fffffff))
                :system.analyze(sourcePixels,w,h,stage,at,gen,detail,recorded);
        return new Result(max>24?boxes:Collections.emptyList(),SystemClock.elapsedRealtime()-start,max<=24,stage);
    }

    Result analyze(Bitmap frame,int stage) throws Exception {
        return analyze(frame,stage,Detector.nano(stage));
    }
    Result analyze(Bitmap frame,int stage,boolean aerial) throws Exception {
        return analyze(frame,stage,aerial,false,0);
    }
    Result analyze(Bitmap frame,int stage,boolean aerial,boolean straightDown,long frameTimeMs) throws Exception {
        aerial=aerial && Detector.nano(stage);
        straightDown=straightDown && aerial && stage==Detector.PEOPLE;
        Result full=analyzeRegion(frame,stage,false,aerial,straightDown,frameTimeMs);
        if(stage!=Detector.CARS || full.dark || !full.boxes.isEmpty() || frame.getWidth()>=frame.getHeight()) return full;
        // On upright phone recordings, a second, central crop can recover a small cargo body.
        int h=frame.getHeight(),top=h/4,region=h/2;
        Bitmap center=Bitmap.createBitmap(frame,0,top,frame.getWidth(),region);
        try {
            Result second=analyzeRegion(center,stage,true,aerial,false,frameTimeMs);
            List<Detector.Box> boxes=new ArrayList<>();
            for(Detector.Box b:second.boxes)
                boxes.add(new Detector.Box(b.kind,b.score,b.left,(top+b.top*region)/h,b.right,(top+b.bottom*region)/h));
            return new Result(boxes,full.ms+second.ms,false,stage);
        } finally {center.recycle();}
    }
    private Result analyzeRegion(Bitmap frame,int stage,boolean central,boolean aerial,
                                 boolean straightDown,long frameTimeMs) throws Exception {
        if(system!=null) {system.close();system=null;sourcePixels=new int[0];}
        if(mode!=stage || aerial!=usingAerial || straightDown!=(vertical!=null)) {
            if(engine!=null) engine.close();
            mode=-1;
            engine=null;
            vertical=null;
            Properties config=new Properties();
            try(InputStream f=assets.open("modelos.properties")) {config.load(f);}
            String name=straightDown?"pessoas-vertical.onnx":
                    aerial?(stage==Detector.PEOPLE?"pessoas-aereo.onnx":"veiculos/aereo.onnx"):
                    Detector.FILES[stage]+".onnx";
            engine=new Detector(readAsset(name),stage,Float.parseFloat(config.getProperty("limiarLarvas")),aerial);
            if(straightDown) vertical=new VerticalPeople();
            mode=stage;usingAerial=aerial;
        }
        long start=SystemClock.elapsedRealtime();
        int w=frame.getWidth(), h=frame.getHeight();
        boolean centered=Detector.nano(stage);
        int edge=centered?People.SIZE:Detector.SIZE;
        int width=aerial?Aerial.WIDTH:edge,height=aerial?Aerial.HEIGHT:edge;
        double factor=aerial?Aerial.fit(w,h):edge/(double)Math.max(w,h);
        if(aerial && stage==Detector.PEOPLE) {
            width=AerialPeople.WIDTH;height=AerialPeople.HEIGHT;
            factor=AerialPeople.fit(w,h);
        }
        if(pixels.length!=width*height) pixels=new int[width*height];
        int sw=Math.max(1,aerial?(int)Math.round(w*factor):(int)(w*factor));
        int sh=Math.max(1,aerial?(int)Math.round(h*factor):(int)(h*factor));
        int x0=centered?(width-sw)/2:0,y0=centered?(height-sh)/2:0;
        if(aerial && w==width && h==sh && frame.getConfig()==Bitmap.Config.RGB_565) {
            // The usual landscape preview already fits. Only add the letterbox.
            Arrays.fill(pixels,0,y0*width,0xff727272);
            frame.getPixels(pixels,y0*width,width,0,0,w,h);
            Arrays.fill(pixels,(y0+h)*width,width*height,0xff727272);
        } else {
            if(scaled==null || scaled.getWidth()!=width || scaled.getHeight()!=height) {
                if(scaled!=null) scaled.recycle();
                scaled=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
                canvas=new Canvas(scaled);
            }
            canvas.drawColor(!aerial && Detector.directOnnx(stage)?0xff000000:0xff727272);
            canvas.drawBitmap(frame,null,new Rect(x0,y0,x0+sw,y0+sh),scale);
            scaled.getPixels(pixels,0,width,0,0,width,height);
        }
        boolean dark=true;
        outer: for(int y=sh/5;y<4*sh/5;y+=6) {
            for(int x=sw/5;x<4*sw/5;x+=6) {
                int c=pixels[(y+y0)*width+x+x0];
                if(((c>>16)&255)>24 || ((c>>8)&255)>24 || (c&255)>24) {dark=false;break outer;}
            }
        }
        if(vertical!=null) vertical.begin(pixels,sw,sh,frameTimeMs,dark);
        List<Detector.Box> boxes=dark ? Collections.emptyList():engine.run(pixels,w,h,central,vertical);
        if(vertical!=null && !dark) vertical.remember();
        return new Result(boxes,SystemClock.elapsedRealtime()-start,dark,stage);
    }

    static String explain(Throwable error) {
        if (error instanceof OutOfMemoryError) return "Memória insuficiente. Use um vídeo de 720p e feche outros apps.";
        if (error instanceof LinkageError) return "O Android não carregou o motor de IA. "+error.getClass().getSimpleName();
        if (error instanceof SecurityException) return "O sistema negou acesso. Selecione o arquivo ou autorize a captura novamente.";
        if (error instanceof ai.onnxruntime.OrtException) return "Falha no motor ONNX. Confira o modelo e reinicie o app.";
        return "Falha no teste ("+error.getClass().getSimpleName()+"). Reabra a filmagem.";
    }

    @Override public void close() {
        if(engine!=null) engine.close();
        if(system!=null) {system.close();system=null;}
        engine=null;vertical=null; mode=-1;
        if(scaled!=null) {scaled.recycle();scaled=null;canvas=null;}
    }
}
