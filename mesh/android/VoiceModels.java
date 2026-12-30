package io.avids.jarvis;
import android.content.Context;
import com.k2fsa.sherpa.onnx.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.*;
import org.apache.tools.bzip2.CBZip2InputStream;

final class VoiceModels {
    static final String ASR="sherpa-onnx-streaming-zipformer-multi-zh-hans-int8-2023-12-13";
    static final String FINAL="sherpa-onnx-paraformer-zh-small-2024-03-09";
    static final String TTS="vits-icefall-zh-aishell3";
    static final String SUFFIX="-epoch-20-avg-1-chunk-16-left-128";
    final File dir;
    final Context ctx;
    final boolean streaming,localAsr,localTts;
    VoiceModels(Home c,boolean continuous){
        ctx=c;dir=new File(c.getFilesDir(),"voice-1");
        // Online captions and barge-in still use the transducer during continuous capture.
        streaming=continuous;
        localAsr=!c.prefs.contains("speech.asr");
        localTts=!c.prefs.contains("speech.tts");
    }
    int missingMB(){
        return (streaming&&!new File(dir,ASR+"/ready").isFile()?62:0)
            +(localAsr&&!new File(dir,FINAL+"/ready").isFile()?78:0)
            +(localTts&&!new File(dir,TTS+"/ready").isFile()?32:0);
    }
    boolean installed(){return missingMB()==0;}
    boolean bundled() {
        try(ZipFile z=new ZipFile(ctx.getPackageCodePath())){return z.getEntry(ASR+".tar.bz2")!=null;}
        catch(IOException e){return false;}
    }
    static String field(byte[] b,int start,int len){
        int end=start;while(end<start+len&&b[end]!=0)end++;
        return new String(b,start,end-start,StandardCharsets.US_ASCII).trim();
    }
    // Only extract the known regular files from a digest-verified upstream archive.
    void unpack(File archive,String folder,String... files)throws Exception{
        Set<String> missing=new HashSet<>(Arrays.asList(files));
        try(InputStream raw=new BufferedInputStream(new FileInputStream(archive))){
            if(raw.read()!='B'||raw.read()!='Z')throw new IOException();
            DataInputStream input=new DataInputStream(new CBZip2InputStream(raw));
            byte[] header=new byte[512],block=new byte[65536];
            String longName=null;
            while(!missing.isEmpty()){
                input.readFully(header);
                if(header[0]==0)throw new IOException();
                String name=longName==null?field(header,0,100):longName;longName=null;
                int size=Integer.parseInt(field(header,124,12),8);
                if(size<0||size>200000000)throw new IOException();
                if(header[156]=='L'){
                    if(size>512)throw new IOException();
                    input.readFully(header);longName=field(header,0,size);continue;
                }
                boolean keep=name.startsWith(folder+"/")&&missing.remove(name.substring(folder.length()+1));
                try(OutputStream out=keep?new FileOutputStream(new File(dir,name)):null){
                    for(int left=(size+511)/512*512,offset=0;left>0;){
                        int n=Math.min(block.length,left);input.readFully(block,0,n);
                        if(keep)out.write(block,0,Math.min(n,size-offset));
                        offset+=n;left-=n;
                    }
                }
            }
        }
    }
    void prepare(String folder,String tag,String sha,int length,String... files)throws Exception{
        File dest=new File(dir,folder);dest.mkdirs();
        if(new File(dest,"ready").isFile())return;
        String name=folder+".tar.bz2";
        File tmp=new File(ctx.getCacheDir(),name);
        try(ZipFile z=new ZipFile(ctx.getPackageCodePath())){
            ZipEntry entry=z.getEntry(name);
            URLConnection conn=null;
            if(entry==null){
                conn=new URL("https://github.com/k2-fsa/sherpa-onnx/releases/download/"+tag+"/"+name).openConnection();
                conn.setConnectTimeout(15000);conn.setReadTimeout(30000);
            }
            MessageDigest hash=MessageDigest.getInstance("SHA-256");
            try(InputStream in=entry!=null?z.getInputStream(entry):conn.getInputStream();
                OutputStream out=new FileOutputStream(tmp)){
                byte[] buffer=new byte[65536];int total=0;
                for(int n;(n=in.read(buffer))!=-1;){
                    total+=n;if(total>length)throw new IOException();
                    hash.update(buffer,0,n);out.write(buffer,0,n);
                }
            }
            if(!sha.equals(String.format(Locale.ROOT,"%064x",new java.math.BigInteger(1,hash.digest()))))throw new IOException("checksum");
            unpack(tmp,folder,files);
            new File(dest,"ready").createNewFile();
        }finally{tmp.delete();}
    }
    void install()throws Exception{
        synchronized(VoiceModels.class){
            if(installed())return;
            if(streaming)prepare(ASR,"asr-models","1a6a02447bc3e7904ff285e40446ca8f368a951f0c64ae435d389a3592faaea1",62041550,
                "encoder"+SUFFIX+".int8.onnx","decoder"+SUFFIX+".onnx","joiner"+SUFFIX+".int8.onnx","tokens.txt");
            if(localTts)prepare(TTS,"tts-models","ab468db3a3308cdd861495e0db2f25d79418a0c00639f74944c7cdf5dd8c6ec1",31559701,
                "model.onnx","tokens.txt","lexicon.txt","number.fst","date.fst","phone.fst");
            if(localAsr)prepare(FINAL,"asr-models","da92b3db5218c5be53aad53e57d1b6e63e7fc98a0e054fbdd6dbe18e9c6b1450",77920048,
                "model.int8.onnx","tokens.txt");
            if(streaming&&localAsr&&localTts)new File(dir,"complete-v6").createNewFile();
        }
    }
    Vad detector() throws IOException {
        if(!dir.isDirectory()&&!dir.mkdirs()&&!dir.isDirectory())throw new IOException();
        File path=new File(dir,"silero-1.onnx");
        if(!path.exists()){
            File temp=new File(dir,"silero-1.tmp");
            try(ZipFile z=new ZipFile(ctx.getPackageCodePath());
                InputStream in=z.getInputStream(z.getEntry("silero_vad.onnx"));
                OutputStream out=new FileOutputStream(temp)){
                byte[] buf=new byte[65536];
                for(int n;(n=in.read(buf))!=-1;)out.write(buf,0,n);
            }
            if(!temp.renameTo(path))throw new IOException();
        }
        SileroVadModelConfig model=new SileroVadModelConfig();
        model.setModel(path.getPath());model.setWindowSize(512);
        model.setMinSpeechDuration(.128f);model.setMinSilenceDuration(.16f);model.setThreshold(.58f);
        VadModelConfig cfg=new VadModelConfig();
        cfg.setSampleRate(16000);cfg.setNumThreads(1);cfg.setSileroVadModelConfig(model);
        return new Vad(null,cfg);
    }
    OnlineRecognizer recognizer(){
        String path=new File(dir,ASR)+"/";
        OnlineTransducerModelConfig trans=new OnlineTransducerModelConfig();
        trans.setEncoder(path+"encoder"+SUFFIX+".int8.onnx");
        trans.setDecoder(path+"decoder"+SUFFIX+".onnx");
        trans.setJoiner(path+"joiner"+SUFFIX+".int8.onnx");
        OnlineModelConfig mc=new OnlineModelConfig();
        mc.setTokens(path+"tokens.txt");mc.setTransducer(trans);mc.setNumThreads(2);
        OnlineRecognizerConfig cfg=new OnlineRecognizerConfig();
        cfg.setModelConfig(mc);cfg.setEnableEndpoint(false);
        return new OnlineRecognizer(null,cfg);
    }
    OfflineRecognizer finalRecognizer(){
        String path=new File(dir,FINAL)+"/";
        OfflineParaformerModelConfig para=new OfflineParaformerModelConfig();
        para.setModel(path+"model.int8.onnx");
        OfflineModelConfig model=new OfflineModelConfig();
        model.setParaformer(para);model.setTokens(path+"tokens.txt");model.setNumThreads(2);
        OfflineRecognizerConfig cfg=new OfflineRecognizerConfig();cfg.setModelConfig(model);
        return new OfflineRecognizer(null,cfg);
    }
    static String finalizeSpeech(OfflineRecognizer recognizer,float[] data,int length,String fallback){
        OfflineStream stream=recognizer.createStream();
        try{
            stream.acceptWaveform(Arrays.copyOf(data,length),16000);
            recognizer.decode(stream);
            String text=recognizer.getResult(stream).getText().trim();
            return text.isEmpty()?fallback:text;
        }finally{stream.release();}
    }
    OfflineTts synthesizer(){
        String path=new File(dir,TTS)+"/";
        OfflineTtsVitsModelConfig v=new OfflineTtsVitsModelConfig();
        v.setModel(path+"model.onnx");v.setLexicon(path+"lexicon.txt");v.setTokens(path+"tokens.txt");
        OfflineTtsModelConfig model=new OfflineTtsModelConfig();model.setVits(v);model.setNumThreads(2);
        OfflineTtsConfig cfg=new OfflineTtsConfig();cfg.setModel(model);
        cfg.setRuleFsts(path+"date.fst,"+path+"number.fst,"+path+"phone.fst");
        return new OfflineTts(null,cfg);
    }
}
