package io.github.ctiwsm.codexbridgemobile;

import android.webkit.*;
import android.net.Uri;
import android.os.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.*;

/** A single, origin-bound message channel for the bundled interface. No file or URL RPC. */
final class MainTransport {
    private final MainActivity app;
    private final WebView view;
    private final Station station;
    private final String host;
    private WebMessagePort port;
    private final AtomicInteger inflight=new AtomicInteger();
    MainTransport(MainActivity a, WebView v, Station s,String h){app=a;view=v;station=s;host=h;}
    boolean valid(){return app.web==view&&port!=null&&MainActivity.PAGE.equals(view.getUrl());}
    void connect(){
        if(port!=null||!MainActivity.PAGE.equals(view.getUrl()))return;
        WebMessagePort[] pair=view.createWebMessageChannel();
        port=pair[0];
        port.setWebMessageCallback(new WebMessagePort.WebMessageCallback(){
            @Override public void onMessage(WebMessagePort from,WebMessage message){
                if(!valid()||port!=from||message.getData()==null||message.getData().length()>680000)return;
                try{
                    JSONObject job=new JSONObject(message.getData());
                    int id=job.getInt("id");String method=job.getString("method");
                    if(!Station.METHODS.contains(method)||inflight.get()>=8)return;
                    inflight.incrementAndGet();
                    app.pool.execute(()->{
                        String result;
                        try{
                            JSONObject r=station.call(host,method,job.optString("session",""),job.getString("body"),job.optJSONObject("chunk"),false);
                            if(method.equals("login")&&r.getInt("code")==200)station.save(app);
                            result=r.toString();
                        }catch(Exception e){result="{\"code\":503,\"data\":{\"error\":\"NETWORK\"}}";}
                        finally{inflight.decrementAndGet();}
                        String data=result;
                        app.runOnUiThread(()->{
                            if(!valid())return;
                            try{
                                for(int i=0;i<data.length();){
                                    int end=Math.min(data.length(),i+96000);
                                    if(end<data.length()&&Character.isHighSurrogate(data.charAt(end-1)))end--;
                                    JSONObject packet=new JSONObject().put("id",id).put("text",data.substring(i,end)).put("last",end==data.length());
                                    port.postMessage(new WebMessage(packet.toString()));i=end;
                                }
                            }catch(Exception ignored){}
                        });
                    });
                }catch(Exception ignored){}
            }
        },new Handler(Looper.getMainLooper()));
        view.postWebMessage(new WebMessage("CBM.Transport.1",new WebMessagePort[]{pair[1]}),Uri.parse(MainActivity.ORIGIN));
    }
    void close(){if(port!=null){try{port.close();}catch(Exception ignored){}port=null;}}
}
