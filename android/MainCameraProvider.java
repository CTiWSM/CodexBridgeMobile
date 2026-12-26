package io.github.ctiwsm.codexbridgemobile;

import java.io.*;
import java.util.*;
import android.content.*;
import android.database.*;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

/** Only temporary JPEG outputs created by this app. There is no shared filesystem root. */
public final class MainCameraProvider extends ContentProvider {
    static final String AUTH="io.github.ctiwsm.codexbridgemobile.camera";
    private static File folder(Context context){return new File(context.getCacheDir(),"camera");}
    static Uri allocate(Context context)throws IOException{
        File dir=folder(context);
        if(!dir.isDirectory()&&!dir.mkdir())throw new IOException();
        File[] files=dir.listFiles();
        if(files!=null)for(File f:files)if(f.isFile()&&f.lastModified()<System.currentTimeMillis()-86400000L)f.delete();
        String id=UUID.randomUUID()+".jpg";
        if(!new File(dir,id).createNewFile())throw new IOException();
        return new Uri.Builder().scheme("content").authority(AUTH).appendPath(id).build();
    }
    static File resolve(Context context,Uri uri){
        if(!AUTH.equals(uri.getAuthority())||uri.getPathSegments().size()!=1||
            !uri.getLastPathSegment().matches("[0-9a-f-]{36}\\.jpg"))throw new SecurityException();
        return new File(folder(context),uri.getLastPathSegment());
    }
    @Override public boolean onCreate(){return true;}
    @Override public String getType(Uri uri){resolve(getContext(),uri);return "image/jpeg";}
    @Override public Cursor query(Uri uri,String[] cols,String selection,String[] args,String order){
        File f=resolve(getContext(),uri);
        if(cols==null)cols=new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE};
        MatrixCursor cursor=new MatrixCursor(cols);MatrixCursor.RowBuilder row=cursor.newRow();
        for(String name:cols){
            if(OpenableColumns.DISPLAY_NAME.equals(name))row.add("Camera-"+f.getName().substring(0,8)+".jpg");
            else if(OpenableColumns.SIZE.equals(name))row.add(f.length());else row.add(null);
        }
        return cursor;
    }
    @Override public ParcelFileDescriptor openFile(Uri uri,String mode)throws FileNotFoundException{
        File file=resolve(getContext(),uri);
        if(!file.isFile())throw new FileNotFoundException();
        int flags=ParcelFileDescriptor.MODE_READ_ONLY;
        if(!"r".equals(mode))flags=ParcelFileDescriptor.MODE_READ_WRITE|ParcelFileDescriptor.MODE_TRUNCATE;
        return ParcelFileDescriptor.open(file,flags);
    }
    @Override public Uri insert(Uri uri,ContentValues values){throw new UnsupportedOperationException();}
    @Override public int update(Uri uri,ContentValues values,String where,String[] args){return 0;}
    @Override public int delete(Uri uri,String where,String[] args){return 0;}
}
