package io.avids.jarvis;
import android.content.Intent;
import android.os.*;
import android.speech.*;
import android.speech.tts.*;
import java.util.*;
import org.json.*;

final class LocalSpeech implements RecognitionListener {
    final Home home;
    SpeechRecognizer asr;
    TextToSpeech tts;
    boolean ready,listening;
    LocalSpeech(Home h){home=h;}
    void listen(){
        if(listening){stop();return;}
        if(Build.VERSION.SDK_INT<31 || !SpeechRecognizer.isOnDeviceRecognitionAvailable(home)){
            home.info("本机没有离线识别服务，请安装中文语音包或使用文字对话");return;
        }
        stop();
        try{
            asr=SpeechRecognizer.createOnDeviceSpeechRecognizer(home);
            asr.setRecognitionListener(this);
            Intent intent=new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE,"zh-CN")
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE,true);
            listening=true;
            home.event("{\"type\":\"mic\",\"active\":true}");
            asr.startListening(intent);
            if(tts==null)tts=new TextToSpeech(home,status->{
                if(status!=TextToSpeech.SUCCESS||tts==null||tts.getVoices()==null)return;
                for(Voice v:tts.getVoices()){
                    if("zh".equals(v.getLocale().getLanguage())&&!v.isNetworkConnectionRequired()
                        &&(v.getFeatures()==null||!v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED))){
                        ready=tts.setVoice(v)==TextToSpeech.SUCCESS;break;
                    }
                }
            });
        }catch(RuntimeException e){onError(0);}
    }
    void speak(String text,float gain){
        if(!Link.visible||!ready||tts==null)return;
        Bundle params=new Bundle();params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME,gain);
        tts.speak(text,TextToSpeech.QUEUE_FLUSH,params,"reply");
    }
    void stop(){
        if(listening)home.event("{\"type\":\"mic\",\"active\":false}");
        listening=false;
        if(asr!=null){asr.destroy();asr=null;}
        if(tts!=null)tts.stop();
    }
    void close(){stop();if(tts!=null){tts.shutdown();tts=null;}}
    public void onResults(Bundle b){
        if(!listening||!Link.visible)return;
        stop();
        ArrayList<String> list=b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        if(list==null||list.isEmpty()||Link.live==null)return;
        String text=JSONObject.quote(list.get(0));
        home.event("{\"type\":\"asr.completed\",\"text\":"+text+"}");
        Link.live.cloudSend("{\"type\":\"text\",\"text\":"+text+"}",true);
    }
    public void onError(int e){if(listening){stop();home.info("未能完成离线识别，请检查中文语音包或使用文字对话");}}
    public void onReadyForSpeech(Bundle b){} public void onBeginningOfSpeech(){}
    public void onRmsChanged(float f){} public void onBufferReceived(byte[] b){}
    public void onEndOfSpeech(){} public void onPartialResults(Bundle b){} public void onEvent(int i,Bundle b){}
}
