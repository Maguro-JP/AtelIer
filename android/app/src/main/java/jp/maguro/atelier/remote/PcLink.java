package jp.maguro.atelier.remote;

import android.net.Uri;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * 見つけた PC の受け口（atelier/app/phone_server.py）と話す。画面の糸では呼ばない（通信は裏の糸で行う）。
 * 覚えている合言葉が使えるかを確かめる（tokenWorks）と、合言葉を知らないときに PC の利用者に「つなぐ」を頼む（/pair）だけを持つ。
 */
final class PcLink {
    static final int PAIR_WAIT_MS = 120_000;   // PC の phone_server.PAIR_WAIT_S と同じ。過ぎたら PC の側でも頼みが消える

    private PcLink() {
    }

    static String base(String host, int port) {
        String h = host.contains(":") ? "[" + host + "]" : host;   // IPv6 の住所は [] で囲む
        return "http://" + h + ":" + port + "/";
    }

    static String pageUrl(String host, int port, String token) {
        return base(host, port) + "?k=" + Uri.encode(token);
    }

    /** 覚えている合言葉で、この PC の状態の口が開けるか。開ければ、PC の住所が替わっただけなので、そのままつなぎ直せる */
    static boolean tokenWorks(String host, int port, String token) {
        if (token == null || token.isEmpty()) {
            return false;
        }
        try {
            return request("GET", base(host, port) + "status?k=" + Uri.encode(token), null).code == 200;
        } catch (IOException e) {
            return false;
        }
    }

    /** PC の名前（atelier-xxxx）。ページが名前（.local）で開き直したときもアプリの中で開くために聞く。届かないときは "" */
    static String helloName(String host, int port) {
        try {
            Reply r = request("GET", base(host, port) + "hello", null);
            if (r.code != 200) {
                return "";
            }
            JSONObject o = new JSONObject(r.body);
            return "AtelIer-Remote".equals(o.optString("app")) ? o.optString("name", "") : "";
        } catch (IOException | JSONException e) {
            return "";
        }
    }

    /** PC に「つなぐ」を頼み、頼みの印を返す。断られた・届かないときは null */
    static String requestPair(String host, int port) {
        try {
            Reply r = request("POST", base(host, port) + "pair", "pair");
            return r.code == 202 ? new JSONObject(r.body).optString("id", null) : null;
        } catch (IOException | JSONException e) {
            return null;
        }
    }

    /** 「つなぐ」の答え。PC で認められたら合言葉、断られた・消えたら ""、まだなら null */
    static String pollPair(String host, int port, String id) {
        try {
            Reply r = request("GET", base(host, port) + "pair?id=" + Uri.encode(id), null);
            if (r.code != 200) {
                return null;
            }
            JSONObject o = new JSONObject(r.body);
            String state = o.optString("state");
            if ("ok".equals(state)) {
                return o.optString("k", "");
            }
            return "wait".equals(state) ? null : "";
        } catch (IOException | JSONException e) {
            return null;   // 一度届かなくても、待つ間は聞き直す
        }
    }

    private static final class Reply {
        final int code;
        final String body;

        Reply(int code, String body) {
            this.code = code;
            this.body = body;
        }
    }

    private static Reply request(String method, String url, String body) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(3000);
            c.setReadTimeout(5000);
            c.setRequestMethod(method);
            c.setRequestProperty("User-Agent", "AtelIer-Remote (Android)");
            if (body != null) {
                byte[] b = body.getBytes("UTF-8");
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(b.length);
                try (OutputStream out = c.getOutputStream()) {
                    out.write(b);
                }
            }
            int code = c.getResponseCode();
            InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            if (in != null) {
                try (InputStream s = in) {
                    byte[] chunk = new byte[4096];
                    int n;
                    while ((n = s.read(chunk)) > 0 && buf.size() < 65536) {
                        buf.write(chunk, 0, n);
                    }
                }
            }
            return new Reply(code, buf.toString("UTF-8"));
        } finally {
            c.disconnect();
        }
    }
}
