package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Typeface;
import android.os.Handler;
import android.os.Looper;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import static br.com.ijadrones.larvascan.ScanStyle.*;

/** Only a deliberate action in this dialog can authorize uploads. */
final class ReportDialog {
    private final Activity activity;
    private final ReportSync sync;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final AlertDialog dialog;
    private final TextView guide,status;
    private final LinearLayout inputs;
    private final EditText server,code;
    private final Button close,action,erase,disconnect;
    private boolean paired;

    static void show(Activity activity,ReportSync sync,Runnable onClose) {new ReportDialog(activity,sync,onClose);}

    private ReportDialog(Activity a,ReportSync sync,Runnable onClose) {
        activity=a;
        this.sync=sync;
        ScrollView scroll=new ScrollView(a);
        LinearLayout panel=new LinearLayout(a);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(16),dp(10),dp(16),dp(14));
        panel.setBackgroundColor(BG);
        scroll.addView(panel);
        dialog=new AlertDialog.Builder(a).setView(scroll).create();
        LinearLayout header=row(panel);
        TextView title=label(19,INK);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setText("Relatos da IA · Agro");
        header.addView(title,new LinearLayout.LayoutParams(0,-2,1));
        close=button("Fechar",false,v->dialog.dismiss());
        header.addView(close);
        guide=label(14,MUTED);
        guide.setPadding(0,dp(5),0,dp(6));
        panel.addView(guide);

        inputs=row(panel);
        server=input("Endereço HTTPS do sistema",200,InputType.TYPE_TEXT_VARIATION_URI);
        code=input("Código do Agro",20,InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        inputs.addView(server,new LinearLayout.LayoutParams(0,dp(43),2));
        inputs.addView(code,new LinearLayout.LayoutParams(0,dp(43),1));
        code.setOnEditorActionListener((v,id,event)->{
            if(id!=EditorInfo.IME_ACTION_DONE) return false;
            submit();
            return true;
        });
        status=label(13,MINT);
        status.setPadding(0,dp(5),0,dp(7));
        panel.addView(status);
        LinearLayout actions=row(panel);
        action=button("Vincular",true,v->submit());
        erase=button("Apagar fila",false,v->confirm(false));
        disconnect=button("Desconectar",false,v->confirm(true));
        for(Button b:new Button[]{action,erase,disconnect}) {
            LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(0,dp(43),1);
            if(b!=action) params.leftMargin=dp(6);
            actions.addView(b,params);
        }
        dialog.setOnDismissListener(d->{
            ui.removeCallbacksAndMessages(null);
            sync.cancelPair();
            if(onClose!=null) sync.notifyUi(()->{
                if(!a.isFinishing() && !a.isDestroyed()) onClose.run();
            });
        });
        dialog.show();
        dialog.getWindow().setLayout(Math.min(a.getResources().getDisplayMetrics().widthPixels-dp(12),dp(650)),
                WindowManager.LayoutParams.WRAP_CONTENT);
        refresh();
    }

    private int dp(int n) {return Math.round(n*activity.getResources().getDisplayMetrics().density);}
    private LinearLayout row(LinearLayout panel) {
        LinearLayout r=new LinearLayout(activity);
        r.setGravity(Gravity.CENTER_VERTICAL);
        panel.addView(r);
        return r;
    }
    private TextView label(int size,int color) {
        TextView text=new TextView(activity);
        text.setTextSize(size);
        text.setTextColor(color);
        return text;
    }
    private EditText input(String hint,int max,int flags) {
        EditText value=new EditText(activity);
        value.setHint(hint);
        value.setSingleLine();
        value.setTextSize(14);
        value.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS|flags);
        value.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI|
                (max==20?EditorInfo.IME_ACTION_DONE:EditorInfo.IME_ACTION_NEXT));
        value.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});
        value.setSaveEnabled(false);
        return value;
    }
    private Button button(String title,boolean primary,View.OnClickListener click) {
        Button b=new Button(activity);
        b.setText(title);
        b.setAllCaps(false);
        b.setTextSize(14);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setPadding(dp(12),0,dp(12),0);
        paint(b,primary);
        b.setOnClickListener(click);
        return b;
    }
    private void submit() {
        if(sync.loading || sync.pairing || sync.locked) return;
        if(sync.device!=null) {sync.resume(null);return;}
        String base=ReportGateway.origin(server.getText().toString());
        if(base.isEmpty()) {server.setError("Use o endereço HTTPS exibido no Agro.");return;}
        String pin=ReportGateway.code(code.getText().toString());
        if(pin.isEmpty()) {code.setError("Use o código de 12 caracteres do Agro.");return;}
        sync.pair(base,pin);
        refresh();
    }
    private void confirm(boolean unlink) {
        new AlertDialog.Builder(activity)
            .setTitle(unlink?"Desconectar este controle?":"Apagar os relatos pendentes?")
            .setMessage((unlink?"O envio automático será desativado. ":"")+
                    "Os recortes pendentes serão apagados. Os relatos já enviados ou em envio podem permanecer no Agro.")
            .setPositiveButton(unlink?"Desconectar":"Apagar",(d,i)->sync.clear(unlink))
            .setNegativeButton("Cancelar",null).show();
    }
    private void refresh() {
        ui.removeCallbacksAndMessages(null);
        if(!dialog.isShowing() || activity.isDestroyed() || activity.isFinishing()) return;
        ReportQueue.Device device=sync.device;
        boolean connected=device!=null;
        if(connected!=paired) {
            code.setText("");
            server.setText("");
            paired=connected;
        }
        boolean linked=connected || sync.locked;
        inputs.setVisibility(linked?View.GONE:View.VISIBLE);
        server.setEnabled(!sync.pairing);
        code.setEnabled(!sync.pairing);
        erase.setVisibility(connected?View.VISIBLE:View.GONE);
        disconnect.setVisibility(linked?View.VISIBLE:View.GONE);
        action.setVisibility(sync.locked?View.GONE:View.VISIBLE);
        close.setText(sync.pairing?"Cancelar":"Fechar");
        action.setText(connected?"Reenviar":"Vincular");
        action.setEnabled(!sync.loading && !sync.pairing && (!connected || (!sync.sending() && sync.pending>0)));
        erase.setEnabled(sync.pending>0);
        guide.setText(connected?"Drone · "+device.name+"  ·  "+device.base+
                "\nRelatos automáticos de rosto e placa. Use Ao vivo para autorizar a transmissão nesta sessão.":
                sync.locked?"O controle não consegue abrir a fila local.":
                "Identifique o drone e gere o código em Agro → Relatos da IA. O vínculo envia recortes de possíveis correspondências com horário e origem. A transmissão da tela exige autorização a cada uso.");
        String message=sync.loading?"Abrindo…":sync.pairing?"Vinculando…":sync.sending()?"Enviando…":sync.status;
        if(connected) message=sync.pending+" de "+ReportQueue.LIMIT+" na fila"+(message.isEmpty()?"":" · "+message);
        if(message.isEmpty()) message="Sem conexão, os recortes aguardam até 7 dias no controle.";
        status.setText(message);
        ui.postDelayed(this::refresh,700);
    }
}
