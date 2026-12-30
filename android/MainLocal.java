package io.github.ctiwsm.codexbridgemobile;

import android.Manifest;
import android.app.NotificationManager;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.*;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.webkit.*;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONObject;

/** Local state is scoped by a Windows-approved device group, not by LAN IP. */
final class MainLocal {
    private static final String ALIAS="BridgeMobile.personalState.v1";
    private static final ExecutorService IO=Executors.newSingleThreadExecutor();
    private final MainActivity app;
    private final WebView page;
    private final String host;
    private volatile WebMessagePort port;
    private int permissionId;
    private volatile String channel="";
    boolean accepts(String scope){return !scope.isEmpty()&&scope.equals(channel)&&port!=null;}
    private boolean ready;
    MainLocal(MainActivity app,WebView page,String host){this.app=app;this.page=page;this.host=host;}
    private boolean valid(){return app.web==page&&port!=null&&MainActivity.PAGE.equals(page.getUrl());}
    static synchronized SecretKey localKey()throws Exception{
        KeyStore keys=KeyStore.getInstance("AndroidKeyStore");
        keys.load(null);
        if(!keys.containsAlias(ALIAS)){
            KeyGenerator g=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
            g.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            return g.generateKey();
        }
        return (SecretKey)keys.getKey(ALIAS,null);
    }
    String vault(String op,String scope,String value)throws Exception{
        SharedPreferences vault=app.getSharedPreferences("local_cipher_v1",Context.MODE_PRIVATE);
        if("clear".equals(op)){
            if(!vault.edit().remove(scope).commit())throw new java.io.IOException();
            return "{}";
        }
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        byte[] aad=scope.getBytes(StandardCharsets.US_ASCII);
        if("load".equals(op)){
            String stored=vault.getString(scope,"");
            if(stored.isEmpty())return "{}";
            byte[] data=Base64.decode(stored,Base64.NO_WRAP);
            cipher.init(Cipher.DECRYPT_MODE,localKey(),new GCMParameterSpec(128,data,0,12));
            cipher.updateAAD(aad);
            return new String(cipher.doFinal(data,12,data.length-12),StandardCharsets.UTF_8);
        }
        if(!"save".equals(op)||value.length()>640000)throw new SecurityException();
        cipher.init(Cipher.ENCRYPT_MODE,localKey());cipher.updateAAD(aad);
        byte[] iv=cipher.getIV(),payload=cipher.doFinal(value.getBytes(StandardCharsets.UTF_8));
        if(iv.length!=12)throw new SecurityException();
        byte[] all=new byte[12+payload.length];
        System.arraycopy(iv,0,all,0,12);System.arraycopy(payload,0,all,12,payload.length);
        if(!vault.edit().putString(scope,Base64.encodeToString(all,Base64.NO_WRAP)).commit())throw new java.io.IOException();
        return "{}";
    }
    private void answer(int id,boolean ok,String raw){
        if(!valid())return;
        try{
            JSONObject result=new JSONObject().put("id",id).put("ok",ok).put("value",raw);
            port.postMessage(new WebMessage(result.toString()));
        }catch(Exception ignored){}
    }
    private boolean permission(){
        return (Build.VERSION.SDK_INT<33||app.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)==PackageManager.PERMISSION_GRANTED)
            &&app.getSystemService(NotificationManager.class).areNotificationsEnabled();
    }
    void permissionResult(boolean granted){
        if(permissionId!=0)answer(permissionId,granted&&permission(),"{}");permissionId=0;
    }
    void jump(){
        if(!valid()||!ready||app.pendingJump.isEmpty())return;
        try{
            port.postMessage(new WebMessage(new JSONObject().put("jump",app.pendingJump).toString()));
            app.pendingJump="";
        }catch(Exception ignored){}
    }
    void connect(){
        if(port!=null||!MainActivity.PAGE.equals(page.getUrl()))return;
        WebMessagePort[] pair=page.createWebMessageChannel();
        port=pair[0];
        port.setWebMessageCallback(new WebMessagePort.WebMessageCallback(){
            @Override public void onMessage(WebMessagePort p,WebMessage msg){
                if(!valid()||p!=port||msg.getData()==null||msg.getData().length()>810000)return;
                int rid=0;
                try{
                    JSONObject req=new JSONObject(msg.getData());
                    final int id=req.getInt("id");rid=id;
                    String op=req.getString("op");
                    SharedPreferences prefs=app.prefs();
                    if("load".equals(op)||"save".equals(op)||"clear".equals(op)){
                        String scope=req.getString("scope");
                        if(!scope.matches("[0-9a-f]{64}"))throw new SecurityException();
                        if("load".equals(op))channel=scope;
                        if(!scope.equals(channel))throw new SecurityException();
                        String raw=req.optString("data","{}");
                        IO.execute(()->{
                            try{
                                String data=vault(op,scope,raw);
                                app.runOnUiThread(()->answer(id,true,data));
                            }catch(Exception err){app.runOnUiThread(()->answer(id,false,"{}"));}
                        });
                        return;
                    }
                    if(op.matches("savedList|savedOpen|savedShare|savedForget")){
                        String group=req.getString("scope"),token=req.optString("token","");
                        if(!accepts(group))throw new SecurityException();
                        IO.execute(()->{
                            try{
                                JSONObject row=MainSaved.lookup(app,MainLocal.this,group,op,token);
                                app.runOnUiThread(()->{
                                    if(!valid()||!accepts(group))return;
                                    try{
                                        if(op.equals("savedOpen")||op.equals("savedShare")){
                                            if(!app.live||!app.hasWindowFocus())throw new SecurityException();
                                            MainSaved.launch(app,row,op.equals("savedShare"));
                                            answer(id,true,"{}");
                                        }else answer(id,true,row.toString());
                                    }catch(Exception e){answer(id,false,"{}");}
                                });
                            }catch(Exception e){app.runOnUiThread(()->answer(id,false,"{}"));}
                        });
                        return;
                    }
                    if(op.startsWith("box")){
                        String group=req.getString("scope");
                        if(channel.isEmpty()||!channel.equals(group))throw new SecurityException();
                        if("boxClipboard".equals(op)){
                            // Only requested by the foreground user's paste button. No listener.
                            if(!app.live||!app.hasWindowFocus()||!page.isShown())throw new SecurityException();
                            ClipData clip=app.getSystemService(ClipboardManager.class).getPrimaryClip();
                            if(clip==null||clip.getItemCount()>10)throw new SecurityException();
                            java.util.LinkedHashSet<Uri> files=new java.util.LinkedHashSet<>();
                            StringBuilder text=new StringBuilder();
                            for(int i=0;i<clip.getItemCount();i++){
                                ClipData.Item item=clip.getItemAt(i);
                                if(item.getUri()!=null){files.add(item.getUri());continue;}
                                if(item.getText()!=null){
                                    if(text.length()>0)text.append('\n');
                                    text.append(item.getText());
                                }
                            }
                            if(text.length()>16000||text.indexOf("\0")>=0)throw new SecurityException();
                            if(files.isEmpty()){
                                answer(id,true,new JSONObject().put("text",text.toString()).toString());return;
                            }
                            String ticket=java.util.UUID.randomUUID().toString();
                            IO.execute(()->{
                                try{
                                    MainBox.receive(app,text.toString(),files,ticket);
                                    String value=new JSONObject().put("ticket",ticket).toString();
                                    app.runOnUiThread(()->answer(id,true,value));
                                }catch(Exception err){app.runOnUiThread(()->answer(id,false,"{}"));}
                            });
                            return;
                        }
                        IO.execute(()->{
                            try{
                                String data;
                                if("boxLoad".equals(op)||"boxSave".equals(op))
                                    data=vault("boxLoad".equals(op)?"load":"save","outgoing."+group,req.optString("data","{}"));
                                else data=MainBox.act(app,group,req).toString();
                                app.runOnUiThread(()->answer(id,true,data));
                            }catch(Exception err){app.runOnUiThread(()->answer(id,false,"{}"));}
                        });
                        return;
                    }
                    if("prefs".equals(op)){
                        JSONObject data=new JSONObject().put("auto",prefs.getBoolean("auto",true)).put("alerts",prefs.getBoolean("alerts",false))
                             .put("allowed",permission()).put("active",MainAlerts.active)
                             .put("completion",prefs.getBoolean("completion",true)).put("urgent",prefs.getBoolean("urgent",true))
                             .put("target",app.pendingJump);
                        app.pendingJump="";ready=true;answer(id,true,data.toString());return;
                    }
                    if("routes".equals(op)){answer(id,true,"{}");app.navigation.back();return;}
                    if("option".equals(op)){
                        String key=req.getString("key");
                        if(!key.matches("auto|completion|urgent"))throw new SecurityException();
                        prefs.edit().putBoolean(key,req.getBoolean("enabled")).apply();answer(id,true,"{}");return;
                    }
                    if("permission".equals(op)){
                        if(!app.live)throw new SecurityException();
                        if(!permission()&&Build.VERSION.SDK_INT>=33){
                            permissionId=id;
                            app.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},133);return;
                        }
                        answer(id,permission(),"{}");return;
                    }
                    if("stop".equals(op)){
                        prefs.edit().putBoolean("alerts",false).apply();
                        app.stopService(new Intent(app,MainAlerts.class));answer(id,true,"{}");return;
                    }
                    if("watch".equals(op)&&app.live&&permission()){
                        String token=req.getString("token");
                        if(!token.matches("[a-zA-Z0-9_-]{43}"))throw new SecurityException();
                        app.startForegroundService(new Intent(app,MainAlerts.class).putExtra("watch",token).putExtra("route",app.currentRoute));
                        prefs.edit().putBoolean("alerts",true).apply();answer(id,true,"{}");return;
                    }
                }catch(Exception ignored){}
                if(rid>0)answer(rid,false,"{}");
            }
        },new Handler(Looper.getMainLooper()));
        page.postWebMessage(new WebMessage("BridgeMobile.Personal.1",new WebMessagePort[]{pair[1]}),Uri.parse(MainActivity.ORIGIN));
    }
    void close(){
        channel="";
        if(port!=null){try{port.close();}catch(Exception ignored){}port=null;}
    }
}
