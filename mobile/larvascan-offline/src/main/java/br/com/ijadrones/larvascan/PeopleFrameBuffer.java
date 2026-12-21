package br.com.ijadrones.larvascan;

import android.annotation.TargetApi;
import android.graphics.Bitmap;
import android.os.Bundle;
import android.os.Process;
import android.os.SharedMemory;
import android.system.ErrnoException;
import java.io.Closeable;
import java.nio.ByteBuffer;

/** One RGB565 preview at a time. Only AnalysisClient retains the writable mapping. */
@TargetApi(27)
final class PeopleFrameBuffer implements Closeable {
    static final String KEY="peopleFrame";
    private SharedMemory memory;
    private ByteBuffer pixels;

    void write(Bitmap frame,Bundle data) throws ErrnoException {
        int size=frame.getByteCount();
        if(frame.getConfig()!=Bitmap.Config.RGB_565) throw new IllegalArgumentException();
        if(memory==null || memory.getSize()!=size) {
            close();
            memory=SharedMemory.create("LarvaScan",size);
            pixels=memory.mapReadWrite();
        }
        pixels.clear();
        frame.copyPixelsToBuffer(pixels);
        data.putParcelable(KEY,memory);
        data.putInt("frameWidth",frame.getWidth());
        data.putInt("frameHeight",frame.getHeight());
        data.putInt("frameOwner",Process.myPid());
    }

    static Bitmap read(Bundle data) throws ErrnoException {
        return read(data,null);
    }

    // The worker owns the destination. A changed size needs a new bitmap even
    // when the old frame happens to occupy the same number of bytes.
    static Bitmap read(Bundle data,Bitmap reusable) throws ErrnoException {
        return read(data,reusable,false);
    }

    @SuppressWarnings("deprecation")
    static Bitmap read(Bundle data,Bitmap reusable,boolean comparison) throws ErrnoException {
        SharedMemory source=data.getParcelable(KEY);
        if(source==null) throw new IllegalArgumentException("Prévia indisponível");
        try {
            int w=data.getInt("frameWidth"),h=data.getInt("frameHeight");
            if(w<1 || h<1 || w>AerialPeople.WIDTH || h>AerialPeople.HEIGHT ||
                    (comparison && FaceSearch.captureScale(w,h)<1.))
                throw new IllegalArgumentException("Dimensões inválidas");
            boolean reuse=reusable!=null && !reusable.isRecycled() && reusable.isMutable()
                    && reusable.getConfig()==Bitmap.Config.RGB_565
                    && reusable.getWidth()==w && reusable.getHeight()==h;
            Bitmap frame=reuse?reusable:Bitmap.createBitmap(w,h,Bitmap.Config.RGB_565);
            try {
                if(source.getSize()!=frame.getByteCount()) throw new IllegalArgumentException("Prévia incompleta");
                ByteBuffer pixels=source.mapReadOnly();
                try {frame.copyPixelsFromBuffer(pixels);}
                finally {SharedMemory.unmap(pixels);}
                return frame;
            } catch(ErrnoException | RuntimeException | LinkageError | OutOfMemoryError e) {
                if(!reuse) frame.recycle();
                throw e;
            }
        } finally {
            // Cross-process Binder duplicates the handle. A local Messenger passes
            // the original object, which still belongs to the sending client.
            if(data.getInt("frameOwner",-1)!=Process.myPid()) source.close();
        }
    }

    @Override public void close() {
        if(pixels!=null) {SharedMemory.unmap(pixels);pixels=null;}
        if(memory!=null) {memory.close();memory=null;}
    }
}
