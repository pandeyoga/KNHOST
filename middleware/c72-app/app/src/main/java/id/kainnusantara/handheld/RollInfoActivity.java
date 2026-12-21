package id.kainnusantara.handheld;

import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.List;

import id.kainnusantara.handheld.core.ApiClient;
import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.NearestTag;
import id.kainnusantara.handheld.core.RangeMode;
import id.kainnusantara.handheld.core.ReadAggregator;
import id.kainnusantara.handheld.core.ReprintKeys;
import id.kainnusantara.handheld.core.RollInfo;
import id.kainnusantara.handheld.core.ScanController;

/**
 * Info roll (ADAPTASI P3/P4, APK 0.5.0-lab; spec 2026-12-20 §8, kontrak dok 02 §4b): kartu data roll dengan qty besar,
 * tab <b>Riwayat</b> (linimasa, terbaru di atas) dan <b>Dokumen</b> (SO, transfer, antar-PT, retur, koreksi, …), tombol
 * <b>Ubah data</b> (izin + status roll dari server) dan <b>Cetak ulang label</b> (izin + roll bertag aktif).
 * <p>Dibuka dari: hasil Cari roll (tombol Info), ketuk baris di layar pindai, ubin Beranda "Info roll". Extra
 * {@code roll_id} → info langsung; {@code code} (nomor roll / kode tag) → {@code lookup} dulu; tanpa keduanya → staf
 * menahan picu di dekat roll. Tombol picu di layar ini SELALU = baca roll terdekat ({@link NearestTag}: tag terkuat,
 * sinyal mirip ditolak) → {@code lookup} → {@code info}. Info hanya membaca (tidak mencatat pindai di ERP).
 * <p>Sesudah Ubah data tersimpan, info dimuat ulang; bila label tidak lagi sesuai ({@code label_outdated}) → tawarkan
 * Cetak ulang label (hanya bila {@code can_reprint}). Teks tanpa EPC/kode teknis (tag = 8 huruf terakhir).
 */
public final class RollInfoActivity extends BaseActivity {
    static final int REQ_EDIT = 51;
    /** Batas aman satu tahan-picu (picu macet / mode tekan-tekan tanpa tekan kedua). */
    static final long READ_MAX_MS = 10_000;
    /** Tombol layar "Baca tag roll" (tanpa picu): jendela baca singkat. */
    static final long READ_TAP_MS = 1500;
    /** Riwayat yang digambar (roll lama bisa ratusan kejadian); sisanya disebut jumlahnya. */
    static final int MAX_ROWS = 150;
    private static final int TAB_HISTORY = 0, TAB_DOCS = 1;

    private Ui.Bar bar;
    private Ui.Banner banner;
    private LinearLayout pickCard, rollCard, tabsCard, listBox;
    private EditText codeField;
    private TextView otherLink, tabHist, tabDocs, blockText;
    private Ui.Action readBtn, editBtn, printBtn;
    private RollInfo info;
    private int tab = TAB_HISTORY;
    private int loadSeq;
    /** Kunci cetak ulang per roll: dipertahankan selama percobaan terakhir roll itu berakhir sementara (tidak dobel). */
    private final ReprintKeys reprintKeys = new ReprintKeys();
    private boolean printing;
    /** Kembali dari Ubah data yang tersimpan: sesudah info dimuat ulang → kabar + tawaran Cetak ulang label. */
    private boolean offerAfterLoad;
    private String savedNumber = "";
    private volatile boolean reading, destroyed;
    private volatile int readSeq;
    private final ReadAggregator readAgg = new ReadAggregator(200);

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout root = Ui.screen(this);
        bar = Ui.subHead(this, root, "Info roll", "Tahan tombol picu di dekat roll");
        otherLink = Ui.plain(this, "Roll lain", 14, Ui.BRAND, 800);
        otherLink.setGravity(Gravity.CENTER);
        otherLink.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 8), 0);
        otherLink.setContentDescription("Cari roll lain");
        otherLink.setOnClickListener(v -> showPicker(true));
        otherLink.setVisibility(View.GONE);
        bar.view.addView(otherLink, Ui.lp(-2, Ui.dp(this, 48)));
        LinearLayout body = Ui.scrollBody(root);
        buildPicker(body);
        banner = Ui.banner(body);
        banner.view.setOnClickListener(v -> Ui.alert(this, "Kabar", banner.text.getText().toString()));
        rollCard = Ui.card(this);
        rollCard.setVisibility(View.GONE);
        body.addView(rollCard);
        tabsCard = Ui.card(this);
        tabsCard.setPadding(0, 0, 0, Ui.dp(this, 4));
        tabsCard.setVisibility(View.GONE);
        body.addView(tabsCard);
        buildTabs();

        LinearLayout foot = Ui.footer(root);
        foot.setOrientation(LinearLayout.VERTICAL);
        blockText = Ui.plain(this, "", 12, Ui.MUTED, 600);
        blockText.setPadding(Ui.dp(this, 2), 0, Ui.dp(this, 2), Ui.dp(this, 6));
        blockText.setVisibility(View.GONE);
        foot.addView(blockText, Ui.fill());
        editBtn = big(Ui.action(foot, R.drawable.ic_pen, "Ubah data", v -> openEdit()), false);
        printBtn = big(Ui.action(foot, R.drawable.ic_printer, "Cetak ulang label", v -> confirmReprint()), true);
        readBtn = big(Ui.action(foot, R.drawable.ic_radio, "Baca tag roll", v -> { if (reading) stopRead(); else startRead(READ_TAP_MS); }), true);

        String rollId = getIntent().getStringExtra("roll_id"), code = getIntent().getStringExtra("code");
        if (rollId != null && !rollId.trim().isEmpty()) { showPicker(false); load(rollId.trim(), false); }
        else if (code != null && !code.trim().isEmpty()) { showPicker(false); lookupCode(code.trim()); }
        else banner.show(Ui.TONE_INFO, triggerHint());
        render();
    }

    /** Aksi kaki 56 dp (aksi utama); {@code gap} = jarak atas dari tombol sebelumnya. */
    private Ui.Action big(Ui.Action a, boolean gap) {
        a.view.setMinimumHeight(Ui.dp(this, 56));
        if (gap) ((LinearLayout.LayoutParams) a.view.getLayoutParams()).setMargins(0, Ui.dp(this, 8), 0, 0);
        return a;
    }

    private String triggerHint() {
        return app.profile.triggerHold ? "Tahan tombol picu di dekat tag roll, lalu lepas — roll terdekat yang tampil."
                : "Tekan tombol picu di dekat tag roll, tekan lagi untuk berhenti — roll terdekat yang tampil.";
    }

    // ── pilih roll ──────────────────────────────────────────────────────────
    private void buildPicker(LinearLayout body) {
        pickCard = Ui.card(this);
        body.addView(pickCard);
        LinearLayout h = Ui.row(this);
        h.addView(Ui.iconTile(this, R.drawable.ic_radio, Ui.BRAND, Ui.BRAND_SOFT, 40, 20, 12));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        tx.addView(Ui.plain(this, "Roll mana?", 16, Ui.INK, 800));
        TextView hint = Ui.plain(this, "Tahan picu di dekat tag roll, atau ketik / pindai nomor roll di label.", 13, Ui.MUTED, 500);
        hint.setMaxLines(3);
        tx.addView(hint);
        h.addView(tx, Ui.weight(1f));
        pickCard.addView(h);
        LinearLayout r = Ui.row(this);
        r.setPadding(0, Ui.dp(this, 10), 0, 0);
        pickCard.addView(r, Ui.fill());
        codeField = Ui.field(r, "Nomor roll", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        codeField.setLayoutParams(Ui.margins(this, new LinearLayout.LayoutParams(0, Ui.dp(this, 52), 1f), 0, 0, 6, 0));
        codeField.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        codeField.setOnEditorActionListener((v, id, ev) -> { lookupTyped(); return true; });
        View bc = Ui.squareIcon(r, R.drawable.ic_barcode, "Pindai label roll", v -> scanLabel());
        ((LinearLayout.LayoutParams) bc.getLayoutParams()).setMargins(0, 0, Ui.dp(this, 6), 0);
        Ui.squareIcon(r, R.drawable.ic_search, "Cari nomor roll", v -> lookupTyped());
    }

    private void showPicker(boolean on) {
        pickCard.setVisibility(on ? View.VISIBLE : View.GONE);
        if (on) codeField.requestFocus();
        otherLink.setVisibility(!on && info != null ? View.VISIBLE : View.GONE);
    }

    private void lookupTyped() {
        String c = codeField.getText().toString().trim();
        if (c.isEmpty()) { banner.show(Ui.TONE_WARN, "Isi nomor roll, pindai labelnya, atau tahan picu di dekat roll."); codeField.requestFocus(); return; }
        lookupCode(c);
    }

    private void scanLabel() {
        C72HardwareAdapter hw = app.hardware;
        if (hw == null) { banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — ketik nomor roll."); return; }
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) {
                    hw.stopBarcode();
                    onUi(() -> { String c = data == null ? "" : data.trim(); codeField.setText(c); if (!c.isEmpty()) lookupCode(c); });
                }
                public void onBarcodeError(String reason) { onUi(() -> banner.show(Ui.TONE_WARN, "Label tidak terbaca. Coba lagi.")); }
            });
            if (!ok || !hw.startBarcode()) onUi(() -> banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — ketik nomor roll."));
        });
    }

    /** Nomor roll / kode tag → roll (lookup ERP) → info. Kartu roll lama disembunyikan supaya tidak tertukar. */
    private void lookupCode(String code) {
        final int seq = ++loadSeq;
        clearRoll();
        banner.show(Ui.TONE_MUTED, "Mencari roll…");
        bg(() -> app.api.lookup(code), res -> {
            if (seq != loadSeq) return;
            String id = Json.str(res.optJSONObject("roll"), "id");
            if (id.isEmpty()) { beep(false); banner.show(Ui.TONE_BAD, "Roll tidak ditemukan."); showPicker(true); return; }
            load(id, false);
        }, e -> {
            if (seq != loadSeq) return;
            beep(false);
            banner.show(Ui.TONE_BAD, netText(e, "Mencari roll"));
            showPicker(true);
        });
    }

    private static String netText(Exception e, String what) {
        if (e instanceof ApiClient.ApiException && "NETWORK".equals(((ApiClient.ApiException) e).code))
            return what + " perlu sinyal ke ERP. Periksa Wi-Fi lalu coba lagi.";
        return friendly(e);
    }

    // ── muat & tampil ───────────────────────────────────────────────────────
    /** {@code quiet} = muat ulang di tempat (sesudah ubah data / cetak): kartu lama tetap, galat tidak menimpa kabar. */
    private void load(String rollId, boolean quiet) {
        final int seq = ++loadSeq;
        if (!quiet) banner.show(Ui.TONE_MUTED, "Memuat info roll…");
        bg(() -> app.api.rollInfo(rollId), res -> {
            if (seq != loadSeq) return;
            RollInfo i;
            try { i = RollInfo.parse(res); }
            catch (IllegalArgumentException ex) { banner.show(Ui.TONE_BAD, "Jawaban ERP tidak lengkap — coba muat ulang."); return; }
            if (info == null || !info.id.equals(i.id)) tab = TAB_HISTORY;   // kunci cetak ulang TIDAK direset (per roll)
            info = i;
            showPicker(false);
            render();
            if (offerAfterLoad) { offerAfterLoad = false; afterSaved(); }
            else if (!quiet) {
                if (i.needsReprint()) banner.show(Ui.TONE_WARN, "Label roll ini sudah tidak sesuai data (qty, lot, atau grade berubah) — cetak ulang label.");
                else banner.hide();
            }
        }, e -> {
            if (seq != loadSeq) return;
            if (quiet) {
                if (offerAfterLoad) {   // tersimpan, tetapi data terbaru belum termuat: jangan biarkan kabar "Memuat…"
                    offerAfterLoad = false;
                    banner.show(Ui.TONE_WARN, "Data roll tersimpan" + (savedNumber.isEmpty() ? "" : " (" + savedNumber + ")")
                            + ", tetapi info terbaru belum termuat: " + netText(e, "Info roll") + " Buka lagi Info roll untuk cetak ulang label bila perlu.");
                }
                return;
            }
            beep(false);
            banner.show(Ui.TONE_BAD, netText(e, "Info roll"));
            if (info == null) showPicker(true);
        });
    }

    private void clearRoll() {
        info = null;
        render();
    }

    private void render() {
        boolean has = info != null;
        rollCard.setVisibility(has ? View.VISIBLE : View.GONE);
        tabsCard.setVisibility(has ? View.VISIBLE : View.GONE);
        otherLink.setVisibility(has && pickCard.getVisibility() != View.VISIBLE ? View.VISIBLE : View.GONE);
        bar.sub.setText(has ? (info.rollNo.isEmpty() ? "Roll tanpa nomor" : info.rollNo) + " · tahan picu untuk roll lain" : "Tahan tombol picu di dekat roll");
        if (has) { renderCard(); renderList(); }
        paintFoot();
    }

    private void renderCard() {
        rollCard.removeAllViews();
        LinearLayout head = Ui.row(this);
        head.addView(Ui.iconTile(this, R.drawable.ic_tag, Ui.BRAND, Ui.BRAND_SOFT, 44, 22, 12));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        TextView no = Ui.plain(this, info.rollNo.isEmpty() ? "Roll tanpa nomor" : info.rollNo, 20, Ui.INK, 800);
        no.setSingleLine(true);
        no.setEllipsize(TextUtils.TruncateAt.END);
        tx.addView(no);
        String prod = join(info.productName, info.sku);
        if (!prod.isEmpty()) {
            TextView p = Ui.plain(this, prod, 13, Ui.MUTED, 500);
            p.setMaxLines(2);
            tx.addView(p);
        }
        head.addView(tx, Ui.weight(1f));
        rollCard.addView(head);

        TextView qty = Ui.plain(this, info.qtyText(), 36, Ui.INK, 800);
        qty.setPadding(0, Ui.dp(this, 8), 0, 0);
        rollCard.addView(qty);
        rollCard.addView(Ui.plain(this, "Sisa panjang roll", 12, Ui.MUTED, 600));

        LinearLayout pills = Ui.row(this);
        pills.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 4));
        if (!info.statusLabel.isEmpty()) {
            boolean ok = "available".equals(info.status);
            Ui.pill(pills, info.statusLabel, ok ? Ui.OK : Ui.WARN, ok ? Ui.OK_SOFT : Ui.WARN_SOFT);
        }
        if (info.needsReprint()) {
            TextView lp = Ui.pill(pills, "Label perlu dicetak ulang", Ui.WARN, Ui.WARN_SOFT);
            ((LinearLayout.LayoutParams) lp.getLayoutParams()).setMargins(pills.getChildCount() > 1 ? Ui.dp(this, 6) : 0, 0, 0, 0);
        }
        if (pills.getChildCount() > 0) rollCard.addView(pills, Ui.fill());

        detail("Lot", info.lotText());
        detail("Grade", info.grade);
        detail("Tempat", info.placeText());
        if (!info.ownerName.isEmpty()) detail("Pemilik", info.ownerName);
        detail("Tag", info.tagText());
        if (!info.note.isEmpty()) detail("Catatan", info.note);
    }

    private void detail(String label, String value) {
        LinearLayout r = Ui.row(this);
        r.setGravity(Gravity.TOP);
        r.setPadding(0, Ui.dp(this, 5), 0, Ui.dp(this, 1));
        TextView l = Ui.plain(this, label, 13, Ui.MUTED, 600);
        r.addView(l, Ui.lp(Ui.dp(this, 76), -2));
        TextView v = Ui.plain(this, value == null || value.trim().isEmpty() ? "–" : value.trim(), 14, Ui.INK, 700);
        r.addView(v, Ui.weight(1f));
        rollCard.addView(r, Ui.fill());
    }

    private static String join(String... parts) {
        StringBuilder b = new StringBuilder();
        for (String p : parts) {
            if (p == null || p.trim().isEmpty()) continue;
            b.append(b.length() > 0 ? " · " : "").append(p.trim());
        }
        return b.toString();
    }

    // ── tab Riwayat / Dokumen ───────────────────────────────────────────────
    private void buildTabs() {
        LinearLayout seg = Ui.row(this);
        seg.setBackground(Ui.round(this, Ui.GREY_SOFT, 12, 0, 0));
        seg.setPadding(Ui.dp(this, 3), Ui.dp(this, 3), Ui.dp(this, 3), Ui.dp(this, 3));
        tabHist = tabCell(seg, TAB_HISTORY);
        tabDocs = tabCell(seg, TAB_DOCS);
        tabsCard.addView(seg, Ui.margins(this, Ui.fill(), 10, 10, 10, 4));
        listBox = Ui.col(this);
        tabsCard.addView(listBox, Ui.fill());
    }

    private TextView tabCell(LinearLayout seg, int which) {
        TextView t = Ui.plain(this, "", 14, Ui.MUTED, 700);
        t.setGravity(Gravity.CENTER);
        t.setOnClickListener(v -> { if (tab != which) { tab = which; renderList(); } });
        seg.addView(t, new LinearLayout.LayoutParams(0, Ui.dp(this, 48), 1f));
        return t;
    }

    private void paintTab(TextView t, boolean on, String text) {
        t.setText(text);
        t.setTextColor(on ? Ui.BRAND : Ui.MUTED);
        t.setTypeface(Ui.font(on ? 800 : 700));
        t.setBackground(on ? Ui.round(this, Color.WHITE, 10, Ui.LINE2, 1) : null);
        t.setContentDescription(text + (on ? ", dipilih" : ""));
    }

    private void renderList() {
        paintTab(tabHist, tab == TAB_HISTORY, "Riwayat (" + info.events.size() + ")");
        paintTab(tabDocs, tab == TAB_DOCS, "Dokumen (" + info.documents.size() + ")");
        listBox.removeAllViews();
        if (tab == TAB_HISTORY) {
            List<RollInfo.Event> evs = info.newestFirst();
            if (evs.isEmpty()) { empty("Belum ada riwayat untuk roll ini."); return; }
            listBox.addView(caption("Terbaru di atas"));
            for (int i = 0; i < evs.size() && i < MAX_ROWS; i++) eventRow(evs.get(i), i > 0);
            if (evs.size() > MAX_ROWS) listBox.addView(caption((evs.size() - MAX_ROWS) + " kejadian lama lainnya — lihat di ERP (Info roll)."));
        } else {
            if (info.documents.isEmpty()) { empty("Tidak ada dokumen terkait."); return; }
            for (int i = 0; i < info.documents.size() && i < MAX_ROWS; i++) docRow(info.documents.get(i), i > 0);
            if (info.documents.size() > MAX_ROWS) listBox.addView(caption((info.documents.size() - MAX_ROWS) + " dokumen lainnya — lihat di ERP (Info roll)."));
        }
    }

    private TextView caption(String s) {
        TextView t = Ui.plain(this, s, 12, Ui.MUTED, 600);
        t.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), Ui.dp(this, 14), Ui.dp(this, 2));
        return t;
    }

    private void empty(String s) {
        TextView t = Ui.plain(this, s, 14, Ui.MUTED, 600);
        t.setGravity(Gravity.CENTER);
        t.setPadding(Ui.dp(this, 16), Ui.dp(this, 18), Ui.dp(this, 16), Ui.dp(this, 18));
        listBox.addView(t, Ui.fill());
    }

    private void line() {
        View v = new View(this);
        v.setBackgroundColor(Ui.LINE);
        listBox.addView(v, Ui.margins(this, Ui.lp(-1, Math.max(1, Ui.dp(this, 1))), 14, 0, 14, 0));
    }

    private void eventRow(RollInfo.Event e, boolean divider) {
        if (divider) line();
        LinearLayout r = Ui.row(this);
        r.setGravity(Gravity.TOP);
        r.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 14), Ui.dp(this, 10));
        int[] look = eventLook(e.kind);
        r.addView(Ui.iconTile(this, look[0], look[1], look[2], 32, 16, 9));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 10), 0, Ui.dp(this, 6), 0);
        TextView t = Ui.plain(this, e.title.isEmpty() ? "Kejadian" : e.title, 14, Ui.INK, 800);
        t.setMaxLines(2);
        tx.addView(t);
        String where = join(e.docNumber, e.fromTo());
        if (!where.isEmpty()) tx.addView(Ui.plain(this, where, 12, Ui.INK, 500));
        long at = e.atMs();
        String meta = join(at > 0 ? wib(at) : "", e.actor);
        if (!meta.isEmpty()) tx.addView(Ui.plain(this, meta, 12, Ui.MUTED, 500));
        if (!e.note.isEmpty()) {
            TextView n = Ui.plain(this, "Catatan: " + e.note, 12, Ui.MUTED, 500);
            n.setMaxLines(3);
            tx.addView(n);
        }
        r.addView(tx, Ui.weight(1f));
        String q = e.qtyText(info.unit);
        if (!q.isEmpty()) r.addView(Ui.plain(this, q, 14, e.qtyDelta > 0 ? Ui.OK : Ui.BAD, 800), Ui.wrap());
        listBox.addView(r, Ui.fill());
    }

    private void docRow(RollInfo.Doc d, boolean divider) {
        if (divider) line();
        LinearLayout r = Ui.row(this);
        r.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 14), Ui.dp(this, 10));
        r.setMinimumHeight(Ui.dp(this, 56));
        r.addView(Ui.iconTile(this, docIcon(d.type), Ui.BRAND, Ui.BRAND_SOFT, 32, 16, 9));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 10), 0, Ui.dp(this, 6), 0);
        TextView t = Ui.plain(this, d.title(), 14, Ui.INK, 800);
        t.setMaxLines(2);
        tx.addView(t);
        if (!d.number.isEmpty()) tx.addView(Ui.plain(this, d.number, 12, Ui.MUTED, 600));
        r.addView(tx, Ui.weight(1f));
        if (!d.statusLabel.isEmpty()) Ui.pill(r, d.statusLabel, Ui.INK, Ui.GREY_SOFT);
        listBox.addView(r, Ui.fill());
    }

    /** Ikon + warna per jenis kejadian (kode jenis TIDAK ditampilkan). */
    private static int[] eventLook(String kind) {
        switch (kind == null ? "" : kind) {
            case "acquired": case "putaway": return new int[]{R.drawable.ic_package, Ui.OK, Ui.OK_SOFT};
            case "cut": return new int[]{R.drawable.ic_scissors, Ui.WARN, Ui.WARN_SOFT};
            case "movement": return new int[]{R.drawable.ic_transfer, Ui.BRAND, Ui.BRAND_SOFT};
            case "correction": return new int[]{R.drawable.ic_pen, Ui.INDIGO, Ui.INDIGO_SOFT};
            case "qc": case "verify": return new int[]{R.drawable.ic_verify, Ui.INDIGO, Ui.INDIGO_SOFT};
            case "hold": return new int[]{R.drawable.ic_alert, Ui.WARN, Ui.WARN_SOFT};
            case "tag": return new int[]{R.drawable.ic_tag, Ui.OK, Ui.OK_SOFT};
            case "print": return new int[]{R.drawable.ic_printer, Ui.MUTED, Ui.GREY_SOFT};
            case "gate": case "scan": return new int[]{R.drawable.ic_radio, Ui.MUTED, Ui.GREY_SOFT};
            case "loading": return new int[]{R.drawable.ic_truck, Ui.BRAND, Ui.BRAND_SOFT};
            default: return new int[]{R.drawable.ic_info, Ui.MUTED, Ui.GREY_SOFT};
        }
    }

    private static int docIcon(String type) {
        switch (type == null ? "" : type) {
            case "po": case "grn": case "putaway_order": return R.drawable.ic_package;
            case "manual_receipt": case "registration": return R.drawable.ic_plus;
            case "cycle_count": return R.drawable.ic_count;
            case "so": return R.drawable.ic_tasks;
            case "delivery_note": case "subcon": return R.drawable.ic_truck;
            case "manual_issue": return R.drawable.ic_send;
            case "transfer": case "interco": return R.drawable.ic_transfer;
            case "return": return R.drawable.ic_refresh;
            case "roll_correction": return R.drawable.ic_pen;
            case "print_job": return R.drawable.ic_printer;
            case "parent_roll": case "child_roll": return R.drawable.ic_scissors;
            default: return R.drawable.ic_info;
        }
    }

    // ── kaki: Ubah data · Cetak ulang label · Baca tag ─────────────────────
    private void paintFoot() {
        boolean has = info != null;
        boolean edit = has && info.canCorrect && !reading;
        boolean print = has && info.reprintAllowed() && !reading;
        editBtn.view.setVisibility(edit ? View.VISIBLE : View.GONE);
        if (edit) editBtn.enabled(info.correctAllowed() && !printing);
        String block = has && !reading ? info.correctBlockedText() : "";
        blockText.setText(block);
        blockText.setVisibility(block.isEmpty() ? View.GONE : View.VISIBLE);
        printBtn.view.setVisibility(print ? View.VISIBLE : View.GONE);
        if (print) {
            printBtn.set(printing ? R.drawable.ic_refresh : R.drawable.ic_printer, printing ? "Mengirim ke printer…" : "Cetak ulang label").enabled(!printing);
            if (info.needsReprint()) printBtn.tone(Ui.WARN, Color.WHITE, 0);
            else printBtn.tone(Color.WHITE, Ui.INK, Ui.LINE2);
        }
        boolean read = !has || reading || (!edit && !print);
        readBtn.view.setVisibility(read ? View.VISIBLE : View.GONE);
        if (reading) readBtn.set(R.drawable.ic_stop, "Berhenti membaca").tone(Ui.BAD, Color.WHITE, 0);
        else if (has) readBtn.set(R.drawable.ic_radio, "Baca roll lain").tone(Color.WHITE, Ui.INK, Ui.LINE2);
        else readBtn.set(R.drawable.ic_radio, "Baca tag roll").tone(Ui.BRAND, Color.WHITE, 0);
        LinearLayout.LayoutParams p = (LinearLayout.LayoutParams) printBtn.view.getLayoutParams();
        p.setMargins(0, edit ? Ui.dp(this, 8) : 0, 0, 0);
        LinearLayout.LayoutParams rp = (LinearLayout.LayoutParams) readBtn.view.getLayoutParams();
        rp.setMargins(0, edit || print ? Ui.dp(this, 8) : 0, 0, 0);
    }

    // ── Ubah data ───────────────────────────────────────────────────────────
    private void openEdit() {
        if (info == null || reading) return;
        if (!info.correctAllowed()) { banner.show(Ui.TONE_WARN, info.correctBlockedText()); return; }
        startActivityForResult(new Intent(this, RollEditActivity.class).putExtra("info", info.slim().toString()), REQ_EDIT);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != REQ_EDIT || info == null) return;
        if (res == RESULT_OK && data != null && data.getBooleanExtra("saved", false)) {
            String n = data.getStringExtra("number");
            savedNumber = n == null ? "" : n;
            offerAfterLoad = true;
            banner.show(Ui.TONE_OK, "Data roll tersimpan" + (savedNumber.isEmpty() ? "" : " (" + savedNumber + ")") + ". Memuat data terbaru…");
        }
        load(info.id, true);   // selalu muat ulang: koreksi tersimpan, data berubah (409), atau sebagian berlaku
    }

    /** Sesudah Ubah data tersimpan & info dimuat ulang: kabar + tawaran Cetak ulang label bila label tidak sesuai. */
    private void afterSaved() {
        String head = "Data roll " + info.rollNo + " tersimpan" + (savedNumber.isEmpty() ? "" : " (" + savedNumber + ")") + ".";
        if (!info.needsReprint()) { banner.show(Ui.TONE_OK, head); return; }
        if (info.reprintAllowed()) {
            banner.show(Ui.TONE_WARN, head + " Label di roll sudah tidak sesuai — cetak ulang label.");
            Ui.confirm(this, "Cetak ulang label?", head + "\n\nLabel di roll sudah tidak sesuai data baru (qty, lot, atau grade). Cetak ulang label sekarang?",
                    "Cetak ulang", this::reprint);
        } else if (!info.tagged()) {
            banner.show(Ui.TONE_WARN, head + " Roll ini belum bertag — cetak label lewat Cetak & Verifikasi di ERP.");
        } else {
            banner.show(Ui.TONE_WARN, head + " Label perlu dicetak ulang — minta petugas yang berizin cetak label.");
        }
    }

    // ── Cetak ulang label ───────────────────────────────────────────────────
    private void confirmReprint() {
        if (info == null || !info.reprintAllowed() || printing || reading) return;
        Ui.confirm(this, "Cetak ulang label?", "Label roll " + info.rollNo + " dicetak ulang di printer gudang roll. Tag di roll tetap sama.",
                "Cetak ulang", this::reprint);
    }

    /**
     * Kunci idempotensi per roll ({@link ReprintKeys}): dipakai ulang bila kiriman terakhir roll ini berakhir sementara
     * (jawaban hilang di jalan → tidak tercetak dua kali), juga sesudah layar memuat ulang / membaca roll yang sama lagi.
     */
    private void reprint() {
        if (info == null || printing) return;
        final String id = info.id, no = info.rollNo;
        final String k = reprintKeys.keyFor(id, ReprintKeys::generate);
        printing = true;
        paintFoot();
        banner.show(Ui.TONE_MUTED, "Mengirim label ke printer…");
        bg(() -> app.api.rollReprint(id, k), res -> {
            printing = false;
            reprintKeys.succeeded(id);
            paintFoot();
            String state = Json.str(res, "printer_state"), job = Json.str(res, "job_number"), warn = Json.str(res, "printer_warning");
            String head = res.optBoolean("replay")
                    ? "Label roll " + no + " sudah terkirim ke printer tadi" + (job.isEmpty() ? "" : " (" + job + ")") + " — tidak dicetak dua kali."
                    : "Label roll " + no + " dikirim ke printer" + (job.isEmpty() ? "" : " (" + job + ")") + ".";
            if ("ready".equals(state)) { sound(SOUND_DONE); banner.show(Ui.TONE_OK, head); }
            else { sound(SOUND_WARN); banner.show(Ui.TONE_WARN, head + " " + (warn.isEmpty() ? "Printer belum siap — periksa printer di ERP." : warn)); }
            if (info != null && id.equals(info.id)) load(id, true);
        }, e -> {
            printing = false;
            paintFoot();
            boolean again;
            if (e instanceof ApiClient.ApiException) {
                ApiClient.ApiException a = (ApiClient.ApiException) e;
                again = reprintKeys.failed(id, a.status, a.code, a.retryable);
            } else again = reprintKeys.pending(id);   // galat di alat (bukan jawaban ERP): kunci tetap
            beep(false);
            banner.show(Ui.TONE_BAD, "Cetak ulang belum terkirim: " + netText(e, "Cetak ulang label")
                    + (again ? " Tekan Cetak ulang label lagi — tidak akan tercetak dua kali." : ""));
        });
    }

    // ── baca roll terdekat (picu) ───────────────────────────────────────────
    @Override boolean usesTrigger() { return true; }

    @Override
    void onTriggerDown() {
        if (printing) { banner.show(Ui.TONE_INFO, "Sedang mengirim cetak ulang label… tunggu sebentar, lalu tahan picu lagi."); return; }
        if (app.profile.triggerHold) { if (!reading) startRead(READ_MAX_MS); }
        else if (reading) stopRead();
        else startRead(READ_MAX_MS);
    }

    @Override void onTriggerUp() { if (app.profile.triggerHold) stopRead(); }

    /** Jalankan pada utas UI hanya bila layar masih hidup. */
    private void onUi(Runnable r) { runOnUiThread(() -> { if (!isFinishing() && !isDestroyed()) r.run(); }); }

    /**
     * Baca tag di dekat alat dengan daya preset Dekat ({@link NearestTag#RANGE_KIND}) selama picu ditahan (paling lama
     * {@code maxMs}); radio dipegang eksklusif, daya SELALU kembali ke normal profil, lalu tag terdekat dicari ke ERP.
     */
    private void startRead(long maxMs) {
        if (reading || printing) return;
        final C72HardwareAdapter hw = app.hardware;
        final ScanController sc = app.scanner;
        if (hw == null || sc == null) { banner.show(Ui.TONE_WARN, "Radio RFID belum siap — buka Lainnya › Diagnostik."); return; }
        reading = true;
        final int seq = ++readSeq;
        paintFoot();
        banner.show(Ui.TONE_MUTED, "Membaca tag terdekat… dekatkan alat ke tag roll.");
        final int power = app.profile.range(NearestTag.RANGE_KIND).dbm(RangeMode.Preset.NEAR);
        final int normal = app.profile.powerDbm;
        final long until = System.currentTimeMillis() + maxMs;
        app.radio.execute(() -> {
            if (!hw.ready()) { onUi(() -> readDone(seq, null, "Radio RFID belum siap — buka Lainnya › Diagnostik.")); return; }
            if (!sc.acquire(ScanController.Mode.IDENTIFYING)) { onUi(() -> readDone(seq, null, "Radio sedang dipakai layar lain. Coba lagi sebentar.")); return; }
            boolean started = false;
            String fail = null;
            try {
                readAgg.clear();   // di utas radio: pembacaan sebelumnya pasti sudah berhenti (satu utas radio)
                // Seperti WriteFlow: daya dekat WAJIB terpasang — tidak membaca diam-diam dengan daya normal (roll lain ikut terbaca).
                if (!hw.setPower(power)) fail = "Radio tidak bisa diatur ke jarak dekat — tidak membaca supaya tidak salah roll. Coba lagi, atau buka Lainnya › Diagnostik.";
                else {
                    started = hw.beginInventory((e, tid, rssi, mono, wall) -> readAgg.offer(e, tid, rssi, mono, wall));
                    if (!started) fail = "Radio menolak mulai membaca. Coba lagi.";
                }
                while (started && reading && seq == readSeq && !destroyed && System.currentTimeMillis() < until) {
                    try { Thread.sleep(50); } catch (InterruptedException ie) { break; }
                }
            } catch (RuntimeException ex) {
                fail = "Radio galat saat membaca. Coba lagi.";
            } finally {
                try { if (started) hw.stopInventory(); }
                catch (RuntimeException ignored) { }
                finally {
                    try { hw.setPower(normal); }
                    catch (RuntimeException ignored) { }
                    finally { sc.release(ScanController.Mode.IDENTIFYING); }
                }
            }
            final String f = fail;
            final List<ReadAggregator.Tag> tags = readAgg.byStrength();
            onUi(() -> readDone(seq, tags, f));
        });
    }

    private void stopRead() { reading = false; }

    private void readDone(int seq, List<ReadAggregator.Tag> tags, String fail) {
        if (seq != readSeq) return;
        reading = false;
        paintFoot();
        if (fail != null) { beep(false); banner.show(Ui.TONE_WARN, fail); return; }
        NearestTag p = NearestTag.pick(tags, app.profile.minRssiGapDb);
        if (p.result == NearestTag.Result.NONE) {
            beep(false);
            banner.show(Ui.TONE_WARN, "Tidak ada tag roll terbaca. Dekatkan alat ke tag roll, lalu " + (app.profile.triggerHold ? "tahan" : "tekan") + " picu lagi.");
        } else if (p.result == NearestTag.Result.AMBIGUOUS) {
            sound(SOUND_WARN);
            banner.show(Ui.TONE_WARN, "Terbaca " + p.count + " roll dengan sinyal mirip. Dekatkan alat ke SATU roll saja (jauhkan roll lain), lalu ulangi.");
        } else {
            beep(true);
            lookupCode(p.epc);
        }
    }

    @Override
    protected void onPause() {
        // Layar tertutup / alat tidur: hentikan baca (utas radio memulihkan daya normal), hasil yang telat diabaikan.
        if (reading) { readSeq++; reading = false; paintFoot(); }
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        reading = false;
        readSeq++;
        super.onDestroy();
    }
}
