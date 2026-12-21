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
        final String peopleProfile;
        final FaceSearch.State face;
        // Index in this frame only, present exclusively for a candidate or a reviewed cue.
        final int faceIndex;
        final FaceMotion.Shift shift;
        Result(List<Detector.Box> list,long cost,boolean low,int mode) {
            this(list,cost,low,mode,null);
        }
        Result(List<Detector.Box> list,long cost,boolean low,int mode,String profile) {
            this(list,cost,low,mode,FaceSearch.State.OFF,-1,FaceMotion.Shift.NONE,profile);
        }
        private Result(List<Detector.Box> list,long cost,boolean low,int mode,FaceSearch.State state,int index,
                       FaceMotion.Shift shift,String profile) {
            if(profile!=null && (mode!=Detector.PEOPLE || !AutoPeople.valid(profile)))
                throw new IllegalArgumentException("Perfil de pessoas inválido");
            peopleProfile=profile;
            this.shift=shift;
            if(state!=FaceSearch.State.OFF) {
                if(mode!=Detector.FACES) throw new IllegalArgumentException("Modo incompatível");
                for(Detector.Box box:list) if(box.kind!=4) throw new IllegalArgumentException("Caixa inválida");
            }
            if(state.candidate() || state==FaceSearch.State.REVIEW) {
                if(low || list.size()>FaceSearch.MAX_FACES || index<0 || index>=list.size())
                    throw new IllegalArgumentException("Rosto inválido");
            } else if(index!=-1) throw new IllegalArgumentException("Índice inesperado");
            face=state;
            faceIndex=index;
            // Stable order within this frame for drawing, crop selection and review.
            // An index describes a position, never an identity across frames.
            if(Detector.nano(mode) && list.size()>1) {
                list=new ArrayList<>(list);
                Collections.sort(list,(a,b)->Float.compare(a.left+a.right,b.left+b.right));
            }
            boxes=list;ms=cost;dark=low;stage=mode;
        }
        Result withFace(FaceSearch.State state) {
            return withFace(state,-1);
        }
        Result withFace(FaceSearch.State state,int index) {
            return withFace(state,index,FaceMotion.Shift.NONE);
        }
        Result withFace(FaceSearch.State state,int index,FaceMotion.Shift shift) {
            return new Result(boxes,ms,dark,stage,state,index,shift,null);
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
            if (face!=FaceSearch.State.OFF) return face.text;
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
    private AutoPeople selector;
    private Detector engine;
    private FaceVerifier verifier;
    private FaceMotion motion;
    private IjaEngine system;
    private float larvaThreshold;
    private int[] sourcePixels=new int[0];

    FrameAnalyzer(AssetManager assets) { this.assets=assets; }
    void resetMotion() {
        if(selector!=null) selector.reset();
        if(vertical!=null) vertical.reset();
        if(motion!=null) motion.reset();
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
        releaseVerifier();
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
        if(selector!=null) selector.reset();
        releaseVerifier();
        aerial=aerial && Detector.nano(stage);
        straightDown=straightDown && aerial && stage==Detector.PEOPLE;
        Result full=analyzeRegion(frame,stage,false,aerial,straightDown,frameTimeMs,false);
        if(stage!=Detector.CARS || full.dark || !full.boxes.isEmpty() || frame.getWidth()>=frame.getHeight()) return full;
        // On upright phone recordings, a second, central crop can recover a small cargo body.
        int h=frame.getHeight(),top=h/4,region=h/2;
        Bitmap center=Bitmap.createBitmap(frame,0,top,frame.getWidth(),region);
        try {
            Result second=analyzeRegion(center,stage,true,aerial,false,frameTimeMs,false);
            List<Detector.Box> boxes=new ArrayList<>();
            for(Detector.Box b:second.boxes)
                boxes.add(new Detector.Box(b.kind,b.score,b.left,(top+b.top*region)/h,b.right,(top+b.bottom*region)/h));
            return new Result(boxes,full.ms+second.ms,false,stage);
        } finally {center.recycle();}
    }

    Result autoPeople(Bitmap frame,long timeMs) throws Exception {
        releaseVerifier();
        long start=SystemClock.elapsedRealtime();
        if(selector==null) selector=new AutoPeople();
        AutoPeople.Profile profile=selector.choose(frame,timeMs);
        // analyzeRegion releases the previous session before opening a different
        // model. Never run a second detector on the same sample.
        Result result=analyzeRegion(frame,Detector.PEOPLE,false,profile!=AutoPeople.Profile.LIGHT,
                profile==AutoPeople.Profile.VERTICAL,timeMs,false);
        selector.observe(result,frame.getWidth(),frame.getHeight());
        return new Result(result.boxes,SystemClock.elapsedRealtime()-start,result.dark,Detector.PEOPLE,profile.label);
    }
    static final class PhotoError extends Exception {
        PhotoError(String message) {super(message);}
    }
    private void releaseVerifier() {
        if(motion!=null) {motion.reset();motion=null;}
        if(verifier!=null) {verifier.close();verifier=null;}
    }
    private FaceVerifier verifier() throws Exception {
        if(verifier==null) verifier=new FaceVerifier(readAsset("sface.onnx"));
        return verifier;
    }
    float[] preparePhoto(Bitmap image) throws Exception {
        resetMotion();
        try {
            Result result=analyzeRegion(image,Detector.FACES,false,false,false,0,true);
            if(result.dark) throw new PhotoError("Foto muito escura. Escolha outra com o rosto bem iluminado.");
            if(result.boxes.isEmpty()) throw new PhotoError("Nenhum rosto visível. Use uma foto frontal e iluminada.");
            if(result.boxes.size()!=1) throw new PhotoError("Escolha uma foto com apenas um rosto.");
            Detector.Box face=result.boxes.get(0);
            PhotoQuality.checkPose(face,image.getWidth(),image.getHeight());
            Matrix transform=FaceVerifier.alignment(face,image.getWidth(),image.getHeight(),true);
            if(transform==null) throw new PhotoError("Escolha uma foto mais próxima, nítida e de frente.");
            float[] original=verifier().reference(image,transform);
            try {return scaleReference(image,face,original);}
            finally {Arrays.fill(original,0f);}
        } finally {
            if(scaled!=null) scaled.eraseColor(Color.BLACK);
            Arrays.fill(pixels,0);
            if(engine!=null) engine.takePossiblePeer();
        }
    }

    // Enrollment only. Keep at most two consistent views in one normalized reference.
    private float[] scaleReference(Bitmap image,Detector.Box face,float[] original) throws Exception {
        final int width=960,height=540;
        int w=image.getWidth(),h=image.getHeight();
        float[] sum=new float[original.length];
        Bitmap view=Bitmap.createBitmap(width,height,Bitmap.Config.RGB_565);
        boolean complete=false;
        try {
            Canvas target=new Canvas(view);
            for(int i=0;i<sum.length;i++) sum[i]=.65f*original[i];
            int accepted=0;
            for(int side:new int[]{64,80,56}) {
                // Try one alternate scale only when the first two disagree.
                if(side==56 && accepted!=1) break;
                float factor=side/FaceVerifier.size(face,w,h);
                float left=width*.5f-(face.left+face.right)*.5f*w*factor;
                float top=height*.5f-(face.top+face.bottom)*.5f*h*factor;
                view.eraseColor(Color.GRAY);
                target.drawBitmap(image,null,new RectF(left,top,left+w*factor,top+h*factor),scale);
                Result trial=analyzeRegion(view,Detector.FACES,false,false,false,0,true);
                if(trial.boxes.size()!=1) continue;
                Detector.Box box=trial.boxes.get(0);
                // The detected center must still fall within 30% of the expected face size.
                if(Math.abs((box.left+box.right-1)*width)>side*.6f ||
                        Math.abs((box.top+box.bottom-1)*height)>side*.6f) continue;
                Matrix transform=FaceVerifier.alignment(box,width,height,false);
                if(transform==null) continue;
                float[] probe=verifier().describe(view,transform);
                try {
                    if(FaceVerifier.consistent(original,probe)) {
                        accepted++;
                        for(int i=0;i<sum.length;i++) sum[i]+=probe[i];
                    }
                } finally {Arrays.fill(probe,0f);}
            }
            FaceVerifier.normalize(sum);
            complete=true;
            return sum;
        } finally {
            if(!complete) Arrays.fill(sum,0f);
            view.recycle();
        }
    }

    private Result noMatch(Result detected,long start,FaceSearch.State state) {
        resetMotion();
        return new Result(detected.boxes,SystemClock.elapsedRealtime()-start,false,Detector.FACES,
                state,-1,FaceMotion.Shift.NONE,null);
    }

    Result compare(Bitmap frame,float[] target) throws Exception {
        if(!FaceVerifier.valid(target)) throw new IllegalArgumentException("Referência inválida");
        long start=SystemClock.elapsedRealtime();
        Result result=analyzeRegion(frame,Detector.FACES,false,false,false,0,true,true);
        Detector.Box weak=engine.takePossiblePeer();
        int count=result.boxes.size();
        int width=frame.getWidth(),height=frame.getHeight();
        if(count==0 || count>FaceSearch.MAX_FACES) {
            resetMotion();
            return result.withFace(count==0?FaceSearch.State.EMPTY:FaceSearch.State.GROUP);
        }
        if(count>1) {
            for(Detector.Box box:result.boxes) {
                if(!FaceVerifier.canCheckPeer(box,width,height) && FaceVerifier.groupExclusion(box,width,height)==null) {
                    return noMatch(result,start,FaceSearch.State.UNCLEAR);
                }
            }
        }
        FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
        int skipped=0;
        boolean isolated=false;
        for(int i=0;i<count;i++) {
            Detector.Box box=result.boxes.get(i);
            float size=FaceVerifier.searchSize(box,width,height,count==1);
            Matrix transform=FaceVerifier.searchAlignment(box,width,height,size);
            if(transform==null && count==1) transform=FaceVerifier.singleAlignment(box,width,height);
            if(transform==null && count==1) {
                transform=FaceVerifier.isolatedAlignment(box,width,height);
                if(transform!=null) {
                    size=FaceVerifier.DISTANT_SIZE;
                    isolated=true;
                }
            }
            if(transform==null) {skipped|=1<<i;continue;}
            verifier().consider(frame,transform,target,ranking,i,size);
            // Neither of the two highest scores can decrease.
            if(ranking.ambiguousPair()) break;
        }
        // In a group, rescue a single borderline crop only when every regular
        // face is clearly different. All remaining boxes must also be ruled out.
        boolean recovered=false;
        if(skipped!=0 && ranking.allDissimilar()) {
            int viable=-1;
            Matrix rescue=null;
            for(int bits=skipped;bits!=0;bits&=bits-1) {
                int i=Integer.numberOfTrailingZeros(bits);
                Detector.Box box=result.boxes.get(i);
                Matrix transform=FaceVerifier.groupAlignment(box,width,height);
                if(transform==null) continue;
                if(viable>=0) {viable=-1;break;}
                viable=i;
                rescue=transform;
            }
            if(viable>=0) {
                float size=FaceVerifier.searchSize(result.boxes.get(viable),width,height,true);
                verifier().consider(frame,rescue,target,ranking,viable,size);
                skipped&=~(1<<viable);
                recovered=true;
            }
        }
        // Only try a well aligned fallback if none of the normal candidates
        // could be a rival. Mark it distant regardless of size so it needs
        // three observations. Each processed bit is removed from the veto pass.
        boolean strongGroup=false;
        if(count>=2 && skipped!=0 && ranking.canTryGroup()) {
            for(int bits=skipped;bits!=0;bits&=bits-1) {
                int i=Integer.numberOfTrailingZeros(bits);
                Detector.Box box=result.boxes.get(i);
                Matrix transform=FaceVerifier.groupProbe(box,width,height);
                if(transform==null) continue;
                verifier().consider(frame,transform,target,ranking,i,FaceVerifier.DISTANT_SIZE);
                skipped&=~(1<<i);
                if(ranking.ambiguousPair()) break;
            }
            if(ranking.state().candidate()) {
                if(!ranking.decisive()) {
                    return noMatch(result,start,FaceSearch.State.UNCLEAR);
                }
                strongGroup=true;
            }
        }
        // Only evaluate a marginal crop to rule out ambiguity. At most one
        // descriptor is computed per detected face, with no gallery or tracking.
        if((skipped!=0 && ranking.state()==FaceSearch.State.DIFFERENT) || (isolated && !ranking.strongMatch())) {
            return noMatch(result,start,FaceSearch.State.UNCLEAR);
        }
        boolean uncertainPeer=false;
        for(int i=0;skipped!=0 && i<count && ranking.state().candidate();i++) {
            if((skipped & (1<<i))==0) continue;
            Detector.Box box=result.boxes.get(i);
            Matrix transform=FaceVerifier.exclusionAlignment(box,width,height);
            boolean borderline=transform==null;
            if(borderline) transform=FaceVerifier.detailedExclusion(box,width,height);
            boolean precise=borderline && transform!=null;
            if(transform==null) {
                // If another full-size face is poorly resolved, require both
                // stronger evidence now and a third consecutive observation.
                boolean peer=FaceVerifier.size(box,width,height)>=FaceVerifier.DISTANT_SIZE;
                if(!peer || ranking.strongMatch()) transform=FaceVerifier.borderlineAlignment(box,width,height);
                uncertainPeer|=peer;
            }
            if(borderline && ranking.decisive()) {
                if(transform==null) {
                    transform=FaceVerifier.groupExclusion(box,width,height);
                    uncertainPeer=true;
                }
                if(transform!=null && FaceVerifier.size(box,width,height)>=24) precise=true;
            }
            float[] observed=transform==null?null:verifier().describe(frame,transform);
            try {ranking.exclude(target,observed,borderline || recovered || strongGroup,precise && !recovered);}
            finally {if(observed!=null) Arrays.fill(observed,0f);}
        }
        // A lower-confidence proposal can only veto, and only if one of
        // the four descriptor slots remains. Never draw or save this crop.
        if(weak!=null && ranking.state().candidate()) {
            Matrix transform=FaceVerifier.weakAlignment(weak,width,height,count);
            if(transform!=null) {
                float[] peer=verifier().describe(frame,transform);
                try {
                    // Keep the original guard for a single detection accompanied
                    // only by a small sub-threshold proposal.
                    boolean smallSoloPeer=count==1 && FaceVerifier.size(weak,width,height)<FaceVerifier.REGULAR_SIZE;
                    if(ranking.conflictsWithPeer(target,peer,weak.score,smallSoloPeer)) {
                        if(count<2 || !ranking.clearAgainst(target,peer) || !Faces.lowTexture(pixels,weak,width,height))
                            return noMatch(result,start,FaceSearch.State.AMBIGUOUS);
                        // A possible background artifact still requires a third reading.
                        uncertainPeer=true;
                    }
                } finally {Arrays.fill(peer,0f);}
            }
        }
        FaceSearch.State state=ranking.state();
        if((strongGroup || uncertainPeer) && state==FaceSearch.State.CANDIDATE) state=FaceSearch.State.CAUTIOUS;
        FaceMotion.Shift shift=FaceMotion.Shift.NONE;
        if(state.candidate()) {
            if(motion==null) motion=new FaceMotion();
            // Match in the unpadded detector area, not the larger source used for the crop.
            double scale=Detector.SIZE/(double)Math.max(frame.getWidth(),frame.getHeight());
            shift=motion.update(pixels,(int)(frame.getWidth()*scale),(int)(frame.getHeight()*scale),result.boxes);
        } else resetMotion();
        return new Result(result.boxes,SystemClock.elapsedRealtime()-start,false,Detector.FACES,
                state,ranking.candidate(),shift,null);
    }
    private Result analyzeRegion(Bitmap frame,int stage,boolean central,boolean aerial,
                                 boolean straightDown,long frameTimeMs,boolean landmarks) throws Exception {
        return analyzeRegion(frame,stage,central,aerial,straightDown,frameTimeMs,landmarks,false);
    }
    private Result analyzeRegion(Bitmap frame,int stage,boolean central,boolean aerial,
                                 boolean straightDown,long frameTimeMs,boolean landmarks,boolean comparison) throws Exception {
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
        if(stage==Detector.FACES && w==width && h==sh) {
            frame.getPixels(pixels,0,width,0,0,w,h);
            Arrays.fill(pixels,h*width,width*height,Color.BLACK);
        } else if(aerial && w==width && h==sh && frame.getConfig()==Bitmap.Config.RGB_565) {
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
            // The live RGB565 preview is opaque. Only read back the rows used
            // by YuNet, then clear any padding left over from a taller image.
            boolean faceRows=stage==Detector.FACES && sw==width && frame.getConfig()==Bitmap.Config.RGB_565;
            if(!faceRows) canvas.drawColor(!aerial && Detector.directOnnx(stage)?0xff000000:0xff727272);
            canvas.drawBitmap(frame,null,new Rect(x0,y0,x0+sw,y0+sh),scale);
            scaled.getPixels(pixels,0,width,0,0,width,faceRows?sh:height);
            if(faceRows) Arrays.fill(pixels,sh*width,width*height,Color.BLACK);
        }
        boolean dark=true;
        outer: for(int y=sh/5;y<4*sh/5;y+=6) {
            for(int x=sw/5;x<4*sw/5;x+=6) {
                int c=pixels[(y+y0)*width+x+x0];
                if(((c>>16)&255)>24 || ((c>>8)&255)>24 || (c&255)>24) {dark=false;break outer;}
            }
        }
        if(vertical!=null) vertical.begin(pixels,sw,sh,frameTimeMs,dark);
        // In a 16:9 live comparison the last 280 rows are padding. Retain 120 below the image.
        boolean shortPreview=comparison && sw==Detector.SIZE && sh<=360;
        List<Detector.Box> boxes=dark ? Collections.emptyList():engine.run(pixels,w,h,central,vertical,landmarks,shortPreview);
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
        if(selector!=null) {selector.close();selector=null;}
        releaseVerifier();
        if(engine!=null) engine.close();
        if(system!=null) {system.close();system=null;}
        engine=null;vertical=null; mode=-1;
        if(scaled!=null) {scaled.recycle();scaled=null;canvas=null;}
    }
}
