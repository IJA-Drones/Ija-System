package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Typeface;
import android.os.Binder;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import static br.com.ijadrones.larvascan.ScanStyle.*;

/** An explicit choice for a single MediaProjection. Never put the upload token in an Intent. */
final class LiveSetup {
    static final String GRANT="agroLiveGrant";
    static final class Grant extends Binder {
        final ReportQueue.Device device;
        final boolean only,prefer60;
        Grant(ReportQueue.Device device,boolean only,boolean prefer60) {
            this.device=device;
            this.only=only;
            this.prefer60=only && prefer60 && Build.VERSION.SDK_INT>=29;
        }
        boolean valid() {return device!=null && device==ReportSync.linkedDevice();}
    }
    interface Start {void consent(Grant grant);}
    private final Button[] options=new Button[3];
    private final TextView description;
    private final String analysis;
    private final Button start;
    private final CheckBox smooth;
    private int selected;

    LiveSetup(Activity a,ReportQueue.Device device,String analysis,Runnable overlay,Start onStart) {
        this.analysis=analysis;
        float density=a.getResources().getDisplayMetrics().density;
        boolean small=a.getResources().getConfiguration().screenHeightDp<330;
        int pad=Math.round((small?9:14)*density),gap=Math.round((small?4:6)*density),height=Math.round((small?38:40)*density);
        ScrollView scroll=new ScrollView(a);
        LinearLayout body=new LinearLayout(a);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(pad,gap,pad,pad);
        body.setBackgroundColor(BG);
        scroll.addView(body);
        AlertDialog dialog=new AlertDialog.Builder(a).setView(scroll).create();
        LinearLayout top=row(a,body);
        TextView title=new TextView(a);
        title.setText("Ao vivo");
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextSize(19);
        title.setTextColor(INK);
        icon(title,R.drawable.ic_live,20,false);
        top.addView(title,new LinearLayout.LayoutParams(0,height,1));
        title.setGravity(Gravity.CENTER_VERTICAL);
        if(overlay!=null) {
            Button permission=button(a,"Permitir marcações");
            permission.setOnClickListener(v->{dialog.dismiss();overlay.run();});
            top.addView(permission,new LinearLayout.LayoutParams(-2,height));
        }
        TextView drone=new TextView(a);
        drone.setText("Drone · "+device.name+"   /   "+device.base);
        drone.setTextSize(13);
        drone.setTextColor(MINT);
        drone.setPadding(0,gap,0,pad);
        body.addView(drone);
        LinearLayout modes=row(a,body);
        String[] labels={"IA sem transmitir","IA + transmissão","Só transmitir"};
        for(int i=0;i<labels.length;i++) {
            int index=i;
            Button option=options[i]=button(a,labels[i]);
            option.setOnClickListener(v->select(index));
            LinearLayout.LayoutParams slot=new LinearLayout.LayoutParams(0,height,1);
            if(i>0) slot.leftMargin=gap;
            modes.addView(option,slot);
        }
        smooth=new CheckBox(a);
        smooth.setText("Até 60 fps na tela · maior consumo de bateria e dados");
        smooth.setTextColor(INK);
        smooth.setTextSize(13);
        smooth.setButtonTintList(android.content.res.ColorStateList.valueOf(MINT));
        body.addView(smooth);
        description=new TextView(a);
        description.setTextSize(14);
        description.setTextColor(MUTED);
        description.setPadding(0,pad,0,pad);
        body.addView(description);
        LinearLayout actions=row(a,body);
        Button cancel=button(a,"Cancelar");
        cancel.setOnClickListener(v->dialog.dismiss());
        actions.addView(cancel,new LinearLayout.LayoutParams(0,height,1));
        start=button(a,"");
        paint(start,true);
        LinearLayout.LayoutParams primary=new LinearLayout.LayoutParams(0,height,2);
        primary.leftMargin=gap;
        actions.addView(start,primary);
        start.setOnClickListener(v->{
            dialog.dismiss();
            onStart.consent(selected==0?null:new Grant(device,selected==2,smooth.isChecked()));
        });
        select(0);
        dialog.show();
        dialog.getWindow().setLayout(Math.min(a.getResources().getDisplayMetrics().widthPixels-gap*2,
                Math.round(680*density)),WindowManager.LayoutParams.WRAP_CONTENT);
    }

    private static LinearLayout row(Activity a,LinearLayout parent) {
        LinearLayout row=new LinearLayout(a);
        row.setGravity(Gravity.CENTER_VERTICAL);
        parent.addView(row);
        return row;
    }

    private static Button button(Activity a,String label) {
        Button b=new Button(a);
        b.setText(label);
        b.setTextSize(13);
        b.setAllCaps(false);
        b.setMinWidth(0);
        b.setPadding(5,0,5,0);
        paint(b,false);
        return b;
    }

    private void select(int choice) {
        selected=choice;
        boolean showRate=choice==2 && Build.VERSION.SDK_INT>=29;
        smooth.setVisibility(showRate?View.VISIBLE:View.GONE);
        if(!showRate) smooth.setChecked(false);
        for(int i=0;i<options.length;i++) {
            options[i].setSelected(i==choice);
            paint(options[i],i==choice);
            options[i].setTextColor(i==choice?BG:INK);
        }
        String text=choice==0?analysis+" A tela fica no controle.":
                (choice==1?analysis+" As marcações dependem da captura do Android.":
                        "Até 720p, sem IA. A câmera do Mavic 3M fornece até 30 fps.")+
                " O Agro verá a tela inteira, inclusive outros apps e notificações. Sem áudio ou gravação. Até 5,3 Mb/s de imagens.";
        description.setText(text+" Volte ao IJA Drones para parar.");
        start.setText(choice==0?"Iniciar análise":"Transmitir ao Agro");
    }
}
