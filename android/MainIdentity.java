package io.github.ctiwsm.codexbridgemobile;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.*;
import javax.crypto.*;

final class MainIdentity {
    private static final String ALIAS="BridgeMobileNative.Device.v1";
    // One nonexportable key per installation. Each route gets its own browser credential.
    static synchronized String credential(String host)throws Exception {
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if(!ks.containsAlias(ALIAS)){
            KeyGenerator g=KeyGenerator.getInstance("HmacSHA256","AndroidKeyStore");
            g.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_SIGN|KeyProperties.PURPOSE_VERIFY)
                   .setDigests(KeyProperties.DIGEST_SHA256).setKeySize(256).build());
            g.generateKey();
        }
        Mac mac=Mac.getInstance("HmacSHA256");
        mac.init(ks.getKey(ALIAS,null));
        byte[] result=mac.doFinal(("Bridge|"+host).getBytes(StandardCharsets.US_ASCII));
        return Base64.encodeToString(result,Base64.NO_WRAP|Base64.NO_PADDING|Base64.URL_SAFE);
    }
    static String digest(String host)throws Exception {
        byte[] value=MessageDigest.getInstance("SHA-256").digest(credential(host).getBytes(StandardCharsets.US_ASCII));
        StringBuilder out=new StringBuilder();
        for(byte b:value)out.append(String.format(java.util.Locale.ROOT,"%02x",b&255));
        return out.toString();
    }
}
