package br.com.ijadrones.larvascan;

import android.content.Context;
import android.graphics.*;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.Build;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;
import static android.media.ExifInterface.*;

/** Read a user-selected document on a worker thread. The caller owns the returned bitmap. */
final class LocalPhoto {
    private static final int EDGE=640,MAX_BYTES=16*1024*1024;

    private LocalPhoto() {}

    static Bitmap read(Context context,Uri uri) throws IOException {
        if(uri==null || !"content".equals(uri.getScheme()) || uri.getAuthority()==null || uri.getAuthority().isEmpty())
            throw new IOException("Escolha uma foto do armazenamento local.");
        // Use one bounded snapshot even if the provider changes the document between reads.
        try(InputStream input=context.getContentResolver().openInputStream(uri)) {
            if(input==null) throw new IOException("Foto indisponível.");
            byte[] data=new byte[64*1024];
            int size=0;
            while(size<MAX_BYTES) {
                if(size==data.length) data=Arrays.copyOf(data,size*2);
                int n=input.read(data,size,data.length-size);
                if(n<0) break;
                if(n==0) throw new IOException("Falha ao ler a foto.");
                size+=n;
            }
            if(size==0) throw new IOException("Arquivo de foto vazio.");
            if(size==MAX_BYTES && input.read()!=-1) throw new IOException("A foto excede 16 MiB.");
            return decode(data,size);
        } catch(RuntimeException | OutOfMemoryError e) {
            throw new IOException("Não foi possível abrir a foto.",e);
        }
    }

    private static Bitmap decode(byte[] data,int size) throws IOException {
        BitmapFactory.Options opts=new BitmapFactory.Options();
        opts.inJustDecodeBounds=true;
        BitmapFactory.decodeByteArray(data,0,size,opts);
        int w=opts.outWidth,h=opts.outHeight,edge=Math.max(w,h);
        if(w<=0 || h<=0) throw new IOException("Foto inválida ou formato incompatível.");
        if(edge>16_384 || (long)w*h>64_000_000L) throw new IOException("Dimensões da foto muito grandes.");
        int orientation=ORIENTATION_NORMAL;
        if(Build.VERSION.SDK_INT>=24) {
            try(ByteArrayInputStream input=new ByteArrayInputStream(data,0,size)) {
                orientation=new ExifInterface(input).getAttributeInt(TAG_ORIENTATION,ORIENTATION_NORMAL);
            } catch(IOException | RuntimeException ignored) {
                // A valid image may have missing or unreadable metadata.
            }
        }
        opts.inJustDecodeBounds=false;
        opts.inScaled=false;
        opts.inMutable=true;
        opts.inPreferredConfig=Bitmap.Config.ARGB_8888;
        opts.inSampleSize=1;
        while(edge/opts.inSampleSize>=2*EDGE) opts.inSampleSize*=2;
        Bitmap source=BitmapFactory.decodeByteArray(data,0,size,opts);
        if(source==null) throw new IOException("Não foi possível decodificar a foto.");
        if(orientation==ORIENTATION_NORMAL && source.getConfig()==Bitmap.Config.ARGB_8888 &&
                Math.max(source.getWidth(),source.getHeight())<=EDGE) return source;
        try {return render(source,orientation);}
        finally {source.recycle();}
    }

    private static Bitmap render(Bitmap source,int orientation) {
        int w=source.getWidth(),h=source.getHeight();
        float scale=Math.min(1f,(float)EDGE/Math.max(w,h));
        w=Math.max(1,Math.round(w*scale));
        h=Math.max(1,Math.round(h*scale));
        boolean swap=orientation>=ORIENTATION_TRANSPOSE && orientation<=ORIENTATION_ROTATE_270;
        Bitmap photo=Bitmap.createBitmap(swap?h:w,swap?w:h,Bitmap.Config.ARGB_8888);
        Canvas canvas=new Canvas(photo);
        canvas.translate(photo.getWidth()/2f,photo.getHeight()/2f);
        switch(orientation) {
            case ORIENTATION_FLIP_HORIZONTAL: canvas.scale(-1,1);break;
            case ORIENTATION_ROTATE_180: canvas.rotate(180);break;
            case ORIENTATION_FLIP_VERTICAL: canvas.scale(1,-1);break;
            case ORIENTATION_TRANSPOSE: canvas.rotate(90);canvas.scale(1,-1);break;
            case ORIENTATION_ROTATE_90: canvas.rotate(90);break;
            case ORIENTATION_TRANSVERSE: canvas.rotate(90);canvas.scale(-1,1);break;
            case ORIENTATION_ROTATE_270: canvas.rotate(-90);break;
        }
        canvas.translate(-w/2f,-h/2f);
        canvas.drawBitmap(source,null,new Rect(0,0,w,h),new Paint(Paint.FILTER_BITMAP_FLAG));
        return photo;
    }
}
