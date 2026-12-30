package io.avids.jarvis;

import android.app.*;
import android.app.usage.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.location.*;
import android.net.Uri;
import android.os.*;
import android.provider.*;
import android.widget.*;
import org.json.JSONObject;
import java.util.*;
import java.util.regex.Pattern;

final class Inputs {
    final Home home;
    Inputs(Home h){home=h;}
    static final Pattern PRIVATE=Pattern.compile("验证码|动态口令|密码|银行|支付码|一次性|\\b(otp|passcode|verification code|password|bearer|token)\\b|\\b\\d{4,8}\\b|sk-[a-z0-9_-]{10,}",Pattern.CASE_INSENSITIVE);
    static String cut(String text){
        if(text==null||PRIVATE.matcher(text).find())return "";
        text=text.replaceAll("\\s+"," ").trim();
        return text.substring(0,Math.min(240,text.length()));
    }
    static boolean send(SharedPreferences p,String source,String text){
        Link l=Link.live;
        text=cut(text);
        if(text.isEmpty()||l==null||!l.cloudReady()||p.getBoolean("paused",false)||!p.contains("backup"))return false;
        try{
            return l.observe(new JSONObject().put("type","observe").put("source",source).put("body",text).toString());
        }catch(Exception e){return false;}
    }
    void preview(String source,String value){
        if(home.isDestroyed())return;
        final String text=cut(value);
        if(text.isEmpty()){home.info("没有可分享的内容，已略过敏感或空白文字");return;}
        new AlertDialog.Builder(home).setTitle("添加到随身情境？").setMessage(text+"\n\n会发送至已配对的随身服务，保存至多七天。")
            .setNegativeButton("取消",null).setPositiveButton("添加",(d,w)->{
                if(!send(home.prefs,source,text))home.info("请先连接随身服务并开启共享记忆");
            }).show();
    }
    void shared(Intent i){
        if(i==null||!Intent.ACTION_SEND.equals(i.getAction())||!"text/plain".equals(i.getType()))return;
        CharSequence text=i.getCharSequenceExtra(Intent.EXTRA_TEXT);
        if(text==null)return;
        // A share intent cannot configure sensors, grant access or submit commands.
        home.setIntent(new Intent());
        home.root.post(()->preview("share",text.toString()));
    }
    void contact(Intent data){
        if(data==null||data.getData()==null)return;
        try(Cursor c=home.getContentResolver().query(data.getData(),new String[]{ContactsContract.Contacts.DISPLAY_NAME},null,null,null)){
            if(c!=null&&c.moveToFirst())preview("contact",c.getString(0));
        }catch(Exception ex){home.info("无法读取已选联系人");}
    }
    boolean granted(String permission,int code){
        if(home.checkSelfPermission(permission)==PackageManager.PERMISSION_GRANTED)return true;
        home.requestPermissions(new String[]{permission},code);return false;
    }
    void calendar(){
        if(!granted("android.permission.READ_CALENDAR",83))return;
        new Thread(()->{
            long now=System.currentTimeMillis();
            Uri.Builder b=CalendarContract.Instances.CONTENT_URI.buildUpon();
            ContentUris.appendId(b,now);ContentUris.appendId(b,now+86400000);
            StringBuilder result=new StringBuilder();
            try(Cursor c=home.getContentResolver().query(b.build(),new String[]{"begin","title"},null,null,"begin ASC")){
                while(c!=null&&c.moveToNext()&&result.length()<210){
                    String title=cut(c.getString(1));
                    if(!title.isEmpty())result.append(android.text.format.DateFormat.format("MM/dd HH:mm",c.getLong(0))).append(" ").append(title).append(" · ");
                }
                home.runOnUiThread(()->preview("calendar",result.toString()));
            }catch(Exception e){home.info("无法读取日历");}
        },"jarvis-calendar").start();
    }
    void place(){
        if(!granted("android.permission.ACCESS_COARSE_LOCATION",84))return;
        LocationManager lm=home.getSystemService(LocationManager.class);
        if(Build.VERSION.SDK_INT<30){home.info("单次定位需要 Android 11 以上");return;}
        CancellationSignal cancel=new CancellationSignal();
        home.root.postDelayed(cancel::cancel,20000);
        try{
            lm.getCurrentLocation(LocationManager.NETWORK_PROVIDER,cancel,home.getMainExecutor(),l->{
                if(l==null){home.info("未取得位置，请检查系统定位");return;}
                preview("location",String.format(Locale.ROOT,"大致位置 %.2f, %.2f",l.getLatitude(),l.getLongitude()));
            });
        }catch(Exception ex){home.info("请开启系统网络定位");}
    }
    void usage(){
        AppOpsManager ops=home.getSystemService(AppOpsManager.class);
        if(ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS,android.os.Process.myUid(),home.getPackageName())!=AppOpsManager.MODE_ALLOWED){
            prompt("查看最近应用","授权后再次点击，只读取过去十五分钟的应用名称。",Settings.ACTION_USAGE_ACCESS_SETTINGS);
            return;
        }
        long now=System.currentTimeMillis();
        UsageEvents history=home.getSystemService(UsageStatsManager.class).queryEvents(now-900000,now);
        LinkedHashSet<String> recent=new LinkedHashSet<>();
        UsageEvents.Event e=new UsageEvents.Event();
        while(history!=null&&history.hasNextEvent()){
            history.getNextEvent(e);
            if(e.getEventType()==UsageEvents.Event.MOVE_TO_FOREGROUND&&!home.getPackageName().equals(e.getPackageName())){
                recent.remove(e.getPackageName());recent.add(e.getPackageName());
            }
        }
        preview("app",String.join(" → ",recent));
    }
    void prompt(String title,String msg,String action){
        new AlertDialog.Builder(home).setTitle(title).setMessage(msg).setNegativeButton("取消",null)
            .setPositiveButton("前往系统设置",(d,w)->{
                try{home.startActivity(new Intent(action));}catch(Exception e){home.info("当前系统不支持此入口");}
            }).show();
    }
    void notices(){
        EditText input=new EditText(home);
        input.setHint("com.tencent.mm,com.tencent.mobileqq");
        input.setText(home.prefs.getString("noticeApps",""));
        LinearLayout group=new LinearLayout(home);
        group.setOrientation(LinearLayout.VERTICAL);
        int inset=(int)(20*home.getResources().getDisplayMetrics().density);
        group.setPadding(inset,0,inset,0);
        for(String[] entry:new String[][]{{"微信","com.tencent.mm"},{"QQ","com.tencent.mobileqq"}}){
            CheckBox box=new CheckBox(home);box.setText(entry[0]);
            box.setChecked(Arrays.asList(input.getText().toString().split(",")).contains(entry[1]));
            box.setOnCheckedChangeListener((v,on)->{
                Set<String> apps=new LinkedHashSet<>(Arrays.asList(input.getText().toString().replace("，",",").replace(" ","").split(",")));
                apps.remove("");
                if(on)apps.add(entry[1]);else apps.remove(entry[1]);
                input.setText(String.join(",",apps));
            });
            group.addView(box);
        }
        group.addView(input);
        new AlertDialog.Builder(home).setTitle("通知来源白名单").setView(group)
            .setMessage("勾选常用应用，其他应用填写包名并用逗号分隔。仅转发新通知的标题和可见文字至已配对的随身服务。隐藏内容无法读取。可能含私人消息，请慎选。敏感过滤不能保证完全识别。")
            .setNegativeButton("取消",null).setNeutralButton("全部关闭",(d,w)->home.prefs.edit().remove("noticeApps").apply())
            .setPositiveButton("保存并管理授权",(d,w)->{
                String s=input.getText().toString().trim().replace(" ","").replace("，",",");
                if(!s.matches("[a-zA-Z0-9._]+(,[a-zA-Z0-9._]+){0,11}")||!home.prefs.contains("backup")){
                    home.info("请先配对，填写 1 至 12 个应用包名");return;
                }
                home.prefs.edit().putString("noticeApps",s).apply();
                try{home.startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));}
                catch(Exception e){home.info("请在系统设置中检查通知读取权限");}
            }).show();
    }
    void act(String key){
        try{
            switch(key){
                case "calendar":calendar();break;
                case "location":place();break;
                case "contact":home.startActivityForResult(new Intent(Intent.ACTION_PICK,ContactsContract.Contacts.CONTENT_URI),85);break;
                case "app":usage();break;
                case "notice":notices();break;
                case "screen":prompt("屏幕助手","可在确认任务后进入目标应用，点击指定栏目并下翻最多三页，不上传页面内容。按系统快捷按钮打开手动菜单。可选择提取当前屏幕文字、翻页或返回。系统安全页面与密码不支持读取。",Settings.ACTION_ACCESSIBILITY_SETTINGS);break;
                case "voice":new AlertDialog.Builder(home).setTitle("本地朗读节奏").setItems(new String[]{"自然","轻柔","明快","跟随语句"},(d,i)->home.prefs.edit().putInt("prosody",i).apply()).show();break;
            }
        }catch(Exception ex){home.info("系统没有可用的应用或权限");}
    }
}
