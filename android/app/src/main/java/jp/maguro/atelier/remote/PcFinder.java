package jp.maguro.atelier.remote;

import android.content.Context;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Handler;
import android.os.Looper;

import java.net.InetAddress;
import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Set;

/**
 * 同じ Wi-Fi の中の PC の AtelIer を、NsdManager（DNS-SD）で探す。PC の AtelIer は「スマホから頼む」の受け口を立てると、
 * mDNS の口（atelier/app/phone_link.py の MdnsResponder）で _atelier-remote._tcp を知らせている。
 * アプリを入れ直して URL を忘れても、打ち直さずに PC を見つけるために使う。合言葉はここでは受け取らない（PcLink の /pair）。
 */
final class PcFinder {
    /** PC の phone_link.SERVICE_TYPE から「.local」を外した物。NsdManager は種類を「_名前._tcp」で受ける */
    static final String SERVICE_TYPE = "_atelier-remote._tcp";

    interface Listener {
        /** 見つけて住所まで分かった PC。name は PC の名前（atelier-xxxx）。画面の糸で呼ぶ */
        void onPcFound(String name, String host, int port);
    }

    private final NsdManager nsd;
    private final Listener listener;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayDeque<NsdServiceInfo> toResolve = new ArrayDeque<>();
    private final Set<String> seen = new HashSet<>();
    private NsdManager.DiscoveryListener discovery;
    private boolean resolving;

    PcFinder(Context context, Listener listener) {
        this.nsd = (NsdManager) context.getSystemService(Context.NSD_SERVICE);
        this.listener = listener;
    }

    boolean running() {
        return discovery != null;
    }

    void start() {
        if (discovery != null || nsd == null) {
            return;
        }
        seen.clear();
        discovery = new NsdManager.DiscoveryListener() {
            @Override
            public void onDiscoveryStarted(String type) {
            }

            @Override
            public void onServiceFound(NsdServiceInfo service) {
                // 種類の書き方は機種で末尾の「.」が付いたり付かなかったりするので、頭で比べる
                if (!String.valueOf(service.getServiceType()).startsWith(SERVICE_TYPE)) {
                    return;
                }
                main.post(() -> enqueue(service));
            }

            @Override
            public void onServiceLost(NsdServiceInfo service) {
            }

            @Override
            public void onDiscoveryStopped(String type) {
            }

            @Override
            public void onStartDiscoveryFailed(String type, int errorCode) {
                main.post(() -> discovery = null);
            }

            @Override
            public void onStopDiscoveryFailed(String type, int errorCode) {
            }
        };
        nsd.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, discovery);
    }

    void stop() {
        NsdManager.DiscoveryListener d = discovery;
        discovery = null;
        toResolve.clear();
        if (d != null && nsd != null) {
            try {
                nsd.stopServiceDiscovery(d);
            } catch (IllegalArgumentException ignored) {
                // 始まる前に止めた（listener がまだ登録されていない）
            }
        }
    }

    private void enqueue(NsdServiceInfo service) {
        if (discovery == null || !seen.add(service.getServiceName())) {
            return;
        }
        toResolve.add(service);
        resolveNext();
    }

    /** 古い Android は住所を 1 つずつしか調べられない（2 つ目は FAILURE_ALREADY_ACTIVE）ので、順に調べる */
    @SuppressWarnings("deprecation")
    private void resolveNext() {
        if (resolving || toResolve.isEmpty() || discovery == null) {
            return;
        }
        resolving = true;
        NsdServiceInfo service = toResolve.poll();
        nsd.resolveService(service, new NsdManager.ResolveListener() {
            @Override
            public void onResolveFailed(NsdServiceInfo info, int errorCode) {
                main.post(() -> {
                    resolving = false;
                    if (errorCode == NsdManager.FAILURE_ALREADY_ACTIVE) {
                        toResolve.addFirst(service);   // 調べ中の物が終わってから、もう一度
                        main.postDelayed(PcFinder.this::resolveNext, 500);
                    } else {
                        resolveNext();
                    }
                });
            }

            @Override
            public void onServiceResolved(NsdServiceInfo info) {
                InetAddress address = info.getHost();
                String host = address == null ? "" : address.getHostAddress();
                int port = info.getPort();
                String name = info.getServiceName();
                main.post(() -> {
                    resolving = false;
                    if (discovery != null && !host.isEmpty() && port > 0) {
                        listener.onPcFound(name, host, port);
                    }
                    resolveNext();
                });
            }
        });
    }
}
