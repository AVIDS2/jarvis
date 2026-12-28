package io.avids.jarvis;

final class EchoMatcher {
    private final float[] history=new float[9600];
    private int cursor;
    synchronized void remember(float[] samples,int offset,int n,int hz){
        for(double i=0;i<n;i+=hz/16000.0){history[cursor]=samples[offset+(int)i];cursor=(cursor+1)%history.length;}
    }
    // Compare against the recent speaker signal, including variable audio path delay.
    synchronized boolean correlated(float[] pcm){
        double energy=0;for(int i=0;i<320;i+=8)energy+=pcm[i]*pcm[i];
        if(energy<.0004)return false;
        for(int lag=320;lag<=history.length;lag++){
            double dot=0,ref=0;
            for(int i=0;i<320;i+=8){
                float v=history[(cursor+history.length-lag+i)%history.length];
                dot+=v*pcm[i];ref+=v*v;
            }
            // A 40-sample match can just be two vowels at the same pitch. Verify
            // the full frame and the waveform changes before rejecting speech.
            if(ref<=.0001||dot*dot<.55*ref*energy)continue;
            double xx=0,yy=0,xy=0,dx=0,dy=0,dxy=0;
            float px=0,py=0;
            for(int i=0;i<pcm.length;i++){
                float x=pcm[i],y=history[(cursor+history.length-lag+i)%history.length];
                xx+=x*x;yy+=y*y;xy+=x*y;
                if(i>0){dx+=(x-px)*(x-px);dy+=(y-py)*(y-py);dxy+=(x-px)*(y-py);}
                px=x;py=y;
            }
            if(xy*xy>.72*xx*yy&&dxy*dxy>.42*dx*dy)return true;
        }
        return false;
    }
}
