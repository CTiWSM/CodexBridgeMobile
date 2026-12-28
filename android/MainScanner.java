package io.github.ctiwsm.codexbridgemobile;

import android.app.*;
import android.hardware.Camera;
import android.view.*;
import android.widget.*;
import android.graphics.*;
import android.os.*;
import java.util.concurrent.atomic.AtomicBoolean;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

@SuppressWarnings("deprecation")
final class MainScanner implements SurfaceHolder.Callback,Camera.PreviewCallback {
    final MainActivity app;
    private Camera camera;
    private final AtomicBoolean decoding=new AtomicBoolean();
    private int width,height;
    private long last;
    MainScanner(MainActivity app){this.app=app;}
    void open(){
        app.phase=2;app.epoch++;app.main.removeCallbacks(app.tick);
        FrameLayout stage=new FrameLayout(app);
        stage.setBackgroundColor(Color.BLACK);
        SurfaceView live=new SurfaceView(app);
        stage.addView(live);
        TextView caption=app.text(app.t("Scan the Android QR on your PC","扫描电脑上的 Android 配对码"),17,Color.WHITE,true);
        caption.setBackgroundColor(0xb515312f);caption.setGravity(Gravity.CENTER);
        stage.addView(caption,new FrameLayout.LayoutParams(-1,app.dp(72),Gravity.TOP));
        Button back=new Button(app);back.setText(app.t("Cancel","取消"));
        back.setOnClickListener(v->app.home());
        stage.addView(back,new FrameLayout.LayoutParams(-1,app.dp(64),Gravity.BOTTOM));
        live.getHolder().addCallback(this);
        app.body(stage);
    }
    @Override public void surfaceCreated(SurfaceHolder h){
        if(app.scanner!=this)return;
        try{
            camera=Camera.open();
            Camera.Parameters p=camera.getParameters();
            Camera.Size chosen=null;
            for(Camera.Size s:p.getSupportedPreviewSizes()){
                if(chosen==null||Math.abs(s.width-1280)<Math.abs(chosen.width-1280))chosen=s;
            }
            if(chosen!=null)p.setPreviewSize(chosen.width,chosen.height);
            if(p.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            p.setPreviewFormat(ImageFormat.NV21);camera.setParameters(p);
            Camera.Size sz=camera.getParameters().getPreviewSize();
            width=sz.width;height=sz.height;
            Camera.CameraInfo info=new Camera.CameraInfo();Camera.getCameraInfo(0,info);
            camera.setDisplayOrientation((info.orientation-app.getDisplay().getRotation()*90+360)%360);
            camera.setPreviewDisplay(h);camera.setPreviewCallback(this);camera.startPreview();
        }catch(Exception e){close();app.home();app.show(app.t("Camera unavailable","无法使用相机"));}
    }
    @Override public void surfaceDestroyed(SurfaceHolder h){close();}
    @Override public void surfaceChanged(SurfaceHolder h,int fmt,int w,int d){}
    @Override public void onPreviewFrame(byte[] data,Camera from){
        if(camera!=from||data==null||SystemClock.elapsedRealtime()-last<240||!decoding.compareAndSet(false,true))return;
        last=SystemClock.elapsedRealtime();
        final byte[] y=java.util.Arrays.copyOf(data,width*height);
        app.pool.execute(()->{
            try{
                LuminanceSource source=new PlanarYUVLuminanceSource(y,width,height,0,0,width,height,false);
                String raw=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(source))).getText();
                if(!raw.startsWith("CBM1:"))return;
                Station candidate=new Station(raw,true).attach(app);
                app.runOnUiThread(()->{
                    if(app.scanner!=this||!app.live)return;
                    close();app.home();
                    new AlertDialog.Builder(app).setTitle(app.t("Trust this workstation?","信任这台工作站？"))
                      .setMessage(android.text.TextUtils.join("\n",candidate.hosts)+"\n\nSHA-256  "+candidate.pin.substring(0,16)+"…\n\n"+
                        app.t("Compare the fingerprint with your PC before continuing.","请先与电脑上显示的指纹核对。"))
                      .setNegativeButton(app.t("Cancel","取消"),null)
                      .setPositiveButton(app.t("Continue","继续"),(d,w)->{app.station=candidate;app.home();}).show();
                });
            }catch(Exception ignored){}finally{decoding.set(false);}
        });
    }
    void close(){
        if(camera!=null){
            try{camera.setPreviewCallback(null);camera.stopPreview();}catch(Exception ignored){}
            camera.release();camera=null;
        }
    }
}
