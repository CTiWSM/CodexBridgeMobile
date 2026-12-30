package io.github.ctiwsm.codexbridgemobile;
import android.app.Activity;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.webkit.*;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.JSONObject;

final class MainOutputs {
    static final int SAVE=1372;
    final MainActivity app;final WebView view;final String host;
    WebMessagePort port;
    volatile String current="";
    volatile HttpsURLConnection live;
    volatile boolean closed;
    File ready;
    MainOutputs(MainActivity a,WebView page,String server){
        app=a;view=page;host=server;
    }
    boolean trusted(){
        return !closed&&app.web==view&&port!=null&&MainActivity.PAGE.equals(view.getUrl());
    }
    void connect(){
        if(port!=null||!MainActivity.PAGE.equals(view.getUrl()))return;
        WebMessagePort[] channel=view.createWebMessageChannel();port=channel[0];
        port.setWebMessageCallback(new WebMessagePort.WebMessageCallback(){
            @Override public void onMessage(WebMessagePort p,WebMessage msg){
                if(p!=port||!trusted()||msg.getData()==null||msg.getData().length()>800)return;
                try{
                    JSONObject v=new JSONObject(msg.getData());String action=v.getString("action"),id=v.getString("id");
                    UUID.fromString(id);
                    if(action.equals("cancel")){if(current.equals(id))cancel();return;}
                    if(!app.live||!action.matches("open|save|share|quick")||!current.isEmpty()){post(id,"busy",0,0);return;}
                    String session=v.getString("session"),tid=v.getString("thread"),key=v.getString("key");
                    UUID.fromString(tid);
                    if(!session.matches("[a-zA-Z0-9_-]{32,120}")||!key.matches("[a-f0-9]{40}"))return;
                    String scope=v.optString("scope",""),ref=v.optString("ref","");
                    if(action.equals("quick")&&(!scope.matches("[a-f0-9]{64}")||!ref.matches("[a-f0-9]{40}")||
                            app.local==null||!app.local.accepts(scope))){
                        post(id,"denied",0,0);return;
                    }
                    current=id;app.pool.execute(()->download(id,tid,key,session,action,scope,ref));
                }catch(Exception ignored){}
            }
        },new Handler(Looper.getMainLooper()));
        view.postWebMessage(new WebMessage("BridgeMobile.Outputs.1",new WebMessagePort[]{channel[1]}),Uri.parse(MainActivity.ORIGIN));
    }
    void post(String id,String status,long done,long size){
        if(!trusted())return;
        try{
            JSONObject job=new JSONObject().put("id",id).put("status",status).put("done",done).put("size",size);
            port.postMessage(new WebMessage(job.toString()));
        }catch(Exception ignored){}
    }
    private void cancel(){
        String id=current;current="";
        HttpsURLConnection c=live;
        if(c!=null)app.pool.execute(c::disconnect);
        if(ready!=null){ready.delete();ready=null;}
        if(!id.isEmpty())post(id,"cancelled",0,0);
    }
    void close(){
        closed=true;cancel();
        if(port!=null){try{port.close();}catch(Exception ignored){}port=null;}
    }
    void download(String id,String tid,String key,String session,String action,String scope,String ref){
        File file=null;boolean complete=false;HttpsURLConnection c=null;
        String error="failed";
        try{
            MainShareProvider.clean(app);
            c=app.station.connection(host,"output");
            if(!current.equals(id)||closed)return;
            live=c;
            c.setInstanceFollowRedirects(false);c.setUseCaches(false);c.setDoOutput(true);c.setRequestMethod("POST");
            c.setConnectTimeout(10000);c.setReadTimeout(45000);
            c.setRequestProperty("Content-Type","application/json");
            c.setRequestProperty("Accept-Encoding","identity");c.setRequestProperty("X-Mobile","1");
            c.setRequestProperty("Cookie","__Host-CBMobile="+app.station.device(host));
            c.setRequestProperty("X-Session",session);
            byte[] req=new JSONObject().put("id",tid).put("key",key).put("mode","original").toString().getBytes(StandardCharsets.UTF_8);
            c.setFixedLengthStreamingMode(req.length);
            try(OutputStream out=c.getOutputStream()){out.write(req);}
            int code=c.getResponseCode();
            if(code!=200){
                error=code==401?"locked":"denied";
                try(InputStream input=c.getErrorStream()){
                    if(input!=null){
                        byte[] b=new byte[2048];int n=input.read(b);
                        String e=new JSONObject(new String(b,0,n,"UTF-8")).optString("error");
                        if(e.matches("OUTPUT_[A-Z_]+|PROTECTED|DENIED"))error=e;
                    }
                }catch(Exception ignored){}
                throw new IOException();
            }
            long size=c.getContentLengthLong();
            if(size<0||size>app.getCacheDir().getUsableSpace()-16777216L){error="space";throw new IOException();}
            String name=URLDecoder.decode(c.getHeaderField("X-Output-Name"),"UTF-8");
            file=MainShareProvider.make(app,name);
            long done=0,t=0;
            try(InputStream input=c.getInputStream();FileOutputStream out=new FileOutputStream(file)){
                byte[] buf=new byte[131072];int n;
                while((n=input.read(buf))!=-1){
                    if(closed||!current.equals(id)||done+n>size)throw new IOException();
                    out.write(buf,0,n);done+=n;
                    if(SystemClock.elapsedRealtime()-t>=170){
                        t=SystemClock.elapsedRealtime();long count=done;
                        app.runOnUiThread(()->{if(current.equals(id))post(id,"progress",count,size);});
                    }
                }
                if(done!=size)throw new IOException();
                out.getFD().sync();
            }
            if(action.equals("quick")){
                error="saveError";
                JSONObject saved=MainSaved.download(app,app.local,scope,file,tid,ref,()->!closed&&current.equals(id));
                app.runOnUiThread(()->{
                    if(!trusted()||!current.equals(id))return;
                    current="";
                    try{port.postMessage(new WebMessage(new JSONObject().put("id",id).put("status","downloaded").put("record",saved).toString()));}
                    catch(Exception ignored){}
                });
                return;
            }
            if(action.equals("open")||action.equals("share")){
                // Fail inside Bridge if the private provider cannot read back the exact file.
                error="OUTPUT_ACCESS";
                try(ParcelFileDescriptor fd=app.getContentResolver().openFileDescriptor(MainShareProvider.uri(file),"r")){
                    if(fd==null||fd.getStatSize()!=size)throw new IOException();
                }
            }
            complete=true;
            File result=file;
            app.runOnUiThread(()->deliver(id,result,action));
        }catch(Exception e){
            if(e instanceof IOException&&"failed".equals(error)&&c!=null&&app.station!=null)app.station.failed(host,c);
            String message=error;
            app.runOnUiThread(()->{if(current.equals(id)){current="";post(id,message,0,0);}});
        }finally{
            if(c!=null)c.disconnect();
            if(live==c)live=null;
            if(!complete&&file!=null)file.delete();
        }
    }
    private void deliver(String id,File file,String action){
        if(!trusted()||!app.live||!current.equals(id)){
            file.delete();if(current.equals(id)){current="";post(id,"cancelled",0,0);}return;
        }
        String type=MainShareProvider.mime(file.getName());
        try{
            if(action.equals("save")){
                ready=file;post(id,"saving",file.length(),file.length());
                Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(type).putExtra(Intent.EXTRA_TITLE,file.getName());
                app.startActivityForResult(i,SAVE);return;
            }
            Uri uri=MainShareProvider.uri(file);
            Intent i;
            if(action.equals("share")){
                i=new Intent(Intent.ACTION_SEND).setType(type).putExtra(Intent.EXTRA_STREAM,uri);
            }else i=new Intent(Intent.ACTION_VIEW).setDataAndType(uri,type);
            i.setClipData(ClipData.newUri(app.getContentResolver(),file.getName(),uri));
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            Intent chooser=Intent.createChooser(i,action.equals("open")?app.t("Open file","打开文件"):app.t("Share file","分享文件"));
            app.startActivity(chooser);
            current="";post(id,"done",file.length(),file.length());
        }catch(Exception e){file.delete();current="";ready=null;post(id,"noapp",0,0);}
    }
    void receive(int result,Intent data){
        File file=ready;ready=null;
        if(file==null)return;
        String id=current;
        Uri target=data==null?null:data.getData();
        if(result!=Activity.RESULT_OK||target==null||!"content".equals(target.getScheme())||
           MainShareProvider.AUTH.equals(target.getAuthority())||MainCameraProvider.AUTH.equals(target.getAuthority())){
            file.delete();current="";post(id,"cancelled",0,0);return;
        }
        app.pool.execute(()->{
            boolean ok=false;
            try(InputStream in=new FileInputStream(file);OutputStream out=app.getContentResolver().openOutputStream(target,"w")){
                if(out==null)throw new IOException();
                byte[] b=new byte[131072];int n;while((n=in.read(b))!=-1)out.write(b,0,n);
                out.flush();ok=true;
            }catch(Exception e){ok=false;}
            file.delete();String state=ok?"saved":"failed";
            app.runOnUiThread(()->{
                if(current.equals(id)){current="";post(id,state,0,0);}
                if(!app.isDestroyed())app.show(state.equals("saved")?app.t("File saved","文件已保存"):app.t("Could not save the file. Try again.","保存失败，请重试"));
            });
        });
    }
}
