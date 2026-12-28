package io.avids.jarvis;
import android.service.notification.*;
import android.app.Notification;
import android.content.SharedPreferences;
import java.util.Arrays;

public final class Notices extends NotificationListenerService {
    @Override public void onNotificationPosted(StatusBarNotification n){
        SharedPreferences p=getSharedPreferences("mobile",MODE_PRIVATE);
        String pkg=n.getPackageName();
        if(pkg.equals(getPackageName())||!Arrays.asList(p.getString("noticeApps","").split(",")).contains(pkg))return;
        Notification item=n.getNotification();
        if(item==null||item.extras==null||item.visibility==Notification.VISIBILITY_SECRET||n.isOngoing()||
          (item.flags&Notification.FLAG_GROUP_SUMMARY)!=0)return;
        CharSequence title=item.extras.getCharSequence(Notification.EXTRA_TITLE,"");
        CharSequence text=item.extras.getCharSequence(Notification.EXTRA_TEXT,"");
        if(text.length()==0||System.currentTimeMillis()-n.getPostTime()>60000)return;
        Inputs.send(p,"notice",pkg+" · "+title+" · "+text);
    }
}
