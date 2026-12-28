package io.avids.jarvis;
import android.accessibilityservice.*;
import android.app.AlertDialog;
import android.content.Intent;
import android.view.WindowManager;
import android.view.accessibility.*;

public final class ScreenHelp extends AccessibilityService{
    public void onAccessibilityEvent(AccessibilityEvent ignored){}
    static volatile ScreenHelp active;
    private int generation;
    public void onInterrupt(){generation++;}
    @Override public void onDestroy(){generation++;if(active==this)active=null;super.onDestroy();}
    static boolean blocked(String pkg){
        return pkg.toLowerCase(java.util.Locale.ROOT).matches(".*(systemui|settings|password|authenticator|wallet|bank|payment|alipay|keyguard|permissioncontroller|installer|security|keychain|permissionmanager).*");
    }
    interface Receipt{void done(boolean ok,String text);}
    void navigate(String pkg,String section,int count,Receipt receipt){
        final int run=++generation;
        android.os.Handler main=new android.os.Handler(getMainLooper());
        final long end=android.os.SystemClock.elapsedRealtime()+8000;
        main.postDelayed(new Runnable(){
            boolean opened,selected="不切换".equals(section);
            int moved;
            public void run(){
                if(active!=ScreenHelp.this||generation!=run||android.os.SystemClock.elapsedRealtime()>end||
                   blocked(pkg)||getSystemService(android.app.KeyguardManager.class).isKeyguardLocked()){
                    receipt.done(false,"导航中止或超时，已下翻 "+moved+" 页");return;
                }
                try{
                    AccessibilityNodeInfo root=getRootInActiveWindow();
                    if(root==null||!pkg.contentEquals(String.valueOf(root.getPackageName()))){
                        if(opened){receipt.done(false,"目标窗口已变化，导航中止");return;}
                        main.postDelayed(this,250);return;
                    }
                    opened=true;
                    if(!selected){
                        java.util.ArrayList<AccessibilityNodeInfo> nodes=new java.util.ArrayList<>();
                        find(root,pkg,section,nodes,new int[]{0});
                        if(nodes.isEmpty()){main.postDelayed(this,300);return;}
                        if(nodes.size()!=1){receipt.done(false,"栏目有多个匹配，未点击");return;}
                        AccessibilityNodeInfo item=nodes.get(0);
                        if(!item.isSelected()&&!item.performAction(AccessibilityNodeInfo.ACTION_CLICK)){
                            receipt.done(false,"目标栏目不可操作");return;
                        }
                        selected=true;
                        main.postDelayed(this,700);return;
                    }
                    if(moved<count){
                        if(!inspect(root,new StringBuilder(),1,new int[]{0})){
                            receipt.done(false,"页面不可继续滚动，已下翻 "+moved+" 页");return;
                        }
                        moved++;main.postDelayed(this,620);return;
                    }
                    receipt.done(true,"已核对目标应用，导航动作已受理，下翻 "+moved+" 页");
                }catch(RuntimeException ex){receipt.done(false,"页面已失效，导航中止");}
            }
        },550);
    }
    private void find(AccessibilityNodeInfo node,String pkg,String section,java.util.List<AccessibilityNodeInfo> hits,int[] count){
        if(node==null||count[0]++>180||!node.isVisibleToUser()||!node.isEnabled()||node.isPassword()||node.isEditable()||
            !pkg.equals(String.valueOf(node.getPackageName())))return;
        if(node.isClickable()&&!node.isCheckable()&&
            (section.equals(String.valueOf(node.getText()))||section.equals(String.valueOf(node.getContentDescription()))))hits.add(node);
        for(int i=0;i<node.getChildCount()&&hits.size()<2;i++)find(node.getChild(i),pkg,section,hits,count);
    }
    @Override protected void onServiceConnected(){
        super.onServiceConnected();active=this;
        getAccessibilityButtonController().registerAccessibilityButtonCallback(new AccessibilityButtonController.AccessibilityButtonCallback(){
            @Override public void onClicked(AccessibilityButtonController c){menu();}
        });
    }
    void menu(){
        if(getSystemService(android.app.KeyguardManager.class).isKeyguardLocked())return;
        AccessibilityNodeInfo root=getRootInActiveWindow();
        if(root==null)return;
        String pkg=String.valueOf(root.getPackageName()).toLowerCase(java.util.Locale.ROOT);
        if(blocked(pkg))return;
        AlertDialog box=new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert)
            .setTitle("Jarvis · 当前应用")
            .setItems(new String[]{"预览可见文字","向下一页","向上一页","返回"},(d,which)->{
                if(which==3){performGlobalAction(GLOBAL_ACTION_BACK);return;}
                StringBuilder b=new StringBuilder();
                inspect(root,b,which,new int[]{0});
                if(which==0&&b.length()>0){
                    Intent i=new Intent(this,Home.class).setAction(Intent.ACTION_SEND).setType("text/plain")
                        .putExtra(Intent.EXTRA_TEXT,b.toString()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_SINGLE_TOP);
                    startActivity(i);
                }
            }).setNegativeButton("取消",null).create();
        box.getWindow().setType(WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY);
        box.show();
    }
    boolean inspect(AccessibilityNodeInfo n,StringBuilder b,int action,int[] count){
        if(n==null||n.isPassword()||n.isEditable()||!n.isVisibleToUser()||count[0]++>160)return false;
        if(action!=0&&n.isScrollable()&&n.performAction(action==1?AccessibilityNodeInfo.ACTION_SCROLL_FORWARD:AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD))return true;
        if(action==0&&n.getText()!=null){
            String text=Inputs.cut(n.getText().toString());
            if(!text.isEmpty())b.append(text).append(' ');
        }
        for(int i=0;i<n.getChildCount()&&b.length()<240&&count[0]<=160;i++)
            if(inspect(n.getChild(i),b,action,count))return true;
        return false;
    }
}
