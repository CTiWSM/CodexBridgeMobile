import com.android.apksig.*;
import java.io.*;
import java.security.*;
import java.security.cert.X509Certificate;
import java.util.*;
public class Signer {
    public static void main(String[] args)throws Exception {
        if(args.length==3){
            char[] password=new BufferedReader(new InputStreamReader(System.in)).readLine().toCharArray();
            KeyStore store=KeyStore.getInstance("PKCS12");
            try(FileInputStream in=new FileInputStream(args[2])){store.load(in,password);}
            PrivateKey key=(PrivateKey)store.getKey("bridge",password);
            Arrays.fill(password,'\0');
            X509Certificate cert=(X509Certificate)store.getCertificate("bridge");
            ApkSigner.SignerConfig signer=new ApkSigner.SignerConfig.Builder("bridge",key,Collections.singletonList(cert)).build();
            new ApkSigner.Builder(Collections.singletonList(signer)).setInputApk(new File(args[0]))
                .setOutputApk(new File(args[1])).setMinSdkVersion(30).setV1SigningEnabled(false)
                .setV2SigningEnabled(true).setV3SigningEnabled(true).build().sign();
        }
        ApkVerifier.Result result=new ApkVerifier.Builder(new File(args[args.length==1?0:1])).build().verify();
        if(!result.isVerified())throw new GeneralSecurityException("Invalid APK signature "+result.getErrors());
        System.out.println("Signature verified. v2="+result.isVerifiedUsingV2Scheme()+" v3="+result.isVerifiedUsingV3Scheme());
    }
}
