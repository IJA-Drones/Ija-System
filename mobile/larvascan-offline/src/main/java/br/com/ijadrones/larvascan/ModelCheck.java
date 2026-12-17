package br.com.ijadrones.larvascan;

import android.app.*;
import android.content.res.AssetManager;
import android.graphics.*;
import android.view.*;
import android.widget.*;
import java.io.IOException;
import java.io.InputStream;

/** Replay two actual frames in the same private inference process, independently of MediaPlayer. */
final class ModelCheck implements AnalysisClient.Callback {
    private static final int[] STAGES={Detector.WATER,Detector.LARVAE};
    private final Activity host;
    private final TextView summary;
    private final ScanView preview;
    private final AlertDialog dialog;
    private final AnalysisClient analyzer;
    private final Button[] buttons=new Button[2];
    private final FrameAnalyzer.Result[] results=new FrameAnalyzer.Result[2];
    private final Bitmap[] frames=new Bitmap[2];
    private final boolean fast;
    private int step;

    static Bitmap frame(AssetManager assets,int stage) throws IOException {
        if(stage!=Detector.WATER && stage!=Detector.LARVAE) throw new IOException("Modo inválido");
        String path=stage==Detector.WATER?"verificacao/agua.png":"verificacao/larvas.png";
        try(InputStream stream=assets.open(path)) {
            BitmapFactory.Options opts=new BitmapFactory.Options();
            opts.inScaled=false;
            opts.inPreferredConfig=Bitmap.Config.ARGB_8888;
            Bitmap bitmap=BitmapFactory.decodeStream(stream,null,opts);
            if(bitmap==null || bitmap.getWidth()!=640 || bitmap.getHeight()!=360)
                throw new IOException("Quadro indisponível");
            return bitmap;
        }
    }
    ModelCheck(Activity activity,boolean fast) {
        this.fast=fast;
        host=activity;
        analyzer=new AnalysisClient(host,this);
        int pad=(int)(host.getResources().getDisplayMetrics().density*8);
        LinearLayout panel=new LinearLayout(host);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackgroundColor(0xff0a202a);
        panel.setPadding(pad,pad,pad,pad);
        LinearLayout header=new LinearLayout(host);
        header.setGravity(Gravity.CENTER_VERTICAL);
        for(int i=0;i<2;i++) {
            final int index=i;
            Button b=new Button(host);buttons[i]=b;
            b.setText(i==0?"Água · 2 s":"Larvas · 8 s");
            b.setTextSize(14);b.setAllCaps(false);
            b.setOnClickListener(v->display(index));
            b.setEnabled(false);
            header.addView(b,new LinearLayout.LayoutParams(0,-2,1));
        }
        Button done=new Button(host);
        done.setText("Fechar");done.setAllCaps(false);
        header.addView(done);
        panel.addView(header);
        preview=new ScanView(host,false);
        panel.addView(preview,new LinearLayout.LayoutParams(-1,0,1));
        summary=new TextView(host);
        summary.setTextColor(0xffedf8f9);summary.setTextSize(14);
        summary.setGravity(Gravity.CENTER);summary.setPadding(0,pad,0,0);
        panel.addView(summary,new LinearLayout.LayoutParams(-1,-2));
        dialog=new AlertDialog.Builder(host).setView(panel).create();
        done.setOnClickListener(v->close());
        dialog.setOnDismissListener(d->analyzer.close());
    }
    void open() {
        dialog.show();
        dialog.getWindow().setLayout(WindowManager.LayoutParams.MATCH_PARENT,WindowManager.LayoutParams.MATCH_PARENT);
        next();
    }
    private void next() {
        try {frames[step]=frame(host.getAssets(),STAGES[step]);}
        catch(IOException | RuntimeException | OutOfMemoryError e) {failure("D01 · Não foi possível abrir a imagem da OS.");return;}
        summary.setText("Teste local   ·   OS 5237   ·   Analisando "+Detector.TITLES[STAGES[step]]+"…");
        display(step);
        analyzer.checkModel(step,STAGES[step],fast);
    }
    private void display(int index) {
        preview.show(frames[index],results[index],"OS 5237   ·   "+(index==0?"Água · 2 s":"Larvas · 8 s"));
    }
    @Override public void result(int job,int at,FrameAnalyzer.Result result) {
        if(!dialog.isShowing() || job!=step || step>=2 || result.stage!=STAGES[step]) return;
        results[step]=result;
        buttons[step].setEnabled(true);
        display(step);
        if(++step<2) {next();return;}
        analyzer.close();
        int water=count(results[0],0), larvae=count(results[1],2);
        String status=analyzer.backup()?"Motor reserva":(water>0 && larvae>0)?"IA respondeu":"Confira as marcações";
        summary.setText((fast?"Rápido":"Detalhado")+" · "+status+"   ·   Água "+water+"   ·   Possíveis larvas "+larvae+
            "\nTempo por quadro   ·   Água "+results[0].ms+" ms   ·   Larvas "+results[1].ms+" ms");
    }
    private int count(FrameAnalyzer.Result result,int kind) {
        int count=0;
        for(Detector.Box box:result.boxes) if(box.kind==kind) count++;
        return count;
    }
    @Override public void failure(String reason) {
        analyzer.close();
        if(dialog.isShowing()) summary.setText("D02 · "+Detector.TITLES[STAGES[step]]+"   ·   "+reason);
    }
    void close() {
        analyzer.close();
        if(dialog.isShowing()) dialog.dismiss();
    }
}
