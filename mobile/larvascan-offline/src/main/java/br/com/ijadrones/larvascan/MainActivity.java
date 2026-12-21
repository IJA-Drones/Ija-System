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
import static br.com.ijadrones.larvascan.ScanStyle.*;

public final class MainActivity extends Activity {
    private static final int VIDEO=11, LIVE=12, OVERLAY_SETTINGS=14;
    private final FaceSetup faceSetup=new FaceSetup(this);
    private FaceSearch faceSearch;
    private MatchReport faceReports=new MatchReport();
    private PlateSearch plateSearch;
    private boolean plateSound;
    private long sentSerial;
    private Button reports,plateButton;
    private boolean pickingSource;
    private static final long FAST_GAP=100, DETAIL_GAP=700;
    private boolean fast=true,framePending,aerial=true;
    private enum PeopleMode {
        AUTO("Auto"), VERTICAL("Vertical"), AERIAL("Aéreo"), LIGHT("Leve");
        final String label;
        PeopleMode(String label) {this.label=label;}
    }
    private PeopleMode peopleMode=PeopleMode.AUTO;
    private Button strategy,extra;
    private boolean tight,expanded,inPlayer,revealMode;
    private int dockIndex;
    private LinearLayout root,header,brand,modeRow,files;
    private ScrollView rail;
    private TextView current,title,local,version;
    private Button back,fullscreen,live;
    private void expand(boolean state) {
        expanded=state;
        header.setVisibility(state?View.GONE:View.VISIBLE);
        rail.setVisibility(inPlayer && !state?View.VISIBLE:View.GONE);
        String label=state?"Mostrar controles":"Ampliar vídeo";
        fullscreen.setContentDescription(label);
        icon(fullscreen,state?R.drawable.ic_collapse:R.drawable.ic_expand,20,false);
        fullscreen.setCompoundDrawablePadding(0);
        if(video!=null) video.setContentDescription(label);
    }
    private VehicleClient vehicles;
    private ImageView vehicleThumb;
    private String carCount="";
    private boolean sentVehicleFrame;
    private void releaseVehicles() {
        if(vehicles!=null) vehicles.close();
        vehicles=null;
        if(vehicleThumb!=null) {
            vehicleThumb.setImageDrawable(null);
            vehicleThumb.setVisibility(View.GONE);
        }
        carCount="";
    }
    private void vehicleUpdate(String text) {
        VehicleClient.Reading item=vehicles.latest();
        if(item==null) vehicleThumb.setImageDrawable(null);
        else vehicleThumb.setImageBitmap(item.crop);
        vehicleThumb.setVisibility(item==null?View.GONE:View.VISIBLE);
        if(item!=null) {
            if(item.target && plateSound) alert.beep();
            showReading(item);
        }
        else message(text.isEmpty()?carCount:text);
    }
    private void showReading(VehicleClient.Reading item) {
        message(item.title()+(item.target?" · Confira a leitura":"")+"\nRecorte · "+item.source+"    /    "+carCount);
    }
    private void resetReviewPosition() {
        if(!Detector.nano(mode) && faceSearch==null) return;
        if(mode==Detector.CARS) releaseVehicles();
        clearDetection();
        message(Detector.TITLES[mode]);
    }
    private void chooseExtra() {
        int[] options={Detector.NEAR,Detector.SHALLOW,Detector.FACES};
        String[] titles={Detector.TITLES[options[0]],Detector.TITLES[options[1]],Detector.TITLES[options[2]]};
        new AlertDialog.Builder(this).setTitle("Outros modos").setItems(titles,(d,i)->chooseMode(options[i]))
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
    private long searchedFrame=-1;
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
    private LinearLayout transport;
    private FrameLayout canvas,welcome;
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
    private LiveSetup.Grant pendingGrant;
    private boolean previewOnly;
    private final Runnable liveTimeout=()->stopLive("T01 · O monitor não respondeu à solicitação de captura.");

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        int sw=getResources().getConfiguration().screenWidthDp;
        int sh=getResources().getConfiguration().screenHeightDp;
        tight=sw<730 || sh<390;
        root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad=dp(tight?8:16);
        root.setBackgroundColor(BG);
        root.setPadding(pad,0,pad,0);
        setContentView(root);
        hasClips=hasOsClips();
        buildHeader();
        buildHome(sw);
        buildPlayback();
        showPlayer(false);
        select(Detector.WATER);
        String previous=getPreferences(0).getString("active",null);
        if(previous!=null) {
            message("Última sessão interrompida em "+previous+". A IA começa desligada.");
            mark(null);
        }
        ReportSync.kick(this,this::updateReportButton);
        handleOpen(getIntent());
    }

    private void updateReportButton() {
        if(isFinishing() || isDestroyed() || reports==null) return;
        boolean linked=ReportSync.linked(this);
        reports.setTextColor(linked?MINT:INK);
        reports.setContentDescription(linked?"Relatos · controle vinculado ao Agro":"Relatos · vincular ao Agro");
        if(!tight) icon(reports,R.drawable.ic_reports,18,false);
    }

    private void buildHeader() {
        header=row();
        root.addView(header,full(tight?50:68));
        brand=row();
        ImageView logo=new ImageView(this);
        logo.setImageResource(R.drawable.ic_status);
        brand.addView(logo,new LinearLayout.LayoutParams(dp(tight?36:51),dp(tight?40:56)));
        TextView name=text("IJA Drones",tight?18:23,INK,true);
        name.setSingleLine();
        name.setPadding(dp(tight?6:10),0,0,0);
        brand.addView(name);
        header.addView(brand,weight(tight?46:62));
        back=iconButton("Voltar ao início",R.drawable.ic_back,v->{
            reset();
            select(mode);
        });
        header.addView(back,new LinearLayout.LayoutParams(dp(42),dp(42)));
        current=text("",tight?14:18,INK,true);
        current.setSingleLine();
        current.setEllipsize(android.text.TextUtils.TruncateAt.END);
        current.setPadding(dp(10),0,0,0);
        header.addView(current,weight(44));
        local=text("IA embarcada",13,MINT,true);
        GradientDrawable dot=surface(local,MINT,0,4);
        dot.setBounds(0,0,dp(7),dp(7));
        local.setCompoundDrawables(dot,null,null,null);
        local.setCompoundDrawablePadding(dp(7));
        local.setPadding(0,0,dp(12),0);
        header.addView(local);
        reports=button("Relatos",false,v->ReportSync.show(this,this::updateReportButton));
        updateReportButton();
        header.addView(reports,gap());
        strategy=button("Rápido",false,v->{
            if(Detector.nano(mode)) {
                if(mode==Detector.PEOPLE) {
                    PeopleMode[] modes=PeopleMode.values();
                    peopleMode=modes[(peopleMode.ordinal()+1)%modes.length];
                } else aerial=!aerial;
                if(ready && enabled) {
                    invalidateAnalysis();
                    releaseAnalyzer();
                }
                averageLatency=0;
                updateStrategy();
                message(useAutoPeople()?"Auto · A IA escolhe o perfil para a imagem":
                        !useAerial()?"Leve · Menor uso de processamento":useVertical()?
                        "Vertical · Câmera apontada para baixo":mode==Detector.PEOPLE?
                        "Aéreo · Para imagens inclinadas":"Aéreo · Para carros vistos de cima");
                if(ready && enabled) sample();
                return;
            }
            fast=!fast;
            updateStrategy();
            averageLatency=0;
            message(fast?"Rápido · Só o modelo selecionado":"Detalhado · Análise completa da IJA");
            if(ready && enabled) {invalidateAnalysis();sample();}
        });

        header.addView(strategy,gap());
        sound=getPreferences(0).getBoolean("sound",true);
        soundButton=button(sound?"Som ligado":"Sem som",sound,v->{
            sound=!sound;
            soundButton.setText(sound?"Som ligado":"Sem som");
            paint(soundButton,sound);
            getPreferences(0).edit().putBoolean("sound",sound).apply();
            if(!sound) alert.close();
        });
        header.addView(soundButton,gap());
        filter=button("Filtro",false,v->{
            if(mode==Detector.FACES) {
                if(faceSearch!=null) {
                    endSearch();
                    select(Detector.FACES);
                    message("Busca encerrada. Referência removida.");
                } else {
                    pause();
                    faceSetup.offer(this::startSearch,null);
                }
            } else if(mode==Detector.CARS) {pause();VehicleBook.show(this);}
            else chooseFilter();
        });

        header.addView(filter,gap());
        plateButton=button("Buscar placa",false,v->{
            pause();
            if(plateSearch!=null) {
                endPlateSearch();
                select(Detector.CARS);
                message("Busca encerrada. Placa removida.");
            } else PlateSetup.show(this,sound,this::startPlateSearch);
        });
        header.addView(plateButton,gap());
        choose=button("Outro vídeo",false,v->chooseSource(()->{if(hasClips) pickClip();else pickVideo();}));
        header.addView(choose,gap());
        if(!tight) icon(choose,R.drawable.ic_folder,18,false);
        for(Button b:new Button[]{reports,strategy,soundButton,filter,plateButton,choose}) {
            b.setTextSize(tight?12:14);
            b.setPadding(dp(tight?7:13),0,dp(tight?7:13),0);
        }
    }

    private void buildHome(int sw) {
        LinearLayout middle=row();
        root.addView(middle,new LinearLayout.LayoutParams(-1,0,1));
        rail=new ScrollView(this);
        rail.setFillViewport(true);
        rail.setScrollBarStyle(View.SCROLLBARS_OUTSIDE_OVERLAY);
        rail.setPadding(0,0,dp(4),0);
        // Keep the selected mode in view when a very short screen needs scrolling.
        rail.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{
            if(b-t==ob-ot && !revealMode) return;
            revealMode=false;
            Button active=stages[mode]!=null?stages[mode]:extra;
            rail.scrollTo(0,Math.max(0,active.getBottom()-v.getHeight()));
        });
        LinearLayout.LayoutParams side=new LinearLayout.LayoutParams(dp(tight?118:154),-1);
        side.rightMargin=dp(tight?6:10);
        middle.addView(rail,side);
        canvas=new FrameLayout(this);
        canvas.setBackgroundColor(0xff050c13);
        middle.addView(canvas,new LinearLayout.LayoutParams(0,-1,1));
        welcome=new FrameLayout(this);
        welcome.setBackground(surface(welcome,0xff101e2c,0,tight?12:18));
        welcome.setClipToOutline(true);
        welcome.addView(new SurveyBackdrop(this),new FrameLayout.LayoutParams(-1,-1));
        TextView kicker=text("MODO SELECIONADO",12,MINT,true);
        ScrollView scroll=new ScrollView(this) {
            @Override protected void onMeasure(int width,int height) {
                int space=MeasureSpec.getSize(height);
                // Keep both sources within one tap even with Android's system bars visible.
                kicker.setVisibility(!tight && space>=dp(204)?VISIBLE:GONE);
                detail.setVisibility(space>=dp(tight?130:175)?VISIBLE:GONE);
                super.onMeasure(width,height);
            }
        };
        scroll.setFillViewport(true);
        LinearLayout intro=new LinearLayout(this);
        intro.setOrientation(LinearLayout.VERTICAL);
        intro.setGravity(Gravity.CENTER_VERTICAL);
        int inset=dp(tight?14:30);
        intro.setPadding(inset,dp(5),0,dp(5));
        kicker.setLetterSpacing(.13f);
        icon(kicker,R.drawable.ic_target,17,false);
        intro.addView(kicker);
        title=text("",tight?23:sw>=900?39:32,INK,true);
        title.setLetterSpacing(-.025f);
        title.setPadding(0,dp(tight?0:6),0,0);
        intro.addView(title);
        detail=text("",tight?13:16,0xffc5d7e5,false);
        detail.setLineSpacing(dp(2),1);
        detail.setPadding(0,dp(tight?3:7),0,dp(tight?10:22));
        intro.addView(detail);
        files=row();
        live=button("Ao vivo",true,v->chooseSource(this::liveDialog));
        Button open=button("Abrir vídeo",false,v->chooseSource(this::pickVideo));
        for(Button b:new Button[]{live,open}) {
            LinearLayout.LayoutParams size=new LinearLayout.LayoutParams(-2,dp(tight?42:52));
            if(b==open) size.leftMargin=dp(tight?7:12);
            files.addView(b,size);
            sourceStyle(b,b==live);
        }
        intro.addView(files);
        if(hasClips) {
            LinearLayout internal=row();
            internal.setPadding(0,dp(7),0,0);
            internal.addView(button("Vídeos de OS",false,v->chooseSource(this::pickClip)),new LinearLayout.LayoutParams(-2,dp(42)));
            internal.addView(button("Testar IA",false,v->{
                if(modelCheck!=null) modelCheck.close();
                modelCheck=new ModelCheck(this,fast);
                modelCheck.open();
            }),gap());
            intro.addView(internal);
        }
        scroll.addView(intro,new ScrollView.LayoutParams(-1,-2));
        welcome.addView(scroll,new FrameLayout.LayoutParams(dp((int)(sw*.49f)),-1));
        canvas.addView(welcome,new FrameLayout.LayoutParams(-1,-1));

        modeRow=row();
        for(int i:Detector.DISPLAY_ORDER) {
            if(sw<730 && (i==Detector.NEAR || i==Detector.SHALLOW || i==Detector.FACES)) continue;
            stages[i]=button(Detector.TITLES[i],false,v->chooseMode(i));
            stages[i].setTag(i);
            modeRow.addView(stages[i]);
        }
        if(sw<730) {
            extra=button("Mais ▾",false,v->chooseExtra());
            extra.setTag(-1);
            modeRow.addView(extra);
        }
        dockIndex=root.getChildCount();
        dockModes(false);
    }

    private void sourceStyle(Button b,boolean camera) {
        paint(b,camera);
        b.setTextSize(tight?14:16);
        int pad=dp(tight?13:21);
        b.setPadding(pad,0,pad,0);
        icon(b,camera?R.drawable.ic_live:R.drawable.ic_folder,tight?18:21,false);
    }

    // Only move the controls. The TextureView must remain attached throughout playback.
    private void dockModes(boolean side) {
        if(modeRow.getParent()!=null) ((ViewGroup)modeRow.getParent()).removeView(modeRow);
        modeRow.setOrientation(side?LinearLayout.VERTICAL:LinearLayout.HORIZONTAL);
        int spacing=dp(tight?5:8);
        for(int i=0;i<modeRow.getChildCount();i++) {
            Button b=(Button)modeRow.getChildAt(i);
            int stage=(int)b.getTag();
            ScanStyle.mode(b,stage,side,tight);
            LinearLayout.LayoutParams p=side?new LinearLayout.LayoutParams(-1,dp(38),1):weight(tight?44:76);
            if(!side && stage==Detector.NEAR) p.weight=1.18f;
            if(!side && b==extra) p.weight=1.25f;
            if(i>0) {
                if(side) p.topMargin=dp(4); else p.leftMargin=spacing;
            }
            b.setLayoutParams(p);
        }
        if(side) {
            revealMode=true;
            rail.addView(modeRow,new ScrollView.LayoutParams(-1,-2));
        } else {
            LinearLayout.LayoutParams strip=full(tight?44:76);
            strip.topMargin=dp(tight?7:12);
            root.addView(modeRow,dockIndex,strip);
        }
    }

    private void showPlayer(boolean show) {
        if(inPlayer!=show) {
            inPlayer=show;
            dockModes(show);
            ((ViewGroup)live.getParent()).removeView(live);
            if(show) {
                paint(live,false);
                live.setTextSize(tight?12:14);
                int pad=dp(tight?7:12);
                live.setPadding(pad,0,pad,0);
                if(tight) live.setCompoundDrawables(null,null,null,null);
                else icon(live,R.drawable.ic_live,18,false);
                header.addView(live,gap());
            } else {
                sourceStyle(live,true);
                files.addView(live,0,new LinearLayout.LayoutParams(-2,dp(tight?42:52)));
            }
        }
        int home=show?View.GONE:View.VISIBLE;
        int player=show?View.VISIBLE:View.GONE;
        header.setLayoutParams(full(tight?50:show?52:68));
        brand.setVisibility(home);
        reports.setVisibility(home);
        if(!show) updateReportButton();
        local.setVisibility(tight || mode==Detector.CARS?View.GONE:home);
        welcome.setVisibility(home);
        version.setVisibility(home);
        current.setVisibility(player);
        back.setVisibility(player);
        choose.setVisibility(player);
        if(!show) transport.setVisibility(View.GONE);
        expand(false);
    }

    private void buildPlayback() {
        transport=row();root.addView(transport,full(tight?46:48));
        speedButton=button("1×",false,v->chooseSpeed());
        speedButton.setContentDescription("Velocidade do vídeo 1×");
        speedButton.setPadding(0,0,0,0);
        toggle=button("Pausar",false,v->{
            if(playing) pause();
            else if(ready) {
                if(position>=duration) {invalidateAnalysis();resetReviewPosition();}
                play();
            }
        });
        toggle.setPadding(0,0,0,0);
        transport.addView(toggle,new LinearLayout.LayoutParams(dp(tight?73:99),dp(tight?40:44)));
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
                endSearch();
                message("Só vídeo   ·   Toque em Ligar IA para analisar.");releaseAnalyzer();
            }
        });
        ai.setPadding(0,0,0,0);
        LinearLayout.LayoutParams ap=new LinearLayout.LayoutParams(dp(tight?80:108),dp(tight?40:44));
        ap.leftMargin=dp(6);transport.addView(ai,ap);
        reference=button("Ir a 8 s",false,v->{
            if(!ready) return;
            scrubbing=true;
            pause();
            scrubbing=false;
            if(!ready) return;
            invalidateAnalysis();
            toggle.setText("Continuar");
            resetReviewPosition();
            video.seek(8000);
            if(!enabled) message("Ponto de referência da OS. Selecione Larvas e toque em Ligar IA.");
        });
        reference.setPadding(dp(6),0,dp(6),0);
        reference.setVisibility(View.GONE);
        transport.addView(reference,gap());
        LinearLayout.LayoutParams speedSize=new LinearLayout.LayoutParams(dp(tight?53:68),dp(tight?40:44));
        speedSize.leftMargin=dp(5);transport.addView(speedButton,speedSize);
        seek=new SeekBar(this);
        seek.setContentDescription("Posição no vídeo");
        seek.setProgressTintList(android.content.res.ColorStateList.valueOf(MINT));
        seek.setThumbTintList(android.content.res.ColorStateList.valueOf(MINT));
        transport.addView(seek,weight(42));
        if(tight) for(Button b:new Button[]{toggle,ai,reference}) {b.setTextSize(12);b.setSingleLine();}
        time=text("",tight?11:13,INK,true);
        time.setSingleLine();
        transport.addView(time);
        fullscreen=iconButton("Ampliar vídeo",R.drawable.ic_expand,v->expand(!expanded));
        LinearLayout.LayoutParams zoom=new LinearLayout.LayoutParams(dp(44),dp(42));
        zoom.leftMargin=dp(tight?5:12);
        transport.addView(fullscreen,zoom);
        transport.setVisibility(View.GONE);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onStartTrackingTouch(SeekBar s) {scrubbing=true;pause();invalidateAnalysis();resetReviewPosition();}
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
        status=text("",tight?12:14,MUTED,false);
        icon(status,R.drawable.ic_info,tight?14:16,false);
        LinearLayout foot=row();
        vehicleThumb=new ImageView(this);
        vehicleThumb.setVisibility(View.GONE);
        vehicleThumb.setScaleType(ImageView.ScaleType.FIT_CENTER);
        vehicleThumb.setPadding(0,0,dp(6),0);
        vehicleThumb.setContentDescription("Recorte analisado");
        foot.addView(vehicleThumb,new LinearLayout.LayoutParams(dp(tight?58:74),dp(tight?34:40)));
        status.setMaxLines(2);
        status.setEllipsize(android.text.TextUtils.TruncateAt.END);
        status.setOnClickListener(v->{
            if(status.getLineCount()>0 && status.getLayout().getEllipsisCount(status.getLineCount()-1)>0)
                new AlertDialog.Builder(this).setMessage(status.getText()).setPositiveButton("Fechar",null).show();
        });
        foot.addView(status,weight(tight?35:42));
        version=text("v0.9.35",tight?11:12,MUTED,false);
        version.setPadding(dp(8),0,0,0);
        foot.addView(version);
        review=button("Ver detecção",true,v->reviewFrame());
        if(tight) {review.setTextSize(12);review.setPadding(dp(6),0,dp(6),0);}
        review.setVisibility(View.GONE);
        foot.addView(review,gap());
        root.addView(foot,full(tight?38:46));
    }

    private void mark(String phase) {
        SharedPreferences.Editor e=getPreferences(0).edit();
        if(phase==null) e.remove("active"); else e.putString("active",phase);
        e.apply();
    }
    private void handleOpen(Intent i) {
        if(i!=null && Intent.ACTION_VIEW.equals(i.getAction()) && i.getData()!=null
                && "content".equals(i.getData().getScheme())) {
            faceSetup.close();
            endSearch();
            chooseSource(()->load(i.getData()));
        }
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
        speedButton.setContentDescription("Velocidade do vídeo "+speedButton.getText());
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

    private boolean useAerial() {
        return mode==Detector.PEOPLE?peopleMode!=PeopleMode.LIGHT:mode==Detector.CARS && aerial;
    }
    private boolean useAutoPeople() {
        return mode==Detector.PEOPLE && peopleMode==PeopleMode.AUTO;
    }
    private boolean useVertical() {
        return mode==Detector.PEOPLE && peopleMode==PeopleMode.VERTICAL;
    }
    private void updateStrategy() {
        boolean selectable=Detector.nano(mode);
        strategy.setVisibility(selectable || !Detector.directOnnx(mode)?View.VISIBLE:View.GONE);
        strategy.setText(mode==Detector.PEOPLE?peopleMode.label:
                selectable?(aerial?"Aéreo":"Leve"):(fast?"Rápido":"Detalhado"));
        strategy.setContentDescription("Alternar análise. Modo atual "+strategy.getText());
        if(!tight) icon(strategy,selectable || !fast?R.drawable.ic_switch_mode:R.drawable.ic_bolt,18,false);
        current.setText(Detector.TITLES[mode]);
        updateGuide();
    }

    private void updateGuide() {
        title.setText(Detector.TITLES[mode]);
        String guide;
        switch(mode) {
            case Detector.WATER:
                if(waterFilter==Detector.BOTH) {
                    title.setText("Água e recipientes");
                    guide="Água visível em azul.\nPossíveis recipientes em amarelo.";
                } else if(waterFilter==Detector.WATER_ONLY) guide="As áreas com água visível aparecem em azul.";
                else {
                    title.setText("Recipientes");
                    guide="Procure em amarelo os locais que podem acumular água.";
                }
                break;
            case Detector.LARVAE: guide="Aproxime a câmera e mantenha a superfície da água em foco.";break;
            case Detector.PEOPLE:
                guide=useAutoPeople()?"A IA escolhe o perfil. Toque em Auto para escolher manualmente.":
                        useVertical()?"Aponte a câmera para baixo e mantenha o enquadramento estável.":
                        useAerial()?"Use a câmera inclinada para localizar pessoas à distância.":
                        "Use em imagens mais próximas para reduzir o processamento.";
                break;
            case Detector.CARS:
                if(plateSearch!=null) {
                    title.setText("Placa "+plateSearch.target);
                    guide="Mantenha a placa legível para confirmar em dois quadros.";
                    break;
                }
                guide=useAerial()?"Localize veículos vistos de cima. Pause o vídeo para ampliar.":
                        "Analise veículos mais próximos com menor uso de processamento.";
                break;
            case Detector.NEAR: guide="Observe a água enquanto aproxima a câmera.";break;
            case Detector.SHALLOW: guide="Analise superfícies rasas com a câmera próxima da água.";break;
            default:
                if(faceSearch==null) guide="Escolha uma foto para comparar ou use só a detecção de rostos.";
                else {
                    title.setText("Busca por foto");
                    guide="Foto pronta. Enquadre até "+FaceSearch.MAX_FACES+" rostos de frente. Confira o alerta verde.";
                }
        }
        detail.setText(guide);
    }
    private void chooseSource(Runnable open) {
        if(mode!=Detector.FACES || faceSearch!=null) {
            open.run();
            return;
        }
        pause();
        faceSetup.offer(search->{
            faceReports=new MatchReport();
            faceSearch=search;
            updateFaceControls();
            open.run();
        },open);
    }
    private void chooseMode(int chosen) {
        if(chosen==Detector.FACES && mode!=chosen && inPlayer) {
            pause();
            faceSetup.offer(this::startSearch,()->select(Detector.FACES));
        } else select(chosen);
    }
    private void startSearch(FaceSearch search) {
        invalidateAnalysis();
        releaseAnalyzer();
        faceReports=new MatchReport();
        faceSearch=search;
        select(Detector.FACES);
        if(ready && !enabled) beginAnalysis();
        if(!inPlayer) message("Rosto verificado em duas resoluções. Escolha Ao vivo ou Abrir vídeo.");
    }
    private void startPlateSearch(PlateSearch search,boolean beep) {
        plateSearch=search;
        plateSound=beep;
        select(Detector.CARS);
        if(ready && !enabled) beginAnalysis();
        if(!inPlayer) message("Busca por placa ativa. Escolha Ao vivo ou Abrir vídeo.");
    }
    private void endPlateSearch() {
        if(plateSearch==null) return;
        releaseVehicles();
        plateSearch=null;
        alert.close();
        plateButton.setText("Buscar placa");
        paint(plateButton,false);
        updateGuide();
    }
    private void endSearch() {
        if(faceSearch==null) return;
        if(video!=null) video.clearHistory();
        faceSearch.close();
        faceSearch=null;
        alert.close();
        clearDetection();
        updateFaceControls();
    }
    private void updateFaceControls() {
        if(mode!=Detector.FACES) return;
        filter.setVisibility(View.VISIBLE);
        filter.setText(faceSearch==null?"Buscar por foto":"Encerrar busca");
        if(!tight) icon(filter,R.drawable.ic_faces,18,false);
        soundButton.setVisibility(faceSearch!=null?View.VISIBLE:View.GONE);
        updateGuide();
    }
    private void select(int chosen) {
        if(chosen!=Detector.FACES) endSearch();
        if(chosen!=Detector.CARS) endPlateSearch();
        if(mode!=chosen) alert.close();
        clearDetection();
        releaseVehicles();
        if(client!=null && client.backup() && (Detector.nano(mode) || Detector.nano(chosen))) releaseAnalyzer();
        mode=chosen;averageLatency=0;
        local.setVisibility(tight || inPlayer || mode==Detector.CARS?View.GONE:View.VISIBLE);
        plateButton.setVisibility(mode==Detector.CARS?View.VISIBLE:View.GONE);
        plateButton.setText(plateSearch==null?"Buscar placa":"Encerrar busca");
        paint(plateButton,plateSearch!=null);
        if(!tight) icon(plateButton,R.drawable.ic_target,18,false);
        updateStrategy();
        soundButton.setVisibility(mode==Detector.LARVAE?View.VISIBLE:View.GONE);
        for(int i=0;i<stages.length;i++) if(stages[i]!=null) stages[i].setSelected(i==mode);
        if(extra!=null) {
            extra.setSelected(stages[mode]==null);
            extra.setText(stages[mode]==null?Detector.TITLES[mode]+" ▾":"Mais ▾");
        }
        filter.setVisibility(mode==Detector.WATER || mode==Detector.CARS?View.VISIBLE:View.GONE);
        filter.setText(mode==Detector.CARS?"Registros":FILTERS[waterFilter]+" ▾");
        if(!tight) icon(filter,mode==Detector.CARS?R.drawable.ic_records:R.drawable.ic_filter,18,false);
        updateFaceControls();
        // Browsing modes alone cannot open a file, load a network or start a service.
        if(!ready) {
            if(!loading) message("Confira as marcações da IA e também as áreas sem destaque.");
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
        pickingSource=true;
        try {startActivityForResult(open,VIDEO);}
        catch(ActivityNotFoundException e) {
            open.setAction(Intent.ACTION_GET_CONTENT);
            try {startActivityForResult(open,VIDEO);}
            catch(ActivityNotFoundException ignored) {
                pickingSource=false;
                message("Use o gerenciador de arquivos e escolha Abrir com IJA Drones.");
            }
        }
    }

    private void overlayPermission() {
        Intent settings=new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,Uri.parse("package:"+getPackageName()));
        if(openOverlaySettings(settings)) return;
        // Some controller builds expose only the list of apps with special access.
        if(openOverlaySettings(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION))) return;
        liveDialog();
        new AlertDialog.Builder(this)
                .setTitle("Permissão indisponível")
                .setMessage("Procure “Exibir sobre outros apps” no acesso especial de apps do Android. "+
                        "Se a opção não existir, você pode seguir sem caixas no controle.")
                .setPositiveButton("Entendi",null)
                .show();
    }

    private boolean openOverlaySettings(Intent settings) {
        try {
            pickingSource=true;
            startActivityForResult(settings,OVERLAY_SETTINGS);
            return true;
        } catch(RuntimeException e) {
            pickingSource=false;
            return false;
        }
    }

    private void liveDialog() {
        pause();
        pendingGrant=null;
        boolean needsOverlay=Build.VERSION.SDK_INT>=23;
        if(needsOverlay) {
            try {needsOverlay=!Settings.canDrawOverlays(this);}
            catch(RuntimeException ignored) { /* Some controllers restrict access to overlay settings. */ }
        }
        String analysis=Detector.TITLES[mode]+(mode==Detector.PEOPLE?" · "+peopleMode.label:"");
        new LiveSetup(this,ReportSync.linkedDevice(),analysis,
                faceSearch!=null || plateSearch!=null,needsOverlay?this::overlayPermission:null,this::askConsent);
    }

    private void askConsent(LiveSetup.Grant grant) {
        try {
            MediaProjectionManager mgr=(MediaProjectionManager)getSystemService(MEDIA_PROJECTION_SERVICE);
            if(mgr==null) {message("Este Android não oferece compartilhamento de tela.");return;}
            pendingGrant=grant;
            startActivityForResult(mgr.createScreenCaptureIntent(),LIVE);
            pickingSource=true;
        } catch(RuntimeException e) {
            pendingGrant=null;
            message("O firmware não permite compartilhar a tela. Teste um vídeo gravado.");
        }
    }

    @Override protected void onActivityResult(int request,int code,Intent data) {
        super.onActivityResult(request,code,data);
        pickingSource=false;
        if(request==OVERLAY_SETTINGS) {
            liveDialog();
            return;
        }
        if(request==FaceSetup.PHOTO) {
            faceSetup.selected(code==RESULT_OK && data!=null?data.getData():null);
            return;
        }
        if(code!=RESULT_OK || data==null) {
            if(request==LIVE) pendingGrant=null;
            message("Ação cancelada. Nenhuma captura iniciada.");return;
        }
        if(request==VIDEO && data.getData()!=null) load(data.getData());
        if(request==LIVE) beginLive(data);
    }

    private void beginLive(Intent consent) {
        LiveSetup.Grant grant=pendingGrant;
        pendingGrant=null;
        if(livePanel!=null || isFinishing() || isDestroyed()) return;
        if(grant!=null && !grant.valid()) {message("Vínculo alterado. Confira o drone em Relatos.");return;}
        previewOnly=grant!=null && grant.only;
        if(previewOnly) {endSearch();endPlateSearch();}
        resetPlayback();
        LiveService.cameraRequested=false;
        LiveService.lastReport=null;
        final int session=++liveSession;
        mark("compartilhamento de tela");
        message(grant==null?"IA local · preparando a captura no controle…":
                "Transmissão ao Agro autorizada. Verificando a captura…");
        showWaiting("Preparando captura","Aguardando a primeira imagem do controle…");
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
            .putExtra("mode",mode).putExtra("aerial",useAerial()).putExtra("fast",Detector.nano(mode) || fast)
            .putExtra("vertical",useVertical())
            .putExtra("autoPeople",useAutoPeople())
            .putExtra("waterFilter",waterFilter).putExtra("reply",reply).putExtra("sound",plateSearch==null?sound:plateSound);
        if(grant!=null) {
            Bundle authorization=new Bundle();
            authorization.putBinder(LiveSetup.GRANT,grant);
            live.putExtras(authorization);
        }
        if(plateSearch!=null) live.putExtra(PlateSearch.EXTRA,plateSearch.target);
        if(faceSearch!=null) {
            Bundle sessionData=new Bundle();
            sessionData.putBinder(FaceSearch.SESSION,faceSearch);
            live.putExtras(sessionData);
        }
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
        message(previewOnly?"Escolha o aplicativo da câmera para transmitir a tela.":
                "Imagem recebida. A IA começa quando você abrir a câmera.");
        String[] choices={"Abrir DJI Pilot 2","Abrir DJI GO 4","Trocar manualmente"};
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
            showWaiting("Aguardando a câmera","Abra o DJI Pilot 2 ou o DJI GO 4 pela lista de aplicativos. "
                +"Para parar, toque na notificação ou volte ao IJA Drones.");
            // Only the user's explicit selection can open another app.
            if(target!=null) {
                try {startActivity(target);}
                catch(RuntimeException e) {chooseCamera("Falha ao abrir · tente a troca manual");}
            }
        }).show();
    }
    private void closeLivePanel() {
        endSearch();
        endPlateSearch();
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
        resetPlayback();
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
                if(faceSearch!=null) {
                    // Completion advances the clock even when the texture hasn't changed.
                    forceSample=video.frameSerial()!=searchedFrame;
                    if(forceSample && !busy) sample();
                } else if(!busy) {forceSample=true;sample();}
            }
            public void failed(String text) {
                if(id==sourceId) {reset();message(text);}
            }
        });
        showPlayer(true);
        video.setOnClickListener(v->{if(ready) expand(!expanded);});
        video.setContentDescription("Ampliar vídeo");
        canvas.addView(video,0,new FrameLayout.LayoutParams(-1,-1));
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
        if(markedResult!=null && markedResult.boxes.isEmpty()) clearDetection();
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
        if(faceSearch!=null) faceSearch.reset();
        searchedFrame=-1;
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
        if(faceSearch!=null && video.frameSerial()==searchedFrame) return;
        requestedAt=now;
        busy=true;forceSample=false;framePending=false;
        nextAnalysis=now+(faceSearch!=null?FaceSearch.BASE_GAP_MS:Detector.nano(mode) || fast?FAST_GAP:DETAIL_GAP);
        final Bitmap image;
        // The crop must come from a full-size sample even if the worker becomes
        // idle while the detector is still processing a smaller preview.
        sentVehicleFrame=mode==Detector.CARS && (!playing || vehicles==null || vehicles.ready());
        boolean overhead=useAerial();
        try {image=sentVehicleFrame?video.vehicleSample():overhead?video.aerialSample(mode==Detector.PEOPLE):video.sample(faceSearch!=null);}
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
        if(sentVehicleFrame) sentSerial=video.frameSerial();
        if(client==null) client=new AnalysisClient(this,new AnalysisClient.Callback() {
            public void result(int job,int at,FrameAnalyzer.Result result) {deliver(job,at,result);}
            public void failure(String error) {disableAnalysis("I02 · "+error);}
        });
        ui.postDelayed(slow,2400);
        try {
            if(faceSearch!=null) {
                searchedFrame=video.frameSerial();
                client.compare(generation,position,image,true,faceSearch);
            }
            else if(useAutoPeople()) client.submitAuto(generation,position,image,!playing,true,fast);
            else client.submit(generation,position,mode,image,!playing,true,fast,overhead,useVertical());
        } catch(RuntimeException | OutOfMemoryError problem) {disableAnalysis("I03 · Memória insuficiente para o quadro.");}
    }
    private void deliver(int job,int at,FrameAnalyzer.Result result) {
        Bitmap frame=sentFrame;
        sentFrame=null;
        busy=false;ui.removeCallbacks(slow);
        if(job!=generation) {if(forceSample) sample();return;}
        if(!ready || !enabled) return;
        result=result.filtered(waterFilter);
        if(faceSearch!=null) {
            nextAnalysis=requestedAt+FaceSearch.gapMs(result);
            result=faceSearch.observe(result,at);
            faceReports.face(this,frame,result,SystemClock.elapsedRealtime());
            if(video!=null && result.face==FaceSearch.State.REVIEW) {
                try {video.remember(frame,result,at,clock(at));}
                catch(OutOfMemoryError e) {disableAnalysis("I03 · Memória insuficiente para a miniatura.");return;}
            }
        }
        if(useAerial() && client!=null && client.backup()) {
            if(mode==Detector.PEOPLE) peopleMode=PeopleMode.LIGHT;
            else aerial=false;
            updateStrategy();
            Toast.makeText(this,"Detector aéreo indisponível. Usando Leve.",Toast.LENGTH_LONG).show();
        }
        if(mode==Detector.CARS) carCount=result.label();
        if(sentVehicleFrame && frame!=null && result.stage==Detector.CARS && !result.boxes.isEmpty()) {
            if(vehicles==null) vehicles=new VehicleClient(this,this::vehicleUpdate,plateSearch,new MatchReport());
            vehicles.offer(frame,result,"Vídeo "+clock(at),sentSerial);
        }
        processed++;
        boolean inspectArea=Detector.nano(result.stage) && !result.dark && !playing && !autoPlay;
        if(frame!=null && (inspectArea || !result.boxes.isEmpty()) &&
                (!LarvaAlert.present(markedResult) || LarvaAlert.present(result)) &&
                (faceSearch==null || result.face==FaceSearch.State.REVIEW)) {
            markedFrame=frame;markedResult=result;markedAt=at;
            review.setText(faceSearch!=null?"Ver alerta":result.boxes.isEmpty()?"Ver quadro":"Ver detecção");
            review.setVisibility(View.VISIBLE);
        }
        int age=Math.abs(position-at);
        boolean moving=result.shift.moving();
        boolean fresh=age<(moving?FaceSearch.MOVING_TTL_MS:faceSearch!=null || Detector.nano(mode) || fast?400:900);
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
            if(playing) ui.postDelayed(expire,moving?Math.round((FaceSearch.MOVING_TTL_MS-age)/currentRate):900);
        } else if(frame!=null && !result.boxes.isEmpty()) {
            video.delayed(frame,result,clock(at));
            ui.postDelayed(expire,2200);
        } else video.overlay(null);
        alert.update(result,sound);
        String label=result.label();
        if(useAutoPeople() && result.peopleProfile!=null) label="Auto · "+result.peopleProfile+" · "+label;
        String motor=client!=null && client.backup()?"Reserva":Detector.directOnnx(mode)?"ONNX":fast?"Rápido":"Detalhado";
        if(rateIndex>=AUTO) motor+=" · "+Float.toString(currentRate).replace('.',',')+"×";
        if(faceSearch!=null) message(fresh?label:label+" · "+clock(at));
        else if(mode==Detector.CARS && vehicles!=null && vehicles.latest()!=null)
            showReading(vehicles.latest());
        else if(plateSearch!=null) message((plateSearch.awaitingSecond(SystemClock.elapsedRealtime())?"Conferindo placa":"Buscando placa")+" · "+label);
        else if(tight) message(Detector.TITLES[mode]+" · "+label+(fresh?"":" · "+clock(at)));
        else message(motor+" · "+Detector.TITLES[mode]+" · "+label+" · "+processed+
            (processed==1?" análise":" análises")+(fresh?"":" · "+clock(at)));
        // Take a new snapshot of the current texture, never one that waited in a queue.
        if(faceSearch!=null && forceSample) sample();
        else if(framePending && playing && (faceSearch!=null || Detector.nano(mode) || fast) && position<duration) sample();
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
        if(markedResult.stage==Detector.CARS || markedResult.stage==Detector.PEOPLE) {
            reviewPanel=new CarReview(markedFrame,markedResult,clock(markedAt)).dialog;
        } else {
            ScanView view=new ScanView(this,false);
            view.show(markedFrame,markedResult,Detector.TITLES[markedResult.stage]+"  ·  "+clock(markedAt));
            reviewPanel=new AlertDialog.Builder(this).setView(view)
                .setPositiveButton("Fechar",null).show();
        }
        reviewPanel.getWindow().setLayout(WindowManager.LayoutParams.MATCH_PARENT,WindowManager.LayoutParams.MATCH_PARENT);
        reviewPanel.setOnDismissListener(d->{if(reviewPanel==d) reviewPanel=null;});
    }

    private final class CarReview {
        final AlertDialog dialog;
        final FrameAnalyzer.Result result;
        final String stamp;
        final ScanView view=new ScanView(MainActivity.this,false);
        final TextView label=text("",12,INK,true);
        private int selected;
        final Button all=button("Todos",false,v->focus(-1));
        final Button previous=button("Anterior",false,v->focus(selected-1));
        final Button next=button("Ampliar",true,v->advance());
        CarReview(Bitmap frame,FrameAnalyzer.Result result,String stamp) {
            this.result=result;this.stamp=stamp;
            LinearLayout layout=new LinearLayout(MainActivity.this);
            layout.setOrientation(LinearLayout.VERTICAL);
            layout.setBackgroundColor(BG);
            view.show(frame,result,null);
            view.setOnClickListener(v->{
                if(view.zoomed()) focus(-1);
                else if(view.tappedCar()>=0) focus(view.tappedCar());
                else manualZoom(false);
            });
            layout.addView(view,new LinearLayout.LayoutParams(-1,0,1));
            LinearLayout controls=row();
            controls.setPadding(dp(8),0,dp(8),0);
            controls.addView(label,weight(42));
            Button close=button("Fechar",false,v->reviewPanel.dismiss());
            for(Button b:new Button[]{all,previous,next,close}) {
                b.setTextSize(12);b.setPadding(dp(9),0,dp(9),0);
                controls.addView(b,gap());
            }
            layout.addView(controls,full(48));
            focus(-1);
            dialog=new AlertDialog.Builder(MainActivity.this).setView(layout).show();
        }

        private void advance() {
            if(result.boxes.isEmpty()) manualZoom(true);
            else focus(selected+1);
        }
        private void manualZoom(boolean center) {
            if(!view.zoomArea(center)) return;
            label.setText("Ampliação manual · 3× · "+stamp);
            all.setText("Voltar");all.setVisibility(View.VISIBLE);
            previous.setVisibility(View.GONE);next.setVisibility(View.GONE);
        }
        private void focus(int index) {
            int count=result.boxes.size();
            if(index < -1 || index>=count) return;
            selected=index;
            view.zoomCar(index);
            boolean people=result.stage==Detector.PEOPLE;
            String title=index<0?"Toque na imagem para ampliar":
                (people?"Pessoa ":"Carro ")+(index+1)+" de "+count+" · "+Math.round(result.boxes.get(index).score*100)+"%";
            label.setText(title+"  ·  "+stamp);
            all.setText(people?"Todas":"Todos");
            all.setVisibility(index<0?View.GONE:View.VISIBLE);
            previous.setVisibility(index>0?View.VISIBLE:View.GONE);
            next.setVisibility(index<0 || index+1<count?View.VISIBLE:View.GONE);
            next.setText(index<0?"Ampliar":people?"Próxima":"Próximo");
        }
    }
    private void disableAnalysis(String reason) {
        if(!ready) return;
        if(video!=null) video.clearHistory();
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
        faceSetup.close();
        endSearch();
        endPlateSearch();
        resetPlayback();
    }
    private void resetPlayback() {
        sourceId++;invalidateAnalysis();mark(null);
        autoPlay=false;enabled=false;
        ready=false;playing=false;loading=false;scrubbing=false;
        initialized=false;decoderRetried=false;rateIndex=2;currentRate=1f;averageLatency=0;
        applyRate(1f);alert.close();
        if(video!=null) {
            video.close();canvas.removeView(video);video=null;
        }
        showPlayer(false);
        releaseAnalyzer();
    }
    @Override public void onBackPressed() {
        if(expanded) expand(false);
        else if (ready || loading) {reset();select(mode);}
        else super.onBackPressed();
    }
    @Override protected void onStart() {
        super.onStart();
        boolean sharing=LiveService.running && LiveService.cameraRequested;
        LiveService.cameraRequested=false;
        if(away || sharing) stopLive("Você voltou ao IJA Drones. Encerrando análise.");
        if(livePanel==null) showReport();
    }
    @Override protected void onResume() {
        super.onResume();resumed=true;
        updateReportButton();
        if(ready && autoPlay) {if(initialized) play();else sample();}
        if(ready) mark(enabled?"IA de "+Detector.TITLES[mode]:"vídeo");
    }
    @Override public void onTrimMemory(int level) {
        super.onTrimMemory(level);
        if(enabled && (level==TRIM_MEMORY_RUNNING_CRITICAL || level==TRIM_MEMORY_RUNNING_LOW
                || level>=TRIM_MEMORY_BACKGROUND)) disableAnalysis("I03 · O Android sinalizou pouca memória.");
    }
    @Override protected void onStop() {
        faceSetup.stopLoading();
        if(!pickingSource && livePanel==null) {endSearch();endPlateSearch();}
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
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-2,dp(tight?38:42));p.leftMargin=dp(tight?4:6);return p;
    }
    private TextView text(String s,float size,int color,boolean bold) {
        TextView v=new TextView(this);v.setText(s);v.setTextColor(color);v.setTextSize(size);
        v.setGravity(Gravity.CENTER_VERTICAL);
        if(bold) v.setTypeface(Typeface.DEFAULT_BOLD);
        return v;
    }
    private Button iconButton(String description,int resource,View.OnClickListener action) {
        Button b=button("",false,action);
        b.setTextSize(0);
        b.setPadding(dp(11),0,0,0);
        b.setContentDescription(description);
        icon(b,resource,20,false);
        b.setCompoundDrawablePadding(0);
        return b;
    }
    private Button button(String label,boolean primary,View.OnClickListener action) {
        Button v=new Button(this);
        v.setAllCaps(false);v.setSingleLine();v.setTypeface(Typeface.DEFAULT_BOLD);v.setTextSize(14);
        v.setText(label);v.setMinHeight(0);v.setMinWidth(0);v.setMinimumWidth(0);v.setMinimumHeight(0);
        v.setPadding(dp(14),0,dp(14),0);v.setGravity(Gravity.CENTER);
        v.setStateListAnimator(null);
        v.setElevation(0);
        v.setOnClickListener(action);
        paint(v,primary);
        return v;
    }
}
