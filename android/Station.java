package io.github.ctiwsm.codexbridgemobile;

import android.content.Context;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.*;
import java.util.*;
import java.net.*;
import javax.net.ssl.*;
import org.json.*;

/** The QR provides a one-time enrollment capability and a pin for exactly one workstation. */
final class Station {
    static final String PREF="workstation";
    static String text(Context app,String en,String zh){
        String lang=app.getSharedPreferences(PREF,0).getString("lang","auto");
        return "zh".equals(lang)||"auto".equals(lang)&&"zh".equals(Locale.getDefault().getLanguage())?zh:en;
    }
    final String pin;
    final String[] names,hosts;
    final boolean[] vpn;
    private volatile String ticket;
    private final JSONObject config;
    private final SSLSocketFactory factory;
    private final MainDiscovery discovery=new MainDiscovery();
    private final Set<String> tags=new HashSet<>();
    private final Map<String,String> verified=new java.util.concurrent.ConcurrentHashMap<>();
    private final Map<String,String> hints=new HashMap<>();
    private final Object[] locks=new Object[6];
    private Context app;
    Station attach(Context c){app=c.getApplicationContext();return this;}

    static boolean privateAddress(String host,boolean tail){
        if(!host.matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}:18463"))return false;
        String[] parts=host.split(":")[0].split("\\.");
        int[] b=new int[4];
        for(int j=0;j<4;j++){
            b[j]=Integer.parseInt(parts[j]);
            if(b[j]>255||!Integer.toString(b[j]).equals(parts[j]))return false;
        }
        if(tail)return b[0]==100&&b[1]>=64&&b[1]<128;
        return b[0]==10||b[0]==192&&b[1]==168||b[0]==172&&b[1]>=16&&b[1]<=31;
    }
    static String hex(byte[] in){
        StringBuilder out=new StringBuilder();
        for(byte b:in)out.append(String.format(Locale.ROOT,"%02x",b&255));
        return out.toString();
    }
    // The immutable label is always a canonical IPv4 literal. Accept only an iPAddress
    // subjectAltName on the exact QR certificate. Never match a CN or wildcard.
    static boolean enrolledLeaf(X509Certificate leaf,String pin,String ip)throws Exception{
        leaf.checkValidity();
        if(!pin.equals(hex(MessageDigest.getInstance("SHA-256").digest(leaf.getEncoded()))))return false;
        Collection<List<?>> sans=leaf.getSubjectAlternativeNames();
        if(sans!=null)for(List<?> san:sans)
            if(san.size()==2&&Integer.valueOf(7).equals(san.get(0))&&ip.equals(san.get(1)))return true;
        return false;
    }
    Station(String value,boolean fromQR)throws Exception{
        if(value==null||value.length()>4096||fromQR&&!value.startsWith("CBM1:"))throw new IOException();
        config=new JSONObject(fromQR?value.substring(5):value);
        if(config.getInt("v")!=1)throw new IOException();
        pin=config.getString("pin");
        ticket=fromQR?config.getString("key"):"";
        config.remove("key");
        JSONArray initial=config.optJSONArray("hints");
        if(initial!=null)config.remove("hints");
        if(config.length()!=3||!pin.matches("[a-f0-9]{64}")||fromQR&&!ticket.matches("[a-zA-Z0-9_-]{43}"))throw new IOException();
        JSONArray list=config.getJSONArray("routes");
        if(list.length()==0||list.length()>6||initial!=null&&initial.length()!=list.length())throw new IOException();
        names=new String[list.length()];hosts=new String[list.length()];vpn=new boolean[list.length()];
        Set<String> seen=new HashSet<>();
        for(int i=0;i<hosts.length;i++){
            JSONArray row=list.getJSONArray(i);
            names[i]=row.getString(0);hosts[i]=row.getString(1);vpn[i]=row.getString(2).equals("tailscale");
            if(row.length()!=3||!row.getString(2).matches("lan|tailscale")||names[i].length()>72||!seen.add(hosts[i])||!privateAddress(hosts[i],vpn[i]))throw new IOException();
            locks[i]=new Object();
            if(!vpn[i])tags.add(MainDiscovery.tag(pin,hosts[i]));
            if(initial!=null&&!initial.getString(i).isEmpty()){
                String a=initial.getString(i);
                if(vpn[i]||!privateAddress(a+":18463",false))throw new IOException();
                hints.put(hosts[i],a);
            }
        }
        SSLContext tls=SSLContext.getInstance("TLS");
        tls.init(null,new TrustManager[]{new X509TrustManager(){
            @Override public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
            @Override public void checkClientTrusted(X509Certificate[] c,String s)throws CertificateException{throw new CertificateException();}
            @Override public void checkServerTrusted(X509Certificate[] chain,String auth)throws CertificateException{
                if(chain==null||chain.length==0)throw new CertificateException();
                chain[0].checkValidity();
                try{
                    String got=hex(MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded()));
                    if(!pin.equals(got))throw new CertificateException("Certificate changed");
                }catch(NoSuchAlgorithmException e){throw new CertificateException(e);}
            }
        }},null);
        factory=tls.getSocketFactory();
    }
    void save(Context app){
        app.getSharedPreferences(PREF,0).edit().putString("routes",config.toString()).apply();
        for(Map.Entry<String,String> e:verified.entrySet())remember(e.getKey(),e.getValue());
    }
    boolean pending(){return !ticket.isEmpty();}
    private String cacheKey(String host){return "lan|"+pin+"|"+host;}
    private void remember(String host,String address){
        if(app!=null&&!pending())app.getSharedPreferences(PREF,0).edit().putString(cacheKey(host),address).apply();
    }
    String display(String host){
        String addr=verified.get(host);
        return addr==null?host:addr+":18463";
    }
    void forget(Context c){
        android.content.SharedPreferences.Editor edit=c.getSharedPreferences(PREF,0).edit().remove("routes");
        for(String h:hosts)edit.remove(cacheKey(h));
        edit.apply();verified.clear();
    }
    void failed(String host,HttpsURLConnection c){
        if(c!=null)verified.remove(host,c.getURL().getHost());
    }
    private int index(String host)throws IOException{
        int i=Arrays.asList(hosts).indexOf(host);
        if(i<0)throw new IOException("unknown route");
        return i;
    }
    boolean locate(String host,String manual)throws Exception{
        int i=index(host);
        if(vpn[i]){
            if(manual!=null)return false;
            return callAt(host,"identify","","{}",null,true,host.split(":")[0]).getInt("code")==200;
        }
        synchronized(locks[i]){
            LinkedHashSet<String> options=new LinkedHashSet<>();
            if(manual!=null)options.add(manual);
            else{
                options.add(verified.get(host));
                options.add(hints.get(host));
                options.add(app.getSharedPreferences(PREF,0).getString(cacheKey(host),null));
                options.add(host.split(":")[0]);
            }
            SSLException error=null;
            for(int round=0;round<2;round++){
                if(round==1){
                    if(manual!=null)break;
                    String found=discovery.find(app,tags,MainDiscovery.tag(pin,host));
                    if(found==null||options.contains(found))break;
                    options.clear();options.add(found);
                }
                for(String address:options){
                    if(address==null||MainDiscovery.wifi(app,address)==null)continue;
                    try{
                        JSONObject r=callAt(host,"identify","","{}",null,true,address);
                        if(r.getInt("code")!=200)continue;
                        JSONObject data=r.getJSONObject("data");
                        String mode=data.optString("mode");
                        boolean paired=mode.equals("paired");
                        boolean confirmed=MainDiscovery.tag(pin,host).equals(data.optString("route"));
                        // Existing 1.5 servers are usable only at their original literal address.
                        if(!confirmed&&(!address.equals(host.split(":")[0])||data.has("route")))continue;
                        if(!paired&&!mode.equals("locked")&&!mode.equals("pair"))continue;
                        if(manual!=null&&!paired&&!(pending()&&mode.equals("pair")))continue;
                        if(MainDiscovery.wifi(app,address)==null)continue;
                        verified.put(host,address);
                        if(paired)remember(host,address);
                        return true;
                    }catch(SSLException e){error=e;}
                    catch(IOException ignored){}
                }
            }
            if(manual==null)verified.remove(host);
            if(error!=null)throw error;
            return false;
        }
    }
    HttpsURLConnection connection(String host,String method)throws Exception{
        int i=index(host);
        if(vpn[i])return open(host,method,host.split(":")[0]);
        String addr=verified.get(host);
        if(addr==null||MainDiscovery.wifi(app,addr)==null){
            if(!locate(host,null))throw new IOException("route unavailable");
            addr=verified.get(host);
        }
        return open(host,method,addr);
    }
    private HttpsURLConnection open(String host,String method,String address)throws Exception{
        int i=index(host);
        if(!METHODS.contains(method)&&!"notices/poll".equals(method))throw new IOException();
        String identity=host.split(":")[0];
        if(vpn[i]?!identity.equals(address):address==null||MainDiscovery.wifi(app,address)==null)throw new IOException();
        HttpsURLConnection c=(HttpsURLConnection)new URL("https://"+address+":18463/api/"+method).openConnection(Proxy.NO_PROXY);
        c.setSSLSocketFactory(factory);
        if(!vpn[i]){
            c.setRequestProperty("X-Bridge-Route",MainDiscovery.tag(pin,host));
            if(!address.equals(identity)){
                // Authenticate the original SAN on the QR-pinned leaf, even when DHCP changed the socket address.
                c.setHostnameVerifier((target,session)->{
                    try{
                        X509Certificate leaf=(X509Certificate)session.getPeerCertificates()[0];
                        return address.equals(target)&&enrolledLeaf(leaf,pin,identity);
                    }catch(Exception invalid){return false;}
                });
            }
        }
        c.setRequestProperty("Origin","https://"+c.getURL().getAuthority());
        c.setRequestProperty("Connection","close");
        c.setInstanceFollowRedirects(false);
        c.setUseCaches(false);
        return c;
    }
    String device(String host)throws Exception{return MainIdentity.credential(pin+"|"+host);}
    static final Set<String> METHODS=new HashSet<>(Arrays.asList("identify","login","biometric/start","biometric/finish",
        "biometric/disable","logout","list","seen","catalog","selection","create","upload/begin","upload/cancel",
        "upload/chunk","messages","send","output","questions","questions/answer","notices/setup",
        "search","locate","read-receipt","desktop/open","delivery","tasks","message-status",
        "fork-point","fork","rename","queue","queue/change","control","control/change","options","options/set"));
    JSONObject call(String host,String method,String session,String body,JSONObject chunk,boolean probe)throws Exception{
        return callAt(host,method,session,body,chunk,probe,null);
    }
    private JSONObject callAt(String host,String method,String session,String body,JSONObject chunk,boolean probe,String address)throws Exception{
        if(!METHODS.contains(method)||!Arrays.asList(hosts).contains(host)||!session.matches("[A-Za-z0-9_-]{0,120}"))throw new IOException();
        HttpsURLConnection c=address==null?connection(host,method):open(host,method,address);
        try{
            // Pin applied by connection() before any request body is sent.
            c.setInstanceFollowRedirects(false);c.setUseCaches(false);
            c.setConnectTimeout(probe?3200:9000);c.setReadTimeout(probe?4500:126000);
            c.setRequestMethod("POST");c.setDoOutput(true);
            c.setRequestProperty("X-Mobile","1");
            c.setRequestProperty("X-Session",session);
            c.setRequestProperty("Cookie","__Host-CBMobile="+device(host));
            byte[] raw;
            if(method.equals("upload/chunk")){
                if(chunk==null||body.length()>550000)throw new IOException();
                c.setRequestProperty("Content-Type","application/octet-stream");
                for(String name:new String[]{"Message","File","Offset","Sha256"}){
                    String value=chunk.getString(name);
                    if(!value.matches("[a-f0-9-]{1,64}"))throw new IOException();
                    c.setRequestProperty("X-"+name,value);
                }
                raw=Base64.getDecoder().decode(body);
            }else{
                c.setRequestProperty("Content-Type","application/json");
                if(method.equals("output") && new JSONObject(body).optString("mode").equals("original"))
                    throw new IOException("Use the streaming file channel");
                if(method.equals("identify")||method.equals("login")){
                    JSONObject obj=new JSONObject(body);
                    obj.put("pair",ticket);
                    if(!probe&&pending()&&method.equals("login")){
                        JSONObject keys=new JSONObject();
                        for(String h:hosts)keys.put(h,MainIdentity.digest(pin+"|"+h));
                        obj.put("proofs",keys);
                    }
                    body=obj.toString();
                }
                raw=body.getBytes(StandardCharsets.UTF_8);
            }
            c.setFixedLengthStreamingMode(raw.length);
            try(OutputStream out=c.getOutputStream()){out.write(raw);}
            int code=c.getResponseCode();
            if(code>=300&&code<400)throw new IOException();
            ByteArrayOutputStream b=new ByteArrayOutputStream();
            try(InputStream in=code<400?c.getInputStream():c.getErrorStream()){
                if(in==null)throw new IOException();
                byte[] buf=new byte[16384];int n;
                while((n=in.read(buf))!=-1){if(b.size()+n>24*1024*1024)throw new IOException();b.write(buf,0,n);}
            }
            JSONObject response;
            if("output".equals(method)&&code==200){
                response=new JSONObject().put("binary",Base64.getEncoder().encodeToString(b.toByteArray()))
                    .put("mime",c.getContentType()).put("pixels",c.getHeaderField("X-Pixels"))
                    .put("pages",c.getHeaderField("X-Page-Count"));
            }else response=new JSONObject(b.toString("UTF-8"));
            if(!probe&&method.equals("login")&&code==200&&response.has("session"))ticket="";
            return new JSONObject().put("code",code).put("data",response);
        }catch(IOException failure){
            if(!probe)failed(host,c);
            throw failure;
        }finally{c.disconnect();}
    }
}
