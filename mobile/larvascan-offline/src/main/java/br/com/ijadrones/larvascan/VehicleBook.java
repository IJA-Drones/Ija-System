package br.com.ijadrones.larvascan;

import android.app.*;
import android.content.*;
import android.text.InputType;
import android.widget.*;
import java.text.SimpleDateFormat;
import java.util.*;
import org.json.*;

/** Text only, in the private app area. No source paths, coordinates or images. */
final class VehicleBook {
    private static final int MAX=60;
    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences("vehicle_notes",Context.MODE_PRIVATE);
    }
    static JSONArray entries(Context context) {
        try {return new JSONArray(prefs(context).getString("recent","[]"));}
        catch(JSONException ex) {return new JSONArray();}
    }
    static String title(String plate,String model,int company) {
        if(company==VehicleVision.MATCH) return plate+" · Placa IJA · "+model;
        if(company==VehicleVision.POSSIBLE) return "Possível frota IJA · sem placa legível";
        String label=plate.isEmpty()?"Placa ilegível":plate;
        return model.isEmpty()?label:label+" · Sugestão · "+model;
    }
    private static void save(Context context,JSONArray records) {
        prefs(context).edit().putString("recent",records.toString()).apply();
    }
    static void add(Context c,String plate,String model,int company,String origin) {
        if(company==VehicleVision.UNKNOWN && plate.isEmpty() && model.isEmpty()) return;
        long now=System.currentTimeMillis();
        JSONArray previous=entries(c),next=new JSONArray();
        try {
            JSONObject entry=new JSONObject().put("time",now).put("plate",plate)
                    .put("model",model).put("company",company).put("source",origin);
            next.put(entry);
            for(int i=0;i<previous.length() && next.length()<MAX;i++) {
                JSONObject old=previous.getJSONObject(i);
                long age=now-old.optLong("time");
                boolean duplicate=!plate.isEmpty()?plate.equals(old.optString("plate")):
                        old.optString("plate").isEmpty() && company==old.optInt("company") && model.equals(old.optString("model"));
                if(duplicate && age>=0 && age<60000) return;
                next.put(old);
            }
            save(c,next);
        } catch(JSONException ignored) {}
    }
    private static void showFleet(Activity a) {
        try(java.io.DataInputStream in=new java.io.DataInputStream(a.getAssets().open("veiculos/frota.bin"))) {
            List<VehicleVision.Vehicle> entries=VehicleVision.directory(in);
            StringBuilder rows=new StringBuilder();
            for(VehicleVision.Vehicle v:entries)
                rows.append(v.name).append("   ·   final ").append(v.suffix).append("\n");
            final int pad=Math.round(18*a.getResources().getDisplayMetrics().density);
            EditText input=new EditText(a);
            input.setSingleLine();
            input.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
            input.setHint("Conferir placa completa");
            LinearLayout form=new LinearLayout(a);form.setPadding(pad,0,pad,0);
            form.addView(input,new LinearLayout.LayoutParams(-1,-2));
            AlertDialog dialog=new AlertDialog.Builder(a).setTitle("Frota IJA · "+entries.size()+" veículos")
                .setMessage(rows.toString().trim()).setView(form).setNegativeButton("Voltar",(d,k)->show(a))
                .setPositiveButton("Conferir",null).show();
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
                String plate=VehicleVision.plate(input.getText().toString());
                if(plate.isEmpty()) {input.setError("Use ABC1234 ou ABC1D23");return;}
                String matched=VehicleVision.registered(entries,plate);
                dialog.setMessage(rows+"\n"+(matched.isEmpty()?"Placa fora do cadastro":"Placa IJA · "+matched));
            });
        } catch(java.io.IOException error) {
            Toast.makeText(a,"Cadastro local indisponível",Toast.LENGTH_SHORT).show();
        }
    }
    static void show(Activity a) {
        if(a.isFinishing() || a.isDestroyed()) return;
        JSONArray list=entries(a);
        String[] rows=new String[list.length()];
        SimpleDateFormat fmt=new SimpleDateFormat("dd/MM HH:mm:ss",Locale.ROOT);
        for(int i=0;i<list.length();i++) {
            JSONObject ob=list.optJSONObject(i);
            String plate=ob.optString("plate"),model=ob.optString("model");
            String text=ob.optBoolean("manual")?(plate.isEmpty()?"":plate+" · ")+"Revisado"+(model.isEmpty()?"":" · "+model)
                    :title(plate,model,ob.optInt("company"));
            rows[i]=text+"\n"+fmt.format(new Date(ob.optLong("time")))+"  ·  "+ob.optString("source");
        }
        AlertDialog.Builder ui=new AlertDialog.Builder(a).setTitle("Veículos · últimas "+rows.length+" anotações")
            .setNegativeButton("Fechar",null);
        try {
            if(Arrays.asList(a.getAssets().list("veiculos")).contains("frota.bin"))
                ui.setPositiveButton("Frota",(d,k)->showFleet(a));
        } catch(java.io.IOException ignored) {}
        if(rows.length==0) ui.setMessage("Ainda sem leituras. Em Carros, as sugestões de modelo e placas legíveis ficam neste controle. Toque em uma anotação para revisar ou apagar.");
        else ui.setItems(rows,(dialog,index)->edit(a,list.optJSONObject(index)))
            .setNeutralButton("Limpar tudo",(d,k)->new AlertDialog.Builder(a).setTitle("Apagar as anotações deste controle?")
               .setNegativeButton("Cancelar",null).setPositiveButton("Apagar",(dd,kk)->save(a,new JSONArray())).show());
        ui.show();
    }
    private static void edit(Activity a,JSONObject item) {
        LinearLayout form=new LinearLayout(a);form.setOrientation(LinearLayout.VERTICAL);
        int padding=Math.round(16*a.getResources().getDisplayMetrics().density);
        form.setPadding(padding,0,padding,0);
        EditText model=new EditText(a),plate=new EditText(a);
        model.setHint("Marca e modelo");model.setSingleLine();model.setText(item.optInt("company")==VehicleVision.POSSIBLE?"":item.optString("model"));
        plate.setHint("Placa brasileira, se legível");plate.setSingleLine();
        plate.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        plate.setText(item.optString("plate"));
        form.addView(model);form.addView(plate);
        AlertDialog dialog=new AlertDialog.Builder(a).setTitle("Revisar veículo").setView(form)
            .setNegativeButton("Voltar",(d,i)->show(a))
            .setNeutralButton("Apagar",(d,i)->{change(a,item,null,null);show(a);})
            .setPositiveButton("Salvar",null).show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String text=plate.getText().toString().trim(),name=model.getText().toString().trim();
            String fixed=VehicleVision.plate(text);
            if(!text.isEmpty() && fixed.isEmpty()) {plate.setError("Use ABC1234 ou ABC1D23");return;}
            if(fixed.isEmpty() && name.isEmpty()) {model.setError("Informe um modelo ou uma placa");return;}
            change(a,item,name,fixed);dialog.dismiss();show(a);
        });
    }
    private static void change(Context a,JSONObject old,String model,String plate) {
        JSONArray list=entries(a);
        for(int i=0;i<list.length();i++) {
            JSONObject row=list.optJSONObject(i);
            if(row.optLong("time")!=old.optLong("time")) continue;
            if(model==null) list.remove(i);
            else try {
                row.put("model",model).put("plate",plate).put("company",0).put("manual",true);
            } catch(JSONException ignored) {return;}
            save(a,list);return;
        }
    }
}
