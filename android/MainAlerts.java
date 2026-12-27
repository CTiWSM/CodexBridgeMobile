package io.github.ctiwsm.codexbridgemobile;

import android.app.*;
import android.content.*;
import android.os.IBinder;
import android.os.Build;
import java.io.*;
import java.net.URL;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicInteger;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;

/** Opt-in foreground service. The token only reads status changes, never messages or actions. */
public final class MainAlerts extends Service {
    public static final String OPEN="io.github.ctiwsm.codexbridgemobile.OPEN_NOTICE";
    static volatile boolean active=false;
    static final String SERVICE="cbm_private_monitor",EVENTS="cbm_private_events";
    private final AtomicInteger version=new AtomicInteger();
    private volatile HttpsURLConnection current;
    private volatile Thread worker;
    private NotificationManager manager;
    private SharedPreferences prefs;
    private PendingIntent intent(String id){
        Intent view=new Intent(this,MainActivity.class).setAction(OPEN).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
        if(!id.isEmpty())view.putExtra("thread",id);
        return PendingIntent.getActivity(this,id.hashCode(),view,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
    }
    private Notification status(String text){
        Intent stop=new Intent(this,MainAlerts.class).setAction("stop");
        return new Notification.Builder(this,SERVICE).setSmallIcon(android.R.drawable.stat_notify_chat)
            .setContentTitle(Station.text(this,"Codex Bridge · Task alerts","Codex Bridge · 任务提醒")).setContentText(text)
            .setContentIntent(intent("")).setOngoing(true).setOnlyAlertOnce(true)
            .setVisibility(Notification.VISIBILITY_SECRET).setShowWhen(false)
            .addAction(new Notification.Action.Builder(null,Station.text(this,"Stop alerts","停止提醒"),
                PendingIntent.getService(this,9,stop,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT)).build()).build();
    }
    @Override public void onCreate(){
        super.onCreate();manager=getSystemService(NotificationManager.class);
        prefs=getSharedPreferences("community-state",MODE_PRIVATE);
        NotificationChannel live=new NotificationChannel(SERVICE,Station.text(this,"Task monitoring","任务提醒连接"),NotificationManager.IMPORTANCE_LOW);
        live.setShowBadge(false);manager.createNotificationChannel(live);
        NotificationChannel events=new NotificationChannel(EVENTS,Station.text(this,"Task updates and issues","任务完成与异常"),NotificationManager.IMPORTANCE_DEFAULT);
        events.setLockscreenVisibility(Notification.VISIBILITY_SECRET);manager.createNotificationChannel(events);
    }
    @Override public int onStartCommand(Intent req,int flags,int startId){
        if(req==null||"stop".equals(req.getAction())){
            prefs.edit().putBoolean("alerts",false).apply();stopSelf();return START_NOT_STICKY;
        }
        String ticket=req.getStringExtra("watch");
        if(ticket==null||!ticket.matches("[a-zA-Z0-9_-]{43}")){stopSelf();return START_NOT_STICKY;}
        startForeground(133,status(Station.text(this,"Connecting to your PC…","正在连接工作站…")));active=true;
        int generation=version.incrementAndGet();
        interrupt();
        int start=req.getIntExtra("route",0);
        worker=new Thread(()->monitor(ticket,start,generation,startId),"Bridge private status");
        worker.start();return START_NOT_STICKY;
    }
    private void interrupt(){
        Thread old=worker;if(old!=null)old.interrupt();
        HttpsURLConnection c=current;
        if(c!=null)new Thread(c::disconnect,"Stop status request").start();
    }
    @Override public IBinder onBind(Intent i){return null;}
    @Override public void onDestroy(){
        active=false;version.incrementAndGet();interrupt();
        stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();
    }
    private boolean valid(int v){return version.get()==v&&!Thread.currentThread().isInterrupted();}
    private static String alias(String value)throws Exception{
        return android.util.Base64.encodeToString(MessageDigest.getInstance("SHA-256").digest(value.getBytes("UTF-8")),10);
    }
    private void changes(JSONObject data)throws Exception{
        if(data.optBoolean("stale"))return;
        JSONArray records=data.getJSONArray("items");
        SharedPreferences seen=getSharedPreferences("cbm_notice_receipts",MODE_PRIVATE);
        SharedPreferences.Editor out=seen.edit();
        for(int i=0;i<records.length();i++){
            JSONObject record=records.getJSONObject(i);String id=record.getString("id");
            if(!id.matches("[0-9a-f-]{36}"))continue;
            String k=alias(id),reply=record.optString("reply"),problem=record.optString("problem");
            String issue=problem.isEmpty()?"":record.optString("event")+"|"+problem;
            String last=seen.getString(k,null),previous=seen.getString(k+"_p","");
            boolean question="question".equals(problem);
            boolean failed=(last!=null||question)&&!issue.isEmpty()&&!previous.equals(issue);
            if(!question&&previous.endsWith("|question"))manager.cancel(k,322);
            boolean done=last!=null&&!reply.isEmpty()&&!reply.equals(last);
            out.putString(k,reply).putString(k+"_p",issue);
            if(!done&&!failed)continue;
            boolean urgent=failed&&prefs.getBoolean("urgent",true);
            if(!urgent&&(!done||!prefs.getBoolean("completion",true)))continue;
            String title=urgent?(question?Station.text(this,"New question","有新问题待回答"):Station.text(this,"Task needs attention","任务需要处理")):Station.text(this,"Task completed","任务已完成");
            Notification notice=new Notification.Builder(this,EVENTS).setSmallIcon(android.R.drawable.stat_notify_chat)
              .setContentTitle("Codex Bridge · "+title).setContentText(urgent&&question?Station.text(this,"Unlock to see the options","解锁后查看问题和选项"):Station.text(this,"Tap to open this chat","点按查看对应对话"))
              .setVisibility(Notification.VISIBILITY_SECRET).setAutoCancel(true).setContentIntent(intent(id)).build();
            manager.notify(k,urgent&&question?322:321,notice);
        }
        out.apply();
    }
    private JSONObject poll(Station station,String host,String ticket,String known,int generation)throws Exception{
        String origin="https://"+host;
        HttpsURLConnection c=station.connection(host,"notices/poll");
        current=c;
        try{
            if(!valid(generation))throw new InterruptedException();
            c.setInstanceFollowRedirects(false);c.setDoOutput(true);c.setUseCaches(false);
            c.setConnectTimeout(4800);c.setReadTimeout(65000);
            c.setRequestMethod("POST");c.setRequestProperty("Content-Type","application/json");
            c.setRequestProperty("Origin",origin);c.setRequestProperty("X-Mobile","1");
            c.setRequestProperty("X-Notice",ticket);c.setRequestProperty("X-Known",known);
            c.setRequestProperty("Cookie","__Host-CBMobile="+station.device(host));
            c.setFixedLengthStreamingMode(2);
            try(OutputStream o=c.getOutputStream()){o.write(new byte[]{123,125});}
            if(c.getResponseCode()==401)return null;
            if(c.getResponseCode()!=200)throw new IOException();
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[4096];int n;
                while((n=in.read(buf))!=-1){if(out.size()+n>524288)throw new IOException();out.write(buf,0,n);}
                return new JSONObject(out.toString("UTF-8"));
            }
        }finally{if(current==c)current=null;c.disconnect();}
    }
    private void monitor(String ticket,int route,int gen,int startId){
        Station station;
        try{station=new Station(getSharedPreferences(Station.PREF,0).getString("routes",null),false);}
        catch(Exception ex){stopSelf(startId);return;}
        String[] hosts=station.hosts;
        String known="",label="";int failures=0;
        while(valid(gen)){
            boolean success=false;
            for(int j=0;j<hosts.length&&valid(gen);j++){
                int r=(route+j)%hosts.length;

                try{
                    JSONObject resp=poll(station,hosts[r],ticket,known,gen);
                    if(!valid(gen))return;
                    if(resp==null){stopSelf(startId);return;}
                    changes(resp);known=resp.getString("key");success=true;route=r;break;
                }catch(Exception ignored){}
            }
            if(!valid(gen))break;
            failures=success?0:Math.min(6,failures+1);
            String next=success?Station.text(this,"Status only · Tap to open Bridge","仅同步任务状态 · 点击返回 Bridge"):Station.text(this,"Disconnected · Reconnecting","连接中断 · 正在自动重连");
            if(!label.equals(next)){manager.notify(133,status(next));label=next;}
            try{Thread.sleep(success?3000L:Math.min(120000L,4000L<<failures));}catch(InterruptedException e){break;}
        }
    }
}
