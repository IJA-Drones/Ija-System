package br.com.ijadrones.larvascan;
import android.app.*;
import android.content.*;
import android.view.*;
import android.widget.*;
import static org.junit.Assert.*;
import org.junit.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowMediaPlayer;
import org.robolectric.shadows.ShadowToneGenerator;
import org.robolectric.util.ReflectionHelpers;
import android.os.Looper;
import android.graphics.SurfaceTexture;
import java.util.concurrent.*;
import java.io.File;
import android.os.Messenger;
import android.os.Handler;
import android.os.Message;
import org.robolectric.annotation.Implements;
import org.robolectric.annotation.Implementation;
import android.graphics.Bitmap;

import java.nio.ByteBuffer;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=22, qualifiers="w800dp-h480dp-land-mdpi")
public class ScreenTest {
    Button lookup(View v,String label) {
        if(v instanceof Button && ((Button)v).getText().toString().equals(label)) return (Button)v;
        if(v instanceof ViewGroup) {
            ViewGroup g=(ViewGroup)v;
            for(int i=0;i<g.getChildCount();i++) {
                Button b=lookup(g.getChildAt(i),label);
                if(b!=null) return b;
            }
        }
        return null;
    }
    private static void layoutAt(View top,int w,int h) {
        top.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
        top.layout(0,0,w,h);
    }
    private static void assertFits(String name,View view,int w,int h) {
        assertNotNull(name,view);
        assertTrue(name,view.isShown());
        int width=view.getWidth(),height=view.getHeight();
        int[] at=new int[2];
        view.getLocationInWindow(at);
        String bounds=name+" at ("+at[0]+","+at[1]+") "+width+"×"+height+" in "+w+"×"+h;
        assertTrue(bounds,width>0 && height>0);
        assertTrue(bounds,at[0]>=0 && at[1]>=0 && at[0]+width<=w+1 && at[1]+height<=h+1);
        android.graphics.Rect visible=new android.graphics.Rect();
        assertTrue(bounds,view.getLocalVisibleRect(visible));
        assertTrue(bounds+" visible="+visible,visible.width()>=width-1 && visible.height()>=height-1);
        if(view instanceof TextView) {
            TextView label=(TextView)view;
            float textWidth=label.getPaint().measureText(label.getText().toString());
            int space=width-label.getCompoundPaddingLeft()-label.getCompoundPaddingRight();
            assertTrue(bounds+" text="+label.getText(),space>=textWidth-1);
        }
    }
    private void compactLayout(boolean allModes) {
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            int w=a.getResources().getDisplayMetrics().widthPixels;
            int h=a.getResources().getDisplayMetrics().heightPixels;
            String[] modes=allModes?Detector.TITLES:new String[]{"Água","Larvas","Pessoas","Carros","Mais ▾"};
            for(String name:new String[]{"Pessoas","Carros","Água","Larvas","Carros"}) {
                lookup(top,name).performClick();
                layoutAt(top,w,h);
                for(String text:modes) assertFits(text,lookup(top,text),w,h);
                assertFits("Relatos",lookup(top,"Relatos"),w,h);
                if(name.equals("Pessoas")) assertFits("Auto",lookup(top,"Auto"),w,h);
                if(name.equals("Carros")) assertFits("Buscar placa",lookup(top,"Buscar placa"),w,h);
                assertFits("Ao vivo",lookup(top,"Ao vivo"),w,h);
                assertFits("Abrir vídeo",lookup(top,"Abrir vídeo"),w,h);
            }
            assertTrue(lookup(top,"Carros").isSelected());
            assertTrue(lookup(top,"Aéreo").isShown());
            lookup(top,"Aéreo").performClick();
            assertTrue(lookup(top,"Leve").isShown());
            lookup(top,"Leve").performClick();
            lookup(top,"Registros").performClick();
            AlertDialog history=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(history.isShowing());history.dismiss();
            if(allModes) {
                assertNull(lookup(top,"Mais ▾"));
                lookup(top,"Água rasa").performClick();
            } else {
                lookup(top,"Mais ▾").performClick();
                Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(1);
            }
            advance(80);
            assertEquals(Detector.SHALLOW,(int)ReflectionHelpers.getField(a,"mode"));
            lookup(top,"Carros").performClick();
            a.onActivityResult(12,Activity.RESULT_OK,new Intent());
            advance(50);
            Intent service=Shadows.shadowOf(a).getNextStartedService();
            assertEquals(Detector.CARS,service.getIntExtra("mode",-1));
            assertTrue(service.getBooleanExtra("aerial",false));
            assertFalse(service.getBooleanExtra("autoPeople",true));
            assertEquals(LiveService.class.getName(),service.getComponent().getClassName());
        }
    }
    @Test @Config(qualifiers="w640dp-h360dp-land-mdpi") public void compactToolbar640(){compactLayout(false);}
    @Test @Config(qualifiers="w960dp-h540dp-land-xhdpi") public void compactToolbar1080(){compactLayout(true);}
    @Test @Config(qualifiers="w540dp-h320dp-land-mdpi") public void compactToolbar540(){compactLayout(false);}

    private void compactPlayer() {
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            android.util.DisplayMetrics screen=a.getResources().getDisplayMetrics();
            int w=screen.widthPixels,h=screen.heightPixels-Math.round(60*screen.density);
            lookup(top,"Carros").performClick();
            ReflectionHelpers.callInstanceMethod(a,"showPlayer",ReflectionHelpers.ClassParameter.from(boolean.class,true));
            // Exercise the most crowded layout without opening a decoder or starting a worker.
            for(String name:new String[]{"transport","reference","review"}) {
                View control=ReflectionHelpers.getField(a,name);
                control.setVisibility(View.VISIBLE);
            }
            TextView time=ReflectionHelpers.getField(a,"time");
            time.setText("00:32.1 / 12:00.0");
            ReflectionHelpers.setField(a,"enabled",true);
            ReflectionHelpers.callInstanceMethod(a,"lockPlayback",ReflectionHelpers.ClassParameter.from(boolean.class,true));
            View header=ReflectionHelpers.getField(a,"header");
            View rail=ReflectionHelpers.getField(a,"rail");
            Button fullscreen=ReflectionHelpers.getField(a,"fullscreen");
            layoutAt(top,w,h);
            assertFits("Ao vivo",lookup(header,"Ao vivo"),w,h);
            assertFits("Carros",lookup(rail,"Carros"),w,h);
            assertTrue(lookup(rail,"Carros").isSelected());
            for(String name:new String[]{"transport","toggle","ai","speedButton","seek","time",
                    "reference","review","fullscreen","choose","canvas"}) {
                assertFits(name,ReflectionHelpers.getField(a,name),w,h);
            }
            fullscreen.performClick();
            layoutAt(top,w,h);
            assertFalse(header.isShown());
            assertFalse(rail.isShown());
            assertFits("transport",ReflectionHelpers.getField(a,"transport"),w,h);
            assertFits("fullscreen",fullscreen,w,h);
            assertFits("canvas",ReflectionHelpers.getField(a,"canvas"),w,h);
            fullscreen.performClick();
            layoutAt(top,w,h);
            assertTrue(header.isShown());
            assertTrue(rail.isShown());
            ReflectionHelpers.callInstanceMethod(a,"showPlayer",ReflectionHelpers.ClassParameter.from(boolean.class,false));
            layoutAt(top,w,h);
            assertFalse(rail.isShown());
            assertFits("Abrir vídeo",lookup(top,"Abrir vídeo"),w,h);
            assertFits("Ao vivo",lookup(top,"Ao vivo"),w,h);
            assertTrue(lookup(top,"Carros").isSelected());
        }
    }
    @Test @Config(qualifiers="w640dp-h360dp-land-mdpi") public void compactPlayer640(){compactPlayer();}
    @Test @Config(qualifiers="w960dp-h540dp-land-xhdpi") public void compactPlayer1080(){compactPlayer();}
    @Test @Config(qualifiers="w540dp-h320dp-land-mdpi") public void compactPlayer540(){compactPlayer();}

    @Test @Config(sdk=34,qualifiers="w960dp-h480dp-land-xhdpi")
    @org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
    public void whiteLauncherMarkFitsCircularMasks() {
        Application app=RuntimeEnvironment.getApplication();
        assertEquals("IJA Drones",app.getApplicationInfo().loadLabel(app.getPackageManager()).toString());
        android.graphics.drawable.Drawable icon=app.getDrawable(R.drawable.ic_launcher);
        Bitmap image=Bitmap.createBitmap(192,192,Bitmap.Config.ARGB_8888);
        try {
            icon.setBounds(0,0,192,192);
            icon.draw(new android.graphics.Canvas(image));
            int white=0;
            for(int y=0;y<192;y++) for(int x=0;x<192;x++) {
                int color=image.getPixel(x,y);
                if(android.graphics.Color.red(color)<220) continue;
                assertTrue(android.graphics.Color.green(color)>=220 && android.graphics.Color.blue(color)>=220);
                assertTrue("Logo fora da máscara circular",Math.hypot(x-95.5,y-95.5)<96);
                white++;
            }
            assertTrue("Logo ausente",white>1000);
        } finally {image.recycle();}
    }

    @Test public void lightCarDetectorSharesWeightsAndRoundTripsTheCarBox() throws Exception {
        assertTrue(Detector.directOnnx(Detector.CARS));
        assertTrue(Detector.nano(Detector.CARS));
        assertEquals(Detector.FILES[Detector.PEOPLE],Detector.FILES[Detector.CARS]);
        Detector.Box b=new Detector.Box(Detector.CAR_BOX,.8f,.1f,.2f,.4f,.5f);
        FrameAnalyzer.Result r=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),41,false,Detector.CARS);
        FrameAnalyzer.Result out=AnalysisService.decode(AnalysisService.encode(r),Detector.CARS);
        assertEquals(Detector.CAR_BOX,out.boxes.get(0).kind);
        assertTrue(out.label().contains("1 carro"));
        assertFalse(LarvaAlert.present(out));
        android.graphics.Rect region=VehicleClient.region(b,1280,720);
        assertTrue(region.contains(129,145));
        assertTrue(region.width()>380 && region.height()>210);
        Bitmap shot=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
        Bitmap preview=VehicleClient.preview(shot);
        assertTrue(preview.getWidth()*preview.getHeight()<=125000);
        ScanView overlay=new ScanView(RuntimeEnvironment.getApplication(),true);
        overlay.layout(0,0,540,320);overlay.show(null,out,out.label());
        overlay.draw(new android.graphics.Canvas(shot));
        shot.recycle();preview.recycle();
    }
    @Test public void aerialDecoderMapsPaddedCoordinatesAndFiltersOtherClasses() {
        int plane=25*15,anchor=7*25+12;
        float[] classes=new float[22*plane],dist=new float[64*plane];
        java.util.Arrays.fill(classes,-20f);
        classes[4*plane+anchor]=3;
        classes[4*plane+anchor+1]=1;
        classes[6*plane+anchor+1]=5; // bus beats the car logit
        for(int side=0;side<4;side++) dist[(side*16+1)*plane+anchor]=40;
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        Aerial.level(boxes,new java.util.ArrayList<>(),java.nio.FloatBuffer.wrap(classes),java.nio.FloatBuffer.wrap(dist),32,800,450);
        assertEquals(1,boxes.size());
        Detector.Box car=boxes.get(0);
        assertEquals(Detector.CAR_BOX,car.kind);
        assertEquals(368f/800,car.left,.0001);
        assertEquals(193f/450,car.top,.0001);
        assertEquals(257f/450,car.bottom,.0001);
        assertEquals(.95257f,car.score,.0001);
    }
    @Test public void peopleOutputChecksDimensionsAndLandscapePadding() {
        assertEquals(1216,AerialPeople.WIDTH);
        assertEquals(688,AerialPeople.HEIGHT);
        assertEquals(1216./1920,AerialPeople.fit(1920,1080),1e-7);
        try {
            AerialPeople.decode(java.nio.FloatBuffer.allocate(20*60*100),1920,1080);
            fail("stale 800x480 output");
        } catch(IllegalArgumentException expected) {}
    }

    @Test public void smallPeopleRequireSupportAndMapTheSameSubcellInBothHeads() {
        int plane=152*86,i=29*152+49;
        float[] raw=new float[40*plane];
        for(int group=0;group<8;group++) java.util.Arrays.fill(raw,group*5*plane,(group*5+1)*plane,-20f);
        java.nio.FloatBuffer data=java.nio.FloatBuffer.wrap(raw);
        raw[0]=4;
        raw[2*plane]=-3; // points beyond the top of the visible image
        raw[15*plane+i]=.5f;
        assertTrue(AerialPeople.decode(data,1920,1080).isEmpty());
        raw[15*plane+i]=4;
        assertTrue(AerialPeople.decode(data,1920,1080).isEmpty());
        raw[35*plane+i]=4;
        java.util.List<Detector.Box> boxes=AerialPeople.decode(data,1920,1080);
        assertEquals(1,boxes.size());
        assertEquals(Detector.PERSON_BOX,boxes.get(0).kind);
        assertEquals(393f/1216,boxes.get(0).left,.0001);
        assertEquals(229f/684,boxes.get(0).top,.0001);
        raw[15*plane+i]=1.2f;
        raw[10*plane+i]=1.1f;
        raw[11*plane+i]=1; // second vote points to the same center
        raw[35*plane+i]=1;
        raw[30*plane+i]=1;
        raw[31*plane+i]=1;
        boxes=AerialPeople.decode(data,1920,1080);
        assertEquals(1,boxes.size());
        assertEquals(393f/1216,boxes.get(0).left,.0001);
    }

    @Test public void peopleVotesRejectWeakClustersAndPreserveTwoAdjacentPeople() {
        java.util.List<Detector.Box> votes=new java.util.ArrayList<>();
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        for(int i=0;i<12;i++) votes.add(new Detector.Box(Detector.PERSON_BOX,.35f,.07f,.2f,.08f,.22f));
        AerialPeople.fuse(votes,boxes);
        assertTrue(boxes.isEmpty());
        votes.clear();
        for(float x:new float[]{.09f,.10f}) {
            for(int i=0;i<6;i++) votes.add(new Detector.Box(Detector.PERSON_BOX,.65f,x,.2f,x+.011f,.22f));
        }
        AerialPeople.fuse(votes,boxes);
        assertEquals(2,boxes.size());
        assertEquals(.65f,boxes.get(0).score,.0001f);
    }

    @Test public void verticalKeepsStaticPeopleAndRequiresModelEvidenceForMotion() {
        VerticalPeople view=new VerticalPeople();
        int[] frame=new int[AerialPeople.WIDTH*AerialPeople.HEIGHT];
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        view.begin(frame,1216,684,0,false);
        view.accept(boxes,.7f,1.2f,.495f,.49f,.505f,.51f);
        assertTrue(boxes.isEmpty());
        view.accept(boxes,.9f,1.95f,.495f,.49f,.505f,.51f);
        assertEquals(1,boxes.size());
        assertEquals(.5f,(boxes.get(0).left+boxes.get(0).right)/2,.0001);
        assertTrue(boxes.get(0).left<.495f);
        view.remember();
        boxes.clear();
        for(int i=-3;i<=3;i++) for(int j=-3;j<=3;j++) frame[(344+i)*1216+608+j]=0xffffffff;
        view.begin(frame,1216,684,400,false);
        view.accept(boxes,.35f,.5f,.495f,.49f,.505f,.51f);
        assertTrue(boxes.isEmpty());
        view.accept(boxes,.7f,1.2f,.495f,.49f,.505f,.51f);
        assertEquals(1,boxes.size());
        view.remember();
        boxes.clear();
        view.begin(frame,1216,684,800,false);
        view.accept(boxes,.7f,1.2f,.495f,.49f,.505f,.51f);
        assertTrue(boxes.isEmpty());
    }

    @Test public void verticalLimitsPaddingForCrowdsAndClipsIsolatedMarksAtBorders() {
        VerticalPeople view=new VerticalPeople();
        view.begin(new int[1216*688],1216,684,0,false);
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        for(int i=0;i<4;i++) {
            float x=.30f+i*.015f;
            boxes.add(new Detector.Box(Detector.PERSON_BOX,.8f,x,.49f,x+.01f,.51f));
        }
        view.fitMargins(boxes);
        assertEquals(.30f,boxes.get(0).left,.00001);
        assertEquals(.31f,boxes.get(0).right,.00001);
        boxes.clear();
        boxes.add(new Detector.Box(Detector.PERSON_BOX,.8f,0,.98f,.01f,1));
        view.fitMargins(boxes);
        assertEquals(0,boxes.get(0).left,0);
        assertEquals(1,boxes.get(0).bottom,0);
        assertEquals(.01f+2f/1216,boxes.get(0).right,.00001);
    }

    @Test public void verticalCompensatesForTwoPixelDriftBeforeAcceptingLocalChanges() {
        VerticalPeople view=new VerticalPeople();
        int[] frame=new int[1216*688];
        for(int i=0;i<frame.length;i++) {
            int shade=64+((i*31+i/1216*7)%25);
            frame[i]=shade*0x010101;
        }
        view.begin(frame,1216,684,100,false);
        view.remember();
        System.arraycopy(frame,2,frame,0,frame.length-2);
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        for(int i=-3;i<=3;i++) for(int j=-3;j<=3;j++) frame[(344+i)*1216+608+j]=0xffffffff;
        view.begin(frame,1216,684,400,false);
        assertEquals(2,(int)ReflectionHelpers.getField(view,"offset"));
        view.accept(boxes,.65f,1.2f,.245f,.49f,.255f,.51f);
        assertTrue(boxes.isEmpty());
        view.accept(boxes,.65f,1.2f,.495f,.49f,.505f,.51f);
        assertEquals(1,boxes.size());
        Detector.Box found=boxes.get(0);
        assertEquals(.5f,(found.left+found.right)/2,1.01f/1216);
        assertEquals(.5f,(found.top+found.bottom)/2,1.01f/684);
        view.reset();
        view.begin(frame,1216,684,700,false);
        assertEquals(0,(int)ReflectionHelpers.getField(view,"offset"));
    }

    @Test public void verticalSuppressesDuplicatesAfterPaddingAndPreservesNeighbors() {
        VerticalPeople view=new VerticalPeople();
        int[] frame=new int[1216*688];
        view.begin(frame,1216,684,0,false);
        view.remember();
        view.begin(frame,1216,684,300,false);
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        for(int x:new int[]{50,55,66})
            boxes.add(new Detector.Box(Detector.PERSON_BOX,1-.005f*x,x/1216f,.20f,(x+8)/1216f,.212f));
        view.fitMargins(boxes);
        assertEquals(2,boxes.size());
        assertEquals(.75f,boxes.get(0).score,.0001f);
        assertEquals(.67f,boxes.get(1).score,.0001f);
    }

    @Test public void verticalDoesNotEnlargeTinyBoxesOnTexturedBackgrounds() {
        VerticalPeople view=new VerticalPeople();
        int[] frame=new int[1216*688];
        for(int i=0;i<frame.length;i++) frame[i]=((i+i/1216)&1)*0x00ffffff;
        view.begin(frame,1216,684,0,false);
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        boxes.add(new Detector.Box(Detector.PERSON_BOX,.8f,.25f,.20f,.26f,.212f));
        view.fitMargins(boxes);
        Detector.Box box=boxes.get(0);
        assertEquals(.25f+.5f/1216,box.left,.00001f);
        assertEquals(.26f-.5f/1216,box.right,.00001f);
        assertEquals(.206f,(box.top+box.bottom)/2,.00001f);
        view.remember();
        // Repeating patterns cannot justify global alignment on their own.
        for(int i=0;i<frame.length;i++) frame[i]^=0x000c0c0c;
        view.begin(frame,1216,684,300,false);
        assertEquals(0,(int)ReflectionHelpers.getField(view,"offset"));
    }

    @Test public void verticalDiscardsMotionAfterCutsSeeksAndResolutionChanges() {
        VerticalPeople view=new VerticalPeople();
        int[] frame=new int[AerialPeople.WIDTH*AerialPeople.HEIGHT];
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        for(int test=0;test<7;test++) {
            java.util.Arrays.fill(frame,0);
            view.begin(frame,1216,684,1000,false);
            view.remember();
            if(test==0) {
                java.util.Arrays.fill(frame,0xff555555);
                for(int i=-12;i<=12;i++) for(int j=-12;j<=12;j++) frame[(344+i)*1216+608+j]=0;
            }
            if(test==1) view.begin(frame,1216,684,1100,true);
            if(test==6) view.reset();
            for(int i=-3;i<=3;i++) for(int j=-3;j<=3;j++) frame[(344+i)*1216+608+j]=0xffffffff;
            view.begin(frame,1216,test==2?608:684,test==3?2600:test==4?800:test==5?1000:1300,false);
            view.accept(boxes,.7f,1.2f,.495f,.49f,.505f,.51f);
            assertTrue("case "+test,boxes.isEmpty());
        }
    }

    @Test public void aerialThresholdIsStricterOnlyAtTheVisibleBoundary() {
        int plane=25*15,row=7*25;
        float[] classes=new float[22*plane],dist=new float[64*plane];
        java.util.Arrays.fill(classes,-20f);
        for(int x:new int[]{0,6,12,24}) {
            int anchor=row+x;
            classes[4*plane+anchor]=x==6?-.25f:x==24?.6f:0f;
            for(int side=0;side<4;side++) dist[(side*16+1)*plane+anchor]=40;
        }
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        java.util.List<Detector.Box> votes=new java.util.ArrayList<>();
        Aerial.level(boxes,votes,java.nio.FloatBuffer.wrap(classes),java.nio.FloatBuffer.wrap(dist),32,800,450);
        assertEquals(2,votes.size());
        Aerial.recover(boxes,votes,800,450);
        assertEquals(2,boxes.size());
        assertEquals(.5f,boxes.get(0).score,.0001);
        assertEquals(368f/800,boxes.get(0).left,.0001);
        assertEquals(1f,boxes.get(1).right,.0001);
    }
    private static Detector.Box roof(float score,float x,float y) {
        return new Detector.Box(Detector.CAR_BOX,score,x,y,x+.05f,y+.04f);
    }
    private static java.util.List<Detector.Box> roofVotes(float x,float y) {
        return new java.util.ArrayList<>(java.util.Arrays.asList(
                roof(.25f,x+.002f,y),roof(.40f,x,y),roof(.32f,x-.002f,y)));
    }
    @Test public void aerialRecoveryNeedsThreeVotesAndThreeDistinctNearbyCars() {
        java.util.List<Detector.Box> cars=new java.util.ArrayList<>(java.util.Arrays.asList(
                roof(.8f,.35f,.45f),roof(.9f,.55f,.45f)));
        java.util.List<Detector.Box> votes=roofVotes(.45f,.45f);
        Aerial.recover(cars,votes,800,450);
        assertEquals(2,cars.size());
        cars.add(roof(.85f,.65f,.45f));
        Aerial.recover(cars,votes.subList(0,2),800,450);
        assertEquals(3,cars.size());
        Aerial.recover(cars,votes,800,450);
        assertEquals(4,cars.size());
        assertEquals(.40f,cars.get(3).score,.00001f);
        Aerial.recover(cars,votes,800,450);
        assertEquals(4,cars.size());
    }
    @Test public void aerialRecoveryRejectsClippedNestedAndIsolatedCandidates() {
        java.util.List<Detector.Box> cars=new java.util.ArrayList<>(java.util.Arrays.asList(
                roof(.88f,.10f,.45f),roof(.86f,.20f,.45f),roof(.90f,.30f,.45f)));
        Aerial.recover(cars,roofVotes(.01f,.45f),800,450);
        Aerial.recover(cars,roofVotes(.45f,.45f),800,450);
        assertEquals(3,cars.size());
        cars.add(new Detector.Box(Detector.CAR_BOX,.91f,.36f,.36f,.60f,.56f));
        Aerial.recover(cars,roofVotes(.38f,.45f),800,450);
        assertEquals(4,cars.size());
    }
    @Test public void aerialRecoveryDoesNotCountWeakVotesAsNeighbours() {
        java.util.List<Detector.Box> cars=new java.util.ArrayList<>(java.util.Arrays.asList(
                roof(.8f,.25f,.45f),roof(.9f,.35f,.45f),roof(.85f,.45f,.45f)));
        java.util.List<Detector.Box> votes=roofVotes(.535f,.45f);
        votes.addAll(roofVotes(.62f,.45f));
        Aerial.recover(cars,votes,800,450);
        assertEquals(4,cars.size());
        assertEquals(.535f,cars.get(3).left,.00001f);
    }
    @Test public void aerialSharpeningKeepsPaddingAndNeverChangesTheSource() {
        int plane=Aerial.WIDTH*Aerial.HEIGHT,first=15*Aerial.WIDTH;
        int[] pixels=new int[plane];
        java.util.Arrays.fill(pixels,0xff727272);
        java.util.Arrays.fill(pixels,first,plane-first,0xff646464);
        int center=plane/2+100;
        pixels[center]=0xff96ff00;
        java.nio.FloatBuffer rgb=java.nio.FloatBuffer.allocate(3*plane);
        Aerial.normalize(pixels,new float[plane],rgb,800,450);
        assertEquals(3*plane,rgb.position());
        assertEquals(114/255f,rgb.get(first-1),.0001);
        assertEquals(100/255f,rgb.get(first+10),.0001);
        assertEquals(180/255f,rgb.get(center),.0001);
        assertEquals(1f,rgb.get(plane+center),.0001);
        assertEquals(0f,rgb.get(plane*2+center),.0001);
        assertEquals(0xff96ff00,pixels[center]);
    }
    @Test public void nestedCabIsOneVehicleAndParkingLotSurvivesTransport() {
        Detector.Box cab=new Detector.Box(Detector.CAR_BOX,.95f,.15f,.1f,.29f,.30f);
        Detector.Box pickup=new Detector.Box(Detector.CAR_BOX,.86f,.1f,.1f,.3f,.45f);
        Detector.Box neighbour=new Detector.Box(Detector.CAR_BOX,.78f,.31f,.1f,.52f,.45f);
        java.util.List<Detector.Box> visible=Aerial.distinct(new java.util.ArrayList<>(
            java.util.Arrays.asList(cab,pickup,neighbour)));
        assertEquals(2,visible.size());
        assertTrue(visible.contains(pickup));
        assertTrue(visible.contains(neighbour));
        java.util.List<Detector.Box> lot=new java.util.ArrayList<>();
        for(int i=0;i<Aerial.LIMIT;i++) {
            float x=(i%12)/12f,y=(i/12)/8f;
            lot.add(new Detector.Box(Detector.CAR_BOX,.7f,x,y,x+.04f,y+.07f));
        }
        FrameAnalyzer.Result result=new FrameAnalyzer.Result(lot,67,false,Detector.CARS);
        android.os.Bundle data=AnalysisService.encode(result);
        FrameAnalyzer.Result decoded=AnalysisService.decode(data,Detector.CARS);
        assertEquals(Aerial.LIMIT,decoded.boxes.size());
        try {AnalysisService.decode(data,Detector.PEOPLE);fail("non-car limit");}
        catch(IllegalArgumentException expected) {}
        VehicleOverlay overlay=new VehicleOverlay(1);
        Bitmap screen=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        overlay.draw(new android.graphics.Canvas(screen),decoded.boxes,0,0,640,360);
        assertEquals(Aerial.LIMIT-1,overlay.hit(594,320,Aerial.LIMIT));
        screen.recycle();
    }
    @Test public void peopleTransportAccepts64PeopleButRejectsOverflowAndCars() {
        java.util.List<Detector.Box> crowd=new java.util.ArrayList<>();
        for(int i=0;i<64;i++) {
            float x=(i%8)/8f,y=(i/8)/8f;
            crowd.add(new Detector.Box(Detector.PERSON_BOX,.72f,x,y,x+.04f,y+.09f));
        }
        android.os.Bundle data=AnalysisService.encode(new FrameAnalyzer.Result(crowd,51,false,Detector.PEOPLE));
        FrameAnalyzer.Result decoded=AnalysisService.decode(data,Detector.PEOPLE);
        assertEquals(64,decoded.boxes.size());
        assertTrue(decoded.label().contains("64 possíveis pessoas"));
        for(Detector.Box box:decoded.boxes) assertEquals(Detector.PERSON_BOX,box.kind);
        crowd.add(crowd.get(0));
        android.os.Bundle overflow=AnalysisService.encode(new FrameAnalyzer.Result(crowd,51,false,Detector.PEOPLE));
        try {AnalysisService.decode(overflow,Detector.PEOPLE);fail("65 people");}
        catch(IllegalArgumentException expected) {}
        // Well within the limit, so a failure here must be due to the class.
        try {AnalysisService.decode(AnalysisService.encode(twoCars()),Detector.PEOPLE);fail("car in people mode");}
        catch(IllegalArgumentException expected) {}
    }

    @Test public void aerialPreviewIsReusedOnlyAfterReplyAndResizedOnRotation() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        java.util.ArrayList<Message> jobs=new java.util.ArrayList<>();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{jobs.add(Message.obtain(m));return true;}));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),worker.getBinder());
        Bitmap wide=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
        Bitmap tall=Bitmap.createBitmap(720,1280,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=new AnalysisClient(app,new AnalysisClient.Callback() {
            public void result(int id,int at,FrameAnalyzer.Result result) {}
            public void failure(String reason) {fail(reason);}
        })) {
            client.submit(1,0,Detector.CARS,wide,false,true,true,true);
            advance(100);
            Bitmap first=ReflectionHelpers.getField(client,"input");
            assertNotSame(wide,first);
            assertEquals(Bitmap.Config.RGB_565,first.getConfig());
            assertEquals(800,first.getWidth());assertEquals(450,first.getHeight());
            client.submit(2,0,Detector.CARS,tall,false,true,true,true);
            assertSame(first,ReflectionHelpers.getField(client,"input"));
            completeInference(jobs.get(0),-1);advance(100);
            client.submit(3,0,Detector.CARS,wide,false,true,true,true);
            assertSame(first,ReflectionHelpers.getField(client,"input"));
            advance(100);
            completeInference(jobs.get(1),-1);advance(100);
            client.submit(4,0,Detector.CARS,tall,false,true,true,true);
            Bitmap portrait=ReflectionHelpers.getField(client,"input");
            assertNotSame(first,portrait);
            assertEquals(270,portrait.getWidth());assertEquals(480,portrait.getHeight());
            assertFalse(wide.isRecycled());assertFalse(tall.isRecycled());
        } finally {wide.recycle();tall.recycle();}
    }
    @Test public void aerialWorkerFailureFallsBackToLightOnlyOnce() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        java.util.ArrayList<Message> jobs=new java.util.ArrayList<>();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{jobs.add(Message.obtain(m));return true;}));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),worker.getBinder());
        java.util.List<String> failures=new java.util.ArrayList<>();
        try(AnalysisClient client=new AnalysisClient(app,new AnalysisClient.Callback() {
            public void result(int id,int at,FrameAnalyzer.Result result) {fail();}
            public void failure(String reason) {failures.add(reason);}
        })) {
            Bitmap input=Bitmap.createBitmap(800,450,Bitmap.Config.RGB_565);
            client.submit(10,0,Detector.CARS,input,false,true,true,true);
            advance(100);
            for(int i=0;i<2;i++) {
                Message job=jobs.get(i);
                assertEquals(i==0,job.getData().getBoolean("aerial"));
                Message error=Message.obtain(null,1,job.arg1,job.arg2);
                error.getData().putString("error","modelo indisponível");
                job.replyTo.send(error);advance(100);
            }
            assertEquals(2,jobs.size());assertEquals(1,failures.size());
            input.recycle();
        }
    }
    @Test public void peopleBackupKeepsLiveFramesBoundedAndIgnoresLateReplies() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        java.util.List<Message> jobs=new java.util.ArrayList<>();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{jobs.add(Message.obtain(m));return true;}));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),worker.getBinder());
        java.util.List<Integer> delivered=new java.util.ArrayList<>();
        Bitmap capture=Bitmap.createBitmap(800,450,Bitmap.Config.ARGB_8888);
        try(AnalysisClient client=new AnalysisClient(app,new AnalysisClient.Callback() {
            public void result(int id,int at,FrameAnalyzer.Result result) {
                assertEquals(Detector.PEOPLE,result.stage);
                assertEquals(1,result.boxes.size());
                assertEquals(Detector.PERSON_BOX,result.boxes.get(0).kind);
                delivered.add(id);
            }
            public void failure(String reason) {fail(reason);}
        })) {
            client.submit(10,0,Detector.PEOPLE,capture,false,false,true,true,true);advance(100);
            Message first=jobs.get(0);
            assertTrue(first.getData().getBoolean("aerial"));
            assertTrue(first.getData().getBoolean("vertical"));
            Bitmap preview=first.getData().getParcelable("bitmap");
            assertEquals(Bitmap.Config.RGB_565,preview.getConfig());
            assertTrue(preview.getByteCount()<=768000);
            completeInference(first,Detector.CAR_BOX);advance(100);
            assertTrue(delivered.isEmpty());
            assertTrue(client.backup());
            assertEquals(2,jobs.size());
            Message retry=jobs.get(1);
            assertEquals(first.arg1,retry.arg1);assertEquals(Detector.PEOPLE,retry.arg2);
            assertFalse(retry.getData().getBoolean("aerial",true));
            assertFalse(retry.getData().getBoolean("vertical",true));
            Bitmap retryImage=retry.getData().getParcelable("bitmap");
            assertNotSame(preview,retryImage);
            assertTrue(retryImage.getWidth()*retryImage.getHeight()<=125000);
            completeInference(first,Detector.PERSON_BOX);advance(100);
            assertTrue(delivered.isEmpty());
            completeInference(retry,Detector.PERSON_BOX);advance(100);
            assertEquals(java.util.Collections.singletonList(10),delivered);
            // The live projection retains its original dimensions after the switch to Leve.
            client.submit(11,0,Detector.PEOPLE,capture,false,false,true,false);advance(100);
            Message light=jobs.get(2);
            assertFalse(light.getData().getBoolean("aerial",true));
            Bitmap scaled=light.getData().getParcelable("bitmap");
            assertTrue(scaled.getWidth()*scaled.getHeight()<=125000);
            assertTrue(scaled.getByteCount()<=500000);
            completeInference(light,Detector.PERSON_BOX);advance(100);
            assertEquals(java.util.Arrays.asList(10,11),delivered);
            assertFalse(capture.isRecycled());
        } finally {capture.recycle();}
    }

    @Test public void savedFleetRemainsSeparateFromHistory() throws Exception {
        if(!Boolean.getBoolean("withOS")) return;
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            a.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
            try(java.io.DataInputStream input=new java.io.DataInputStream(a.getAssets().open("veiculos/frota.bin"))) {
                java.util.List<VehicleVision.Vehicle> directory=VehicleVision.directory(input);
                assertEquals(3,directory.size());
                assertEquals("",VehicleVision.registered(directory,"ABC1234"));
                assertEquals("",VehicleVision.registered(directory,directory.get(0).suffix));
                assertEquals("Renault Master",directory.get(2).name);
            }
            VehicleBook.add(a,"","",VehicleVision.POSSIBLE,"Vídeo");
            assertEquals(1,VehicleBook.entries(a).length());
            assertFalse(VehicleBook.title("","Toyota Hilux",VehicleVision.POSSIBLE).contains("Hilux"));
            assertTrue(VehicleBook.title("ABC1234","Renault Master",VehicleVision.MATCH).contains("Renault"));
            a.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
            VehicleBook.show(a);
            AlertDialog menu=ShadowAlertDialog.getLatestAlertDialog();
            assertEquals("Frota",menu.getButton(AlertDialog.BUTTON_POSITIVE).getText().toString());
            menu.getButton(AlertDialog.BUTTON_POSITIVE).performClick();advance(100);
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            assertNotSame(menu,dialog);
            TextView roster=dialog.findViewById(android.R.id.message);
            assertTrue(roster.getText().toString().contains("Toyota Hilux"));
            assertTrue(roster.getText().toString().contains("Renault Master"));
            assertEquals(3,roster.getText().toString().split("\n").length);
            dialog.dismiss();
        }
    }
    private FrameAnalyzer.Result twoCars() {
        Detector.Box right=new Detector.Box(Detector.CAR_BOX,.93f,.62f,.3f,.95f,.75f);
        Detector.Box left=new Detector.Box(Detector.CAR_BOX,.51f,.1f,.2f,.42f,.6f);
        return new FrameAnalyzer.Result(java.util.Arrays.asList(right,left),51,false,Detector.CARS);
    }
    @Test public void peopleOverlayNumbersTinyNeighboursInTurquoiseWithoutShowingAPlate() {
        Detector.Box left=new Detector.Box(Detector.PERSON_BOX,.62f,.10f,.25f,.11f,.29f);
        Detector.Box right=new Detector.Box(Detector.PERSON_BOX,.94f,.116f,.25f,.126f,.29f);
        FrameAnalyzer.Result people=new FrameAnalyzer.Result(java.util.Arrays.asList(right,left),43,false,Detector.PEOPLE);
        assertSame(left,people.boxes.get(0));
        ScanView live=new ScanView(RuntimeEnvironment.getApplication(),true);
        live.layout(0,0,640,360);
        Bitmap screen=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        Bitmap previous=Bitmap.createBitmap(80,50,Bitmap.Config.ARGB_8888);
        try {
            live.reading(new VehicleClient.Reading(previous,"TST1A23","Exemplo",0,"Ao vivo"));
            live.show(null,people,null);
            // The SDK 22 shadow does not record the RectF overload of drawRect.
            java.util.List<Integer> colors=new java.util.ArrayList<>();
            java.util.List<String> labels=new java.util.ArrayList<>();
            java.util.List<Float> baselines=new java.util.ArrayList<>();
            android.graphics.Canvas canvas=new android.graphics.Canvas(screen) {
                @Override public void drawRect(android.graphics.RectF r,android.graphics.Paint paint) {
                    colors.add(paint.getColor());
                    super.drawRect(r,paint);
                }
                @Override public void drawText(String text,float x,float y,android.graphics.Paint paint) {
                    labels.add(text);baselines.add(y);
                    super.drawText(text,x,y,paint);
                }
            };
            live.draw(canvas);
            assertEquals(java.util.Arrays.asList(0xb0051d22,0xff4df3d4,0xb0051d22,0xff4df3d4),colors);
            assertEquals(java.util.Arrays.asList("1","2"),labels);
            // Both tags would overlap above the boxes, so the second goes below.
            assertTrue(baselines.get(0)<left.top*360);
            assertTrue(baselines.get(1)>right.bottom*360);
            assertFalse(live.isClickable());
        } finally {screen.recycle();previous.recycle();}
    }

    @Test public void carTagsAndTapsFollowFramePositionInsteadOfScore() {
        FrameAnalyzer.Result result=twoCars();
        assertEquals(.1f,result.boxes.get(0).left,.001f);
        Bitmap bitmap=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        VehicleOverlay overlay=new VehicleOverlay(1);
        overlay.draw(new android.graphics.Canvas(bitmap),result.boxes,0,0,640,360);
        assertEquals(0,overlay.hit(101,110,2));
        assertEquals(1,overlay.hit(500,180,2));
        assertEquals(-1,overlay.hit(601,359,2));
        assertEquals(0,overlay.hit(70,60,2)); // number tag above the first car
        android.graphics.RectF[] tags=ReflectionHelpers.getField(overlay,"tags");
        assertFalse(android.graphics.RectF.intersects(tags[0],tags[1]));
        ScanView live=new ScanView(RuntimeEnvironment.getApplication(),true);
        live.layout(0,0,640,360);
        live.show(null,result,result.label());
        live.reading(new VehicleClient.Reading(bitmap,"TST1A23","Exemplo",0,"Ao vivo"));
        assertFalse(live.isClickable());
        live.show(null,null,null);
        assertNull(ReflectionHelpers.getField(live,"result"));
        bitmap.recycle();
    }
    @Test @Config(qualifiers="w540dp-h320dp-land-mdpi")
    public void carReviewCanZoomEachOriginalCropAndReturnToOverview() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Carros").performClick();
            Bitmap frame=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
            FrameAnalyzer.Result result=twoCars();
            ReflectionHelpers.setField(a,"markedFrame",frame);
            ReflectionHelpers.setField(a,"markedResult",result);
            ReflectionHelpers.setField(a,"ready",true);
            ReflectionHelpers.callInstanceMethod(a,"reviewFrame");
            advance(100);
            AlertDialog panel=ShadowAlertDialog.getLatestAlertDialog();
            View content=panel.getWindow().getDecorView();
            Button zoom=lookup(content,"Ampliar");
            LinearLayout layout=(LinearLayout)zoom.getParent().getParent();
            ScanView view=(ScanView)layout.getChildAt(0);
            assertSame(frame,ReflectionHelpers.getField(view,"frame"));
            assertNull(ReflectionHelpers.getField(view,"zoom"));
            zoom.performClick();
            assertEquals(VehicleClient.region(result.boxes.get(0),1280,720),ReflectionHelpers.getField(view,"zoom"));
            lookup(content,"Próximo").performClick();
            assertEquals(VehicleClient.region(result.boxes.get(1),1280,720),ReflectionHelpers.getField(view,"zoom"));
            lookup(content,"Anterior").performClick();
            assertEquals(VehicleClient.region(result.boxes.get(0),1280,720),ReflectionHelpers.getField(view,"zoom"));
            lookup(content,"Todos").performClick();
            assertNull(ReflectionHelpers.getField(view,"zoom"));
            lookup(content,"Fechar").performClick();advance(100);
            assertNull(ReflectionHelpers.getField(a,"reviewPanel"));
            ReflectionHelpers.setField(a,"ready",false);
        }
    }
    @Test public void lastPlateKeepsItsOwnCropUntilExpiryAndLateRepliesAreIgnored() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        app.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
        java.util.ArrayList<Message> jobs=new java.util.ArrayList<>();
        Messenger remote=new Messenger(new Handler(Looper.getMainLooper(),message->{
            jobs.add(Message.obtain(message));return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,VehicleService.class),remote.getBinder());
        Bitmap frame=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            lookup(a.getWindow().getDecorView(),"Carros").performClick();
            VehicleClient client=new VehicleClient(a,s->ReflectionHelpers.callInstanceMethod(a,"vehicleUpdate",
                ReflectionHelpers.ClassParameter.from(String.class,s)));
            ReflectionHelpers.setField(a,"vehicles",client);
            TextView status=ReflectionHelpers.getField(a,"status");
            ImageView thumb=ReflectionHelpers.getField(a,"vehicleThumb");
            client.offer(frame,twoCars(),"Vídeo 00:01.0");advance(100);
            Message first=jobs.get(0);
            Bitmap crop=first.getData().getParcelable("crop");
            Message hit=Message.obtain(null,1,first.arg1,0);
            hit.getData().putString("plate","TST1A23");
            first.replyTo.send(hit);advance(1500);
            assertSame(crop,client.latest().crop);
            assertEquals(View.VISIBLE,thumb.getVisibility());
            assertTrue(status.getText().toString().startsWith("TST1A23"));
            client.offer(frame,twoCars(),"Vídeo 00:02.5");advance(100);
            Message second=jobs.get(1);
            Message weak=Message.obtain(null,1,second.arg1,0);
            weak.getData().putString("model","Sugestão de outro carro");
            second.replyTo.send(weak);advance(100);
            assertSame(crop,client.latest().crop);
            assertTrue(status.getText().toString().contains("00:01.0"));
            assertFalse(status.getText().toString().contains("outro carro"));
            advance(4000);
            assertNull(client.latest());
            assertNull(thumb.getDrawable());
            client.offer(frame,twoCars(),"Vídeo 00:07.0");advance(100);
            Message last=jobs.get(2);
            ReflectionHelpers.callInstanceMethod(a,"resetReviewPosition");
            Message late=Message.obtain(null,1,last.arg1,0);
            late.getData().putString("plate","TST4B56");
            last.replyTo.send(late);advance(100);
            assertNull(ReflectionHelpers.getField(a,"vehicles"));
            assertEquals("Carros",status.getText().toString());
            assertEquals(2,VehicleBook.entries(a).length());
        } finally {
            app.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
            frame.recycle();
        }
    }
    @Test public void truckRowsRequireThreeSeparateBoxesAndAlignment() {
        java.util.List<Detector.Box> rows=new java.util.ArrayList<>();
        for(int i=0;i<3;i++)
            rows.add(new Detector.Box(Detector.CAR_BOX,i==0?.34f:.25f,.1f+i*.22f,i==0?.2f:.3f,.30f+i*.22f,.48f));
        assertEquals(3,People.withRows(new java.util.ArrayList<>(),new java.util.ArrayList<>(rows)).size());
        assertTrue(People.withRows(new java.util.ArrayList<>(),new java.util.ArrayList<>(rows.subList(0,2))).isEmpty());
        rows.set(2,new Detector.Box(Detector.CAR_BOX,.30f,.55f,.1f,.75f,.26f));
        assertTrue(People.withRows(new java.util.ArrayList<>(),rows).isEmpty());
    }
    @Test public void plateRulesAndNotes() throws Exception {
        assertEquals("ABC1D23",VehicleVision.plate("abc-1d23"));
        assertEquals("ABC1234",VehicleVision.plate("ABC-1234"));
        assertTrue(VehicleVision.plate("ABC12").isEmpty());
        assertTrue(VehicleVision.plate("A8C1D23").isEmpty());
        float[] matrix=new float[9*37];
        String sample="ABC1D23__";
        for(int i=0;i<9;i++) matrix[i*37+VehicleVision.ALPHABET.indexOf(sample.charAt(i))]=.97f;
        assertEquals("ABC1D23",VehicleVision.readText(java.nio.FloatBuffer.wrap(matrix)));
        matrix[VehicleVision.ALPHABET.indexOf('A')]=.41f;
        assertEquals("",VehicleVision.readText(java.nio.FloatBuffer.wrap(matrix)));
        Context context=RuntimeEnvironment.getApplication();
        context.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
        VehicleBook.add(context,"ABC1234","teste",0,"Vídeo");
        VehicleBook.add(context,"ABC1234","teste",0,"Vídeo");
        assertEquals(1,VehicleBook.entries(context).length());
        VehicleBook.add(context,"","",0,"Vídeo");
        assertEquals(1,VehicleBook.entries(context).length());
        for(int i=0;i<64;i++) VehicleBook.add(context,"","carro "+i,0,"Vídeo");
        assertEquals(60,VehicleBook.entries(context).length());
        assertTrue(VehicleBook.title("",VehicleVision.COMPANY,VehicleVision.POSSIBLE).contains("Possível"));
        assertTrue(VehicleBook.title("ABC1234",VehicleVision.COMPANY,VehicleVision.MATCH).contains("Placa IJA"));
        context.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
    }
    @Test public void boundedVehicleWorkerAndPrivateReview() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        app.getSharedPreferences("vehicle_notes",0).edit().clear().commit();
        java.util.ArrayList<Message> jobs=new java.util.ArrayList<>();
        Messenger remote=new Messenger(new Handler(Looper.getMainLooper(),message->{
            jobs.add(Message.obtain(message));
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,VehicleService.class),remote.getBinder());
        java.util.ArrayList<String> labels=new java.util.ArrayList<>();
        Bitmap screen=Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888);
        Detector.Box b=new Detector.Box(Detector.CAR_BOX,.8f,.08f,.08f,.91f,.88f);
        FrameAnalyzer.Result r=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),36,false,Detector.CARS);
        try(VehicleClient client=new VehicleClient(app,labels::add)) {
            client.offer(screen,r,"Ao vivo");
            client.offer(screen,r,"Ao vivo");
            advance(120);
            assertEquals(1,jobs.size());
            Bitmap crop=jobs.get(0).getData().getParcelable("crop");
            assertTrue(crop.getWidth()*crop.getHeight()<=175000);
            Message answer=Message.obtain(null,1,jobs.get(0).arg1,0);
            answer.getData().putString("plate","ABC1D23");
            answer.getData().putString("model","Exemplo");
            jobs.get(0).replyTo.send(answer);advance(100);
            assertEquals(1,labels.size());
            assertEquals("ABC1D23",VehicleBook.entries(app).getJSONObject(0).getString("plate"));
            client.offer(screen,r,"Ao vivo");advance(150);
            assertEquals(1,jobs.size());
            advance(1500);
            client.offer(screen,r,"Ao vivo");advance(100);
            assertEquals(2,jobs.size());
        }
        Message old=Message.obtain(null,1,jobs.get(1).arg1,0);
        old.getData().putString("plate","ZZZ4567");
        jobs.get(1).replyTo.send(old);advance(100);
        assertEquals(1,labels.size());
        assertEquals(1,VehicleBook.entries(app).length());
        screen.recycle();
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            VehicleBook.show(a);
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(0);
            AlertDialog editor=ShadowAlertDialog.getLatestAlertDialog();
            editor.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(100);
            assertTrue(VehicleBook.entries(app).getJSONObject(0).getBoolean("manual"));
            AlertDialog history=ShadowAlertDialog.getLatestAlertDialog();
            assertEquals("Limpar tudo",history.getButton(AlertDialog.BUTTON_NEUTRAL).getText().toString());
            history.getButton(AlertDialog.BUTTON_NEUTRAL).performClick();
            advance(100);
            AlertDialog confirm=ShadowAlertDialog.getLatestAlertDialog();
            assertNotSame(history,confirm);
            assertEquals("Apagar",confirm.getButton(AlertDialog.BUTTON_POSITIVE).getText().toString());
            assertEquals(1,VehicleBook.entries(app).length());
            confirm.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(100);assertEquals(0,VehicleBook.entries(app).length());
        }
    }
    private void checkPeopleLiveIntent(MainActivity a,boolean aerial,boolean vertical,boolean autoPeople) {
        a.onActivityResult(12,Activity.RESULT_OK,new Intent());
        advance(50);
        Intent service=Shadows.shadowOf(a).getNextStartedService();
        assertEquals(LiveService.class.getName(),service.getComponent().getClassName());
        assertEquals(Detector.PEOPLE,service.getIntExtra("mode",-1));
        assertEquals(aerial,service.getBooleanExtra("aerial",!aerial));
        assertEquals(vertical,service.getBooleanExtra("vertical",!vertical));
        assertEquals(autoPeople,service.getBooleanExtra("autoPeople",!autoPeople));
        assertTrue(service.getBooleanExtra("fast",false));
        assertNotNull(service.getParcelableExtra("consent"));
        ShadowAlertDialog.getLatestAlertDialog().getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
        advance(50);
        assertNotNull(Shadows.shadowOf(a).getNextStoppedService());
    }

    @Test public void peopleLiveModeIsIndependentFromCarsAndWater() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Rápido").performClick();
            lookup(top,"Carros").performClick();
            lookup(top,"Aéreo").performClick();
            assertTrue(lookup(top,"Leve").isShown());
            lookup(top,"Pessoas").performClick();
            assertTrue(lookup(top,"Auto").isShown());
            TextView guide=ReflectionHelpers.getField(a,"detail");
            assertTrue(guide.getText().toString().contains("Toque em Auto"));
            checkPeopleLiveIntent(a,true,false,true);
            lookup(top,"Auto").performClick();
            assertTrue(lookup(top,"Vertical").isShown());
            checkPeopleLiveIntent(a,true,true,false);
            lookup(top,"Vertical").performClick();
            assertTrue(lookup(top,"Aéreo").isShown());
            assertNull(lookup(top,"Registros"));
            checkPeopleLiveIntent(a,true,false,false);
            lookup(top,"Aéreo").performClick();
            lookup(top,"Carros").performClick();
            assertTrue(lookup(top,"Leve").isShown());
            lookup(top,"Leve").performClick();
            lookup(top,"Pessoas").performClick();
            assertTrue(lookup(top,"Leve").isShown());
            checkPeopleLiveIntent(a,false,false,false);
            lookup(top,"Leve").performClick();
            assertTrue(lookup(top,"Auto").isShown());
            checkPeopleLiveIntent(a,true,false,true);
            lookup(top,"Carros").performClick();
            assertTrue(lookup(top,"Aéreo").isShown());
            lookup(top,"Água").performClick();
            assertTrue(lookup(top,"Detalhado").isShown());
            assertNull(ReflectionHelpers.getField(a,"vehicles"));
        }
    }

    @Test public void launchModePickerAndConsent() throws Exception {
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            assertEquals(22,android.os.Build.VERSION.SDK_INT);
            assertTrue(lookup(top,"Água").isSelected());
            assertTrue(lookup(top,"Rápido").isShown());
            lookup(top,"Rápido").performClick();
            assertTrue(lookup(top,"Detalhado").isShown());
            lookup(top,"Detalhado").performClick();
            assertTrue(lookup(top,"Abrir vídeo").isShown());
            for (String stage:Detector.TITLES) {
                Button b=lookup(top,stage);
                assertTrue(b.isShown());
                b.performClick();
                assertTrue(b.isSelected());
            }
            assertNull(lookup(top,"Testar com pedestres"));
            assertNull(lookup(top,"Testar com clipe integrado"));
            try(java.io.InputStream detector=a.getAssets().open("pessoas.onnx");
                java.io.InputStream f=a.getAssets().open("areas.onnx")) {
                assertTrue(detector.available()>3000000 && f.available()>3000000);
            }
            lookup(top,"Abrir vídeo").performClick();
            Intent file=Shadows.shadowOf(a).getNextStartedActivity();
            assertTrue(file.getBooleanExtra(Intent.EXTRA_LOCAL_ONLY,false));
            assertEquals("video/*",file.getType());
            lookup(top,"Ao vivo").performClick();
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(dialog.isShowing());
            lookup(dialog.getWindow().getDecorView(),"Cancelar").performClick();
            assertFalse(LiveService.running);
            a.onActivityResult(12,Activity.RESULT_CANCELED,null);
            assertFalse(LiveService.running);
        }
    }
    @Implements(Activity.class)
    public static class NoMinimizeActivity extends org.robolectric.shadows.ShadowActivity {
        @Implementation protected boolean moveTaskToBack(boolean nonRoot) {
            throw new AssertionError("Sharing must never send the task to the launcher");
        }
    }
    private android.os.ResultReceiver authorize(MainActivity a) {
        a.onActivityResult(12,Activity.RESULT_OK,new Intent());
        advance(50);
        Intent request=Shadows.shadowOf(a).getNextStartedService();
        assertEquals(LiveService.class.getName(),request.getComponent().getClassName());
        assertNotNull(request.getParcelableExtra("consent"));
        assertNull(Shadows.shadowOf(a).getNextStartedActivity());
        assertTrue(ShadowAlertDialog.getLatestAlertDialog().isShowing());
        assertFalse(LiveService.cameraRequested);
        assertFalse(a.isFinishing());
        return request.getParcelableExtra("reply");
    }
    private AlertDialog sendReady(MainActivity a) {
        authorize(a).send(LiveService.READY,android.os.Bundle.EMPTY);
        advance(120);
        AlertDialog chooser=ShadowAlertDialog.getLatestAlertDialog();
        assertTrue(chooser.isShowing());
        assertEquals(3,chooser.getListView().getCount());
        assertNull(Shadows.shadowOf(a).getNextStartedActivity());
        assertFalse(LiveService.cameraRequested);
        return chooser;
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void consentStaysInAppAndCancelReleasesService() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            AlertDialog chooser=sendReady(a);
            chooser.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
            advance(400);
            assertNotNull(Shadows.shadowOf(a).getNextStoppedService());
            assertFalse(chooser.isShowing());
            assertFalse(a.isFinishing());
            assertTrue(lookup(a.getWindow().getDecorView(),"Abrir vídeo").isShown());
        }
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void missingDjiKeepsManualChoiceAndStopsOnReturn() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            AlertDialog chooser=sendReady(a);
            Shadows.shadowOf(chooser).clickOnItem(0);
            advance(100);
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            AlertDialog fallback=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(fallback.isShowing());
            Shadows.shadowOf(fallback).clickOnItem(2);
            advance(100);
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            assertFalse(LiveService.cameraRequested);
            c.pause().stop();
            assertTrue(LiveService.cameraRequested);
            c.restart().start().resume();
            advance(300);
            assertFalse(LiveService.cameraRequested);
            assertNotNull(Shadows.shadowOf(a).getNextStoppedService());
            assertFalse(a.isFinishing());
        }
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void opensPilotOnlyAfterUserSelectsIt() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            ComponentName pilot=new ComponentName("com.dji.industry.pilot","com.dji.industry.pilot.TestActivity");
            IntentFilter launcher=new IntentFilter(Intent.ACTION_MAIN);
            launcher.addCategory(Intent.CATEGORY_LAUNCHER);
            Shadows.shadowOf(a.getPackageManager()).addActivityIfNotPresent(pilot);
            Shadows.shadowOf(a.getPackageManager()).addIntentFilterForActivity(pilot,launcher);
            AlertDialog chooser=sendReady(a);
            Shadows.shadowOf(chooser).clickOnItem(0);
            advance(80);
            assertEquals(pilot,Shadows.shadowOf(a).getNextStartedActivity().getComponent());
            assertFalse(a.isFinishing());
        }
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void sharingTimeoutNeverLaunchesAnotherAppEvenIfLate() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            android.os.ResultReceiver delayed=authorize(a);
            advance(13000);
            delayed.send(LiveService.READY,android.os.Bundle.EMPTY);
            advance(100);
            assertFalse(ShadowAlertDialog.getLatestAlertDialog().isShowing());
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            assertNotNull(Shadows.shadowOf(a).getNextStoppedService());
            assertFalse(a.isFinishing());
            TextView status=ReflectionHelpers.getField(a,"status");
            assertTrue(status.getText().toString().contains("T01"));
        }
    }
    @Test @Config(shadows=SimulatedTexture.class)
    public void bundledOrdersRequireAClickAndSeekToEightSeconds() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        Messenger answers=new Messenger(new Handler(Looper.getMainLooper(),m->{
            Message r=Message.obtain(null,1,m.arg1,m.arg2);
            r.setData(AnalysisService.encode(new FrameAnalyzer.Result(java.util.Collections.emptyList(),1,false,m.arg2)));
            try {m.replyTo.send(r);} catch(android.os.RemoteException e) {fail();}
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),answers.getBinder());
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(12000,10));
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            if(Boolean.getBoolean("withOS")) assertEquals(3,a.getAssets().list("os").length);
            if(a.getAssets().list("os").length==0) {
                assertNull(lookup(top,"Vídeos de OS"));
                return;
            }
            for(int i=0;i<3;i++) {
                assertNull(ReflectionHelpers.getField(a,"video"));
                lookup(top,"Vídeos de OS").performClick();
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                assertTrue(dialog.getListView().getItemAtPosition(i).toString().contains(""+VideoReader.ORDERS[i]));
                assertNull(ReflectionHelpers.getField(a,"video"));
                Shadows.shadowOf(dialog).clickOnItem(i);
                advance(100);
                VideoReader reader=ReflectionHelpers.getField(a,"video");
                assertEquals(VideoReader.clipPath(i),ReflectionHelpers.getField(reader,"asset"));
                SurfaceTexture st=new SurfaceTexture(0);
                reader.onSurfaceTextureAvailable(st,640,360);
                advance(500);
                reader.onSurfaceTextureUpdated(st);
                advance(1000);
                SeekBar seek=ReflectionHelpers.getField(a,"seek");
                assertTrue(seek.getProgress()>700);
                assertTrue(lookup(top,"Ir a 8 s").isShown());
                lookup(top,"Ir a 8 s").performClick();
                advance(500);
                assertEquals(8000,seek.getProgress());
                assertTrue(lookup(top,"Continuar").isShown());
                lookup(top,"Larvas").performClick();
                advance(700);
                assertEquals(8000,seek.getProgress());
                assertNotNull(ReflectionHelpers.getField(a,"client"));
                a.onBackPressed();
                assertFalse(a.isFinishing());
                st.release();
            }
        } finally {ShadowMediaPlayer.resetStaticState();}
    }
    @Test public void liveFrameWithPaddingAndOffset() {
        ByteBuffer raw=ByteBuffer.allocate(30);
        raw.position(2);
        raw.put(new byte[]{10,20,30,0, 40,50,60,0, 0,0,0,0, 70,80,90,0, -1,0,0,0});
        raw.position(2);
        int[] result=new int[4];
        LiveService.readRgba(raw,12,4,2,2,result);
        assertArrayEquals(new int[]{0xff0a141e,0xff28323c,0xff46505a,0xffff0000},result);
    }
    @Test @Config(sdk=34) public void liveSessionWaitsForNewFramesPastOneMinuteUntilStopped() {
        org.robolectric.android.controller.ServiceController<LiveService> c=Robolectric.buildService(LiveService.class).create();
        LiveService s=c.get();
        try {
            LiveService.running=LiveService.cameraRequested=true;
            ReflectionHelpers.callInstanceMethod(s,"waitForCamera");
            advance(125000);
            assertTrue(LiveService.running);
            assertTrue((boolean)ReflectionHelpers.getField(s,"wantsImage"));
            assertFalse(Shadows.shadowOf(s).isStoppedBySelf());
            assertEquals(0,(int)ReflectionHelpers.getField(s,"frames"));
            s.onStartCommand(new Intent(LiveService.STOP),0,2);
            assertFalse(LiveService.running);
            assertFalse(LiveService.cameraRequested);
            assertTrue(Shadows.shadowOf(s).isStoppedBySelf());
        } finally {c.destroy();LiveService.lastReport=null;}
    }
    @Test public void liveServiceRejectsMissingConsent() {
        org.robolectric.android.controller.ServiceController<LiveService> c=Robolectric.buildService(LiveService.class).create();
        LiveService s=c.get();
        assertEquals(Service.START_NOT_STICKY,s.onStartCommand(new Intent(),0,1));
        assertFalse(LiveService.running);
        assertTrue(Shadows.shadowOf(s).isStoppedBySelf());
        c.destroy();
        LiveService.lastReport=null;
    }
    private void advance(long ms) {
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(ms,TimeUnit.MILLISECONDS);
    }
    @Test public void fileUsesIndependentAndroidClock() throws Exception {
        Application a=RuntimeEnvironment.getApplication();
        int[] observed=new int[3];
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(10000,15));
        VideoReader.Listener sink=new VideoReader.Listener(){
            public void prepared(int length) {observed[0]=length;}
            public void progress(int pos) {observed[1]=pos;}
            public void failed(String msg) {fail(msg);}
            public void frameAvailable() {observed[2]++;}
            public void finished() {}
        };
        File placeholder=File.createTempFile("video",".mp4",a.getCacheDir());
        try(VideoReader reader=new VideoReader(a,sink)) {
            reader.open(android.net.Uri.fromFile(placeholder));
            reader.onSurfaceTextureAvailable(new SurfaceTexture(0),640,360);
            advance(100);
            assertEquals(10000,observed[0]);
            reader.start();
            advance(2500);
            assertTrue(observed[1]>=2400);
            reader.pause();
            int stopped=observed[1];
            advance(1000);
            assertEquals(stopped,observed[1]);
            reader.start();
            advance(1200);
            assertTrue(observed[1]>=stopped+1100);
        } finally {
            ShadowMediaPlayer.resetStaticState();
            placeholder.delete();
        }
    }
    @Implements(TextureView.class)
    public static class CarTexture extends org.robolectric.shadows.ShadowView {
        @Implementation protected boolean isAvailable() {return true;}
        @Implementation protected Bitmap getBitmap(int w,int h) {
            assertTrue(w*h<=1250000);
            return Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        }
    }

    @Test @Config(shadows=CarTexture.class)
    public void pausedPeopleReviewKeepsContextAndDoesNotSwitchCarsToBackup() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",1920);
            ReflectionHelpers.setField(shadow,"videoHeight",1080);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(10000,10));
        java.util.List<Message> jobs=new java.util.ArrayList<>();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{jobs.add(Message.obtain(m));return true;}));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),worker.getBinder());
        File f=File.createTempFile("people-review",".mp4",app.getCacheDir());
        SurfaceTexture st=new SurfaceTexture(0);
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Pessoas").performClick();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(500);reader.onSurfaceTextureUpdated(st);advance(50);
            Message initial=jobs.get(0);
            assertTrue(initial.getData().getBoolean("autoPeople"));
            assertTrue(initial.getData().getBoolean("recorded"));
            Message profile=Message.obtain(null,1,initial.arg1,initial.arg2);
            profile.setData(AnalysisService.encode(new FrameAnalyzer.Result(
                    java.util.Collections.emptyList(),90,false,Detector.PEOPLE)));
            profile.getData().putString("peopleProfile","Leve");
            initial.replyTo.send(profile);advance(100);
            TextView status=ReflectionHelpers.getField(a,"status");
            assertTrue(status.getText().toString().contains("Auto · Leve"));
            assertTrue(lookup(top,"Auto").isShown());
            lookup(top,"Pausar").performClick();advance(50);
            Message paused=jobs.get(1);
            assertEquals(Detector.PEOPLE,paused.arg2);
            assertTrue(paused.getData().getBoolean("autoPeople"));
            assertTrue(paused.getData().getBoolean("recorded"));
            assertTrue(paused.getData().getBoolean("detail"));
            assertTrue(paused.getData().getBoolean("aerial"));
            assertFalse(paused.getData().getBoolean("vertical",true));
            Bitmap sent=paused.getData().getParcelable("bitmap");
            assertEquals(Bitmap.Config.RGB_565,sent.getConfig());
            assertEquals(800,sent.getWidth());assertEquals(450,sent.getHeight());
            Message error=Message.obtain(null,1,paused.arg1,paused.arg2);
            error.getData().putString("error","modelo indisponível");
            paused.replyTo.send(error);advance(100);
            Message retry=jobs.get(2);
            assertFalse(retry.getData().getBoolean("autoPeople"));
            assertFalse(retry.getData().getBoolean("aerial",true));
            assertFalse(retry.getData().getBoolean("vertical",true));
            Detector.Box left=new Detector.Box(Detector.PERSON_BOX,.61f,.01f,.25f,.02f,.28f);
            Detector.Box right=new Detector.Box(Detector.PERSON_BOX,.91f,.98f,.25f,.99f,.28f);
            Message answer=Message.obtain(null,1,retry.arg1,retry.arg2);
            answer.setData(AnalysisService.encode(new FrameAnalyzer.Result(
                    java.util.Arrays.asList(right,left),90,false,Detector.PEOPLE)));
            retry.replyTo.send(answer);advance(100);
            assertTrue(lookup(top,"Leve").isShown());
            assertNull(ReflectionHelpers.getField(a,"vehicles"));
            lookup(top,"Ver detecção").performClick();advance(100);
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            View panel=dialog.getWindow().getDecorView();
            LinearLayout controls=(LinearLayout)lookup(panel,"Ampliar").getParent();
            TextView label=(TextView)controls.getChildAt(0);
            ScanView view=(ScanView)((LinearLayout)controls.getParent()).getChildAt(0);
            Bitmap frame=ReflectionHelpers.getField(view,"frame");
            assertEquals(Bitmap.Config.ARGB_8888,frame.getConfig());
            assertEquals(800,frame.getWidth());assertEquals(450,frame.getHeight());
            view.layout(0,0,640,360);
            Bitmap screen=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
            view.draw(new android.graphics.Canvas(screen));
            tap(view,12,78); // tag above the left person
            assertTrue(label.getText().toString().startsWith("Pessoa 1 de 2 · 61%"));
            android.graphics.Rect crop=ReflectionHelpers.getField(view,"zoom");
            assertEquals(0,crop.left);assertTrue(crop.contains(12,119));
            assertTrue(crop.width()>=frame.getWidth()/4 && crop.height()>=frame.getHeight()/4);
            assertTrue(crop.width()<frame.getWidth() && crop.height()<frame.getHeight());
            lookup(panel,"Próxima").performClick();
            assertTrue(label.getText().toString().startsWith("Pessoa 2 de 2 · 91%"));
            crop=ReflectionHelpers.getField(view,"zoom");
            assertEquals(frame.getWidth(),crop.right);assertTrue(crop.contains(788,119));
            view.draw(new android.graphics.Canvas(screen));
            lookup(panel,"Todas").performClick();
            assertFalse(view.zoomed());
            lookup(panel,"Fechar").performClick();advance(100);
            screen.recycle();
            ReflectionHelpers.callInstanceMethod(a,"resetReviewPosition");
            assertNull(ReflectionHelpers.getField(a,"markedFrame"));
            assertNull(ReflectionHelpers.getField(a,"markedResult"));
            assertFalse(lookup(top,"Ver detecção").isShown());
            lookup(top,"Carros").performClick();advance(300);
            assertTrue(lookup(top,"Aéreo").isShown());
            Message car=jobs.get(3);
            assertEquals(Detector.CARS,car.arg2);
            assertTrue(car.getData().getBoolean("aerial"));
            assertFalse(car.getData().getBoolean("autoPeople"));
            completeInference(car,-1);advance(100);
            lookup(top,"Pessoas").performClick();
            lookup(top,"Leve").performClick();advance(100);
            assertTrue(jobs.get(4).getData().getBoolean("autoPeople"));
            lookup(top,"Auto").performClick();advance(100);
            Message manual=jobs.get(5);
            assertEquals(Detector.PEOPLE,manual.arg2);
            assertFalse(manual.getData().getBoolean("autoPeople"));
            assertTrue(manual.getData().getBoolean("aerial"));
            assertTrue(manual.getData().getBoolean("vertical"));
            completeInference(manual,-1);advance(100);
            assertTrue(lookup(top,"Vertical").isShown());
            assertFalse(status.getText().toString().contains("Auto"));
        } finally {st.release();ShadowMediaPlayer.resetStaticState();f.delete();}
    }

    @Test @Config(shadows=CarTexture.class)
    public void pausedCarVideoWithoutDetectionsSupportsManualZoom() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",1920);
            ReflectionHelpers.setField(shadow,"videoHeight",1080);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(10000,10));
        java.util.ArrayList<Message> pending=new java.util.ArrayList<>();
        Messenger replies=new Messenger(new Handler(Looper.getMainLooper(),m->{
            pending.add(Message.obtain(m));return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(
            new ComponentName(app,AnalysisService.class),replies.getBinder());
        File f=File.createTempFile("car-review",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Carros").performClick();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(500);reader.onSurfaceTextureUpdated(st);advance(50);
            completeInference(pending.get(0),-1);advance(100);
            lookup(top,"Pausar").performClick();advance(50);
            Bitmap sent=pending.get(1).getData().getParcelable("bitmap");
            assertTrue(pending.get(1).getData().getBoolean("aerial"));
            assertEquals(800,sent.getWidth());
            assertEquals(450,sent.getHeight());
            assertEquals(Bitmap.Config.RGB_565,sent.getConfig());
            assertTrue(sent.getByteCount()<=768000);
            completeInference(pending.get(1),-1);advance(100);
            assertNull(ReflectionHelpers.getField(a,"vehicles"));
            lookup(top,"Ver quadro").performClick();advance(100);
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            View panel=dialog.getWindow().getDecorView();
            Button zoom=lookup(panel,"Ampliar");
            LinearLayout layout=(LinearLayout)zoom.getParent().getParent();
            ScanView view=(ScanView)layout.getChildAt(0);
            Bitmap frame=ReflectionHelpers.getField(view,"frame");
            assertEquals(1280,frame.getWidth());
            view.layout(0,0,600,400);
            view.draw(new android.graphics.Canvas(Bitmap.createBitmap(600,400,Bitmap.Config.ARGB_8888)));
            zoom.performClick();
            android.graphics.Rect crop=ReflectionHelpers.getField(view,"zoom");
            assertEquals(640,crop.centerX());assertEquals(360,crop.centerY());
            lookup(panel,"Voltar").performClick();
            tap(view,300,10); // letterbox
            assertFalse(view.zoomed());
            tap(view,597,364);
            crop=ReflectionHelpers.getField(view,"zoom");
            assertEquals(1280,crop.right);assertEquals(720,crop.bottom);
            assertEquals(1280/3,crop.width());assertEquals(720/3,crop.height());
            tap(view,300,180);
            assertFalse(view.zoomed());
            lookup(panel,"Fechar").performClick();advance(100);
            lookup(top,"Aéreo").performClick();advance(80);
            assertTrue(lookup(top,"Leve").isShown());
            Message light=pending.get(2);
            assertFalse(light.getData().getBoolean("aerial"));
            Bitmap small=light.getData().getParcelable("bitmap");
            assertTrue(small.getWidth()*small.getHeight()<=125000);
            completeInference(light,-1);advance(100);
            lookup(top,"Continuar").performClick();advance(50);
            assertNull(ReflectionHelpers.getField(a,"markedFrame"));
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }
    private void tap(View view,int x,int y) {
        long now=android.os.SystemClock.uptimeMillis();
        for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_UP}) {
            MotionEvent event=MotionEvent.obtain(now,now,action,x,y,0);
            view.dispatchTouchEvent(event);event.recycle();
        }
        advance(100);
    }

    @Implements(TextureView.class)
    public static class SimulatedTexture extends org.robolectric.shadows.ShadowView {
        @Implementation protected boolean isAvailable() {return true;}
        @Implementation protected Bitmap getBitmap(int w,int h) {
            assertTrue(w*h<=125000);
            return Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        }
    }

    @Test @Config(shadows=SimulatedTexture.class)
    public void playerWaitsAfterWorkerDisconnectAndTimeout() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",3840);
            ReflectionHelpers.setField(shadow,"videoHeight",2160);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(360000,10));
        ComponentName component=new ComponentName(app,AnalysisService.class);
        int[] requests={0};
        Messenger silent=new Messenger(new Handler(Looper.getMainLooper(),m->{requests[0]++;return true;}));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(component,silent.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SeekBar seek=ReflectionHelpers.getField(a,"seek");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(200);
            reader.onSurfaceTextureUpdated(st);
            advance(2000);
            assertEquals(0,seek.getProgress());
            assertFalse(lookup(top,"Aguardar").isEnabled());
            assertEquals(1,requests[0]);
            AnalysisClient client=ReflectionHelpers.getField(a,"client");
            client.onServiceDisconnected(component);
            advance(500);
            assertTrue(client.backup());
            assertEquals(2,requests[0]);
            advance(20500);
            assertNull(ReflectionHelpers.getField(a,"client"));
            assertTrue(lookup(top,"Tentar IA").isEnabled());
            assertEquals(0,seek.getProgress());
            lookup(top,"Tentar IA").performClick();
            advance(100);
            a.onTrimMemory(ComponentCallbacks2.TRIM_MEMORY_RUNNING_CRITICAL);
            assertNull(ReflectionHelpers.getField(a,"client"));
            assertEquals(0,seek.getProgress());
            assertFalse(a.isFinishing());
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }
    @Test @Config(shadows=NoMinimizeActivity.class)
    public void emptyPlayerCanSwitchWaterAndLarvaeWithoutStartingAnyService() {
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            for(int i=0;i<100;i++) {
                for(String label:new String[]{"Larvas","Água rasa","Água"}) {
                    Button b=lookup(top,label);
                    b.performClick();
                    assertTrue(b.isSelected());
                }
            }
            advance(2000);
            assertNull(ReflectionHelpers.getField(a,"client"));
            assertNull(ReflectionHelpers.getField(a,"video"));
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            assertNull(Shadows.shadowOf(a).getNextStartedService());
            assertFalse(a.isFinishing());
            assertTrue(lookup(top,"Abrir vídeo").isShown());
        }
    }

    private FrameAnalyzer.Result rendered(VideoReader reader) {
        ScanView marks=ReflectionHelpers.getField(reader,"marks");
        return ReflectionHelpers.getField(marks,"result");
    }

    @Test @Config(shadows=SimulatedTexture.class)
    public void fileWaterToLarvaeKeepsClockAndFiltersOnPause() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",1280);
            ReflectionHelpers.setField(shadow,"videoHeight",720);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(80000,10));
        java.util.ArrayList<Integer> seen=new java.util.ArrayList<>();
        Messenger answers=new Messenger(new Handler(Looper.getMainLooper(),m->{
            seen.add(m.arg2);
            java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
            if(m.arg2==Detector.LARVAE) boxes.add(new Detector.Box(2,.48f,.3f,.2f,.31f,.25f));
            else {
                boxes.add(new Detector.Box(0,.7f,.3f,.2f,.6f,.4f));
                boxes.add(new Detector.Box(1,.5f,.1f,.1f,.3f,.3f));
            }
            Message reply=Message.obtain(null,1,m.arg1,m.arg2);
            reply.setData(AnalysisService.encode(new FrameAnalyzer.Result(boxes,75,false,m.arg2)));
            try {m.replyTo.send(reply);} catch(android.os.RemoteException e) {fail();}
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),answers.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SeekBar seek=ReflectionHelpers.getField(a,"seek");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(1000);
            reader.onSurfaceTextureUpdated(st);
            assertEquals(0,seek.getProgress());
            advance(100);
            assertEquals(2,rendered(reader).boxes.size());
            reader.performClick();
            assertFalse(lookup(top,"Ao vivo").isShown());
            reader.performClick();
            assertTrue(lookup(top,"Ao vivo").isShown());
            assertEquals(Detector.WATER,(int)seen.get(0));
            int start=seek.getProgress();
            lookup(top,"Larvas").performClick();
            assertNull(rendered(reader));
            advance(500);
            assertTrue(seek.getProgress()>start);
            assertEquals(Detector.LARVAE,rendered(reader).stage);
            assertTrue(lookup(top,"Pausar").isShown());
            lookup(top,"Pausar").performClick();
            int stopped=seek.getProgress();
            advance(200);
            lookup(top,"Água rasa").performClick();
            lookup(top,"Larvas").performClick();
            lookup(top,"Água").performClick();
            advance(400);
            assertEquals(Detector.WATER,rendered(reader).stage);
            assertFalse(seen.contains(Detector.SHALLOW));
            lookup(top,"Água + recipientes ▾").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(2);
            advance(500);
            assertEquals(1,rendered(reader).boxes.size());
            assertEquals(1,rendered(reader).boxes.get(0).kind);
            lookup(top,"Só recipientes ▾").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(1);
            advance(500);
            assertEquals(1,rendered(reader).boxes.size());
            assertEquals(0,rendered(reader).boxes.get(0).kind);
            lookup(top,"Larvas").performClick();
            advance(400);
            assertEquals(2,rendered(reader).boxes.get(0).kind);
            assertEquals(stopped,seek.getProgress());
            assertSame(reader,ReflectionHelpers.getField(a,"video"));
            assertFalse(a.isFinishing());
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }

    @Test @Config(shadows=SimulatedTexture.class)
    public void synchronizedBoxesKeepTheSourceBitmapEvenAfterALateResponse() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(12000,10));
        java.util.ArrayList<Message> pending=new java.util.ArrayList<>();
        Messenger replies=new Messenger(new Handler(Looper.getMainLooper(),m->{
            pending.add(Message.obtain(m));return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(
            new ComponentName(app,AnalysisService.class),replies.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Larvas").performClick();
            if(lookup(top,"Som ligado")!=null) lookup(top,"Som ligado").performClick();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(500);ReflectionHelpers.setField(reader,"custom",true);
            reader.onSurfaceTextureUpdated(st);advance(20);
            completeInference(pending.get(0),-1);advance(40);
            lookup(top,"1×").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(6);
            assertTrue(lookup(top,"Quadros").isShown());
            reader.onSurfaceTextureUpdated(st);advance(20);
            Bitmap source=ReflectionHelpers.getField(a,"sentFrame");
            assertNotNull(source);
            advance(635);
            VideoReader.Listener listener=ReflectionHelpers.getField(reader,"listener");
            listener.progress(655);reader.onSurfaceTextureUpdated(st);
            completeInference(pending.get(1),2);advance(25);
            ScanView marks=ReflectionHelpers.getField(reader,"marks");
            assertTrue(LarvaAlert.present(rendered(reader)));
            assertSame(source,ReflectionHelpers.getField(marks,"frame"));
            assertNotSame(source,ReflectionHelpers.getField(a,"sentFrame"));
            assertEquals(.125f,(float)ReflectionHelpers.getField(reader,"speed"),.001f);
            lookup(top,"Quadros").performClick();
            Shadows.shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(2);
            assertNull(ReflectionHelpers.getField(marks,"frame"));
            assertEquals(1f,(float)ReflectionHelpers.getField(reader,"speed"),.001f);
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }

    @Test public void adaptivePlaybackFollowsTheInferenceBudget() {
        assertEquals(1f,SpeedDecoder.adaptive(0,1),0);
        assertEquals(1f,SpeedDecoder.adaptive(92,1),0);
        assertEquals(.5f,SpeedDecoder.adaptive(400,1),0);
        assertEquals(.5f,SpeedDecoder.adaptive(235,.5f),0);
        assertEquals(.25f,SpeedDecoder.adaptive(840,.5f),0);
        assertEquals(.125f,SpeedDecoder.adaptive(4200,.25f),0);
        assertEquals(1f,SpeedDecoder.adaptive(115,.125f),0);
    }
    @Test @Config(shadows=SimulatedTexture.class)
    public void fastPlayerUsesLatestFrameAndAcceptsEndOfStreamResult() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",640);
            ReflectionHelpers.setField(shadow,"videoHeight",360);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(12000,10));
        java.util.ArrayList<Message> pending=new java.util.ArrayList<>();
        Messenger replies=new Messenger(new Handler(Looper.getMainLooper(),m->{
            pending.add(Message.obtain(m));return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(
            new ComponentName(app,AnalysisService.class),replies.getBinder());
        File f=File.createTempFile("selected",".mp4",app.getCacheDir());
        try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=c.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Larvas").performClick();
            lookup(top,"Som ligado").performClick();
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(f)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            SurfaceTexture st=new SurfaceTexture(0);
            reader.onSurfaceTextureAvailable(st,640,360);
            advance(500);reader.onSurfaceTextureUpdated(st);advance(25);
            assertEquals(1,pending.size());
            assertTrue(pending.get(0).getData().getBoolean("fast"));
            completeInference(pending.get(0),-1);
            advance(160);reader.onSurfaceTextureUpdated(st);advance(10);
            assertEquals(2,pending.size());
            for(int n=0;n<5;n++) {advance(45);reader.onSurfaceTextureUpdated(st);}
            assertEquals(2,pending.size());
            completeInference(pending.get(1),-1);advance(10);
            assertEquals(3,pending.size());
            assertTrue(pending.get(2).getData().getInt("at")>pending.get(1).getData().getInt("at"));
            ReflectionHelpers.callInstanceMethod(reader,"complete");
            completeInference(pending.get(2),2);advance(40);
            assertTrue(lookup(top,"Ver detecção").isShown());
            assertTrue(LarvaAlert.present(ReflectionHelpers.getField(a,"markedResult")));
            lookup(top,"Rápido").performClick();advance(40);
            assertEquals(4,pending.size());
            assertFalse(pending.get(3).getData().getBoolean("fast"));
            completeInference(pending.get(3),0);advance(40);
            assertTrue(LarvaAlert.present(ReflectionHelpers.getField(a,"markedResult")));
            assertTrue(lookup(top,"Detalhado").isShown());
            st.release();
        } finally {ShadowMediaPlayer.resetStaticState();f.delete();}
    }
    private void completeInference(Message request,int kind) throws Exception {
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        if(kind>=0) boxes.add(new Detector.Box(kind,.35f,.2f,.3f,.4f,.5f));
        Message answer=Message.obtain(null,1,request.arg1,request.arg2);
        answer.setData(AnalysisService.encode(new FrameAnalyzer.Result(boxes,145,false,request.arg2)));
        request.replyTo.send(answer);
    }
    @Test public void speedClockAndLarvaeOnlyAlerts() {
        assertEquals(4000,SpeedDecoder.elapsed(1000000,.25f));
        assertEquals(2000,SpeedDecoder.elapsed(1000000,.5f));
        assertEquals(1000,SpeedDecoder.elapsed(1000000,1));
        assertEquals(667,SpeedDecoder.elapsed(1000000,1.5f));
        assertEquals(500,SpeedDecoder.elapsed(1000000,2));
        LarvaAlert a=new LarvaAlert();
        Detector.Box b=new Detector.Box(2,.39f,.12f,.15f,.77f,.91f);
        FrameAnalyzer.Result hit=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),94,false,Detector.LARVAE);
        FrameAnalyzer.Result clear=new FrameAnalyzer.Result(java.util.Collections.emptyList(),94,false,Detector.LARVAE);
        assertFalse(a.trigger(clear,0));
        assertTrue(a.trigger(hit,100));
        assertFalse(a.trigger(hit,400));
        assertFalse(a.trigger(clear,500));
        assertFalse(a.trigger(clear,600));
        assertFalse(a.trigger(hit,1000));
        assertTrue(a.trigger(hit,8300));
    }
    private float[] volunteer() {
        float[] reference=new float[FaceVerifier.DIMENSIONS];
        reference[0]=1;
        return reference;
    }
    private FrameAnalyzer.Result candidate(float x) {
        Detector.Box box=new Detector.Box(4,.93f,x,.25f,x+.2f,.60f);
        FrameAnalyzer.Result result=new FrameAnalyzer.Result(java.util.Collections.singletonList(box),60,false,Detector.FACES);
        return result.withFace(FaceSearch.State.CANDIDATE,0);
    }
    private FrameAnalyzer.Result group(int selected,float... lefts) {
        java.util.List<Detector.Box> boxes=new java.util.ArrayList<>();
        for(float x:lefts) boxes.add(candidate(x).boxes.get(0));
        FrameAnalyzer.Result result=new FrameAnalyzer.Result(boxes,80,false,Detector.FACES);
        return result.withFace(FaceSearch.State.CANDIDATE,selected);
    }
    private float[] similarity(float cosine) {
        float[] v=volunteer();
        v[0]=cosine;
        v[1]=(float)Math.sqrt(1-cosine*cosine);
        return v;
    }
    @Test public void uncertainBystanderCannotWinOrBeIgnoredOnAWeakMargin() {
        FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
        assertFalse(ranking.allDissimilar());
        ranking.consider(0,volunteer(),similarity(.22f),48);
        assertTrue(ranking.allDissimilar());
        ranking.consider(1,volunteer(),similarity(.25f),69);
        assertFalse(ranking.allDissimilar());
        for(float rival:new float[]{.18f,.24f,.25f,.35f,.40f,.95f}) {
            ranking=new FaceVerifier.Ranking();
            ranking.consider(0,volunteer(),similarity(.61f),37);
            ranking.exclude(volunteer(),similarity(rival),true);
            assertEquals(rival<.21f?FaceSearch.State.DISTANT:
                    rival<.40f?FaceSearch.State.UNCLEAR:FaceSearch.State.AMBIGUOUS,ranking.state());
            assertEquals(rival<.21f?0:-1,ranking.candidate());
        }
        ranking=new FaceVerifier.Ranking();
        ranking.consider(0,volunteer(),similarity(.86f),67);
        ranking.exclude(volunteer(),similarity(.25f),true);
        assertEquals(FaceSearch.State.UNCLEAR,ranking.state());
        ranking.exclude(volunteer(),similarity(.04f),true);
        assertEquals(-1,ranking.candidate());
    }
    @Test public void aSecondSimilarFaceVetoesEvenAStrongMatchInEitherOrder() {
        for(boolean reversed:new boolean[]{false,true}) {
            FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
            ranking.consider(0,volunteer(),similarity(reversed?.40f:.95f),56);
            assertFalse(ranking.ambiguousPair());
            ranking.consider(1,volunteer(),similarity(reversed?.95f:.40f),61);
            assertTrue(ranking.ambiguousPair());
            ranking.consider(2,volunteer(),volunteer(),69);
            assertEquals(FaceSearch.State.AMBIGUOUS,ranking.state());
            assertEquals(-1,ranking.candidate());
        }
    }
    @Test public void detailedExclusionRequiresBothTheAbsoluteLimitAndTheLargerGap() {
        for(float best:new float[]{.68f,.86f}) for(float score:new float[]{.29f,.30f,.45f}) {
            FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
            ranking.consider(1,volunteer(),similarity(best),42);
            assertEquals(best>=.70f,ranking.strongMatch());
            ranking.exclude(volunteer(),similarity(score),true,true);
            assertEquals(best-score>=.50f && score<.30f?1:-1,ranking.candidate());
            ranking.exclude(volunteer(),null,true,true);
            assertEquals(-1,ranking.candidate());
        }
    }
    @Test public void referenceAcceptsOnlyConsistentScalesAndKeepsOneUnitVector() {
        float[] original=volunteer(),scaled=similarity(.74f);
        assertTrue(FaceVerifier.consistent(original,scaled));
        assertFalse(FaceVerifier.consistent(original,similarity(.59f)));
        assertFalse(FaceVerifier.consistent(original,null));
        scaled[0]+=.65f;
        assertFalse(FaceVerifier.consistent(original,scaled));
        FaceVerifier.normalize(scaled);
        assertTrue(FaceVerifier.valid(scaled));
        assertTrue(scaled[0]>.74f && scaled[0]<1);
        assertArrayEquals(volunteer(),original,0);
    }
    @Test public void possiblePeerIsVetoOnlyAndNeverReplacesTheChosenFace() {
        FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
        ranking.consider(0,volunteer(),similarity(.26f),60);
        assertTrue(ranking.canTryGroup());
        ranking.consider(1,volunteer(),similarity(.78f),FaceVerifier.DISTANT_SIZE);
        assertTrue(ranking.decisive());
        assertFalse(ranking.canTryGroup());
        assertTrue(ranking.conflictsWithPeer(volunteer(),null,.65f));
        assertTrue(ranking.conflictsWithPeer(volunteer(),similarity(.21f),.49f));
        assertFalse(ranking.conflictsWithPeer(volunteer(),similarity(.21f),.55f));
        assertTrue(ranking.conflictsWithPeer(volunteer(),similarity(.35f),.55f));
        assertTrue(ranking.conflictsWithPeer(volunteer(),similarity(.92f),.60f));
        assertEquals(1,ranking.candidate());
        ranking.consider(2,volunteer(),similarity(.41f),40);
        assertFalse(ranking.decisive());
        assertEquals(FaceSearch.State.AMBIGUOUS,ranking.state());
    }
    @Test public void backgroundExceptionRequiresAConfidentWinnerAndNeverOverridesARival() {
        FaceVerifier.Ranking r=new FaceVerifier.Ranking();
        r.consider(0,volunteer(),similarity(.68f),36);
        assertFalse(r.clearAgainst(volunteer(),similarity(.18f)));
        r=new FaceVerifier.Ranking();
        r.consider(0,volunteer(),similarity(.75f),36);
        assertFalse(r.conflictsWithPeer(volunteer(),similarity(.14f),.49f));
        assertTrue(r.conflictsWithPeer(volunteer(),similarity(.16f),.49f));
        assertFalse(r.conflictsWithPeer(volunteer(),similarity(.16f),.49f,true));
        assertTrue(r.conflictsWithPeer(volunteer(),similarity(.21f),.49f,true));
        assertTrue(r.clearAgainst(volunteer(),similarity(.29f)));
        assertFalse(r.clearAgainst(volunteer(),similarity(.36f)));
        assertFalse(r.clearAgainst(volunteer(),null));
        r.consider(1,volunteer(),similarity(.91f),60);
        assertFalse(r.clearAgainst(volunteer(),similarity(.43f)));
        assertEquals(-1,r.candidate());
        r=new FaceVerifier.Ranking();
        r.consider(0,volunteer(),similarity(.93f),60);
        assertFalse(r.clearAgainst(volunteer(),similarity(.40f)));
        assertTrue(r.conflictsWithPeer(volunteer(),similarity(.40f),.66f));
    }
    @Test public void backgroundTestUsesTheVisibleFrameAndKeepsClippedOrDetailedRegions() {
        Detector.Box box=new Detector.Box(4,.45f,.25f,.25f,.75f,.75f);
        Detector.Box edge=new Detector.Box(4,.45f,.01f,.3f,.24f,.6f);
        int[] pixels=new int[Detector.PLANE];
        for(int[] frame:new int[][]{{960,540},{640,360},{360,640}}) {
            int width=frame[0],height=frame[1];
            java.util.Arrays.fill(pixels,0xff404040);
            assertTrue(Faces.lowTexture(pixels,box,width,height));
            assertFalse(Faces.lowTexture(pixels,edge,width,height));
            // A 4-pixel diagonal pattern has strong gradients along both axes.
            for(int y=0;y<Detector.SIZE;y++) for(int x=0;x<Detector.SIZE;x++)
                pixels[y*Detector.SIZE+x]=((x+y)&2)==0?0xff404040:0xffc0c0c0;
            assertFalse(Faces.lowTexture(pixels,box,width,height));
            int w=width<height?360:640,h=width>height?360:640;
            for(int y=0;y<h;y++) java.util.Arrays.fill(pixels,y*Detector.SIZE,y*Detector.SIZE+w,0xff707070);
            assertTrue(Faces.lowTexture(pixels,box,width,height));
        }
    }
    @Test public void weakDetectionsAreRemovedAndOnlyTheBestDistinctPeerCanVeto() {
        Detector.Box visible=new Detector.Box(4,.70f,.12f,.2f,.22f,.4f);
        Detector.Box distinct=new Detector.Box(4,.52f,.47f,.2f,.59f,.4f);
        java.util.List<Detector.Box> kept=new java.util.ArrayList<>(java.util.Arrays.asList(
            visible,new Detector.Box(4,.66f,.10f,.18f,.26f,.47f),
            new Detector.Box(4,.56f,.29f,.20f,.34f,.38f),distinct,
            new Detector.Box(4,.32f,.72f,.2f,.84f,.4f)));
        assertSame(distinct,Faces.separatePeer(kept,640,360));
        assertEquals(java.util.Collections.singletonList(visible),kept);
        assertNull(Faces.separatePeer(kept,640,360));
    }
    @Test public void switchingFacesOrResolvingAConflictRequiresThreeFreshReadings() {
        FrameAnalyzer.Result left=group(0,.1f,.6f),right=group(1,.1f,.6f);
        try(FaceSearch session=new FaceSearch(volunteer())) {
            session.observe(left,100);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(right,450).face);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(right,800).face);
            assertEquals(FaceSearch.State.REVIEW,session.observe(right,1150).face);
            session.observe(right.withFace(FaceSearch.State.AMBIGUOUS,-1),1500);
            session.observe(left,1850);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(left,2200).face);
            assertEquals(FaceSearch.State.REVIEW,session.observe(left,2550).face);
        }
    }
    @Test public void previewAndSquareCanSharePixelsWithoutLeakingPhotoPadding() {
        int[] rgb=new int[Detector.PLANE];
        float[] scratch=new float[Faces.SCRATCH_SIZE];
        java.nio.FloatBuffer tensor=java.nio.FloatBuffer.allocate(Detector.PLANE*3);
        try(Faces square=new Faces(null);Faces wide=new Faces(null,Faces.SEARCH_ROWS)) {
            for(boolean full:new boolean[]{false,true,false,true}) {
                Faces active=full?square:wide;
                (full?wide:square).resetPadding();
                int plane=full?Detector.PLANE:Faces.SEARCH_ROWS*Detector.SIZE;
                int end=full?Detector.PLANE:360*Detector.SIZE;
                java.util.Arrays.fill(rgb,0,end,0xff386adc);
                java.util.Arrays.fill(rgb,end,rgb.length,0);
                active.prepare(rgb,scratch,tensor);
                for(int c=0;c<3;c++) {
                    assertEquals((rgb[end-1]>>>(8*c))&255,tensor.get(c*plane+end-1),0);
                    if(!full) assertEquals(0,tensor.get((c+1)*plane-1),0);
                }
            }
        }
    }
    @Test public void faceInputMatchesPlanarBgrThroughPaddingAndBlockBoundaries() throws Exception {
        int plane=Detector.PLANE;
        int[] rgb=new int[plane];
        float[] scratch=new float[Faces.SCRATCH_SIZE];
        assertTrue(scratch.length*4<=48*1024);
        java.nio.FloatBuffer tensor=ByteBuffer.allocateDirect(plane*3*4)
                .order(java.nio.ByteOrder.nativeOrder()).asFloatBuffer();
        try(Faces faces=new Faces(null)) {
            for(int end:new int[]{plane,230400,0,4095,4096,4097,0}) {
                java.util.Arrays.fill(rgb,0,end,0xff396adb);
                java.util.Arrays.fill(rgb,end,plane,0xff000000);
                if(end>0) rgb[end-1]=0xffc818eb;
                faces.prepare(rgb,scratch,tensor);
                assertEquals(0,tensor.position());
                assertEquals(3*plane,tensor.remaining());
                for(int c=0;c<3;c++) for(int i=0;i<plane;i++)
                    if(tensor.get(c*plane+i)!=((rgb[i]>>>(8*c))&255))
                        fail("Incorrect BGR plane "+c+" at "+i+" with end "+end);
            }
        }
    }
    @Test public void olderControllerBoundsFacePreviewAndNeverEnlargesASmallSource() {
        assertEquals(640./1920,FaceSearch.captureScale(1920,1080),1e-6);
        assertEquals(1,FaceSearch.captureScale(320,180),1e-6);
        assertEquals(800,FaceSearch.gapMs(new FrameAnalyzer.Result(candidate(.1f).boxes,200,false,Detector.FACES)));
        assertEquals(840,FaceSearch.gapMs(new FrameAnalyzer.Result(candidate(.1f).boxes,2900,false,Detector.FACES)));
    }
    @Test @Config(sdk=34) public void facePreviewHasExtraDetailWithoutChangingTheModelSize() {
        assertEquals(.5,FaceSearch.captureScale(1920,1080),1e-6);
        assertEquals(.25,FaceSearch.captureScale(3840,2160),1e-6);
        assertEquals(640,Detector.SIZE);
    }
    private int[] noise(int seed) {
        int[] scene=new int[Detector.PLANE];
        java.util.Random random=new java.util.Random(seed);
        for(int i=0;i<scene.length;i++) scene[i]=0xff000000 | (random.nextInt(256)*0x010101);
        return scene;
    }
    private FrameAnalyzer.Result smallFace(float x,float y,FaceMotion.Shift shift) {
        Detector.Box box=new Detector.Box(4,.96f,x,y,x+.075f,y+.15f);
        FrameAnalyzer.Result result=new FrameAnalyzer.Result(java.util.Collections.singletonList(box),34,false,Detector.FACES);
        return result.withFace(FaceSearch.State.CANDIDATE,0,shift);
    }
    @Test public void measuredPanCanConfirmASmallFaceWithoutLoweringTheOverlapThreshold() {
        int[] first=noise(61),next=noise(62);
        for(int y=16;y<360;y++) System.arraycopy(first,y*640,next,(y-16)*640+40,600);
        FaceMotion movement=new FaceMotion();
        FrameAnalyzer.Result a=smallFace(.2f,.4f,FaceMotion.Shift.NONE);
        assertSame(FaceMotion.Shift.NONE,movement.update(first,640,360,a.boxes));
        FaceMotion.Shift shift=movement.update(next,640,360,a.boxes);
        assertEquals(40f/640,shift.x,1e-5);
        assertEquals(-16f/360,shift.y,1e-5);
        FrameAnalyzer.Result b=smallFace(.2f+shift.x,.4f+shift.y,shift);
        assertTrue(a.boxes.get(0).iou(b.boxes.get(0))<.35f);
        FrameAnalyzer.Result transported=AnalysisService.decode(AnalysisService.encode(b),Detector.FACES);
        try(FaceSearch session=new FaceSearch(volunteer())) {
            session.observe(a,1000);
            assertEquals(FaceSearch.State.REVIEW,session.observe(transported,1350).face);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(transported,1350).face);
            session.reset();
            session.observe(a,2100);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(b.withFace(FaceSearch.State.CANDIDATE,0),2450).face);
            session.reset();
            session.observe(a,3000);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(transported,5100).face);
        }
        movement.reset();
        assertSame(FaceMotion.Shift.NONE,movement.update(first,640,360,a.boxes));
        assertSame(FaceMotion.Shift.NONE,movement.update(next,640,320,a.boxes));
    }
    @Test public void panBetweenCoarseGridPointsKeepsTheCorrectOffset() {
        int[] first=noise(64),next=noise(65);
        // Blocks of different luminance, translated half a sampling cell in both axes.
        for(int y=359;y>=0;y--) for(int x=639;x>=0;x--)
            first[y*640+x]=first[(y/5)*5*640+(x/5)*5];
        java.util.List<Detector.Box> boxes=candidate(.54f).boxes;
        FaceMotion motion=new FaceMotion();
        for(int direction:new int[]{-1,1}) {
            int dx=direction*38,dy=direction*14;
            motion.reset();
            for(int y=Math.max(0,-dy);y<Math.min(360,360-dy);y++) {
                int x=Math.max(0,-dx);
                System.arraycopy(first,y*640+x,next,(y+dy)*640+x+dx,640-Math.abs(dx));
            }
            motion.update(first,640,360,boxes);
            FaceMotion.Shift shift=motion.update(next,640,360,boxes);
            assertEquals(dx/640f,shift.x,1e-5);
            assertEquals(dy/360f,shift.y,1e-5);
        }
    }
    @Test public void motionRejectsFlatBackgroundCutsAndInvalidReplies() {
        FaceMotion movement=new FaceMotion();
        FrameAnalyzer.Result a=candidate(.12f);
        for(int[] scene:new int[][]{new int[Detector.PLANE],noise(1),noise(2),noise(2),new int[Detector.PLANE]})
            assertSame(FaceMotion.Shift.NONE,movement.update(scene,640,360,a.boxes));
        android.os.Bundle data=AnalysisService.encode(a);
        data.putFloat("panY",.04f);
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putFloat("panX",.3f);
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putFloat("panX",Float.NaN);
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putFloat("panX",.04f);
        data.putString("comparison","DIFFERENT");
        data.remove("faceIndex");
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
    }
    @Test public void onlyOneUnambiguousFaceCanBeSelected() {
        float[] reference=volunteer();
        FaceVerifier.Ranking scores=new FaceVerifier.Ranking();
        scores.consider(0,reference,similarity(.43f),90);
        assertEquals(FaceSearch.State.DIFFERENT,scores.state());
        scores.consider(1,reference,similarity(.50f),90);
        assertEquals(FaceSearch.State.AMBIGUOUS,scores.state());
        assertEquals(-1,scores.candidate());
        scores.consider(2,reference,similarity(.95f),90);
        assertEquals(FaceSearch.State.AMBIGUOUS,scores.state());
        assertEquals(-1,scores.candidate());
        scores=new FaceVerifier.Ranking();
        scores.consider(0,reference,similarity(.27f),80);
        scores.consider(1,reference,similarity(.68f),90);
        scores.consider(2,reference,similarity(.19f),80);
        scores.consider(3,reference,similarity(.15f),25);
        assertEquals(FaceSearch.State.CANDIDATE,scores.state());
        assertEquals(1,scores.candidate());
        scores.consider(3,reference,similarity(.68f),80);
        assertEquals(FaceSearch.State.AMBIGUOUS,scores.state());
        assertEquals(-1,scores.candidate());
    }
    @Test public void missingScoreAtSimilarScaleCannotBreakATie() {
        FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
        float[] reference=volunteer();
        ranking.consider(0,reference,null,51);
        assertEquals(FaceSearch.State.UNCLEAR,ranking.state());
        ranking.consider(1,reference,similarity(.95f),53);
        assertEquals(FaceSearch.State.UNCLEAR,ranking.state());
        assertEquals(-1,ranking.candidate());
    }
    @Test public void lowDetailRivalsCanVetoButCannotCreateAnAlert() {
        float[] reference=volunteer();
        FaceVerifier.Ranking ranking=new FaceVerifier.Ranking();
        ranking.consider(1,reference,reference,26);
        assertEquals(-1,ranking.candidate());
        ranking.consider(0,reference,similarity(.90f),48);
        assertEquals(FaceSearch.State.AMBIGUOUS,ranking.state());
        ranking=new FaceVerifier.Ranking();
        ranking.consider(0,reference,reference,75);
        ranking.exclude(reference,null);
        assertEquals(FaceSearch.State.UNCLEAR,ranking.state());
        assertEquals(-1,ranking.candidate());
        ranking=new FaceVerifier.Ranking();
        ranking.consider(0,reference,similarity(.57f),40);
        assertEquals(FaceSearch.State.UNCLEAR,ranking.state());
        ranking.consider(1,reference,similarity(.81f),35);
        assertEquals(FaceSearch.State.AMBIGUOUS,ranking.state());
    }
    @Test public void anUncertainPeerNeedsThreeReadingsEvenAfterTransportAndAQualityChange() {
        FrameAnalyzer.Result regular=group(1,.04f,.60f);
        FrameAnalyzer.Result cautious=AnalysisService.decode(AnalysisService.encode(
                regular.withFace(FaceSearch.State.CAUTIOUS,1)),Detector.FACES);
        assertEquals(FaceSearch.State.CAUTIOUS,cautious.face);
        try(FaceSearch session=new FaceSearch(volunteer())) {
            session.observe(regular,100);
            assertEquals(FaceSearch.State.CAUTIOUS,session.observe(cautious,350).face);
            assertEquals(FaceSearch.State.REVIEW,session.observe(regular,600).face);
            session.reset();
            session.observe(cautious,800);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(regular,1100).face);
            session.observe(regular.withFace(FaceSearch.State.UNCLEAR),1350);
            assertEquals(FaceSearch.State.CAUTIOUS,session.observe(cautious,1600).face);
        }
    }
    @Test public void distantFaceNeedsThreeDistinctConsistentSamplesEvenAtTheSizeBoundary() {
        FaceVerifier.Ranking scores=new FaceVerifier.Ranking();
        scores.consider(1,volunteer(),similarity(.71f),37);
        assertEquals(FaceSearch.State.DISTANT,scores.state());
        FrameAnalyzer.Result r=group(1,.03f,.6f).withFace(scores.state(),scores.candidate());
        FrameAnalyzer.Result far=AnalysisService.decode(AnalysisService.encode(r),Detector.FACES);
        FrameAnalyzer.Result near=group(0,.61f,.04f);
        try(FaceSearch session=new FaceSearch(volunteer());LarvaAlert sound=new LarvaAlert()) {
            assertFalse(sound.trigger(session.observe(far,100),100));
            assertFalse(sound.trigger(session.observe(far,600),600));
            assertFalse(sound.trigger(session.observe(far,600),650));
            assertFalse(sound.trigger(session.observe(near,1150),1150));
            FrameAnalyzer.Result hit=session.observe(far,1650);
            assertEquals(FaceSearch.State.REVIEW,hit.face);
            assertEquals(1,hit.faceIndex);
            assertTrue(sound.trigger(hit,1650));
            session.observe(far.withFace(FaceSearch.State.UNCLEAR),2150);
            assertEquals(FaceSearch.State.DISTANT,session.observe(far,2650).face);
            assertEquals(FaceSearch.State.DISTANT,session.observe(far,3150).face);
            assertEquals(FaceSearch.State.DISTANT,session.observe(far,5250).face);
            assertEquals(FaceSearch.State.DISTANT,session.observe(far,5750).face);
            assertEquals(FaceSearch.State.REVIEW,session.observe(far,6250).face);
        }
    }
    @Test public void photoChecksUseTheAlignedFaceInsteadOfTheBackground() throws Exception {
        int[] pixels=java.util.Arrays.copyOf(noise(33),112*112);
        PhotoQuality.checkPixels(pixels);
        for(int level:new int[]{5,255,130,-1}) {
            for(int y=25;y<106;y++) for(int x=17;x<94;x++) {
                int v=level<0?x*2:level;
                pixels[y*112+x]=0xff000000|v*0x010101;
            }
            FrameAnalyzer.PhotoError error=assertThrows(FrameAnalyzer.PhotoError.class,()->PhotoQuality.checkPixels(pixels));
            String reason=level==5?"escuro":level==255?"claro":level==130?"contraste":"nitidez";
            assertTrue(error.getMessage(),error.getMessage().contains(reason));
        }
        float[] p={.35f,.36f,.65f,.36f,.50f,.51f,.39f,.65f,.61f,.65f};
        Detector.Box face=new Detector.Box(4,.96f,.2f,.15f,.8f,.85f,p);
        PhotoQuality.checkPose(face,300,300);
        assertThrows(FrameAnalyzer.PhotoError.class,()->PhotoQuality.checkPose(face,110,110));
        p[4]=.64f;
        assertThrows(FrameAnalyzer.PhotoError.class,()->PhotoQuality.checkPose(face,300,300));
    }
    @Test public void groupCueFollowsTheSelectedBoxAcrossChangesInOrderAndBeepsOnce() {
        try(FaceSearch session=new FaceSearch(volunteer());LarvaAlert sound=new LarvaAlert()) {
            FrameAnalyzer.Result a=group(3,.01f,.26f,.51f,.76f);
            FrameAnalyzer.Result b=group(1,.51f,.75f,.01f,.26f);
            FrameAnalyzer.Result first=AnalysisService.decode(AnalysisService.encode(a),Detector.FACES);
            FrameAnalyzer.Result next=AnalysisService.decode(AnalysisService.encode(b),Detector.FACES);
            assertEquals(3,first.faceIndex);
            assertEquals(850,FaceSearch.gapMs(first));
            assertEquals(250,FaceSearch.gapMs(candidate(.1f)));
            assertFalse(sound.trigger(session.observe(first,100),100));
            FrameAnalyzer.Result cue=session.observe(next,950);
            assertTrue(sound.trigger(cue,950));
            assertEquals(FaceSearch.State.REVIEW,cue.face);
            assertEquals(1,cue.faceIndex);
            assertFalse(sound.trigger(session.observe(first,1800),1800));
            FrameAnalyzer.Result moved=group(3,.76f,.51f,.26f,.01f);
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(moved,2650).face);
            FrameAnalyzer.Result unclear=moved.withFace(FaceSearch.State.AMBIGUOUS);
            assertEquals(-1,unclear.faceIndex);
            assertFalse(sound.trigger(session.observe(unclear,3500),3500));
            assertEquals(FaceSearch.State.CANDIDATE,session.observe(moved,4350).face);
        }
    }
    @Test public void invalidOrPrematureMatchIsRejectedAtTheProcessBoundary() {
        android.os.Bundle data=AnalysisService.encode(group(1,.02f,.52f));
        data.remove("faceIndex");
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putInt("faceIndex",2);
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putInt("faceIndex",1);
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.WATER));
        data.putBoolean("dark",true);
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putBoolean("dark",false);
        data.putString("comparison","REVIEW");
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putString("comparison","AMBIGUOUS");
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
        data.putString("comparison","CANDIDATE");
        data.putFloatArray("boxes",new float[30]);
        for(int i=0;i<30;i+=6) data.getFloatArray("boxes")[i]=4;
        assertThrows(IllegalArgumentException.class,()->AnalysisService.decode(data,Detector.FACES));
    }
    @Test public void liveConfirmationOnlyAcceleratesTwoSamplesAndRespectsMeasuredCost() {
        FaceCadence cadence=new FaceCadence();
        FrameAnalyzer.Result four=group(2,.01f,.26f,.51f,.76f);
        FrameAnalyzer.Result waiting=four.withFace(FaceSearch.State.DISTANT,2);
        FrameAnalyzer.Result ambiguous=four.withFace(FaceSearch.State.AMBIGUOUS);
        FrameAnalyzer.Result review=four.withFace(FaceSearch.State.REVIEW,2);
        assertEquals(675,cadence.waitMs(ambiguous,100,105,70));
        // 80 ms of analysis and 25 ms of transport per frame. The same total
        // time as before, with the first two readings brought forward by 80 ms.
        long a=cadence.waitMs(waiting,1000,105,70);
        long b=cadence.waitMs(waiting,1240,105,70);
        long c=cadence.waitMs(review,1480,105,70);
        assertEquals(65,a);
        assertEquals(65,b);
        assertEquals(320+320+850,a+b+c+3*(105+70));
        assertEquals(675,cadence.waitMs(waiting,2490,105,70));
        assertEquals(675,cadence.waitMs(waiting,4499,105,70));
        FrameAnalyzer.Result heavy=new FrameAnalyzer.Result(four.boxes,250,false,Detector.FACES)
                .withFace(FaceSearch.State.DISTANT,2);
        assertEquals(505,cadence.waitMs(heavy,4500,275,70));
        assertEquals(65,cadence.waitMs(waiting,5400,105,70));
        FrameAnalyzer.Result fast=new FrameAnalyzer.Result(candidate(.1f).boxes,24,false,Detector.FACES)
                .withFace(FaceSearch.State.CANDIDATE,0);
        assertEquals(65+80,cadence.waitMs(fast,5900,45,70));
        assertEquals(150,cadence.waitMs(fast,6160,45,70));
    }
    @Test public void slowGroupCaptureDoesNotBorrowTimeForExtraAcceleration() {
        FrameAnalyzer.Result four=group(1,.01f,.26f,.51f,.76f);
        FrameAnalyzer.Result check=new FrameAnalyzer.Result(four.boxes,110,false,Detector.FACES)
                .withFace(FaceSearch.State.DISTANT,1);
        FaceCadence cadence=new FaceCadence();
        assertEquals(229,cadence.waitMs(check,100,141,70));
        assertEquals(470,cadence.waitMs(check.withFace(FaceSearch.State.EMPTY),540,310,70));
        assertEquals(65,cadence.waitMs(check,4000,140,70));
        assertEquals(635,cadence.waitMs(check.withFace(FaceSearch.State.EMPTY),4275,310,70));
        FrameAnalyzer.Result pair=new FrameAnalyzer.Result(group(1,.1f,.6f).boxes,108,false,Detector.FACES)
                .withFace(FaceSearch.State.DISTANT,1);
        assertEquals(65,new FaceCadence().waitMs(pair,0,149,70));
        FrameAnalyzer.Result three=new FrameAnalyzer.Result(group(1,.01f,.34f,.66f).boxes,110,false,Detector.FACES)
                .withFace(FaceSearch.State.DISTANT,1);
        assertEquals(65,new FaceCadence().waitMs(three,0,141,70));
        assertEquals(65,new FaceCadence().waitMs(check.withFace(FaceSearch.State.CANDIDATE,1),0,141,70));
    }
    @Test public void confirmationRespectsSlowCaptureAndReturnsTimeEvenOnAMiss() {
        FrameAnalyzer.Result four=group(2,.01f,.26f,.51f,.76f);
        FrameAnalyzer.Result small=four.withFace(FaceSearch.State.DISTANT,2);
        FrameAnalyzer.Result absent=four.withFace(FaceSearch.State.DIFFERENT);
        FaceCadence cadence=new FaceCadence();
        assertEquals(65,cadence.waitMs(small,0,105,70));
        assertEquals(675+80,cadence.waitMs(absent,240,105,70));
        assertEquals(675,cadence.waitMs(absent,1170,105,70));
        assertEquals(84,cadence.waitMs(small,2020,166,70));
        assertEquals(675,cadence.waitMs(small,2340,105,70));
        FrameAnalyzer.Result slow=new FrameAnalyzer.Result(four.boxes,121,false,Detector.FACES)
                .withFace(FaceSearch.State.DISTANT,2);
        assertEquals(268,cadence.waitMs(slow,4000,146,70));
        assertEquals(675,cadence.waitMs(absent,4484,105,70));
    }
    @Test public void groupConfirmationMovesTimeWithoutBorrowingFromTheNextBurstAfterTimeout() {
        FrameAnalyzer.Result three=group(1,.01f,.31f,.65f);
        FrameAnalyzer.Result review=three.withFace(FaceSearch.State.REVIEW,1);
        FaceCadence cadence=new FaceCadence();
        long first=cadence.waitMs(three,0,105,70);
        assertEquals(65,first);
        long after=cadence.waitMs(review,240,105,70);
        assertEquals(320+650,first+after+2*(105+70));
        assertEquals(65,cadence.waitMs(three,970,105,70));
        cadence.onFrameTimeout();
        assertEquals(475,cadence.waitMs(three.withFace(FaceSearch.State.EMPTY),6300,105,70));
        assertEquals(65,cadence.waitMs(three,6950,105,70));
        // The old confirmation interval still applies to a regular pair.
        FaceCadence pairClock=new FaceCadence();
        assertEquals(145,pairClock.waitMs(group(0,.01f,.50f),0,105,70));
    }
    @Test public void distantFaceBudgetDoesNotIncreaseSustainedFrequency() {
        FrameAnalyzer.Result four=group(2,.01f,.26f,.51f,.76f);
        FrameAnalyzer.Result small=four.withFace(FaceSearch.State.DISTANT,2);
        FrameAnalyzer.Result review=four.withFace(FaceSearch.State.REVIEW,2);
        FaceCadence cadence=new FaceCadence();
        long time=0;
        for(int i=0;i<60;i++) {
            long start=time;
            for(FrameAnalyzer.Result r:new FrameAnalyzer.Result[]{small,small,review,review,review,review})
                time+=105+70+cadence.waitMs(r,time,105,70);
            assertEquals(2*320+4*850,time-start);
        }
    }
    @Test public void liveHistoryClearsFromNoticeWithoutStoppingOrRestoringAnOldResult() {
        org.robolectric.android.controller.ServiceController<LiveService> c=Robolectric.buildService(LiveService.class).create();
        LiveService service=c.get();
        ScanView view=new ScanView(service,true);
        FaceSearch search=new FaceSearch(volunteer());
        Bitmap frame=Bitmap.createBitmap(640,360,Bitmap.Config.ARGB_8888);
        NotificationManager notifications=(NotificationManager)service.getSystemService(Context.NOTIFICATION_SERVICE);
        try {
            LiveService.running=true;
            ReflectionHelpers.setField(service,"mode",Detector.FACES);
            ReflectionHelpers.setField(service,"faceSearch",search);
            ReflectionHelpers.setField(service,"overlay",view);
            ReflectionHelpers.setField(service,"frame",frame);
            for(int i=0;i<2;i++) {
                advance(300);
                ReflectionHelpers.setField(service,"capturedAt",android.os.SystemClock.elapsedRealtime());
                ReflectionHelpers.callInstanceMethod(service,"report",
                        ReflectionHelpers.ClassParameter.from(FrameAnalyzer.Result.class,candidate(.5f)));
            }
            assertEquals(1,view.historySize());
            Notification notice=Shadows.shadowOf(notifications).getNotification(41);
            assertEquals("Limpar rostos",notice.actions[0].title);
            Intent clear=Shadows.shadowOf(notice.actions[0].actionIntent).getSavedIntent();
            assertEquals(LiveService.CLEAR,clear.getAction());
            service.onStartCommand(clear,0,2);
            assertEquals(0,view.historySize());
            assertTrue(LiveService.running);
            assertTrue(FaceVerifier.valid(search.reference()));
            for(int i=0;i<3;i++) {
                if(i>0) {
                    advance(300);
                    ReflectionHelpers.setField(service,"capturedAt",android.os.SystemClock.elapsedRealtime());
                }
                ReflectionHelpers.callInstanceMethod(service,"report",
                        ReflectionHelpers.ClassParameter.from(FrameAnalyzer.Result.class,candidate(.5f)));
                assertEquals(i==2?1:0,view.historySize());
            }
            service.onStartCommand(new Intent(LiveService.STOP),0,3);
            assertEquals(0,view.historySize());
            assertFalse(FaceVerifier.valid(search.reference()));
        } finally {c.destroy();LiveService.lastReport=null;}
    }
    @Test public void liveGroupUpdatesOverlayAndNoticeAndRequestsOneAudibleCue() {
        org.robolectric.android.controller.ServiceController<LiveService> c=Robolectric.buildService(LiveService.class).create();
        LiveService service=c.get();
        FaceSearch session=new FaceSearch(volunteer());
        ScanView overlay=new ScanView(service,true);
        NotificationManager notifications=(NotificationManager)service.getSystemService(Context.NOTIFICATION_SERVICE);
        ShadowToneGenerator.reset();
        try {
            ReflectionHelpers.setField(service,"mode",Detector.FACES);
            ReflectionHelpers.setField(service,"faceSearch",session);
            ReflectionHelpers.setField(service,"overlay",overlay);
            ReflectionHelpers.setField(service,"sound",true);
            ReflectionHelpers.setField(service,"fast",true);
            FrameAnalyzer.Result a=group(0,.52f,.04f),b=group(1,.07f,.55f)
                    .withFace(FaceSearch.State.CANDIDATE,1,new FaceMotion.Shift(.03f,0));
            FrameAnalyzer.Result[] inputs={a,b,a,a.withFace(FaceSearch.State.AMBIGUOUS)};
            for(int i=0;i<inputs.length;i++) {
                ReflectionHelpers.setField(service,"capturedAt",android.os.SystemClock.elapsedRealtime());
                ReflectionHelpers.callInstanceMethod(service,"report",
                        ReflectionHelpers.ClassParameter.from(FrameAnalyzer.Result.class,inputs[i]));
                FrameAnalyzer.Result shown=ReflectionHelpers.getField(overlay,"result");
                boolean match=i==1 || i==2;
                assertEquals(match,shown.face==FaceSearch.State.REVIEW);
                assertEquals(inputs[i].faceIndex,shown.faceIndex);
                Notification notice=Shadows.shadowOf(notifications).getNotification(41);
                assertNotNull(notice);
                assertEquals(match,notice.extras.getCharSequence(Notification.EXTRA_TEXT).toString().contains("Possível correspondência"));
                assertEquals(i==0?0:1,ShadowToneGenerator.getPlayedTones().size());
                advance(450);
                if(i==1) assertNull(ReflectionHelpers.getField(overlay,"result"));
            }
            assertEquals(android.media.ToneGenerator.TONE_PROP_BEEP2,ShadowToneGenerator.getPlayedTones().get(0).type());
            assertEquals(300,ShadowToneGenerator.getPlayedTones().get(0).duration().toMillis());
            String report=ReflectionHelpers.callInstanceMethod(service,"summary",
                    ReflectionHelpers.ClassParameter.from(String.class,"Teste"));
            assertTrue(report,report.contains("4 quadros") && report.contains("80 ms em média"));
            assertTrue(report,report.contains("4 com rosto") && report.contains("2 com possível correspondência"));
        } finally {
            ReflectionHelpers.setField(service,"overlay",null);
            c.destroy();
            ShadowToneGenerator.reset();
            LiveService.lastReport=null;
        }
        assertFalse(FaceVerifier.valid(session.reference()));
    }
    @Test public void photoCueNeedsSuccessiveOverlappingFramesAndClearsBetweenSearches() {
        float[] reference=volunteer();
        FaceSearch search=new FaceSearch(reference);
        LarvaAlert alert=new LarvaAlert();
        FrameAnalyzer.Result hit=AnalysisService.decode(AnalysisService.encode(candidate(.1f)),Detector.FACES);
        assertFalse(alert.trigger(search.observe(hit,100),100));
        assertFalse(alert.trigger(search.observe(hit,100),200));
        assertFalse(alert.trigger(search.observe(candidate(.65f),300),300));
        assertFalse(alert.trigger(search.observe(hit,500),500));
        assertFalse(alert.trigger(search.observe(hit,2601),2601));
        FrameAnalyzer.Result match=search.observe(candidate(.12f),2900);
        assertEquals(FaceSearch.State.REVIEW,match.face);
        assertTrue(alert.trigger(match,2900));
        assertFalse(alert.trigger(search.observe(hit,3200),3200));
        search.observe(hit.withFace(FaceSearch.State.DIFFERENT),3600);
        assertEquals(FaceSearch.State.CANDIDATE,search.observe(hit,3800).face);
        search.reset();
        assertEquals(FaceSearch.State.CANDIDATE,search.observe(hit,4100).face);
        search.close();
        assertArrayEquals(new float[reference.length],reference,0);
        assertFalse(FaceVerifier.valid(reference));
    }

    @Test public void choosingPhotoCanBeCancelledOrSkippedBeforeOpeningVideo() {
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Rostos").performClick();
            lookup(top,"Abrir vídeo").performClick();
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(50);
            Intent picker=Shadows.shadowOf(a).getNextStartedActivity();
            assertEquals("image/*",picker.getType());
            assertTrue(picker.getBooleanExtra(Intent.EXTRA_LOCAL_ONLY,false));
            a.onActivityResult(FaceSetup.PHOTO,Activity.RESULT_CANCELED,null);
            assertNull(ReflectionHelpers.getField(a,"faceSearch"));
            assertNull(Shadows.shadowOf(a).getNextStartedActivity());
            lookup(top,"Abrir vídeo").performClick();
            ShadowAlertDialog.getLatestAlertDialog().getButton(AlertDialog.BUTTON_NEUTRAL).performClick();
            advance(50);
            assertEquals("video/*",Shadows.shadowOf(a).getNextStartedActivity().getType());
        }
    }

    @Test public void rejectedReferenceShowsReasonAndOffersAnotherLocalPhoto() {
        Application app=RuntimeEnvironment.getApplication();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{
            Message response=Message.obtain(null,1,m.arg1,m.arg2);
            response.getData().putString("error","Rosto sem nitidez.");
            try {m.replyTo.send(response);} catch(android.os.RemoteException e) {fail();}
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),worker.getBinder());
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Rostos").performClick();
            lookup(top,"Buscar por foto").performClick();
            ShadowAlertDialog.getLatestAlertDialog().getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(50);
            Shadows.shadowOf(a).getNextStartedActivity();
            a.onActivityResult(FaceSetup.PHOTO,Activity.RESULT_OK,new Intent().setData(android.net.Uri.parse("content://volunteer/blur")));
            advance(150);
            assertNull(ReflectionHelpers.getField(a,"faceSearch"));
            AlertDialog retry=ShadowAlertDialog.getLatestAlertDialog();
            assertEquals("Rosto sem nitidez.",Shadows.shadowOf(retry).getMessage().toString());
            retry.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(50);
            assertTrue(Shadows.shadowOf(a).getNextStartedActivity().getBooleanExtra(Intent.EXTRA_LOCAL_ONLY,false));
            a.onActivityResult(FaceSetup.PHOTO,Activity.RESULT_CANCELED,null);
            assertNull(ReflectionHelpers.getField(a,"faceSearch"));
        }
    }

    @Test public void livePhotoReferenceIsAOneSessionHandle() {
        Application app=RuntimeEnvironment.getApplication();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{
            assertEquals(AnalysisService.PHOTO,m.what);
            assertEquals(Detector.FACES,m.arg2);
            assertNotNull(m.getData().getParcelable("photo"));
            Message reply=Message.obtain(null,1,m.arg1,m.arg2);
            reply.getData().putFloatArray(AnalysisService.REFERENCE,volunteer());
            try {m.replyTo.send(reply);} catch(android.os.RemoteException e) {fail();}
            return true;
        }));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),worker.getBinder());
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            lookup(top,"Rostos").performClick();
            lookup(top,"Buscar por foto").performClick();
            ShadowAlertDialog.getLatestAlertDialog().getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            advance(50);
            assertEquals("image/*",Shadows.shadowOf(a).getNextStartedActivity().getType());
            a.onActivityResult(FaceSetup.PHOTO,Activity.RESULT_OK,new Intent().setData(android.net.Uri.parse("content://volunteer/test")));
            advance(150);
            assertTrue(lookup(top,"Encerrar busca").isShown());
            FaceSearch active=ReflectionHelpers.getField(a,"faceSearch");
            assertTrue(FaceVerifier.valid(active.reference()));
            Intent loader=Shadows.shadowOf(a).getNextStartedService();
            assertEquals(AnalysisService.class.getName(),loader.getComponent().getClassName());
            a.onActivityResult(12,Activity.RESULT_OK,new Intent());
            advance(80);
            Intent live=Shadows.shadowOf(a).getNextStartedService();
            assertEquals(LiveService.class.getName(),live.getComponent().getClassName());
            assertSame(active,live.getExtras().getBinder(FaceSearch.SESSION));
            assertFalse(live.hasExtra("photo"));
            assertFalse(live.hasExtra(AnalysisService.REFERENCE));
            ShadowAlertDialog.getLatestAlertDialog().getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
            advance(100);
            assertNull(ReflectionHelpers.getField(a,"faceSearch"));
            assertFalse(FaceVerifier.valid(active.reference()));
            assertTrue(lookup(top,"Buscar por foto").isShown());
        }
    }

    @Test @Config(shadows=CarTexture.class)
    public void recordedSearchKeepsTheAlertUntilTheOperatorEndsTheSession() throws Exception {
        Application app=RuntimeEnvironment.getApplication();
        ShadowMediaPlayer.setCreateListener((real,shadow)->{
            ReflectionHelpers.setField(shadow,"videoWidth",1920);
            ReflectionHelpers.setField(shadow,"videoHeight",1080);
        });
        ShadowMediaPlayer.setMediaInfoProvider(data->new ShadowMediaPlayer.MediaInfo(10000,10));
        java.util.List<Message> jobs=new java.util.ArrayList<>();
        Messenger worker=new Messenger(new Handler(Looper.getMainLooper(),m->{jobs.add(Message.obtain(m));return true;}));
        Shadows.shadowOf(app).setComponentNameAndServiceForBindService(new ComponentName(app,AnalysisService.class),worker.getBinder());
        File file=File.createTempFile("face-review",".mp4",app.getCacheDir());
        SurfaceTexture texture=new SurfaceTexture(0);
        try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity a=controller.get();
            View top=a.getWindow().getDecorView();
            FaceSearch search=new FaceSearch(volunteer());
            ReflectionHelpers.callInstanceMethod(a,"startSearch",ReflectionHelpers.ClassParameter.from(FaceSearch.class,search));
            a.onActivityResult(11,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(file)));
            VideoReader reader=ReflectionHelpers.getField(a,"video");
            reader.onSurfaceTextureAvailable(texture,640,360);
            advance(500);
            reader.onSurfaceTextureUpdated(texture);
            advance(50);
            for(int i=0;i<3;i++) {
                Message request=jobs.get(i);
                assertEquals(Detector.FACES,request.arg2);
                assertArrayEquals(volunteer(),request.getData().getFloatArray(AnalysisService.REFERENCE),0);
                Bitmap sent=request.getData().getParcelable("bitmap");
                assertEquals(640,sent.getWidth());
                assertEquals(360,sent.getHeight());
                assertEquals(Bitmap.Config.RGB_565,sent.getConfig());
                Message reply=Message.obtain(null,1,request.arg1,request.arg2);
                FrameAnalyzer.Result r=i==0?group(3,.01f,.26f,.51f,.76f):group(1,.51f,.75f,.01f,.26f);
                if(i==2) r=r.withFace(FaceSearch.State.DIFFERENT);
                reply.setData(AnalysisService.encode(r));
                request.replyTo.send(reply);
                advance(380);
                if(i==0) assertNull(lookup(top,"Ver alerta"));
                else assertTrue(lookup(top,"Ver alerta").isShown());
                if(i==2) {
                    // The end timestamp alone must never count as a new face sample.
                    VideoReader.Listener listener=ReflectionHelpers.getField(reader,"listener");
                    listener.progress(10000);
                    listener.finished();
                    advance(100);
                    assertEquals(3,jobs.size());
                } else {
                    reader.onSurfaceTextureUpdated(texture);
                    advance(50);
                    assertEquals(i+1,jobs.size());
                    advance(450);
                    reader.onSurfaceTextureUpdated(texture);
                    advance(50);
                    assertEquals(i+2,jobs.size());
                }
            }
            FrameAnalyzer.Result kept=ReflectionHelpers.getField(a,"markedResult");
            assertEquals(FaceSearch.State.REVIEW,kept.face);
            assertEquals(1,kept.faceIndex);
            ScanView marks=ReflectionHelpers.getField(reader,"marks");
            assertEquals(1,marks.historySize());
            lookup(top,"Encerrar busca").performClick();
            assertEquals(0,marks.historySize());
            assertNull(ReflectionHelpers.getField(a,"markedResult"));
            assertFalse(FaceVerifier.valid(search.reference()));
            assertTrue(lookup(top,"Buscar por foto").isShown());
            assertFalse(lookup(top,"Ver alerta").isShown());
        } finally {
            texture.release();
            ShadowMediaPlayer.resetStaticState();
            file.delete();
        }
    }

    @Test public void binderResultPreservesDetectionCoordinatesAndScore() {
        Detector.Box b=new Detector.Box(4,.95f,.12f,.15f,.77f,.91f);
        FrameAnalyzer.Result r=new FrameAnalyzer.Result(java.util.Collections.singletonList(b),94,false,Detector.FACES);
        FrameAnalyzer.Result out=AnalysisService.decode(AnalysisService.encode(r),Detector.FACES);
        assertEquals(1,out.boxes.size());
        assertEquals(b.left,out.boxes.get(0).left,.001);
        assertEquals(b.score,out.boxes.get(0).score,.001);
        assertEquals(b.kind,out.boxes.get(0).kind);
        assertEquals(94,out.ms);
        assertFalse(out.dark);
    }
}
