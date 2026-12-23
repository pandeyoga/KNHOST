package id.kainnusantara.handheld;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.Bundle;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.view.KeyEvent;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import id.kainnusantara.handheld.core.ApiClient;
import id.kainnusantara.handheld.core.ErrorPolicy;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.TaskKind;

/**
 * Dasar layar: akses {@link App}, kerja latar (HTTP/radio di luar UI thread), tombol pemicu fisik, bunyi, garis status
 * sinkron. Layar yang memakai radio meneruskan pemicu ke {@link #onTriggerDown()} / {@link #onTriggerUp()}.
 */
abstract class BaseActivity extends Activity {
    App app;
    private ToneGenerator tone;

    interface Work<T> { T run() throws Exception; }
    interface Done<T> { void ok(T value); }
    interface Fail { void fail(Exception e); }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        app = App.get();
        // Volume MEDIA (bukan notifikasi): nada kerja tetap terdengar walau alat dalam mode senyap/getar (temuan U-21).
        try { tone = new ToneGenerator(AudioManager.STREAM_MUSIC, 90); } catch (RuntimeException e) { tone = null; }
    }

    @Override
    protected void onResume() {
        super.onResume();
        app.liveAcquire(this);
    }

    @Override
    protected void onPause() {
        app.liveRelease(this);
        super.onPause();
    }

    // ── data seketika (UI thread): layar menimpa sesuai kebutuhan ───────────────
    /** Sinyal perubahan dari ERP ({@code topics}, {@code ids}, {@code kind}, …). */
    protected void onLive(JSONObject change) { }
    /** Sambung ulang / hello meminta muat ulang menyeluruh. */
    protected void onLiveResync() { }

    /** Profil alat baru diterapkan (ambil ulang otomatis dari ERP / setelan lokal) — UI thread, layar yang tampil. */
    protected void onProfileChanged() { }
    /** Status aliran berubah ("live" | "connecting" | "off"). */
    protected void onLiveStatus(String prev, String now) { }
    protected boolean liveConnected() { return app.liveConnected(); }

    /** Tunda polling cadangan: 5 menit bila aliran tersambung, selain itu jeda biasa. */
    protected long pollDelay(long normalMs) { return liveConnected() ? 300_000L : normalMs; }

    @Override
    protected void onDestroy() {
        if (tone != null) tone.release();
        super.onDestroy();
    }

    /** Jalankan di utas io lalu kembali ke UI. Galat API diterjemahkan (login ulang / perangkat dicabut). */
    <T> void bg(Work<T> work, Done<T> done, Fail fail) {
        app.io.execute(() -> {
            try {
                T v = work.run();
                runOnUiThread(() -> { if (!isFinishing()) done.ok(v); });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    if (isFinishing()) return;
                    if (e instanceof ApiClient.ApiException && ((ApiClient.ApiException) e).action == ErrorPolicy.Action.LOGIN_REQUIRED) onLoginRequired();
                    if (fail != null) fail.fail(e); else toast(friendly(e));
                });
            }
        });
    }

    /** Sesi operator habis → langsung ke layar Login (antrean tetap tersimpan & terkirim setelah login lagi). */
    void onLoginRequired() {
        toast("Sesi login habis — silakan masuk lagi. Kiriman yang tertunda tetap tersimpan.");
        app.secure.remove("user_token");
        app.liveStopNow();
        startActivity(new Intent(this, LoginActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }

    /** Waktu untuk operator: "7 Des 14.05 WIB". */
    static String wib(long ms) {
        java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("d MMM HH.mm", new java.util.Locale("id", "ID"));
        f.setTimeZone(java.util.TimeZone.getTimeZone("Asia/Jakarta"));
        return f.format(new java.util.Date(ms)) + " WIB";
    }

    void toast(String s) { Toast.makeText(this, s == null ? "" : s, Toast.LENGTH_LONG).show(); }

    /** Empat nada kerja yang mudah dibedakan (panduan §4/§8): OK "tit", PERINGATAN "tet-tet", SELESAI, GALAT panjang. */
    static final int SOUND_OK = 0, SOUND_WARN = 1, SOUND_DONE = 2, SOUND_ERROR = 3;

    void sound(int kind) {
        if (tone != null) {
            try {
                switch (kind) {
                    case SOUND_WARN: tone.startTone(ToneGenerator.TONE_PROP_BEEP2, 400); break;
                    case SOUND_DONE: tone.startTone(ToneGenerator.TONE_PROP_ACK, 600); break;
                    case SOUND_ERROR: tone.startTone(ToneGenerator.TONE_SUP_ERROR, 350); break;
                    default: tone.startTone(ToneGenerator.TONE_PROP_BEEP, 60); break;
                }
            } catch (RuntimeException ignored) { }
        }
        switch (kind) {
            case SOUND_WARN: buzzPattern(new long[]{0, 120, 90, 120}); break;
            case SOUND_DONE: buzzPattern(new long[]{0, 60, 80, 60, 80, 200}); break;
            case SOUND_ERROR: buzz(400); break;
            default: buzz(30); break;
        }
    }

    /** Lama: beep(true) = OK, beep(false) = galat. */
    void beep(boolean good) { sound(good ? SOUND_OK : SOUND_ERROR); }

    /** Nada pendek tanpa getar (Cari roll: bunyi makin rapat saat makin dekat). */
    void tick() {
        if (tone == null) return;
        try { tone.startTone(ToneGenerator.TONE_PROP_BEEP, 50); } catch (RuntimeException ignored) { }
    }

    /** Getar singkat — isyarat yang tetap terasa di gudang bising / mode senyap. */
    void buzz(int ms) {
        try {
            Vibrator v = getSystemService(Vibrator.class);
            if (v != null && v.hasVibrator()) v.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE));
        } catch (RuntimeException ignored) { }
    }

    void buzzPattern(long[] pattern) {
        try {
            Vibrator v = getSystemService(Vibrator.class);
            if (v != null && v.hasVibrator()) v.vibrate(VibrationEffect.createWaveform(pattern, -1));
        } catch (RuntimeException ignored) { }
    }

    /** Pesan galat untuk operator (tanpa nama kelas Java / teks teknis). */
    static String friendly(Exception e) {
        if (e instanceof ApiClient.ApiException) {
            ApiClient.ApiException a = (ApiClient.ApiException) e;
            if ("NETWORK".equals(a.code)) return "Tidak tersambung ke ERP. Periksa Wi-Fi lalu coba lagi.";
            return a.staffMessage();   // teks transport mentah (proxy 502, "Not Found", JSON validasi) tidak pernah tampil
        }
        if (e instanceof java.io.IOException) return "Tidak tersambung ke ERP. Periksa Wi-Fi lalu coba lagi.";
        String m = e == null ? null : e.getMessage();
        return m == null || m.isEmpty() ? "Terjadi galat. Coba lagi." : m;
    }

    // ── tab bawah & menu Lainnya ────────────────────────────────────────────
    void openTab(int tab) {
        if (tab == Ui.TAB_MORE) { showMoreMenu(); return; }
        Intent i;
        if (tab == Ui.TAB_HOME) i = new Intent(this, HomeActivity.class);
        else if (tab == Ui.TAB_TASKS) i = new Intent(this, TaskListActivity.class).putExtra("kind", preferredKind());
        else i = new Intent(this, LocateActivity.class);
        if (tab != Ui.TAB_LOCATE) i.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        startActivity(i);
        overridePendingTransition(0, 0);
    }

    /** Jenis tugas untuk tab Tugas: yang terakhir dibuka, selain itu yang paling banyak dokumennya. */
    String preferredKind() {
        String last = app.store.kv("last.kind", "");
        if (TaskKind.of(last) != null) return last;
        JSONArray ks = Json.parseOrEmpty(app.store.kv("summary", "")).optJSONArray("kinds");
        String best = TaskKind.OUTBOUND_SO.code;
        int max = -1;
        for (int i = 0; ks != null && i < ks.length(); i++) {
            JSONObject k = ks.optJSONObject(i);
            if (k != null && k.optBoolean("allowed") && k.optInt("open_count") > max) { max = k.optInt("open_count"); best = Json.str(k, "code"); }
        }
        return best;
    }

    void showMoreMenu() {
        android.widget.LinearLayout box = Ui.col(this);
        box.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 4));
        AlertDialog d = new AlertDialog.Builder(this).setTitle("Lainnya").setView(box).setNegativeButton("Tutup", null).create();
        int pending = app.store.count(OutboxItem.PENDING), bad = app.store.count(OutboxItem.CONFLICT) + app.store.count(OutboxItem.REJECTED);
        Ui.menuRow(box, R.drawable.ic_upload, Ui.BRAND, Ui.BRAND_SOFT, "Antrean kirim",
                bad > 0 ? bad + " bermasalah" : pending > 0 ? pending + " menunggu terkirim" : "Semua sudah terkirim",
                v -> { d.dismiss(); startActivity(new Intent(this, OutboxActivity.class)); });
        Ui.menuRow(box, R.drawable.ic_pen, Ui.OK, Ui.OK_SOFT, "Tulis / ganti tag roll", "Pasang tag baru atau ganti tag rusak",
                v -> { d.dismiss(); startActivity(new Intent(this, TagWriteActivity.class)); });
        Ui.menuRow(box, R.drawable.ic_settings, Ui.MUTED, Ui.GREY_SOFT, "Diagnostik", "Untuk teknisi — perlu PIN",
                v -> { d.dismiss(); startActivity(new Intent(this, DiagnosticsActivity.class)); });
        Ui.menuRow(box, R.drawable.ic_logout, Ui.BAD, Ui.BAD_SOFT, "Ganti operator / keluar", app.store.kv("user.name", ""),
                v -> { d.dismiss(); logout(); });
        d.show();
    }

    void logout() {
        int mine = app.store.pendingByUser().getOrDefault(app.userId(), 0);
        String warn = mine > 0 ? "Masih ada " + mine + " kiriman milik Anda yang belum terkirim. Kiriman TETAP tersimpan dan dikirim saat Anda login lagi.\n\n" : "";
        Ui.confirm(this, "Keluar", warn + "Keluar dari perangkat ini?", "Keluar", () -> bg(() -> {
            try { app.api.sessionEnd(app.opSessionId(), "logout"); } catch (Exception ignored) { }
            try { app.api.logout(); } catch (Exception ignored) { }
            return true;
        }, ok -> finishLogout(), e -> finishLogout()));
    }

    private void finishLogout() {
        app.liveStopNow();
        app.store.audit("Logout operator " + app.store.kv("user.name", ""));
        app.secure.remove("user_token");
        app.store.set("user.id", null);
        app.store.set("op.session", null);
        app.store.set("me", null);
        app.store.set("last.doc", null);
        app.store.set("last.kind", null);
        // Cache daftar & ringkasan milik operator ini — operator berikutnya (offline) tidak boleh melihatnya (U-24).
        for (TaskKind k : TaskKind.values()) app.store.set("tasks." + k.code, null);
        app.store.set("summary", null);
        app.store.set("filter.wh", null);
        startActivity(new Intent(this, LoginActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }

    boolean usesTrigger() { return false; }
    void onTriggerDown() { }
    void onTriggerUp() { }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (usesTrigger() && app.profile.isTrigger(keyCode)) {
            if (event.getRepeatCount() == 0) onTriggerDown();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    public boolean onKeyUp(int keyCode, KeyEvent event) {
        if (usesTrigger() && app.profile.isTrigger(keyCode)) { onTriggerUp(); return true; }
        return super.onKeyUp(keyCode, event);
    }

    /** Garis status: koneksi + antrean (ikon + teks). */
    void syncLine(TextView t) {
        int pending = app.store.count(OutboxItem.PENDING), conflict = app.store.count(OutboxItem.CONFLICT) + app.store.count(OutboxItem.REJECTED),
                blocked = app.store.count(OutboxItem.BLOCKED);
        StringBuilder b = new StringBuilder(app.online ? "● Online" : "○ OFFLINE — hasil disimpan di alat");
        b.append(pending == 0 ? " · ✓ antrean kosong" : " · ⟳ " + pending + " antre");
        if (conflict > 0) b.append(" · ! ").append(conflict).append(" konflik/ditolak");
        if (blocked > 0) b.append(" · ⏸ ").append(blocked).append(" tertahan");
        if (app.lastPass != null && app.lastPass.blockedBy != null && app.lastPass.blockedBy != ErrorPolicy.Action.RETRY)
            b.append("\n! ").append(ErrorPolicy.label(app.lastPass.blockedBy));
        t.setText(b.toString());
        t.setTextColor(!app.online || conflict > 0 ? Ui.WARN : Ui.MUTED);
    }
}
