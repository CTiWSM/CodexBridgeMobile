package io.github.ctiwsm.codexbridgemobile;

import android.app.Activity;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.util.*;
import java.util.concurrent.*;

/** An exported, write-only drop target. No login tokens, WebView, navigation extras or URL handler. */
public final class MainReceive extends Activity {
    private static final ExecutorService IO=Executors.newSingleThreadExecutor();
    private String ticket;
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ticket=saved==null?UUID.randomUUID().toString():saved.getString("ticket");
        TextView label=new TextView(this);label.setGravity(Gravity.CENTER);label.setTextSize(17);
        label.setText(Station.text(this,"Encrypting on this device…\nChoose a chat after unlocking. Nothing sends automatically.","正在加密保存到本机…\n解锁后选择对话，不会自动发送"));setContentView(label);
        try{
            Intent intent=getIntent();
            boolean multi=Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction());
            if(!multi&&!Intent.ACTION_SEND.equals(intent.getAction()))throw new SecurityException();
            LinkedHashSet<Uri> uris=new LinkedHashSet<>();
            CharSequence raw=intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
            if(multi){
                ArrayList<Uri> values=intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
                if(values!=null)uris.addAll(values);
            }else{
                Uri value=intent.getParcelableExtra(Intent.EXTRA_STREAM);
                if(value!=null)uris.add(value);
            }
            ClipData clip=intent.getClipData();
            if(clip!=null){
                if(clip.getItemCount()>20)throw new SecurityException();
                for(int i=0;i<clip.getItemCount();i++){
                    ClipData.Item item=clip.getItemAt(i);
                    if(item.getUri()!=null)uris.add(item.getUri());
                    if(raw==null)raw=item.getText();
                }
            }
            if(!uris.isEmpty()&&(intent.getFlags()&Intent.FLAG_GRANT_READ_URI_PERMISSION)==0)throw new SecurityException();
            String text=raw==null?"":raw.toString();
            if(text.indexOf('\0')>=0)throw new SecurityException();
            IO.execute(()->{
                try{
                    MainBox.receive(getApplicationContext(),text,uris,ticket);
                    runOnUiThread(()->{
                        if(isFinishing()||isDestroyed())return;
                        startActivity(new Intent(this,MainActivity.class).setAction("local.mobile.INBOX")
                            .setFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP));
                        finish();
                    });
                }catch(Exception e){runOnUiThread(this::fail);}
            });
        }catch(Exception ex){fail();}
    }
    @Override protected void onSaveInstanceState(Bundle out){super.onSaveInstanceState(out);out.putString("ticket",ticket);}
    private void fail(){
        Toast.makeText(this,Station.text(this,"Could not import. Check permissions, file types, sizes and free space.","未能接收分享。请检查文件权限、类型、大小和发件箱空间。"),Toast.LENGTH_LONG).show();finish();
    }
}
