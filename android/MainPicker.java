package io.github.ctiwsm.codexbridgemobile;

import java.util.*;
import android.app.Activity;
import android.content.*;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;
import android.webkit.*;

final class MainPicker extends WebChromeClient {
    static final int PICK=1371;
    final MainActivity app;
    final WebView page;
    final String host;
    ValueCallback<Uri[]> answer;
    Uri camera;
    boolean returning;
    MainPicker(MainActivity app,WebView page,String host){this.app=app;this.page=page;this.host=host;}
    @Override public boolean onShowFileChooser(WebView source,ValueCallback<Uri[]> callback,FileChooserParams params){
        if(source!=page||page!=app.web||!app.live||page.getUrl()==null||!app.internal(Uri.parse(page.getUrl()),host)
            ||answer!=null){callback.onReceiveValue(null);return true;}
        answer=callback;returning=false;
        boolean image=Arrays.asList(params.getAcceptTypes()).contains("image/*");
        try{
            Intent target;
            if(image&&params.isCaptureEnabled()){
                camera=MainCameraProvider.allocate(app);
                target=new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT,camera);
                target.setClipData(ClipData.newRawUri("photo",camera));
                target.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            }else if(image&&Build.VERSION.SDK_INT>=33){
                target=new Intent(MediaStore.ACTION_PICK_IMAGES).setType("image/*");
                target.putExtra(MediaStore.EXTRA_PICK_IMAGES_MAX,Math.min(10,MediaStore.getPickImagesMaxLimit()));
            }else{
                target=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(image?"image/*":"*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            }
            app.startActivityForResult(target,PICK);
        }catch(Exception ex){finish(null);app.show(app.t("Could not open the picker. Try Files.","无法打开系统选择器，请改用文件选择"));}
        return true;
    }
    void receive(int result,Intent data){
        if(answer==null)return;
        LinkedHashSet<Uri> all=new LinkedHashSet<>();
        try{
            if(result==Activity.RESULT_OK){
                if(camera!=null){
                    if(MainCameraProvider.resolve(app,camera).length()>0)all.add(camera);
                }else if(data!=null){
                    if(data.getData()!=null)all.add(data.getData());
                    ClipData clip=data.getClipData();
                    if(clip!=null)for(int i=0;i<clip.getItemCount()&&all.size()<=10;i++)all.add(clip.getItemAt(i).getUri());
                    for(Uri uri:all){
                        if(uri==null||!"content".equals(uri.getScheme())||uri.getAuthority()==null||
                            MainCameraProvider.AUTH.equals(uri.getAuthority()))throw new SecurityException();
                        if(app.checkUriPermission(uri,android.os.Process.myPid(),android.os.Process.myUid(),
                            Intent.FLAG_GRANT_READ_URI_PERMISSION)!=android.content.pm.PackageManager.PERMISSION_GRANTED)
                            throw new SecurityException();
                    }
                }
            }
            if(all.size()>10){all.clear();app.show(app.t("Select up to 10 files.","每次最多选择 10 个附件"));}
            finish(all.isEmpty()?null:all.toArray(new Uri[0]));
        }catch(Exception e){finish(null);app.show(app.t("Unable to read this selection. Try Files.","无法读取选中的内容，请使用系统文件选择器"));}
    }
    void finish(Uri[] files){
        if(camera!=null){
            app.revokeUriPermission(camera,Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            camera=null;
        }
        ValueCallback<Uri[]> cb=answer;answer=null;returning=true;
        if(cb!=null)cb.onReceiveValue(files);
    }
}
