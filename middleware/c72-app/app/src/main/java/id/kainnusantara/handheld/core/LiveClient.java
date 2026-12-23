package id.kainnusantara.handheld.core;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.Random;

/**
 * Klien aliran "data seketika" ({@code GET /api/handheld/live}, SSE). Satu utas daemon {@code "kn-live"}; semua
 * callback {@link Sink} berjalan di utas itu (lapisan Android yang memindahkannya ke UI), KECUALI "off" dari
 * {@link #stop()} yang dikirim di utas pemanggil {@code stop()} (hanya bila status benar-benar berubah). Setelah
 * {@code stop()} tidak ada callback susulan dari utas lama. Utas yang mati sendiri (login diperlukan, 401/403,
 * {@code bye auth}) melepas pegangannya sehingga {@link #start()} dapat menyalakan ulang. Tanpa impor Android.
 *
 * <p>Galat HTTP dari {@link Opener}: {@link ApiClient.HttpStatusException} berstatus 401/403 (kunci perangkat/sesi
 * operator tidak sah) diperlakukan seperti {@code bye auth} — status "off", tanpa sambung ulang. Galat lain
 * (IOException, batas baca, EOF, {@code bye restart}) → "connecting" + jeda {@link #backoffMs}.
 */
public final class LiveClient {
    public interface Opener { InputStream open(String url, Map<String, String> headers) throws IOException; }
    public interface Sink { void onSignal(JSONObject change); void onResync(); void onStatus(String status); }
    public interface Sleeper { void sleep(long ms) throws InterruptedException; }

    static final long[] BACKOFF_BASE_MS = {1000, 2000, 5000, 10000, 30000};
    static final long DISABLED_RETRY_MS = 300000;
    /** Klien memutus aliran bila selama ini tanpa byte (detak server tiap 20 dtk). */
    public static final int STALL_MS = 45000;
    /** Topik langganan handheld (diteruskan ke konstruktor). */
    public static final String HANDHELD_TOPICS = "wms,outbound,inbound,transfers,putaway-orders,cycle-count,rfid,handheld,makloon-orders,presence";

    private final Opener opener;
    private final ApiClient api;
    private final Sink sink;
    private final Sleeper sleeper;
    private final Random random;
    private final String topics;

    private volatile Thread thread;
    private volatile InputStream current;
    private volatile String status = "";
    private volatile String lastSeq;
    private int helloCount; // hanya disentuh utas kn-live (satu per waktu)

    public LiveClient(Opener opener, ApiClient api, Sink sink, Sleeper sleeper, Random random, String topics) {
        this.opener = opener; this.api = api; this.sink = sink; this.sleeper = sleeper; this.random = random; this.topics = topics;
    }

    /** Jeda sambung ulang: dasar 1, 2, 5, 10, 30 dtk (terakhir berulang) × (0,8 .. 1,2). */
    public static long backoffMs(int attempt, Random r) {
        long base = BACKOFF_BASE_MS[Math.max(0, Math.min(attempt, BACKOFF_BASE_MS.length - 1))];
        return Math.round(base * (0.8 + 0.4 * r.nextDouble()));
    }

    public synchronized void start() {
        if (thread != null) return;
        Thread t = new Thread(this::run, "kn-live");
        t.setDaemon(true);
        thread = t;
        t.start();
    }

    public synchronized void stop() {
        Thread t = thread;
        thread = null;
        InputStream in = current;
        current = null;
        boolean changed = !"off".equals(status);
        // close() pada aliran yang sedang dibaca bisa menunggu pembaca (kunci aliran JDK) → tutup di utas lepas
        // supaya stop() (dipanggil dari UI) tidak pernah memblokir.
        if (in != null) {
            Thread closer = new Thread(() -> { try { in.close(); } catch (IOException | RuntimeException ignored) { } }, "kn-live-close");
            closer.setDaemon(true);
            closer.start();
        }
        if (t != null) t.interrupt();
        status = "off";
        if (changed) { try { sink.onStatus("off"); } catch (RuntimeException ignored) { } }
    }

    private boolean alive() { return thread == Thread.currentThread(); }

    /** Utas yang berakhir sendiri melepas pegangannya supaya {@link #start()} bisa menyalakan ulang. */
    private synchronized void release() {
        if (thread == Thread.currentThread()) thread = null;
    }

    private void setStatus(String s) {
        if (!alive() || s.equals(status)) return;
        status = s;
        try { sink.onStatus(s); } catch (RuntimeException ignored) { }
    }

    private void run() {
        try { loop(); } finally { release(); }
    }

    private void loop() {
        int attempt = 0;
        while (alive()) {
            setStatus("connecting");
            String bye = null;
            InputStream in = null;
            try {
                Map<String, String> h = api.liveHeaders();
                String seq = lastSeq;
                if (seq != null) h.put("Last-Event-ID", seq);
                in = opener.open(api.liveUrl(topics), h);
                synchronized (this) {
                    if (alive()) current = in;
                    else { try { in.close(); } catch (IOException ignored) { } return; }
                }
                try (BufferedReader r = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8))) {
                    String[] box = new String[1];
                    boolean[] helloSeen = {false};
                    LiveStream ls = new LiveStream((ev, id, data) -> {
                        if ("hello".equals(ev)) {
                            helloSeen[0] = true;
                            boolean resync = parse(data).optBoolean("resync", false);
                            helloCount++;
                            setStatus("live");
                            if (helloCount > 1 || resync) safeResync();
                        } else if ("change".equals(ev)) {
                            JSONObject c = parse(data);
                            if (id != null && !id.isEmpty()) lastSeq = id;
                            else if (c.has("seq")) lastSeq = String.valueOf(c.optLong("seq"));
                            if (alive()) { try { sink.onSignal(c); } catch (RuntimeException ignored) { } }
                        } else if ("bye".equals(ev)) {
                            box[0] = parse(data).optString("reason", "restart");
                        }
                    });
                    String line;
                    while (box[0] == null && alive() && (line = r.readLine()) != null) {
                        ls.line(line);
                        if (helloSeen[0]) attempt = 0;
                    }
                    bye = box[0];
                }
            } catch (ApiClient.ApiException e) {
                if ("LOGIN_REQUIRED".equals(e.code) || e.status == 401 || e.status == 403) { setStatus("off"); return; }
            } catch (ApiClient.HttpStatusException e) {
                if (e.status == 401 || e.status == 403) { setStatus("off"); return; }
            } catch (IOException | RuntimeException e) {
                // putus / batas baca / sambungan ditutup stop(): jatuh ke sambung ulang di bawah
            } finally {
                synchronized (this) { if (in != null && current == in) current = null; }
            }
            if (!alive()) return;
            try {
                if ("auth".equals(bye)) { setStatus("off"); return; }
                if ("disabled".equals(bye)) { setStatus("off"); sleeper.sleep(DISABLED_RETRY_MS); continue; }
                setStatus("connecting");
                sleeper.sleep(backoffMs(attempt++, random));
            } catch (InterruptedException e) {
                return;
            }
        }
    }

    private void safeResync() {
        if (!alive()) return;
        try { sink.onResync(); } catch (RuntimeException ignored) { }
    }

    private static JSONObject parse(String data) {
        try { return new JSONObject(data == null ? "{}" : data); } catch (org.json.JSONException e) { return new JSONObject(); }
    }
}
