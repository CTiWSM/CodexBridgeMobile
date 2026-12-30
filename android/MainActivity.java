package io.github.ctiwsm.codexbridgemobile;

import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.graphics.*;
import android.graphics.drawable.*;
import android.net.*;
import android.net.http.SslError;
import android.os.*;
import android.view.*;
import android.widget.*;
import android.webkit.*;
import java.util.Locale;
import java.util.Date;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    static final int PAPER=0xfff3f7f6, INK=0xff102f2b, SUB=0xff536c68, GREEN=0xff087465, LIGHT=0xffe4f5ee, LINE=0xffdfe9e6;
    static final String ORIGIN="https://appassets.androidplatform.net";
    static final String PAGE=ORIGIN+"/";
    Station station;
    MainScanner scanner;
    MainTransport transport;
    String language;
    MainOutputs outputs;
    MainLocal local;
    MainBack navigation;
    String pendingJump="";
    boolean autoOnce;
    int discoveryRetries;
    SharedPreferences prefs(){return getSharedPreferences("community-state",MODE_PRIVATE);}
    void handleNotice(Intent intent){
        if(!MainAlerts.OPEN.equals(intent.getAction()))return;
        String id=intent.getStringExtra("thread");
        if(id!=null&&id.matches("[0-9a-f-]{36}"))pendingJump=id;
        if(phase==0)autoOnce=true;
        if(local!=null)local.jump();
    }
    @Override public void onNewIntent(Intent intent){
        super.onNewIntent(intent);handleNotice(intent);
        if("local.mobile.INBOX".equals(intent.getAction())){
            if(web!=null)web.evaluateJavascript("window.bridgeIncoming && window.bridgeIncoming()",null);
            else if(phase==0){home();autoOnce=prefs().getBoolean("auto",true);}
        }
    }
    String t(String en,String zh){return "zh".equals(language)||"auto".equals(language)&&"zh".equals(Locale.getDefault().getLanguage())?zh:en;}
    final Handler main=new Handler(Looper.getMainLooper());
    final ExecutorService pool=Executors.newFixedThreadPool(4);
    final Runnable tick=()->home();
    WebView web;
    FrameLayout frame;
    MainPicker picker;
    MainBiometric biometric;
    long stoppedAt;
    int currentRoute,phase,epoch;
    boolean live;
    int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    LinearLayout.LayoutParams lp(int w,int h){return new LinearLayout.LayoutParams(w,h);}
    GradientDrawable box(int fill,int rad,int edge){
        GradientDrawable d=new GradientDrawable();d.setColor(fill);d.setCornerRadius(dp(rad));
        if(edge!=0)d.setStroke(dp(1),edge);return d;
    }
    LinearLayout line(boolean horizontal){
        LinearLayout v=new LinearLayout(this);v.setOrientation(horizontal?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);
        if(horizontal)v.setGravity(Gravity.CENTER_VERTICAL);return v;
    }
    TextView text(String value,float size,int color,boolean strong){
        TextView v=new TextView(this);v.setText(value);v.setTextSize(size);v.setTextColor(color);
        v.setIncludeFontPadding(false);v.setGravity(Gravity.CENTER_VERTICAL);v.setLineSpacing(dp(2),1);
        if(strong)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        return v;
    }
    void add(LinearLayout parent,View child,int margin){
        LinearLayout.LayoutParams p=lp(-1,-2);p.topMargin=dp(margin);parent.addView(child,p);
    }
    void show(String s){Toast.makeText(this,s,Toast.LENGTH_SHORT).show();}
    void body(View v){frame.removeAllViews();frame.addView(v,new FrameLayout.LayoutParams(-1,-1));}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        language=getSharedPreferences(Station.PREF,0).getString("lang","auto");
        try{station=new Station(getSharedPreferences(Station.PREF,0).getString("routes",null),false).attach(this);}catch(Exception ignored){}
        WebView.setWebContentsDebuggingEnabled(false);
        getWindow().setDecorFitsSystemWindows(false);
        frame=new FrameLayout(this);frame.setBackgroundColor(PAPER);
        frame.setOnApplyWindowInsetsListener((view,insets)->{
            Insets i=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
            view.setPadding(i.left,i.top,i.right,i.bottom);return WindowInsets.CONSUMED;
        });
        setContentView(frame);
        navigation=new MainBack(this);
        autoOnce=prefs().getBoolean("auto",true);
        handleNotice(getIntent());home();
    }
    @Override protected void onResume(){
        super.onResume();live=true;
        if(phase==0)home();
        if(web!=null){
            if(stoppedAt!=0&&SystemClock.elapsedRealtime()-stoppedAt>=60000&&picker!=null&&picker.returning){
                WebView page=web;page.onResume();
                page.evaluateJavascript("window.returnFromLongPicker && window.returnFromLongPicker()",v->{
                    if(page!=web)return;
                    if("true".equals(v))page.setVisibility(View.VISIBLE);
                    else{clearWeb();open(currentRoute);}
                });
            }else if(stoppedAt!=0&&SystemClock.elapsedRealtime()-stoppedAt>=60000){
                clearWeb();open(currentRoute);
            }else{web.setVisibility(View.VISIBLE);web.onResume();}
        }
        if(picker!=null)picker.returning=false;
        stoppedAt=0;
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        if(request==MainOutputs.SAVE){if(outputs!=null)outputs.receive(result,data);return;}
        if(request==MainPicker.PICK){if(picker!=null)picker.receive(result,data);return;}
        super.onActivityResult(request,result,data);
    }
    @Override protected void onStop(){
        if(web!=null){
            stoppedAt=SystemClock.elapsedRealtime();
            web.setVisibility(View.INVISIBLE);
            if(biometric!=null)biometric.cancelPending();
        }
        if(scanner!=null){scanner.close();scanner=null;phase=0;}
        super.onStop();
    }
    @Override protected void onPause(){live=false;main.removeCallbacks(tick);if(web!=null)web.onPause();super.onPause();}
    @Override protected void onDestroy(){navigation.enable(false);live=false;epoch++;main.removeCallbacksAndMessages(null);pool.shutdownNow();clearWeb();super.onDestroy();}
    @Override public void onBackPressed(){if(phase==1)leave();else if(phase==2)home();else super.onBackPressed();}
    void leave(){navigation.back();}
    void clearWeb(){
        navigation.invalidate();
        if(local!=null){local.close();local=null;}
        if(outputs!=null){outputs.close();outputs=null;}
        if(transport!=null){transport.close();transport=null;}
        if(picker!=null){picker.finish(null);picker=null;}
        if(biometric!=null){biometric.close();biometric=null;}
        if(web==null)return;
        WebView old=web;web=null;old.stopLoading();old.setWebViewClient(new WebViewClient());
        if(old.getParent() instanceof ViewGroup)((ViewGroup)old.getParent()).removeView(old);
        old.clearHistory();old.clearCache(true);old.destroy();
        android.webkit.CookieManager.getInstance().removeSessionCookies(null);
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
    }
    TextView action(String title,Runnable fn){
        TextView view=text(title,14,Color.WHITE,true);
        view.setGravity(Gravity.CENTER);view.setMinHeight(dp(49));view.setBackground(box(GREEN,14,0));
        view.setOnClickListener(v->fn.run());return view;
    }
    void scan(){
        if(checkSelfPermission(android.Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{android.Manifest.permission.CAMERA},13);return;
        }
        scanner=new MainScanner(this);scanner.open();
    }
    @Override public void onRequestPermissionsResult(int id,String[] p,int[] grants){
        super.onRequestPermissionsResult(id,p,grants);
        if(id==133){if(local!=null)local.permissionResult(grants.length>0&&grants[0]==PackageManager.PERMISSION_GRANTED);return;}
        if(id==13&&grants.length>0&&grants[0]==PackageManager.PERMISSION_GRANTED)scan();
        else if(id==13)show(t("Camera access is needed to scan your PC code.","需要相机权限才能扫描电脑配对码。"));
    }
    void editEndpoint(Station config,int i){
        autoOnce=false;main.removeCallbacks(tick);
        EditText entry=new EditText(this);
        entry.setSingleLine(true);entry.setHint("192.168.1.20");
        entry.setText(config.display(config.hosts[i]).split(":")[0]);entry.selectAll();
        new AlertDialog.Builder(this).setTitle(config.names[i])
          .setMessage(t("Enter the current LAN IPv4 from the Windows panel. The certificate and pairing must match.",
              "输入 Windows 面板显示的当前局域网 IPv4 地址。证书和配对验证通过后才会保存。"))
          .setView(entry).setOnCancelListener(d->home())
          .setNegativeButton(t("Cancel","取消"),(d,w)->home())
          .setPositiveButton(t("Verify","验证地址"),(d,w)->{
              String ip=entry.getText().toString().trim();
              if(MainDiscovery.wifi(this,ip)==null){show(t("Use an IPv4 on this Wi-Fi.","请输入当前 Wi-Fi 网段内的 IPv4。"));home();return;}
              int version=++epoch;
              pool.execute(()->{
                  boolean ok=false;
                  try{ok=config.locate(config.hosts[i],ip);}catch(Exception ignored){}
                  final boolean accepted=ok;
                  runOnUiThread(()->{
                      if(!live||phase!=0||version!=epoch||station!=config)return;
                      show(accepted?t("Verified","地址已验证"):t("Verification failed. No change.","验证失败，未更改地址。"));home();
                  });
              });
          }).show();
    }
    void home(){
        navigation.enable(false);
        if(scanner!=null){scanner.close();scanner=null;}
        clearWeb();final int cycle=++epoch;phase=0;main.removeCallbacks(tick);
        ScrollView sc=new ScrollView(this);sc.setFillViewport(true);
        LinearLayout content=line(false);content.setPadding(dp(22),dp(20),dp(22),dp(24));sc.addView(content);
        LinearLayout top=line(true);ImageView icon=new ImageView(this);icon.setImageResource(R.drawable.bridge);
        icon.setBackground(box(INK,11,0));icon.setClipToOutline(true);top.addView(icon,lp(dp(36),dp(36)));
        TextView headline=text("Bridge Mobile",19,INK,true);headline.setPadding(dp(10),0,0,0);
        top.addView(headline,new LinearLayout.LayoutParams(0,-2,1));
        TextView lang=text("auto".equals(language)?"Auto":"en".equals(language)?"EN":"中文",14,GREEN,true);
        lang.setGravity(Gravity.CENTER);lang.setBackground(box(0xffe1efea,18,0));
        lang.setOnClickListener(v->new AlertDialog.Builder(this).setTitle("Language / 语言")
            .setItems(new String[]{"Auto","English","简体中文"},(d,w)->{
                language=new String[]{"auto","en","zh"}[w];
                getSharedPreferences(Station.PREF,0).edit().putString("lang",language).apply();home();
            }).show());
        top.addView(lang,lp(dp(68),dp(40)));add(content,top,0);
        LinearLayout card=line(false);card.setPadding(dp(20),dp(20),dp(20),dp(22));
        GradientDrawable bg=new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xff123f39,0xff086957});
        bg.setCornerRadius(dp(22));card.setBackground(bg);
        add(card,text(t("WINDOWS     /     WORKSTATION","WINDOWS     /     工作站"),12,0xffabe6d3,true),0);
        TextView summary=text(station==null?t("Pair your PC","配对电脑"):t("Checking routes","正在检测线路"),24,Color.WHITE,true);
        add(card,summary,12);
        add(card,text(station==null?t("Open Bridge Mobile on Windows and choose Android QR.","在 Windows 上打开 Bridge Mobile，点 Android 扫码。"):
           station.pending()?t("Select a route to finish pairing with your password.","选一条线路，输入连接密码完成配对。"):
           t("Certificate pin verified on every connection.","每次连接均核对证书指纹。"),14,0xffc3e9df,false),9);
        add(content,card,22);
        int waiting=MainBox.pending(this);
        if(waiting>0)add(content,text(t("Waiting to share: "+waiting,"有 "+waiting+" 份分享待处理"),14,GREEN,true),10);
        if(station==null){
            add(content,text(t("First connection","首次连接"),19,INK,true),25);
            add(content,text(t("Scan only a code shown on your own PC. Pairing uses the private network you selected on Windows.","只扫描自己电脑上显示的二维码，连接使用你在 Windows 选择的网络。"),15,SUB,false),10);
        }else{
            LinearLayout section=line(true);
            section.addView(text(t("Connections","选择连接线路"),18,INK,true),new LinearLayout.LayoutParams(0,-2,1));
            TextView refresh=text(t("Refresh","刷新"),14,GREEN,true);refresh.setGravity(Gravity.CENTER);
            refresh.setOnClickListener(v->home());section.addView(refresh,lp(dp(76),dp(44)));add(content,section,16);
            final Station config=station;
            final boolean[] choices=new boolean[config.hosts.length];
            final int[] pending={config.hosts.length},available={0};
            for(int i=0;i<config.hosts.length;i++){
                final int index=i;LinearLayout row=line(true);row.setPadding(dp(14),dp(16),dp(12),dp(16));
                row.setBackground(box(Color.WHITE,19,LINE));
                View sym=new Mark(this,config.vpn[i]?2:0);sym.setBackground(box(config.vpn[i]?0xffefebff:LIGHT,15,0));
                row.addView(sym,lp(dp(46),dp(46)));
                LinearLayout center=line(false);center.setPadding(dp(12),0,dp(4),0);
                TextView label=text(config.names[i],16,INK,true);label.setMaxLines(2);add(center,label,0);
                TextView desc=text(config.hosts[i],12,SUB,false);add(center,desc,4);
                row.addView(center,new LinearLayout.LayoutParams(0,-2,1));
                TextView status=text("…",13,GREEN,true);row.addView(status);add(content,row,i==0?3:12);
                if(!config.vpn[i]){
                    TextView change=text(t("Update LAN address","更新局域网地址"),13,GREEN,true);
                    change.setMinHeight(dp(38));change.setOnClickListener(v->editEndpoint(config,index));add(content,change,0);
                }
                if(!live)continue;
                pool.execute(()->{
                    long start=SystemClock.elapsedRealtime();boolean good=false;String result;
                    try{
                        good=config.locate(config.hosts[index],null);
                        result=good?(SystemClock.elapsedRealtime()-start)+" ms":t("Unavailable","不可用");
                    }catch(javax.net.ssl.SSLException e){result=t("Check certificate","证书不匹配");}
                    catch(Exception e){result=t("Offline","未连接");}
                    final boolean ok=good;final String display=result;
                    runOnUiThread(()->{
                        if(cycle!=epoch||isDestroyed())return;
                        choices[index]=ok;if(ok)available[0]++;
                        if(ok)desc.setText(config.display(config.hosts[index]));
                        status.setText(display);status.setTextColor(ok?GREEN:SUB);
                        if(ok)row.setBackground(box(Color.WHITE,19,0xff95cdbc));
                        row.setOnClickListener(v->{if(ok)open(index);else if(config.vpn[index])vpn();else editEndpoint(config,index);});
                        if(--pending[0]==0){
                            summary.setText(available[0]+t(" of "+config.hosts.length+" online"," / "+config.hosts.length+" 条线路可用"));
                            if(live&&autoOnce&&available[0]>0&&!config.pending()){
                                autoOnce=false;int last=prefs().getInt("last",-1);
                                if(last>=0&&last<choices.length&&choices[last]&&!config.vpn[last]){open(last);return;}
                                for(boolean vpnRoute:new boolean[]{false,true})for(int n=0;n<choices.length;n++)
                                    if(choices[n]&&config.vpn[n]==vpnRoute){open(n);return;}
                            }
                            if(available[0]>0)discoveryRetries=0;
                            if(live)main.postDelayed(tick,available[0]==0&&autoOnce&&discoveryRetries++<2?3000:20000);
                        }
                    });
                });
            }
        }
        add(content,action(t("Scan QR code","扫描配对码"),this::scan),25);
        if(station!=null){
            TextView forget=text(t("Forget workstation","忘记工作站"),14,SUB,true);
            forget.setGravity(Gravity.CENTER);forget.setMinHeight(dp(48));
            forget.setOnClickListener(v->new AlertDialog.Builder(this).setTitle(t("Remove local connection settings?","移除此手机的连接设置？"))
                .setMessage(t("Use Revoke on the PC to invalidate device access.","如需撤销设备权限，请在电脑端点撤销。"))
                .setNegativeButton(t("Cancel","取消"),null).setPositiveButton(t("Forget","忘记"),(d,w)->{
                    stopService(new Intent(this,MainAlerts.class));prefs().edit().clear().apply();pendingJump="";
                    station.forget(this);station=null;home();
                }).show());
            add(content,forget,6);
        }
        add(content,text(t("Private connection   ·   Windows & Android   ·   1.7.0","私有连接    ·    Windows 与 Android    ·    1.7.0"),12,SUB,false),15);
        body(sc);
    }
    void vpn(){
        Intent intent=getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn");
        if(intent!=null)startActivity(intent);else show(t("Check Tailscale or use a LAN route.","请检查 Tailscale 或使用局域网。"));
    }
    boolean internal(Uri u,String ignored){
        return "https".equals(u.getScheme())&&"appassets.androidplatform.net".equals(u.getEncodedAuthority());
    }
    WebResourceResponse resource(Uri uri){
        try{
            if(!internal(uri,"")||uri.getQuery()!=null)throw new java.io.IOException();
            String p=uri.getPath();
            if("/".equals(p))p="/index.html";
            if(!p.matches("/[a-zA-Z0-9_./-]+")||p.contains(".."))throw new java.io.IOException();
            String type=p.endsWith(".html")?"text/html":p.endsWith(".js")?"application/javascript":
                p.endsWith(".css")?"text/css":p.endsWith(".png")?"image/png":p.endsWith(".webmanifest")?"application/manifest+json":"font/woff2";
            java.util.Map<String,String> headers=new java.util.HashMap<>();
            headers.put("Cache-Control","no-store");
            headers.put("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'none'; img-src 'self' data: blob:; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'");
            return new WebResourceResponse(type,"UTF-8",200,"OK",headers,getAssets().open("web"+p));
        }catch(Exception e){
            return new WebResourceResponse("text/plain","UTF-8",403,"Forbidden",null,new java.io.ByteArrayInputStream(new byte[0]));
        }
    }
    void open(int index){
        autoOnce=false;navigation.enable(true);prefs().edit().putInt("last",index).apply();
        currentRoute=index;epoch++;phase=1;main.removeCallbacks(tick);
        String host=station.hosts[index];
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout wrap=line(false),nav=line(true);nav.setBackgroundColor(PAPER);nav.setPadding(dp(16),0,dp(16),0);
        TextView back=text(t("‹  Back","‹  线路"),15,GREEN,true);back.setOnClickListener(v->leave());nav.addView(back,lp(dp(74),dp(44)));
        TextView title=text(station.names[index],14,INK,true);title.setGravity(Gravity.CENTER);nav.addView(title,new LinearLayout.LayoutParams(0,-2,1));
        TextView tls=text("HTTPS",12,GREEN,true);tls.setGravity(Gravity.RIGHT|Gravity.CENTER_VERTICAL);nav.addView(tls,lp(dp(74),dp(44)));
        add(wrap,nav,0);
        try{
            WebView view=new WebView(this);web=view;
            view.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
            view.setBackgroundColor(PAPER);
            WebSettings options=view.getSettings();
            options.setAllowFileAccess(false);options.setAllowContentAccess(false);
            options.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            options.setCacheMode(WebSettings.LOAD_NO_CACHE);options.setGeolocationEnabled(false);
            options.setJavaScriptCanOpenWindowsAutomatically(false);
            options.setUserAgentString(options.getUserAgentString()+" BridgeMobileNative/1.7.0 CBMLang/" +language);
            picker=new MainPicker(this,view,host);view.setWebChromeClient(picker);
            options.setDomStorageEnabled(true);options.setJavaScriptEnabled(true);
            options.setSaveFormData(false);
            view.setWebViewClient(new WebViewClient(){
                @Override public void onPageStarted(WebView v,String url,Bitmap icon){
                    if(v==web&&biometric!=null){biometric.close();biometric=null;}
                    if(v==web&&local!=null){local.close();local=null;}
                    if(v==web&&outputs!=null){outputs.close();outputs=null;}
                    if(v==web&&transport!=null){transport.close();transport=null;}
                }
                @Override public void onPageFinished(WebView v,String url){
                    if(v==web&&biometric==null&&internal(Uri.parse(url),host)){
                        biometric=new MainBiometric(MainActivity.this,v,host,station.names[index]);
                        outputs=new MainOutputs(MainActivity.this,v,host);outputs.connect();
                        local=new MainLocal(MainActivity.this,v,host);local.connect();
                        biometric.connect();transport=new MainTransport(MainActivity.this,v,station,host);transport.connect();
                    }
                }
                @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){
                    return true;
                }
                @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest r){
                    return resource(r.getUrl());
                }
                @Override public void onReceivedSslError(WebView v,SslErrorHandler h,SslError e){
                    h.cancel();if(v==web){home();show(t("Certificate error","证书校验失败"));}
                }
                @Override public void onReceivedError(WebView v,WebResourceRequest req,WebResourceError err){
                    if(v==web&&req.isForMainFrame()){home();show(t("Reload the app","请重启应用"));}
                }
            });
            wrap.addView(view,new LinearLayout.LayoutParams(-1,0,1));body(wrap);
            view.loadUrl(PAGE);
        }catch(Exception e){home();show(t("Check Android System WebView.","请检查 Android 系统网页组件。"));}
    }
    static final class Mark extends View{
        final int kind;
        Mark(Context c,int k){super(c);kind=k;}
        @Override protected void onDraw(Canvas c){
            super.onDraw(c);Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
            p.setStrokeWidth(1.75f);p.setStrokeJoin(Paint.Join.ROUND);p.setStrokeCap(Paint.Cap.ROUND);p.setStyle(Paint.Style.STROKE);
            p.setColor(new int[]{GREEN,0xff366ab1,0xff7453b6,GREEN}[kind]);
            c.scale(getWidth()/36f,getHeight()/36f);
            if(kind==0){
                c.drawArc(5,9,31,34,224,92,false,p);c.drawArc(9,14,27,31,224,92,false,p);
                c.drawArc(13,19,23,28,224,92,false,p);p.setStyle(Paint.Style.FILL);c.drawCircle(18,25.4f,1.5f,p);
            }else if(kind==1){
                Path roof=new Path();roof.moveTo(7,14);roof.lineTo(18,8);roof.lineTo(29,14);roof.close();c.drawPath(roof,p);
                for(int x=11;x<=25;x+=7)c.drawLine(x,17,x,24,p);
                c.drawLine(7,27,29,27,p);
            }else if(kind==2){
                p.setStyle(Paint.Style.FILL);
                for(int i=0;i<3;i++)for(int j=0;j<3;j++){p.setAlpha(i==1||j==1&&i==2?255:82);c.drawCircle(11+j*7,11+i*7,2.35f,p);}
            }else{
                Path a=new Path();a.moveTo(18,4);a.lineTo(30,9);a.lineTo(30,17);a.quadTo(29,26,18,32);a.quadTo(7,26,6,17);a.lineTo(6,9);a.close();c.drawPath(a,p);
                c.drawLine(12,17,16,21,p);c.drawLine(16,21,24,13,p);
            }
        }
    }
}
