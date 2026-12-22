package br.com.ijadrones.larvascan;

import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.net.Uri;
import android.os.SystemClock;
import android.view.Surface;
import java.io.Closeable;
import java.io.IOException;
import java.nio.ByteBuffer;

/** Video-only decoder with presentation timestamp pacing on Android 5.x. All codec I/O is off UI. */
final class SpeedDecoder implements Closeable,Runnable {
    interface Events {
        void shown(int ms);
        void ended();
        void failed();
    }
    private final Context context;
    private final Surface surface;
    private final Uri uri;
    private final String asset;
    private final Events events;
    private volatile boolean closed,playing;
    private volatile float rate;
    private volatile int revision,requested,control;
    private final Thread thread=new Thread(this,"LarvaScan-playback");

    SpeedDecoder(Context c,Surface surface,Uri uri,String asset,Events events) {
        context=c.getApplicationContext();this.surface=surface;this.uri=uri;this.asset=asset;this.events=events;
    }
    void open(int start,boolean play,float speed) {
        requested=start;playing=play;rate=speed;thread.start();
    }
    synchronized void playback(boolean play,float speed) {
        playing=play;rate=speed;control++;notifyAll();
    }
    synchronized void seek(int ms) {requested=ms;revision++;notifyAll();}
    @Override public synchronized void close() {closed=true;notifyAll();}
    private synchronized void rest(long ms) throws InterruptedException {if(!closed) wait(ms);}
    // Aim for about 0.2 s of video per analysis. Hysteresis avoids constantly resetting
    // the playback clock when two successive jobs finish just either side of a boundary.
    static float adaptive(long latency,float speed) {
        if(latency<=0) return 1f;
        while(speed>.125f && speed*latency>270) speed*=.5f;
        while(speed<1f && speed*latency<110) speed*=2f;
        return speed;
    }
    static long elapsed(long deltaUs,float multiplier) {
        return Math.max(0L,Math.round(deltaUs/(1000.0*multiplier)));
    }
    @Override public void run() {
        MediaExtractor reader=null;MediaCodec codec=null;
        try {
            reader=new MediaExtractor();
            try(AssetFileDescriptor fd=asset==null?context.getContentResolver().openAssetFileDescriptor(uri,"r"):
                    context.getAssets().openFd(asset)) {
                if(fd==null) throw new IOException();
                if(fd.getDeclaredLength()<0) reader.setDataSource(fd.getFileDescriptor());
                else reader.setDataSource(fd.getFileDescriptor(),fd.getStartOffset(),fd.getDeclaredLength());
            }
            MediaFormat track=null;
            for(int i=0;i<reader.getTrackCount();i++) {
                MediaFormat candidate=reader.getTrackFormat(i);
                String mime=candidate.getString(MediaFormat.KEY_MIME);
                if(mime!=null && mime.startsWith("video/")) {reader.selectTrack(i);track=candidate;break;}
            }
            if(track==null || closed) throw new IOException();
            codec=MediaCodec.createDecoderByType(track.getString(MediaFormat.KEY_MIME));
            codec.configure(track,surface,null,0);
            codec.start();
            stream(reader,codec);
        } catch(Exception | LinkageError | OutOfMemoryError e) {
            if(!closed) events.failed();
        } finally {
            if(codec!=null) {
                try {codec.stop();} catch(RuntimeException ignored) {}
                try {codec.release();} catch(RuntimeException ignored) {}
            }
            if(reader!=null) reader.release();
        }
    }

    private void stream(MediaExtractor reader,MediaCodec codec) throws IOException,InterruptedException {
        MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
        int seen=-1,epoch=-1;
        long origin=0,anchor=-1,target=0,last=0,progress=SystemClock.uptimeMillis();
        boolean inputDone=false,outputDone=false,preview=true;
        while(!closed) {
            if(seen!=revision) {
                if(seen>=0) codec.flush();
                seen=revision;target=requested*1000L;
                reader.seekTo(target,MediaExtractor.SEEK_TO_PREVIOUS_SYNC);
                inputDone=outputDone=false;
                preview=true;anchor=-1;progress=SystemClock.uptimeMillis();
            }
            if(outputDone || (!playing && !preview)) {
                rest(100);progress=SystemClock.uptimeMillis();continue;
            }
            if(!inputDone) {
                int slot=codec.dequeueInputBuffer(4000);
                if(slot>=0) {
                    ByteBuffer buffer=codec.getInputBuffer(slot);
                    if(buffer==null) throw new IOException();
                    buffer.clear();
                    int bytes=reader.readSampleData(buffer,0);
                    if(bytes<0) {
                        inputDone=true;
                        codec.queueInputBuffer(slot,0,0,0,MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                    } else {
                        codec.queueInputBuffer(slot,0,bytes,reader.getSampleTime(),0);
                        reader.advance();
                    }
                }
            }
            int out=codec.dequeueOutputBuffer(info,5000);
            if(out<0) {
                if(SystemClock.uptimeMillis()-progress>10000) throw new IOException();
                continue;
            }
            long pts=info.presentationTimeUs;
            boolean end=(info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0;
            boolean show=info.size>0 && (pts>=target || end);
            if(show) {
                while(!closed && seen==revision) {
                    if(!playing && !preview) {rest(80);continue;}
                    long now=SystemClock.uptimeMillis();
                    if(anchor<0 || epoch!=control) {epoch=control;origin=now;anchor=pts;}
                    long delay=origin+elapsed(pts-anchor,rate)-now;
                    if(delay<=0 || preview) break;
                    rest(Math.min(delay,30));
                }
            }
            boolean render=show && !closed && seen==revision;
            codec.releaseOutputBuffer(out,render);
            progress=SystemClock.uptimeMillis();
            if(render) {
                if(preview || pts-last>=50000 || pts<last) events.shown((int)(pts/1000));
                last=preview || pts-last>=50000 || pts<last?pts:last;
                preview=false;
            }
            if(end && seen==revision && !closed) {outputDone=true;events.ended();}
        }
    }
}
