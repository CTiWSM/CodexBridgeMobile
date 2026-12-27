package io.github.ctiwsm.codexbridgemobile;

import android.annotation.TargetApi;
import android.app.AlertDialog;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.WebView;

/** One committed Android back action asks the current document to pop exactly one layer. */
final class MainBack {
    private final MainActivity app;
    private Runnable unregister;
    private AlertDialog confirm;
    private int request;
    private boolean pending;
    private long last;

    MainBack(MainActivity app){this.app=app;}
    @TargetApi(33)
    private static final class Platform {
        static Runnable subscribe(MainActivity owner,Runnable action){
            android.window.OnBackInvokedDispatcher dispatcher=owner.getOnBackInvokedDispatcher();
            android.window.OnBackInvokedCallback callback=action::run;
            // Use the normal activity priority. System pickers, dialogs and the IME go first.
            dispatcher.registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT,callback);
            return ()->dispatcher.unregisterOnBackInvokedCallback(callback);
        }
    }
    void enable(boolean active){
        if(Build.VERSION.SDK_INT<33)return;
        if(active&&unregister==null)unregister=Platform.subscribe(app,this::back);
        if(!active&&unregister!=null){unregister.run();unregister=null;}
    }
    void invalidate(){
        ++request;pending=false;
        if(confirm!=null){confirm.dismiss();confirm=null;}
    }
    private boolean current(WebView page,int serial){
        return app.live&&app.phase==1&&page==app.web&&serial==request&&!app.isDestroyed();
    }
    private boolean internal(WebView page){
        String address=page.getUrl();
        return address!=null&&app.internal(Uri.parse(address),app.station.hosts[app.currentRoute]);
    }
    void back(){
        if(!app.live||app.isFinishing()||app.isDestroyed()||pending||confirm!=null)return;
        if(app.phase==2){app.home();return;}
        if(app.phase!=1)return;
        long now=SystemClock.elapsedRealtime();
        if(now-last<210)return;
        last=now;
        WindowInsets insets=app.getWindow().getDecorView().getRootWindowInsets();
        WindowInsetsController controller=app.getWindow().getInsetsController();
        if(insets!=null&&controller!=null&&insets.isVisible(WindowInsets.Type.ime())){
            controller.hide(WindowInsets.Type.ime());return;
        }
        WebView page=app.web;
        int serial=++request;
        if(page==null||!internal(page)){confirmExit(page,true);return;}
        pending=true;
        app.main.postDelayed(()->{
            if(serial!=request||!pending)return;
            pending=false;
            if(current(page,serial))confirmExit(page,true);
        },2500);
        page.evaluateJavascript(
            "typeof window.bridgeBack==='function'?window.bridgeBack():'unavailable'",result->{
            if(serial!=request||!pending)return;
            pending=false;
            if(!current(page,serial))return;
            if("\"handled\"".equals(result))return;
            if("\"busy\"".equals(result)){app.show(app.t("Busy. Try again shortly.","正在处理，请稍后再返回"));return;}
            if("\"transfer\"".equals(result)){app.show(app.t("Wait for the transfer to finish or cancel it before leaving.","文件正在传输，请完成或取消后再退出线路"));return;}
            if("\"locked\"".equals(result)){app.home();return;}
            confirmExit(page,!"\"routes\"".equals(result));
        });
    }
    private void confirmExit(WebView page,boolean fallback){
        if(confirm!=null||!app.live)return;
        confirm=new AlertDialog.Builder(app)
            .setTitle(fallback?app.t("Page unresponsive. Return to connections?","页面暂时无法响应，返回线路选择？"):app.t("Return to connections?","返回线路选择？"))
            .setMessage(app.t("Unlock to return. Saved drafts remain. Some files may need to be selected again.","退出后需重新解锁。已保存的文字草稿将保留，附件可能需要重选。"))
            .setNegativeButton(fallback?app.t("Stay here","留在此页"):app.t("Stay on list","留在列表"),null)
            .setPositiveButton(app.t("Connections","返回线路"),(dialog,which)->{
                if(app.phase!=1||page!=app.web)return;
                if(fallback||page==null||!internal(page)){app.home();return;}
                // Recheck after the dialog. A timeout or page change cannot pop a fresh conversation.
                int serial=++request;
                pending=true;
                app.main.postDelayed(()->{
                    if(serial==request&&pending){pending=false;if(app.live)app.show(app.t("Page unresponsive. Try again.","页面尚未响应，请稍后重试"));}
                },2000);
                page.evaluateJavascript("typeof window.bridgeLeave==='function' && window.bridgeLeave()",v->{
                    if(serial!=request||!pending)return;
                    pending=false;
                    if(current(page,serial)&&"true".equals(v))app.home();
                });
            }).create();
        confirm.setOnDismissListener(d->{if(confirm==d)confirm=null;last=SystemClock.elapsedRealtime();});
        confirm.show();
    }
}
