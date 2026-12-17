package br.com.ijadrones.larvascan;

import app.cash.quickjs.QuickJs;
import org.opencv.core.*;
import org.opencv.dnn.Dnn;
import org.opencv.dnn.Net;
import org.opencv.imgproc.Imgproc;
import java.util.*;
import java.io.*;
import java.nio.charset.StandardCharsets;

/** Native canvas and ONNX adapter for the local analysis rules shared with IJA. */
public final class IjaEngine implements Closeable {
    public interface Files {byte[] read(String path) throws IOException;}
    public interface Bridge {
        double millis();
        void clear();
        void draw(double x,double y,double w,double h,int dx,int dy,int dw,int dh);
        String rgba(double x,double y,double w,double h,int dw,int dh);
        String infer(int stage);
    }
    private final Files files;
    private final Net[] nets=new Net[4];
    private QuickJs js;
    private final Local drawing=new Local();
    private final LarvaRefiner verifier=new LarvaRefiner();
    private final Mat source=new Mat();
    private final Mat image=new Mat(640,640,CvType.CV_8UC3);
    private final Mat scale=new Mat();
    private byte[] bgr=new byte[0];
    private float[] scores=new float[8400*7];
    private RuntimeException inferenceError;
    private final Scalar padding=Scalar.all(114);
    public IjaEngine(Files files) throws IOException {
        this.files=files;
        Core.setNumThreads(Math.min(2,Runtime.getRuntime().availableProcessors()));
    }
    private void ensureWorker() {
        if(js!=null) return;
        String program;
        try {program=new String(files.read("ija-worker.js"),StandardCharsets.UTF_8);}
        catch(IOException e) {throw new IllegalStateException(e);}
        js=QuickJs.create();
        try {
            js.set("bridge",Bridge.class,drawing);
            js.evaluate(program,"ija-worker.js");
        } catch(RuntimeException | Error e) {js.close();js=null;throw e;}
    }

    private Net model(int stage) {
        if(nets[stage]!=null) return nets[stage];
        try {
            byte[] bytes=files.read(Detector.FILES[stage]+".onnx");
            MatOfByte model=new MatOfByte(bytes);
            try {
                Net net=Dnn.readNetFromONNX(model);
                if(net.empty()) throw new IllegalStateException("Modelo vazio");
                net.setPreferableBackend(Dnn.DNN_BACKEND_OPENCV);
                net.setPreferableTarget(Dnn.DNN_TARGET_CPU);
                return nets[stage]=net;
            } finally {model.release();}
        } catch(IOException e) {throw new IllegalStateException(e);}
    }
    private void prepare(int[] argb,int w,int h,int stage) {
        if(w<1 || h<1 || w*h>argb.length || stage<0 || stage>3) throw new IllegalArgumentException();
        if(bgr.length!=w*h*3) bgr=new byte[w*h*3];
        for(int i=0,j=0;i<w*h;i++) {
            int p=argb[i];bgr[j++]=(byte)p;bgr[j++]=(byte)(p>>8);bgr[j++]=(byte)(p>>16);
        }
        source.create(h,w,CvType.CV_8UC3);
        source.put(0,0,bgr);
    }
    // A single pass using the selected weights. Avoid loading the JS worker and other networks.
    public List<Detector.Box> fast(int[] argb,int w,int h,int stage,float larvaThreshold) {
        return fast(argb,w,h,stage,larvaThreshold,0,-1);
    }
    public List<Detector.Box> fast(int[] argb,int w,int h,int stage,float larvaThreshold,int generation,int at) {
        prepare(argb,w,h,stage);
        double factor=Detector.SIZE/(double)Math.max(w,h);
        drawing.clear();
        drawing.draw(0,0,w,h,0,0,Math.max(1,(int)Math.round(w*factor)),
                     Math.max(1,(int)Math.round(h*factor)));
        boolean larvae=stage==Detector.LARVAE;
        if(larvae) verifier.prepare(source,image,(int)Math.round(h*factor),generation,at);
        else verifier.reset();
        int stride=forward(stage);
        List<Detector.Box> boxes=Detector.decode(java.nio.FloatBuffer.wrap(scores,0,8400*stride),
            stage,w,h,larvae?Math.max(.22f,larvaThreshold-.03f):larvaThreshold);
        return larvae?verifier.refine(boxes,scores,larvaThreshold):boxes;
    }
    public List<Detector.Box> analyze(int[] argb,int w,int h,int stage,int at,int generation,
                                      boolean detail,boolean recorded) {
        verifier.reset();
        ensureWorker();
        prepare(argb,w,h,stage);
        inferenceError=null;
        String raw=(String)js.evaluate("androidFrame("+w+","+h+","+stage+","+at+","+generation+
            ","+detail+","+recorded+")","frame.js");
        if(inferenceError!=null) throw inferenceError;
        List<Detector.Box> boxes=new ArrayList<>();
        if(raw==null || raw.isEmpty()) return boxes;
        for(String item:raw.split("\\|")) {
            String[] s=item.split(",");
            if(s.length!=6) throw new IllegalStateException("Formato de caixa");
            int k=Integer.parseInt(s[0]);
            float score=Float.parseFloat(s[1]),l=unit(s[2]),t=unit(s[3]),r=unit(s[4]),b=unit(s[5]);
            if(k>=0 && k<=2 && score>=0 && score<=1 && r>l && b>t)
                boxes.add(new Detector.Box(k,score,l,t,r,b));
        }
        return boxes;
    }
    private float unit(String value) {return Math.max(0,Math.min(1,Float.parseFloat(value)));}
    private void resize(double x,double y,double w,double h,int dw,int dh,Mat target) {
        int left=Math.max(0,Math.min(source.cols()-1,(int)Math.floor(x)));
        int top=Math.max(0,Math.min(source.rows()-1,(int)Math.floor(y)));
        int right=Math.min(source.cols(),Math.max(left+1,(int)Math.ceil(x+w)));
        int bottom=Math.min(source.rows(),Math.max(top+1,(int)Math.ceil(y+h)));
        Mat cropped=source.submat(top,bottom,left,right);
        try {Imgproc.resize(cropped,target,new Size(dw,dh),0,0,Imgproc.INTER_LINEAR);}
        finally {cropped.release();}
    }
    private int forward(int stage) {
        Net net=model(stage);
        Mat blob=Dnn.blobFromImage(image,1.0,new Size(640,640),Scalar.all(0),false,false,CvType.CV_32F);
        try {net.setInput(blob);} finally {blob.release();}
        Mat output=net.forward();
        int stride=stage==Detector.LARVAE?6:7;
        try {
            if(output.dims()!=3 || output.size(0)!=1 || output.size(1)!=8400 || output.size(2)!=stride)
                throw new IllegalStateException("Saída incompatível");
            output.get(new int[]{0,0,0},scores);
        } finally {output.release();}
        return stride;
    }
    public final class Local implements Bridge {
        public double millis() {return System.nanoTime()/1000000.0;}
        public void clear() {image.setTo(padding).release();}
        public void draw(double x,double y,double w,double h,int dx,int dy,int dw,int dh) {
            if(dx<0 || dy<0 || dw<1 || dh<1 || dx+dw>640 || dy+dh>640) return;
            Mat dest=image.submat(dy,dy+dh,dx,dx+dw);
            try {resize(x,y,w,h,dw,dh,dest);} finally {dest.release();}
        }
        public String rgba(double x,double y,double w,double h,int dw,int dh) {
            if(dw<=0 || dh<=0 || (long)dw*dh>640*640) throw new IllegalArgumentException();
            resize(x,y,w,h,dw,dh,scale);
            byte[] bytes=new byte[dw*dh*3];scale.get(0,0,bytes);
            char[] chars=new char[dw*dh*4];
            // The Java bridge accepts strings. A +1 offset preserves zero-valued samples.
            for(int i=0,j=0;i<bytes.length;i+=3) {
                chars[j++]=(char)((bytes[i+2]&255)+1);
                chars[j++]=(char)((bytes[i+1]&255)+1);
                chars[j++]=(char)((bytes[i]&255)+1);
                chars[j++]=256;
            }
            return new String(chars);
        }
        public String infer(int stage) {
            if(inferenceError!=null) return "[]";
            try {
                int stride=forward(stage);
                StringBuilder sb=new StringBuilder("[");
                for(int i=0;i<8400*stride;i+=stride) {
                    // Only prune below the lowest proposal threshold in the shared JS.
                    if(!(scores[i+4]*scores[i+5]>=.10f || (stride==7 && scores[i+4]*scores[i+6]>=.10f))) continue;
                    for(int j=0;j<stride;j++) {
                        if(sb.length()>1) sb.append(',');
                        sb.append(scores[i+j]);
                    }
                }
                return sb.append(']').toString();
            } catch(RuntimeException error) {inferenceError=error;return "[]";}
        }
    }
    @Override public void close() {
        if(js!=null) js.close();
        verifier.close();source.release();image.release();scale.release();
        Arrays.fill(nets,null);scores=null;bgr=null;
    }
}
