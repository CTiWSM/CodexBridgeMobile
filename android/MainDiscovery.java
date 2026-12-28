package io.github.ctiwsm.codexbridgemobile;

import android.content.Context;
import android.net.*;
import android.net.nsd.*;
import android.os.Build;
import android.os.SystemClock;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;

/** An advertisement suggests an address, never a trust anchor, redirect, port or URL. */
final class MainDiscovery {
    static final String TYPE="_codexbridge._tcp.";
    static String tag(String pin,String label)throws Exception {
        byte[] b=("dns-sd-v1|"+pin+"|"+label).getBytes(StandardCharsets.US_ASCII);
        return "cbm-"+Station.hex(MessageDigest.getInstance("SHA-256").digest(b)).substring(0,24);
    }
    private static int numeric(InetAddress ip){
        byte[] b=ip.getAddress();
        return (b[0]&255)<<24|(b[1]&255)<<16|(b[2]&255)<<8|(b[3]&255);
    }
    static Network wifi(Context app,String ip){
        try{
            if(ip!=null&&!Station.privateAddress(ip+":18463",false))return null;
            int wanted=ip==null?0:numeric(InetAddress.getByName(ip));
            ConnectivityManager cm=app.getSystemService(ConnectivityManager.class);
            for(Network n:cm.getAllNetworks()){
                NetworkCapabilities caps=cm.getNetworkCapabilities(n);
                if(caps==null||!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                   ||!caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN))continue;
                LinkProperties props=cm.getLinkProperties(n);if(props==null)continue;
                for(LinkAddress item:props.getLinkAddresses()){
                    InetAddress a=item.getAddress();int bits=item.getPrefixLength();
                    if(!(a instanceof Inet4Address)||bits<8||bits>30||!Station.privateAddress(a.getHostAddress()+":18463",false))continue;
                    int own=numeric(a),mask=-1<<(32-bits);
                    if(ip==null||((wanted^own)&mask)==0&&wanted!=own&&(wanted&~mask)!=0&&(wanted&~mask)!=~mask)return n;
                }
            }
        }catch(Exception ignored){}
        return null;
    }
    private static final ExecutorService worker=Executors.newSingleThreadExecutor(r->{
        Thread t=new Thread(r,"Bridge LAN discovery");t.setDaemon(true);return t;});
    private Future<Map<String,String>> pending;
    private long started;
    private synchronized Future<Map<String,String>> start(Context app,Set<String> names){
        if(pending==null||pending.isDone()&&SystemClock.elapsedRealtime()-started>6500){
            started=SystemClock.elapsedRealtime();
            pending=worker.submit(()->scan(app,names));
        }
        return pending;
    }
    String find(Context app,Set<String> names,String tag){
        try{return start(app,names).get(6000,TimeUnit.MILLISECONDS).get(tag);}
        catch(Exception ignored){return null;}
    }
    private static Map<String,String> scan(Context app,Set<String> names){
        Network local=wifi(app,null);
        Map<String,String> result=new ConcurrentHashMap<>();
        if(local==null)return result;
        NsdManager mgr=app.getSystemService(NsdManager.class);
        BlockingQueue<NsdServiceInfo> queue=new ArrayBlockingQueue<>(12);
        NsdManager.DiscoveryListener listener=new NsdManager.DiscoveryListener(){
            public void onStartDiscoveryFailed(String t,int code){}
            public void onStopDiscoveryFailed(String t,int code){}
            public void onDiscoveryStarted(String t){}
            public void onDiscoveryStopped(String t){}
            public void onServiceLost(NsdServiceInfo item){}
            public void onServiceFound(NsdServiceInfo item){
                if(names.contains(item.getServiceName().toLowerCase(Locale.ROOT)))queue.offer(item);
            }
        };
        try{
            if(Build.VERSION.SDK_INT>=33)mgr.discoverServices(TYPE,NsdManager.PROTOCOL_DNS_SD,local,app.getMainExecutor(),listener);
            else mgr.discoverServices(TYPE,NsdManager.PROTOCOL_DNS_SD,listener);
            long end=SystemClock.elapsedRealtime()+4300;
            while(SystemClock.elapsedRealtime()<end&&result.size()<names.size()){
                NsdServiceInfo entry=queue.poll(Math.max(1,end-SystemClock.elapsedRealtime()),TimeUnit.MILLISECONDS);
                if(entry==null)break;
                String key=entry.getServiceName().toLowerCase(Locale.ROOT);
                if(result.containsKey(key))continue;
                CountDownLatch done=new CountDownLatch(1);
                mgr.resolveService(entry,new NsdManager.ResolveListener(){
                    public void onResolveFailed(NsdServiceInfo i,int error){done.countDown();}
                    public void onServiceResolved(NsdServiceInfo i){
                        try{
                            if(i.getPort()!=18463||!key.equalsIgnoreCase(i.getServiceName()))return;
                            List<InetAddress> addresses=Build.VERSION.SDK_INT>=34?i.getHostAddresses():Collections.singletonList(i.getHost());
                            for(InetAddress a:addresses)if(a instanceof Inet4Address&&local.equals(wifi(app,a.getHostAddress()))){
                                result.put(key,a.getHostAddress());break;
                            }
                        }finally{done.countDown();}
                    }
                });
                done.await(1300,TimeUnit.MILLISECONDS);
                if(!result.isEmpty())end=Math.min(end,SystemClock.elapsedRealtime()+450);
            }
        }catch(Exception ignored){}
        finally{try{mgr.stopServiceDiscovery(listener);}catch(Exception ignored){}}
        return new HashMap<>(result);
    }
}
