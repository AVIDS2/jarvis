package io.avids.jarvis;

import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import java.io.*;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.net.ssl.SSLSocket;
import org.json.JSONObject;

final class Drive {
    static final int PICK=91;
    static final int LIMIT=8388608;
    final Home home;
    final AtomicBoolean busy=new AtomicBoolean();
    JSONObject request;
    Drive(Home h){home=h;}
    void finish(JSONObject result){
        home.runOnUiThread(()->{
            try{
                result.put("type","drive.reply").put("nonce",request.optString("nonce"));
                request=null;busy.set(false);
                home.event(result.toString());
            }catch(Exception e){busy.set(false);}
        });
    }
    void error(String message){
        try{finish(new JSONObject().put("error",message));}catch(Exception ignored){busy.set(false);}
    }
    void start(String data){
        if(!busy.compareAndSet(false,true)){
            try{home.event(new JSONObject().put("type","drive.reply").put("nonce",new JSONObject(data).getString("nonce"))
                .put("error","上一项文件操作仍在处理").toString());}catch(Exception ignored){}
            return;
        }
        try{
            request=new JSONObject(data);
            String op=request.getString("action");
            if("upload".equals(op)){
                home.startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"),PICK);
            }else if("download".equals(op)){
                home.startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("application/octet-stream").putExtra(Intent.EXTRA_TITLE,request.getString("name")),PICK);
            }else run(null);
        }catch(Exception e){if(request!=null)error("无法打开文件选择器");else busy.set(false);}
    }
    void picked(int result,Intent data){
        if(request==null)return;
        if(result!=Activity.RESULT_OK||data==null||data.getData()==null){finish(new JSONObject());return;}
        run(data.getData());
    }
    private static String sha(byte[] b)throws Exception{
        return String.format(java.util.Locale.ROOT,"%064x",new java.math.BigInteger(1,MessageDigest.getInstance("SHA-256").digest(b)));
    }
    void run(Uri uri){
        new Thread(()->{
            try{
                Link l=Link.live;
                if(l==null||!home.prefs.contains("backup")){error("请先配对随身服务");return;}
                String op=request.getString("action");
                byte[] bytes=null;
                if("upload".equals(op)){
                    String name=null;
                    try(Cursor c=home.getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){
                        if(c!=null&&c.moveToFirst())name=c.getString(0);
                    }
                    if(name==null)throw new IOException();
                    try(InputStream in=home.getContentResolver().openInputStream(uri);ByteArrayOutputStream b=new ByteArrayOutputStream()){
                        byte[] page=new byte[32768];
                        for(int n;(n=in.read(page))!=-1;){
                            if(b.size()+n>LIMIT){error("文件不能超过 8 MB");return;}
                            b.write(page,0,n);
                        }
                        bytes=b.toByteArray();
                    }
                    request.put("name",name).put("size",bytes.length).put("sha",sha(bytes));
                }
                try(SSLSocket s=l.dial(home.prefs.getString("host",""),home.prefs.getString("backupPin",""),28445)){
                    s.setSoTimeout(85000);
                    request.put("type","drive").put("token",home.prefs.getString("backup",""));
                    OutputStream out=s.getOutputStream();
                    out.write((request.toString()+"\n").getBytes(StandardCharsets.UTF_8));
                    if(bytes!=null)out.write(bytes);
                    out.flush();
                    DataInputStream in=new DataInputStream(new BufferedInputStream(s.getInputStream()));
                    ByteArrayOutputStream line=new ByteArrayOutputStream();
                    for(int ch;(ch=in.read())!=10;){if(ch<0||line.size()>131072)throw new IOException();line.write(ch);}
                    JSONObject result=new JSONObject(line.toString("UTF-8"));
                    if(result.has("error")){finish(result);return;}
                    if(!"drive".equals(result.optString("type")))throw new IOException();
                    if("download".equals(op)){
                        int n=result.getInt("size");
                        if(n<1||n>LIMIT)throw new IOException();
                        bytes=new byte[n];in.readFully(bytes);
                        if(!sha(bytes).equals(result.getString("sha")))throw new IOException();
                        try(OutputStream disk=home.getContentResolver().openOutputStream(uri,"wt")){disk.write(bytes);}
                        result.put("saved",true);
                    }
                    finish(result);
                }
            }catch(Exception e){error("文件操作失败，请检查随身服务、文件权限和网络");}
        },"jarvis-file").start();
    }
}
