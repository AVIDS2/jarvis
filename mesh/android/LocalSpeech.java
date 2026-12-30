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
    private volatile Vad detector;
    private volatile OfflineTts tts;
    private final Object voiceLock=new Object();
    private void prepareVoice(VoiceModels models)throws Exception{
        synchronized(voiceLock){
            if(tts==null)tts=models.synthesizer();
        }
    }
    private OnlineRecognizer asr;
    private volatile OfflineRecognizer finalAsr;
    private final Object recognitionLock=new Object();
    private void loadRecognition(VoiceModels models)throws Exception{
        synchronized(recognitionLock){
            if(detector==null)detector=models.detector();
            if(models.localAsr&&finalAsr==null)finalAsr=models.finalRecognizer();
        }
    }
    private final StringBuilder buffer=new StringBuilder();
    LocalSpeech(Home h){home=h;}
    void listen(){
        if(manual)stop();
        if(listening){stop();return;}
        if(Link.live==null||!Link.live.cloudReady()){home.info("随身语音正在重连");return;}
        VoiceModels models=new VoiceModels(home,true);
        if(!models.installed()&&!models.bundled()){
            new android.app.AlertDialog.Builder(home).setTitle("启用手机实时语音")
                .setMessage("需从 GitHub 下载约 "+models.missingMB()+" MB。连续对话使用本地实时字幕和打断检测。启用自定义接口后，录音或朗读文本将发送给对应服务商。")
                .setPositiveButton("下载并开启",(d,w)->begin(models)).setNegativeButton("取消",null).show();
        }else begin(models);
    }
    private volatile boolean pressing,manual;
    void warmHold(){
        VoiceModels models=new VoiceModels(home,false);
        if(((!models.localTts||tts!=null)&&(!models.localAsr||finalAsr!=null)&&detector!=null)||(!models.installed()&&!models.bundled()))return;
        output.execute(()->{
            int priority=Thread.currentThread().getPriority();
            try{
                Thread.currentThread().setPriority(Thread.MIN_PRIORITY);
                models.install();
                if(models.localTts&&tts==null){prepareVoice(models);tts.generate("音",0,1.06f);}
                loadRecognition(models);
            }catch(Exception|LinkageError ignored){} // retry on demand
            finally{Thread.currentThread().setPriority(priority);}
        });
    }
    synchronized void startHold(){
        if(!Link.visible)return;
        if(listening)stop();
        VoiceModels models=new VoiceModels(home,false);
        if(!models.installed()&&!models.bundled()){
            new android.app.AlertDialog.Builder(home).setTitle("准备按住说话")
                .setMessage("需下载约 "+models.missingMB()+" MB 本地语音模型。完成后重新按住说话。")
                .setPositiveButton("下载",(d,w)->input.execute(()->{
                    try{models.install();home.info("语音已就绪，请重新按住说话");}
                    catch(Exception e){home.info("下载失败，请检查网络");}
                })).setNegativeButton("取消",null).show();
            return;
        }
        int id=++session;
        pressing=manual=listening=true;
        // Unpack the bundled voice while recording, without delaying microphone start.
        if(models.localTts&&tts==null)output.execute(()->{
            try{models.install();prepareVoice(models);}
            catch(Exception|LinkageError ignored){} // retry and report in manualCapture
        });
        input.execute(()->manualCapture(models,id));
    }
    synchronized void releaseHold(boolean discard){
        if(!manual)return;
        pressing=false;
        if(discard)stop();
    }
    private void manualCapture(VoiceModels models,int id){
        AudioRecord mic=null;
        try{
            if(id!=session||!pressing)return;
            mic=new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION,16000,16,2,
                Math.max(8192,AudioRecord.getMinBufferSize(16000,16,2)*2));
            mic.startRecording();
            if(id!=session)return;
            capturing=true;home.event("{\"type\":\"mic\",\"active\":true}");
            float[] samples=new float[320000];
            short[] block=new short[320];int n=0;
            while(id==session&&pressing&&Link.visible&&n+320<=samples.length){
                int read=mic.read(block,0,320);
                if(read<=0)throw new IllegalStateException();
                for(int i=0;i<read;i++)samples[n++]=block[i]/32768f;
            }
            mic.stop();mic.release();mic=null;
            if(id!=session||!Link.visible)return;
            home.event("{\"type\":\"mic\",\"active\":false}");
            if(n<3200||pressing){stop();home.info("请按住说话 0.2 到 20 秒");return;}
            recognizeHold(models,id,samples,n);
        }catch(Exception|LinkageError e){if(session==id){stop();home.info("按住说话失败，请检查麦克风和语音模型");}}
        finally{if(mic!=null)mic.release();}
    }
    private String finalText(float[] samples,int n,String partial)throws Exception{
        JSONObject api=SpeechApi.read(home.prefs,"asr");
        if(api==null)return VoiceModels.finalizeSpeech(finalAsr,samples,n,partial);
        return SpeechApi.transcribe(api,samples,n);
    }
    void recognizeHold(VoiceModels models,int id,float[] samples,int n)throws Exception{
            home.event("{\"type\":\"voice.preparing\",\"text\":\"正在识别\"}");
            models.install();
            if(id!=session)return;
            loadRecognition(models);
            detector.reset();
            boolean voiced=false;
            for(int i=0;i+320<=n;i+=320){
                detector.acceptWaveform(java.util.Arrays.copyOfRange(samples,i,i+320));
                if(detector.isSpeechDetected()){voiced=true;break;}
            }
            if(!voiced){if(id==session){stop();home.info("没有听清，请再说一次");}return;}
            String text=finalText(samples,n,"");
            // The cloud can start inferring as soon as ASR completes. TTS loads
            // on its serial output queue before the first delta is synthesized.
            if(models.localTts&&tts==null)output.execute(()->{
                try{prepareVoice(models);}catch(Exception|LinkageError ignored){}
            });
            synchronized(this){
                if(id!=session)return;
                home.event("{\"type\":\"mic\",\"active\":false}");
                if(text.isEmpty()){stop();home.info("没有听清，请再说一次");return;}
                deliver(id,text,true,true);
                capturing=false;
            }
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
            loadRecognition(models);
            detector.reset();
            if(asr==null)asr=models.recognizer();
            if(models.localTts&&tts==null){
                prepareVoice(models);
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
                boolean end=(gate.end()||afterSpeech>=2)&&gate.finish(afterSpeech,asr.getResult(stream).getText());
                if(!end&&++count%4!=0)continue;
                String text=asr.getResult(stream).getText().trim();
                if(end&&speech){
                    try{text=finalText(utterance,offset,text);}
                    catch(Exception failure){home.info("识别失败，请检查语音接口或切回本地");text="";}
                }
                if(speech&&gate.accept(text,reference,end)){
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
            boolean launch=firstChunk&&i-cut>=3&&c>='一'&&c<='鿿';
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
            int mode=home.prefs.getInt("prosody",0);
            float speed=mode==1?.92f:mode==2?1.14f:mode==3?
                (part.endsWith("！")?1.13f:part.endsWith("？")?.97f:part.length()>16?1.08f:1.01f):1.06f;
            JSONObject api=SpeechApi.read(home.prefs,"tts");
            if(api!=null){
                SpeechApi.Audio audio=SpeechApi.speak(api,part);
                if(g==generation)playback.execute(()->play(g,part,audio.samples,audio.rate));
            }else{
                GeneratedAudio audio=tts.generate(part,0,speed);
                if(g==generation)playback.execute(()->play(g,part,audio.getSamples(),audio.getSampleRate()));
            }
        }catch(Exception ex){if(g==generation)home.info("朗读失败，文字仍可查看");}
    }
    private void play(int g,String part,float[] x,int hz){
        if(g!=generation)return;
        AudioTrack player=null;
        try{

            if(g!=generation||x.length==0)return;
            player=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(hz).setChannelMask(4).setEncoding(4).build())
                .setBufferSizeInBytes(Math.max(hz/4,AudioTrack.getMinBufferSize(hz,4,4))).build();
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
        session++;pressing=manual=listening=false;capturing=false;cancel();
        home.event("{\"type\":\"mic\",\"active\":false}");
    }
    // Drain both serial queues before detaching JNI handles. Never release a
    // recognizer still used by the last AudioRecord loop or an in-flight decode.
    synchronized void trim(boolean cloudOnly){
        if(listening||input.isShutdown())return;
        int token=session;
        input.execute(()->output.execute(()->{
            OnlineRecognizer online=null;
            OfflineRecognizer offline=null;
            OfflineTts voice=null;
            Vad vad=null;
            synchronized(this){
                if(listening||session!=token||(!cloudOnly&&Link.visible))return;
                if(!cloudOnly){
                    online=asr;asr=null;
                    vad=detector;detector=null;
                }
                if(!cloudOnly||home.prefs.contains("speech.asr")){offline=finalAsr;finalAsr=null;}
                if(!cloudOnly||home.prefs.contains("speech.tts")){voice=tts;tts=null;}
            }
            if(online!=null)online.release();
            if(offline!=null)offline.release();
            if(voice!=null)voice.release();
            if(vad!=null)vad.release();
        }));
    }
    synchronized void close(){
        stop();input.execute(()->{
            if(asr!=null)asr.release();
            output.execute(()->{playback.shutdown();if(tts!=null)tts.release();if(finalAsr!=null)finalAsr.release();if(detector!=null)detector.release();});output.shutdown();
        });input.shutdown();
    }
}
