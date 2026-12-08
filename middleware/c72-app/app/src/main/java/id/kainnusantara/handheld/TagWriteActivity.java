package id.kainnusantara.handheld;

import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Epc;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.LiveReload;
import id.kainnusantara.handheld.core.Outbox;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.ScanController;
import id.kainnusantara.handheld.core.WriteFlow;

/**
 * Tulis / ganti tag roll (K-OPN-05: EPC dibuat SISTEM lalu ditulis). Alur: pilih roll (label/nomor/tag lama/daftar
 * Belum Tag) → ERP membuat niat tulis + EPC baru (butuh sambungan) → TEMPEL tag di roll → tulis ke tag TERDEKAT (RSSI
 * terkuat) → baca ulang → konfirmasi masuk antrean (boleh offline). Tag lama tetap berlaku sampai konfirmasi diterima.
 * Tombol picu: belum ada roll → baca tag terdekat; roll sudah tampil → mulai tulis (tetap lewat konfirmasi).
 */
public final class TagWriteActivity extends BaseActivity {
    private EditText code;
    private LinearLayout rollCard;
    private TextView rollNo, rollInfo, rollTag;
    private Ui.Action writeBtn, cancelBtn;
    private Ui.Banner banner;
    private JSONObject roll, write;
    private WriteFlow.Result lastFail;
    private boolean busy;
    /** Jam ujung jarak muat ulang (LiveReload.MIN_GAP_MS) → {@link #liveTick()}. */
    private final Runnable liveTicker = this::liveTick;
    /** Daftar roll belum bertag mengikuti sinyal ERP (rfid/inventaris); ditunda selama menulis (busy) lalu dimuat sekali;
     *  paling sering sekali per 3 dtk (ulasan akhir M1). */
    private final LiveReload live = LiveReload.tagWrite(android.os.SystemClock::uptimeMillis,
            ms -> { app.main.removeCallbacks(liveTicker); app.main.postDelayed(liveTicker, ms); });
    private JSONArray untaggedRows;
    private TextView listLink;
    private android.app.AlertDialog pickDlg;
    private android.widget.ArrayAdapter<String> pickAdapter;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout root = Ui.screen(this);
        Ui.subHead(this, root, "Tulis / ganti tag", "Kode tag dibuat ERP, lalu ditulis ke tag");
        LinearLayout body = Ui.scrollBody(root);
        LinearLayout c = Ui.card(this);
        body.addView(c);
        c.addView(Ui.plain(this, "Roll mana?", 16, Ui.INK, 800));
        code = Ui.field(c, "Nomor roll / isi label", getIntent().getStringExtra("code"), InputType.TYPE_CLASS_TEXT);
        LinearLayout r = Ui.row(this);
        r.setPadding(0, Ui.dp(this, 4), 0, 0);
        c.addView(r, Ui.fill());
        Ui.Action scan = Ui.action(r, R.drawable.ic_barcode, "Pindai label", v -> scanLabel());
        scan.tone(Ui.BRAND_SOFT, Ui.BRAND, 0);
        scan.view.setLayoutParams(Ui.margins(this, new LinearLayout.LayoutParams(0, Ui.dp(this, 48), 1f), 0, 0, 4, 0));
        Ui.Action old = Ui.action(r, R.drawable.ic_radio, "Baca tag", v -> readNearest());
        old.tone(Ui.BRAND_SOFT, Ui.BRAND, 0);
        old.view.setLayoutParams(Ui.margins(this, new LinearLayout.LayoutParams(0, Ui.dp(this, 48), 1f), 4, 0, 0, 0));
        LinearLayout g = Ui.col(this);
        g.setPadding(0, Ui.dp(this, 8), 0, 0);
        c.addView(g);
        Ui.action(g, R.drawable.ic_search, "Cari roll", v -> lookup());
        listLink = Ui.plain(this, "Pilih dari daftar roll belum bertag", 14, Ui.BRAND, 700);
        listLink.setGravity(android.view.Gravity.CENTER);
        listLink.setPadding(0, Ui.dp(this, 12), 0, Ui.dp(this, 4));
        listLink.setOnClickListener(v -> untagged());
        c.addView(listLink, Ui.fill());

        banner = Ui.banner(body);
        rollCard = Ui.card(this);
        rollCard.setVisibility(View.GONE);
        body.addView(rollCard);
        LinearLayout rr = Ui.row(this);
        rr.addView(Ui.iconTile(this, R.drawable.ic_tag, Ui.OK, Ui.OK_SOFT, 44, 22, 12));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        rollNo = Ui.plain(this, "", 20, Ui.INK, 800);
        rollInfo = Ui.plain(this, "", 13, Ui.MUTED, 500);
        tx.addView(rollNo);
        tx.addView(rollInfo);
        rr.addView(tx, Ui.weight(1f));
        rollCard.addView(rr);
        rollTag = Ui.plain(this, "", 13, Ui.INK, 700);
        rollTag.setPadding(0, Ui.dp(this, 8), 0, 0);
        rollCard.addView(rollTag);

        LinearLayout foot = Ui.footer(root);
        foot.setOrientation(LinearLayout.VERTICAL);
        writeBtn = Ui.action(foot, R.drawable.ic_pen, "Tulis tag baru", v -> startWrite());
        writeBtn.enabled(false);
        cancelBtn = Ui.action(foot, R.drawable.ic_x_circle, "Batalkan & catat gagal", v -> cancelIntent());
        cancelBtn.tone(android.graphics.Color.WHITE, Ui.BAD, Ui.LINE2);
        ((LinearLayout.LayoutParams) cancelBtn.view.getLayoutParams()).setMargins(0, Ui.dp(this, 8), 0, 0);
        cancelBtn.view.setVisibility(View.GONE);
        if (code.getText().length() > 0) lookup();
    }

    @Override boolean usesTrigger() { return true; }
    @Override void onTriggerDown() { if (busy) return; if (roll == null) readNearest(); else startWrite(); }

    private void scanLabel() {
        C72HardwareAdapter hw = app.hardware;
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) { hw.stopBarcode(); runOnUiThread(() -> { code.setText(data.trim()); lookup(); }); }
                public void onBarcodeError(String reason) { runOnUiThread(() -> banner.show(Ui.TONE_WARN, "Label tidak terbaca. Coba lagi.")); }
            });
            if (!ok || !hw.startBarcode()) runOnUiThread(() -> banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — ketik nomor roll."));
        });
    }

    private void readNearest() {
        C72HardwareAdapter hw = app.hardware;
        banner.show(Ui.TONE_MUTED, "Membaca tag terdekat…");
        app.radio.execute(() -> {
            String[] t = hw.ready() ? hw.readSingle() : null;
            runOnUiThread(() -> {
                if (t == null) { beep(false); banner.show(Ui.TONE_WARN, "Tidak ada tag terbaca. Dekatkan alat ke tag roll (±5–10 cm)."); return; }
                beep(true);
                code.setText(Epc.canonical(t[0]) != null ? Epc.canonical(t[0]) : t[0]);
                lookup();
            });
        });
    }

    private void lookup() {
        String c = code.getText().toString().trim();
        if (c.isEmpty()) { banner.show(Ui.TONE_WARN, "Isi nomor roll atau pindai labelnya dulu."); return; }
        banner.show(Ui.TONE_MUTED, "Mencari roll…");
        bg(() -> app.api.lookup(c), res -> {
            roll = res.optJSONObject("roll");
            JSONObject tag = res.optJSONObject("tag"), pend = res.optJSONObject("pending_write");
            rollNo.setText("Roll " + Json.str(roll, "roll_no"));
            rollInfo.setText(Json.str(res, "product_name") + (Json.str(res, "sku").isEmpty() ? "" : " · " + Json.str(res, "sku"))
                    + "\n" + Json.str(res, "warehouse_name") + (Json.str(roll, "bin_code").isEmpty() ? "" : " · Rak " + Json.str(roll, "bin_code"))
                    + " · " + roll.optString("length_remaining") + " " + Json.str(roll, "unit"));
            rollTag.setText(tag == null ? "Belum bertag — tulis tag baru." : "Tag sekarang: " + Epc.display(Json.str(tag, "epc")) + " (" + Json.str(tag, "status") + ")");
            rollTag.setTextColor(tag == null ? Ui.WARN : Ui.INK);
            rollCard.setVisibility(View.VISIBLE);
            writeBtn.set(R.drawable.ic_pen, tag == null ? "Tulis tag baru" : "Ganti tag (kode baru)").enabled(true);
            writeBtn.view.setOnClickListener(v -> startWrite());
            lastFail = null;
            cancelBtn.view.setVisibility(View.GONE);
            if (pend != null) banner.show(Ui.TONE_INFO, "Ada tulis tag yang belum selesai untuk roll ini — lanjutkan dengan tombol di bawah.");
            else banner.show(Ui.TONE_OK, "Roll ditemukan. Tempel tag di roll, lalu tekan " + (tag == null ? "Tulis tag baru." : "Ganti tag."));
        }, e -> { roll = null; rollCard.setVisibility(View.GONE); writeBtn.enabled(false); banner.show(Ui.TONE_BAD, friendly(e)); });
    }

    private void untagged() {
        banner.show(Ui.TONE_MUTED, "Memuat roll belum bertag…");
        bg(() -> app.api.untagged(""), res -> {
            setUntagged(res.optJSONArray("rolls"));
            if (untaggedRows.length() == 0) { banner.show(Ui.TONE_OK, "Tidak ada roll belum bertag di gedung Anda."); return; }
            banner.hide();
            showPicker();
        }, e -> banner.show(Ui.TONE_BAD, friendly(e)));
    }

    private String[] untaggedItems() {
        String[] items = new String[Math.min(untaggedRows.length(), 300)];
        for (int i = 0; i < items.length; i++) {
            JSONObject r = untaggedRows.optJSONObject(i);
            items[i] = Json.str(r, "roll_no") + " · " + Json.str(r, "sku") + " · " + r.optString("length_remaining") + " " + Json.str(r, "unit");
        }
        return items;
    }

    private void showPicker() {
        pickAdapter = new android.widget.ArrayAdapter<>(this, android.R.layout.simple_list_item_1, untaggedItems());
        pickDlg = new android.app.AlertDialog.Builder(this).setTitle("Belum bertag (" + untaggedRows.length() + ")").setAdapter(pickAdapter, (d, w) -> {
            JSONObject picked = untaggedRows.optJSONObject(w);   // baris SAAT diketuk (daftar bisa sudah menyegar)
            if (picked == null) return;
            code.setText(Json.str(picked, "id"));
            lookup();
        }).setNegativeButton("Tutup", null).create();
        pickDlg.setOnDismissListener(d -> { pickDlg = null; pickAdapter = null; });
        pickDlg.show();
    }

    /** Simpan daftar terbaru; jumlahnya tampil di tautan, dan daftar yang sedang terbuka ikut menyegar di tempat. */
    private void setUntagged(JSONArray rows) {
        untaggedRows = rows == null ? new JSONArray() : rows;
        listLink.setText("Pilih dari daftar roll belum bertag (" + untaggedRows.length() + ")");
        if (pickDlg != null && pickAdapter != null) {
            pickAdapter.clear();
            pickAdapter.addAll(untaggedItems());
            pickAdapter.notifyDataSetChanged();
            pickDlg.setTitle("Belum bertag (" + untaggedRows.length() + ")");
        }
    }

    // ── ikut sinyal ERP (diam: tanpa banner; gagal = abaikan, daftar lama tetap) ──
    @Override
    protected void onLive(JSONObject c) { if (app.online && live.onSignal(c, busy)) liveLoad(); }

    @Override
    protected void onLiveResync() { if (app.online && live.onResync(busy)) liveLoad(); }

    private void liveLoad() {
        if (isFinishing()) { live.finish(busy); return; }
        bg(() -> app.api.untagged(""), res -> { setUntagged(res.optJSONArray("rolls")); if (live.finish(busy)) liveLoad(); },
                e -> { if (live.finish(busy)) liveLoad(); });
    }

    /** Ujung jarak minimum: muat ulang yang digabung. onTick SELALU dipanggil (melepas jam); luring → muat dibatalkan. */
    private void liveTick() { if (live.onTick(busy)) { if (app.online) liveLoad(); else live.finish(busy); } }

    @Override
    protected void onDestroy() {
        if (app != null) app.main.removeCallbacks(liveTicker);
        super.onDestroy();
    }

    /** Dipanggil setiap kali menulis selesai/batal: muat tertunda (bila ada) berjalan sekali. */
    private void liveFlush() { if (app.online && live.release(busy)) liveLoad(); }

    private void startWrite() {
        if (roll == null || busy) return;
        busy = true;
        writeBtn.enabled(false);
        String clientId = app.store.kv("write.intent." + Json.str(roll, "id"), null);
        if (clientId == null) { clientId = "w-" + Json.uuid(); app.store.set("write.intent." + Json.str(roll, "id"), clientId); }
        final String cid = clientId;
        banner.show(Ui.TONE_MUTED, "Meminta kode tag baru dari ERP…");
        bg(() -> app.api.tagWrite(cid, Json.str(roll, "id"), app.opSessionId(), app.userId(), ""), res -> {
            busy = false;
            writeBtn.enabled(true);
            if (!"accepted".equals(Json.str(res, "status"))) {
                banner.show(Ui.TONE_BAD, "ERP menolak: " + Json.str(res.optJSONObject("error"), "message"));
                app.store.set("write.intent." + Json.str(roll, "id"), null);
                liveFlush();
                return;
            }
            write = res.optJSONObject("write");
            banner.show(Ui.TONE_INFO, "Kode tag siap. Pastikan tag menempel di roll.");
            // Ulasan akhir T18-a — Batal: muat tertunda (sinyal selama meminta kode) berjalan sekarang.
            Ui.confirm(this, "Tulis ke tag sekarang?", "Pastikan tag SUDAH menempel di roll " + Json.str(roll, "roll_no")
                    + " dan hanya tag itu yang dekat dengan alat (±5–10 cm).", "Tulis sekarang", this::runWrite, this::liveFlush);
        }, e -> { busy = false; writeBtn.enabled(true); banner.show(Ui.TONE_BAD, "Membuat kode tag perlu sambungan ke ERP. " + friendly(e)); liveFlush(); });
    }

    private void runWrite() {
        if (busy) return;
        busy = true;
        writeBtn.set(R.drawable.ic_refresh, "Menulis & membaca ulang…").enabled(false);
        ScanController sc = app.scanner;
        String epc = Json.str(write, "epc");
        app.radio.execute(() -> {
            if (!sc.acquire(ScanController.Mode.WRITING)) { runOnUiThread(() -> { busy = false; writeBtn.set(R.drawable.ic_pen, "Coba tulis lagi").enabled(true); banner.show(Ui.TONE_WARN, "Radio sedang dipakai layar lain."); liveFlush(); }); return; }
            WriteFlow.Result r;
            try { r = new WriteFlow(app.hardware, app.profile, Thread::sleep).write(epc, null); }
            finally { sc.release(ScanController.Mode.WRITING); }
            WriteFlow.Result res = r;
            runOnUiThread(() -> after(res));
        });
    }

    private void after(WriteFlow.Result r) {
        busy = false;
        Outbox.Who who = app.who();
        String no = Json.str(roll, "roll_no"), writeId = Json.str(write, "id");
        if (r.ok()) {
            beep(true);
            buzz(60);
            OutboxItem it = Outbox.tagConfirm(writeId, no, r.verifiedEpc, r.tid, r.rssi, r.attempts, r.powerDbm, who, System.currentTimeMillis());
            app.store.enqueue(it);
            app.store.set("write.intent." + Json.str(roll, "id"), null);
            app.store.audit("Tag ditulis roll " + no + " EPC " + r.verifiedEpc + " (konfirmasi antre " + it.id + ")");
            banner.show(Ui.TONE_OK, "Tag roll " + no + " berhasil ditulis. " + (app.online ? "Konfirmasi dikirim ke ERP." : "Konfirmasi terkirim saat ada sinyal.")
                    + " Tag lama berhenti berlaku setelah ERP menerima.");
            rollTag.setText("Tag baru: " + Epc.display(r.verifiedEpc));
            rollTag.setTextColor(Ui.OK);
            writeBtn.set(R.drawable.ic_check, "Selesai").enabled(false);
            cancelBtn.view.setVisibility(View.GONE);
            app.requestSync();
            liveFlush();
            return;
        }
        beep(false);
        buzz(250);
        lastFail = r;
        banner.show(Ui.TONE_BAD, "Tulis gagal: " + r.message);
        writeBtn.set(R.drawable.ic_pen, "Coba tulis lagi (kode sama)").enabled(true);
        writeBtn.view.setOnClickListener(v -> runWrite());
        cancelBtn.view.setVisibility(View.VISIBLE);
        liveFlush();
    }

    private void cancelIntent() {
        if (roll == null || write == null || lastFail == null) return;
        WriteFlow.Result r = lastFail;
        String no = Json.str(roll, "roll_no"), writeId = Json.str(write, "id");
        Ui.confirm(this, "Batalkan tulis tag?", "Kode tag ini dicatat gagal dan tidak dipakai lagi.", "Batalkan", () -> {
            app.store.enqueue(Outbox.tagFail(writeId, no, r.code + ": " + r.message, r.attempts, app.who(), System.currentTimeMillis()));
            app.store.set("write.intent." + Json.str(roll, "id"), null);
            app.requestSync();
            toast("Dicatat gagal. Kode tag itu tidak dipakai.");
            finish();
        });
    }
}
