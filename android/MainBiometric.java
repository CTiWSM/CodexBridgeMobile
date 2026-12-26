package io.github.ctiwsm.codexbridgemobile;

import android.app.Activity;
import android.content.DialogInterface;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.net.Uri;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.webkit.WebMessage;
import android.webkit.WebMessagePort;
import android.webkit.WebView;
import java.security.*;
import java.security.spec.ECGenParameterSpec;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import org.json.JSONObject;

/** A port for the trusted top-level page only. It never accepts a raw signing request. */
final class MainBiometric {
    private static final String ALIAS="CodexBridge.UserPresence.v1";
    private static final int STRONG=BiometricManager.Authenticators.BIOMETRIC_STRONG;
    private final MainActivity app;
    private final WebView view;
    private final String host;
    private final String name;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private WebMessagePort port;
    private CancellationSignal cancel;
    private int request;
    private boolean closed=false;
    private final Runnable expiry=()->abort("expired");

    MainBiometric(MainActivity app,WebView view,String host,String name){
        this.app=app;this.view=view;this.host=host;this.name=name;
    }
    private boolean trusted(){
        if(closed||app.web!=view||view.getUrl()==null)return false;
        Uri url=Uri.parse(view.getUrl());
        return app.internal(url,host)&&"/".equals(url.getPath())&&url.getQuery()==null;
    }
    void connect(){
        if(!trusted()||port!=null)return;
        WebMessagePort[] channels=view.createWebMessageChannel();
        port=channels[0];
        port.setWebMessageCallback(new WebMessagePort.WebMessageCallback(){
            @Override public void onMessage(WebMessagePort p,WebMessage msg){
                if(p!=port||!trusted()||msg.getData()==null||msg.getData().length()>240)return;
                try{
                    JSONObject job=new JSONObject(msg.getData());
                    int id=job.getInt("id");
                    String op=job.getString("op");
                    if(id<1)return;
                    if("status".equals(op)){status(id);return;}
                    if("cancel".equals(op)){abort("cancel");return;}
                    if(!op.equals("login")&&!op.equals("enroll"))return;
                    String nonce=job.getString("nonce");
                    if(!nonce.matches("[a-zA-Z0-9_-]{43}"))return;
                    start(id,op,nonce);
                }catch(Exception ignored){}
            }
        },ui);
        view.postWebMessage(new WebMessage("BridgeMobile.Biometrics.1",new WebMessagePort[]{channels[1]}),Uri.parse(MainActivity.ORIGIN));
    }
    void close(){
        closed=true;abort("cancel");
        if(port!=null){try{port.close();}catch(Exception ignored){}port=null;}
    }
    private boolean available(){
        BiometricManager m=app.getSystemService(BiometricManager.class);
        return m!=null && m.canAuthenticate(STRONG)==BiometricManager.BIOMETRIC_SUCCESS;
    }
    private void reply(int id,String result,String pub,String signature){
        if(port==null||!trusted())return;
        try{
            JSONObject data=new JSONObject();
            data.put("id",id);data.put("result",result);
            if(pub!=null)data.put("public",pub);
            if(signature!=null)data.put("signature",signature);
            port.postMessage(new WebMessage(data.toString()));
        }catch(Exception ignored){}
    }
    private void status(int id){
        if(!available()){reply(id,"unavailable",null,null);return;}
        app.pool.execute(()->{
            String state="missing";
            try{
                KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
                if(ks.containsAlias(ALIAS)){
                    Signature test=Signature.getInstance("SHA256withECDSA");
                    test.initSign((PrivateKey)ks.getKey(ALIAS,null));
                    state="ready";
                }
            }catch(Exception ignored){}
            String r=state;ui.post(()->reply(id,r,null,null));
        });
    }
    private static synchronized KeyPair signingKey(boolean enroll)throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if(ks.containsAlias(ALIAS)){
            try{
                PrivateKey key=(PrivateKey)ks.getKey(ALIAS,null);
                Signature test=Signature.getInstance("SHA256withECDSA");
                test.initSign(key);
                return new KeyPair(ks.getCertificate(ALIAS).getPublicKey(),key);
            }catch(android.security.keystore.KeyPermanentlyInvalidatedException e){
                if(!enroll)throw e;
                ks.deleteEntry(ALIAS);
            }catch(UnrecoverableKeyException e){
                if(!enroll)throw e;
                ks.deleteEntry(ALIAS);
            }
        }
        if(!enroll)throw new InvalidKeyException();
        KeyPairGenerator gen=KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC,"AndroidKeyStore");
        gen.initialize(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(true)
            .setUserAuthenticationParameters(0,KeyProperties.AUTH_BIOMETRIC_STRONG)
            .setInvalidatedByBiometricEnrollment(true).build());
        return gen.generateKeyPair();
    }
    private void start(int id,String op,String nonce){
        if(cancel!=null||!app.live||!available()){reply(id,"unavailable",null,null);return;}
        request=id;CancellationSignal signal=cancel=new CancellationSignal();
        ui.postDelayed(expiry,76000);
        app.pool.execute(()->{
            try{
                KeyPair pair=signingKey(op.equals("enroll"));
                Signature sig=Signature.getInstance("SHA256withECDSA");
                sig.initSign(pair.getPrivate());
                String pub=Base64.getEncoder().encodeToString(pair.getPublic().getEncoded());
                byte[] bytes=("CBM-BIO-1|"+op+"|"+host+"|"+nonce+"|"+pub).getBytes(StandardCharsets.US_ASCII);
                ui.post(()->prompt(signal,op,pub,sig,bytes));
            }catch(Exception e){ui.post(()->{if(cancel==signal)abort("missing");});}
        });
    }
    private void abort(String reason){
        if(cancel==null)return;
        CancellationSignal old=cancel;cancel=null;
        ui.removeCallbacks(expiry);old.cancel();reply(request,reason,null,null);
    }
    private void prompt(CancellationSignal token,String action,String pub,Signature sig,byte[] message){
        if(token!=cancel)return;
        if(!trusted()||!app.live){abort("cancel");return;}
        boolean enrolling="enroll".equals(action);
        try{
            BiometricPrompt prompt=new BiometricPrompt.Builder(app)
               .setTitle(enrolling?app.t("Enable fingerprint login","启用指纹登录"):app.t("Fingerprint login","指纹登录"))
               .setSubtitle("Codex Bridge  ·  "+name)
               .setDescription(enrolling?app.t("Unlock the paired routes on this device.","确认后可在这台手机上通过指纹登录所有已配对线路。"):app.t("Confirm your identity to open Windows chats.","验证指纹，解锁当前 Windows 对话。"))
               .setAllowedAuthenticators(STRONG)
               .setNegativeButton(enrolling?app.t("Skip","暂不启用"):app.t("Use password","使用密码"),app.getMainExecutor(),
                   (dlg,which)->{if(cancel==token)abort("cancel");}).build();
            prompt.authenticate(new BiometricPrompt.CryptoObject(sig),token,app.getMainExecutor(),
                new BiometricPrompt.AuthenticationCallback(){
                    @Override public void onAuthenticationError(int code,CharSequence msg){
                        if(cancel!=token)return;
                        abort(code==BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED||code==BiometricPrompt.BIOMETRIC_ERROR_CANCELED?
                              "cancel":"unavailable");
                    }
                    @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result){
                        if(cancel!=token||!trusted())return;
                        try{
                            Signature allowed=result.getCryptoObject().getSignature();
                            if(allowed!=sig)throw new InvalidKeyException();
                            allowed.update(message);
                            String proof=Base64.getEncoder().encodeToString(allowed.sign());
                            ui.removeCallbacks(expiry);cancel=null;
                            reply(request,"ok",pub,proof);
                        }catch(Exception e){abort("missing");}
                    }
                });
        }catch(Exception e){abort("unavailable");}
    }
    void cancelPending(){abort("cancel");}
}
