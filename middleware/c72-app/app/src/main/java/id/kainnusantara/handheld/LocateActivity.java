package id.kainnusantara.handheld;

import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Epc;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.LocateMeter;
import id.kainnusantara.handheld.core.Parse;
import id.kainnusantara.handheld.core.ScanController;

/**
 * Cari roll lewat sinyal: cincin + angka RELATIF 0–100 + arah (makin dekat / menjauh) + bunyi makin rapat — bukan
 * jarak/posisi rak (spesifikasi Kubus 02 §2.1). Sumber nilai: {@code startLocation} SDK bila profil mengizinkan, cadangan
 * RSSI pindai terfilter. Sasaran = roll dari layar Pindai (nomor, kain, rak tampil), atau ketik nomor roll / kode tag.
 * Tombol picu: tahan = cari, lepas = berhenti (profil "tahan"), atau tekan untuk mulai/berhenti.
 * <p>K-RFID-13 (spec §14 butir 4): sepeka mungkin — daya cari {@code locate_power_dbm} profil (bawaan 30 dBm, maks. C5)
 * dan penunjuk ditahan {@code locate_hold_ms} (bawaan 3000 ms). Selesai/keluar/galat → daya normal profil.
 */
public final class LocateActivity extends BaseActivity {
    private EditText target;
    private TextView value, trend;
    private RingView ring;
    private Ui.Action run;
    private volatile boolean active;
    /** Dibuat di onCreate: jeda tahan dari profil ({@code app} belum ada saat field diinisialisasi). */
    private LocateMeter meter = new LocateMeter(0.35);
    private long lastBeep;
    private final int[] history = new int[16];
    private int histPos;
    private final Runnable tick = new Runnable() {
        public void run() {
            int v = meter.value(System.currentTimeMillis());
            show(v);
            long iv = LocateMeter.beepIntervalMs(v);
            if (active && iv > 0 && System.currentTimeMillis() - lastBeep > iv) { tick(); lastBeep = System.currentTimeMillis(); }
            if (active) app.main.postDelayed(this, 60);
        }
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        meter = new LocateMeter(0.35, app.profile.locateHoldMs);
        String from = getIntent().getStringExtra("from"), rollNo = getIntent().getStringExtra("roll_no"), epc0 = getIntent().getStringExtra("epc");
        LinearLayout root = Ui.screen(this);
        Ui.subHead(this, root, "Cari roll", from == null || from.trim().isEmpty() ? "Arahkan alat ke rak untuk mencari" : "untuk " + from.trim());
        LinearLayout body = Ui.scrollBody(root);

        LinearLayout card = Ui.card(this);
        body.addView(card);
        target = Ui.field(card, "Nomor roll atau kode tag", epc0, InputType.TYPE_CLASS_TEXT);
        if (rollNo != null && !rollNo.isEmpty()) {
            target.setVisibility(View.GONE);
            LinearLayout r = Ui.row(this);
            r.addView(Ui.iconTile(this, R.drawable.ic_radio, Ui.BRAND, Ui.BRAND_SOFT, 44, 22, 12));
            LinearLayout tx = Ui.col(this);
            tx.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 8), 0);
            TextView a = Ui.plain(this, rollNo, 20, Ui.INK, 800);
            a.setSingleLine(true);
            a.setEllipsize(TextUtils.TruncateAt.END);
            tx.addView(a);
            String product = getIntent().getStringExtra("product");
            if (product != null && !product.isEmpty()) {
                TextView p = Ui.plain(this, product, 13, Ui.MUTED, 500);
                p.setMaxLines(2);
                tx.addView(p);
            }
            r.addView(tx, Ui.weight(1f));
            String bin = getIntent().getStringExtra("bin");
            if (bin != null && !bin.isEmpty()) {
                TextView pill = Ui.pill(r, "Rak " + bin, Ui.INK, Ui.GREY_SOFT);
                pill.setBackground(Ui.round(this, Ui.GREY_SOFT, 8, 0, 0));
            }
            card.addView(r);
        }

        LinearLayout gauge = Ui.card(this);
        gauge.setGravity(Gravity.CENTER_HORIZONTAL);
        gauge.setPadding(Ui.dp(this, 16), Ui.dp(this, 18), Ui.dp(this, 16), Ui.dp(this, 18));
        body.addView(gauge);
        FrameLayout rf = new FrameLayout(this);
        ring = new RingView(this, 16);
        rf.addView(ring, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout mid = Ui.col(this);
        mid.setGravity(Gravity.CENTER);
        value = Ui.plain(this, "0", 60, Ui.FAINT, 800);
        value.setGravity(Gravity.CENTER);
        mid.addView(value);
        TextView cap = Ui.plain(this, "kekuatan sinyal", 13, Ui.MUTED, 700);
        cap.setGravity(Gravity.CENTER);
        mid.addView(cap);
        rf.addView(mid, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
        gauge.addView(rf, Ui.lp(Ui.dp(this, 190), Ui.dp(this, 190)));
        trend = Ui.plain(this, "Belum mencari", 16, Ui.MUTED, 800);
        trend.setGravity(Gravity.CENTER);
        trend.setPadding(Ui.dp(this, 16), Ui.dp(this, 8), Ui.dp(this, 16), Ui.dp(this, 8));
        LinearLayout.LayoutParams tp = Ui.wrap();
        tp.setMargins(0, Ui.dp(this, 12), 0, 0);
        gauge.addView(trend, tp);
        trendTone(Ui.MUTED, Ui.GREY_SOFT, 0);

        Ui.Banner tip = Ui.banner(body);
        tip.show(Ui.TONE_INFO, "Gerakkan alat pelan ke kiri-kanan. Bunyi makin cepat = makin dekat.");

        LinearLayout foot = Ui.footer(root);
        foot.setOrientation(LinearLayout.VERTICAL);
        TextView hint = Ui.plain(this, (app.profile.triggerHold ? "Tahan tombol picu untuk mencari · lepas untuk berhenti" : "Tekan tombol picu untuk mulai / berhenti"), 12, Ui.MUTED, 600);
        hint.setGravity(Gravity.CENTER);
        foot.addView(hint, Ui.fill());
        run = Ui.action(foot, R.drawable.ic_locate, "Mulai cari", v -> toggle());
        ((LinearLayout.LayoutParams) run.view.getLayoutParams()).setMargins(0, Ui.dp(this, 6), 0, 0);
        if (from != null && !from.trim().isEmpty()) {
            Ui.Action done = Ui.action(foot, R.drawable.ic_check, "Sudah ketemu, kembali", v -> finish());
            done.tone(Color.WHITE, Ui.INK, Ui.LINE2);
            ((LinearLayout.LayoutParams) done.view.getLayoutParams()).setMargins(0, Ui.dp(this, 8), 0, 0);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        // Ulasan akhir I1 — jeda tahan dari profil SAAT INI (profil yang diambil ulang selagi layar ini di belakang).
        // Daya cari selalu dibaca dari profil saat cari dimulai.
        onProfileChanged();
        app.refreshProfile(false);   // profil ERP lebih tua dari 60 dtk → ambil ulang di latar
    }

    /** Profil ERP baru: jeda tahan berlaku untuk pencarian berikutnya (daya cari dibaca saat mulai cari). */
    @Override
    protected void onProfileChanged() { if (!active) meter = new LocateMeter(0.35, app.profile.locateHoldMs); }

    @Override boolean usesTrigger() { return true; }
    @Override void onTriggerDown() { if (app.profile.triggerHold) { if (!active) resolveAndStart(); } else toggle(); }
    @Override void onTriggerUp() { if (app.profile.triggerHold) stopLocate(); }

    @Override
    protected void onPause() {
        stopLocate();
        super.onPause();
    }

    private void toggle() { if (active) stopLocate(); else resolveAndStart(); }

    private void resolveAndStart() {
        String t = target.getText().toString().trim();
        String epc = Epc.canonical(t);
        if (epc != null) { startLocate(epc); return; }
        if (t.isEmpty()) { target.requestFocus(); toast("Isi nomor roll atau kode tag dulu."); return; }
        bg(() -> app.api.lookup(t), res -> {
            JSONObject tag = res.optJSONObject("tag");
            String e = tag == null ? null : Epc.canonical(Json.str(tag, "epc"));
            if (e == null) { toast("Roll ini belum punya tag aktif."); return; }
            target.setText(e);
            startLocate(e);
        }, ex -> toast("Mencari nomor roll perlu sinyal ke ERP. " + friendly(ex)));
    }

    private void startLocate(String epc) {
        ScanController sc = app.scanner;
        active = true;
        java.util.Arrays.fill(history, 0);
        run.set(R.drawable.ic_stop, "Berhenti").tone(Ui.BAD, Color.WHITE, 0);
        app.main.post(tick);
        final LocateMeter m = meter;
        final C72HardwareAdapter hw = app.hardware;
        app.radio.execute(() -> {
            if (!sc.acquire(ScanController.Mode.LOCATING)) { runOnUiThread(() -> { toast("Radio sedang dipakai layar lain."); stopUi(); }); return; }
            boolean sdk = false;
            try {
                // Daya dipasang SEBELUM cari dimulai (tidak pernah saat radio berjalan).
                hw.setPower(app.profile.locatePowerDbm);
                sdk = app.profile.useSdkLocate && hw.startLocate(epc, (v, valid) -> m.offer(v, valid, System.currentTimeMillis()));
                if (!sdk) {   // cadangan: pindai terfilter, RSSI tag sasaran → 0–100
                    hw.beginInventory((e, tid, rssi, mono, wall) -> {
                        if (epc.equals(Epc.normalizeRead(e))) m.offer(LocateMeter.fromRssi(Parse.rssi(rssi)), true, System.currentTimeMillis());
                    });
                }
                while (active) { try { Thread.sleep(100); } catch (InterruptedException ie) { break; } }
            } catch (RuntimeException ex) {
                runOnUiThread(() -> { toast("Cari roll berhenti: radio galat."); stopUi(); });
            } finally {
                // Selalu: hentikan radio, kembalikan daya NORMAL profil (bukan daya sebelum cari), lepas radio.
                try { if (sdk) hw.stopLocate(); else hw.stopInventory(); }
                catch (RuntimeException ignored) { }
                finally {
                    try { hw.setPower(app.profile.powerDbm); }
                    catch (RuntimeException ignored) { }
                    finally { sc.release(ScanController.Mode.LOCATING); }
                }
            }
        });
    }

    private void stopLocate() { active = false; stopUi(); }

    private void stopUi() {
        active = false;
        if (run != null) run.set(R.drawable.ic_locate, "Mulai cari").tone(Ui.BRAND, Color.WHITE, 0);
        if (trend != null) { trend.setText("Berhenti mencari"); trendTone(Ui.MUTED, Ui.GREY_SOFT, 0); }
    }

    private void trendTone(int fg, int bg, int icon) {
        trend.setTextColor(fg);
        trend.setBackground(Ui.round(this, bg, 999, 0, 0));
        if (icon == 0) { trend.setCompoundDrawables(null, null, null, null); return; }
        android.graphics.drawable.Drawable d = getDrawable(icon);
        if (d == null) return;
        d = d.mutate();
        d.setBounds(0, 0, Ui.dp(this, 18), Ui.dp(this, 18));
        d.setTint(fg);
        trend.setCompoundDrawablePadding(Ui.dp(this, 6));
        trend.setCompoundDrawables(d, null, null, null);
    }

    private void show(int v) {
        int past = history[histPos];
        history[histPos] = v;
        histPos = (histPos + 1) % history.length;
        value.setText(String.valueOf(v));
        int color = v >= 60 ? Ui.OK : v >= 25 ? Ui.BRAND : v > 0 ? Ui.WARN : Ui.FAINT;
        value.setTextColor(color);
        ring.set(v, color);
        if (!active) { trend.setText("Belum mencari"); trendTone(Ui.MUTED, Ui.GREY_SOFT, 0); return; }
        if (v == 0) { trend.setText("Belum terdeteksi"); trendTone(Ui.MUTED, Ui.GREY_SOFT, R.drawable.ic_radio); }
        else if (v >= 85) { trend.setText("Sangat dekat — di sini"); trendTone(Ui.OK, Ui.OK_SOFT, R.drawable.ic_check_circle); }
        else if (v - past >= 6) { trend.setText("Makin dekat, terus maju"); trendTone(Ui.OK, Ui.OK_SOFT, R.drawable.ic_arrow_up); }
        else if (past - v >= 6) { trend.setText("Menjauh, putar arah"); trendTone(Ui.WARN, Ui.WARN_SOFT, R.drawable.ic_arrow_down); }
        else { trend.setText(LocateMeter.label(v)); trendTone(Ui.BRAND, Ui.BRAND_SOFT, R.drawable.ic_radio); }
    }
}
