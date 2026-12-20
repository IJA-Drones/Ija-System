package br.com.ijadrones.larvascan;

import android.content.res.ColorStateList;
import android.graphics.drawable.*;
import android.view.View;
import android.widget.*;

/** Shared colors, focus states and vector icons for the home screen and player. */
final class ScanStyle {
    static final int BG=0xff09111b, INK=0xfff4f8ff, MINT=0xff53e6c1, MUTED=0xffb0c3d3;
    private static final int PANEL=0xff142331, EDGE=0xff2a3e50;
    private static final int[] DISABLED={-android.R.attr.state_enabled};
    private static final int[] SELECTED={android.R.attr.state_selected};
    private static final int[] FOCUSED={android.R.attr.state_focused};
    private static final int[] DEFAULT={};
    private static final int[] ICONS={R.drawable.ic_water,R.drawable.ic_near,R.drawable.ic_shallow,
            R.drawable.ic_larvae,R.drawable.ic_people,R.drawable.ic_faces,R.drawable.ic_cars};

    private ScanStyle() {}

    private static int dp(View v,int value) {
        return Math.round(v.getResources().getDisplayMetrics().density*value);
    }

    static GradientDrawable surface(View v,int color,int stroke,int radius) {
        GradientDrawable shape=new GradientDrawable();
        shape.setCornerRadius(dp(v,radius));
        shape.setColor(color);
        if(stroke!=0) shape.setStroke(dp(v,1),stroke);
        return shape;
    }

    static void paint(Button b,boolean primary) {
        style(b,primary,false);
    }

    private static void style(Button b,boolean primary,boolean mode) {
        int radius=mode?11:9;
        StateListDrawable bg=new StateListDrawable();
        bg.addState(DISABLED,surface(b,0xff15202c,0,radius));
        bg.addState(FOCUSED,surface(b,primary?MINT:0xff204053,INK,radius));
        if(mode) bg.addState(SELECTED,surface(b,0xff103738,MINT,radius));
        bg.addState(DEFAULT,surface(b,primary?MINT:PANEL,primary?0:EDGE,radius));
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x455cebd0),bg,null));
        b.setTextColor(new ColorStateList(new int[][]{DISABLED,SELECTED,DEFAULT},
                new int[]{0xff9fb1c1,mode?MINT:INK,primary?BG:INK}));
    }

    static void icon(TextView v,int resource,int size,boolean above) {
        Drawable image=v.getContext().getDrawable(resource).mutate();
        int side=dp(v,size);
        image.setBounds(0,0,side,side);
        image.setTintList(v.getTextColors());
        v.setCompoundDrawables(above?null:image,above?image:null,null,null);
        v.setCompoundDrawablePadding(dp(v,above?5:7));
    }

    static void mode(Button b,int stage,boolean side,boolean small) {
        style(b,false,true);
        boolean stack=!side && !small;
        b.setGravity(android.view.Gravity.CENTER_VERTICAL |
                (side?android.view.Gravity.START:android.view.Gravity.CENTER_HORIZONTAL));
        int inset=dp(b,side?(small?8:12):small?10:0);
        int vertical=stack?dp(b,13):0;
        b.setPadding(inset,vertical,0,vertical);
        b.setTextSize(small?12:14);
        icon(b,stage<0?R.drawable.ic_more:ICONS[stage],stack?24:small?16:19,stack);
    }
}
