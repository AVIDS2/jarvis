package io.avids.jarvis;

import java.util.Arrays;

public class TurnGateTest {
    static TurnGate simulate(int frames,boolean echo){
        TurnGate g=new TurnGate();
        float[] block=new float[320];
        Arrays.fill(block,.03f);
        for(int i=0;i<frames;i++)g.feed(block,true,echo);
        return g;
    }
    static void check(boolean result){if(!result)throw new AssertionError();}
    public static void main(String[] args){
        String ref="明天上午有一个会议";
        check(!simulate(4,false).probableSpeech());
        check(!simulate(20,true).probableSpeech());
        check(simulate(20,false).probableSpeech());
        check(!simulate(4,false).accept("停一下",ref,true));
        check(!simulate(30,false).accept("",ref,true));
        check(!simulate(30,true).accept("识别出不同的字",ref,true));
        check(!simulate(30,false).accept("上午有一个会议",ref,true));
        TurnGate user=simulate(20,false);
        check(!user.accept("换个",ref,false));
        check(user.accept("换个话题",ref,false));
        check(user.accept("换个话题",ref,true));
        check(!user.end());
        for(int j=0;j<22;j++)user.feed(new float[320],false,false);
        check(user.end());
        System.out.println("TurnGate: all checks passed");
    }
}
