package io.github.ctiwsm.codexbridgemobile;
import android.content.*;
import android.database.*;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.*;

/** File-specific grants only. Shared files are read-only and never map to arbitrary app paths. */
public final class MainShareProvider extends ContentProvider {
    static final String AUTH="io.github.ctiwsm.codexbridgemobile.outputs";
    static final long MAX_AGE=60*60*1000L;
    static File root(Context c){return new File(c.getCacheDir(),"bridge_results");}
    static File make(Context c,String name)throws IOException{
        if(name==null||name.startsWith(".")||name.length()>250||name.contains("/")||name.contains("\\")||name.matches(".*[\\p{Cntrl}].*"))
            throw new IOException();
        File dir=new File(root(c),UUID.randomUUID().toString());
        if(!dir.mkdirs())throw new IOException();
        return new File(dir,name);
    }
    static void clean(Context c){
        File[] dirs=root(c).listFiles();if(dirs==null)return;
        for(File d:dirs){
            if(!d.getName().matches("[a-f0-9-]{36}"))continue;
            File[] files=d.listFiles();
            if(files!=null)for(File f:files)if(f.isFile()&&System.currentTimeMillis()-f.lastModified()>MAX_AGE)f.delete();
            if(d.list()!=null&&d.list().length==0)d.delete();
        }
    }
    static Uri uri(File f){
        return new Uri.Builder().scheme("content").authority(AUTH).appendPath(f.getParentFile().getName()).appendPath(f.getName()).build();
    }
    private File resolve(Uri u){
        List<String> bits=u.getPathSegments();
        if(!AUTH.equals(u.getAuthority())||bits.size()!=2||!bits.get(0).matches("[a-f0-9-]{36}"))throw new SecurityException();
        String name=bits.get(1);
        if(name.startsWith(".")||name.contains("/")||name.contains("\\"))throw new SecurityException();
        File dir=new File(root(getContext()),bits.get(0)),file=new File(dir,name);
        try{
            if(!file.isFile()||!file.getCanonicalFile().equals(file.getAbsoluteFile())||
                System.currentTimeMillis()-file.lastModified()>MAX_AGE)throw new SecurityException();
        }catch(IOException ex){throw new SecurityException();}
        return file;
    }
    static String mime(String name){
        String ext=name.substring(name.lastIndexOf('.')+1).toLowerCase(Locale.ROOT);
        switch(ext){
            case "pdf":return "application/pdf";
            case "docx":return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            case "xlsx":return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
            case "pptx":return "application/vnd.openxmlformats-officedocument.presentationml.presentation";
            case "doc":return "application/msword";
            case "xls":return "application/vnd.ms-excel";
            case "ppt":return "application/vnd.ms-powerpoint";
            case "html":case "htm":case "svg":case "xml":case "py":case "ps1":case "bat":case "js":case "md":return "text/plain";
            default:
                String found=android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
                return found==null?"application/octet-stream":found;
        }
    }
    @Override public boolean onCreate(){return true;}
    @Override public String getType(Uri uri){return mime(resolve(uri).getName());}
    @Override public Cursor query(Uri uri,String[] cols,String sel,String[] args,String order){
        File file=resolve(uri);
        if(cols==null)cols=new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE};
        MatrixCursor cursor=new MatrixCursor(cols);MatrixCursor.RowBuilder row=cursor.newRow();
        for(String col:cols){
            if(OpenableColumns.DISPLAY_NAME.equals(col))row.add(file.getName());
            else if(OpenableColumns.SIZE.equals(col))row.add(file.length());else row.add(null);
        }
        return cursor;
    }
    @Override public ParcelFileDescriptor openFile(Uri uri,String mode)throws FileNotFoundException{
        if(!"r".equals(mode))throw new SecurityException();
        return ParcelFileDescriptor.open(resolve(uri),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Uri insert(Uri uri,ContentValues values){throw new UnsupportedOperationException();}
    @Override public int delete(Uri uri,String sel,String[] args){return 0;}
    @Override public int update(Uri uri,ContentValues v,String sel,String[] args){return 0;}
}
