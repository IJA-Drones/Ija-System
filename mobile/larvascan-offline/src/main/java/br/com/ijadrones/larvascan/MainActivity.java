package br.com.ijadrones.larvascan;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import java.util.Locale;

public final class MainActivity extends Activity {
    private static final int VIDEO=11, LIVE=12;
    private static final int BG=0xff0a202a,INK=0xffedf8f9,MINT=0xff65ebc1,MUTED=0xffadc4ca,PANEL=0xff173742;
    private static final long FAST_GAP=100, DETAIL_GAP=700;
    private boolean fast=true,framePending;
    private Button strategy,extra;
    private boolean tight,expanded;
    private LinearLayout header,modeRow;
    private void expand(boolean state) {
        expanded=state;
        int visibility=expanded?View.GONE:View.VISIBLE;
        header.setVisibility(visibility);modeRow.setVisibility(visibility);
        if(video!=null) video.setContentDescription(expanded?"Mostrar controles":"Ampliar vídeo");
    }
    private VehicleClient vehicles;
    private String lastVehicle="";
    private long vehicleUntil;
    private void releaseVehicles() {
        if(vehicles!=null) vehicles.close();
        vehicles=null;lastVehicle="";vehicleUntil=0;
    }
    private void chooseExtra() {
        int[] options={Detector.NEAR,Detector.SHALLOW,Detector.FACES};
        String[] titles={Detector.TITLES[options[0]],Detector.TITLES[options[1]],Detector.TITLES[options[2]]};
        new AlertDialog.Builder(this).setTitle("Outros modos").setItems(titles,(d,i)->select(options[i]))
            .setNegativeButton("Voltar",null).show();
    }
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final Button[] stages=new Button[Detector.TITLES.length];
    private TextView status,time,detail;
    private Button toggle,choose,ai,filter,reference,speedButton,soundButton;
    private final LarvaAlert alert=new LarvaAlert();
    private boolean sound=true,initialized,decoderRetried;
    private static final float[] SPEEDS={.25f,.5f,1f,1.5f,2f};
    private static final int AUTO=SPEEDS.length, SYNC=AUTO+1;
    private static final String[] SPEED_LABELS={"0,25×","0,5×","1×","1,5×","2×","Auto · acompanhar a IA","Quadros da IA · sincronizar caixas"};
    private int rateIndex=2;
    private float currentRate=1f;
    private long requestedAt,averageLatency;
    private boolean hasClips,waitingForFrame;
    private ModelCheck modelCheck;
    private Button review;
    private AlertDialog reviewPanel;
    private Bitmap sentFrame,markedFrame;
    private FrameAnalyzer.Result markedResult;
    private int markedAt;
    private final Runnable noImage=()->{
        if(this.ready && this.enabled && !this.busy && this.forceSample) recoverImage();
    };
    private int waterFilter=Detector.BOTH;
    private static final String[] FILTERS={"Água + recipientes","Só água visível","Só recipientes"};
    private final Runnable resample=this::sample;
    private long switchingUntil;
    private SeekBar seek;
    private LinearLayout transport, welcome;
    private FrameLayout canvas;
    private boolean playing,ready,resumed,loading,autoPlay;
    private int mode,position,duration,processed;
    private int generation,sourceId;
    private boolean enabled,busy,scrubbing,forceSample;
    private long nextAnalysis;
    private VideoReader video;
    private final Runnable expire=()->{if(playing && video!=null) video.overlay(null);};
    private final Runnable slow=()->{
        if(ready && enabled && busy) message(initialized?"Analisando o quadro…":"Preparando a IA. O vídeo aguarda o primeiro resultado…");
    };
    private AnalysisClient client;
    private AlertDialog livePanel;
    private boolean switching,away;
    private int liveSession;
    private final Runnable liveTimeout=()->stopLive("T01 · O monitor não respondeu à solicitação de captura.");

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        int sw=getResources().getConfiguration().screenWidthDp;
        int sh=getResources().getConfiguration().screenHeightDp;
        tight=sw<730 || sh<435 || (sw<=1024 && getResources().getDisplayMetrics().density>=1.5f);
        boolean compact=tight;
        LinearLayout root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad=dp(tight?6:12);
        root.setBackgroundColor(BG);root.setPadding(pad,dp(tight?0:4),pad,dp(tight?1:6));
        setContentView(root);
        LinearLayout bar=row();header=bar;
        root.addView(bar,full(tight?40:50));
        ImageView logo=new ImageView(this);
        logo.setImageResource(R.drawable.ic_launcher);
        if(!tight) bar.addView(logo,new LinearLayout.LayoutParams(dp(36),dp(36)));
        TextView name=text("LarvaScan",compact?17:21,INK,true);
        name.setPadding(dp(6),0,0,0);
        if(tight) {name.setSingleLine();name.setText(sw>=640?"LarvaScan":"");name.setEllipsize(android.text.TextUtils.TruncateAt.END);}
        bar.addView(name,weight(tight?38:42));
        if(!tight && sw>=790) {
            TextView offline=text("LOCAL   /   0.9.6   ",11,MINT,true);
            bar.addView(offline);
        }
        strategy=button("Rápido",true,v->{
            fast=!fast;
            strategy.setText(fast?"Rápido":"Detalhado");
            paint(strategy,fast);
            averageLatency=0;
            message(fast?"Rápido · Só o modelo selecionado":"Detalhado · Análise completa da IJA");
            if(ready && enabled) {invalidateAnalysis();sample();}
        });
        strategy.setTextSize(compact?12:14);
        strategy.setPadding(dp(8),0,dp(8),0);
        bar.addView(strategy,gap());
        sound=getPreferences(0).getBoolean("sound",true);
        soundButton=button(sound?"Som ligado":"Sem som",sound,v->{
            sound=!sound;
            soundButton.setText(sound?"Som ligado":"Sem som");
            paint(soundButton,sound);
            getPreferences(0).edit().putBoolean("sound",sound).apply();
            if(!sound) alert.close();
        });
        bar.addView(soundButton,gap());
        filter=button("Filtro",false,v->{
            if(mode==Detector.CARS) {pause();VehicleBook.show(this);}
            else chooseFilter();
        });
        filter.setTextSize(compact?12:14);
        filter.setPadding(dp(9),0,dp(9),0);
        bar.addView(filter,gap());
        hasClips=hasOsClips();
        choose=button("Outro vídeo",false,v->{if(hasClips) pickClip();else pickVideo();});
        choose.setVisibility(View.GONE);bar.addView(choose,gap());
        Button live=button("Ao vivo",false,v->liveDialog());
        bar.addView(live,gap());
        if(compact) for(Button b:new Button[]{live,soundButton,choose,filter}) {
            b.setTextSize(12);b.setPadding(dp(5),0,dp(5),0);
        }

        LinearLayout chips=row();modeRow=chips;
        root.addView(chips,full(tight?39:44));
        if(!tight && sw>=795) chips.addView(text("MODELO    ",11,MUTED,true));
        for(int index=0;index<Detector.DISPLAY_ORDER.length;index++) {
            final int i=Detector.DISPLAY_ORDER[index];
            if(tight && (i==Detector.NEAR || i==Detector.SHALLOW || i==Detector.FACES)) continue;
            final int k=i;
            stages[i]=button(Detector.TITLES[i],false,v->select(k));
            stages[i].setTextSize(sw<510?12:14);
            stages[i].setSingleLine();
            stages[i].setPadding(0,0,0,0);
            LinearLayout.LayoutParams p=weight(37);
            p.weight=tight?1:i==1?1.5f:i==2?1.2f:1;
            p.rightMargin=dp(tight?4:index==stages.length-1?0:5);
            stageStyle(stages[i]);
            chips.addView(stages[i],p);
        }
        if(tight) {
            extra=button("Mais ▾",false,v->chooseExtra());
            extra.setTextSize(12);extra.setSingleLine();extra.setPadding(0,0,0,0);stageStyle(extra);
            LinearLayout.LayoutParams ep=weight(37);ep.weight=1.25f;chips.addView(extra,ep);
        }
        canvas=new FrameLayout(this);
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,0,1);
        p.topMargin=dp(tight?1:5);p.bottomMargin=dp(tight?1:4);root.addView(canvas,p);
        canvas.setBackgroundColor(0xff06141b);
        welcome=new LinearLayout(this);welcome.setOrientation(LinearLayout.VERTICAL);
        welcome.setGravity(Gravity.CENTER);
        TextView title=text("Filmagens do drone",compact?17:22,INK,true);
        welcome.addView(title);
        detail=text("",compact?12:15,MUTED,false);
        detail.setGravity(Gravity.CENTER);detail.setPadding(0,dp(4),0,dp(12));
        welcome.addView(detail);
        LinearLayout files=row();
        files.addView(button("Abrir vídeo",true,v->pickVideo()),new LinearLayout.LayoutParams(-2,dp(42)));
        if(hasClips) files.addView(button("Vídeos de OS",false,v->pickClip()),gap());
        if(hasClips) files.addView(button("Testar IA",false,v->{
            if(modelCheck!=null) modelCheck.close();
            modelCheck=new ModelCheck(this,fast);
            modelCheck.open();
        }),gap());
        if(tight) for(int i=0;i<files.getChildCount();i++) {
            Button b=(Button)files.getChildAt(i);
            b.setTextSize(13);b.setPadding(dp(9),0,dp(9),0);
        }
        welcome.addView(files);
        canvas.addView(welcome,new FrameLayout.LayoutParams(-1,-1));

        transport=row();root.addView(transport,full(tight?39:42));
        speedButton=button("1×",false,v->chooseSpeed());
        speedButton.setPadding(0,0,0,0);
        toggle=button("Pausar",false,v->{
            if(playing) pause();
            else if(ready) {
                if(position>=duration) invalidateAnalysis();
                play();
            }
        });
        toggle.setPadding(0,0,0,0);
        transport.addView(toggle,new LinearLayout.LayoutParams(dp(tight?74:88),dp(38)));
        ai=button("Ligar IA",false,v->{
            if(!initialized) {beginAnalysis();return;}
            enabled=!enabled;
            mark(enabled?"IA de "+Detector.TITLES[mode]:"vídeo");
            invalidateAnalysis();
            updateAiButton();
            if(enabled) {
                message("Iniciando IA…");sample();
            } else {
                if(rateIndex>=AUTO) {averageLatency=0;applyRate(1f);}
                message("Só vídeo   ·   Toque em Ligar IA para analisar.");releaseAnalyzer();
            }
        });
        ai.setPadding(0,0,0,0);
        LinearLayout.LayoutParams ap=new LinearLayout.LayoutParams(dp(tight?82:104),dp(38));
        ap.leftMargin=dp(6);transport.addView(ai,ap);
        reference=button("Ir a 8 s",false,v->{
            if(!ready) return;
            scrubbing=true;
            pause();
            scrubbing=false;
            if(!ready) return;
            invalidateAnalysis();
            toggle.setText("Continuar");
            video.seek(8000);
            if(!enabled) message("Ponto de referência da OS. Selecione Larvas e toque em Ligar IA.");
        });
        reference.setPadding(dp(6),0,dp(6),0);
        reference.setVisibility(View.GONE);
        transport.addView(reference,gap());
        LinearLayout.LayoutParams speedSize=new LinearLayout.LayoutParams(dp(tight?53:64),dp(38));
        speedSize.leftMargin=dp(5);transport.addView(speedButton,speedSize);
        seek=new SeekBar(this);
        seek.setProgressTintList(android.content.res.ColorStateList.valueOf(MINT));
        seek.setThumbTintList(android.content.res.ColorStateList.valueOf(MINT));
        transport.addView(seek,weight(42));
        if(tight) for(Button b:new Button[]{toggle,ai,reference}) {b.setTextSize(12);b.setSingleLine();}
        time=text("",tight?11:13,MUTED,true);transport.addView(time);
        transport.setVisibility(View.GONE);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onStartTrackingTouch(SeekBar s) {scrubbing=true;pause();invalidateAnalysis();}
            public void onProgressChanged(SeekBar s,int value,boolean user) {
                if(user) time.setText(clock(value)+" / "+clock(duration));
            }
            public void onStopTrackingTouch(SeekBar s) {
                scrubbing=false;
                if(ready) {
                    invalidateAnalysis();
                    toggle.setText("Continuar");
                    video.seek(s.getProgress());
                }
            }
        });
        status=text("",compact?11:14,MUTED,false);
        LinearLayout foot=row();
        status.setMaxLines(2);status.setEllipsize(android.text.TextUtils.TruncateAt.END);foot.addView(status,weight(tight?35:40));
        review=button("Ver detecção",true,v->reviewFrame());
        if(tight) {review.setTextSize(12);review.setPadding(dp(6),0,dp(6),0);}
        review.setVisibility(View.GONE);
        foot.addView(review,gap());
        root.addView(foot,full(tight?36:42));
        select(Detector.WATER);
        String previous=getPreferences(0).getString("active",null);
        if(previous!=null) {
            message("Última sessão interrompida em "+previous+". A IA começa desligada.");
            mark(null);
        }
        handleOpen(getIntent());
    }

    private void mark(String phase) {
        SharedPreferences.Editor e=getPreferences(0).edit();
        if(phase==null) e.remove("active"); else e.putString("active",phase);
        e.apply();
    }
    private void handleOpen(Intent i) {
        if(i!=null && Intent.ACTION_VIEW.equals(i.getAction()) && i.getData()!=null
                && "content".equals(i.getData().getScheme())) load(i.getData());
    }
    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);setIntent(intent);handleOpen(intent);
    }

    private void chooseSpeed() {
        new AlertDialog.Builder(this).setTitle("Velocidade do vídeo")
            .setSingleChoiceItems(SPEED_LABELS,rateIndex,(dialog,index)->{
                dialog.dismiss();
                if(!ready || index==rateIndex) return;
                rateIndex=index;
                invalidateAnalysis();
                applyRate(index>=AUTO?adaptiveRate(enabled?averageLatency:0,1f):SPEEDS[index]);
                if(!playing) sample();
            }).setNegativeButton("Cancelar",null).show();
    }
    private float adaptiveRate(long latency,float current) {
        return SpeedDecoder.adaptive(rateIndex==SYNC?latency*3:latency,current);
    }
    private void applyRate(float speed) {
        speedButton.setText(rateIndex==SYNC?"Quadros":rateIndex==AUTO?"Auto":SPEED_LABELS[rateIndex]);
        speedButton.setTextSize(rateIndex==SYNC?12:14);
        if(speed!=currentRate) {
            currentRate=speed;
            video.speed(speed);
        }
    }
    private void chooseFilter() {
        new AlertDialog.Builder(this).setTitle("Marcações de água")
            .setSingleChoiceItems(FILTERS,waterFilter,(dialog,index)->{
                waterFilter=index;
                dialog.dismiss();
                select(Detector.WATER);
            }).setNegativeButton("Cancelar",null).show();
    }

    private void select(int chosen) {
        clearDetection();
        releaseVehicles();
        mode=chosen;averageLatency=0;
        strategy.setVisibility(Detector.directOnnx(mode)?View.GONE:View.VISIBLE);
        soundButton.setVisibility(mode==Detector.LARVAE?View.VISIBLE:View.GONE);
        for(int i=0;i<stages.length;i++) if(stages[i]!=null) stages[i].setSelected(i==mode);
        if(extra!=null) {
            extra.setSelected(stages[mode]==null);
            extra.setText(stages[mode]==null?Detector.TITLES[mode]+" ▾":"Mais ▾");
        }
        filter.setVisibility(mode==Detector.WATER || mode==Detector.CARS?View.VISIBLE:View.GONE);
        filter.setText(mode==Detector.CARS?"Registros":FILTERS[waterFilter]+" ▾");
        String guide;
        switch(mode) {
            case Detector.WATER:
                guide=waterFilter==Detector.BOTH?"Azul para água visível. Amarelo para possíveis recipientes.":
                    waterFilter==Detector.WATER_ONLY?"Marque áreas de água visível na primeira passagem.":
                    "Procure recipientes ou estruturas que podem acumular água.";
                break;
            case Detector.LARVAE: guide="Use uma imagem bem próxima e focada da superfície da água.";break;
            case Detector.CARS: guide="Carros e caminhões em verde. Placas e sugestões ficam em Registros.";break;
            case Detector.NEAR: guide="Analise a água durante a aproximação da câmera.";break;
            case Detector.SHALLOW: guide="Analise superfícies rasas em tomadas próximas.";break;
            default: guide=Detector.TITLES[mode]+" por quadro, sem identificar pessoas.";
        }
        detail.setText(guide);
        // Browsing modes alone cannot open a file, load a network or start a service.
        if(!ready) {
            if(!loading) message("Abra uma filmagem ou toque em Ao vivo. As marcações exigem revisão.");
            return;
        }
        invalidateAnalysis();
        processed=0;
        if(!enabled) {message(Detector.TITLES[mode]+"   ·   Toque em "+(initialized?"Ligar IA":"Tentar IA")+".");return;}
        mark("IA de "+Detector.TITLES[mode]);
        message("Mudando para "+Detector.TITLES[mode]+"…");
        // Coalesce rapid taps. Keep the player, its position and the paused/playing state.
        switchingUntil=SystemClock.uptimeMillis()+220;
        ui.postDelayed(resample,220);
    }

    private boolean hasOsClips() {
        try {
            String[] names=getAssets().list("os");
            if(names==null || names.length!=VideoReader.ORDERS.length) return false;
            for(int os:VideoReader.ORDERS)
                if(!java.util.Arrays.asList(names).contains("os-"+os+".mp4")) return false;
            return true;
        } catch(java.io.IOException e) {return false;}
    }
    private void pickClip() {
        pause();
        String[] labels={"OS 5237   ·   Reservatório azul","OS 6604   ·   Caixa-d’água",
                         "OS 6920   ·   Canaleta","Escolher outro arquivo…"};
        new AlertDialog.Builder(this).setTitle("Vídeos de OS   ·   12 segundos")
            .setItems(labels,(dialog,index)->{
                if(index==VideoReader.ORDERS.length) pickVideo();
                else load(null,index);
            }).setNegativeButton("Cancelar",null).show();
    }

    private void pickVideo() {
        pause();
        Intent open=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("video/*")
            .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_LOCAL_ONLY,true)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {startActivityForResult(open,VIDEO);}
        catch(ActivityNotFoundException e) {
            open.setAction(Intent.ACTION_GET_CONTENT);
            try {startActivityForResult(open,VIDEO);}
            catch(ActivityNotFoundException ignored) {message("Use o Explorer e escolha Abrir com LarvaScan.");}
        }
    }

    private void liveDialog() {
        pause();
        AlertDialog.Builder dialog=new AlertDialog.Builder(this).setTitle("Teste ao vivo  ·  60 s")
            .setMessage("Após autorizar, aguarde o teste da tela aqui. Escolha o aplicativo da câmera quando a captura estiver pronta.\n\n"
                +"O Android pode compartilhar a tela inteira, inclusive notificações. As imagens não são gravadas nem enviadas.\n\n"
                +(mode==Detector.CARS?"Em Carros, até 60 anotações de texto ficam no controle. Confira ou apague em Registros.\n\n":"")
                +"Teste em solo. Toque na notificação ou volte ao LarvaScan para parar.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Compartilhar tela",(d,b)->askConsent());
        if(Build.VERSION.SDK_INT>=23 && !Settings.canDrawOverlays(this)) {
            dialog.setNeutralButton("Permitir marcações",(d,b)->{
                try {startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,Uri.parse("package:"+getPackageName())));}
                catch(ActivityNotFoundException e) {message("Sobreposição indisponível. Consulte a notificação.");}
            });
        }
        dialog.show();
    }

    private void askConsent() {
        try {
            MediaProjectionManager mgr=(MediaProjectionManager)getSystemService(MEDIA_PROJECTION_SERVICE);
            if(mgr==null) {message("Este Android não oferece compartilhamento de tela.");return;}
            startActivityForResult(mgr.createScreenCaptureIntent(),LIVE);
        } catch(RuntimeException e) {
            message("O firmware não permite compartilhar a tela. Teste um vídeo gravado.");
        }
    }

    @Override protected void onActivityResult(int request,int code,Intent data) {
        super.onActivityResult(request,code,data);
        if(code!=RESULT_OK || data==null) {
            message("Ação cancelada. Nenhuma captura iniciada.");return;
        }
        if(request==VIDEO && data.getData()!=null) load(data.getData());
        if(request==LIVE) beginLive(data);
    }

    private void beginLive(Intent consent) {
        if(livePanel!=null || isFinishing() || isDestroyed()) return;
        reset();
        LiveService.cameraRequested=false;
        LiveService.lastReport=null;
        final int session=++liveSession;
        mark("teste de compartilhamento de tela");
        message("Compartilhamento autorizado. Verificando a captura…");
        showWaiting("Teste de tela","Aguardando a primeira imagem do CrystalSky…");
        ResultReceiver reply=new ResultReceiver(ui) {
            @Override protected void onReceiveResult(int state,Bundle details) {
                if(session!=liveSession || isDestroyed() || isFinishing()) return;
                ui.removeCallbacks(liveTimeout);
                if(state==LiveService.READY) {
                    if(!away && !switching) chooseCamera("Captura pronta · escolha a câmera");
                } else {
                    closeLivePanel();
                    showReport();
                }
            }
        };
        Intent live=new Intent(this,LiveService.class).putExtra("consent",consent)
            .putExtra("mode",mode).putExtra("fast",fast).putExtra("waterFilter",waterFilter).putExtra("reply",reply).putExtra("sound",sound);
        ui.postDelayed(liveTimeout,12000);
        try {
            ComponentName started=Build.VERSION.SDK_INT>=26?startForegroundService(live):startService(live);
            if(started==null) stopLive("T01 · O Android não iniciou a captura.");
        } catch(RuntimeException e) {stopLive("T01 · O sistema recusou o início da captura.");}
    }

    private AlertDialog.Builder livePrompt(String title) {
        if(livePanel!=null) livePanel.dismiss();
        return new AlertDialog.Builder(this).setTitle(title)
            .setOnCancelListener(d->stopLive("Compartilhamento cancelado."))
            .setNegativeButton("Parar",(d,b)->stopLive("Compartilhamento encerrado."));
    }
    private void showWaiting(String title,String info) {
        livePanel=livePrompt(title).setMessage(info).show();
    }
    private void chooseCamera(String title) {
        switching=false;
        message("Imagem recebida. A IA começa quando você abrir a câmera.");
        String[] choices={"Abrir DJI Pilot","Abrir DJI GO 4","Trocar manualmente"};
        livePanel=livePrompt(title).setItems(choices,(d,index)->{
            if(!resumed || livePanel!=d) return;
            Intent target=null;
            if(index!=2) {
                try {
                    target=getPackageManager().getLaunchIntentForPackage(index==0?"com.dji.industry.pilot":"dji.go.v4");
                } catch(RuntimeException ignored) {}
                if(target==null) {
                    chooseCamera("Aplicativo indisponível · tente a troca manual");
                    return;
                }
            }
            switching=true;
            showWaiting("Aguardando a câmera","Abra o DJI Pilot ou o DJI GO 4 pela lista de aplicativos. "
                +"A análise dura até 60 segundos. Volte ao LarvaScan para parar.");
            // Only the user's explicit selection can open another app.
            if(target!=null) {
                try {startActivity(target);}
                catch(RuntimeException e) {chooseCamera("Falha ao abrir · tente a troca manual");}
            }
        }).show();
    }
    private void closeLivePanel() {
        liveSession++;
        ui.removeCallbacks(liveTimeout);
        LiveService.cameraRequested=false;
        switching=false;away=false;
        if(livePanel!=null) {livePanel.dismiss();livePanel=null;}
        mark(null);
    }
    private void showReport() {
        if(LiveService.lastReport!=null) {
            message(LiveService.lastReport);
            LiveService.lastReport=null;
        }
    }
    private void stopLive(String info) {
        closeLivePanel();
        message(info);
        try {stopService(new Intent(this,LiveService.class));}
        catch(RuntimeException ignored) {}
        ui.postDelayed(this::showReport,250);
    }

    private void load(Uri uri) {load(uri,-1);}
    private void load(Uri uri,int clip) {
        reset();
        reference.setVisibility(clip>=0?View.VISIBLE:View.GONE);
        final int id=sourceId;
        loading=true;autoPlay=true;enabled=false;mark("abertura do vídeo");
        message("Abrindo vídeo local…");
        video=new VideoReader(this,new VideoReader.Listener() {
            public void prepared(int length) {
                if(id!=sourceId || ready) return;
                ready=true;loading=false;
                duration=length;position=0;processed=0;
                seek.setMax(duration-1);
                progress(0);
                transport.setVisibility(View.VISIBLE);
                beginAnalysis();
            }
            public void progress(int at) {
                if(id!=sourceId || scrubbing) return;
                position=at;
                seek.setProgress(Math.min(duration-1,at));
                time.setText(clock(at)+" / "+clock(duration));
            }
            public void frameAvailable() {
                if(id==sourceId && !scrubbing) {
                    if(playing && busy) framePending=true;
                    else sample();
                }
            }
            public void finished() {
                if(id!=sourceId) return;
                playing=false;toggle.setText("Repetir");
                // Let the last in-flight prediction reach the review panel, even at end of stream.
                ui.removeCallbacks(expire);
                framePending=false;
                if(!busy) {forceSample=true;sample();}
            }
            public void failed(String text) {
                if(id==sourceId) {reset();message(text);}
            }
        });
        choose.setVisibility(View.VISIBLE);
        video.setOnClickListener(v->{if(ready) expand(!expanded);});
        video.setContentDescription("Ampliar vídeo");
        canvas.addView(video,0,new FrameLayout.LayoutParams(-1,-1));
        welcome.setVisibility(View.GONE);
        if(clip>=0) video.openClip(clip);else video.open(uri);
    }
    private void lockPlayback(boolean lock) {
        toggle.setEnabled(!lock);seek.setEnabled(!lock);
        reference.setEnabled(!lock);speedButton.setEnabled(!lock);
        ai.setEnabled(!lock || !enabled);
        if(lock) {toggle.setText("Aguardar");ai.setText(enabled?"Carregando":"Tentar IA");}
    }
    private void beginAnalysis() {
        initialized=false;enabled=true;autoPlay=true;
        invalidateAnalysis();
        lockPlayback(true);
        mark("IA de "+Detector.TITLES[mode]);
        message("Carregando "+Detector.TITLES[mode]+" antes de iniciar o vídeo…");
        video.preview();
        sample();
    }
    private void recoverImage() {
        if(!decoderRetried) {
            decoderRetried=true;
            message("Tentando outro decodificador…");
            video.switchDecoder();
            ui.postDelayed(noImage,6500);
        } else disableAnalysis("I04 · O Android não entregou uma imagem. Use Testar IA na tela inicial.");
    }
    private void play() {
        if(!ready || !initialized) return;
        autoPlay=false;playing=true;toggle.setText("Pausar");
        ui.removeCallbacks(expire);
        video.overlay(null);
        video.start();
    }
    private void pause() {
        if(!ready || !playing) return;
        playing=false;video.pause();
        if(!ready) return;
        toggle.setText("Continuar");
        invalidateAnalysis();
        if(resumed && !scrubbing) sample();
    }
    private void updateAiButton() {
        ai.setText(enabled?"Desligar IA":"Ligar IA");
        paint(ai,enabled);
    }
    private void invalidateAnalysis() {
        generation++;
        nextAnalysis=0;forceSample=true;framePending=false;
        ui.removeCallbacks(slow);ui.removeCallbacks(expire);ui.removeCallbacks(resample);
        ui.removeCallbacks(noImage);
        waitingForFrame=false;switchingUntil=0;
        if(video!=null) video.overlay(null);
    }
    // Do not queue stale frames. One in-flight inference occupies the worker, never the player.
    private void sample() {
        if(!ready || !enabled || scrubbing || !resumed || busy) return;
        long now=SystemClock.uptimeMillis();
        if(now<switchingUntil || (!forceSample && (!playing || now<nextAnalysis))) return;
        requestedAt=now;
        busy=true;forceSample=false;framePending=false;nextAnalysis=now+(fast?FAST_GAP:DETAIL_GAP);
        final Bitmap image;
        try {image=mode==Detector.CARS && (vehicles==null || vehicles.ready())?video.vehicleSample():video.sample();}
        catch(RuntimeException | OutOfMemoryError problem) {
            disableAnalysis("I01 · A imagem não ficou disponível para a IA.");return;
        }
        if(image==null) {
            busy=false;forceSample=true;
            if(!waitingForFrame) {
                waitingForFrame=true;
                ui.postDelayed(noImage,3000);
            }
            return;
        }
        waitingForFrame=false;ui.removeCallbacks(noImage);
        sentFrame=image;
        if(client==null) client=new AnalysisClient(this,new AnalysisClient.Callback() {
            public void result(int job,int at,FrameAnalyzer.Result result) {deliver(job,at,result);}
            public void failure(String error) {disableAnalysis("I02 · "+error);}
        });
        ui.postDelayed(slow,2400);
        try {
            client.submit(generation,position,mode,mode==Detector.CARS?VehicleClient.preview(image):image,!playing,true,fast);
        } catch(RuntimeException | OutOfMemoryError problem) {disableAnalysis("I03 · Memória insuficiente para o quadro.");}
    }
    private void deliver(int job,int at,FrameAnalyzer.Result result) {
        Bitmap frame=sentFrame;
        sentFrame=null;
        busy=false;ui.removeCallbacks(slow);
        if(job!=generation) {if(forceSample) sample();return;}
        if(!ready || !enabled) return;
        result=result.filtered(waterFilter);
        if(mode==Detector.CARS && frame!=null && result.stage==mode && !result.boxes.isEmpty()) {
            if(vehicles==null) vehicles=new VehicleClient(this,s->{
                lastVehicle=s;vehicleUntil=SystemClock.uptimeMillis()+4500;
                message("Última leitura · "+s);
            });
            vehicles.offer(frame,result,"Vídeo "+clock(at));
        }
        processed++;
        if(frame!=null && !result.boxes.isEmpty() &&
                (!LarvaAlert.present(markedResult) || LarvaAlert.present(result))) {
            markedFrame=frame;markedResult=result;markedAt=at;
            review.setVisibility(View.VISIBLE);
        }
        boolean fresh=Math.abs(position-at)<(fast?400:900);
        ui.removeCallbacks(expire);
        boolean starting=!initialized;
        if(starting) {
            initialized=true;
            lockPlayback(false);updateAiButton();
            if(resumed && autoPlay) play();
            else toggle.setText("Continuar");
        }
        // Include capture and IPC in the playback budget, excluding model warm-up and paused frames.
        if(!starting && playing) {
            long delay=Math.max(1,SystemClock.uptimeMillis()-requestedAt);
            averageLatency=averageLatency==0?delay:(averageLatency*2+delay)/3;
            if(rateIndex>=AUTO && ready && video!=null)
                applyRate(adaptiveRate(averageLatency,currentRate));
        }
        if(!ready || video==null) return;
        if(rateIndex==SYNC && frame!=null) {
            video.synchronizedFrame(frame,result,clock(at));
            if(playing) ui.postDelayed(expire,Math.min(4500,Math.max(1500,averageLatency*2+350)));
        } else if(fresh) {
            video.overlay(result);
            if(playing) ui.postDelayed(expire,900);
        } else if(frame!=null && !result.boxes.isEmpty()) {
            video.delayed(frame,result,clock(at));
            ui.postDelayed(expire,2200);
        } else video.overlay(null);
        alert.update(result,sound);
        String label=result.label();
        String motor=client!=null && client.backup()?"Reserva":Detector.directOnnx(mode)?"ONNX":fast?"Rápido":"Detalhado";
        if(rateIndex>=AUTO) motor+=" · "+Float.toString(currentRate).replace('.',',')+"×";
        if(mode==Detector.CARS && SystemClock.uptimeMillis()<vehicleUntil)
            message(label+" · Última leitura · "+lastVehicle);
        else if(tight) message(Detector.TITLES[mode]+" · "+label+(fresh?"":" · "+clock(at)));
        else message(motor+" · "+Detector.TITLES[mode]+" · "+label+" · "+processed+
            (processed==1?" análise":" análises")+(fresh?"":" · "+clock(at)));
        // Take a new snapshot of the current texture, never one that waited in a queue.
        if(framePending && playing && fast && position<duration) sample();
    }
    private void clearDetection() {
        if(reviewPanel!=null) {reviewPanel.dismiss();reviewPanel=null;}
        markedFrame=null;markedResult=null;
        review.setVisibility(View.GONE);
    }
    private void reviewFrame() {
        if(!ready || markedFrame==null || markedResult==null || markedFrame.isRecycled()) return;
        scrubbing=true;pause();scrubbing=false;
        if(!ready || markedFrame==null) return;
        ScanView view=new ScanView(this,false);
        view.show(markedFrame,markedResult,Detector.TITLES[markedResult.stage]+"  ·  "+clock(markedAt));
        reviewPanel=new AlertDialog.Builder(this).setView(view)
            .setPositiveButton("Fechar",null).show();
        reviewPanel.getWindow().setLayout(WindowManager.LayoutParams.MATCH_PARENT,WindowManager.LayoutParams.MATCH_PARENT);
    }
    private void disableAnalysis(String reason) {
        if(!ready) return;
        enabled=false;
        if(playing) pause();
        if(!ready) return;
        initialized=false;autoPlay=false;
        invalidateAnalysis();releaseAnalyzer();lockPlayback(true);
        mark(null);
        message(reason+"   ·   Toque em Tentar IA.");
    }
    private void releaseAnalyzer() {
        releaseVehicles();
        if(client!=null) {client.close();client=null;}
        busy=false;sentFrame=null;
        clearDetection();
        ui.removeCallbacks(slow);
    }
    private void message(String value) {status.setText(value);}
    private void reset() {
        expand(false);
        sourceId++;invalidateAnalysis();mark(null);
        choose.setVisibility(View.GONE);autoPlay=false;enabled=false;
        ready=false;playing=false;loading=false;scrubbing=false;
        initialized=false;decoderRetried=false;rateIndex=2;currentRate=1f;averageLatency=0;speedButton.setTextSize(14);speedButton.setText("1×");alert.close();
        if(video!=null) {
            video.close();canvas.removeView(video);video=null;
        }
        welcome.setVisibility(View.VISIBLE);transport.setVisibility(View.GONE);
        releaseAnalyzer();
    }
    @Override public void onBackPressed() {
        if(expanded) expand(false);
        else if (ready || loading) {reset();select(mode);}
        else super.onBackPressed();
    }
    @Override protected void onStart() {
        super.onStart();
        LiveService.cameraRequested=false;
        if(away) stopLive("Você voltou ao LarvaScan. Encerrando análise.");
        if(livePanel==null) showReport();
    }
    @Override protected void onResume() {
        super.onResume();resumed=true;
        if(ready && autoPlay) {if(initialized) play();else sample();}
        if(ready) mark(enabled?"IA de "+Detector.TITLES[mode]:"vídeo");
    }
    @Override public void onTrimMemory(int level) {
        super.onTrimMemory(level);
        if(enabled && (level==TRIM_MEMORY_RUNNING_CRITICAL || level==TRIM_MEMORY_RUNNING_LOW
                || level>=TRIM_MEMORY_BACKGROUND)) disableAnalysis("I03 · O Android sinalizou pouca memória.");
    }
    @Override protected void onStop() {
        if(livePanel!=null) {
            if(switching) {away=true;LiveService.cameraRequested=true;}
            else stopLive("Captura cancelada antes de escolher a câmera.");
        }
        if(modelCheck!=null) {modelCheck.close();modelCheck=null;}
        if(enabled) disableAnalysis("Pausada em segundo plano.");
        mark(null);
        super.onStop();
    }
    @Override protected void onPause() {resumed=false;pause();super.onPause();}
    @Override protected void onDestroy() {
        if(livePanel!=null) stopLive("Captura encerrada.");
        if(modelCheck!=null) modelCheck.close();
        reset();ui.removeCallbacksAndMessages(null);super.onDestroy();
    }

    private String clock(int ms) {return String.format(Locale.ROOT,"%02d:%02d.%d",ms/60000,(ms/1000)%60,(ms/100)%10);}
    private int dp(int n){return Math.round(getResources().getDisplayMetrics().density*n);}
    private LinearLayout row() {
        LinearLayout l=new LinearLayout(this);l.setGravity(Gravity.CENTER_VERTICAL);return l;
    }
    private LinearLayout.LayoutParams full(int h) {return new LinearLayout.LayoutParams(-1,dp(h));}
    private LinearLayout.LayoutParams weight(int h) {return new LinearLayout.LayoutParams(0,dp(h),1);}
    private LinearLayout.LayoutParams gap() {
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-2,dp(tight?36:41));p.leftMargin=dp(tight?4:6);return p;
    }
    private TextView text(String s,float size,int color,boolean bold) {
        TextView v=new TextView(this);v.setText(s);v.setTextColor(color);v.setTextSize(size);
        v.setGravity(Gravity.CENTER_VERTICAL);
        if(bold) v.setTypeface(Typeface.DEFAULT_BOLD);
        return v;
    }
    private void stageStyle(Button b) {
        int[] selected={android.R.attr.state_selected};
        int[] normal={};
        android.graphics.drawable.StateListDrawable bg=new android.graphics.drawable.StateListDrawable();
        for(int i=0;i<2;i++) {
            GradientDrawable pill=new GradientDrawable();
            pill.setCornerRadius(dp(8));pill.setColor(i==0?MINT:PANEL);
            bg.addState(i==0?selected:normal,pill);
        }
        b.setBackground(bg);
        b.setTextColor(new android.content.res.ColorStateList(new int[][]{selected,normal},new int[]{BG,INK}));
    }
    private void paint(Button b,boolean primary) {
        GradientDrawable bg=new GradientDrawable();bg.setCornerRadius(dp(8));
        bg.setColor(primary?MINT:PANEL);b.setBackground(bg);b.setTextColor(primary?BG:INK);
    }
    private Button button(String label,boolean primary,View.OnClickListener action) {
        Button v=new Button(this);
        v.setAllCaps(false);v.setSingleLine();v.setTypeface(Typeface.DEFAULT_BOLD);v.setTextSize(14);
        v.setText(label);v.setMinHeight(0);v.setMinWidth(0);v.setMinimumWidth(0);v.setMinimumHeight(0);
        v.setPadding(dp(14),0,dp(14),0);v.setGravity(Gravity.CENTER);
        v.setOnClickListener(action);paint(v,primary);return v;
    }
}
