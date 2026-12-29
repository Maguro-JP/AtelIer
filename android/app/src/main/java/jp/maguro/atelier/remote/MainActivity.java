package jp.maguro.atelier.remote;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.StatFs;
import android.os.Looper;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.Gravity;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.URLUtil;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONObject;

/**
 * PC の AtelIer（「ファイル」→「スマホから頼む」）か Company（「スマホをつなぐ」）に出た URL を 1 度だけ打ち、
 * 次からはアプリを開くだけでそのページを出す。頼む・進み具合を見る・出来た絵を見るのは、PC が出すページがそのまま行う。
 * アプリは住所を覚えて開くだけにし、頼みの中身には触らない（PC の側を直せば、アプリを入れ直さずに済む）。
 * 覚えた URL が無い（入れ直した）とき・つながらない（PC の住所が替わった）ときは、同じ Wi-Fi の PC を探して自動でつなぎ直す
 * （PcFinder）。Android の自動バックアップは署名が同じ APK にしか戻らず、版ごとに署名が変わる今の APK では引き継げないため。
 * 覚えた合言葉が使える PC にはそのままつなぎ、合言葉が無ければ PC の利用者に「つなぐ」を押してもらって受け取る（PcLink）。
 */
public class MainActivity extends Activity {
    private static final String PREFS = "remote";
    private static final String KEY_URL = "url";
    /** 常時表示（画面をスリープさせない）。入れたかを覚え、次の起動でも同じにする */
    static final String KEY_KEEP_ON = "keep_screen_on";
    /** 最後につないだ PC の名前（atelier-xxxx）。探して複数の PC が見つかったときに、前の PC を選ぶ */
    static final String KEY_PC = "pc_name";
    private static final int RED = Color.rgb(0xD9, 0x38, 0x1E);

    private WebView web;
    private String host = "";
    private final PcHosts pcHosts = new PcHosts();   // WebView の中で開く住所（覚えた PC、その .local の名前、見つけた PC）
    private PcFinder finder;
    private boolean wantFind;   // 探している途中か（裏に回して戻ったときに探し直す）
    private boolean pairing;    // PC に「つなぐ」を頼んで答えを待っている間
    private final PcWatch watch = new PcWatch();   // 開いたままのページの PC が、今も同じ住所にいるか
    private final Handler clock = new Handler(Looper.getMainLooper());
    private final Runnable beat = this::checkPage;
    private boolean onScreen;    // 画面に出ているか（裏に回している間は確かめない）
    private boolean watching;    // 開けたページを見ているか（ページを開けなかったときは、いつもの探し直しに任せる）
    private boolean lostOpen;    // 開いたままのページが届かなくなって探しているか
    private int beatTurn;        // 今の確かめの番号。前のページや、止めたあとに返った答えを使わない
    private TextView findStatus;
    private LinearLayout foundBox;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        applyKeepOn(prefs().getBoolean(KEY_KEEP_ON, false));
        finder = new PcFinder(this, this::onPcFound);
        String url = prefs().getString(KEY_URL, "");
        if (url.isEmpty()) {
            showSetup("");
            startFinding();   // 入れ直したあとの初めての起動。打たせる前に、同じ Wi-Fi の PC を探す
        } else {
            showPage(url);
        }
    }

    @Override
    protected void onPause() {
        onScreen = false;
        restartWatch();
        finder.stop();   // 探すのは電池を使うので、画面に出ている間だけにする（NsdManager の文書の勧め）
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (wantFind) {
            finder.start();
        }
        onScreen = true;
        restartWatch();
    }

    /** 前の確かめを捨てて、画面にページが出ていれば確かめ始める */
    private void restartWatch() {
        beatTurn++;
        clock.removeCallbacks(beat);
        if (onScreen && watching) {
            clock.post(beat);
        }
    }

    /** 今出しているページの住所（ページは IP で開いたあと、PC の名前で開き直すことがある） */
    private Uri pageAddress() {
        String now = web == null ? null : web.getUrl();
        Uri u = Uri.parse(now == null ? "" : now);
        return u.getHost() == null ? Uri.parse(prefs().getString(KEY_URL, "")) : u;
    }

    private boolean answers(Uri page, String token) {
        String h = page.getHost();
        if (h == null) {
            return false;
        }
        if (h.startsWith("[") && h.endsWith("]")) {
            h = h.substring(1, h.length() - 1);   // IPv6 の [] は PcLink.base が付ける
        }
        return PcLink.tokenWorks(h, page.getPort() > 0 ? page.getPort() : 80, token);
    }

    /** 開いたままのページの PC が答えるかを 1 回確かめ、続けて届かなければ同じ Wi-Fi の中を探し直す */
    private void checkPage() {
        int turn = beatTurn;
        Uri page = pageAddress();
        String token = savedToken();
        new Thread(() -> {
            boolean reached = answers(page, token);
            runOnUiThread(() -> {
                if (turn != beatTurn || isFinishing()) {
                    return;
                }
                int next = watch.step(reached);
                if (next == PcWatch.SEARCH) {
                    finder.stop();
                    startFinding();
                    lostOpen = true;
                } else if (next == PcWatch.BACK && lostOpen) {
                    stopFinding();   // 元の住所に戻った。ページは自分の取り直しで続くので、開き直さない
                }
                clock.postDelayed(beat, PcWatch.EVERY_MS);
            });
        }, "atelier-remote-watch").start();
    }

    private void startFinding() {
        wantFind = true;
        lostOpen = false;
        finder.start();
        setFindStatus("同じ Wi-Fi の PC の AtelIer を探しています…（PC で「ファイル」→「スマホから頼む」を入れておきます）");
    }

    private void stopFinding() {
        wantFind = false;
        lostOpen = false;
        finder.stop();
    }

    private void setFindStatus(String text) {
        if (findStatus != null) {
            findStatus.setText(text);
        }
    }

    private String savedToken() {
        String url = prefs().getString(KEY_URL, "");
        if (url.isEmpty()) {
            return "";
        }
        String k = Uri.parse(url).getQueryParameter("k");
        return k == null ? "" : k;
    }

    /** つないだ URL を覚えて開く。次の起動からは開くだけになる */
    private void connect(String url, String pcName) {
        SharedPreferences.Editor e = prefs().edit().putString(KEY_URL, url);
        if (pcName != null && !pcName.isEmpty()) {
            e.putString(KEY_PC, pcName);
        }
        e.apply();
        stopFinding();
        pairing = false;
        showPage(url);
    }

    /**
     * PC が見つかった。覚えた合言葉が使えれば、そのままつなぎ直す（PC の住所が替わっただけ）。使えなければ、
     * 覚えた URL が無いとき（入れ直した）で、前の PC と同じか初めの 1 台なら、PC に「つなぐ」を頼む。それ以外はボタンを出して選ばせる。
     */
    private void onPcFound(String name, String pcHost, int port) {
        pcHosts.add(pcHost);   // 見つけた PC の住所と名前は、つなぎ直したあとも WebView の中で開く
        pcHosts.addName(name);
        String token = savedToken();
        boolean open = lostOpen;
        boolean same = name.equals(prefs().getString(KEY_PC, ""));
        Uri page = open ? pageAddress() : null;
        new Thread(() -> {
            boolean works = PcLink.tokenWorks(pcHost, port, token);
            boolean samePcAnswers = open && !works && same && !PcLink.helloName(pcHost, port).isEmpty();
            boolean pageBack = open && works && answers(page, token);
            runOnUiThread(() -> {
                if (isFinishing() || !wantFind) {
                    return;
                }
                if (open && lostOpen) {
                    if (pageBack) {
                        stopFinding();   // 探している間に元の住所に戻った。書きかけの頼みを消さないよう、開き直さない
                        return;
                    }
                    if (!works && !samePcAnswers) {
                        return;   // ほかの人の PC や、PC の古い住所の知らせ。元の PC が戻ればページは続くので、選ぶ画面に替えない
                    }
                }
                if (works) {
                    connect(PcLink.pageUrl(pcHost, port, token), name);
                    return;
                }
                if (web != null) {
                    showSetup(prefs().getString(KEY_URL, ""));   // つながらないページのままにせず、見つけた PC を選べる画面にする
                }
                addFoundButton(name, pcHost, port);
                String last = prefs().getString(KEY_PC, "");
                boolean noUrl = prefs().getString(KEY_URL, "").isEmpty();
                if (noUrl && !pairing && (last.isEmpty() || last.equals(name))) {
                    pair(name, pcHost, port);
                }
            });
        }, "atelier-remote-check").start();
    }

    private void addFoundButton(String name, String pcHost, int port) {
        if (foundBox == null) {
            return;
        }
        Button b = new Button(this);
        b.setText("PC（" + name + "）につなぐ");
        b.setOnClickListener(v -> pair(name, pcHost, port));
        foundBox.addView(b);
    }

    /** 合言葉を知らない PC に「つなぐ」を頼み、PC の利用者が押すまで待つ。合言葉は同じ Wi-Fi のだれでも頼めるので、黙っては受け取れない */
    private void pair(String name, String pcHost, int port) {
        if (pairing) {
            return;
        }
        pairing = true;
        setFindStatus("PC（" + name + "）が見つかりました。PC の AtelIer に出た窓で「つなぐ」を押してください。");
        new Thread(() -> {
            String id = PcLink.requestPair(pcHost, port);
            if (id == null) {
                runOnUiThread(() -> {
                    pairing = false;
                    setFindStatus("PC（" + name + "）に頼めませんでした。PC の AtelIer の QR を読むか、URL を打ってください。");
                });
                return;
            }
            long end = System.currentTimeMillis() + PcLink.PAIR_WAIT_MS;
            while (System.currentTimeMillis() < end && !isFinishing()) {
                try {
                    Thread.sleep(1000);
                } catch (InterruptedException e) {
                    return;
                }
                String k = PcLink.pollPair(pcHost, port, id);
                if (k == null) {
                    continue;
                }
                runOnUiThread(() -> {
                    if (k.isEmpty()) {
                        pairing = false;
                        setFindStatus("PC で断られました。もう一度つなぐときは、下のボタンを押してください。");
                    } else {
                        connect(PcLink.pageUrl(pcHost, port, k), name);
                    }
                });
                return;
            }
            runOnUiThread(() -> {
                pairing = false;
                setFindStatus("PC で「つなぐ」が押されませんでした。もう一度つなぐときは、下のボタンを押してください。");
            });
        }, "atelier-remote-pair").start();
    }

    private SharedPreferences prefs() {
        return getSharedPreferences(PREFS, MODE_PRIVATE);
    }

    /** URL を打つ画面。打ち間違えても、ここに戻ればいつでも直せる */
    private void showSetup(String current) {
        web = null;
        watching = false;
        lostOpen = false;
        restartWatch();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(20);
        box.setPadding(pad, pad * 2, pad, pad);

        TextView title = new TextView(this);
        title.setText("AtelIer-Remote");
        title.setTextSize(24);
        title.setTextColor(RED);
        box.addView(title);

        TextView how = new TextView(this);
        how.setText("PC の AtelIer で「ファイル」→「スマホから頼む」を入れると URL が出ます。"
                + "スマホと PC を同じ Wi-Fi につなぎ、その URL をここに打ちます（Company の「スマホをつなぐ」の URL も開けます）。");
        how.setTextSize(15);
        how.setPadding(0, dp(12), 0, dp(12));
        box.addView(how);

        // 同じ Wi-Fi の PC を探した結果。見つかればここにボタンが出る（1 台目は自動で PC に「つなぐ」を頼む）
        findStatus = new TextView(this);
        findStatus.setTextSize(14);
        box.addView(findStatus);
        foundBox = new LinearLayout(this);
        foundBox.setOrientation(LinearLayout.VERTICAL);
        box.addView(foundBox);
        Button find = new Button(this);
        find.setText("PC を探す");
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            find.setTooltipText("同じ Wi-Fi の中で、「スマホから頼む」を入れている PC の AtelIer を探します");
        }
        find.setOnClickListener(v -> {
            finder.stop();
            foundBox.removeAllViews();
            startFinding();
        });
        box.addView(find);
        if (wantFind) {
            setFindStatus("同じ Wi-Fi の PC の AtelIer を探しています…");
        }

        EditText field = new EditText(this);
        field.setHint("http://192.168.0.10:8771/?k=...");
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        field.setSingleLine(true);
        field.setText(current);
        box.addView(field, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        TextView error = new TextView(this);
        error.setTextColor(RED);
        box.addView(error);

        Button open = new Button(this);
        open.setText("開く");
        open.setOnClickListener(v -> {
            String url = field.getText().toString().trim();
            Uri u = Uri.parse(url);
            if (u.getHost() == null || !("http".equals(u.getScheme()) || "https".equals(u.getScheme()))) {
                error.setText("http:// で始まる URL を打ってください");
                return;
            }
            connect(url, "");
        });
        box.addView(open);
        Button settings = new Button(this);
        settings.setText("設定");
        settings.setOnClickListener(v -> showRemoteSettings());
        box.addView(settings);
        setContentView(box);
    }

    private void showPage(String url) {
        findStatus = null;
        foundBox = null;
        Uri pageUri = Uri.parse(url);
        host = String.valueOf(pageUri.getHost());
        pcHosts.add(host);
        pcHosts.addName(prefs().getString(KEY_PC, ""));
        // ページは IP で開いたあと PC の名前（.local）で開き直すので、その名前を先に PC に聞いて中で開く住所に足す
        int pagePort = pageUri.getPort() > 0 ? pageUri.getPort() : 80;
        String pageHost = host;
        new Thread(() -> pcHosts.addName(PcLink.helloName(pageHost, pagePort)), "atelier-hello").start();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);    // PC のページは進み具合を JavaScript で読み直す
        s.setDomStorageEnabled(true);
        // PC 側の Remote ページに、Android 端末から実際に取得できた情報だけを渡す。
        web.addJavascriptInterface(new RemoteDeviceInfoBridge(), "AtelIerRemoteDevice");
        s.setSupportMultipleWindows(false);   // 絵を押したときの別の窓は、同じ画面で開く（戻るで戻れる）
        CookieManager.getInstance().setAcceptCookie(true);   // Company はスマホの登録を cookie で覚える
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                if (pcHosts.contains(u.getHost())) {
                    return false;   // PC の住所（覚えた住所・.local の名前・見つけた住所）はアプリの中で開く
                }
                startActivity(new Intent(Intent.ACTION_VIEW, u));   // ほかの住所はブラウザーに渡す
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                // 覚えた PC につながらない（PC の住所が替わった・PC が止まっている）。同じ Wi-Fi の中で PC を探し直し、
                // 覚えた合言葉が使える PC が見つかれば、そこへつなぎ直す
                if (request.isForMainFrame() && (!wantFind || lostOpen)) {
                    finder.stop();
                    startFinding();
                    watching = false;   // ページそのものが無いので、住所が戻っても続きは無い。見つけたら開き直す
                    restartWatch();
                }
            }
        });
        // 「スマホに受け取る」「保存」のリンク。WebView は自分では落とさないので、ここで受けて端末に残す
        web.setDownloadListener((dlUrl, userAgent, disposition, mimetype, length) -> saveDownload(dlUrl, disposition, mimetype));
        box.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        // 接続中の設定入口は Remote ページ内の設定メニューに集約し、WebView の表示領域を確保する。
        setContentView(box);
        web.loadUrl(url);
        watch.opened();
        watching = true;
        restartWatch();
    }

    /**
     * PC の AtelIer が添付で返した絵を、端末の「ピクチャ」の AtelIer-Remote に残す。
     * URL は合言葉の付いたまま（PC は合言葉の無い絵を渡さない）。PC の住所の外の URL は落とさない。
     * Android 10 以上は MediaStore に足す（自分のアプリが足す絵には権限が要らない）。Android 9 以下は
     * 権限なしで書けるアプリ専用の置き場（getExternalFilesDir の Pictures）に書く（共有の置き場は書く権限が要るため）。
     */
    private void saveDownload(String dlUrl, String disposition, String mimetype) {
        Uri u = Uri.parse(dlUrl);
        if (!pcHosts.contains(u.getHost())) {
            Toast.makeText(this, "PC の AtelIer の絵ではないので保存しませんでした", Toast.LENGTH_LONG).show();
            return;
        }
        String mime = mimetype == null || !mimetype.startsWith("image/") ? "image/png" : mimetype;
        String name = URLUtil.guessFileName(dlUrl, disposition, mime);
        Toast.makeText(this, "受け取っています: " + name, Toast.LENGTH_SHORT).show();
        new Thread(() -> {
            String done;
            try {
                done = writePicture(dlUrl, name, mime);
            } catch (Exception e) {
                done = null;
            }
            final String where = done;
            runOnUiThread(() -> Toast.makeText(this,
                    where != null ? "保存しました: " + where : "保存できませんでした。PC と同じ Wi-Fi か確かめてください",
                    Toast.LENGTH_LONG).show());
        }, "atelier-download").start();
    }

    private String writePicture(String dlUrl, String name, String mime) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(dlUrl).openConnection();
        c.setConnectTimeout(8000);
        c.setReadTimeout(30000);
        try {
            if (c.getResponseCode() != 200) {
                throw new IOException("HTTP " + c.getResponseCode());
            }
            try (InputStream in = c.getInputStream()) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    ContentResolver resolver = getContentResolver();
                    ContentValues v = new ContentValues();
                    v.put(MediaStore.Images.Media.DISPLAY_NAME, name);
                    v.put(MediaStore.Images.Media.MIME_TYPE, mime);
                    v.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/AtelIer-Remote");
                    v.put(MediaStore.Images.Media.IS_PENDING, 1);   // 書き終えるまでほかのアプリに見せない
                    Uri item = resolver.insert(MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), v);
                    if (item == null) {
                        throw new IOException("MediaStore に足せませんでした");
                    }
                    try (OutputStream out = resolver.openOutputStream(item)) {
                        if (out == null) {
                            throw new IOException("書き込めませんでした");
                        }
                        copy(in, out);
                    } catch (IOException e) {
                        resolver.delete(item, null, null);   // 書きかけの絵を残さない
                        throw e;
                    }
                    v.clear();
                    v.put(MediaStore.Images.Media.IS_PENDING, 0);
                    resolver.update(item, v, null, null);
                    return "ピクチャ/AtelIer-Remote/" + name;
                }
                File dir = new File(getExternalFilesDir(Environment.DIRECTORY_PICTURES), "AtelIer-Remote");
                if (!dir.isDirectory() && !dir.mkdirs()) {
                    throw new IOException("置き場を作れませんでした");
                }
                File f = new File(dir, name);
                try (OutputStream out = new FileOutputStream(f)) {
                    copy(in, out);
                }
                return f.getAbsolutePath();
            }
        } finally {
            c.disconnect();
        }
    }

    private static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[64 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) {
            out.write(buf, 0, n);
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
            return;
        }
        super.onBackPressed();
    }

    /** Android 端末の実測情報。取得できない項目は JSON に含めず、推定値を返さない。 */
    private final class RemoteDeviceInfoBridge {
        @JavascriptInterface
        public void openSettings() {
            runOnUiThread(() -> showRemoteSettings());
        }

        @JavascriptInterface
        public String getInfo() {
            JSONObject info = new JSONObject();
            try {
                info.put("source", "Android native API");
                info.put("manufacturer", Build.MANUFACTURER);
                info.put("model", Build.MODEL);
                info.put("android", Build.VERSION.RELEASE);
                info.put("sdk", Build.VERSION.SDK_INT);
                info.put("abis", String.join(", ", Build.SUPPORTED_ABIS));
                info.put("hardware", Build.HARDWARE);
                info.put("logical_cpus", Runtime.getRuntime().availableProcessors());
                ActivityManager manager = (ActivityManager) getSystemService(ACTIVITY_SERVICE);
                if (manager != null) {
                    ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
                    manager.getMemoryInfo(memory);
                    info.put("ram_total", memory.totalMem);
                    info.put("ram_available", memory.availMem);
                }
                StatFs storage = new StatFs(Environment.getDataDirectory().getAbsolutePath());
                info.put("storage_total", storage.getTotalBytes());
                info.put("storage_available", storage.getAvailableBytes());
            } catch (Exception e) {
                try { info.put("read_error", e.getClass().getSimpleName()); } catch (Exception ignored) { }
            }
            return info.toString();
        }
    }

    /** Remote の設定は接続画面から分離し、必要なときだけ開く。 */
    private void showRemoteSettings() {
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(18);
        content.setPadding(pad, dp(8), pad, 0);
        TextView currentUrl = new TextView(this);
        String savedUrl = prefs().getString(KEY_URL, "");
        currentUrl.setText("現在の接続先\\n" + (savedUrl.isEmpty() ? "未設定" : savedUrl));
        currentUrl.setTextSize(14);
        currentUrl.setPadding(0, dp(8), 0, dp(12));
        content.addView(currentUrl);
        content.addView(keepOnSwitch());
        Button changeUrl = new Button(this);
        changeUrl.setText("接続先 URL を変更");
        content.addView(changeUrl);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("AtelIer Remote の設定")
                .setView(content)
                .setPositiveButton("閉じる", null)
                .create();
        changeUrl.setOnClickListener(v -> {
            dialog.dismiss();
            showSetup(prefs().getString(KEY_URL, ""));
        });
        dialog.show();
    }

    /**
     * 常時表示の切り替え。PC が描き終わるのを待つ間に画面が消えて進み具合が見えなくなるのを避ける。
     * 窓に FLAG_KEEP_SCREEN_ON を付ける方法にし、WakeLock は使わない（権限が要らず、アプリを裏に回せば
     * システムが普通に画面を消すので、電池を食い続けない）。
     */
    private Switch keepOnSwitch() {
        Switch sw = new Switch(this);
        sw.setText("常時表示");
        sw.setTextSize(13);
        sw.setPadding(dp(12), 0, dp(12), 0);
        sw.setChecked(prefs().getBoolean(KEY_KEEP_ON, false));
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            sw.setTooltipText("入れている間は、スマホの画面をスリープさせません（次に開いたときも同じ）");
        }
        sw.setOnCheckedChangeListener((v, on) -> {
            prefs().edit().putBoolean(KEY_KEEP_ON, on).apply();
            applyKeepOn(on);
        });
        return sw;
    }

    private void applyKeepOn(boolean on) {
        if (on) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

}
