package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;

/** Sparse, reusable luminance preview. Ignore the outer controls of Pilot 2. */
final class PeopleScene {
    static final int W=80,H=45;
    private final Bitmap tiny=Bitmap.createBitmap(W,H,Bitmap.Config.ARGB_8888);
    private final Canvas canvas=new Canvas(tiny);
    private final Rect bounds=new Rect(0,0,W,H);
    private final int[] grid=new int[W*H];
    private final byte[] previous=new byte[W*H];
    private boolean ready;

    void reset() {ready=false;}
    void close() {tiny.recycle();}

    // Fraction of area changed, in percent. A hard pan should not leave stale boxes.
    int update(Bitmap input) {
        canvas.drawBitmap(input,null,bounds,null);
        tiny.getPixels(grid,0,W,0,0,W,H);
        int changed=0;
        for(int y=6;y<39;y++) for(int i=y*W+10;i<y*W+70;i++) {
            int c=grid[i];
            int value=(((c>>16)&255)+2*((c>>8)&255)+(c&255))>>2;
            if(Math.abs(value-(previous[i]&255))>32) changed++;
            previous[i]=(byte)value;
            grid[i]=value;
        }
        int change=ready?100*changed/(60*33):0;
        ready=true;
        return change;
    }

    // Texture distribution is a weak perspective cue. Near-uniform frames
    // and ambiguous gradients abstain. This is not a gimbal reading.
    AutoPeople.Profile perspective() {
        int tx=0,bx=0,mx=0,ty=0,by=0,my=0;
        for(int y=6;y<39;y++) for(int x=10;x<70;x++) {
            int i=y*W+x;
            if(x<69) {
                int d=Math.abs(grid[i+1]-grid[i]);
                mx+=d;
                if(y<18) tx+=d;
                if(y>=27) bx+=d;
            }
            if(y<38) {
                int d=Math.abs(grid[i+W]-grid[i]);
                my+=d;
                if(y<18) ty+=d;
                if(y>=26) by+=d;
            }
        }
        if(mx+my<4*(59*33+60*32)) return null;
        float contrast=.5f*((bx-tx)*33f/(12*(59*33+mx))+(by-ty)*32f/(12*(60*32+my)));
        if(contrast<=-.16f) return AutoPeople.Profile.AERIAL;
        if(contrast>=-.10f) return AutoPeople.Profile.VERTICAL;
        return null;
    }
}
