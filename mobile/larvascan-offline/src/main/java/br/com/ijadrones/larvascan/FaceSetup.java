package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.*;
import android.net.Uri;
import android.widget.Toast;

/** A local document grant is used once, by the private analysis service. */
final class FaceSetup implements AutoCloseable {
    static final int PHOTO=13;
    interface Ready {void start(FaceSearch search);}
    private final Activity activity;
    private AlertDialog dialog;
    private AnalysisClient loader;
    private Ready pending;

    FaceSetup(Activity activity) {this.activity=activity;}

    void offer(Ready start,Runnable detectOnly) {
        close();
        AlertDialog.Builder options=new AlertDialog.Builder(activity)
                .setTitle("Busca por foto")
                .setMessage("Use em área controlada, com autorização dos participantes. Escolha uma foto frontal, nítida e com apenas um rosto.\n\n"
                        +"Enquadre até "+FaceSearch.MAX_FACES+" rostos. Confira o rosto em verde após duas leituras ou três se ele estiver distante. "
                        +"Com o som ligado, o controle também apita. A referência fica na memória até o fim da busca."
                        +(ReportSync.linked(activity)?"\n\nSó no controle mantém a busca local. Em IA + Agro ou Abrir vídeo, o recorte do rosto em verde segue para o Agro, inclusive após a reconexão. A foto de referência fica no controle.":""))
                .setNegativeButton("Cancelar",null)
                .setPositiveButton("Escolher foto",(d,b)->pick(start));
        if(detectOnly!=null) options.setNeutralButton("Só detectar",(d,b)->detectOnly.run());
        dialog=options.show();
    }

    private void pick(Ready start) {
        pending=start;
        Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("image/*")
                .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_LOCAL_ONLY,true)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            activity.startActivityForResult(intent,PHOTO);
        } catch(ActivityNotFoundException unavailable) {
            try {activity.startActivityForResult(intent.setAction(Intent.ACTION_GET_CONTENT),PHOTO);}
            catch(ActivityNotFoundException missing) {fail("Seletor de fotos indisponível neste controle.");}
        }
    }

    void selected(Uri uri) {
        if(pending==null) return;
        if(uri==null || !"content".equals(uri.getScheme())) {close();return;}
        dialog=new AlertDialog.Builder(activity).setTitle("Preparando a busca")
                .setMessage("Verificando posição, luz e nitidez do rosto e conferindo a foto em duas resoluções no controle…")
                .setOnCancelListener(d->close())
                .setNegativeButton("Cancelar",(d,b)->close()).show();
        loader=new AnalysisClient(activity,new AnalysisClient.Callback() {
            @Override public void result(int id,int time,FrameAnalyzer.Result result) {
                fail("Resposta inesperada ao abrir a foto.");
            }
            @Override public void failure(String reason) {offerRetry(reason);}
            @Override public void photoReady(float[] reference) {
                Ready start=pending;
                close();
                if(start!=null && !activity.isFinishing() && !activity.isDestroyed()) {
                    start.start(new FaceSearch(reference));
                } else java.util.Arrays.fill(reference,0f);
            }
        });
        loader.preparePhoto(uri);
    }

    private void offerRetry(String reason) {
        Ready retry=pending;
        close();
        if(retry==null || activity.isFinishing() || activity.isDestroyed()) return;
        dialog=new AlertDialog.Builder(activity)
                .setTitle("Não foi possível usar a foto")
                .setMessage(reason)
                .setPositiveButton("Escolher outra foto",(d,b)->pick(retry))
                .setNegativeButton("Cancelar",null).show();
    }

    private void fail(String reason) {
        close();
        Toast.makeText(activity,reason,Toast.LENGTH_LONG).show();
    }

    void stopLoading() {
        if(loader!=null) close();
    }

    @Override public void close() {
        pending=null;
        if(loader!=null) {loader.close();loader=null;}
        if(dialog!=null) {dialog.dismiss();dialog=null;}
    }
}
