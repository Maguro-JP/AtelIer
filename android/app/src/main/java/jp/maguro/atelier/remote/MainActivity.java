package jp.maguro.atelier.remote;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;

/**
 * PC の AtelIer（「ファイル」→「スマホから頼む」）か Company（「スマホをつなぐ」）に出た URL を 1 度だけ打ち、
 * 次からはアプリを開くだけでそのページを出す。頼む・進み具合を見る・出来た絵を見るのは、PC が出すページがそのまま行う。
 * アプリは住所を覚えて開くだけにし、頼みの中身には触らない（PC の側を直せば、アプリを入れ直さずに済む）。
 */
public class MainActivity extends Activity {
    private static final String PREFS = "remote";
    private static final String KEY_URL = "url";
    /** 常時表示（画面をスリープさせない）。入れたかを覚え、次の起動でも同じにする */
    static final String KEY_KEEP_ON = "keep_screen_on";
    private static final int RED = Color.rgb(0xD9, 0x38, 0x1E);

    private WebView web;
    private String host = "";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        applyKeepOn(prefs().getBoolean(KEY_KEEP_ON, false));
        String url = prefs().getString(KEY_URL, "");
        if (url.isEmpty()) {
            showSetup("");
        } else {
            showPage(url);
        }
    }

    private SharedPreferences prefs() {
        return getSharedPreferences(PREFS, MODE_PRIVATE);
    }

    /** URL を打つ画面。打ち間違えても、ここに戻ればいつでも直せる */
    private void showSetup(String current) {
        web = null;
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
            prefs().edit().putString(KEY_URL, url).apply();
            showPage(url);
        });
        box.addView(open);
        box.addView(keepOnSwitch());
        setContentView(box);
    }

    private void showPage(String url) {
        host = String.valueOf(Uri.parse(url).getHost());
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);

        Button change = new Button(this);
        change.setText("URL を変える");
        change.setTextSize(13);
        change.setGravity(Gravity.CENTER);
        change.setOnClickListener(v -> showSetup(prefs().getString(KEY_URL, "")));

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);    // PC のページは進み具合を JavaScript で読み直す
        s.setDomStorageEnabled(true);
        s.setSupportMultipleWindows(false);   // 絵を押したときの別の窓は、同じ画面で開く（戻るで戻れる）
        CookieManager.getInstance().setAcceptCookie(true);   // Company はスマホの登録を cookie で覚える
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                if (host.equals(u.getHost())) {
                    return false;   // PC の住所の中はアプリの中で開く
                }
                startActivity(new Intent(Intent.ACTION_VIEW, u));   // ほかの住所はブラウザーに渡す
                return true;
            }
        });
        box.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        // 下の帯に、常時表示の切り替えと URL を変えるボタンを並べる
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.addView(keepOnSwitch(), new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        bar.addView(change, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        box.addView(bar, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        setContentView(box);
        web.loadUrl(url);
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
            return;
        }
        super.onBackPressed();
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
