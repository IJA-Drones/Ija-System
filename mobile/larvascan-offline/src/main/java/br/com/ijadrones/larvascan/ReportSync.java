package br.com.ijadrones.larvascan;

import android.app.Activity;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.content.Context;
import android.graphics.Bitmap;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONObject;

/** Serial storage worker and one separate HTTPS worker. Neither one holds the capture thread. */
final class ReportSync {
    static final int RETRY=7401, EXPIRE=7402;
    private static volatile ReportSync current;
    private static synchronized ReportSync get(Context context) {
        if(current==null) current=new ReportSync(context.getApplicationContext(),null,new ReportGateway());
        return current;
    }

    static void show(Activity activity) {show(activity,null);}
    static void show(Activity activity,Runnable onClose) {
        if(!activity.isFinishing() && !activity.isDestroyed()) ReportDialog.show(activity,get(activity),onClose);
    }
    static boolean linked(Context context) {return linkedDevice()!=null;}
    static ReportQueue.Device linkedDevice() {
        ReportSync sync=current;
        return sync==null?null:sync.device;
    }
    static void revoked(ReportQueue.Device owner) {
        ReportSync sync=current;
        if(sync!=null && owner!=null) sync.disk.execute(()->sync.revoke(owner));
    }
    static void kick(Context context) {kick(context,null);}
    static void kick(Context context,Runnable onReady) {
        ReportSync sync=get(context);
        sync.resume(null);
        sync.notifyUi(onReady);
    }
    static void enqueue(MatchReport reports,String plate,Bitmap crop) {
        if(crop==null || crop.isRecycled()) return;
        ReportSync sync=current;
        if(sync==null) crop.recycle();
        else sync.save(plate==null?"rosto":"placa",plate,reports,crop,System.currentTimeMillis());
    }

    interface Completion {void finish(boolean retry);}
    static void job(Context context,int id,Completion done) {
        ReportSync sync=get(context);
        if(id==RETRY) sync.resume(done);
        else sync.disk.execute(()->{
            sync.expiresAt=0;
            try {sync.refresh();done.finish(false);}
            catch(Exception error) {done.finish(true);}
        });
    }

    private final Context app;
    private final ReportQueue queue;
    private final ReportGateway gateway;
    private final ExecutorService disk=Executors.newSingleThreadExecutor();
    private final ExecutorService requests=Executors.newSingleThreadExecutor();
    private Completion job;
    private boolean waiting;
    private volatile Object attempt;
    // Only the current dialog may remember a rejected one-time code. Never persist or log it.
    private String rejectedCode;
    private static final String INVALID_CODE="Código inválido, usado ou expirado. Confira a digitação ou gere outro no Agro.";
    private long expiresAt;
    volatile ReportQueue.Device device;
    private volatile ReportQueue.Entry inFlight;
    volatile boolean loading=true,pairing,locked;
    boolean sending() {return inFlight!=null;}
    volatile int pending;
    volatile String status="";

    ReportSync(Context app,ReportQueue queue,ReportGateway gateway) {
        this.app=app;
        this.queue=queue==null?new ReportQueue(app):queue;
        this.gateway=gateway;
        disk.execute(()->{
            try {
                device=this.queue.device();
                refresh();
            } catch(Exception error) {
                locked=true;
                status="Vínculo inacessível. Desconecte e vincule novamente.";
            } finally {loading=false;}
        });
    }

    void notifyUi(Runnable callback) {
        if(callback!=null) disk.execute(()->new android.os.Handler(android.os.Looper.getMainLooper()).post(callback));
    }

    synchronized void cancelPair() {
        rejectedCode=null;
        if(pairing) {
            attempt=null;
            status="Vínculo cancelado. Se necessário, gere outro código.";
        }
    }

    synchronized void pair(String base,String code) {
        if(pairing || loading || locked || device!=null || base.isEmpty() || !base.equals(ReportGateway.origin(base))
                || code.isEmpty() || !code.equals(ReportGateway.code(code))) return;
        if(code.equals(rejectedCode)) {status=INVALID_CODE;return;}
        Object request=new Object();
        attempt=request;
        pairing=true;
        status="";
        requests.execute(()->{
            ReportQueue.Device linked=null;
            String error="Falha na conexão com o Agro. Confira a internet.";
            boolean rejected=false;
            try {
                byte[] data=new JSONObject().put("codigo",code).toString().getBytes(StandardCharsets.UTF_8);
                ReportGateway.Response reply=gateway.post(base,ReportGateway.PAIR,null,data);
                if(reply.ok()) {
                    String token=reply.data.getString("token"),name=reply.data.getString("nome").trim();
                    if(token.matches("[A-Za-z0-9_-]{43}") && !name.isEmpty())
                        linked=new ReportQueue.Device(base,name,token);
                } else if(reply.status==401) {rejected=true;error=INVALID_CODE;}
                else if(reply.status==429) error="Muitas tentativas. Aguarde e tente novamente.";
                else if(reply.status>=400 && reply.status<500)
                    error="Confira o código. Se expirou, gere outro no Agro.";
            } catch(Exception ignored) {}
            final ReportQueue.Device result=linked;
            final String message=error;
            final boolean invalid=rejected;
            disk.execute(()->{
                try {
                    synchronized(ReportSync.this) {
                        if(request!=attempt) return;
                        if(result==null) {
                            if(invalid) rejectedCode=code;
                            status=message;
                            return;
                        }
                    }
                    queue.pair(result);
                    synchronized(ReportSync.this) {
                        if(request==attempt) {
                            pending=0;
                            rejectedCode=null;
                            device=result;
                            status="Controle vinculado.";
                            pairing=false;
                            return;
                        }
                    }
                    queue.clear(true);
                } catch(Exception failure) {status="Não foi possível salvar o vínculo neste controle.";}
                finally {
                    synchronized(ReportSync.this) {
                        if(attempt==request || attempt==null) {attempt=null;pairing=false;}
                    }
                }
            });
        });
    }

    void save(String type,String plate,MatchReport reports,Bitmap crop,long at) {
        ReportQueue.Device owner=device;
        if(!reports.allowed(owner)) {crop.recycle();return;}
        disk.execute(()->{
            try {
                if(device!=owner || !reports.allowed(owner)) return;
                byte[] bytes=ReportGateway.body(type,plate,reports.live(),crop,at);
                if(!reports.allowed(owner)) return;
                if(!queue.add(bytes,at)) {status="Fila cheia. Novo relato não salvo.";return;}
            } catch(Exception | OutOfMemoryError failure) {
                status="Não foi possível salvar o recorte.";
                return;
            } finally {crop.recycle();}
            pump();
        });
    }

    void clear(boolean disconnect) {
        disk.execute(()->{
            try {erase(disconnect);}
            catch(Exception failure) {status="Não foi possível limpar a fila.";}
        });
    }

    private void revoke(ReportQueue.Device owner) {
        // An HTTP response from an old session must never invalidate a later pairing.
        if(owner!=device) return;
        try {
            erase(true);
            status="Vínculo revogado. Pendências apagadas. Gere um novo código no Agro.";
        } catch(Exception failure) {
            device=null;
            locked=true;
            status="Vínculo revogado. Desconecte para limpar os dados locais.";
        }
    }

    private void erase(boolean disconnect) {
        queue.clear(disconnect);
        // Ignore any late response to a submission already cleared by the operator.
        inFlight=null;
        if(disconnect) device=null;
        locked=false;
        waiting=false;
        status=disconnect?"Controle desconectado.":"Fila local apagada.";
        refresh();
        finish(false);
    }

    void resume(Completion done) {
        disk.execute(()->{
            if(done!=null) {
                if(job!=null) {done.finish(true);return;}
                job=done;
            }
            waiting=false;
            pump();
        });
    }
    private void refresh() {
        if(queue.expire(System.currentTimeMillis())>0) status="Relatos vencidos foram apagados.";
        pending=queue.size();
        long next=pending==0?0:queue.firstExpiry();
        if(next!=expiresAt && (next<expiresAt || expiresAt==0)) {
            schedule(EXPIRE,next);
            expiresAt=next;
        }
    }

    private void schedule(int id,long at) {
        try {
            JobScheduler jobs=(JobScheduler)app.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if(at==0) {jobs.cancel(id);return;}
            if(id==RETRY) {
                for(JobInfo scheduled:jobs.getAllPendingJobs()) if(scheduled.getId()==id) return;
            }
            JobInfo.Builder info=new JobInfo.Builder(id,new ComponentName(app,ReportSyncJob.class));
            info.setMinimumLatency(Math.max(0,at-System.currentTimeMillis()));
            if(id==RETRY) info.setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setBackoffCriteria(30000,JobInfo.BACKOFF_POLICY_EXPONENTIAL);
            if(jobs.schedule(info.build())!=JobScheduler.RESULT_SUCCESS)
                status="Retome o envio em Relatos.";
        } catch(RuntimeException unavailable) {status="Retome o envio em Relatos.";}
    }
    private void finish(boolean retry) {
        if(job!=null) {
            job.finish(retry);
            job=null;
        } else if(!retry) schedule(RETRY,0);
    }

    private void pump() {
        try {
            refresh();
            if(sending()) return;
            ReportQueue.Device owner=device;
            if(pending==0 || owner==null) {finish(false);return;}
            if(waiting) return;
            // Install the fallback before the first POST in case Android stops the app.
            if(job==null) schedule(RETRY,System.currentTimeMillis()+30000);
            ReportQueue.Entry entry=queue.next();
            inFlight=entry;
            requests.execute(()->{
                ReportGateway.Response response=null;
                try {
                    if(owner==device && inFlight==entry) response=gateway.post(owner.base,ReportGateway.REPORT,owner.token,entry.body);
                } catch(Exception ignored) {}
                ReportGateway.Response result=response;
                disk.execute(()->received(owner,entry,result));
            });
        } catch(Exception failure) {
            status="Fila indisponível. Confira o armazenamento e tente novamente.";
            finish(true);
        }
    }

    private void received(ReportQueue.Device owner,ReportQueue.Entry entry,ReportGateway.Response reply) {
        if(owner!=device || inFlight!=entry) return;
        inFlight=null;
        try {
            int code=reply==null?0:reply.status;
            if(code==401 || code==403) {revoke(owner);return;}
            if(reply!=null && reply.ok() && new JSONObject(new String(entry.body,StandardCharsets.UTF_8))
                    .getString("id").equals(reply.data.optString("id"))) {
                queue.remove(entry);
                status="Envio confirmado pelo Agro.";
            } else if(code==400 || code==409 || code==410 || code==413 || code==422) {
                queue.remove(entry);
                status="Relato recusado pelo Agro. Confira o relógio do controle.";
            } else {
                waiting=true;
                status="Envio pendente. O controle tentará novamente.";
                finish(true);
                return;
            }
            pump();
        } catch(Exception failure) {
            status="Não foi possível confirmar o envio. Tente novamente.";
            finish(true);
        }
    }
}
