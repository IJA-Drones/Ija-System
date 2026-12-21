package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import java.nio.ByteBuffer;

/** Output belongs to the encoder until reclaim(). Scratch belongs only to the capture worker. */
final class ScreenPreview {
    private Bitmap scratch,spare;
    private ByteBuffer packed;
    private boolean closed;

    private synchronized Bitmap take(int w,int h,int edge) {
        float scale=Math.min(1f,edge/(float)Math.max(w,h));
        int dw=Math.max(1,Math.round(w*scale)),dh=Math.max(1,Math.round(h*scale));
        Bitmap image=spare;
        spare=null;
        if(image!=null) {
            if(image.getWidth()==dw && image.getHeight()==dh) return image;
            image.recycle();
        }
        image=Bitmap.createBitmap(dw,dh,Bitmap.Config.ARGB_8888);
        image.setHasAlpha(false);
        return image;
    }

    synchronized void reclaim(Bitmap image) {
        if(closed || spare!=null) image.recycle();
        else spare=image;
    }

    private static Canvas scale(Bitmap source,int width,Bitmap target) {
        Canvas canvas=new Canvas(target);
        Rect visible=source.getWidth()==width?null:new Rect(0,0,width,source.getHeight());
        canvas.drawBitmap(source,visible,new Rect(0,0,target.getWidth(),target.getHeight()),
                new Paint(Paint.FILTER_BITMAP_FLAG));
        return canvas;
    }

    // Main thread. Draw on the same frame as the inference, outside the detector's memory.
    Bitmap marked(Bitmap frame,FrameAnalyzer.Result result,ScanView marks,int edge) {
        Bitmap copy=take(frame.getWidth(),frame.getHeight(),edge);
        Canvas canvas=scale(frame,frame.getWidth(),copy);
        marks.layout(0,0,copy.getWidth(),copy.getHeight());
        marks.show(null,result,"IA · "+Detector.TITLES[result.stage]);
        marks.draw(canvas);
        return copy;
    }

    // Use a single native copy for packed input. When scaling padded input, crop the
    // padding in the same draw operation if the ImageReader includes the last row's padding.
    Bitmap copy(int w,int h,ByteBuffer source,int pitch,int step,int edge) {
        if(w<1 || h<1 || step!=4 || pitch<w*4 ||
                source.remaining()<(long)pitch*(h-1)+w*4) return null;
        Bitmap result=take(w,h,edge);
        ByteBuffer raw=source.duplicate();
        boolean scale=result.getWidth()!=w || result.getHeight()!=h;
        int stride=w;
        if(pitch!=w*4) {
            if(scale && pitch%4==0 && pitch-w*4<=1024 && raw.remaining()>=(long)pitch*h) {
                stride=pitch/4;
            } else {
                int bytes=w*h*4;
                if(packed==null || packed.capacity()!=bytes) packed=ByteBuffer.allocateDirect(bytes);
                packed.clear();
                int offset=raw.position();
                for(int row=0;row<h;row++) {
                    int begin=offset+pitch*row;
                    raw.limit(begin+w*4);
                    raw.position(begin);
                    packed.put(raw);
                }
                packed.flip();
                raw=packed;
            }
        }
        if(!scale) result.copyPixelsFromBuffer(raw);
        else {
            if(scratch==null || scratch.getWidth()!=stride || scratch.getHeight()!=h) {
                if(scratch!=null) scratch.recycle();
                scratch=Bitmap.createBitmap(stride,h,Bitmap.Config.ARGB_8888);
                scratch.setHasAlpha(false);
            }
            scratch.copyPixelsFromBuffer(raw);
            scale(scratch,w,result);
        }
        return result;
    }

    synchronized void release() {
        closed=true;
        if(spare!=null) spare.recycle();
        if(scratch!=null) scratch.recycle();
        spare=scratch=null;
        packed=null;
    }
}
