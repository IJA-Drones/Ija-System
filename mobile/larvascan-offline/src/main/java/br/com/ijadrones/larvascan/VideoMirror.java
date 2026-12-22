package br.com.ijadrones.larvascan;

import android.graphics.SurfaceTexture;
import android.opengl.EGL14;
import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLExt;
import android.opengl.EGLSurface;
import android.os.Handler;
import android.view.Surface;

import java.io.Closeable;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;

import static android.opengl.GLES11Ext.GL_TEXTURE_EXTERNAL_OES;
import static android.opengl.GLES20.*;

/**
 * With analysis enabled, a single projection feeds the encoder on the GPU.
 * Read back only the samples requested by the existing detector. All EGL calls
 * and the callback run on the service's capture worker.
 */
final class VideoMirror implements Closeable {
    interface Failure {void failed(String stage);}
    private static final class StartupFailure extends IllegalStateException {
        StartupFailure(String stage,Throwable cause) {super(stage,cause);}
    }
    static String reason(Throwable problem) {
        return problem instanceof StartupFailure?problem.getMessage():"GPU";
    }

    abstract static class Samples {
        final int width,height;
        Samples(int width,int height) {this.width=width;this.height=height;}
        abstract boolean requested();
        abstract void accept(ByteBuffer pixels);
    }

    // Pace before drawing, never by discarding already compressed P-frames.
    static final class Pacer {
        private final long interval;
        private long next;
        Pacer(int fps) {interval=1000000000L/fps;}
        boolean due(long stamp) {
            if(stamp+2000000L<next) return false;
            next=Math.max(next,stamp-2000000L)+interval;
            return true;
        }
    }

    private static final String VERTEX="attribute vec2 p; uniform mat4 matrix; uniform float flip;"
            +"varying mediump vec2 uv; void main(){gl_Position=vec4(p,0.,1.);"
            +"vec2 q=vec2(p.x,p.y*flip)*0.5+0.5;uv=(matrix*vec4(q,0.,1.)).xy;}";
    private static final String FRAGMENT="#extension GL_OES_EGL_image_external : require\n"
            +"precision mediump float; uniform samplerExternalOES src; varying mediump vec2 uv;"
            +"void main(){gl_FragColor=texture2D(src,uv);}";
    private static final int EGL_RECORDABLE_ANDROID=0x3142;
    private final int width,height;
    private final Samples samples;
    private final Pacer pacer;
    private final Failure failure;
    private String stage="GPU · EGL";
    private final FloatBuffer quad=ByteBuffer.allocateDirect(32).order(ByteOrder.nativeOrder()).asFloatBuffer();
    private final float[] transform=new float[16];
    private EGLDisplay display=EGL14.EGL_NO_DISPLAY;
    private EGLContext context=EGL14.EGL_NO_CONTEXT;
    private EGLSurface output=EGL14.EGL_NO_SURFACE;
    private SurfaceTexture texture;
    private Surface input;
    private int flip,matrix,sampleBuffer;
    private ByteBuffer pixels;
    private boolean closed,failed;

    VideoMirror(int width,int height,Surface encoder,Handler worker,Samples samples,int fps,Failure failure) {
        this.width=width;
        this.height=height;
        this.samples=samples;
        this.failure=failure;
        pacer=new Pacer(fps);
        try {
            initialize(encoder);
            texture.setOnFrameAvailableListener(this::draw,worker);
        } catch(RuntimeException | LinkageError | OutOfMemoryError problem) {
            close();
            throw new StartupFailure(stage,problem);
        }
    }

    Surface surface() {return input;}

    private static void check(boolean ok) {
        if(!ok) throw new IllegalStateException("Shared display unavailable");
    }

    private static int shader(int type,String source) {
        int name=glCreateShader(type);
        glShaderSource(name,source);
        glCompileShader(name);
        int[] status={0};
        glGetShaderiv(name,GL_COMPILE_STATUS,status,0);
        check(status[0]!=0);
        return name;
    }

    private void initialize(Surface encoder) {
        display=EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY);
        check(EGL14.eglInitialize(display,null,0,null,0));
        // A recording surface can be RGBX. Only the offscreen sample needs RGBA.
        int[] attrs={EGL14.EGL_RED_SIZE,8,EGL14.EGL_GREEN_SIZE,8,EGL14.EGL_BLUE_SIZE,8,
                EGL14.EGL_RENDERABLE_TYPE,EGL14.EGL_OPENGL_ES2_BIT,
                EGL14.EGL_SURFACE_TYPE,EGL14.EGL_WINDOW_BIT,EGL_RECORDABLE_ANDROID,1,EGL14.EGL_NONE};
        EGLConfig[] configs=new EGLConfig[1];
        int[] status={0};
        check(EGL14.eglChooseConfig(display,attrs,0,configs,0,1,status,0) && status[0]==1);
        context=EGL14.eglCreateContext(display,configs[0],EGL14.EGL_NO_CONTEXT,
                new int[]{EGL14.EGL_CONTEXT_CLIENT_VERSION,2,EGL14.EGL_NONE},0);
        output=EGL14.eglCreateWindowSurface(display,configs[0],encoder,new int[]{EGL14.EGL_NONE},0);
        check(context!=EGL14.EGL_NO_CONTEXT && output!=EGL14.EGL_NO_SURFACE);
        check(EGL14.eglMakeCurrent(display,output,output,context));

        stage="GPU · programa";
        int program=glCreateProgram();
        glAttachShader(program,shader(GL_VERTEX_SHADER,VERTEX));
        glAttachShader(program,shader(GL_FRAGMENT_SHADER,FRAGMENT));
        glLinkProgram(program);
        glGetProgramiv(program,GL_LINK_STATUS,status,0);
        check(status[0]!=0);
        glUseProgram(program);
        int position=glGetAttribLocation(program,"p");
        matrix=glGetUniformLocation(program,"matrix");
        flip=glGetUniformLocation(program,"flip");
        glUniform1i(glGetUniformLocation(program,"src"),0);
        quad.put(new float[]{-1,-1,1,-1,-1,1,1,1}).rewind();
        glEnableVertexAttribArray(position);
        glVertexAttribPointer(position,2,GL_FLOAT,false,0,quad);
        glViewport(0,0,width,height);
        glGenTextures(1,status,0);
        glBindTexture(GL_TEXTURE_EXTERNAL_OES,status[0]);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_EXTERNAL_OES,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
        check(glGetError()==GL_NO_ERROR);
        stage="GPU · textura";
        texture=new SurfaceTexture(status[0]);
        texture.setDefaultBufferSize(width,height);
        input=new Surface(texture);
    }

    // Some recording surfaces are write-only or converted to YUV by the driver.
    // Keep the detector readback off that surface and allocate only on demand.
    private void prepareSample(int w,int h) {
        int[] id=new int[1];
        glGenTextures(1,id,0);
        glBindTexture(GL_TEXTURE_2D,id[0]);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA,w,h,0,GL_RGBA,GL_UNSIGNED_BYTE,null);
        int color=id[0];
        glBindTexture(GL_TEXTURE_2D,0);
        glGenFramebuffers(1,id,0);
        sampleBuffer=id[0];
        glBindFramebuffer(GL_FRAMEBUFFER,sampleBuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,color,0);
        check(sampleBuffer!=0 && glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE);
        pixels=ByteBuffer.allocateDirect(w*h*4).order(ByteOrder.nativeOrder());
    }

    private long previous;
    private void draw(SurfaceTexture source) {
        if(closed || failed) return;
        try {
            stage="GPU · textura";
            source.updateTexImage();
            long stamp=source.getTimestamp();
            if(stamp<=previous) return;
            previous=stamp;
            if(!pacer.due(stamp)) return;
            source.getTransformMatrix(transform);
            glUniformMatrix4fv(matrix,1,false,transform,0);
            if(samples!=null && samples.requested()) {
                stage="GPU · leitura";
                // glReadPixels starts at the bottom. Render the sample upside
                // down once so the detector receives top-left RGBA as before.
                // Downsample in the viewport. Only the detector input crosses to the CPU.
                int w=samples.width,h=samples.height;
                if(pixels==null) prepareSample(w,h);
                else glBindFramebuffer(GL_FRAMEBUFFER,sampleBuffer);
                glViewport(0,0,w,h);
                glUniform1f(flip,-1f);
                glDrawArrays(GL_TRIANGLE_STRIP,0,4);
                pixels.clear();
                glReadPixels(0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
                check(glGetError()==GL_NO_ERROR);
                glBindFramebuffer(GL_FRAMEBUFFER,0);
                glViewport(0,0,width,height);
                samples.accept(pixels);
            }
            // Preserve the original timestamps. Never repeat a stationary screen.
            stage="GPU · envio";
            glUniform1f(flip,1f);
            glDrawArrays(GL_TRIANGLE_STRIP,0,4);
            check(glGetError()==GL_NO_ERROR);
            check(EGLExt.eglPresentationTimeANDROID(display,output,stamp));
            check(EGL14.eglSwapBuffers(display,output));
        } catch(RuntimeException | LinkageError | OutOfMemoryError problem) {
            failed=true;
            failure.failed(stage);
        }
    }

    @Override public void close() {
        if(closed) return;
        closed=true;
        if(input!=null) input.release();
        if(texture!=null) texture.release();
        pixels=null;
        if(display!=EGL14.EGL_NO_DISPLAY) {
            EGL14.eglMakeCurrent(display,EGL14.EGL_NO_SURFACE,EGL14.EGL_NO_SURFACE,EGL14.EGL_NO_CONTEXT);
            if(output!=EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(display,output);
            if(context!=EGL14.EGL_NO_CONTEXT) EGL14.eglDestroyContext(display,context);
            EGL14.eglReleaseThread();
            EGL14.eglTerminate(display);
        }
    }
}
