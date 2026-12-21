package br.com.ijadrones.larvascan;

import ai.onnxruntime.*;
import java.io.*;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.regex.Pattern;

/** One cropped vehicle at a time. No Android dependencies, camera or network. */
final class VehicleVision implements Closeable {
    interface Assets { byte[] read(String name) throws IOException; }
    static final int UNKNOWN=0, POSSIBLE=1, MATCH=2;
    static final String COMPANY="Toyota Hilux";
    static final String ALPHABET="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_";
    private static final Pattern BR=Pattern.compile("[A-Z]{3}[0-9][A-Z0-9][0-9]{2}");
    private static final float[] MEAN={.485f,.456f,.406f}, SD={.229f,.224f,.225f};
    static final class Result {
        String plate="",model="";
        float similarity,confidence;
        int company;
        int plateX,plateY,plateWidth,plateHeight;
    }
    static String plate(String input) {
        String val=input.trim().replace("-","").replace(" ","").toUpperCase(Locale.ROOT);
        return BR.matcher(val).matches()?val:"";
    }
    static String readText(FloatBuffer distribution) {
        if(distribution.remaining()!=9*37) return "";
        StringBuilder text=new StringBuilder();
        boolean pad=false;
        float total=0;
        for(int i=0;i<9;i++) {
            float best=-1;int index=-1;
            for(int j=0;j<37;j++) {
                float p=distribution.get();
                if(p>best) {best=p;index=j;}
            }
            if(index==36) {pad=true;continue;}
            if(pad || !(best>=.55f && best<=1f)) return "";
            total+=best;text.append(ALPHABET.charAt(index));
        }
        return total>=7*.86f?plate(text.toString()):"";
    }
    private final OrtEnvironment env=OrtEnvironment.getEnvironment();
    private final Assets files;
    private final String[] catalog;
    static final class Vehicle {
        final String name,suffix;
        final byte[] salt=new byte[16],digest=new byte[32];
        Vehicle(DataInputStream input,boolean legacy) throws IOException {
            name=legacy?COMPANY:input.readUTF();
            suffix=legacy?"":input.readUTF();
            input.readFully(salt);input.readFully(digest);
        }
        boolean matches(String val) {
            String key=plate(val);
            if(key.isEmpty()) return false;
            try {
                MessageDigest hash=MessageDigest.getInstance("SHA-256");
                hash.update(salt);
                return MessageDigest.isEqual(digest,hash.digest(key.getBytes(StandardCharsets.US_ASCII)));
            } catch(java.security.NoSuchAlgorithmException impossible) {throw new IllegalStateException(impossible);}
        }
    }
    static List<Vehicle> directory(DataInputStream in) throws IOException {
        int format=in.readInt();
        if(format!=0x494a4131 && format!=0x494a4132) throw new IOException("Formato de frota");
        boolean legacy=format==0x494a4131;
        int size=legacy?1:in.readInt();
        if(size<1 || size>32) throw new IOException("Cadastro inválido");
        List<Vehicle> rows=new ArrayList<>();
        for(int i=0;i<size;i++) rows.add(new Vehicle(in,legacy));
        return rows;
    }
    static String registered(List<Vehicle> entries,String val) {
        for(Vehicle v:entries) if(v.matches(val)) return v.name;
        return "";
    }
    private List<Vehicle> vehicles=Collections.emptyList();
    private int rearCount;
    private float[][] fleet=new float[0][];
    private OrtSession locate,read,make;
    VehicleVision(Assets source,boolean company) throws Exception {
        env.setTelemetry(false);
        files=source;
        catalog=new String(files.read("catalogo.txt"),StandardCharsets.UTF_8).trim().split("\r?\n");
        if(catalog.length!=196) throw new IOException("Catálogo incompatível");
        if(company) try(DataInputStream in=new DataInputStream(new ByteArrayInputStream(files.read("frota.bin")))) {
            vehicles=directory(in);
            int count=in.readInt();
            rearCount=vehicles.get(0).suffix.isEmpty()?count:in.readInt();
            if(count<1 || count>32 || rearCount<0 || rearCount>count) throw new IOException("Referências inválidas");
            fleet=new float[count][2048];
            for(float[] vec:fleet) for(int i=0;i<vec.length;i++) vec[i]=in.readFloat();
        }
    }
    private OrtSession open(String file) throws Exception {
        try(OrtSession.SessionOptions options=new OrtSession.SessionOptions()) {
            options.setIntraOpNumThreads(1);
            options.setInterOpNumThreads(1);
            options.setCPUArenaAllocator(false);
            options.setSessionLogLevel(OrtLoggingLevel.ORT_LOGGING_LEVEL_ERROR);
            return env.createSession(files.read(file),options);
        }
    }
    String companyModel(String val) {return registered(vehicles,val);}
    private static int clip(int p,int max) {return Math.min(max,Math.max(0,p));}

    // Bilinear sampling of the unmarked source. OCR expects RGB bytes. Both other nets expect CHW.
    private final int[] rgb=new int[256*256];
    private final FloatBuffer tensor=ByteBuffer.allocateDirect(256*256*3*4).order(ByteOrder.nativeOrder()).asFloatBuffer();
    private final ByteBuffer letters=ByteBuffer.allocateDirect(128*64*3);
    private void resize(int[] data,int stride,int left,int top,int w,int h,int dw,int dh,int pitch,int offset) {
        for(int y=0;y<dh;y++) {
            float sy=Math.max(0,(y+.5f)*h/dh-.5f);
            int row=(top+(int)sy)*stride+left,row2=(top+Math.min(h-1,(int)sy+1))*stride+left;
            float dy=sy-(int)sy;
            for(int x=0;x<dw;x++) {
                float sx=Math.max(0,(x+.5f)*w/dw-.5f);
                int a=(int)sx,b=Math.min(w-1,a+1),color=0;
                float dx=sx-a;
                for(int bit=0;bit<=16;bit+=8) {
                    float u=((data[row+a]>>>bit)&255)*(1-dx)+((data[row+b]>>>bit)&255)*dx;
                    float v=((data[row2+a]>>>bit)&255)*(1-dx)+((data[row2+b]>>>bit)&255)*dx;
                    color|=Math.round(u*(1-dy)+v*dy)<<bit;
                }
                rgb[offset+y*pitch+x]=color;
            }
        }
    }
    private OnnxTensor input(int size,boolean standardize) throws Exception {
        tensor.clear();
        for(int c=0;c<3;c++) {
            int shift=16-8*c;
            for(int i=0;i<size*size;i++) {
                float v=((rgb[i]>>>shift)&255)/255f;
                tensor.put(standardize?(v-MEAN[c])/SD[c]:v);
            }
        }
        tensor.flip();
        return OnnxTensor.createTensor(env,tensor,new long[]{1,3,size,size});
    }
    private String recognize(int[] data,int w,int h,Result out) throws Exception {
        if(w<68 || h<40) return "";
        if(locate==null) locate=open("placa.onnx");
        float scale=256f/Math.max(w,h);
        int sw=Math.max(1,Math.round(w*scale)),sh=Math.max(1,Math.round(h*scale));
        int x=(256-sw)/2,y=(256-sh)/2;
        Arrays.fill(rgb,0x727272);
        resize(data,w,0,0,w,h,sw,sh,256,y*256+x);
        float best=.44f;
        int left=0,top=0,width=0,height=0;
        try(OnnxTensor pixels=input(256,false);
            OrtSession.Result result=locate.run(Collections.singletonMap("images",pixels))) {
            FloatBuffer boxes=((OnnxTensor)result.get(0)).getFloatBuffer();
            for(int i=0;i+7<=boxes.limit();i+=7) {
                float score=boxes.get(i+6);
                if(!(score>.44f && score<=1)) continue;
                int l=clip(Math.round((boxes.get(i+1)-x)/scale),w);
                int t=clip(Math.round((boxes.get(i+2)-y)/scale),h);
                int a=clip(Math.round((boxes.get(i+3)-x)/scale),w)-l;
                int b=clip(Math.round((boxes.get(i+4)-y)/scale),h)-t;
                if(a<36 || b<10 || a<1.6f*b || a>5.2f*b) continue;
                // Multiple plausible plates in one crop cannot be assigned to one vehicle.
                if(width>0) {
                    int iw=Math.max(0,Math.min(l+a,left+width)-Math.max(l,left));
                    int ih=Math.max(0,Math.min(t+b,top+height)-Math.max(t,top));
                    if(iw*ih<.5f*Math.min(a*b,width*height)) return null;
                }
                if(score>best) {best=score;left=l;top=t;width=a;height=b;}
            }
        }
        if(width==0) return "";
        if(read==null) read=open("leitor.onnx");
        resize(data,w,left,top,width,height,128,64,128,0);
        letters.clear();
        for(int i=0;i<128*64;i++) letters.put((byte)(rgb[i]>>16)).put((byte)(rgb[i]>>8)).put((byte)rgb[i]);
        letters.flip();
        try(OnnxTensor pixels=OnnxTensor.createTensor(env,letters,new long[]{1,64,128,3},OnnxJavaType.UINT8);
            OrtSession.Result result=read.run(Collections.singletonMap("input",pixels))) {
            String text=readText(((OnnxTensor)result.get(0)).getFloatBuffer());
            if(!text.isEmpty()) {
                out.plateX=left;out.plateY=top;out.plateWidth=width;out.plateHeight=height;
            }
            return text;
        }
    }
    Result analyze(int[] data,int w,int h) throws Exception {
        return analyze(data,w,h,false);
    }
    Result analyze(int[] data,int w,int h,boolean plateOnly) throws Exception {
        if(w<=0 || h<=0 || (long)w*h>data.length) throw new IllegalArgumentException();
        Result out=new Result();
        out.plate=recognize(data,w,h,out);
        if(out.plate==null) return new Result();
        if(plateOnly) return out;
        out.model=companyModel(out.plate);
        if(!out.model.isEmpty()) {out.company=MATCH;return out;}
        if(make==null) make=open("marca.onnx");
        resize(data,w,0,0,w,h,224,224,224,0);
        try(OnnxTensor pixels=input(224,true);
            OrtSession.Result result=make.run(Collections.singletonMap("input",pixels))) {
            FloatBuffer scores=((OnnxTensor)result.get(0)).getFloatBuffer();
            FloatBuffer embedding=((OnnxTensor)result.get(1)).getFloatBuffer();
            if(scores.limit()!=catalog.length || embedding.limit()!=2048) throw new IOException("Saídas inválidas");
            int best=0;
            for(int i=1;i<scores.limit();i++) if(scores.get(i)>scores.get(best)) best=i;
            double sum=0,norm=0;
            for(int i=0;i<scores.limit();i++) sum+=Math.exp(scores.get(i)-scores.get(best));
            out.confidence=(float)(1.0/sum);
            for(int i=0;i<embedding.limit();i++) norm+=embedding.get(i)*embedding.get(i);
            if(out.plate.isEmpty() && norm>0) for(int row=0;row<fleet.length;row++) {
                float[] ref=fleet[row];
                double dot=0;
                for(int i=0;i<ref.length;i++) dot+=ref[i]*embedding.get(i);
                float similarity=(float)(dot/Math.sqrt(norm));
                out.similarity=Math.max(out.similarity,similarity);
                if(similarity>=(row<rearCount?.90f:.92f)) out.company=POSSIBLE;
            }
            // Livery can be shared by different models. Only a registered plate identifies one.
            if(out.company==UNKNOWN && out.confidence>=.57f) out.model=catalog[best].replaceFirst(" [0-9]{4}$","");
        }
        return out;
    }
    public void close() {
        for(OrtSession model:new OrtSession[]{locate,read,make})
            if(model!=null) try {model.close();} catch(OrtException ignored) {}
    }
}
