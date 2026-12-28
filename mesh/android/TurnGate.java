package io.avids.jarvis;

// One frame is 20 ms. Energy alone neither commits a user turn nor stops playback.
final class TurnGate {
    private double floor=.0012;
    private int voiced,quiet,frames,stable,echoes;
    private String previous="";
    private boolean overlap;
    static String clean(String s){return s.replaceAll("[^\\p{L}\\p{N}]","").toLowerCase(java.util.Locale.ROOT);}
    boolean echo(String text,String reference){
        String a=clean(text),b=clean(reference);
        if(a.isEmpty()||b.isEmpty())return false;
        if(b.contains(a))return true;
        int matched=0;
        for(int i=1;i<a.length();i++)if(b.contains(a.substring(i-1,i+1)))matched++;
        return a.length()>=4&&matched>=.55*(a.length()-1);
    }
    void feed(float[] pcm,boolean playing,boolean correlated){
        double sum=0;for(float x:pcm)sum+=x*x;
        double rms=Math.sqrt(sum/pcm.length);
        if(rms>Math.max(.004,floor*3.0)){
            voiced++;quiet=0;if(correlated)echoes++;
            overlap|=playing;
        }else{
            quiet++;
            if(!playing)floor=.97*floor+.03*Math.min(.008,rms);
        }
        frames++;
    }
    boolean probableSpeech(){return voiced>=7&&echoes*3<voiced;}
    boolean end(){return frames>=1000||quiet>=22&&voiced>0||frames>=250&&voiced==0;}
    // Short prefixes need a little more room for a mid-sentence breath.
    boolean finish(int afterSpeech,String partial){
        if(frames>=1000||frames>=250&&voiced==0)return true;
        return clean(partial).length()<=3 ? quiet>=31||afterSpeech>=23 : end()||afterSpeech>=2;
    }
    boolean accept(String text,String ref,boolean last){
        String a=clean(text);
        if(a.isEmpty())return false;
        stable=!previous.isEmpty()&&a.startsWith(previous)?stable+1:1;
        previous=a;
        if(voiced<7||echoes*2>voiced)return false;
        if(overlap&&(a.length()<2||voiced<11||a.length()==2&&voiced<16||echo(text,ref)))return false;
        return last||stable>=2&&a.length()>=2;
    }
}
