package io.avids.jarvis;
import android.media.*;
import android.media.audiofx.*;
import android.os.SystemClock;
import com.k2fsa.sherpa.onnx.*;
import org.json.JSONObject;
import java.util.concurrent.*;
import java.util.UUID;

final class LocalSpeech {
    private final Home home;
    volatile boolean listening;
    private final ExecutorService input=Executors.newSingleThreadExecutor();
    private final ExecutorService playback=Executors.newSingleThreadExecutor();
    private final ExecutorService output=Executors.newSingleThreadExecutor();
    private volatile int session,generation;
    private volatile boolean capturing;
    private volatile String pending="",reference="";
    private volatile long tail;
    private boolean firstChunk;
    private AudioTrack track;
    private volatile boolean held;
    private Vad detector;
    private OfflineTts tts;
    private OnlineRecognizer asr;
    private OfflineRecognizer finalAsr;
    private final StringBuilder buffer=new StringBuilder();
    LocalSpeech(Home h){home=h;}
    void listen(){
        if(listening){stop();return;}
        if(Link.live==null||!Link.live.cloudReady()){home.info("随身语音正在重连");return;}
        VoiceModels models=new VoiceModels(home);
        if(!models.installed()&&!models.bundled()){
            new android.app.AlertDialog.Builder(home).setTitle("启用手机实时语音")
                .setMessage("从 GitHub 下载最多约 172 MB 中文模型。录音和合成留在手机上，识别后的文字发送至随身服务推理。")
                .setPositiveButton("下载并开启",(d,w)->begin(models)).setNegativeButton("取消",null).show();
        }else begin(models);
    }
    private synchronized void begin(VoiceModels models){
        if(!Link.visible||listening)return;
        listening=true;
        int id=++session;
        String status=models.installed()?"加载本地模型":"安装语音包 · 首次准备需要一些时间";
        home.event("{\"type\":\"voice.preparing\",\"text\":"+JSONObject.quote(status)+"}");
        input.execute(()->capture(models,id));
    }
    private void capture(VoiceModels models,int id){
        AudioRecord mic=null;AcousticEchoCanceler aec=null;NoiseSuppressor ns=null;
        OnlineStream stream=null;
        try{
            models.install();
            if(id!=session)return;
            if(detector==null)detector=models.detector();
            detector.reset();
            if(asr==null)asr=models.recognizer();
            if(finalAsr==null)finalAsr=models.finalRecognizer();
            if(tts==null){
                tts=models.synthesizer();
                // Prime ONNX on the serial synthesis queue without scheduling playback.
                output.execute(()->{
                    try{tts.generate("音",0,1.06f);}catch(RuntimeException ignored){}
                });
            }
            if(id!=session)return;
            mic=new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION,16000,16,2,
                Math.max(32000,AudioRecord.getMinBufferSize(16000,16,2)*2));
            if(AcousticEchoCanceler.isAvailable()){aec=AcousticEchoCanceler.create(mic.getAudioSessionId());if(aec!=null)aec.setEnabled(true);}
            if(NoiseSuppressor.isAvailable()){ns=NoiseSuppressor.create(mic.getAudioSessionId());if(ns!=null)ns.setEnabled(true);}
            mic.startRecording();
            if(mic.getRecordingState()!=AudioRecord.RECORDSTATE_RECORDING)throw new IllegalStateException();
            synchronized(this){
                if(id!=session||!Link.visible)return;
                capturing=true;
                home.event("{\"type\":\"mic\",\"active\":true}");
            }
            short[] raw=new short[320];float[] pcm=new float[320];
            float[] utterance=new float[320000];int offset=0;
            stream=asr.createStream("");
            TurnGate gate=new TurnGate();String partial="";int count=0,afterSpeech=0;boolean speech=false;
            while(id==session&&Link.visible){
                if(mic.read(raw,0,raw.length)!=raw.length)throw new IllegalStateException();
                for(int i=0;i<pcm.length;i++)pcm[i]=raw[i]/32768f;
                // Keep 0.5 s of pre-roll. Long idle gaps must not slow down final recognition.
                if(!speech&&offset>=16000){
                    System.arraycopy(utterance,offset-8000,utterance,0,8000);
                    offset=8000;
                }
                System.arraycopy(pcm,0,utterance,offset,pcm.length);offset+=pcm.length;
                detector.acceptWaveform(pcm);
                while(!detector.empty())detector.pop();
                boolean detected=detector.isSpeechDetected();
                speech|=detected;
                afterSpeech=speech&&!detected?afterSpeech+1:0;
                boolean playing=held||SystemClock.elapsedRealtime()<tail;
                gate.feed(pcm,playing,playing&&correlated(pcm));
                if(playing&&detected&&gate.probableSpeech())hold(true);
                stream.acceptWaveform(pcm,16000);
                // Silero includes 160 ms of trailing silence.
                while(asr.isReady(stream))asr.decode(stream);
                boolean end=(gate.end()||afterSpeech>=3)&&gate.finish(afterSpeech,asr.getResult(stream).getText());
                if(!end&&++count%4!=0)continue;
                String text=asr.getResult(stream).getText().trim();
                if(end&&speech)text=VoiceModels.finalizeSpeech(finalAsr,utterance,offset,text);
                if(speech&&(gate.accept(text,reference,end)||end&&!partial.isEmpty()&&!text.isEmpty())){
                    deliver(id,text,end,!text.equals(partial));
                    partial=text;
                }else if(end&&!partial.isEmpty())home.event("{\"type\":\"asr.discard\"}");
                if(end){
                    offset=0;hold(false);speech=false;detector.reset();
                    stream.release();stream=asr.createStream("");gate=new TurnGate();partial="";
                }
            }
        }catch(Exception|LinkageError e){
            if(session==id){
                stop();home.info(models.installed()?"语音启动失败，请检查录音权限及音频设备":"语音包未安装，请检查网络和存储空间后重试");
            }
        }finally{
            if(stream!=null)stream.release();
            if(aec!=null)aec.release();if(ns!=null)ns.release();if(mic!=null)mic.release();
        }
    }
    synchronized void deliver(int id,String text,boolean end,boolean changed){
        Link l=Link.live;
        if(session!=id||!capturing||!listening||!Link.visible||l==null)return;
        if(!pending.isEmpty())cancel();
        if(end||changed)home.event("{\"type\":\"asr."+(end?"completed":"partial")+"\",\"text\":"+JSONObject.quote(text)+"}");
        if(end){
            firstChunk=true;pending=UUID.randomUUID().toString();
            l.cloudSend("{\"type\":\"text\",\"turn\":\""+pending+"\",\"text\":"+JSONObject.quote(text)+"}");
        }
    }
    synchronized void receive(JSONObject e){
        if(!listening||pending.isEmpty()||!pending.equals(e.optString("turn")))return;
        int g=generation;
        String type=e.optString("type");
        boolean last="assistant.completed".equals(type);
        if(!last&&!"assistant.delta".equals(type))return;
        buffer.append(e.optString("text"));
        int cut=0;
        for(int i=0;i<buffer.length();i++){
            char c=buffer.charAt(i);
            boolean launch=firstChunk&&i-cut>=7&&c>='一'&&c<='鿿';
            if(launch||"。！？；\n!?".indexOf(c)>=0||i-cut>=(firstChunk?1:4)&&"，,：".indexOf(c)>=0||i-cut>=26||last&&i==buffer.length()-1){
                String part=buffer.substring(cut,i+1).replaceAll("[\u0060*_#>~]","").trim();
                cut=i+1;
                if(!TurnGate.clean(part).isEmpty()){firstChunk=false;output.execute(()->synthesize(g,part));}
            }
        }
        buffer.delete(0,cut);
        if(last)output.execute(()->playback.execute(()->finished(g)));
    }
    private synchronized void finished(int g){
        if(g==generation){pending="";home.event("{\"type\":\"audio.done\"}");}
    }
    private final EchoMatcher matcher=new EchoMatcher();
    boolean correlated(float[] pcm){return matcher.correlated(pcm);}
    private void synthesize(int g,String part){
        if(g!=generation)return;
        try{
            GeneratedAudio audio=tts.generate(part,0,1.06f);
            if(g==generation)playback.execute(()->play(g,part,audio));
        }catch(RuntimeException ex){if(g==generation)home.info("朗读失败，文字仍可查看");}
    }
    private void play(int g,String part,GeneratedAudio audio){
        if(g!=generation)return;
        AudioTrack player=null;
        try{
            float[] x=audio.getSamples();int hz=audio.getSampleRate();
            if(g!=generation||x.length==0)return;
            player=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(hz).setChannelMask(4).setEncoding(4).build())
                .setBufferSizeInBytes(Math.max(hz/2,AudioTrack.getMinBufferSize(hz,4,4))).build();
            synchronized(this){
                if(g!=generation||!Link.visible||Link.live==null)return;
                track=player;track.setVolume(Link.live.gain);track.play();
                String full=reference+part;reference=full.substring(Math.max(0,full.length()-96));
                home.event("{\"type\":\"audio\"}");
            }
            for(int i=0;i<x.length&&g==generation;){
                if(held){Thread.sleep(8);continue;}
                int n=player.write(x,i,Math.min(hz/25,x.length-i),AudioTrack.WRITE_NON_BLOCKING);
                if(n==0){Thread.sleep(6);continue;}
                if(n<=0)break;
                matcher.remember(x,i,n,hz);i+=n;tail=SystemClock.elapsedRealtime()+500;
            }
            long until=SystemClock.elapsedRealtime()+800;
            while(g==generation&&player.getPlaybackHeadPosition()<x.length&&SystemClock.elapsedRealtime()<until){
                if(held)until=SystemClock.elapsedRealtime()+800;
                Thread.sleep(10);
            }
        }catch(Exception ex){if(g==generation)home.info("朗读失败，文字仍可查看");}
        finally{
            synchronized(this){if(track==player){track=null;held=false;}}
            if(player!=null)player.release();
        }
    }
    // Pause on probable near-end speech, without discarding queued sound or canceling inference.
    synchronized void hold(boolean pause){
        if(held==pause||track==null)return;
        if(pause)track.pause();else track.play();
        held=pause;
    }
    synchronized void volume(float gain){if(track!=null)track.setVolume(gain);}
    synchronized boolean cancel(){return cancel(true);}
    synchronized boolean cancel(boolean notify){
        boolean active=!pending.isEmpty();
        if(notify&&active&&Link.live!=null&&Link.live.cloudReady())Link.live.cloudSend("{\"type\":\"interrupt\"}");
        generation++;held=false;pending="";buffer.setLength(0);
        if(track!=null){track.pause();track.flush();}
        return active;
    }
    synchronized void stop(){
        if(!listening)return;
        session++;listening=false;capturing=false;cancel();
        home.event("{\"type\":\"mic\",\"active\":false}");
    }
    void close(){
        stop();input.execute(()->{
            if(asr!=null)asr.release();if(finalAsr!=null)finalAsr.release();if(detector!=null)detector.release();
            output.execute(()->{playback.shutdown();if(tts!=null)tts.release();});output.shutdown();
        });input.shutdown();
    }
}
