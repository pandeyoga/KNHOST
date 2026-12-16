package id.kainnusantara.handheld.core;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import org.json.JSONObject;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.Executors;
import java.util.function.BooleanSupplier;

/** Tes host klien SSE seketika: pengurai, sambung ulang + Last-Event-ID, bye, 401, batas diam, jeda, topik. */
public final class LiveTest {
    static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError("GAGAL: " + label);
        System.out.println("PASS " + label);
    }

    interface Script { void run(int conn, HttpExchange ex, OutputStream out) throws Exception; }

    static void write(OutputStream o, String s) throws IOException { o.write(s.getBytes(StandardCharsets.UTF_8)); o.flush(); }

    static boolean waitFor(BooleanSupplier c, long ms) throws InterruptedException {
        long end = System.currentTimeMillis() + ms;
        while (System.currentTimeMillis() < end) { if (c.getAsBoolean()) return true; Thread.sleep(10); }
        return c.getAsBoolean();
    }

    static final class Rec implements LiveClient.Sink {
        final List<String> status = Collections.synchronizedList(new ArrayList<>());
        final List<JSONObject> signals = Collections.synchronizedList(new ArrayList<>());
        volatile int resyncs;
        volatile boolean throwOnSignal;
        public void onSignal(JSONObject c) { signals.add(c); if (throwOnSignal) throw new IllegalStateException("sink rusak"); }
        public void onResync() { resyncs++; }
        public void onStatus(String s) { status.add(s); }
    }

    static final class Fixture {
        final HttpServer srv;
        final List<String> heads = Collections.synchronizedList(new ArrayList<>());
        final List<String> uris = Collections.synchronizedList(new ArrayList<>());
        volatile int conns;
        Fixture(Script s) throws IOException {
            srv = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            srv.setExecutor(Executors.newCachedThreadPool(r -> { Thread t = new Thread(r); t.setDaemon(true); return t; }));
            srv.createContext("/", ex -> {
                int n = ++conns;
                uris.add(ex.getRequestURI().toString());
                heads.add("dk=" + ex.getRequestHeaders().getFirst("X-Device-Key") + " auth=" + ex.getRequestHeaders().getFirst("Authorization")
                        + " acc=" + ex.getRequestHeaders().getFirst("Accept") + " lei=" + ex.getRequestHeaders().getFirst("Last-Event-ID"));
                try {
                    s.run(n, ex, null);
                } catch (Exception e) { /* klien memutus */ } finally { ex.close(); }
            });
            srv.start();
        }
        String base() { return "http://127.0.0.1:" + srv.getAddress().getPort(); }
        void sse(HttpExchange ex) throws IOException {
            ex.getResponseHeaders().add("Content-Type", "text/event-stream");
            ex.sendResponseHeaders(200, 0);
        }
    }

    static ApiClient api(String base, String token) {
        return new ApiClient(new ApiClient.HttpTransport(3000, 3000, true), new ApiClient.Credentials() {
            public String baseUrl() { return base; }
            public String deviceKey() { return "dk_uji"; }
            public String userToken() { return token; }
        }, null, () -> 0);
    }

    static LiveClient client(Fixture f, ApiClient api, Rec rec, List<Long> sleeps, int streamReadMs) {
        ApiClient.HttpTransport t = new ApiClient.HttpTransport(3000, 3000, true, streamReadMs);
        return new LiveClient(t::openStream, api, rec, ms -> { sleeps.add(ms); }, new Random(7), "wms,outbound");
    }

    public static void main(String[] a) {
        try {
            run();
            System.exit(0);
        } catch (Throwable t) {
            t.printStackTrace();
            System.exit(1); // server uji berutas non-daemon: tanpa ini JVM menggantung saat gagal
        }
    }

    static void run() throws Exception {
        // ── pengurai ────────────────────────────────────────────────────────
        List<String> ev = new ArrayList<>();
        LiveStream ls = new LiveStream((e, id, d) -> ev.add(e + "|" + id + "|" + d));
        for (String l : new String[]{": ping", "event: change", "id: 7", "data: {\"a\":1,", "data: \"b\":2}", "", "event: hello", "data:{\"x\":1}", "", "data: tanpa-nama", ""})
            ls.line(l);
        check(ev.size() == 4 && ev.get(0).equals("ping|null|null"), "urai: komentar → ping");
        check(ev.get(1).equals("change|7|{\"a\":1,\n\"b\":2}"), "urai: data multi-baris digabung \\n, id ikut event");
        check(ev.get(2).equals("hello|null|{\"x\":1}"), "urai: 'data:' tanpa spasi; id tidak bocor ke event berikut");
        check(ev.get(3).equals("message|null|tanpa-nama"), "urai: event tanpa nama = message");

        // ── backoff & topik ─────────────────────────────────────────────────
        long[][] rng = {{800, 1200}, {1600, 2400}, {4000, 6000}, {8000, 12000}, {24000, 36000}, {24000, 36000}};
        Random rr = new Random(1);
        boolean okB = true;
        for (int i = 0; i < 200; i++) for (int at = 0; at < 6; at++) { long v = LiveClient.backoffMs(at, rr); okB &= v >= rng[at][0] && v <= rng[at][1]; }
        check(okB, "backoffMs percobaan 0..5 dalam rentang ±20 %");
        check("putaway-orders".equals(TaskKind.liveTopic("putaway_in")) && "transfers".equals(TaskKind.liveTopic("transfer_in"))
                && "outbound".equals(TaskKind.liveTopic("outbound_so")) && "outbound".equals(TaskKind.liveTopic("outbound_sample"))
                && "cycle-count".equals(TaskKind.liveTopic("cycle_count")) && "rfid".equals(TaskKind.liveTopic("print_verify"))
                && "handheld".equals(TaskKind.liveTopic("registration")) && "wms".equals(TaskKind.liveTopic("cutting")), "liveTopic tujuh jenis (delapan kode)");

        // ── hello → live, change, tutup → sambung ulang + Last-Event-ID, hello kedua → resync, bye auth → off ──
        Fixture f1 = new Fixture((n, ex, o) -> {
            f1ref[0].sse(ex);
            OutputStream out = ex.getResponseBody();
            if (n == 1) {
                write(out, "event: hello\ndata: {\"seq\": 5, \"resync\": false, \"hea");   // terpotong antar-baca
                Thread.sleep(80);
                write(out, "rtbeat_s\": 20}\n\n: ping\n\nevent: change\nid: 6\ndata: {\"seq\":6,\"topics\":[\"outbound\"],\"exact\":false}\n\n");
                Thread.sleep(80);
            } else {
                write(out, "event: hello\ndata: {\"seq\": 6, \"resync\": false, \"heartbeat_s\": 20}\n\n");
                Thread.sleep(80);
                write(out, "event: bye\ndata: {\"reason\": \"auth\"}\n\n");
            }
        });
        f1ref[0] = f1;
        Rec r1 = new Rec();
        List<Long> sl1 = Collections.synchronizedList(new ArrayList<>());
        LiveClient c1 = client(f1, api(f1.base(), "tok"), r1, sl1, 45000);
        c1.start(); c1.start();
        check(waitFor(() -> r1.status.contains("off"), 6000), "alur: berakhir 'off' setelah bye auth");
        Thread.sleep(200);
        check(r1.status.equals(List.of("connecting", "live", "connecting", "live", "off")), "status: connecting→live→connecting→live→off, tanpa duplikat: " + r1.status);
        check(f1.conns == 2, "bye auth: tanpa sambung ulang (2 koneksi, start() idempoten)");
        check(r1.signals.size() == 1 && r1.signals.get(0).getJSONArray("topics").getString(0).equals("outbound"), "change → onSignal berisi topics outbound");
        check(f1.heads.get(0).contains("lei=null") && f1.heads.get(1).contains("lei=6"), "sambung ulang membawa Last-Event-ID = id terakhir");
        check(r1.resyncs == 1, "hello kedua → onResync (hello pertama tidak)");
        check(sl1.size() == 1 && sl1.get(0) >= 800 && sl1.get(0) <= 1200, "jeda sambung ulang pertama ≈ 1 dtk ±20 %");
        check(f1.heads.get(0).contains("dk=dk_uji") && f1.heads.get(0).contains("auth=Bearer tok") && f1.heads.get(0).contains("acc=text/event-stream"),
                "header: X-Device-Key + Bearer + Accept SSE");
        check(f1.uris.get(0).equals("/api/handheld/live?topics=wms%2Coutbound"), "URL: topics ter-encode");

        // ── hello resync:true → onResync pada hello pertama; sink melempar tidak mematikan loop ──
        Fixture f2 = new Fixture((n, ex, o) -> {
            f2ref[0].sse(ex);
            OutputStream out = ex.getResponseBody();
            write(out, "event: hello\ndata: {\"seq\": 9, \"resync\": true, \"heartbeat_s\": 20}\n\n");
            write(out, "event: change\nid: 10\ndata: {\"seq\":10,\"topics\":[\"wms\"]}\n\nevent: change\nid: 11\ndata: {\"seq\":11,\"topics\":[\"wms\"]}\n\n");
            Thread.sleep(150);
            write(out, "event: bye\ndata: {\"reason\": \"disabled\"}\n\n");
        });
        f2ref[0] = f2;
        Rec r2 = new Rec(); r2.throwOnSignal = true;
        List<Long> sl2 = Collections.synchronizedList(new ArrayList<>());
        Thread[] gate = new Thread[1];
        ApiClient.HttpTransport t2 = new ApiClient.HttpTransport(3000, 3000, true, 45000);
        LiveClient c2 = new LiveClient(t2::openStream, api(f2.base(), "tok"), r2, ms -> { sl2.add(ms); throw new InterruptedException(); }, new Random(3), "wms");
        c2.start();
        check(waitFor(() -> sl2.size() == 1, 6000), "bye disabled → tidur 300000 ms");
        check(sl2.get(0) == 300000L && r2.resyncs == 1 && r2.signals.size() == 2, "resync:true di hello pertama; sink melempar tidak mematikan loop (2 sinyal)");
        check(r2.status.contains("off"), "bye disabled → status off");

        // ── 401 → off tanpa sambung ulang; 403 sama ─────────────────────────
        Fixture f3 = new Fixture((n, ex, o) -> {
            byte[] b = "{\"detail\":\"x\"}".getBytes(StandardCharsets.UTF_8);
            ex.sendResponseHeaders(401, b.length);
            ex.getResponseBody().write(b);
        });
        Rec r3 = new Rec();
        List<Long> sl3 = Collections.synchronizedList(new ArrayList<>());
        LiveClient c3 = client(f3, api(f3.base(), "tok"), r3, sl3, 45000);
        c3.start();
        check(waitFor(() -> r3.status.contains("off"), 4000), "HTTP 401 → off");
        Thread.sleep(150);
        check(f3.conns == 1 && sl3.isEmpty(), "HTTP 401: tanpa sambung ulang");

        // ── tanpa token operator → LOGIN_REQUIRED → off, tanpa membuka koneksi ──
        Rec r4 = new Rec();
        LiveClient c4 = client(f3, api(f3.base(), ""), r4, new ArrayList<>(), 45000);
        int before = f3.conns;
        c4.start();
        check(waitFor(() -> r4.status.contains("off"), 3000) && f3.conns == before, "tanpa token operator: off, tidak ada koneksi");
        try { api("http://x", "").liveHeaders(); check(false, "liveHeaders harus melempar"); }
        catch (ApiClient.ApiException e) { check("LOGIN_REQUIRED".equals(e.code), "liveHeaders: LOGIN_REQUIRED tanpa token"); }

        // ── server diam → batas baca → sambung ulang ────────────────────────
        Fixture f5 = new Fixture((n, ex, o) -> {
            f5ref[0].sse(ex);
            OutputStream out = ex.getResponseBody();
            write(out, "event: hello\ndata: {\"seq\": 1, \"resync\": false, \"heartbeat_s\": 20}\n\n");
            if (n == 1) Thread.sleep(3000);
            else write(out, "event: bye\ndata: {\"reason\": \"auth\"}\n\n");
        });
        f5ref[0] = f5;
        Rec r5 = new Rec();
        List<Long> sl5 = Collections.synchronizedList(new ArrayList<>());
        LiveClient c5 = client(f5, api(f5.base(), "tok"), r5, sl5, 400);
        c5.start();
        check(waitFor(() -> r5.status.contains("off"), 6000), "diam melewati batas baca → putus, sambung ulang");
        check(f5.conns == 2 && sl5.size() == 1 && r5.resyncs == 1, "batas baca: 2 koneksi, 1 jeda, hello kedua → resync");

        // ── stop() menutup aliran, status off; start() lagi berfungsi ───────
        Fixture f6 = new Fixture((n, ex, o) -> {
            f6ref[0].sse(ex);
            OutputStream out = ex.getResponseBody();
            write(out, "event: hello\ndata: {\"seq\": 1, \"resync\": false, \"heartbeat_s\": 20}\n\n");
            Thread.sleep(5000);
        });
        f6ref[0] = f6;
        Rec r6 = new Rec();
        LiveClient c6 = client(f6, api(f6.base(), "tok"), r6, new ArrayList<>(), 45000);
        c6.start();
        check(waitFor(() -> r6.status.contains("live"), 4000), "stop: sebelumnya live");
        long t0 = System.currentTimeMillis();
        c6.stop();
        check("off".equals(r6.status.get(r6.status.size() - 1)), "stop → status off");
        Thread.sleep(300);
        check(f6.conns == 1 && System.currentTimeMillis() - t0 < 2500, "stop: tidak sambung ulang, kembali cepat");
        r6.status.clear();
        c6.start();
        check(waitFor(() -> f6.conns == 2 && r6.status.contains("live"), 4000), "start() setelah stop() menyambung lagi");
        c6.stop();
        check(f6.heads.size() == 2, "stop/start: dua koneksi tercatat");

        // ── konstanta bernama ───────────────────────────────────────────────
        check(LiveClient.STALL_MS == 45000 && ApiClient.HttpTransport.DEFAULT_STREAM_READ_MS == LiveClient.STALL_MS, "konstanta STALL_MS 45000 dipakai ApiClient");
        check("wms,outbound,inbound,transfers,putaway-orders,cycle-count,rfid,handheld,makloon-orders,presence".equals(LiveClient.HANDHELD_TOPICS), "konstanta HANDHELD_TOPICS (GRG: + makloon-orders)");

        // ── bisa dinyalakan ulang setelah mati sendiri (LOGIN_REQUIRED) ─────
        Fixture[] fa = new Fixture[1];
        fa[0] = new Fixture((n, ex, o) -> {
            fa[0].sse(ex);
            write(ex.getResponseBody(), "event: hello\ndata: {\"seq\": 1, \"resync\": false, \"heartbeat_s\": 20}\n\n");
            Thread.sleep(3000);
        });
        String[] tok = {""};
        ApiClient apiA = new ApiClient(new ApiClient.HttpTransport(3000, 3000, true), new ApiClient.Credentials() {
            public String baseUrl() { return fa[0].base(); }
            public String deviceKey() { return "dk_uji"; }
            public String userToken() { return tok[0]; }
        }, null, () -> 0);
        Rec ra = new Rec();
        LiveClient ca = client(fa[0], apiA, ra, new ArrayList<>(), 45000);
        ca.start();
        check(waitFor(() -> ra.status.contains("off"), 3000) && fa[0].conns == 0, "LOGIN_REQUIRED → off sendiri");
        tok[0] = "tok";
        ca.start();
        check(waitFor(() -> ra.status.contains("live"), 4000) && fa[0].conns == 1, "start() setelah mati sendiri menyambung lagi");
        ca.stop();

        // ── setelah stop(): tak ada callback lagi; stop() saat sudah off tidak mengulang 'off' ──
        Fixture[] fb = new Fixture[1];
        List<Boolean> broken = Collections.synchronizedList(new ArrayList<>());
        fb[0] = new Fixture((n, ex, o) -> {
            fb[0].sse(ex);
            OutputStream out = ex.getResponseBody();
            write(out, "event: hello\ndata: {\"seq\": 1, \"resync\": false, \"heartbeat_s\": 20}\n\n");
            if (n == 1) {
                Thread.sleep(400);
                write(out, "event: change\nid: 1\ndata: {\"seq\":1,\"topics\":[\"wms\"]}\n\n");
                Thread.sleep(2000);
            } else {
                try {
                    for (int i = 0; i < 100; i++) { Thread.sleep(50); write(out, ": ping\n\n"); }
                    broken.add(false);
                } catch (IOException e) { broken.add(true); }
            }
        });
        Rec rb = new Rec();
        LiveClient cb = client(fb[0], api(fb[0].base(), "tok"), rb, new ArrayList<>(), 45000);
        cb.start();
        check(waitFor(() -> rb.status.contains("live"), 4000), "stop-callback: live");
        cb.stop();
        int offs = rb.status.size();
        cb.stop();
        check(rb.status.size() == offs && "off".equals(rb.status.get(offs - 1)), "stop() kedua: 'off' tidak diulang");
        Thread.sleep(800);
        check(rb.signals.isEmpty() && rb.status.size() == offs && rb.resyncs == 0, "setelah stop(): tak ada callback susulan");
        cb.start();
        check(waitFor(() -> fb[0].conns == 2 && rb.status.contains("live"), 4000), "stop-callback: start ulang");
        Thread.sleep(300);
        cb.stop();
        check(waitFor(() -> !broken.isEmpty(), 6000) && broken.get(0), "stop() menutup aliran sambungan baru (pegangan tak tertimpa utas lama)");

        // ── 403 = off tanpa sambung ulang ───────────────────────────────────
        Fixture f7 = new Fixture((n, ex, o) -> { ex.sendResponseHeaders(403, -1); });
        Rec r7 = new Rec();
        List<Long> sl7 = Collections.synchronizedList(new ArrayList<>());
        client(f7, api(f7.base(), "tok"), r7, sl7, 45000).start();
        check(waitFor(() -> r7.status.contains("off"), 4000), "HTTP 403 → off");
        Thread.sleep(150);
        check(f7.conns == 1 && sl7.isEmpty(), "HTTP 403: tanpa sambung ulang");

        // ── bye restart → connecting + jeda + sambung ulang; hello mereset percobaan; utas daemon bernama ──
        Fixture[] f8 = new Fixture[1];
        f8[0] = new Fixture((n, ex, o) -> {
            f8[0].sse(ex);
            OutputStream out = ex.getResponseBody();
            write(out, "event: hello\ndata: {\"seq\": 1, \"resync\": false, \"heartbeat_s\": 20}\n\n");
            if (n == 1) write(out, "event: bye\ndata: {\"reason\": \"restart\"}\n\n");
            else if (n == 2) { /* tutup begitu saja */ }
            else write(out, "event: bye\ndata: {\"reason\": \"auth\"}\n\n");
        });
        Rec r8 = new Rec();
        List<Long> sl8 = Collections.synchronizedList(new ArrayList<>());
        List<Thread> th8 = Collections.synchronizedList(new ArrayList<>());
        ApiClient.HttpTransport t8 = new ApiClient.HttpTransport(3000, 3000, true);
        LiveClient c8 = new LiveClient(t8::openStream, api(f8[0].base(), "tok"), r8, ms -> { sl8.add(ms); th8.add(Thread.currentThread()); }, new Random(5), "wms");
        c8.start();
        check(waitFor(() -> r8.status.contains("off"), 6000), "bye restart: sambung ulang sampai bye auth");
        check(f8[0].conns == 3 && sl8.size() == 2, "bye restart + EOF: dua jeda, tiga koneksi");
        check(sl8.get(0) >= 800 && sl8.get(0) <= 1200 && sl8.get(1) >= 800 && sl8.get(1) <= 1200, "hello mereset percobaan: kedua jeda ≈ 1 dtk");
        check(th8.get(0).isDaemon() && "kn-live".equals(th8.get(0).getName()), "utas jeda: daemon bernama kn-live");

        reloadGate();
        docIdsReachScreen();
    }

    // ── Tulis Tag & Pendaftaran ikut sinyal (Task 18): aturan muat-ulang-diam + tunda saat radio menulis ──
    static JSONObject sig(String json) { return new JSONObject(json); }

    static final long GAP = LiveReload.MIN_GAP_MS;

    /** Jam & penjadwal tiruan: waktu maju manual; tiap {@code after(ms)} dicatat (Android: Handler.postDelayed). */
    static final class Jam implements LiveReload.Clock, LiveReload.Timer {
        long t = 1_000_000L;
        final List<Long> jadwal = new ArrayList<>();
        public long now() { return t; }
        public void after(long delayMs) { jadwal.add(delayMs); }
        void maju(long ms) { t += ms; }
    }

    static void reloadGate() {
        Jam j = new Jam();
        LiveReload tag = LiveReload.tagWrite(j, j);
        check(tag.onSignal(sig("{\"topics\":[\"inventory\"]}"), false), "tulis tag: topik inventory → muat sekarang");
        check(!tag.finish(false), "tulis tag: muat selesai tanpa susulan");
        j.maju(GAP);
        check(tag.onSignal(sig("{\"topics\":[\"wms\",\"rfid\"]}"), false) && !tag.finish(false), "tulis tag: topik rfid (di antara topik lain) → muat");
        j.maju(GAP);
        check(!tag.onSignal(sig("{\"topics\":[\"handheld\"]}"), false), "tulis tag: topik handheld saja TIDAK memuat (ulasan akhir M1: tulis tag kini membawa rfid)");
        check(!tag.onSignal(sig("{\"topics\":[\"outbound\"]}"), false) && !tag.release(false), "tulis tag: topik lain diabaikan (dan tidak menunda apa pun)");
        check(!tag.onSignal(sig("{\"topics\":[\"presence\"]}"), false) && !tag.onSignal(sig("{}"), false), "tulis tag: presence-saja / tanpa topik diabaikan");
        check(j.jadwal.isEmpty(), "sinyal yang diabaikan tidak menjadwalkan jam");

        // sinyal saat radio menulis → tidak memuat; sesudah selesai → tepat 1 muat
        check(!tag.onSignal(sig("{\"topics\":[\"inventory\"]}"), true), "saat menulis: sinyal inventory TIDAK memuat");
        check(!tag.onSignal(sig("{\"topics\":[\"rfid\"]}"), true) && !tag.onSignal(sig("{\"topics\":[\"inventory\",\"wms\"]}"), true), "saat menulis: sinyal susulan juga tidak memuat");
        check(!tag.release(true), "masih menulis: ditunda terus");
        check(tag.release(false), "selesai menulis: 1 muat");
        check(!tag.release(false), "selesai menulis: tidak dua kali (satu muat untuk banyak sinyal)");
        check(!tag.finish(false), "muat tertunda selesai tanpa susulan");

        // sinyal saat muat berjalan → digabung jadi 1 susulan (muat lama ≥ jarak → susulan langsung)
        j.maju(GAP);
        check(tag.onSignal(sig("{\"topics\":[\"inventory\"]}"), false), "muat berjalan: dimulai");
        check(!tag.onSignal(sig("{\"topics\":[\"inventory\"]}"), false) && !tag.onSignal(sig("{\"topics\":[\"rfid\"]}"), false), "muat berjalan: sinyal susulan digabung");
        j.maju(GAP);
        check(tag.finish(false) && !tag.finish(false), "muat berjalan: tepat satu muat susulan");

        // resync (sambung ulang) = muat menyeluruh, aturan tunda sama
        j.maju(GAP);
        check(!tag.onResync(true) && tag.release(false) && !tag.release(false), "resync saat menulis: ditunda, lalu 1 muat");
        tag.finish(false);
        j.maju(GAP);
        check(tag.onResync(false), "resync saat diam: muat");
        tag.finish(false);
        check(j.jadwal.isEmpty(), "tanpa sinyal di dalam jarak: tidak ada jam");

        LiveReload reg = LiveReload.registration(j, j);
        check(reg.onSignal(sig("{\"topics\":[\"handheld\"],\"ids\":[\"rs_1\"]}"), false), "pendaftaran: topik handheld → muat");
        reg.finish(false);
        j.maju(GAP);
        check(!reg.onSignal(sig("{\"topics\":[\"inventory\"]}"), false) && !reg.onSignal(sig("{\"topics\":[\"rfid\"]}"), false), "pendaftaran: inventory/rfid tidak ikut");
        check(!reg.onSignal(sig("{\"topics\":[\"handheld\"]}"), true) && reg.release(false), "pendaftaran: saat menulis ditunda, sesudahnya 1 muat");
        reg.finish(false);
        j.maju(GAP);
        check(reg.onSignal(sig("{\"topics\":[\"registration\"]}"), false), "pendaftaran: topik registration → muat");
        reg.finish(false);

        reloadGap();
        closedBanner();
    }

    // ── Ulasan akhir M1 / T18-a: jarak minimum 3 dtk antar-muat ulang; batal konfirmasi menjalankan muat tertunda ──
    static void reloadGap() {
        JSONObject inv = sig("{\"topics\":[\"inventory\"]}"), rfid = sig("{\"topics\":[\"rfid\"]}");
        check(GAP == 3000L, "jarak minimum muat ulang C5 = 3 dtk (konstanta bernama)");
        Jam j = new Jam();
        LiveReload tag = LiveReload.tagWrite(j, j);
        check(tag.onSignal(inv, false), "jarak: sinyal pertama sesudah sepi → muat segera");
        j.maju(300);
        check(!tag.finish(false), "jarak: muat pertama selesai");
        j.maju(200);
        check(!tag.onSignal(inv, false), "jarak: sinyal ke-2 (0,5 dtk) tidak memuat segera");
        j.maju(400);
        check(!tag.onSignal(rfid, false), "jarak: sinyal ke-3 (0,9 dtk) juga tidak");
        check(j.jadwal.size() == 1 && j.jadwal.get(0) == 2500L, "jarak: SATU jam ke ujung jarak (sisa 2,5 dtk), bukan satu per sinyal");
        j.maju(2100);
        check(tag.onTick(false), "jarak: dua sinyal dalam 1 dtk → tepat 1 muat di ujung jarak");
        check(!tag.finish(false) && j.jadwal.size() == 1, "jarak: tanpa susulan, tanpa jam baru");

        // susulan (sinyal saat muat berjalan) juga dijarakkan
        j.maju(GAP);
        check(tag.onSignal(inv, false), "jarak: muat dimulai");
        j.maju(200);
        check(!tag.onSignal(inv, false), "jarak: sinyal saat muat berjalan digabung");
        j.maju(300);
        check(!tag.finish(false) && j.jadwal.size() == 2 && j.jadwal.get(1) == 2500L, "jarak: susulan ditunda ke ujung jarak (bukan langsung)");
        j.maju(2500);
        check(tag.onTick(false) && !tag.finish(false), "jarak: susulan berjalan di ujung jarak");

        // jam berbunyi saat radio menulis → menunggu selesai menulis
        j.maju(500);
        check(!tag.onSignal(inv, false), "jarak: sinyal di dalam jarak dijadwalkan");
        j.maju(2500);
        check(!tag.onTick(true), "jarak: jam berbunyi saat menulis → tidak memuat");
        check(tag.release(false), "jarak: selesai menulis → 1 muat");
        tag.finish(false);

        // muat selesai saat menulis: susulan menunggu selesai menulis
        j.maju(GAP);
        check(tag.onSignal(inv, false) && !tag.onSignal(inv, false), "muat berjalan + susulan");
        j.maju(GAP);
        check(!tag.finish(true), "muat selesai saat radio menulis: susulan ditunda");
        check(tag.release(false) && !tag.finish(false), "selesai menulis: susulan berjalan sekali");

        // T18-a: sinyal selama meminta kode ERP (busy) → ERP menerima (busy=false, dialog konfirmasi) → operator Batal →
        // liveFlush → muat tertunda berjalan tanpa menunggu sinyal berikutnya
        j.maju(GAP);
        int jam0 = j.jadwal.size();
        check(!tag.onSignal(rfid, true), "batal konfirmasi: sinyal saat meminta kode ERP ditunda");
        check(tag.release(false), "batal konfirmasi: liveFlush → muat tertunda segera");
        check(!tag.finish(false) && j.jadwal.size() == jam0, "batal konfirmasi: tepat 1 muat, tanpa jam");
        // flush di dalam jarak → dijadwalkan ke ujung jarak (tidak dibuang)
        j.maju(1000);
        check(!tag.onSignal(rfid, true) && !tag.release(false), "flush di dalam jarak: tidak segera");
        check(j.jadwal.size() == jam0 + 1 && j.jadwal.get(jam0) == 2000L, "flush di dalam jarak: jam ke ujung jarak");
        j.maju(2000);
        check(tag.onTick(false) && !tag.finish(false), "flush di dalam jarak: dimuat di ujung jarak");
    }

    // ── Ulasan akhir T18-b: banner "sesi tertutup" hanya saat status berubah, bukan tiap muat diam ──
    static Snapshot sesi(String status, boolean closed) {
        return new Snapshot(new JSONObject().put("kind", "registration").put("doc_id", "rs_1").put("status", status)
                .put("status_label", status).put("closed", closed));
    }

    static void closedBanner() {
        check(Snapshot.closedNews(sesi("running", false), sesi("closed", true)), "banner: berjalan → tertutup → tampil");
        check(!Snapshot.closedNews(sesi("closed", true), sesi("closed", true)), "banner: muat diam dengan status tertutup sama → tidak dimunculkan ulang");
        check(Snapshot.closedNews(sesi("paused", true), sesi("cancelled", true)), "banner: status tertutup berubah → tampil lagi");
        check(!Snapshot.closedNews(sesi("closed", true), sesi("running", false)), "banner: sesi berjalan lagi → tidak");
        check(Snapshot.closedNews(null, sesi("closed", true)), "banner: tanpa snapshot sebelumnya → tampil");
    }

    /** ScanActivity tidak diubah: ia memuat ulang bila id dokumen yang terbuka ada di "ids" sinyal. Uji: sinyal bergaya Task 16
     *  (topik umum + ids dokumen) sampai utuh ke layar lewat LiveClient, dan pencocokan ids itu cocok persis seperti di ScanActivity. */
    static void docIdsReachScreen() throws Exception {
        Fixture[] f = new Fixture[1];
        f[0] = new Fixture((n, ex, o) -> {
            f[0].sse(ex);
            OutputStream out = ex.getResponseBody();
            write(out, "event: hello\ndata: {\"seq\": 1, \"resync\": false, \"heartbeat_s\": 20}\n\n");
            write(out, "event: change\nid: 2\ndata: {\"seq\":2,\"topics\":[\"rfid\",\"putaway-orders\",\"inventory\"],\"ids\":[\"po_77\",\"rs_9\"]}\n\n");
            write(out, "event: change\nid: 3\ndata: {\"seq\":3,\"topics\":[\"rfid\"]}\n\n");
            Thread.sleep(200);
            write(out, "event: bye\ndata: {\"reason\": \"auth\"}\n\n");
        });
        Rec r = new Rec();
        client(f[0], api(f[0].base(), "tok"), r, new ArrayList<>(), 45000).start();
        check(waitFor(() -> r.signals.size() == 2, 5000), "dokumen: dua sinyal gerbang sampai ke sink");
        check(scanWouldReload(r.signals.get(0), "po_77", "") && scanWouldReload(r.signals.get(0), "so_1~wh_1", "rs_9"),
                "dokumen: sinyal dengan ids memuat ulang layar yang membuka dokumen itu (id dokumen / id sesi)");
        check(!scanWouldReload(r.signals.get(0), "po_78", "") && !scanWouldReload(r.signals.get(1), "po_77", ""),
                "dokumen: dokumen lain / sinyal umum tanpa ids tidak memuat (hanya resync)");
        check(r.signals.get(0).getJSONArray("ids").length() == 2, "dokumen: ids utuh dari server");
    }

    /** Cerminan pencocokan id di ScanActivity.onLive (sumber: ScanActivity.java, blok "ids"). */
    static boolean scanWouldReload(JSONObject c, String docId, String sess) {
        String order = docId.contains("~") ? docId.substring(0, docId.indexOf('~')) : "";
        org.json.JSONArray ids = c.optJSONArray("ids");
        for (int i = 0; ids != null && i < ids.length(); i++) {
            String id = ids.optString(i);
            if (id.isEmpty()) continue;
            if (docId.equals(id) || id.equals(order) || (!sess.isEmpty() && sess.equals(id))) return true;
        }
        return false;
    }

    static final Fixture[] f1ref = new Fixture[1], f2ref = new Fixture[1], f5ref = new Fixture[1], f6ref = new Fixture[1];
}
