package io.avids.jarvis;

import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.io.*;
import java.net.URI;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.UUID;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;

/** Per-device voice credentials never go through the chat transport. */
final class SpeechApi {
    private static final String ALIAS="voice.api.key";
    private static synchronized SecretKey key() throws Exception {
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if(store.containsAlias(ALIAS))return (SecretKey)store.getKey(ALIAS,null);
        KeyGenerator kg=KeyGenerator.getInstance("AES","AndroidKeyStore");
        kg.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return kg.generateKey();
    }
    static JSONObject read(SharedPreferences p,String kind)throws Exception{
        String item=p.getString("speech."+kind,null);
        if(item==null)return null;
        String[] parts=item.split(":");
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.NO_WRAP)));
        c.updateAAD(kind.getBytes(StandardCharsets.UTF_8));
        return new JSONObject(new String(c.doFinal(Base64.decode(parts[1],Base64.NO_WRAP)),StandardCharsets.UTF_8));
    }
    private static void save(SharedPreferences p,String kind,JSONObject cfg)throws Exception{
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE,key());
        c.updateAAD(kind.getBytes(StandardCharsets.UTF_8));
        String item=Base64.encodeToString(c.getIV(),Base64.NO_WRAP)+":"+
            Base64.encodeToString(c.doFinal(cfg.toString().getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);
        if(!p.edit().putString("speech."+kind,item).commit())throw new IOException();
    }
    static void settings(Home h,String arg){
        new Thread(()->{
            JSONObject reply=new JSONObject();
            try{
                JSONObject req=new JSONObject(arg);
                String kind=req.getString("kind"),op=req.getString("op");
                reply.put("type","speech.result").put("request",req.getString("request"));
                if(!kind.equals("asr")&&!kind.equals("tts"))throw new IOException();
                JSONObject result=new JSONObject();
                if(op.equals("remove")){
                    if(!h.prefs.edit().remove("speech."+kind).commit())throw new IOException();
                }else{
                    JSONObject prior=read(h.prefs,kind);
                    if(op.equals("read")){
                        if(prior!=null)result=prior;
                    }else{
                        if(!op.equals("test")&&!op.equals("apply"))throw new IOException();
                        String base=req.getString("baseUrl").trim().replaceFirst("/+$","")
                            .replaceFirst(kind.equals("asr")?"/audio/transcriptions$":"/audio/speech$","");
                        URI u=new URI(base);
                        if(!"https".equals(u.getScheme())||u.getHost()==null||u.getUserInfo()!=null||
                           u.getQuery()!=null||u.getFragment()!=null||base.length()>480)throw new IOException();
                        String secret=req.optString("secret"), model=req.getString("model"), voice=req.optString("voice","");
                        if(secret.isEmpty()&&prior!=null&&base.equals(prior.getString("baseUrl")))secret=prior.getString("secret");
                        if(!model.matches("[!-~]{1,160}")||!secret.matches("[!-~]{1,512}")||
                           kind.equals("tts")&&!voice.matches("[!-~]{1,160}"))throw new IOException();
                        result.put("baseUrl",base).put("secret",secret).put("model",model).put("voice",voice);
                        long start=android.os.SystemClock.elapsedRealtime();
                        if(kind.equals("asr"))transcribe(result,new float[16000],16000);
                        else speak(result,"你好");
                        if(op.equals("apply"))save(h.prefs,kind,result);
                        else result=new JSONObject().put("ms",android.os.SystemClock.elapsedRealtime()-start);
                    }
                }
                if(op.equals("apply"))h.local.trim(true);
                result.remove("secret");
                reply.put("data",result).put("ok",true);
            }catch(Exception e){try{reply.put("ok",false);}catch(Exception ignored){}}
            h.event(reply.toString());
        },"speech-settings").start();
    }
    static byte[] post(JSONObject cfg,String path,String type,byte[] bytes,int[] pcmRate)throws Exception{
        HttpsURLConnection conn=(HttpsURLConnection)new URI(cfg.getString("baseUrl")+path).toURL().openConnection();
        try{
            conn.setConnectTimeout(4000);conn.setReadTimeout(15000);conn.setInstanceFollowRedirects(false);
            conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setFixedLengthStreamingMode(bytes.length);
            conn.setRequestProperty("Authorization","Bearer "+cfg.getString("secret"));
            conn.setRequestProperty("Content-Type",type);
            try(OutputStream out=conn.getOutputStream()){out.write(bytes);}
            if(conn.getResponseCode()!=200)throw new IOException();
            if(pcmRate!=null){
                String mime=conn.getContentType().toLowerCase(java.util.Locale.ROOT).replace(" ","");
                if(!mime.matches("(audio/pcm|audio/raw|application/octet-stream)(;.*)?"))throw new IOException();
                for(String field:mime.split(";")){
                    if(field.startsWith("rate=")||field.startsWith("sample_rate=")){
                        String rate=field.substring(field.indexOf('=')+1);
                        if(!rate.matches("8000|16000|22050|24000|32000|44100|48000"))throw new IOException();
                        pcmRate[0]=Integer.parseInt(rate);
                    }
                    if(field.startsWith("channels=")&&!field.equals("channels=1"))throw new IOException();
                }
            }
            try(InputStream in=conn.getInputStream()){
                ByteArrayOutputStream data=new ByteArrayOutputStream();
                byte[] block=new byte[8192];int n;
                while((n=in.read(block))!=-1){
                    if(data.size()+n>(pcmRate!=null?240*pcmRate[0]:262144))throw new IOException();
                    data.write(block,0,n);
                }
                return data.toByteArray();
            }
        }finally{conn.disconnect();}
    }
    static String transcribe(JSONObject cfg,float[] x,int n)throws Exception{
        String boundary="voice-"+UUID.randomUUID();
        ByteBuffer wav=ByteBuffer.allocate(44+2*n).order(ByteOrder.LITTLE_ENDIAN);
        wav.putInt(0x46464952).putInt(36+2*n).putInt(0x45564157).putInt(0x20746d66).putInt(16)
           .putShort((short)1).putShort((short)1).putInt(16000).putInt(32000).putShort((short)2)
           .putShort((short)16).putInt(0x61746164).putInt(2*n);
        for(int i=0;i<n;i++)wav.putShort((short)(Math.max(-1,Math.min(1,x[i]))*32767));
        ByteArrayOutputStream body=new ByteArrayOutputStream();
        String header="--"+boundary+"\r\nContent-Disposition: form-data; name=\"";
        body.write((header+"model\"\r\n\r\n"+cfg.getString("model")+"\r\n"+header+"response_format\"\r\n\r\njson\r\n"+
            header+"file\"; filename=\"voice.wav\"\r\nContent-Type: audio/wav\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        body.write(wav.array());body.write(("\r\n--"+boundary+"--\r\n").getBytes(StandardCharsets.UTF_8));
        byte[] reply=post(cfg,"/audio/transcriptions","multipart/form-data; boundary="+boundary,body.toByteArray(),null);
        Object text=new JSONObject(new String(reply,StandardCharsets.UTF_8)).get("text");
        if(!(text instanceof String)||((String)text).length()>16000)throw new IOException();
        return ((String)text).trim();
    }
    static final class Audio {
        final float[] samples;
        final int rate;
        Audio(float[] samples,int rate){this.samples=samples;this.rate=rate;}
    }
    static Audio speak(JSONObject cfg,String part)throws Exception{
        JSONObject body=new JSONObject().put("model",cfg.getString("model")).put("voice",cfg.getString("voice"))
            .put("input",part).put("response_format","pcm");
        int[] rate={24000};
        byte[] data=post(cfg,"/audio/speech","application/json",body.toString().getBytes(StandardCharsets.UTF_8),rate);
        if(data.length<2||data.length%2!=0||new String(data,0,Math.min(4,data.length),StandardCharsets.US_ASCII)
            .matches("RIFF|ID3.|OggS|fLaC"))throw new IOException();
        ShortBuffer buf=ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer();
        float[] out=new float[buf.remaining()];
        for(int i=0;i<out.length;i++)out[i]=buf.get()/32768f;
        return new Audio(out,rate[0]);
    }
}
