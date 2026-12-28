package io.avids.jarvis;

import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.os.*;
import android.provider.*;
import java.util.*;
import org.json.JSONObject;

/** Only a foreground native dialog can grant one exact, short-lived plan.
 * No screen text, launcher inventory or accessibility tree is sent upstream. */
final class AppAction {
    final Link link;
    final Handler main=new Handler(Looper.getMainLooper());
    Plan armed;
    long expires;
    boolean reviewing;
    AppAction(Link l){link=l;}
    static boolean ready(Home h){
        return h!=null&&Link.visible&&h==Link.screen&&!h.isDestroyed()&&!h.isFinishing()
            &&!h.getSystemService(KeyguardManager.class).isKeyguardLocked();
    }
    static final class Plan{
        final String id,arg;
        final String[] fields;
        final Intent intent;
        final String summary;
        String pkg;
        boolean browse;
        Plan(Home h,JSONObject packet)throws Exception{
            id=packet.getString("id");arg=packet.getString("arg");
            if(!id.matches("[a-f0-9]{20}")||arg.length()>180||arg.matches("(?s).*\\p{C}.*"))throw new Exception();
            fields=arg.split("\\|",-1);
            for(String f:fields)if(f.trim().isEmpty())throw new Exception();
            String target=fields[1];
            PackageManager pm=h.getPackageManager();
            switch(fields[0]){
                case "open":case "browse":case "search":
                    Set<String> matches=new HashSet<>();
                    for(ResolveInfo r:pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER),0)){
                        String label=r.loadLabel(pm).toString(),key=r.activityInfo.packageName;
                        if(target.equalsIgnoreCase(label)||target.equals(key))matches.add(key);
                    }
                    if(matches.size()!=1)throw new IllegalArgumentException("请指定已安装应用的完整名称或包名");
                    pkg=matches.iterator().next();
                    if(pkg.equals(h.getPackageName()))throw new Exception();
                    if(fields[0].equals("search")&&fields.length==3){
                        intent=new Intent(Intent.ACTION_SEARCH).setPackage(pkg).putExtra(SearchManager.QUERY,fields[2]);
                        if(intent.resolveActivity(pm)==null)throw new IllegalArgumentException("此应用未开放系统搜索入口，可改用网页搜索");
                        summary="在 "+target+" 内搜索\n"+fields[2];
                    }else{
                        intent=pm.getLaunchIntentForPackage(pkg);
                        if(intent==null)throw new Exception();
                        browse=fields[0].equals("browse");
                        if(browse){
                            if(fields.length!=4||!fields[2].matches("首页|发现|收藏|动态|我的|推荐|订阅|书架|历史|视频|音乐|全部|不切换")||!fields[3].matches("[0-3]"))throw new Exception();
                            if(ScreenHelp.blocked(pkg))throw new IllegalArgumentException("此应用不支持辅助导航");
                            if(ScreenHelp.active==null)throw new IllegalArgumentException("先在工作台 → 来源 → 屏幕开启辅助导航");
                            summary="打开 "+target+"\n栏目 · "+fields[2]+"\n向下翻 "+fields[3]+" 页\n切换到其他应用将中止导航";
                        }else{
                            if(fields.length!=2||!"open".equals(fields[0]))throw new Exception();
                            summary="打开 "+target;
                        }
                    }
                    break;
                case "web":
                    intent=new Intent(Intent.ACTION_VIEW,Uri.parse("https://www.bing.com/search?q="+Uri.encode(target))).addCategory(Intent.CATEGORY_BROWSABLE);
                    summary="用浏览器搜索 · Bing\n"+target;break;
                case "map":
                    intent=new Intent(Intent.ACTION_VIEW,Uri.parse("geo:0,0?q="+Uri.encode(target)));
                    summary="用地图查找\n"+target;break;
                case "timer":
                    int seconds=Integer.parseInt(target);
                    if(seconds<1||seconds>86400||fields.length!=3)throw new Exception();
                    intent=new Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH,seconds)
                        .putExtra(AlarmClock.EXTRA_MESSAGE,fields[2]).putExtra(AlarmClock.EXTRA_SKIP_UI,false);
                    summary="打开系统倒计时 · "+seconds+" 秒\n"+fields[2];break;
                case "calendar":
                    intent=new Intent(Intent.ACTION_INSERT,CalendarContract.Events.CONTENT_URI).putExtra(CalendarContract.Events.TITLE,target);
                    summary="打开日历草稿，需自行保存\n"+target;break;
                case "draft":
                    intent=Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT,target),"选择接收应用");
                    summary="打开系统分享页，由你选择应用并发送\n"+target;break;
                default:throw new Exception();
            }
            if(pkg==null&&!"timer".equals(fields[0])&&fields.length!=2)throw new Exception();
        }
    }
    void review(Home h,String data){
        if(!ready(h)||reviewing)return;
        if(armed!=null&&SystemClock.elapsedRealtime()<expires){h.info("上一项应用操作正在等待回执");return;}
        try{
            Plan p=new Plan(h,new JSONObject(data));
            JSONObject request=new JSONObject().put("type","kernel").put("op","approve").put("id",p.id).put("review",p.arg);
            AlertDialog box=new AlertDialog.Builder(h).setTitle("仅执行这一次")
                .setMessage(p.summary+(p.pkg==null?"":"\n\n"+p.pkg))
                .setNegativeButton("取消",null).setPositiveButton("确认执行",(d,w)->{
                    if(!ready(h)||link!=Link.live||!link.cloudReady())return;
                    armed=p;expires=SystemClock.elapsedRealtime()+12000;
                    link.cloudSend(request.toString());
                    link.cloudSend("{\"type\":\"device\"}");
                }).create();
            box.setOnDismissListener(d->reviewing=false);
            box.show();reviewing=true;
            box.getButton(AlertDialog.BUTTON_POSITIVE).setFilterTouchesWhenObscured(true);
        }catch(IllegalArgumentException e){h.info(e.getMessage());}
        catch(Exception e){h.info("无效的应用计划，请检查操作和参数");}
    }
    void receipt(String ticket,boolean ok,String text){
        try{
            JSONObject result=new JSONObject().put("ticket",ticket).put("ok",ok).put("text",text);
            link.cloudSend(new JSONObject().put("type","device").put("receipt",result).toString());
        }catch(Exception ignored){}
    }
    void dispatch(JSONObject job){
        main.post(()->{
            String ticket=job.optString("ticket");
            Home h=Link.screen;
            Plan p=armed;
            if(!ready(h)||p==null||link!=Link.live||SystemClock.elapsedRealtime()>=expires||
               !p.id.equals(job.optString("id"))||!p.arg.equals(job.optString("arg"))){
                receipt(ticket,false,"手机未在前台核对本次操作，请重新发起");return;
            }
            armed=null;
            try{
                h.startActivity(p.intent);
                if(!p.browse){receipt(ticket,true,"已发出系统打开请求，目标应用中的保存、发送或完成状态未核验");return;}
                ScreenHelp service=ScreenHelp.active;
                if(service==null){receipt(ticket,false,"辅助导航已关闭");return;}
                service.navigate(p.pkg,p.fields[2],Integer.parseInt(p.fields[3]),(ok,text)->receipt(ticket,ok,text));
            }catch(Exception e){receipt(ticket,false,"手机没有可用的应用入口或系统拒绝了请求");}
        });
    }
}
