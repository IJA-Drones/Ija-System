package br.com.ijadrones.larvascan;

import android.app.job.JobParameters;
import android.app.job.JobService;
import android.os.Handler;
import android.os.Looper;
import java.util.HashMap;

/** Network-constrained retries and independent expiration while offline. */
public final class ReportSyncJob extends JobService {
    private final HashMap<Integer,JobParameters> active=new HashMap<>();
    @Override public boolean onStartJob(JobParameters job) {
        int id=job.getJobId();
        active.put(id,job);
        ReportSync.job(this,id,retry->new Handler(Looper.getMainLooper()).post(()->{
            if(active.get(id)!=job) return;
            active.remove(id);
            jobFinished(job,retry);
        }));
        return true;
    }
    @Override public boolean onStopJob(JobParameters job) {
        active.remove(job.getJobId());
        return true;
    }
}
