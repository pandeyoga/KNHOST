package id.kainnusantara.handheld;

import android.content.Intent;
import android.os.Bundle;
import android.text.InputType;
import android.text.TextUtils;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.util.List;

import id.kainnusantara.handheld.core.ApiClient;
import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.RollEditForm;
import id.kainnusantara.handheld.core.RollInfo;

/**
 * Ubah data roll (ADAPTASI P4, APK 0.5.0-lab; spec 2026-12-20 §8, kontrak dok 02 §4b) — HANYA ONLINE: tanpa antrean
 * offline, karena koreksi stok butuh validasi seketika di ERP.
 * <p>Isian: qty (satuan roll, koma desimal), lot (teks persis di kain), grade, rak (kode / pindai label rak), catatan, dan
 * alasan wajib (panjang minimal dari server). Periksa → konfirmasi "sebelum → sesudah" → kirim
 * {@code POST /rolls/{id}/correct} berisi field yang berubah saja + {@code expected} info apa adanya, dengan
 * {@code Idempotency-Key} ({@link RollEditForm.RequestKey}: badan sama = kunci sama saat diulang sesudah gangguan).
 * <p>Galat (HTTP 4xx/5xx, {@link RollEditForm#classify}): 409 data berubah → isian diisi ulang dari data terbaru dan staf
 * diminta mengulang (kunci baru); sebagian berlaku → info dimuat ulang; sementara (jaringan, roll sedang diubah, 503) →
 * tekan Simpan lagi (kunci sama, tidak tercatat dua kali); lainnya → pesan ERP. Sukses → kembali ke Info roll yang
 * memuat ulang data lalu menawarkan Cetak ulang label bila label tidak sesuai.
 */
public final class RollEditActivity extends BaseActivity {
    private RollInfo info;
    private RollEditForm form;
    private final RollEditForm.RequestKey key = new RollEditForm.RequestKey();
    private EditText qty, lot, grade, bin, note, reason;
    private TextView nowNo, nowQty, nowLine, qtyLabel, reasonLabel;
    private Ui.Banner banner;
    private Ui.Action save;
    private boolean busy;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        try {
            info = RollInfo.parse(Json.parse(getIntent().getStringExtra("info")));
        } catch (RuntimeException e) {
            toast("Data roll tidak terbaca — buka lagi dari Info roll.");
            finish();
            return;
        }
        form = RollEditForm.of(info);
        LinearLayout root = Ui.screen(this);
        Ui.subHead(this, root, "Ubah data roll", (info.rollNo.isEmpty() ? "Roll tanpa nomor" : info.rollNo) + " · perlu sinyal ke ERP",
                v -> leave());
        LinearLayout body = Ui.scrollBody(root);

        LinearLayout now = Ui.card(this);
        body.addView(now);
        LinearLayout head = Ui.row(this);
        head.addView(Ui.iconTile(this, R.drawable.ic_pen, Ui.INDIGO, Ui.INDIGO_SOFT, 40, 20, 12));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        nowNo = Ui.plain(this, "", 18, Ui.INK, 800);
        nowNo.setSingleLine(true);
        nowNo.setEllipsize(TextUtils.TruncateAt.END);
        tx.addView(nowNo);
        nowLine = Ui.plain(this, "", 13, Ui.MUTED, 500);
        nowLine.setMaxLines(3);
        tx.addView(nowLine);
        head.addView(tx, Ui.weight(1f));
        nowQty = Ui.plain(this, "", 20, Ui.INK, 800);
        head.addView(nowQty, Ui.wrap());
        now.addView(head);

        banner = Ui.banner(body);
        banner.view.setOnClickListener(v -> Ui.alert(this, "Kabar", banner.text.getText().toString()));

        LinearLayout c = Ui.card(this);
        body.addView(c);
        c.addView(Ui.plain(this, "Data baru", 16, Ui.INK, 800));
        TextView hint = Ui.plain(this, "Ubah hanya yang salah. Isian lain biarkan seperti sekarang.", 12, Ui.MUTED, 500);
        hint.setPadding(0, Ui.dp(this, 2), 0, Ui.dp(this, 2));
        c.addView(hint);
        qtyLabel = Ui.label(c, "");
        qty = Ui.field(c, "mis. 52,5", "", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        // Koma DAN titik desimal diterima di locale apa pun (isian awal "52,5"); papan angka tetap tampil.
        qty.setKeyListener(android.text.method.DigitsKeyListener.getInstance("0123456789.,"));
        qty.setRawInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        Ui.label(c, "Lot (persis seperti tertulis di kain, maks. " + RollEditForm.LOT_MAX + " huruf)");
        lot = Ui.field(c, "Lot", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        Ui.label(c, "Grade");
        grade = Ui.field(c, "mis. A", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        Ui.label(c, "Rak (kode rak, atau pindai label rak)");
        LinearLayout br = Ui.row(this);
        c.addView(br, Ui.fill());
        bin = Ui.field(br, "mis. A-01", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        bin.setLayoutParams(Ui.margins(this, new LinearLayout.LayoutParams(0, Ui.dp(this, 52), 1f), 0, 4, 6, 4));
        Ui.squareIcon(br, R.drawable.ic_barcode, "Pindai label rak", v -> scanBin());
        Ui.label(c, "Catatan (boleh kosong, maks. " + RollEditForm.NOTE_MAX + " huruf)");
        note = Ui.field(c, "Catatan roll", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);

        LinearLayout rc = Ui.card(this);
        body.addView(rc);
        reasonLabel = Ui.label(rc, "");
        reason = Ui.field(rc, "mis. Diukur ulang, label salah", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);

        LinearLayout foot = Ui.footer(root);
        foot.setOrientation(LinearLayout.VERTICAL);
        save = Ui.action(foot, R.drawable.ic_check, "Periksa & simpan", v -> review());
        save.view.setMinimumHeight(Ui.dp(this, 56));

        fill();
        if (!app.online) banner.show(Ui.TONE_WARN, "Tidak tersambung ke ERP. Ubah data hanya bisa saat online — periksa Wi-Fi dulu.");
    }

    /**
     * Kembali (tombol kepala / tombol kembali alat): DITAHAN selama kiriman ke ERP berjalan, supaya hasil simpan dan tawaran
     * Cetak ulang label di layar Info tidak hilang.
     */
    private void leave() {
        if (busy) { sound(SOUND_WARN); banner.show(Ui.TONE_INFO, "Sedang menyimpan ke ERP \u2014 tunggu jawabannya dulu, layar ini jangan ditutup."); return; }
        finish();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() { leave(); }

    /** Isi kartu "sekarang" + isian dari data form (awal, atau sesudah data terbaru dimuat). Alasan tidak ditimpa. */
    private void fill() {
        String u = RollInfo.unitShort(form.unit());
        nowNo.setText(info.rollNo.isEmpty() ? "Roll tanpa nomor" : info.rollNo);
        String prod = info.productName.isEmpty() ? info.sku : info.productName;
        nowLine.setText((prod.isEmpty() ? "" : prod + "\n") + "Sekarang: Lot " + dash(form.lotInput()) + " · Grade " + dash(form.gradeInput())
                + " · Rak " + dash(form.binInput()));
        Double q = null;
        try { q = RollEditForm.parseQty(form.qtyInput()); } catch (RollEditForm.Invalid ignored) { }
        nowQty.setText(q == null ? "" : RollInfo.num(q) + (u.isEmpty() ? "" : " " + u));
        qtyLabel.setText("Qty sekarang" + (u.isEmpty() ? "" : " (" + u + ")") + " — panjang hasil ukur");
        reasonLabel.setText("Alasan perubahan (wajib, minimal " + form.reasonMin() + " huruf)");
        qty.setText(form.qtyInput());
        lot.setText(form.lotInput());
        grade.setText(form.gradeInput());
        bin.setText(form.binInput());
        note.setText(form.noteInput());
        if (reason.getText().length() == 0 && !form.reasonInput().isEmpty()) reason.setText(form.reasonInput());
    }

    private static String dash(String s) { return s == null || s.trim().isEmpty() ? "–" : s.trim(); }

    private void push() {
        form.qty(qty.getText().toString()).lot(lot.getText().toString()).grade(grade.getText().toString())
                .bin(bin.getText().toString()).note(note.getText().toString()).reason(reason.getText().toString());
    }

    private void scanBin() {
        C72HardwareAdapter hw = app.hardware;
        if (hw == null) { banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — ketik kode rak."); return; }
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) {
                    hw.stopBarcode();
                    runOnUiThread(() -> { if (!isFinishing()) { bin.setText(data == null ? "" : data.trim()); sound(SOUND_OK); } });
                }
                public void onBarcodeError(String reason) { runOnUiThread(() -> banner.show(Ui.TONE_WARN, "Label rak tidak terbaca. Coba lagi.")); }
            });
            if (!ok || !hw.startBarcode()) runOnUiThread(() -> banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — ketik kode rak."));
        });
    }

    // ── periksa → konfirmasi → kirim ───────────────────────────────────────
    private void review() {
        if (busy) return;
        push();
        List<String> errors = form.errors();
        if (!errors.isEmpty()) { sound(SOUND_WARN); banner.show(Ui.TONE_BAD, TextUtils.join("\n", errors)); return; }
        if (!form.hasChanges()) { banner.show(Ui.TONE_WARN, "Belum ada data yang diubah."); return; }
        if (!app.online) { banner.show(Ui.TONE_WARN, "Tidak tersambung ke ERP. Ubah data hanya bisa saat online — periksa Wi-Fi lalu coba lagi."); return; }
        String msg = TextUtils.join("\n", form.summary()) + "\n\nAlasan: " + form.reasonInput().trim();
        Ui.confirm(this, "Simpan perubahan roll " + info.rollNo + "?", msg, "Simpan", this::send);
    }

    private void send() {
        if (busy) return;
        JSONObject body;
        try { body = form.toBody(); }
        catch (RollEditForm.Invalid e) { banner.show(Ui.TONE_BAD, e.getMessage()); return; }
        String op = app.opSessionId(), uid = app.userId();
        if (!op.isEmpty()) Json.put(body, "operator_session_id", op);
        if (!uid.isEmpty()) Json.put(body, "user_id", uid);
        final JSONObject b = body;
        final String k = key.keyFor(Json.canonical(b), RollEditForm.RequestKey::generate);
        final String id = info.id;
        setBusy(true);
        banner.show(Ui.TONE_MUTED, "Menyimpan ke ERP…");
        bg(() -> app.api.rollCorrect(id, b, k), this::saved, this::failed);
    }

    private void setBusy(boolean on) {
        busy = on;
        save.set(on ? R.drawable.ic_refresh : R.drawable.ic_check, on ? "Menyimpan…" : "Periksa & simpan").enabled(!on);
        for (EditText e : new EditText[]{qty, lot, grade, bin, note, reason}) e.setEnabled(!on);
    }

    private void saved(JSONObject res) {
        setBusy(false);
        key.settle();
        sound(SOUND_DONE);
        Intent data = new Intent().putExtra("saved", true).putExtra("number", Json.str(res, "number"))
                .putExtra("label_outdated", res.optBoolean("label_outdated")).putExtra("applied", RollEditForm.fieldList(res.optJSONArray("applied")));
        setResult(RESULT_OK, data);
        String n = Json.str(res, "number");
        toast("Data roll " + info.rollNo + " tersimpan" + (n.isEmpty() ? "" : " (" + n + ")") + ".");
        finish();
    }

    private void failed(Exception e) {
        setBusy(false);
        if (!(e instanceof ApiClient.ApiException)) { beep(false); banner.show(Ui.TONE_BAD, friendly(e) + " Tekan Simpan lagi."); return; }
        ApiClient.ApiException a = (ApiClient.ApiException) e;
        JSONObject d = a.detail;
        String msg = a.staffMessage();   // tanpa teks transport mentah (proxy 502 → "Server sedang bermasalah…")
        switch (RollEditForm.classify(a.status, a.code, d)) {
            case LOGIN:
                return;   // BaseActivity membuka layar Login (antrean lain tetap)
            case REBASE: {
                key.settle();
                form.rebase(d.optJSONObject("roll"));
                fill();
                setResult(RESULT_FIRST_USER);
                sound(SOUND_WARN);
                banner.show(Ui.TONE_WARN, msg + " Isian sekarang memakai data terbaru — isi ulang perubahan Anda, lalu simpan lagi.");
                return;
            }
            case RELOAD: {
                key.settle();
                setResult(RESULT_FIRST_USER);
                sound(SOUND_WARN);
                String done = RollEditForm.fieldList(d == null ? null : d.optJSONArray("applied"));
                String head = msg + (done.isEmpty() ? "" : " Sudah tersimpan: " + done + ".");
                banner.show(Ui.TONE_WARN, head + " Memuat data terbaru…");
                reload(head);
                return;
            }
            case RETRY: {
                beep(false);
                String why;
                if ("ROLL_BUSY".equals(a.code)) why = "Roll ini sedang diubah staf lain. Tunggu sebentar, lalu tekan Simpan lagi.";
                else if ("NETWORK".equals(a.code)) why = "Tidak tersambung ke ERP. Periksa Wi-Fi, lalu tekan Simpan lagi.";
                else why = msg + " Tekan Simpan lagi sebentar lagi.";
                banner.show(Ui.TONE_WARN, why + " Perubahan yang sama tidak akan tercatat dua kali.");
                return;   // kunci DISIMPAN: badan sama → kunci sama
            }
            default:
                key.settle();
                beep(false);
                banner.show(Ui.TONE_BAD, msg);
        }
    }

    /** Sebagian sudah berlaku / data tidak pasti: muat ulang info (expected baru) sebelum staf mengulang. */
    private void reload(String head) {
        setBusy(true);
        bg(() -> app.api.rollInfo(info.id), res -> {
            setBusy(false);
            RollInfo fresh;
            try { fresh = RollInfo.parse(res); }
            catch (IllegalArgumentException ex) { banner.show(Ui.TONE_BAD, head + " Data terbaru tidak terbaca — kembali ke Info roll."); return; }
            String r = reason.getText().toString();
            info = fresh;
            form = RollEditForm.of(fresh).reason(r);
            fill();
            if (!fresh.correctAllowed()) {
                save.enabled(false);
                banner.show(Ui.TONE_WARN, head + " " + (fresh.correctBlockedText().isEmpty() ? "Roll ini tidak bisa diubah lagi." : fresh.correctBlockedText()));
                return;
            }
            banner.show(Ui.TONE_WARN, head + " Isian sekarang memakai data terbaru — periksa lalu simpan lagi bila masih perlu.");
        }, ex -> {
            setBusy(false);
            save.enabled(false);
            banner.show(Ui.TONE_BAD, head + " Data terbaru belum termuat (" + friendly(ex) + ") — kembali ke Info roll lalu buka Ubah data lagi.");
        });
    }
}
