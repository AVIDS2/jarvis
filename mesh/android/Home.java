package io.avids.jarvis;

import android.app.Activity;
import android.content.*;
import android.content.pm.PackageManager;
import android.hardware.Camera;
import android.media.*;
import android.media.audiofx.AcousticEchoCanceler;
import android.os.*;
import android.view.*;
import android.webkit.*;
import android.util.Base64;
import android.widget.*;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.io.*;
import org.json.*;
import java.util.concurrent.atomic.AtomicBoolean;

@SuppressWarnings("deprecation")
public class Home extends Activity {
    final Inputs inputs=new Inputs(this);
    @Override protected void onNewIntent(Intent i){super.onNewIntent(i);inputs.shared(i);}
    final Drive drive=new Drive(this);
    protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==85&&result==RESULT_OK)inputs.contact(data);
        if(request==Drive.PICK)drive.picked(result,data);
    }
    final LocalSpeech local=new LocalSpeech(this);
    FrameLayout root; WebView web;
    SharedPreferences prefs;
    Camera camera; SurfaceView preview;
    AtomicBoolean scan=new AtomicBoolean();
    volatile boolean recording;
    Thread recorder;
    protected void onCreate(Bundle b){
        super.onCreate(b);
        prefs=getSharedPreferences("mobile",MODE_PRIVATE);
        root=new FrameLayout(this);web=new WebView(this);
        web.setBackgroundColor(0xff0a1017);
        root.addView(web);setContentView(root);
        getWindow().setStatusBarColor(0xff0a1017);getWindow().setNavigationBarColor(0xff0a1017);
        WebSettings opts=web.getSettings();
        opts.setJavaScriptEnabled(true);opts.setAllowFileAccess(false);opts.setAllowContentAccess(false);
        opts.setBlockNetworkLoads(true);opts.setDomStorageEnabled(true);
        web.setWebViewClient(new WebViewClient(){
            public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest request){
                android.net.Uri uri=request.getUrl();
                String path=uri.getPath();
                if(!"https".equals(uri.getScheme())||!"appassets.androidplatform.net".equals(uri.getHost())||
                    path==null||path.contains("..")||!path.matches("/[A-Za-z0-9_./-]+"))
                    return new WebResourceResponse("text/plain","UTF-8",null);
                String mime=path.endsWith(".js")?"application/javascript":path.endsWith(".css")?"text/css":
                    path.endsWith(".woff2")?"font/woff2":path.endsWith(".svg")?"image/svg+xml":"text/html";
                try{
                    WebResourceResponse response=new WebResourceResponse(mime,"UTF-8",getAssets().open(path.substring(1)));
                    java.util.Map<String,String> headers=new java.util.HashMap<>();
                    headers.put("Content-Security-Policy","default-src 'self'; connect-src 'none'; frame-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'");
                    response.setResponseHeaders(headers);return response;
                }catch(IOException ex){return new WebResourceResponse("text/plain","UTF-8",null);}
            }
            public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req){return true;}

        });
        web.addJavascriptInterface(new Actions(),"device");
        web.loadUrl("https://appassets.androidplatform.net/index.html");
    }
    void refresh(){
        inputs.shared(getIntent());
        if(prefs.contains("host")){
            event("{\"type\":\"connecting\",\"voice\":"+prefs.getBoolean("voice",false)+"}");
            if(!prefs.getBoolean("paused",false)){
                if(Link.live!=null && Link.live.available()){
                    Link.live.render();
                    Link.live.offer("{\"type\":\"poll\",\"visible\":true}");
                }else start();
            }
            else event("{\"type\":\"paused\"}");
        }else event("{\"type\":\"revoked\"}");
    }
    void start(){
        prefs.edit().remove("paused").apply();
        startForegroundService(new Intent(this,Link.class));
    }
    private final Handler background=new Handler(Looper.getMainLooper());
    private final Runnable trimSpeech=()->local.trim(false);
    protected void onResume(){
        super.onResume();background.removeCallbacks(trimSpeech);
        Link.screen=this;Link.visible=true;
    }
    @Override protected void onStop(){
        background.removeCallbacks(trimSpeech);
        background.postDelayed(trimSpeech,30000);
        super.onStop();
    }
    @Override public void onTrimMemory(int level){
        super.onTrimMemory(level);
        if(level>=TRIM_MEMORY_UI_HIDDEN&&!Link.visible)local.trim(false);
    }
    protected void onPause(){
        local.stop();stopMic();closeCamera();Link.visible=false;
        if(Link.live!=null)Link.live.apps.armed=null;
        if(Link.live!=null){Link.live.silence();Link.live.offer("{\"type\":\"end\"}");}
        super.onPause();
    }
    protected void onDestroy(){background.removeCallbacks(trimSpeech);local.close();if(Link.screen==this)Link.screen=null;web.destroy();super.onDestroy();}
    public void onBackPressed(){if(preview!=null)closeCamera();else super.onBackPressed();}
    void piFrame(String data){
        runOnUiThread(()->{
            if(isDestroyed())return;
            web.evaluateJavascript("(async p=>{let result;try{result=await qiloStep(p.frame)}catch{result={type:'failed'}}"+
                "window.device.action('send',JSON.stringify({type:'pi',ticket:p.ticket,result}))})(JSON.parse("+JSONObject.quote(data)+"))",null);
        });
    }
    void event(String data){
        runOnUiThread(()->{
            if(isDestroyed())return;
            if(data.startsWith("{\"type\":\"offline\"")||data.startsWith("{\"type\":\"revoked\"")){local.stop();stopMic();}
            web.evaluateJavascript("window.receive&&receive(JSON.parse("+JSONObject.quote(data)+"))",null);
        });
    }
    void info(String s){event("{\"type\":\"error\",\"text\":"+JSONObject.quote(s)+"}");}
    void pair(String code){
        if(prefs.contains("token"))return;
        String[] parts=code.trim().split("\\|");
        if(parts.length!=4||!parts[0].matches("J[45]")||!parts[1].matches("[0-9.]{7,15}")||
            !parts[2].matches("[0-9a-f]{64}")||!parts[3].matches("[A-Za-z0-9_-]{43}")){
            info("请使用电脑设备中心生成的配对二维码");return;
        }
        prefs.edit().clear().putString("host",parts[1]).putString("pin",parts[2]).putString("code",parts[3]).commit();
        if(Link.live!=null)Link.live.disconnect();
        refresh();
        if(Build.VERSION.SDK_INT>=33&&checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},3);
    }
    void closeCamera(){
        if(camera!=null){camera.setPreviewCallback(null);camera.stopPreview();camera.release();camera=null;}
        if(preview!=null){root.removeView(preview);preview=null;}
    }
    void scanCamera(){
        if(checkSelfPermission("android.permission.CAMERA")!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{"android.permission.CAMERA"},1);return;
        }
        if(preview!=null)return;
        preview=new SurfaceView(this);
        preview.getHolder().addCallback(new SurfaceHolder.Callback(){
            public void surfaceCreated(SurfaceHolder s){
                try{
                    camera=Camera.open();camera.setDisplayOrientation(90);
                    Camera.Parameters params=camera.getParameters();
                    if(params.getSupportedFocusModes().contains("continuous-picture")){
                        params.setFocusMode("continuous-picture");camera.setParameters(params);
                    }
                    Camera.Size sz=camera.getParameters().getPreviewSize();
                    camera.setPreviewDisplay(s);
                    camera.setPreviewCallback((bytes,c)->{
                        if(!scan.compareAndSet(false,true))return;
                        new Thread(()->{
                            try{
                                PlanarYUVLuminanceSource src=new PlanarYUVLuminanceSource(bytes,sz.width,sz.height,0,0,sz.width,sz.height,false);
                                String text=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(src))).getText();
                                runOnUiThread(()->{if(c==camera){closeCamera();pair(text);}});
                            }catch(Exception ignored){}finally{scan.set(false);}
                        }).start();
                    });
                    camera.startPreview();
                }catch(Exception e){closeCamera();info("相机不可用，使用手动配对");}
            }
            public void surfaceChanged(SurfaceHolder h,int a,int b,int c){}
            public void surfaceDestroyed(SurfaceHolder h){}
        });
        root.addView(preview);
    }
    public void onRequestPermissionsResult(int id,String[] p,int[] g){
        if(g.length==0||g[0]!=PackageManager.PERMISSION_GRANTED){
            if(id==1)info("无法使用相机，请改用连接串配对");
            else if(id==2)info("语音对话需要麦克风权限");
            else if(id!=3)info("未获得所需权限");
            return;
        }
        if(id==83)inputs.calendar();
        if(id==84)inputs.place();
        if(id==1)scanCamera();
        if(id==2)info("麦克风已获授权，请再次点击开始");
    }
    void stopMic(){
        if(!recording)return;
        recording=false;
        if(Link.live!=null){Link.live.silence();Link.live.offer("{\"type\":\"end\"}");}
        event("{\"type\":\"mic\",\"active\":false}");
    }
    void mic(){
        if(recording){stopMic();return;}
        if(!Link.visible||Link.live==null||!prefs.getBoolean("voice",false))return;
        if(!Link.live.remoteVoice()&&!prefs.contains("backup"))return;
        if(checkSelfPermission("android.permission.RECORD_AUDIO")!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{"android.permission.RECORD_AUDIO"},2);return;
        }
        if(local.listening||prefs.contains("backup")&&(!prefs.getBoolean("pcSpeech",false)||!Link.live.remoteVoice())){local.listen();return;}
        if(recorder!=null&&recorder.isAlive())return;
        recording=true;
        Link.live.offer("{\"type\":\"start\"}");
        recorder=new Thread(()->{
            AudioRecord a=null;AcousticEchoCanceler aec=null;
            try{
                a=new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION,16000,16,2,
                    Math.max(8192,AudioRecord.getMinBufferSize(16000,16,2)*2));
                if(AcousticEchoCanceler.isAvailable()){aec=AcousticEchoCanceler.create(a.getAudioSessionId());if(aec!=null)aec.setEnabled(true);}
                a.startRecording();event("{\"type\":\"mic\",\"active\":true}");
                byte[] data=new byte[2048];
                while(recording&&Link.visible&&Link.live!=null){
                    int n=a.read(data,0,data.length);if(n<=0)break;
                    if(recording&&Link.live!=null)Link.live.offer("{\"type\":\"pcm\",\"data\":\""+Base64.encodeToString(data,0,n,Base64.NO_WRAP)+"\"}");
                }
            }catch(Exception e){info("未能打开麦克风");}
            finally{if(aec!=null)aec.release();if(a!=null)a.release();runOnUiThread(()->stopMic());}
        });recorder.start();
    }
    final class Actions {
        @JavascriptInterface public void action(String key,String arg){
            runOnUiThread(()->{
                Link l=Link.live;
                switch(key){
                    case "volume":if(l!=null)l.volume(Float.parseFloat(arg));break;
                    case "reviewApp":if(l!=null)l.apps.review(Home.this,arg);break;
                    case "inputs":inputs.act(arg);break;
                    case "drive":drive.start(arg);break;
                    case "ptt":
                        if(arg.equals("warm")){if(prefs.getBoolean("voice",false))local.warmHold();break;}
                        if(!arg.equals("start")){local.releaseHold(arg.equals("cancel"));break;}
                        if(!prefs.getBoolean("voice",false)||l==null||!l.cloudReady()){info("按住说话需要随身对话授权");break;}
                        if(checkSelfPermission("android.permission.RECORD_AUDIO")!=PackageManager.PERMISSION_GRANTED){
                            requestPermissions(new String[]{"android.permission.RECORD_AUDIO"},2);break;
                        }
                        stopMic();local.startHold();break;
                    case "copyResult":
                        if(arg!=null&&arg.length()<=4096)getSystemService(ClipboardManager.class)
                            .setPrimaryClip(ClipData.newPlainText("任务结果",arg));
                        break;
                    case "ready":refresh();break;
                    case "scan":scanCamera();break;
                    case "pair":pair(arg);break;
                    case "mic":mic();break;
                    case "speechApi": SpeechApi.settings(Home.this,arg);break;
                    case "pcSpeech":local.stop();stopMic();prefs.edit().putBoolean("pcSpeech","on".equals(arg)).apply();if(l!=null)l.render();break;
                    case "pause":local.stop();stopMic();prefs.edit().putBoolean("paused",true).commit();
                        stopService(new Intent(Home.this,Link.class));event("{\"type\":\"paused\"}");break;
                    case "retry":start();if(l!=null)l.disconnect();break;
                    case "reset":local.stop();stopMic();prefs.edit().clear().commit();stopService(new Intent(Home.this,Link.class));event("{\"type\":\"revoked\"}");break;
                    case "send":
                        if(l!=null){
                            if(arg.contains("\"type\":\"interrupt\""))l.silence();
                            l.route(arg);
                        }
                        break;
                }
            });
        }
    }
}
