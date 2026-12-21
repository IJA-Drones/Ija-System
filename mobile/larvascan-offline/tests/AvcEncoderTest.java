package br.com.ijadrones.larvascan;

import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
public class AvcEncoderTest implements AvcEncoder.Sink {
    private static final byte[] SPS={0x67,66,(byte)0xc0,31,12};
    private static final byte[] PPS={0x68,21,33};
    private static final byte[] IDR={0x65,42,54};
    private static final byte[] DELTA={0x41,13,57};
    private final List<byte[]> sent=new ArrayList<>();
    private int requests;
    private boolean available=true;
    private final AvcEncoder.Packets packets=new AvcEncoder.Packets(this,()->requests++);

    @Override public boolean send(byte[] batch) {
        if(available) sent.add(batch);
        return available;
    }
    @Override public void failed() {fail("unexpected encoder failure");}

    private static byte[] annex(byte[]... units) {
        int n=0;
        for(byte[] unit:units) n+=4+unit.length;
        ByteBuffer out=ByteBuffer.allocate(n);
        for(byte[] unit:units) out.putInt(1).put(unit);
        return out.array();
    }
    private void feed(byte[] bytes,long pts,long now) {
        System.arraycopy(bytes,0,packets.source,0,bytes.length);
        packets.accept(bytes.length,pts,now);
    }
    private void config() {
        ByteBuffer source=ByteBuffer.wrap(annex(SPS,PPS)).asReadOnlyBuffer();
        packets.configuration(source);
        assertEquals(0,source.position());
    }
    private static void check(ByteBuffer in,int key,long pts,byte[] expected) {
        assertEquals(key,in.get());
        assertEquals(pts,in.getLong());
        assertEquals(expected.length,in.getInt());
        byte[] bytes=new byte[expected.length];
        in.get(bytes);
        assertArrayEquals(expected,bytes);
    }

    @Test public void surfaceIsBaselineCbr30WithNoRepeatsOrReordering() {
        MediaFormat f=AvcEncoder.format(1280,720,30);
        assertEquals("video/avc",f.getString(MediaFormat.KEY_MIME));
        assertEquals(MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface,f.getInteger(MediaFormat.KEY_COLOR_FORMAT));
        assertEquals(MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline,f.getInteger(MediaFormat.KEY_PROFILE));
        assertEquals(MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR,f.getInteger(MediaFormat.KEY_BITRATE_MODE));
        assertEquals(2400000,f.getInteger(MediaFormat.KEY_BIT_RATE));
        assertEquals(1800000,AvcEncoder.format(540,960,30).getInteger(MediaFormat.KEY_BIT_RATE));
        assertEquals(MediaCodecInfo.CodecProfileLevel.AVCLevel31,f.getInteger(MediaFormat.KEY_LEVEL));
        assertEquals(0,f.getInteger(MediaFormat.KEY_MAX_B_FRAMES));
        assertEquals(30,f.getInteger(MediaFormat.KEY_FRAME_RATE));
        assertEquals(30f,f.getFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER),0);
        assertEquals(1,f.getInteger(MediaFormat.KEY_I_FRAME_INTERVAL));
        assertFalse(f.containsKey(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER));
    }

    @Test public void preferredRateUsesLevel32AndStaysBelowThreeMbps() {
        MediaFormat f=AvcEncoder.format(1280,720,36);
        assertEquals(MediaCodecInfo.CodecProfileLevel.AVCLevel32,f.getInteger(MediaFormat.KEY_LEVEL));
        assertEquals(MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline,f.getInteger(MediaFormat.KEY_PROFILE));
        assertEquals(36,f.getInteger(MediaFormat.KEY_FRAME_RATE));
        assertEquals(36f,f.getFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER),0);
        assertEquals(2880000,f.getInteger(MediaFormat.KEY_BIT_RATE));
        assertEquals(2160000,AvcEncoder.format(960,540,36).getInteger(MediaFormat.KEY_BIT_RATE));
    }

    @Test public void sixtyIsOptInAndKeepsBothHardwareFallbacks() {
        assertArrayEquals(new int[]{36,30},AvcEncoder.rates(false));
        assertArrayEquals(new int[]{60,36,30},AvcEncoder.rates(true));
        MediaFormat f=AvcEncoder.format(1280,720,60);
        assertEquals(60,f.getInteger(MediaFormat.KEY_FRAME_RATE));
        assertEquals(60f,f.getFloat(MediaFormat.KEY_MAX_FPS_TO_ENCODER),0);
        assertEquals(MediaCodecInfo.CodecProfileLevel.AVCLevel32,f.getInteger(MediaFormat.KEY_LEVEL));
        assertEquals(MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline,f.getInteger(MediaFormat.KEY_PROFILE));
        assertEquals(MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR,f.getInteger(MediaFormat.KEY_BITRATE_MODE));
        assertEquals(4800000,f.getInteger(MediaFormat.KEY_BIT_RATE));
        assertEquals(3600000,AvcEncoder.format(540,960,60).getInteger(MediaFormat.KEY_BIT_RATE));
        assertEquals(0,f.getInteger(MediaFormat.KEY_MAX_B_FRAMES));
        assertEquals(1,f.getInteger(MediaFormat.KEY_I_FRAME_INTERVAL));
        assertFalse(f.containsKey(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER));
    }

    @Test public void sixtyFramesPerSecondFitSevenCompatibleBatchesPerGop() {
        AvcEncoder.Packets fast=new AvcEncoder.Packets(this,()->requests++,60);
        fast.configuration(ByteBuffer.wrap(annex(SPS,PPS)));
        for(int i=0;i<120;i++) {
            long now=i*1000L/60;
            byte[] frame=annex(i%60==0?IDR:DELTA);
            System.arraycopy(frame,0,fast.source,0,frame.length);
            fast.accept(frame.length,1+i*1000000L/60,now);
            fast.tick(now);
        }
        fast.tick(3000);
        assertEquals(14,sent.size());
        int i=0;
        for(byte[] batch:sent) {
            assertTrue(batch.length<=192*1024);
            ByteBuffer records=ByteBuffer.wrap(batch);
            int count=0;
            while(records.hasRemaining()) {
                boolean idr=i%60==0;
                if(idr) assertEquals(0,count);
                check(records,idr?1:0,1+i*1000000L/60,idr?annex(SPS,PPS,IDR):annex(DELTA));
                i++;
                count++;
            }
            assertTrue(count==8 || count==9);
        }
        assertEquals(120,i);
        assertEquals(0,requests);
    }

    @Test public void sixtyModeStillFlushesTheLastFrameOnAStaticScreen() {
        AvcEncoder.Packets fast=new AvcEncoder.Packets(this,()->requests++,60);
        byte[] first=annex(SPS,PPS,IDR);
        System.arraycopy(first,0,fast.source,0,first.length);
        fast.accept(first.length,40,100);
        fast.tick(259);
        assertTrue(sent.isEmpty());
        fast.tick(260);
        assertEquals(1,sent.size());
        check(ByteBuffer.wrap(sent.get(0)),1,40,first);
    }

    @Test public void thirtySixFramesUseSixCompleteBatchesWithoutATrailingDelta() {
        AvcEncoder.Packets regular=new AvcEncoder.Packets(this,()->requests++,36);
        regular.configuration(ByteBuffer.wrap(annex(SPS,PPS)));
        for(int i=0;i<72;i++) {
            long now=i*1000L/36;
            byte[] frame=annex(i%36==0?IDR:DELTA);
            System.arraycopy(frame,0,regular.source,0,frame.length);
            regular.accept(frame.length,1+i*1000000L/36,now);
            regular.tick(now);
            assertEquals((i+1)/6,sent.size());
        }
        regular.tick(2500);
        assertEquals(12,sent.size());
        assertEquals(0,requests);
    }

    @Test(expected=UnsupportedOperationException.class) @Config(sdk=22)
    public void oldAndroidCannotStartAnUnverifiedEncoder() throws Exception {
        new AvcEncoder(1280,720,this).close();
    }

    @Test public void fiveFramesProduceOneBatchWithStrictlyIncreasingMicroseconds() {
        config();
        feed(annex(DELTA),1,0);
        long pts=9_013_000_111L;
        feed(annex(IDR),pts,1);
        for(int i=1;i<=4;i++) feed(annex(DELTA),pts-i,1+i*33);
        assertEquals(1,sent.size());
        ByteBuffer in=ByteBuffer.wrap(sent.get(0));
        check(in,1,pts,annex(SPS,PPS,IDR));
        for(int i=1;i<=4;i++) check(in,0,pts+i,annex(DELTA));
        assertFalse(in.hasRemaining());
        assertEquals(0,requests);
    }

    @Test public void partialBatchFlushesOnDeadlineEvenOnAStaticScreen() {
        config();
        feed(new byte[]{0,0,1,0x65,42,54},33,1000);
        packets.tick(1159);
        assertTrue(sent.isEmpty());
        assertEquals(1,packets.waitMs(1159));
        packets.tick(1160);
        packets.tick(6400);
        assertEquals(1,sent.size());
        check(ByteBuffer.wrap(sent.get(0)),1,33,annex(SPS,PPS,IDR));
    }

    @Test public void parameterSetsArePrependedExactlyOnceToEveryKeyframe() {
        feed(annex(SPS,PPS,IDR),100,0);
        feed(annex(DELTA),200,33);
        byte[] replacement={0x68,11,22};
        feed(annex(SPS,replacement,IDR),300,67);
        packets.tick(227);
        assertEquals(2,sent.size());
        ByteBuffer first=ByteBuffer.wrap(sent.get(0));
        check(first,1,100,annex(SPS,PPS,IDR));
        check(first,0,200,annex(DELTA));
        assertFalse(first.hasRemaining());
        check(ByteBuffer.wrap(sent.get(1)),1,300,annex(SPS,replacement,IDR));
    }

    @Test public void avcConfigurationAndLengthPrefixedSlicesAreConvertedToAnnexB() {
        ByteBuffer avcc=ByteBuffer.allocate(64);
        avcc.put(new byte[]{1,66,(byte)0xc0,31,(byte)0xfd,(byte)0xe1});
        avcc.putShort((short)SPS.length).put(SPS).put((byte)1).putShort((short)PPS.length).put(PPS);
        avcc.flip();
        packets.configuration(avcc);
        feed(new byte[]{0,3,0x65,42,54,0,3,0x65,42,54},15,20);
        packets.tick(180);
        check(ByteBuffer.wrap(sent.get(0)),1,15,annex(SPS,PPS,IDR,IDR));
    }

    @Test public void fourByteLengthsCanResembleThreeByteStartCodes() {
        config();
        byte[] payload=new byte[275];
        Arrays.fill(payload,(byte)44);
        payload[0]=0x65;
        feed(ByteBuffer.allocate(4+payload.length).putInt(payload.length).put(payload).array(),25,1);
        packets.tick(161);
        check(ByteBuffer.wrap(sent.get(0)),1,25,annex(SPS,PPS,payload));
    }

    @Test public void missingHeadersAndRejectedUploadsRequireAFreshKeyframe() {
        feed(annex(IDR),100,0);
        assertEquals(1,requests);
        config();
        available=false;
        feed(annex(IDR),200,40);
        packets.tick(200);
        assertEquals(2,requests);
        available=true;
        feed(annex(DELTA),300,240);
        packets.tick(400);
        assertTrue(sent.isEmpty());
        feed(annex(IDR),400,440);
        packets.tick(600);
        assertEquals(1,sent.size());
        check(ByteBuffer.wrap(sent.get(0)),1,400,annex(SPS,PPS,IDR));
    }

    private static byte[] largeDelta() {
        byte[] large=new byte[100*1024];
        Arrays.fill(large,(byte)65);
        return annex(large);
    }

    @Test public void aggregateOverflowFlushesBeforeAppendingWithoutBreakingReferences() {
        config();
        byte[] large=largeDelta();
        feed(annex(IDR),10,1);
        feed(large,20,34);
        feed(large,30,67);
        assertEquals(1,sent.size());
        feed(annex(DELTA),40,100);
        packets.tick(260);
        assertEquals(2,sent.size());
        assertEquals(0,requests);
        ByteBuffer first=ByteBuffer.wrap(sent.get(0)),second=ByteBuffer.wrap(sent.get(1));
        check(first,1,10,annex(SPS,PPS,IDR));
        check(first,0,20,large);
        check(second,0,30,large);
        check(second,0,40,annex(DELTA));
        assertFalse(first.hasRemaining());
        assertFalse(second.hasRemaining());
    }

    @Test public void aRejectedSplitCannotSendTheOrphanedDelta() {
        config();
        feed(annex(IDR),10,1);
        feed(largeDelta(),20,34);
        available=false;
        feed(largeDelta(),30,67);
        assertEquals(1,requests);
        available=true;
        feed(annex(DELTA),40,100);
        packets.tick(260);
        assertTrue(sent.isEmpty());
        feed(annex(IDR),50,300);
        packets.tick(460);
        check(ByteBuffer.wrap(sent.get(0)),1,50,annex(SPS,PPS,IDR));
    }

    @Test public void anOversizedRecordPreservesPriorFramesThenRequestsOneKeyframe() {
        config();
        feed(annex(IDR),10,1);
        packets.accept(192*1024+1,20,34);
        assertEquals(1,requests);
        feed(annex(DELTA),30,67);
        packets.tick(260);
        assertEquals(1,sent.size());
        check(ByteBuffer.wrap(sent.get(0)),1,10,annex(SPS,PPS,IDR));
        feed(annex(IDR),50,300);
        packets.tick(460);
        check(ByteBuffer.wrap(sent.get(1)),1,50,annex(SPS,PPS,IDR));
    }

    @Test public void viewerChangeDiscardsAnUnsentBatchAndWaitsForIdr() {
        config();
        feed(annex(IDR),10,0);
        packets.reset();
        feed(annex(DELTA),20,33);
        packets.tick(200);
        assertTrue(sent.isEmpty());
        feed(annex(IDR),30,233);
        packets.tick(393);
        check(ByteBuffer.wrap(sent.get(0)),1,30,annex(SPS,PPS,IDR));
    }
}
