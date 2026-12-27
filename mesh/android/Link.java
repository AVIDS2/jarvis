package io.avids.jarvis;

import android.app.*;
import android.content.*;
import android.media.*;
import android.os.*;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;
import java.security.*;
import java.security.cert.X509Certificate;
import javax.net.ssl.*;
import org.json.*;

public class Link extends Service {
    static volatile Link live;
    static volatile Home screen;
    static volatile boolean visible;
    static final String CHANNEL="jarvis_link";
    private SharedPreferences prefs;
    private final BlockingQueue<String> queue=new ArrayBlockingQueue<>(64);
    private volatile boolean running=true;
    private volatile Socket socket;
    private Thread worker;
    private final ThreadPoolExecutor sound=new ThreadPoolExecutor(1,1,0,TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(128),new ThreadPoolExecutor.DiscardPolicy());
    private volatile AudioTrack track;
    private volatile long generation;
    private volatile float gain=1f;
    void volume(float value){gain=Math.min(1f,Math.max(0f,value));if(track!=null)track.setVolume(gain);}
    private int lastRate;
    private String lastAlert="";
    private ScheduledExecutorService timer=Executors.newSingleThreadScheduledExecutor();
    private ScheduledFuture<?> done;
    private volatile boolean playing;
    boolean connected(){return socket!=null && !socket.isClosed() && prefs.contains("token");}
    public IBinder onBind(Intent i){return null;}
    private Notification note(String title,String body,boolean active){
        PendingIntent p=PendingIntent.getActivity(this,0,new Intent(this,Home.class)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this,active?CHANNEL:"jarvis_alerts").setSmallIcon(getApplicationInfo().icon)
            .setContentTitle(title).setContentText(body).setContentIntent(p).setOngoing(active)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setAutoCancel(!active).build();
    }
    public void onCreate(){
        super.onCreate();
        prefs=getSharedPreferences("mobile",MODE_PRIVATE);
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL,"设备连接",NotificationManager.IMPORTANCE_LOW));
        nm.createNotificationChannel(new NotificationChannel("jarvis_alerts","跨端提醒",NotificationManager.IMPORTANCE_DEFAULT));
        startForeground(4,note("Jarvis","跨端连接已开启 · 点击返回",true));
        live=this;
    }
    public int onStartCommand(Intent i,int flags,int startId){
        if(worker==null){
            worker=new Thread(this::loop,"mobile-link");worker.start();
        }
        return START_NOT_STICKY;
    }
    public void onDestroy(){
        running=false;live=null;disconnect();silence();
        if(worker!=null)worker.interrupt();
        sound.shutdownNow();timer.shutdownNow();
        AudioTrack a=track;if(a!=null)a.release();
        super.onDestroy();
    }
    void disconnect(){try{if(socket!=null)socket.close();}catch(Exception ignored){}}
    void offer(String m){if(socket!=null && !queue.offer(m))disconnect();}
    private void display(String s){Home a=screen;if(a!=null)a.event(s);}
    static String hex(byte[] bytes){
        StringBuilder b=new StringBuilder();
        for(byte x:bytes)b.append(String.format(Locale.US,"%02x",x&255));
        return b.toString();
    }
    private SSLSocket dial(String host,final String pin) throws Exception {
        SSLContext ssl=SSLContext.getInstance("TLS");
        ssl.init(null,new TrustManager[]{new X509TrustManager(){
            public void checkClientTrusted(X509Certificate[] c,String auth) throws java.security.cert.CertificateException {throw new java.security.cert.CertificateException();}
            public void checkServerTrusted(X509Certificate[] c,String auth) throws java.security.cert.CertificateException {
                if(c==null||c.length!=1)throw new java.security.cert.CertificateException();
                c[0].checkValidity();
                try{
                    if(!hex(MessageDigest.getInstance("SHA-256").digest(c[0].getEncoded())).equals(pin))
                        throw new java.security.cert.CertificateException("Wrong peer");
                }catch(NoSuchAlgorithmException e){throw new java.security.cert.CertificateException(e);}
            }
            public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
        }},null);
        SSLSocket s=(SSLSocket)ssl.getSocketFactory().createSocket();
        try{
            s.connect(new InetSocketAddress(host,28443),8500);s.setTcpNoDelay(true);s.setSoTimeout(19000);
            s.startHandshake();return s;
        }catch(Exception e){s.close();throw e;}
    }
    void loop(){
        int delay=1;
        while(running){
            String address=prefs.getString("host","");
            if(address.isEmpty()){stopSelf();return;}
            String pin=prefs.getString("pin","");
            try(SSLSocket s=dial(address,pin)){
                if(!running||!pin.equals(prefs.getString("pin","")))continue;
                BufferedReader r=new BufferedReader(new InputStreamReader(s.getInputStream(),"UTF-8"));
                PrintWriter w=new PrintWriter(new OutputStreamWriter(s.getOutputStream(),"UTF-8"),true);
                String id=prefs.contains("token")?"token":"code";
                w.println(new JSONObject().put(id,prefs.getString(id,"")).toString());
                queue.clear();socket=s;
                Thread tx=new Thread(()->{
                    long next=0;
                    try{
                        while(running&&!s.isClosed()){
                            long now=SystemClock.elapsedRealtime();
                            if(now>=next){w.println("{\"type\":\"poll\",\"visible\":"+visible+"}");next=now+3700;}
                            String m=queue.poll(300,TimeUnit.MILLISECONDS);
                            if(m!=null)w.println(m);
                            if(w.checkError())break;
                        }
                    }catch(InterruptedException ignored){}finally{try{s.close();}catch(Exception ignored){}}
                });
                tx.start();
                try{
                    String line;
                    while(running&&(line=r.readLine())!=null){
                        JSONObject e=new JSONObject(line);
                        String t=e.optString("type");
                        if("revoked".equals(t)){
                            prefs.edit().clear().commit();display(line);stopSelf();return;
                        }
                        if("paired".equals(t)){
                            delay=1;prefs.edit().putString("token",e.getString("token")).remove("code")
                                    .putBoolean("voice",e.optBoolean("voice")).commit();
                            e.remove("token");display(e.toString());continue;
                        }
                        if("state".equals(t))alerts(e);
                        if("error".equals(t)&&screen!=null){
                            Home h=screen;
                            if(h!=null)h.runOnUiThread(()->h.stopMic());
                        }
                        if("assistant.audio.chunk".equals(t)){
                            if(visible&&!playing)display("{\"type\":\"audio\"}");
                            if(visible)audio(e.getString("data"),e.optInt("sample_rate",24000));
                            continue;
                        }
                        if("assistant.interrupted".equals(t)||e.optBoolean("interrupted")||e.optBoolean("auto_interrupt"))silence();
                        display(line);
                    }
                }finally{tx.interrupt();tx.join(500);}
            }catch(Exception e){android.util.Log.w("JarvisLink",e.getClass().getSimpleName());}
            finally{socket=null;silence();}
            if(!running)return;
            display("{\"type\":\"offline\"}");
            try{Thread.sleep(delay*1000L);}catch(InterruptedException ignored){}
            delay=Math.min(16,delay*2);
        }
    }
    void alerts(JSONObject s) throws JSONException {
        JSONObject env=s.getJSONObject("environment");JSONArray a=s.getJSONArray("alerts");
        if(a.length()==0||env.optBoolean("quiet")||(!env.optBoolean("prompt")&&!"inbox".equals(env.optString("destination"))))return;
        JSONObject first=a.getJSONObject(0);
        if(lastAlert.equals(first.optString("id")))return;
        lastAlert=first.optString("id");
        getSystemService(NotificationManager.class).notify(5,note("Jarvis · 新提醒","打开应用查看跨端提醒",false));
    }
    synchronized void silence(){
        generation++;sound.getQueue().clear();
        if(done!=null)done.cancel(false);
        if(track!=null)try{track.pause();track.flush();}catch(Exception ignored){}
        if(playing)offer("{\"type\":\"play\",\"active\":false}");
        playing=false;
    }
    void audio(String b64,int rate){
        long gen=generation;
        sound.execute(()->{
            try{
                byte[] bytes=Base64.decode(b64,Base64.DEFAULT);
                synchronized(this){
                    if(gen!=generation||!running||!visible)return;
                    if(track==null||lastRate!=rate){
                        if(track!=null)track.release();
                        int size=Math.max(rate/3,AudioTrack.getMinBufferSize(rate,4,2));
                        track=new AudioTrack(AudioManager.STREAM_MUSIC,rate,AudioFormat.CHANNEL_OUT_MONO,
                            AudioFormat.ENCODING_PCM_16BIT,size,AudioTrack.MODE_STREAM);lastRate=rate;
                    }
                    if(!playing){track.setVolume(gain);track.play();offer("{\"type\":\"play\",\"active\":true}");playing=true;}
                    if(done!=null)done.cancel(false);
                }
                track.write(bytes,0,bytes.length);
                synchronized(this){
                    if(gen==generation)done=timer.schedule(()->{
                        synchronized(Link.this){if(gen==generation){playing=false;offer("{\"type\":\"play\",\"active\":false}");}}
                    },350,TimeUnit.MILLISECONDS);
                }
            }catch(Exception ignored){silence();}
        });
    }
}
