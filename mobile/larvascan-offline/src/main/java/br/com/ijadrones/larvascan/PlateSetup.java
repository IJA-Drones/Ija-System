package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Typeface;
import android.text.InputType;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

final class PlateSetup {
    interface Ready {void start(PlateSearch search,boolean sound);}

    static void show(Activity activity,boolean sound,Ready ready) {
        int pad=Math.round(16*activity.getResources().getDisplayMetrics().density);
        LinearLayout body=new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(pad,pad/2,pad,0);
        EditText input=new EditText(activity);
        input.setSingleLine(true);
        input.setHint("ABC1234 ou ABC1D23");
        input.setContentDescription("Placa procurada");
        input.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
                |InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS|InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        input.setImeOptions(EditorInfo.IME_ACTION_DONE|EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        input.setTypeface(Typeface.MONOSPACE,Typeface.BOLD);
        input.setSaveEnabled(false);
        body.addView(input);
        CheckBox beep=new CheckBox(activity);
        beep.setText("Apitar ao encontrar a placa");
        beep.setChecked(sound);
        body.addView(beep);
        TextView note=new TextView(activity);
        note.setText("Use somente em buscas autorizadas. Confira a placa após duas leituras iguais. Prefira uma vista de frente ou de trás."
                +(ReportSync.linked(activity)?"\n\nSó no controle mantém a busca local. Em IA + Agro ou Abrir vídeo, a placa compatível e seu recorte seguem para o Agro, inclusive após a reconexão.":
                   "\n\nBusca local. Para enviar os achados ao Agro, vincule o controle em Relatos."));
        body.addView(note);
        ScrollView scroll=new ScrollView(activity);
        scroll.addView(body);
        AlertDialog dialog=new AlertDialog.Builder(activity).setTitle("Buscar placa")
                .setView(scroll).setNegativeButton("Cancelar",null).setPositiveButton("Iniciar busca",null).show();
        Button start=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        start.setOnClickListener(v->{
            String plate=VehicleVision.plate(input.getText().toString());
            if(plate.isEmpty()) {
                input.setError("Digite uma placa completa, como ABC1234 ou ABC1D23.");
                input.requestFocus();
                return;
            }
            dialog.dismiss();
            ready.start(new PlateSearch(plate),beep.isChecked());
        });
        input.setOnEditorActionListener((v,action,event)->action==EditorInfo.IME_ACTION_DONE && start.performClick());
    }
}
