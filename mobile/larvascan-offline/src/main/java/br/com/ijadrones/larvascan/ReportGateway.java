package br.com.ijadrones.larvascan;

import android.graphics.Bitmap;
import android.util.Base64;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;
import java.util.UUID;

import javax.net.ssl.HttpsURLConnection;
import org.json.JSONException;
import org.json.JSONObject;

/** The only network client. Never follow a redirect carrying a link code or device token. */
class ReportGateway {
    static final String PAIR="/api/mobile/agro/vincular", REPORT="/api/mobile/agro/relatos";
    static final int MAX_BYTES=128*1024;
    static final class Response {
        final int status;
        final JSONObject data;
        Response(int status,JSONObject data) {this.status=status;this.data=data;}
        boolean ok() {return status==201 || status==200;}
    }

    static String origin(String input) {
        String value=input.trim();
        if(!value.contains("://")) value="https://"+value;
        try {
            URI uri=new URI(value);
            if(!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost()==null ||
                    uri.getRawUserInfo()!=null || uri.getRawQuery()!=null || uri.getRawFragment()!=null ||
                    !("".equals(uri.getRawPath()) || "/".equals(uri.getRawPath()))) return "";
            int port=uri.getPort();
            if(port==0 || port>65535) return "";
            String host=uri.getHost().toLowerCase(Locale.ROOT)+(port<0?"":":"+port);
            return host.equalsIgnoreCase(uri.getRawAuthority())?"https://"+host:"";
        } catch(java.net.URISyntaxException error) {return "";}
    }

    static String code(String value) {
        // Same alphabet as CODE_ALPHABET in agro/relatos_ia.py. Never guess a similar character.
        String clean=value.replaceAll("[\\s\\p{Zs}-]","");
        return clean.matches("[A-HJ-NP-Za-hj-np-z2-9]{12}")?clean.toUpperCase(Locale.ROOT):"";
    }

    // Build the body once. Every retry reuses exactly the same id, image and time.
    static byte[] body(String type,String plate,boolean live,Bitmap crop,long time) throws JSONException,IOException {
        if(crop.getWidth()>640 || crop.getHeight()>640) throw new IOException();
        JSONObject result=new JSONObject();
        if("placa".equals(type)) {
            if(plate==null || !plate.matches("[A-Z]{3}[0-9][A-Z0-9][0-9]{2}")) throw new IOException();
            result.put("placa",plate);
        } else if(!"rosto".equals(type)) throw new IOException();
        ByteArrayOutputStream jpeg=new ByteArrayOutputStream();
        for(int quality:new int[]{85,66,45,25}) {
            jpeg.reset();
            if(!crop.compress(Bitmap.CompressFormat.JPEG,quality,jpeg)) throw new IOException();
            if(jpeg.size()<=MAX_BYTES) break;
        }
        if(jpeg.size()==0 || jpeg.size()>MAX_BYTES) throw new IOException();
        SimpleDateFormat utc=new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'",Locale.ROOT);
        utc.setTimeZone(TimeZone.getTimeZone("UTC"));
        return result.put("id",UUID.randomUUID().toString()).put("tipo",type)
                .put("origem",live?"ao_vivo":"video").put("capturado_em",utc.format(new Date(time)))
                .put("imagem",Base64.encodeToString(jpeg.toByteArray(),Base64.NO_WRAP))
                // Android escapes base64 slashes. Keep the body within the API's 180 KiB limit.
                .toString().replace("\\/","/").getBytes(StandardCharsets.UTF_8);
    }

    Response post(String base,String path,String token,byte[] bytes) throws IOException,JSONException {
        return request(base,path,token,bytes,null,null,0);
    }

    Response live(ReportQueue.Device device,String session,String action,byte[] bytes)
            throws IOException,JSONException {
        return request(device.base,"/api/mobile/agro/ao-vivo",device.token,bytes,session,action,0);
    }

    Response frame(ReportQueue.Device device,String session,int sequence,byte[] bytes)
            throws IOException,JSONException {
        return request(device.base,"/api/mobile/agro/ao-vivo",device.token,bytes,session,"frame",sequence);
    }

    Response video(ReportQueue.Device device,String session,int sequence,byte[] bytes)
            throws IOException,JSONException {
        return request(device.base,"/api/mobile/agro/ao-vivo",device.token,bytes,session,"video",sequence);
    }

    private Response request(String base,String path,String token,byte[] bytes,String session,String action,int sequence)
            throws IOException,JSONException {
        if(base.isEmpty() || !base.equals(origin(base))) throw new IOException();
        HttpsURLConnection http=(HttpsURLConnection)new URL(base+path).openConnection();
        boolean complete=false;
        try {
            http.setInstanceFollowRedirects(false);
            http.setUseCaches(false);
            http.setConnectTimeout(session==null?7000:2500);
            http.setReadTimeout(session==null?10000:2500);
            http.setRequestMethod("POST");
            if(session==null) http.setRequestProperty("Content-Type","application/json");
            else {
                http.setRequestProperty("X-Live-Version","2");
                if(sequence>0) http.setRequestProperty("X-Live-Seq",Integer.toString(sequence));
                http.setRequestProperty("X-Live-Session",session);
                http.setRequestProperty("X-Live-Action",action);
                http.setRequestProperty("Cache-Control","no-store");
                http.setRequestProperty("Content-Type","frame".equals(action)?"image/jpeg":"application/octet-stream");
            }
            http.setRequestProperty("Accept","application/json");
            if(token!=null) http.setRequestProperty("Authorization","Bearer "+token);
            http.setDoOutput(true);
            http.setFixedLengthStreamingMode(bytes.length);
            try(OutputStream out=http.getOutputStream()) {out.write(bytes);}
            int status=http.getResponseCode();
            if(status!=200 && status!=201) return new Response(status,null);
            try(InputStream in=http.getInputStream()) {
                ByteArrayOutputStream result=new ByteArrayOutputStream();
                byte[] block=new byte[1024];
                int n;
                while((n=in.read(block))!=-1) {
                    if(result.size()+n>4096) throw new IOException();
                    result.write(block,0,n);
                }
                Response reply=new Response(status,new JSONObject(result.toString("UTF-8")));
                complete=true;
                return reply;
            }
        } finally {
            // A fully consumed live reply lets the next frame reuse the HTTPS connection.
            if(!complete || session==null) http.disconnect();
        }
    }
}
