package jp.maguro.atelier.remote;

import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * WebView の中で開く PC の住所の一覧。覚えた URL の住所、その PC の名前（atelier-xxxx.local）、PcFinder が見つけた住所を持つ。
 * ページは IP で開いたあと、PC の名前（.local）で開き直す。前は覚えた住所の 1 つとしか比べず、開き直しを外のブラウザーに渡して、
 * アプリから出てしまった。ここに無い住所だけを外のブラウザーに渡す。
 * Android に依らない Java だけで書き、手元の javac と java で試せるようにする（tests/test_android_pc_hosts.py）。
 * 画面の糸と通信の糸の両方から触るので、糸に安全な集合にする。
 */
final class PcHosts {
    private final Set<String> hosts = ConcurrentHashMap.newKeySet();

    private static String norm(String host) {
        if (host == null) {
            return "";
        }
        String h = host.trim().toLowerCase(Locale.ROOT);
        if (h.startsWith("[") && h.endsWith("]")) {
            h = h.substring(1, h.length() - 1);   // IPv6 の [] は外して比べる
        }
        return h.endsWith(".") ? h.substring(0, h.length() - 1) : h;
    }

    /** 住所（IP か名前）を足す。空は足さない */
    void add(String host) {
        String h = norm(host);
        if (!h.isEmpty()) {
            hosts.add(h);
        }
    }

    /** PC の名前（atelier-xxxx）を足す。.local の付いた名前で開くので、付けて足す */
    void addName(String name) {
        String n = norm(name);
        if (n.isEmpty()) {
            return;
        }
        add(n.endsWith(".local") ? n : n + ".local");
    }

    /** アプリの中（WebView）で開いてよい住所か */
    boolean contains(String host) {
        String h = norm(host);
        return !h.isEmpty() && hosts.contains(h);
    }
}
