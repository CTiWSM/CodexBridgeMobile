package io.github.ctiwsm.codexbridgemobile;

import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.os.Environment;
import android.provider.MediaStore;
import java.io.*;
import java.util.*;
import org.json.*;

/** User-visible downloads, with an encrypted per-pairing index of our own rows.
 * No path or content URI may be supplied by a web page. */
final class MainSaved {
    static final String DIR=Environment.DIRECTORY_DOWNLOADS+"/Codex Bridge/";
    static final Uri STORE=MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY);
    static final int LIMIT=40;
    static final String NAME=MediaStore.MediaColumns.DISPLAY_NAME,SIZE=MediaStore.MediaColumns.SIZE;
    static final String REL=MediaStore.MediaColumns.RELATIVE_PATH,PENDING=MediaStore.MediaColumns.IS_PENDING;

    private static synchronized JSONArray read(MainLocal local,String scope)throws Exception {
        String content=local.vault("load","results."+scope,"{}");
        JSONArray all=new JSONObject(content).optJSONArray("items");
        return all==null?new JSONArray():all;
    }
    private static void save(MainLocal local,String scope,JSONArray all)throws Exception {
        local.vault("save","results."+scope,new JSONObject().put("items",all).toString());
    }
    private static synchronized void remember(MainLocal local,String scope,JSONObject record)throws Exception {
        JSONArray next=new JSONArray().put(record),all=read(local,scope);
        for(int i=0;i<all.length()&&next.length()<LIMIT;i++)next.put(all.get(i));
        save(local,scope,next);
    }
    private static JSONObject stat(Context c,Uri uri)throws Exception{
        try(Cursor cur=c.getContentResolver().query(uri,new String[]{NAME,SIZE,REL,MediaStore.MediaColumns.OWNER_PACKAGE_NAME},null,null,null)){
            if(cur==null||!cur.moveToFirst()||!DIR.equals(cur.getString(2))||!c.getPackageName().equals(cur.getString(3)))
                throw new FileNotFoundException();
            return new JSONObject().put("name",cur.getString(0)).put("size",cur.getLong(1));
        }
    }
    static JSONObject download(MainActivity app,MainLocal local,String scope,File file,String thread,String ref,
                               java.util.concurrent.Callable<Boolean> active)throws Exception {
        if(local==null||!local.accepts(scope))throw new SecurityException();
        ContentResolver resolver=app.getContentResolver();
        ContentValues cv=new ContentValues();
        String type=MainShareProvider.mime(file.getName());
        cv.put(NAME,file.getName());cv.put(MediaStore.MediaColumns.MIME_TYPE,type);
        cv.put(REL,DIR);cv.put(PENDING,1);
        Uri uri=resolver.insert(STORE,cv);
        if(uri==null)throw new IOException();
        boolean published=false;
        try{
            long copied=0;
            try(FileInputStream source=new FileInputStream(file);OutputStream dest=resolver.openOutputStream(uri,"w")){
                if(dest==null)throw new IOException();
                byte[] buf=new byte[131072];int n;
                while((n=source.read(buf))!=-1){
                    if(!active.call())throw new InterruptedIOException();
                    dest.write(buf,0,n);copied+=n;
                }
                dest.flush();
            }
            if(copied!=file.length()||!active.call()||!local.accepts(scope))throw new IOException();
            cv.clear();cv.put(PENDING,0);
            if(resolver.update(uri,cv,null,null)!=1)throw new IOException();
            JSONObject info=stat(app,uri);
            if(info.getLong("size")!=copied)throw new IOException();
            String actual=info.getString("name").toLowerCase(Locale.ROOT);
            if(type.equals("text/html")&&!actual.matches(".*\\.html?"))throw new IOException();
            String token=UUID.randomUUID().toString();
            info.put("token",token).put("at",System.currentTimeMillis()).put("thread",thread)
                .put("ref",ref).put("row",ContentUris.parseId(uri));
            if(!active.call()||!local.accepts(scope))throw new InterruptedIOException();
            remember(local,scope,info);
            published=true;
            info.remove("row");
            return info;
        }finally{
            if(!published)try{resolver.delete(uri,null,null);}catch(Exception ignored){}
        }
    }
    static synchronized JSONObject lookup(Context app,MainLocal local,String scope,String op,String token)throws Exception{
        if(!local.accepts(scope))throw new SecurityException();
        JSONArray list=read(local,scope),display=new JSONArray();
        for(int i=0;i<list.length();i++){
            JSONObject row=list.getJSONObject(i);
            if(op.equals("savedList")){row.remove("row");display.put(row);continue;}
            if(!token.equals(row.getString("token")))continue;
            if(op.equals("savedForget")){
                list.remove(i);save(local,scope,list);
                return new JSONObject().put("ok",true);
            }
            Uri uri=ContentUris.withAppendedId(STORE,row.getLong("row"));
            JSONObject actual=stat(app,uri);
            if(!row.getString("name").equals(actual.getString("name"))||actual.getLong("size")!=row.getLong("size"))
                throw new FileNotFoundException();
            return row;
        }
        if(op.equals("savedList"))return new JSONObject().put("items",display);
        throw new FileNotFoundException();
    }
    static void launch(MainActivity app,JSONObject row,boolean share)throws Exception{
        String name=row.getString("name"),type=MainShareProvider.mime(name);
        Uri uri=ContentUris.withAppendedId(STORE,row.getLong("row"));
        Intent go=share?new Intent(Intent.ACTION_SEND).setType(type).putExtra(Intent.EXTRA_STREAM,uri):
            new Intent(Intent.ACTION_VIEW).setDataAndType(uri,type);
        go.setClipData(ClipData.newUri(app.getContentResolver(),name,uri));
        go.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        app.startActivity(Intent.createChooser(go,share?app.t("Share download","分享已下载文件"):app.t("Open download","打开已下载文件")));
    }
}
