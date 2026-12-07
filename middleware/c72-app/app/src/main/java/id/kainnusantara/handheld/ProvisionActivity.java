package id.kainnusantara.handheld;

import android.content.Intent;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.Pin;

/**
 * Provisioning perangkat (teknisi): alamat server ERP + device key (QR dari ERP "Perangkat handheld" atau ketik) →
 * uji {@code GET /api/handheld/device/config} → simpan terenkripsi. PIN pemeliharaan dibuat di sini bila belum ada.
 * Provisioning ulang (ganti server/key) hanya lewat PIN dan TIDAK menghapus antrean.
 */
public final class ProvisionActivity extends BaseActivity {
    private EditText url, key;
    private Ui.Banner banner;
    private Ui.Action saveBtn;
    private boolean busy;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout body = Ui.hero(this, "Sambungkan alat ke ERP", "Versi " + BuildConfig.VERSION_NAME + " · dilakukan teknisi / admin gudang");
        banner = Ui.banner(body);
        LinearLayout steps = Ui.card(this);
        body.addView(steps);
        step(steps, "1", "Di ERP: menu Perangkat handheld → buat atau rotasi key → QR tampil sekali.");
        step(steps, "2", "Pindai QR itu dengan alat ini, atau ketik alamat server dan device key.");
        step(steps, "3", "Tekan Uji & simpan. Alat lalu siap untuk login operator.");

        LinearLayout c = Ui.card(this);
        body.addView(c);
        LinearLayout qr = Ui.col(this);
        c.addView(qr);
        Ui.action(qr, R.drawable.ic_barcode, "Pindai QR dari ERP", v -> scanQr()).tone(Ui.BRAND_SOFT, Ui.BRAND, 0);
        Ui.label(c, "Alamat server ERP");
        url = Ui.field(c, "https://erp.contoh.id", app.store.kv("server.url", ""), InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        Ui.label(c, "Device key");
        key = Ui.field(c, "dk_…", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        LinearLayout gap = Ui.col(this);
        gap.setPadding(0, Ui.dp(this, 8), 0, 0);
        c.addView(gap);
        saveBtn = Ui.action(gap, R.drawable.ic_check, "Uji & simpan", v -> save());

        if (app.store.kv("pin.hash", null) == null) Ui.banner(body).show(Ui.TONE_INFO, "PIN pemeliharaan belum dibuat — akan diminta saat menyimpan.");
        TextView diag = Ui.plain(this, "Mode diagnostik (uji meja, PIN)", 14, Ui.BRAND, 700);
        diag.setGravity(Gravity.CENTER);
        diag.setPadding(0, Ui.dp(this, 16), 0, Ui.dp(this, 16));
        diag.setOnClickListener(v -> startActivity(new Intent(this, DiagnosticsActivity.class)));
        body.addView(diag, Ui.fill());
    }

    private void step(LinearLayout parent, String n, String text) {
        LinearLayout r = Ui.row(this);
        r.setGravity(Gravity.TOP);
        r.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 4));
        TextView num = Ui.plain(this, n, 13, Ui.BRAND, 800);
        num.setGravity(Gravity.CENTER);
        num.setBackground(Ui.round(this, Ui.BRAND_SOFT, 999, 0, 0));
        r.addView(num, Ui.lp(Ui.dp(this, 26), Ui.dp(this, 26)));
        TextView t = Ui.plain(this, text, 14, Ui.INK, 500);
        t.setPadding(Ui.dp(this, 10), Ui.dp(this, 2), 0, 0);
        r.addView(t, Ui.weight(1f));
        parent.addView(r, Ui.fill());
    }

    /** Belum ada operator di layar ini — galat 401 bukan "sesi habis". */
    @Override void onLoginRequired() { }

    private void scanQr() {
        C72HardwareAdapter hw = app.hardware;
        if (hw == null) { banner.show(Ui.TONE_WARN, "Pemindai belum siap — ketik alamat & key."); return; }
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) { runOnUiThread(() -> applyQr(data)); hw.stopBarcode(); }
                public void onBarcodeError(String reason) { runOnUiThread(() -> banner.show(Ui.TONE_WARN, "QR tidak terbaca. Coba lagi.")); }
            });
            if (!ok || !hw.startBarcode()) runOnUiThread(() -> banner.show(Ui.TONE_WARN, "Pemindai barcode tidak bisa dibuka — ketik alamat & key."));
        });
    }

    private void applyQr(String data) {
        try {
            JSONObject o = Json.parse(data);
            if (!"c72".equals(Json.str(o, "kn"))) throw new IllegalArgumentException("bukan QR provisioning handheld KN");
            if (!Json.str(o, "url").isEmpty()) url.setText(Json.str(o, "url"));
            key.setText(Json.str(o, "key"));
            beep(true);
            banner.show(Ui.TONE_OK, "QR terbaca untuk alat " + Json.str(o, "code") + ". Tekan Uji & simpan.");
        } catch (RuntimeException e) {
            beep(false);
            banner.show(Ui.TONE_BAD, "QR tidak dikenali: " + e.getMessage());
        }
    }

    private void save() {
        if (busy) return;
        String u = url.getText().toString().trim().replaceAll("/+$", ""), k = key.getText().toString().trim();
        if (u.isEmpty() || k.isEmpty()) { banner.show(Ui.TONE_WARN, "Isi alamat server dan device key dulu."); return; }
        if (app.store.kv("pin.hash", null) == null) { askNewPin(this::save); return; }
        String oldUrl = app.store.kv("server.url", ""), oldKey = app.secure.get("device_key");
        app.store.set("server.url", u);
        app.secure.put("device_key", k);
        busy = true;
        saveBtn.set(R.drawable.ic_refresh, "Menguji ke ERP…").enabled(false);
        banner.hide();
        bg(() -> app.api.deviceConfig(), cfg -> {
            app.store.set("device.config", cfg.toString());
            app.applyProfile(app.mergedProfile(cfg.optJSONObject("profile")));
            JSONObject d = cfg.optJSONObject("device");
            app.store.audit("Provisioning OK: " + Json.str(d, "code") + " @ " + u);
            toast("Terhubung: " + Json.str(d, "name") + " · " + Json.str(d, "warehouse_name"));
            startActivity(new Intent(this, LoginActivity.class));
            finish();
        }, e -> {
            if (oldKey != null) { app.store.set("server.url", oldUrl); app.secure.put("device_key", oldKey); }
            else { app.store.set("server.url", null); app.secure.remove("device_key"); }
            busy = false;
            saveBtn.set(R.drawable.ic_check, "Uji & simpan").enabled(true);
            banner.show(Ui.TONE_BAD, "Gagal tersambung: " + friendly(e));
        });
    }

    private void askNewPin(Runnable then) {
        LinearLayout box = Ui.dialogBox(this);
        Ui.muted(box, "6–12 angka, jangan berurutan atau angka sama semua. PIN dipakai teknisi untuk Diagnostik & meninjau antrean.");
        EditText a = Ui.field(box, "PIN baru", "", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        EditText b2 = Ui.field(box, "Ulangi PIN", "", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        new android.app.AlertDialog.Builder(this).setTitle("Buat PIN pemeliharaan").setView(box)
                .setPositiveButton("Simpan", (d, w) -> {
                    String x = a.getText().toString(), y = b2.getText().toString();
                    String bad = Pin.validate(x);
                    if (bad != null || !x.equals(y)) { banner.show(Ui.TONE_WARN, bad != null ? bad : "PIN kedua tidak sama — ulangi."); return; }
                    app.store.set("pin.hash", Pin.hash(x));
                    app.store.audit("PIN pemeliharaan dibuat");
                    then.run();
                }).setNegativeButton("Batal", null).show();
    }
}
