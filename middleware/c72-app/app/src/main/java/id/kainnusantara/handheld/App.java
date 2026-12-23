package id.kainnusantara.handheld;

import android.app.Application;
import android.net.ConnectivityManager;
import android.net.Network;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

import org.json.JSONArray;
import org.json.JSONObject;

import java.security.SecureRandom;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

import id.kainnusantara.handheld.core.ApiClient;
import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.ClockSync;
import id.kainnusantara.handheld.core.ForeignReads;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.LiveClient;
import id.kainnusantara.handheld.core.Outbox;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.Profile;
import id.kainnusantara.handheld.core.ProfileRefresh;
import id.kainnusantara.handheld.core.ReadAggregator;
import id.kainnusantara.handheld.core.RejectedInbox;
import id.kainnusantara.handheld.core.ScanController;
import id.kainnusantara.handheld.core.SimulatedHardware;
import id.kainnusantara.handheld.core.SyncEngine;

/**
 * Wadah tunggal aplikasi: penyimpanan, kredensial, klien API, radio (satu pemilik), mesin sinkron. Utas:
 * {@link #io} (HTTP & SQLite berat), {@link #radio} (panggilan SDK yang bisa memblok), {@link #sync} (antrean berkala).
 * UI thread tidak pernah memanggil HTTP atau loop radio.
 */
public final class App extends Application {
    private static App instance;

    public SqliteStore store;
    public SecureStore secure;
    public ClockSync clock;
    public ApiClient api;
    /** Klien aliran data seketika (SSE); hidup hanya selama ada layar di depan. */
    public LiveClient live;
    public SyncEngine syncEngine;
    public volatile C72HardwareAdapter hardware;
    public volatile ScanController scanner;
    public volatile Profile profile = Profile.defaults();
    public final Handler main = new Handler(Looper.getMainLooper());
    public final ExecutorService io = Executors.newSingleThreadExecutor(r -> new Thread(r, "kn-io"));
    public final ExecutorService radio = Executors.newSingleThreadExecutor(r -> new Thread(r, "kn-radio"));
    public final ScheduledExecutorService sync = Executors.newSingleThreadScheduledExecutor(r -> new Thread(r, "kn-sync"));
    /** Ambil ulang profil alat di utas sendiri — koneksi lambat/putus tidak menahan muat dokumen ({@link #io}) atau antrean. */
    private final ExecutorService profileIo = Executors.newSingleThreadExecutor(r -> new Thread(r, "kn-profil"));
    public final ProfileRefresh profileRefresh = new ProfileRefresh();
    /** Daya preset layar pindai yang sedang tampil (−1 = tidak ada): profil baru tidak menimpanya dengan daya normal. */
    public volatile int screenPowerDbm = -1;
    public volatile boolean online = true;
    public volatile String hardwareError = "";

    public static App get() { return instance; }

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
        store = new SqliteStore(this);
        // 0.5.4 — operator yang masih login saat aplikasi diperbarui tidak melewati layar Masuk: pemilik cache belum tercatat
        // → cache baca lama (bisa milik operator lain) dibuang SEKALI di sini; berikutnya no-op (pemilik = operator ini).
        String masuk = store.kv("user.id", "");
        if (!masuk.isEmpty()) id.kainnusantara.handheld.core.OperatorCache.onLogin(store, masuk);
        secure = new SecureStore(this);
        clock = new ClockSync(new ClockSync.Source() {
            public long mono() { return SystemClock.elapsedRealtime(); }
            public long deviceWall() { return System.currentTimeMillis(); }
        }, 5000, 15 * 60_000L);
        final ApiClient.HttpTransport transport = new ApiClient.HttpTransport(8000, 30000, BuildConfig.DEBUG);
        api = new ApiClient(transport, new ApiClient.Credentials() {
            public String baseUrl() { return store.kv("server.url", ""); }
            public String deviceKey() { return secure.get("device_key"); }
            public String userToken() { return secure.get("user_token"); }
        }, clock, SystemClock::elapsedRealtime);
        api.appVersion = BuildConfig.VERSION_NAME;
        live = new LiveClient((url, h) -> transport.openStream(url, h), api, new LiveClient.Sink() {
            public void onSignal(JSONObject c) { main.post(() -> { BaseActivity a = liveCurrent; if (a != null) a.onLive(c); }); }
            public void onResync() { main.post(() -> { BaseActivity a = liveCurrent; if (a != null) a.onLiveResync(); }); }
            public void onStatus(String st) {
                main.post(() -> {
                    String prev = liveStatus;
                    liveStatus = st;
                    BaseActivity a = liveCurrent;
                    if (a != null && !st.equals(prev)) a.onLiveStatus(prev, st);
                });
            }
        }, Thread::sleep, new java.util.Random(), LiveClient.HANDHELD_TOPICS);
        String cfg = store.kv("device.config", "");
        if (!cfg.isEmpty()) profile = mergedProfile(Json.parseOrEmpty(cfg).optJSONObject("profile"));
        syncEngine = new SyncEngine(store, api, System::currentTimeMillis, profile.backoffMaxMs, new SecureRandom());
        syncEngine.hook = this::afterResult;
        setupHardware();
        watchNetwork();
        sync.scheduleWithFixedDelay(this::syncNow, 5, Math.max(5, profile.syncIntervalMs / 1000), TimeUnit.SECONDS);
        refreshProfile(true);   // K-RFID-14: nilai "Radio C5" terbaru dari ERP setiap aplikasi mulai
    }

    /**
     * Ambil ulang profil alat dari ERP di latar (K-RFID-14: admin mengubah nilai di ERP, alat ikut tanpa provisioning
     * ulang / tombol ber-PIN). {@code force} = aplikasi mulai / sesudah login; selain itu hanya bila pengambilan berhasil
     * terakhir lebih tua dari {@link ProfileRefresh#MAX_AGE_MS} (layar pindai / cari roll dibuka). Tidak pernah menahan
     * pindai; gagal → profil tersimpan tetap dipakai. Profil berubah → diterapkan lewat {@link #applyProfile}.
     */
    public void refreshProfile(boolean force) {
        if (!provisioned() || !online) return;
        if (!profileRefresh.begin(SystemClock.elapsedRealtime(), force)) return;
        profileIo.execute(() -> {
            boolean ok = false;
            try {
                JSONObject cfg = api.deviceConfig();
                boolean changed = ProfileRefresh.changed(store.kv("device.config", ""), cfg);
                store.set("device.config", cfg.toString());
                ok = true;
                if (changed) {
                    Profile p = mergedProfile(cfg.optJSONObject("profile"));
                    store.audit("Profil alat diperbarui dari ERP (" + Json.str(cfg, "profile_version") + ")");
                    main.post(() -> applyProfile(p));
                }
            } catch (Exception e) {
                store.audit("Ambil ulang profil gagal — profil tersimpan tetap dipakai: " + e.getMessage());
            } finally {
                profileRefresh.end(SystemClock.elapsedRealtime(), ok);
            }
        });
    }

    /** Profil ERP + penimpaan lokal ber-PIN (daya/session/mode pemicu) — tetap dibatasi rentang aman Profile. */
    public Profile mergedProfile(JSONObject server) {
        JSONObject p = server == null ? new JSONObject() : Json.parseOrEmpty(server.toString());
        JSONObject local = Json.parseOrEmpty(store.kv("profile.local", ""));
        JSONObject rf = p.optJSONObject("rfid") == null ? new JSONObject() : p.optJSONObject("rfid");
        JSONObject tr = p.optJSONObject("trigger") == null ? new JSONObject() : p.optJSONObject("trigger");
        for (String k : new String[]{"power_dbm", "write_power_dbm", "locate_power_dbm", "session"}) if (local.has(k)) Json.put(rf, k, local.opt(k));
        if (local.has("trigger_mode")) Json.put(tr, "mode", local.optString("trigger_mode"));
        Json.put(p, "rfid", rf);
        Json.put(p, "trigger", tr);
        return new Profile(p);
    }

    public boolean simulation() { return "1".equals(store.kv("hw.simulation", isChainway() ? "0" : "1")); }

    public static boolean isChainway() {
        String m = (Build.MANUFACTURER + " " + Build.MODEL + " " + Build.BRAND).toUpperCase(java.util.Locale.ROOT);
        return m.contains("CHAINWAY") || m.contains("C72") || m.contains("RSCJA");
    }

    /** Radio dipilih sekali per proses: SDK Chainway pada unit C72, simulasi pada perangkat lain / bila dipilih (PIN). */
    public synchronized void setupHardware() {
        if (scanner != null && scanner.mode() != ScanController.Mode.IDLE) return;
        if (hardware != null) { final C72HardwareAdapter old = hardware; radio.execute(old::release); }
        hardware = simulation() ? new SimulatedHardware(true) : new ChainwayC72Adapter(this);
        scanner = new ScanController(hardware, new ReadAggregator(profile.maxReads), profile);
        scanner.log(m -> store.audit(m));
        final C72HardwareAdapter hw = hardware;
        radio.execute(() -> {
            try { hw.initialize(profile); hardwareError = ""; }
            catch (Exception e) { hardwareError = e.getMessage() == null ? e.toString() : e.getMessage(); store.audit("Init radio gagal: " + hardwareError); }
        });
    }

    /**
     * Terapkan profil: daya & session lewat {@link ScanController#applyRadio} di utas radio (tidak pernah saat inventori
     * berjalan, tidak pernah melempar galat). Layar pindai yang tampil memegang daya presetnya ({@link #screenPowerDbm})
     * dan menghitung ulang dBm preset pilihan operator dari profil baru ({@link BaseActivity#onProfileChanged}).
     */
    public void applyProfile(Profile p) {
        profile = p;
        ScanController sc = scanner;
        if (sc != null) {
            sc.profile(p);
            radio.execute(() -> { int own = screenPowerDbm; sc.applyRadio(own > 0 ? own : p.powerDbm, p.session); });
        }
        main.post(() -> { BaseActivity a = liveCurrent; if (a != null) a.onProfileChanged(); });
    }

    private void watchNetwork() {
        ConnectivityManager cm = getSystemService(ConnectivityManager.class);
        if (cm == null) return;
        cm.registerDefaultNetworkCallback(new ConnectivityManager.NetworkCallback() {
            @Override public void onAvailable(Network n) { online = true; sync.execute(App.this::syncNow); }
            @Override public void onLost(Network n) { online = false; }
        });
    }

    // ── data seketika: hidup selama ada layar di depan (hitung acuan), berhenti 2 dtk setelah layar terakhir hilang ──
    private BaseActivity liveCurrent;
    private int liveRefs;
    private String liveStatus = "off";
    private final Runnable liveStopper = () -> { if (liveRefs == 0) live.stop(); };

    /** Dipanggil di UI thread oleh {@link BaseActivity#onResume}. */
    void liveAcquire(BaseActivity a) {
        main.removeCallbacks(liveStopper);
        liveCurrent = a;
        liveRefs++;
        // Tanpa kredensial (login habis / provisioning ulang): aliran lama harus mati, bukan dibiarkan jalan.
        if (provisioned() && loggedIn()) live.start(); else live.stop();
    }

    /** Dipanggil di UI thread oleh {@link BaseActivity#onPause}. */
    void liveRelease(BaseActivity a) {
        if (liveCurrent == a) liveCurrent = null;
        if (liveRefs > 0) liveRefs--;
        if (liveRefs == 0) main.postDelayed(liveStopper, 2000);
    }

    public boolean liveConnected() { return "live".equals(liveStatus); }

    /** Keluar operator: hentikan aliran segera (tanpa menunggu tunda 2 dtk). */
    void liveStopNow() {
        main.removeCallbacks(liveStopper);
        live.stop();
    }

    public String userId() { return store.kv("user.id", ""); }
    public String opSessionId() { return store.kv("op.session", ""); }
    public Outbox.Who who() { return new Outbox.Who(userId(), opSessionId()); }
    public boolean loggedIn() { return !userId().isEmpty() && secure.get("user_token") != null; }
    public boolean provisioned() { return !store.kv("server.url", "").isEmpty() && secure.get("device_key") != null; }

    public final Object syncLock = new Object();
    public volatile SyncEngine.Pass lastPass;

    public void syncNow() {
        if (!provisioned() || !loggedIn()) return;
        synchronized (syncLock) {
            try {
                lastPass = syncEngine.runOnce(userId(), 50);
                if (lastPass.sent > 0 || lastPass.blockedBy != null) store.audit("Sinkron: " + lastPass);
            } catch (RuntimeException e) {
                store.audit("Sinkron galat: " + e);
            }
        }
    }

    public void requestSync() { sync.execute(this::syncNow); }

    /** Hasil batch Daftar Awal → status baris lokal; baris tersimpan yang punya foto → antrean unggah foto. */
    void afterResult(OutboxItem it, JSONObject res) {
        if ("batch".equals(it.type)) evidenceRejected(it, res);
        if (!"registration".equals(it.kind) || !"batch".equals(it.type)) return;
        JSONArray items = res.optJSONArray("items");
        if (items == null || items.length() == 0) {
            JSONArray lines = Json.parseOrEmpty(it.body).optJSONArray("lines");
            JSONObject e = res.optJSONObject("error");
            for (int i = 0; lines != null && i < lines.length(); i++)
                store.regLineResult(Json.str(lines.optJSONObject(i), "client_line_id"), "conflict", null, e == null ? Json.str(res, "status") : Json.str(e, "message"));
            return;
        }
        for (int i = 0; i < items.length(); i++) {
            JSONObject o = items.optJSONObject(i);
            String cid = Json.str(o, "ref"), lineId = Json.str(o, "line_id"), result = Json.str(o, "result");
            store.regLineResult(cid, result, lineId.isEmpty() ? null : lineId, Json.str(o, "message"));
            if (!"saved".equals(result) || lineId.isEmpty()) continue;
            JSONObject line = Json.parseOrEmpty(store.regLineJson(cid));
            String photo = Json.str(line, "photo_path");
            if (photo.isEmpty() || !new java.io.File(photo).exists() || store.get("p-" + cid) != null) continue;
            OutboxItem p = new OutboxItem("p-" + cid, "photo", "POST", "/api/registration/sessions/" + it.docId + "/lines/" + lineId + "/photo",
                    Json.obj("file", photo, "client_line_id", cid).toString(), "registration_photo", it.docId, it.userId, it.opSessionId,
                    System.currentTimeMillis());
            p.label = "Foto baris " + Json.str(o, "epc");
            store.enqueue(p);
        }
    }

    /**
     * Ulasan akhir I3b — ERP membuang butir bukti cek muat yang tidak sah (bacaan batch tetap diterima): dicatat di audit
     * alat, draf layar pindai dokumen itu diperbarui (layar tertutup), dan penolakan disimpan di kotak per dokumen
     * ({@link RejectedInbox}) yang dikuras layar pindai saat tampil — juga bila layar itu sedang DIJEDA (DS-FR4, ulasan
     * ulang N1: dulu pendengar sinkronnya lepas dan koreksi draf tertimpa memori lama).
     */
    private void evidenceRejected(OutboxItem it, JSONObject res) {
        JSONArray rj = ForeignReads.rejectedOf(res);
        if (rj.length() == 0) return;
        store.audit("Batch " + it.kind + " " + it.docId + ": " + ForeignReads.rejectedText(rj));
        RejectedInbox.park(store, it.kind, it.docId, rj);
    }
}
