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
    volatile float gain=1f;
    void volume(float value){gain=Math.min(1f,Math.max(0f,value));if(track!=null)track.setVolume(gain);Home h=screen;if(h!=null)h.local.volume(gain);}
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
        startForeground(4,note("栖络 Qilo","跨端连接已开启 · 点击返回",true));
        live=this;
    }
    public int onStartCommand(Intent i,int flags,int startId){
        if(!prefs.contains("host")||prefs.getBoolean("paused",false)){stopSelf();return START_NOT_STICKY;}
        if(worker==null){
            worker=new Thread(this::loop,"mobile-link");worker.start();
        }
        startCloud();
        return START_STICKY;
    }
    public void onDestroy(){
        running=false;live=null;disconnect();silence();
        if(worker!=null)worker.interrupt();
        if(secondary!=null)secondary.interrupt();
        sound.shutdownNow();timer.shutdownNow();
        AudioTrack a=track;if(a!=null)a.release();
        super.onDestroy();
    }
    void disconnect(){try{if(socket!=null)socket.close();if(standby!=null)standby.close();}catch(Exception ignored){}}
    void offer(String m){if(socket!=null && !queue.offer(m))disconnect();}
    private void display(String s){Home a=screen;if(a!=null)a.event(s);}
    static String hex(byte[] bytes){
        StringBuilder b=new StringBuilder();
        for(byte x:bytes)b.append(String.format(Locale.US,"%02x",x&255));
        return b.toString();
    }
    SSLSocket dial(String host,final String pin,int port) throws Exception {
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
            s.connect(new InetSocketAddress(host,port),8500);s.setTcpNoDelay(true);s.setSoTimeout(19000);
            s.startHandshake();return s;
        }catch(Exception e){s.close();throw e;}
    }
    private volatile JSONObject pc,cloud;
    private volatile Socket standby;

    private volatile Thread secondary;
    private final BlockingQueue<String> outbox=new ArrayBlockingQueue<>(32);
    final AppAction apps=new AppAction(this);
    boolean cloudReady(){return cloud!=null;}
    boolean observe(String message){
        JSONObject state=cloud;
        if(state==null||!state.optBoolean("shared")||outbox.remainingCapacity()<6)return false;
        JSONObject kernel=state.optJSONObject("kernel");
        JSONArray plugins=kernel==null?null:kernel.optJSONArray("plugins");
        if(plugins==null)return false;
        for(int i=0;i<plugins.length();i++){
            JSONObject p=plugins.optJSONObject(i);
            if(p!=null&&"proactive".equals(p.optString("key"))&&p.optBoolean("enabled"))return outbox.offer(message);
        }
        return false;
    }
    boolean available(){return cloud!=null||connected();}
    boolean remoteVoice(){return !prefs.contains("backup")||(pc!=null&&pc.optBoolean("desktopVoice"));}
    synchronized void startCloud(){
        if(secondary!=null||!prefs.contains("backup")||!running)return;
        secondary=new Thread(this::standbyLoop,"mobile-continuity");
        secondary.start();
    }
    void route(String raw){
        try{
            String type=new JSONObject(raw).getString("type");
            if("text".equals(type)){
                JSONObject message=new JSONObject(raw);
                if(!message.has("turn"))raw=message.put("turn",java.util.UUID.randomUUID().toString()).toString();
            }
            if("kernel".equals(type)){
                JSONObject request=new JSONObject(raw);
                if("toggle".equals(request.optString("op"))&&"phone".equals(request.optString("kind")))
                    prefs.edit().putBoolean("telemetry",request.getBoolean("enabled")).apply();
            }
            if("interrupt".equals(type)){

                silence();
                Home h=screen;if(h==null||!h.local.cancel()){
                    if(cloud!=null)cloudSend(raw);
                }
                offer(raw);return;
            }
            if("logout".equals(type)&&prefs.contains("backup")){
                if(pc!=null)offer(raw);
                else if(cloud!=null)cloudSend(raw);
                else display("{\"type\":\"error\",\"text\":\"随身服务未连接，请稍后解除配对\"}");
                return;
            }
            if(prefs.contains("backup")&&!"sample".equals(type)){
                cloudSend(raw);return;
            }
            offer(raw);
        }catch(JSONException ignored){}
    }
    void cloudSend(String raw){
        if(cloud==null||!outbox.offer(raw)){
            display("{\"type\":\"error\",\"linkError\":true,\"text\":\"随身服务正在重连，请稍后再试\"}");return;
        }

    }
    synchronized void render(){
        if(!running||!prefs.contains("token"))return;
        JSONObject primary=pc,backup=cloud;
        if(primary==null&&backup==null){display("{\"type\":\"offline\"}");return;}
        try{
            JSONObject s=primary==null?new JSONObject("{\"type\":\"state\",\"environment\":{},\"tasks\":[],\"notes\":[],\"alerts\":[],\"devices\":[]}"):new JSONObject(primary.toString());
            if(prefs.contains("backup")){
                JSONObject env=s.getJSONObject("environment");
                s.put("pcSpeech",prefs.getBoolean("pcSpeech",false)&&remoteVoice());
                s.put("portable",true).put("cloud",backup!=null).put("desktop",primary!=null);
                env.put("shared",backup!=null&&backup.optBoolean("shared"));
                JSONArray devices=new JSONArray();
                devices.put(new JSONObject().put("name","Windows").put("online",primary!=null));
                devices.put(new JSONObject().put("name","随身服务").put("online",backup!=null));
                JSONObject center=backup!=null?backup.optJSONObject("kernel"):null;
                boolean edge=center!=null&&center.optBoolean("edge");
                boolean board=edge||s.optBoolean("board");
                JSONArray sites=center==null?null:center.optJSONArray("terminals");
                boolean registered=false;
                for(int i=0;sites!=null&&i<sites.length();i++) registered|="x3".equals(sites.optString(i));
                if(board||registered) devices.put(new JSONObject().put("name","开发板").put("online",board));
                devices.put(new JSONObject().put("name","Android").put("online",true));
                s.put("devices",devices);
                if(backup!=null){
                    s.put("kernel",backup.optJSONObject("kernel"));
                    s.put("notes",backup.getJSONArray("notes")).put("alerts",backup.getJSONArray("alerts"));
                    env.put("destination","inbox");
                    alerts(s);
                }
            }
            display(s.toString());
            display(new JSONObject().put("type","paired").put("voice",prefs.getBoolean("voice",false))
                .put("portable",prefs.contains("backup")).put("desktop",primary!=null).toString());
        }catch(JSONException ignored){}
    }
    void revoked(){
        Home active=screen;if(active!=null)active.local.stop();
        prefs.edit().clear().commit();
        display("{\"type\":\"revoked\"}");stopSelf();
    }
    void standbyLoop(){
        int delay=1;
        while(running&&prefs.contains("backup")){
            try(SSLSocket s=dial(prefs.getString("host",""),prefs.getString("backupPin",""),28445)){
                s.setSoTimeout(30000);
                BufferedReader r=new BufferedReader(new InputStreamReader(s.getInputStream(),"UTF-8"));
                PrintWriter w=new PrintWriter(new OutputStreamWriter(s.getOutputStream(),"UTF-8"),true);
                w.println(new JSONObject().put("token",prefs.getString("backup","")).put("node",true).toString());
                outbox.clear();standby=s;
                Thread tx=new Thread(()->{
                    long next=SystemClock.elapsedRealtime()+5000;
                    try{
                        while(running&&!s.isClosed()){
                            String line=outbox.poll(250,TimeUnit.MILLISECONDS);
                            if(line!=null)w.println(line);
                            long now=SystemClock.elapsedRealtime();
                            if(now>=next){w.println("{\"type\":\"device\"}");next=now+(visible?2500:12000);}
                            if(w.checkError())break;
                        }
                    }catch(InterruptedException ignored){}finally{try{s.close();}catch(Exception ignored){}}
                });
                tx.start();

                try{
                    String line;
                    while(running&&(line=r.readLine())!=null){
                        JSONObject e=new JSONObject(line);
                        switch(e.getString("type")){
                            case "revoked":revoked();return;
                            case "pi":
                                Home runtime=screen;
                                if(runtime!=null)runtime.piFrame(e.toString());
                                continue;
                            case "work":
                                if("app".equals(e.optString("kind"))&&"phone".equals(e.optString("site"))){
                                    apps.dispatch(e);continue;
                                }
                                if("phone".equals(e.optString("site"))&&Arrays.asList("health","phone").contains(e.optString("kind"))){
                                    JSONObject receipt=new JSONObject().put("ticket",e.getString("ticket"));
                                    boolean enabled=prefs.getBoolean("telemetry",false);
                                    String result="请在手机插件页启用设备信息";
                                    if(enabled){
                                        BatteryManager power=getSystemService(BatteryManager.class);
                                        int level=power.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);
                                        long space=new StatFs(getFilesDir().getPath()).getAvailableBytes();
                                        JSONObject metrics=new JSONObject().put("free_gb",Math.round(space/107374182.4)/10.0);
                                        if(level>=0&&level<=100)metrics.put("battery",level);
                                        receipt.put("metrics",metrics);
                                        result=String.format(Locale.CHINA,"电量 %s%s · 剩余空间 %.1f GiB",
                                            level>=0&&level<=100?level+"%":"未知",power.isCharging()?"（充电中）":"",space/1073741824.0);
                                    }
                                    receipt.put("ok",enabled).put("text",result);
                                    cloudSend(new JSONObject().put("type","device").put("receipt",receipt).toString());
                                }
                                continue;
                            case "cloud":cloud=e;delay=1;render();continue;
                            case "assistant.delta":case "assistant.completed":
                                Home current=screen;
                                if(current!=null&&visible)current.local.receive(e);
                                break;
                            case "error":
                                Home h=screen;if(h!=null)h.local.cancel(false);
                                break;
                        }
                        display(line);
                    }
                }finally{tx.interrupt();tx.join(500);}
            }catch(Exception ignored){}
            finally{
                boolean hadCloud=cloud!=null;
                standby=null;cloud=null;
                if(hadCloud&&running&&prefs.contains("backup")){
                    Home h=screen;if(h!=null)h.local.stop();
                    display("{\"type\":\"error\",\"linkError\":true,\"text\":\"随身连接已断开，正在重连\"}");render();
                }
            }
            if(!running)return;
            try{Thread.sleep(delay*1000L);}catch(InterruptedException ignored){}
            delay=Math.min(delay*2,16);
        }
    }

    void loop(){
        int delay=1;
        while(running){
            String address=prefs.getString("host","");
            if(address.isEmpty()){stopSelf();return;}
            String pin=prefs.getString("pin","");
            try(SSLSocket s=dial(address,pin,28443)){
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
                            revoked();return;
                        }
                        if("paired".equals(t)){
                            delay=1;
                            SharedPreferences.Editor edit=prefs.edit().putString("token",e.getString("token")).remove("code")
                                    .putBoolean("voice",e.optBoolean("voice"));
                            if(e.has("backup"))edit.putString("backup",e.getString("backup")).putString("backupPin",e.getString("backupPin"));
                            edit.commit();startCloud();render();continue;
                        }
                        if("state".equals(t)){pc=e;if(!e.has("desktopVoice"))alerts(e);render();continue;}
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
            finally{
                boolean lostVoice=pc!=null&&pc.optBoolean("desktopVoice");
                socket=null;pc=null;silence();
                Home active=screen;
                if(lostVoice&&active!=null)active.runOnUiThread(active::stopMic);
            }
            if(!running)return;
            if(prefs.contains("code")&&!prefs.contains("token")){
                display("{\"type\":\"pair.retry\"}");
            }else render();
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
        getSystemService(NotificationManager.class).notify(5,note("栖络 · 新提醒","打开应用查看跨端提醒",false));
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
