package io.avids.jarvis;
import android.content.*;

public class Boot extends BroadcastReceiver {
    public void onReceive(Context c, Intent i) {
        if(!Intent.ACTION_BOOT_COMPLETED.equals(i.getAction()) &&
           !Intent.ACTION_MY_PACKAGE_REPLACED.equals(i.getAction())) return;
        SharedPreferences p=c.getSharedPreferences("mobile",Context.MODE_PRIVATE);
        if(p.contains("token")&&!p.getBoolean("paused",false)) {
            try { c.startForegroundService(new Intent(c,Link.class)); }
            catch(RuntimeException denied) { /* Launching the app reconnects when restricted. */ }
        }
    }
}
