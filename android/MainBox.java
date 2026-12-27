package io.github.ctiwsm.codexbridgemobile;

import android.content.*;
import android.net.Uri;
import android.database.Cursor;
import android.provider.OpenableColumns;
import android.util.Base64;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import org.json.*;

/** Files never enter shared storage. Each segment is individually authenticated for bounded reads. */
final class MainBox {
    static final int BLOCK=400000;
    static final long MAX=100000000L, TOTAL=2*MAX, DAY=86400000L;
    static final String ID="[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}";
    static SharedPreferences index(Context c){return c.getSharedPreferences("sealed_imports",Context.MODE_PRIVATE);}
    static int pending(Context c){return index(c).getInt("count",0);}
    private static File root(Context c)throws IOException{
        File d=new File(c.getNoBackupFilesDir(),"outgoing-v1");
        if(!d.isDirectory()&&!d.mkdir())throw new IOException();
        return d;
    }
    static File file(Context c,String id,int i)throws IOException{
        if(!id.matches(ID)||i<0||i>=250)throw new SecurityException();
        return new File(root(c),id+"."+i);
    }
    static byte[] crypt(String tag,byte[] src,boolean decrypt)throws Exception{
        Cipher g=Cipher.getInstance("AES/GCM/NoPadding");
        SecretKey key=MainLocal.localKey();
        if(decrypt)g.init(Cipher.DECRYPT_MODE,key,new GCMParameterSpec(128,src,0,12));
        else g.init(Cipher.ENCRYPT_MODE,key);
        g.updateAAD(("outgoing-v1|"+tag).getBytes(StandardCharsets.UTF_8));
        if(decrypt)return g.doFinal(src,12,src.length-12);
        byte[] out=new byte[src.length+28];
        if(g.getIV().length!=12)throw new IOException();
        System.arraycopy(g.getIV(),0,out,0,12);
        if(g.doFinal(src,0,src.length,out,12)!=src.length+16)throw new IOException();
        return out;
    }
    static JSONArray shares(Context c)throws Exception{
        String v=index(c).getString("pack","");
        return v.isEmpty()?new JSONArray():new JSONArray(new String(crypt("imports",Base64.decode(v,Base64.NO_WRAP),true),StandardCharsets.UTF_8));
    }
    static void save(Context c,JSONArray a)throws Exception{
        byte[] p=crypt("imports",a.toString().getBytes(StandardCharsets.UTF_8),false);
        if(!index(c).edit().putString("pack",Base64.encodeToString(p,Base64.NO_WRAP)).putInt("count",a.length()).commit())throw new IOException();
    }
    static long usage(Context c)throws Exception{
        long total=0;
        File[] list=root(c).listFiles();if(list==null)throw new IOException();
        for(File f:list)total+=f.length();
        return total;
    }
    static void space(Context c,long n)throws Exception{
        if(usage(c)+n>index(c).getInt("cap",1000)*1000000L||root(c).getUsableSpace()<n+64000000)throw new IOException();
    }
    static void write(Context c,String id,int n,byte[] raw)throws Exception{
        if(raw.length==0||raw.length>BLOCK)throw new IOException();
        File f=file(c,id,n);
        byte[] data=crypt(f.getName(),raw,false);
        if(!f.createNewFile())throw new IOException();
        try(FileOutputStream out=new FileOutputStream(f)){out.write(data);out.getFD().sync();}
    }
    static byte[] read(Context c,String id,int n)throws Exception{
        File f=file(c,id,n);
        if(f.length()>BLOCK+28||f.length()<=28)throw new IOException();
        return crypt(f.getName(),java.nio.file.Files.readAllBytes(f.toPath()),true);
    }
    static void drop(Context c,String id)throws IOException{
        if(!id.matches(ID))throw new SecurityException();
        File[] all=root(c).listFiles((dir,name)->name.startsWith(id+"."));
        if(all!=null)for(File f:all)if(!f.delete()&&f.exists())throw new IOException();
    }
    static String hex(byte[] digest){
        StringBuilder x=new StringBuilder();
        for(byte b:digest)x.append(String.format(Locale.ROOT,"%02x",b&255));
        return x.toString();
    }
    static synchronized JSONObject act(Context c,String group,JSONObject req)throws Exception{
        String op=req.getString("op"),id=req.optString("file");
        JSONObject out=new JSONObject();SharedPreferences p=index(c);
        switch(op){
            case "boxSettings":
                int cap=req.getInt("cap"),days=req.getInt("days");
                if((cap!=250&&cap!=500&&cap!=1000&&cap!=2000)||(days!=1&&days!=3&&days!=7&&days!=14&&days!=30))throw new SecurityException();
                if(!p.edit().putInt("cap",cap).putInt("days",days).commit())throw new IOException();
                return out;
            case "boxList":
                return out.put("shares",shares(c)).put("bytes",usage(c)).put("cap",p.getInt("cap",1000)).put("days",p.getInt("days",7));
            case "boxConsume":
                JSONArray a=shares(c);
                for(int i=a.length()-1;i>=0;i--)if(a.getJSONObject(i).getString("id").equals(id))a.remove(i);
                save(c,a);return out;
            case "boxWrite":{
                byte[] raw=Base64.decode(req.getString("bytes"),Base64.NO_WRAP);
                int i=req.getInt("part");
                if(i==0)space(c,req.getLong("size")+7500);
                if(i%20==0)space(c,raw.length+28);
                write(c,id,i,raw);return out;
            }
            case "boxSeal":{
                long size=req.getLong("size");if(size<=0||size>MAX)throw new IOException();
                MessageDigest h=MessageDigest.getInstance("SHA-256");
                for(int i=0;i*BLOCK<size;i++){
                    byte[] b=read(c,id,i);
                    if(b.length!=Math.min(BLOCK,size-i*BLOCK))throw new IOException();
                    h.update(b);
                }
                return out.put("hash",hex(h.digest()));
            }
            case "boxRead":
                return out.put("bytes",Base64.encodeToString(read(c,id,req.getInt("part")),Base64.NO_WRAP));
            case "boxRemove":
                drop(c,id);return out;
            case "boxSweep":{
                Set<String> keep=new HashSet<>();
                JSONArray ids=req.getJSONArray("keep");
                for(int i=0;i<ids.length();i++)keep.add(ids.getString(i));
                JSONArray imports=shares(c);
                for(int i=0;i<imports.length();i++){
                    JSONArray files=imports.getJSONObject(i).getJSONArray("files");
                    for(int j=0;j<files.length();j++)keep.add(files.getJSONObject(j).getString("id"));
                }
                File[] all=root(c).listFiles();
                if(all!=null)for(File f:all)if(f.getName().length()>36&&!keep.contains(f.getName().substring(0,36))
                       &&System.currentTimeMillis()-f.lastModified()>DAY*p.getInt("days",7))f.delete();
                return out;
            }
            default:throw new SecurityException();
        }
    }
    static synchronized void receive(Context c,String text,Set<Uri> uris,String ticket)throws Exception{
        JSONArray a=shares(c);
        for(int j=0;j<a.length();j++)if(ticket.equals(a.getJSONObject(j).getString("id")))return;
        if(a.length()>=12||uris.size()>10||text.length()>16000||(uris.isEmpty()&&text.trim().isEmpty()))throw new IOException();
        List<String> created=new ArrayList<>();
        try{
            JSONArray files=new JSONArray();long total=0;
            for(Uri u:uris){
                if(u==null||!"content".equals(u.getScheme())||u.getAuthority()==null||u.getAuthority().contains("@")
                    ||u.getAuthority().startsWith(c.getPackageName()+".")||
                    c.checkUriPermission(u,android.os.Process.myPid(),android.os.Process.myUid(),Intent.FLAG_GRANT_READ_URI_PERMISSION)!=0)
                    throw new SecurityException();
                ContentResolver cr=c.getContentResolver();
                String name="",type=cr.getType(u);
                try(Cursor cur=cr.query(u,new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE},null,null,null)){
                    if(cur!=null&&cur.moveToFirst()){
                        name=cur.getString(0);
                        if(!cur.isNull(1)&&cur.getLong(1)>MAX)throw new IOException();
                    }
                }
                if(name==null||name.trim().isEmpty()||name.length()>240||name.matches(".*[\\\\/:*?\"<>|\\p{Cc}\\p{Cf}].*")
                    ||name.toLowerCase(Locale.ROOT).replaceAll("[ .]+$","").matches(".*\\.(exe|com|bat|cmd|scr|pif|msi|msp|cpl|reg|lnk|url|hta|vbs|vbe|js|jse|wsf|wsh|chm|appref-ms|sct|scf|inf|dll|sys|ps1|jar|appx|msix|desktop|apk)"))
                    throw new SecurityException();
                String id=UUID.randomUUID().toString();created.add(id);
                MessageDigest hash=MessageDigest.getInstance("SHA-256");int n=0,size=0;
                try(InputStream in=new BufferedInputStream(cr.openInputStream(u))){
                    byte[] buf=new byte[BLOCK];
                    while(true){
                        int len=0;
                        while(len<BLOCK){int k=in.read(buf,len,BLOCK-len);if(k<0)break;if(k==0)throw new IOException();len+=k;}
                        if(len==0)break;
                        total+=len;size+=len;
                        if(size>MAX||total>TOTAL)throw new IOException();
                        if(n%10==0)space(c,len+28);
                        hash.update(buf,0,len);write(c,id,n++,len==BLOCK?buf:Arrays.copyOf(buf,len));
                        if(len<BLOCK)break;
                    }
                }
                if(size==0)throw new IOException();
                space(c,0);
                files.put(new JSONObject().put("id",id).put("name",name).put("size",size)
                  .put("type",type!=null&&type.matches("[ -~]{0,200}")?type:"").put("sha256",hex(hash.digest())));
            }
            a.put(new JSONObject().put("id",ticket).put("text",text).put("files",files).put("at",System.currentTimeMillis()));
            save(c,a);
        }catch(Exception e){
            for(String id:created)drop(c,id);
            throw e;
        }
    }
}
