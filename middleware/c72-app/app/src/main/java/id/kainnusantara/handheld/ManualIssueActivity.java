package id.kainnusantara.handheld;

import android.graphics.Color;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import id.kainnusantara.handheld.core.ApiClient;
import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.ManualIssue;
import id.kainnusantara.handheld.core.RangeMode;
import id.kainnusantara.handheld.core.ReadAggregator;
import id.kainnusantara.handheld.core.ReprintKeys;
import id.kainnusantara.handheld.core.ScanController;

/**
 * Barang Keluar dari C5 (C5-BKL, pemilik 22 Des 2026; APK 0.5.2-lab; kontrak {@code /api/handheld/manual-issues}). Tiga
 * langkah di satu layar:
 * <ol>
 *   <li><b>Isian</b> — PT (opsi ERP), gudang (gudang alat ∩ lokasi kerja yang boleh dipakai PT), tujuan (pengaturan ERP;
 *       keterangan wajib bila tujuan memintanya), penerima opsional.</li>
 *   <li><b>Pindai &amp; tinjau</b> — tahan picu di dekat tumpukan roll yang keluar (daya preset <b>Dekat</b> baris
 *       {@link ManualIssue#RANGE_KIND}; daya selalu kembali normal), lepas → ERP memeriksa SEMUA tag terkumpul (pratinjau,
 *       hanya membaca). Daftar per artikel: jumlah roll + total; tiap roll bisa dihapus (dan dikembalikan); roll ditolak tampil
 *       terpisah dengan alasannya dan tidak pernah ikut. Pindai lagi menambah roll.</li>
 *   <li><b>Keluarkan</b> — dialog konfirmasi (N roll, total, tujuan) → kirim dengan {@code Idempotency-Key} (kunci tetap
 *       selama percobaan terakhir badan yang sama berakhir sementara, {@link ReprintKeys}) → layar hasil: nomor BKL + status
 *       (diposting, atau DRAF bila kontrol dua orang — diposting orang lain di ERP).</li>
 * </ol>
 * Roll SELALU keluar utuh; tidak ada cetak. Hanya online. Logika (kelompok, hapus, total, validasi, badan, galat) di
 * {@link ManualIssue} — di sini hanya penyambung layar &amp; radio.
 */
public final class ManualIssueActivity extends BaseActivity {
    private static final int STEP_SETUP = 0, STEP_SCAN = 1, STEP_DONE = 2;
    /** Batas aman satu kali pindai (picu macet / mode tekan-tekan tanpa tekan kedua). */
    static final long READ_MAX_MS = 60_000;
    /** Baris roll yang digambar per kelompok saat dibuka; daftar tolak dibatasi juga. */
    static final int MAX_ROWS = 300;

    private Ui.Bar bar;
    private Ui.Banner banner;
    private LinearLayout setupBox, scanBox, doneBox, foot;
    private Ui.Action mainBtn, scanBtn, checkBtn;
    private TextView footNote;
    private int step = STEP_SETUP;

    private ManualIssue.Options options;
    private final ManualIssue.Draft draft = new ManualIssue.Draft();
    private ManualIssue.Result result;
    private boolean loadingOptions, checking, sending;
    private int checkSeq;
    /** Kunci idempotensi per sidik badan: dipakai lagi selama percobaan terakhir badan itu sementara. */
    private final ReprintKeys keys = new ReprintKeys();
    /** Sidik kiriman yang berakhir sementara: daftar dikunci sampai terkirim (supaya kiriman ulang = badan sama, tidak dobel). */
    private String pendingFp;
    private final Set<String> openGroups = new HashSet<>();
    private boolean groupsTouched;

    /** UI: satu jendela baca berjalan (dari mulai sampai hasilnya diterima layar). */
    private boolean reading;
    /** Diminta berhenti (lepas picu / tombol Berhenti / layar tertutup) — dibaca utas radio. */
    private volatile boolean stopAsked, destroyed;
    /** Naik setiap pindaian dibuang (ganti PT/gudang, dokumen baru): hasil jendela baca lama tidak dipakai. */
    private int scanGen;
    /** Bacaan jendela yang sedang berjalan (angka langsung di layar). */
    private volatile ReadAggregator windowAgg;
    private TextView liveCount;
    private final Runnable liveTick = new Runnable() {
        public void run() {
            ReadAggregator a = windowAgg;
            if (!reading || liveCount == null || a == null) return;
            liveCount.setText(stopAsked ? "Berhenti…" : "Terbaca " + a.unique() + " tag…");
            app.main.postDelayed(this, 250);
        }
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout root = Ui.screen(this);
        bar = Ui.subHead(this, root, "Barang Keluar", "Roll utuh · tanpa cetak", v -> onBackPressed());
        LinearLayout body = Ui.scrollBody(root);
        banner = Ui.banner(body);
        banner.view.setOnClickListener(v -> Ui.alert(this, "Kabar", banner.text.getText().toString()));
        setupBox = Ui.col(this);
        body.addView(setupBox, Ui.fill());
        scanBox = Ui.col(this);
        body.addView(scanBox, Ui.fill());
        doneBox = Ui.col(this);
        body.addView(doneBox, Ui.fill());

        foot = Ui.footer(root);
        foot.setOrientation(LinearLayout.VERTICAL);
        footNote = Ui.plain(this, "", 12, Ui.MUTED, 600);
        footNote.setPadding(Ui.dp(this, 2), 0, Ui.dp(this, 2), Ui.dp(this, 6));
        footNote.setVisibility(View.GONE);
        foot.addView(footNote, Ui.fill());
        LinearLayout row = Ui.row(this);
        foot.addView(row, Ui.fill());
        scanBtn = Ui.action(row, R.drawable.ic_radio, "Pindai roll", v -> { if (reading) stopRead(); else startRead(); });
        scanBtn.view.setLayoutParams(new LinearLayout.LayoutParams(0, Ui.dp(this, 52), 1f));
        checkBtn = Ui.action(row, R.drawable.ic_refresh, "Periksa ulang", v -> check());
        LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(0, Ui.dp(this, 52), 1f);
        cp.setMargins(Ui.dp(this, 8), 0, 0, 0);
        checkBtn.view.setLayoutParams(cp);
        mainBtn = Ui.action(foot, R.drawable.ic_send, "Lanjut", v -> onMain());
        mainBtn.view.setMinimumHeight(Ui.dp(this, 56));
        ((LinearLayout.LayoutParams) mainBtn.view.getLayoutParams()).setMargins(0, Ui.dp(this, 8), 0, 0);

        loadOptions();
        render();
    }

    // ── langkah 1: isian ────────────────────────────────────────────────────
    private void loadOptions() {
        if (loadingOptions) return;
        loadingOptions = true;
        banner.show(Ui.TONE_MUTED, "Memuat pilihan PT, gudang, dan tujuan…");
        render();
        bg(() -> app.api.manualIssueOptions(), res -> {
            loadingOptions = false;
            options = ManualIssue.Options.parse(res);
            draft.autoPick(options);
            String block = options.blockText();
            if (!block.isEmpty()) banner.show(Ui.TONE_WARN, block);
            else banner.hide();
            render();
        }, e -> {
            loadingOptions = false;
            beep(false);
            banner.show(Ui.TONE_BAD, netText(e, "Barang Keluar"));
            render();
        });
    }

    private static String netText(Exception e, String what) {
        if (e instanceof ApiClient.ApiException && "NETWORK".equals(((ApiClient.ApiException) e).code))
            return what + " perlu sinyal ke ERP. Periksa Wi-Fi lalu coba lagi.";
        return friendly(e);
    }

    private void renderSetup() {
        setupBox.removeAllViews();
        if (options == null) {
            if (!loadingOptions) {
                LinearLayout c = Ui.card(this);
                Ui.body(c, "Pilihan belum termuat.");
                setupBox.addView(c);
            }
            return;
        }
        if (!options.blockText().isEmpty()) {
            LinearLayout c = Ui.card(this);
            c.addView(head(R.drawable.ic_alert, Ui.WARN, Ui.WARN_SOFT, "Belum bisa dipakai", options.blockText()));
            setupBox.addView(c);
            return;
        }
        // PT
        LinearLayout pt = Ui.card(this);
        pt.addView(Ui.plain(this, "PT", 15, Ui.INK, 800));
        LinearLayout chips = Ui.chipRow(pt);
        for (ManualIssue.Entity e : options.entities) {
            Button ch = Ui.chip(chips, e.name, v -> {
                if (!e.id.equals(draft.entityId)) { draft.chooseEntity(options, e.id); scanGen++; openGroups.clear(); groupsTouched = false; }
                render();
            });
            Ui.chipOn(ch, e.id.equals(draft.entityId));
        }
        ManualIssue.Entity ent = options.entity(draft.entityId);
        if (ent != null && ent.duaOrang) {
            TextView n = Ui.plain(this, "Kontrol dua orang aktif di PT ini — hasilnya DRAF, orang lain yang memposting di ERP.", 12, Ui.WARN, 700);
            n.setPadding(0, Ui.dp(this, 6), 0, 0);
            pt.addView(n);
        }
        setupBox.addView(pt);
        if (ent == null) return;
        // Gudang
        LinearLayout wc = Ui.card(this);
        wc.addView(Ui.plain(this, "Gudang", 15, Ui.INK, 800));
        List<ManualIssue.Warehouse> ws = options.warehousesFor(ent);
        if (ws.isEmpty()) {
            TextView t = Ui.plain(this, "PT ini tidak punya gudang yang bisa dipakai dari alat ini dan lokasi kerja Anda.", 13, Ui.BAD, 600);
            t.setPadding(0, Ui.dp(this, 4), 0, 0);
            wc.addView(t);
        } else {
            LinearLayout wchips = Ui.chipRow(wc);
            for (ManualIssue.Warehouse w : ws) {
                Button ch = Ui.chip(wchips, w.label(), v -> {
                    if (!w.id.equals(draft.warehouseId)) { draft.chooseWarehouse(w.id); scanGen++; openGroups.clear(); groupsTouched = false; }
                    render();
                });
                Ui.chipOn(ch, w.id.equals(draft.warehouseId));
            }
        }
        setupBox.addView(wc);
        // Tujuan
        LinearLayout tc = Ui.card(this);
        tc.setPadding(0, Ui.dp(this, 12), 0, Ui.dp(this, 6));
        TextView th = Ui.plain(this, "Tujuan barang keluar", 15, Ui.INK, 800);
        th.setPadding(Ui.dp(this, 14), 0, Ui.dp(this, 14), Ui.dp(this, 4));
        tc.addView(th);
        if (!ent.tujuanError.isEmpty()) {
            TextView t = Ui.plain(this, "Daftar tujuan PT ini tidak terbaca: " + ent.tujuanError, 13, Ui.BAD, 600);
            t.setPadding(Ui.dp(this, 14), 0, Ui.dp(this, 14), Ui.dp(this, 6));
            tc.addView(t);
        } else if (ent.tujuan.isEmpty()) {
            TextView t = Ui.plain(this, "Belum ada daftar tujuan — minta admin mengisi pengaturannya di ERP.", 13, Ui.BAD, 600);
            t.setPadding(Ui.dp(this, 14), 0, Ui.dp(this, 14), Ui.dp(this, 6));
            tc.addView(t);
        }
        for (ManualIssue.Tujuan t : ent.tujuan) tc.addView(tujuanRow(t, t.kode.equals(draft.tujuanKode)));
        setupBox.addView(tc);
        // Keterangan & penerima
        ManualIssue.Tujuan tj = draft.tujuan(options);
        boolean wajib = tj != null && tj.keteranganWajib;
        LinearLayout nc = Ui.card(this);
        Ui.label(nc, wajib ? "Keterangan (wajib untuk tujuan ini)" : "Keterangan (boleh kosong)");
        EditText note = Ui.field(nc, wajib ? "Tulis keterangan" : "Mis. alasan atau nomor nota", draft.note,
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        note.addTextChangedListener(watch(s -> { draft.note = s; paintFoot(); }));
        Ui.label(nc, "Penerima (boleh kosong)");
        EditText rcp = Ui.field(nc, "Mis. nama toko atau orang", draft.recipient, InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        rcp.addTextChangedListener(watch(s -> draft.recipient = s));
        setupBox.addView(nc);
    }

    private View tujuanRow(ManualIssue.Tujuan t, boolean on) {
        LinearLayout r = Ui.row(this);
        r.setPadding(Ui.dp(this, 14), Ui.dp(this, 8), Ui.dp(this, 14), Ui.dp(this, 8));
        r.setMinimumHeight(Ui.dp(this, 52));
        View dot = new View(this);
        dot.setBackground(on ? Ui.round(this, Ui.BRAND, 999, Ui.BRAND, 0) : Ui.round(this, Color.WHITE, 999, Ui.LINE2, 2));
        r.addView(dot, Ui.lp(Ui.dp(this, 20), Ui.dp(this, 20)));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        tx.addView(Ui.plain(this, t.label, 15, on ? Ui.BRAND : Ui.INK, on ? 800 : 700));
        if (t.keteranganWajib) tx.addView(Ui.plain(this, "Wajib diberi keterangan", 12, Ui.MUTED, 500));
        r.addView(tx, Ui.weight(1f));
        if (on) r.setBackgroundColor(Ui.BRAND_SOFT);
        r.setClickable(true);
        r.setFocusable(true);
        r.setContentDescription(t.label + (on ? ", dipilih" : ""));
        r.setOnClickListener(v -> { draft.tujuanKode = t.kode; render(); });
        return r;
    }

    private interface OnText { void on(String s); }

    private static TextWatcher watch(OnText f) {
        return new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            public void onTextChanged(CharSequence s, int a, int b, int c) { }
            public void afterTextChanged(Editable s) { f.on(s.toString()); }
        };
    }

    private LinearLayout head(int icon, int fg, int bg, String title, String sub) {
        LinearLayout h = Ui.row(this);
        h.setGravity(Gravity.TOP);
        h.addView(Ui.iconTile(this, icon, fg, bg, 40, 20, 12));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        tx.addView(Ui.plain(this, title, 16, Ui.INK, 800));
        if (sub != null && !sub.isEmpty()) {
            TextView s = Ui.plain(this, sub, 13, Ui.MUTED, 500);
            s.setMaxLines(6);
            tx.addView(s);
        }
        h.addView(tx, Ui.weight(1f));
        return h;
    }

    // ── langkah 2: pindai & tinjau ──────────────────────────────────────────
    private void renderScan() {
        scanBox.removeAllViews();
        if (options == null) return;
        ManualIssue.Entity e = options.entity(draft.entityId);
        ManualIssue.Warehouse w = options.warehouse(draft.warehouseId);
        ManualIssue.Tujuan t = draft.tujuan(options);
        // ringkasan isian
        LinearLayout sc = Ui.card(this);
        LinearLayout r = Ui.row(this);
        LinearLayout tx = Ui.col(this);
        tx.addView(Ui.plain(this, (w == null ? "" : w.shortName()) + (e == null ? "" : " · " + e.name), 14, Ui.INK, 800));
        String tj = "Tujuan: " + (t == null ? "–" : t.label) + (draft.recipient.trim().isEmpty() ? "" : " · " + draft.recipient.trim());
        TextView ts = Ui.plain(this, tj, 13, Ui.MUTED, 500);
        ts.setMaxLines(2);
        tx.addView(ts);
        r.addView(tx, Ui.weight(1f));
        if (!locked()) {
            TextView edit = Ui.plain(this, "Ubah", 14, Ui.BRAND, 800);
            edit.setGravity(Gravity.CENTER);
            edit.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 4), 0);
            edit.setContentDescription("Ubah PT, gudang, atau tujuan");
            edit.setOnClickListener(v -> { if (!reading && !sending) { step = STEP_SETUP; render(); } });
            r.addView(edit, Ui.lp(-2, Ui.dp(this, 44)));
        }
        sc.addView(r, Ui.fill());
        scanBox.addView(sc);

        // angka besar
        LinearLayout big = Ui.card(this);
        int n = draft.count();
        TextView num = Ui.plain(this, n + " roll", 34, n > 0 ? Ui.INK : Ui.FAINT, 800);
        big.addView(num);
        String tot = draft.totalsText();
        big.addView(Ui.plain(this, n > 0 ? "siap keluar · " + (tot.isEmpty() ? "–" : tot) : "belum ada roll di daftar", 14, Ui.MUTED, 600));
        RangeMode rm = app.profile.range(ManualIssue.RANGE_KIND);
        TextView rt = Ui.plain(this, rm.text(RangeMode.Preset.NEAR) + " — hanya roll dekat alat yang terbaca", 12, Ui.MUTED, 500);
        rt.setPadding(0, Ui.dp(this, 6), 0, 0);
        big.addView(rt);
        liveCount = Ui.plain(this, "", 13, Ui.BRAND, 800);
        liveCount.setPadding(0, Ui.dp(this, 4), 0, 0);
        liveCount.setVisibility(reading ? View.VISIBLE : View.GONE);
        if (reading) liveCount.setText("Membaca tag…");
        big.addView(liveCount);
        if (draft.ignored() > 0) {
            TextView ig = Ui.plain(this, draft.ignored() + " tag lain (bukan label roll KN) diabaikan.", 12, Ui.MUTED, 500);
            ig.setPadding(0, Ui.dp(this, 4), 0, 0);
            big.addView(ig);
        }
        scanBox.addView(big);

        if (draft.epcCount() == 0 && !reading) {
            LinearLayout c = Ui.card(this);
            c.addView(head(R.drawable.ic_radio, Ui.BRAND, Ui.BRAND_SOFT, "Pindai tumpukan roll",
                    "Pisahkan dulu roll yang keluar dari roll lain. " + (app.profile.triggerHold
                            ? "Tahan tombol picu sambil mengarahkan alat ke tumpukan, lalu lepas."
                            : "Tekan tombol picu sambil mengarahkan alat ke tumpukan, tekan lagi untuk berhenti.")
                            + " Bisa diulang untuk menambah roll."));
            scanBox.addView(c);
        }

        // daftar per artikel
        List<ManualIssue.Group> gs = draft.groups();
        if (!groupsTouched) { openGroups.clear(); if (n <= 20) for (ManualIssue.Group g : gs) openGroups.add(key(g)); }
        if (!gs.isEmpty()) Ui.section(scanBox, "Akan keluar");
        for (ManualIssue.Group g : gs) scanBox.addView(groupCard(g));

        List<ManualIssue.Roll> rej = draft.rejected();
        if (!rej.isEmpty()) {
            Ui.section(scanBox, "Tidak ikut keluar (" + rej.size() + ")");
            LinearLayout c = Ui.card(this);
            c.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 4));
            for (int i = 0; i < rej.size() && i < MAX_ROWS; i++) {
                ManualIssue.Roll x = rej.get(i);
                if (i > 0) c.addView(line());
                c.addView(rollRow(x, x.reason.isEmpty() ? "Ditolak ERP." : x.reason, Ui.BAD, 0, null, null));
            }
            if (rej.size() > MAX_ROWS) c.addView(caption((rej.size() - MAX_ROWS) + " lainnya tidak ditampilkan."));
            scanBox.addView(c);
        }

        List<ManualIssue.Roll> rem = draft.removedRolls();
        if (!rem.isEmpty()) {
            Ui.section(scanBox, "Dihapus dari daftar (" + rem.size() + ")");
            LinearLayout c = Ui.card(this);
            c.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 4));
            for (int i = 0; i < rem.size() && i < MAX_ROWS; i++) {
                ManualIssue.Roll x = rem.get(i);
                if (i > 0) c.addView(line());
                c.addView(rollRow(x, join(x.productName, x.qtyText()), Ui.MUTED, R.drawable.ic_plus, "Kembalikan " + x.title() + " ke daftar",
                        locked() ? null : v -> { draft.restore(x.rollId); render(); }));
            }
            scanBox.addView(c);
        }
    }

    private static String key(ManualIssue.Group g) { return g.productId + "|" + g.productName; }

    private View groupCard(ManualIssue.Group g) {
        LinearLayout c = Ui.card(this);
        c.setPadding(0, 0, 0, 0);
        boolean open = openGroups.contains(key(g));
        LinearLayout h = Ui.row(this);
        h.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 10));
        h.setMinimumHeight(Ui.dp(this, 56));
        h.addView(Ui.iconTile(this, R.drawable.ic_package, Ui.BRAND, Ui.BRAND_SOFT, 36, 18, 10));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 10), 0, Ui.dp(this, 6), 0);
        TextView name = Ui.plain(this, g.title(), 15, Ui.INK, 800);
        name.setMaxLines(2);
        tx.addView(name);
        tx.addView(Ui.plain(this, join(g.sku, g.summary()), 13, Ui.MUTED, 600));
        h.addView(tx, Ui.weight(1f));
        h.addView(Ui.icon(this, open ? R.drawable.ic_chevron_down : R.drawable.ic_chevron, Ui.FAINT, 20));
        h.setClickable(true);
        h.setContentDescription(g.title() + ", " + g.summary() + (open ? ", ketuk untuk tutup" : ", ketuk untuk lihat roll"));
        h.setOnClickListener(v -> {
            groupsTouched = true;
            if (!openGroups.remove(key(g))) openGroups.add(key(g));
            render();
        });
        c.addView(h, Ui.fill());
        if (open) {
            for (int i = 0; i < g.rolls.size() && i < MAX_ROWS; i++) {
                ManualIssue.Roll x = g.rolls.get(i);
                c.addView(line());
                c.addView(rollRow(x, join(x.detailText(), x.qtyText()), Ui.MUTED, R.drawable.ic_x_circle, "Hapus " + x.title() + " dari daftar",
                        locked() ? null : v -> { draft.remove(x.rollId); render(); }));
            }
            if (g.rolls.size() > MAX_ROWS) c.addView(caption((g.rolls.size() - MAX_ROWS) + " roll lainnya tidak ditampilkan."));
        }
        return c;
    }

    /** Baris roll: nomor + keterangan; ikon aksi di kanan (hapus / kembalikan) bila {@code onAct} tidak null. */
    private View rollRow(ManualIssue.Roll x, String sub, int subColor, int actIcon, String actDesc, View.OnClickListener onAct) {
        LinearLayout r = Ui.row(this);
        r.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), Ui.dp(this, 4), Ui.dp(this, 6));
        r.setMinimumHeight(Ui.dp(this, 52));
        LinearLayout tx = Ui.col(this);
        TextView t = Ui.plain(this, x.title(), 14, Ui.INK, 800);
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        tx.addView(t);
        if (sub != null && !sub.isEmpty()) {
            TextView s = Ui.plain(this, sub, 12, subColor, 600);
            s.setMaxLines(4);
            tx.addView(s);
        }
        r.addView(tx, Ui.weight(1f));
        if (onAct != null && actIcon != 0) {
            android.widget.FrameLayout f = new android.widget.FrameLayout(this);
            f.addView(Ui.icon(this, actIcon, actIcon == R.drawable.ic_plus ? Ui.BRAND : Ui.BAD, 22),
                    new android.widget.FrameLayout.LayoutParams(Ui.dp(this, 22), Ui.dp(this, 22), Gravity.CENTER));
            f.setContentDescription(actDesc);
            f.setClickable(true);
            f.setOnClickListener(onAct);
            r.addView(f, Ui.lp(Ui.dp(this, 48), Ui.dp(this, 48)));
        }
        return r;
    }

    private View line() {
        View v = new View(this);
        v.setBackgroundColor(Ui.LINE);
        v.setLayoutParams(Ui.margins(this, Ui.lp(-1, Math.max(1, Ui.dp(this, 1))), 14, 0, 14, 0));
        return v;
    }

    private TextView caption(String s) {
        TextView t = Ui.plain(this, s, 12, Ui.MUTED, 600);
        t.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), Ui.dp(this, 14), Ui.dp(this, 6));
        return t;
    }

    private static String join(String... parts) {
        StringBuilder b = new StringBuilder();
        for (String p : parts) {
            if (p == null || p.trim().isEmpty()) continue;
            b.append(b.length() > 0 ? " · " : "").append(p.trim());
        }
        return b.toString();
    }

    /** Kiriman terakhir berakhir sementara → daftar dikunci (kiriman ulang = badan sama, tidak tercatat dua kali). */
    private boolean locked() { return pendingFp != null; }

    // ── pratinjau ───────────────────────────────────────────────────────────
    /** Kirim SEMUA EPC terkumpul ke ERP (server tidak menyimpan apa pun). */
    private void check() {
        if (options == null || reading || sending || locked()) return;
        if (draft.epcCount() == 0) { banner.show(Ui.TONE_INFO, "Belum ada tag terbaca — " + triggerHint()); return; }
        final int seq = ++checkSeq;
        final List<String> sent = draft.epcs();
        final String eid = draft.entityId, wid = draft.warehouseId;
        checking = true;
        banner.show(Ui.TONE_MUTED, "Memeriksa " + sent.size() + " tag ke ERP…");
        paintFoot();
        bg(() -> app.api.manualIssuePreview(eid, wid, sent), res -> {
            if (seq != checkSeq) return;
            checking = false;
            if (!eid.equals(draft.entityId) || !wid.equals(draft.warehouseId)) { render(); return; }
            ManualIssue.Preview p = ManualIssue.Preview.parse(res);
            draft.applyPreview(p, sent);
            int ok = draft.count(), bad = draft.rejected().size();
            if (ok > 0) sound(bad > 0 ? SOUND_WARN : SOUND_OK); else beep(false);
            if (ok == 0 && bad == 0) banner.show(Ui.TONE_WARN, "Tidak ada roll yang dikenali ERP dari tag terbaca.");
            else if (bad > 0) banner.show(Ui.TONE_WARN, ok + " roll siap keluar · " + bad + " tidak ikut (lihat alasannya di bawah).");
            else banner.show(Ui.TONE_OK, ok + " roll siap keluar. Pindai lagi untuk menambah, atau tekan Keluarkan.");
            render();
        }, e -> {
            if (seq != checkSeq) return;
            checking = false;
            beep(false);
            banner.show(Ui.TONE_BAD, "Pemeriksaan gagal: " + netText(e, "Pemeriksaan roll") + " Tekan Periksa ulang.");
            render();
        });
    }

    // ── langkah 3: Keluarkan ────────────────────────────────────────────────
    private void onMain() {
        if (step == STEP_SETUP) {
            if (options == null) { loadOptions(); return; }
            String err = draft.setupError(options);
            if (!err.isEmpty()) { beep(false); banner.show(Ui.TONE_WARN, err); return; }
            step = STEP_SCAN;
            banner.show(Ui.TONE_INFO, triggerHint());
            render();
            return;
        }
        if (step == STEP_DONE) { finish(); return; }
        confirmSubmit();
    }

    private void confirmSubmit() {
        if (options == null || reading || sending || checking) return;
        String err = draft.submitError(options);
        if (!err.isEmpty()) {
            beep(false);
            banner.show(Ui.TONE_WARN, err);
            if (!draft.setupError(options).isEmpty()) { step = STEP_SETUP; render(); }
            return;
        }
        if (app.simulation()) {
            beep(false);
            banner.show(Ui.TONE_WARN, "Mode simulasi aktif — bacaan bukan dari radio, jadi barang keluar tidak dikirim ke ERP.");
            return;
        }
        Ui.confirm(this, "Keluarkan " + draft.count() + " roll?", draft.confirmText(options), "Keluarkan", this::submit);
    }

    private void submit() {
        if (sending || options == null) return;
        final String op = app.opSessionId(), uid = app.userId();
        final String fp = draft.fingerprint(op, uid);
        final String key = keys.keyFor(fp, () -> "bkl-" + id.kainnusantara.handheld.core.Json.uuid());
        final JSONObject body = draft.body(key, op, uid);
        sending = true;
        banner.show(Ui.TONE_MUTED, "Mengirim ke ERP…");
        render();
        bg(() -> app.api.manualIssueSubmit(body, key), res -> {
            sending = false;
            keys.succeeded(fp);
            pendingFp = null;
            ManualIssue.Result r;
            try { r = ManualIssue.Result.parse(res); }
            catch (IllegalArgumentException ex) {
                banner.show(Ui.TONE_WARN, "ERP menerima kiriman, tetapi jawabannya tidak lengkap — periksa di ERP (Operasi Gudang › Stok, Transfer & Opname › Barang Keluar Manual).");
                render();
                return;
            }
            result = r;
            sound(r.posted ? SOUND_DONE : SOUND_WARN);
            banner.hide();
            step = STEP_DONE;
            app.store.audit("Barang Keluar " + r.number + " (" + r.totalRolls + " roll, " + (r.posted ? "diposting" : "draf") + ")");
            render();
        }, e -> {
            sending = false;
            beep(false);
            if (!(e instanceof ApiClient.ApiException)) {
                // galat di alat (bukan jawaban ERP): kunci tetap — kirim ulang memakai kunci yang sama
                pendingFp = fp;
                banner.show(Ui.TONE_BAD, "Belum pasti terkirim: " + friendly(e) + " Tekan Kirim ulang — tidak akan tercatat dua kali.");
                render();
                return;
            }
            ApiClient.ApiException a = (ApiClient.ApiException) e;
            boolean again = keys.failed(fp, a.status, a.code, a.retryable);
            ManualIssue.Outcome o = ManualIssue.classify(a.status, a.code, a.retryable, a.detail);
            pendingFp = again ? fp : null;
            String msg = ManualIssue.submitErrorText(a.status, a.code, a.getMessage(), again ? ManualIssue.Outcome.RETRY : o);
            switch (again ? ManualIssue.Outcome.RETRY : o) {
                case RETRY:
                    banner.show(Ui.TONE_BAD, msg);
                    break;
                case ROLLS_CHANGED: {
                    JSONArray rolls = a.detail == null ? null : a.detail.optJSONArray("rolls");
                    int n = draft.markChanged(rolls);
                    banner.show(Ui.TONE_WARN, n + " roll tidak bisa keluar lagi dan dipindah ke \"Tidak ikut keluar\". Periksa daftar, lalu tekan Keluarkan lagi. " + msg);
                    break;
                }
                case RECHECK:
                    banner.show(Ui.TONE_WARN, msg + " Tekan Periksa ulang lalu tinjau daftarnya.");
                    draft.applyPreview(null, new ArrayList<>());   // pratinjau lama tidak berlaku
                    break;
                case FIX_INPUT:
                    banner.show(Ui.TONE_WARN, msg);
                    step = STEP_SETUP;
                    break;
                default:
                    Ui.alert(this, "Barang keluar ditolak", msg);
                    banner.show(Ui.TONE_BAD, msg);
                    break;
            }
            render();
        });
    }

    // ── langkah hasil ───────────────────────────────────────────────────────
    private void renderDone() {
        doneBox.removeAllViews();
        if (result == null) return;
        ManualIssue.Result r = result;
        LinearLayout c = Ui.card(this);
        c.setGravity(Gravity.CENTER_HORIZONTAL);
        c.setPadding(Ui.dp(this, 16), Ui.dp(this, 20), Ui.dp(this, 16), Ui.dp(this, 18));
        c.addView(Ui.iconTile(this, r.posted ? R.drawable.ic_check_circle : R.drawable.ic_alert, r.posted ? Ui.OK : Ui.WARN,
                r.posted ? Ui.OK_SOFT : Ui.WARN_SOFT, 64, 34, 20));
        TextView h = Ui.plain(this, r.headline(), 16, Ui.MUTED, 800);
        h.setGravity(Gravity.CENTER);
        h.setPadding(0, Ui.dp(this, 12), 0, 0);
        c.addView(h, Ui.fill());
        TextView no = Ui.plain(this, r.number, 30, Ui.INK, 800);
        no.setGravity(Gravity.CENTER);
        c.addView(no, Ui.fill());
        LinearLayout pills = Ui.row(this);
        pills.setGravity(Gravity.CENTER);
        pills.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 6));
        TextView p = Ui.pill(pills, r.statusText(), r.posted ? Ui.OK : Ui.WARN, r.posted ? Ui.OK_SOFT : Ui.WARN_SOFT);
        p.setSingleLine(false);
        p.setGravity(Gravity.CENTER);
        c.addView(pills, Ui.fill());
        TextView m = Ui.plain(this, r.messageText(), 14, Ui.INK, 600);
        m.setGravity(Gravity.CENTER);
        c.addView(m, Ui.fill());
        doneBox.addView(c);

        LinearLayout d = Ui.card(this);
        detail(d, "Jumlah", r.totalRolls + " roll (utuh)");
        detail(d, "Total", r.totalsText().isEmpty() ? "–" : r.totalsText());
        detail(d, "Tujuan", r.tujuanLabel);
        detail(d, "Gudang", r.warehouseName);
        if (r.replay) detail(d, "Catatan", "Kiriman ulang — dokumen yang sama, tidak tercatat dua kali.");
        doneBox.addView(d);
    }

    private void detail(LinearLayout card, String label, String value) {
        LinearLayout r = Ui.row(this);
        r.setGravity(Gravity.TOP);
        r.setPadding(0, Ui.dp(this, 5), 0, Ui.dp(this, 1));
        r.addView(Ui.plain(this, label, 13, Ui.MUTED, 600), Ui.lp(Ui.dp(this, 76), -2));
        r.addView(Ui.plain(this, value == null || value.trim().isEmpty() ? "–" : value.trim(), 14, Ui.INK, 700), Ui.weight(1f));
        card.addView(r, Ui.fill());
    }

    /** "Barang keluar lagi": PT, gudang, tujuan tetap; pindaian, keterangan & penerima dikosongkan. */
    private void again() {
        result = null;
        draft.reset();
        scanGen++;
        openGroups.clear();
        groupsTouched = false;
        step = STEP_SETUP;
        banner.show(Ui.TONE_INFO, "Periksa tujuan & keterangan untuk dokumen berikutnya, lalu Lanjut.");
        render();
    }

    // ── tampilan umum ───────────────────────────────────────────────────────
    private void render() {
        setupBox.setVisibility(step == STEP_SETUP ? View.VISIBLE : View.GONE);
        scanBox.setVisibility(step == STEP_SCAN ? View.VISIBLE : View.GONE);
        doneBox.setVisibility(step == STEP_DONE ? View.VISIBLE : View.GONE);
        if (step == STEP_SETUP) { bar.sub.setText("Langkah 1 · PT, gudang & tujuan"); renderSetup(); }
        else if (step == STEP_SCAN) { bar.sub.setText("Langkah 2 · Pindai & periksa roll"); renderScan(); }
        else { bar.sub.setText("Selesai"); renderDone(); }
        paintFoot();
    }

    private void paintFoot() {
        boolean scan = step == STEP_SCAN;
        scanBtn.view.setVisibility(scan ? View.VISIBLE : View.GONE);
        checkBtn.view.setVisibility(scan && !reading && (draft.needsCheck() || checking) && draft.epcCount() > 0 ? View.VISIBLE : View.GONE);
        ((View) scanBtn.view.getParent()).setVisibility(scan ? View.VISIBLE : View.GONE);
        String note = "";
        if (step == STEP_SETUP) {
            footNote.setVisibility(View.GONE);
            mainBtn.set(R.drawable.ic_arrow_right, options == null ? (loadingOptions ? "Memuat…" : "Coba muat lagi") : "Lanjut — pindai roll")
                    .tone(Ui.BRAND, Color.WHITE, 0).enabled(!loadingOptions && (options == null || options.blockText().isEmpty()));
            if (options != null && options.blockText().isEmpty()) {
                String err = draft.setupError(options);
                mainBtn.enabled(err.isEmpty());
                note = err;
            }
        } else if (step == STEP_SCAN) {
            if (reading) scanBtn.set(R.drawable.ic_stop, stopAsked ? "Berhenti…" : "Berhenti").tone(Ui.BAD, Color.WHITE, 0);
            else scanBtn.set(R.drawable.ic_radio, draft.epcCount() > 0 ? "Pindai lagi" : "Pindai roll").tone(Color.WHITE, Ui.INK, Ui.LINE2);
            scanBtn.enabled(!sending && !checking && !locked());
            checkBtn.set(R.drawable.ic_refresh, checking ? "Memeriksa…" : "Periksa ulang")
                    .tone(Color.WHITE, Ui.BRAND, Ui.LINE2).enabled(!checking && !sending);
            int n = draft.count();
            String err = options == null ? "" : draft.submitError(options);
            boolean ok = err.isEmpty() && !reading && !checking && !sending;
            mainBtn.set(sending ? R.drawable.ic_refresh : R.drawable.ic_send,
                    sending ? "Mengirim…" : locked() ? "Kirim ulang " + n + " roll" : "Keluarkan " + n + " roll")
                    .tone(Ui.OK, Color.WHITE, 0).enabled(ok);
            if (locked()) note = "Kiriman tadi belum pasti sampai ke ERP — daftar dikunci. Tekan Kirim ulang (tidak akan tercatat dua kali).";
            else if (!reading && !checking && !sending && draft.epcCount() > 0) note = err;
        } else {
            footNote.setVisibility(View.GONE);
            mainBtn.set(R.drawable.ic_home, "Selesai").tone(Ui.BRAND, Color.WHITE, 0).enabled(true);
        }
        if (step == STEP_DONE) {
            scanBtn.view.setVisibility(View.VISIBLE);
            ((View) scanBtn.view.getParent()).setVisibility(View.VISIBLE);
            scanBtn.set(R.drawable.ic_send, "Barang keluar lagi").tone(Color.WHITE, Ui.INK, Ui.LINE2).enabled(true);
            checkBtn.view.setVisibility(View.GONE);
        }
        footNote.setText(note);
        footNote.setVisibility(note.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private String triggerHint() {
        return app.profile.triggerHold ? "Tahan tombol picu di dekat tumpukan roll yang keluar, lalu lepas."
                : "Tekan tombol picu di dekat tumpukan roll yang keluar, tekan lagi untuk berhenti.";
    }

    @Override
    public void onBackPressed() {
        if (sending) { toast("Sedang mengirim ke ERP — tunggu sebentar."); return; }
        if (reading) { stopRead(); return; }
        if (step == STEP_SCAN) {
            if (locked()) {
                Ui.confirm(this, "Tinggalkan?", "Kiriman tadi belum pasti sampai ke ERP. Bila keluar sekarang, periksa di ERP "
                        + "(Operasi Gudang › Stok, Transfer & Opname › Barang Keluar Manual) apakah dokumennya sudah dibuat sebelum mengulang.", "Keluar", this::finish);
                return;
            }
            step = STEP_SETUP;
            render();
            return;
        }
        if (step == STEP_SETUP && draft.epcCount() > 0) {
            Ui.confirm(this, "Tinggalkan?", "Hasil pindai " + draft.epcCount() + " tag dibuang.", "Keluar", this::finish);
            return;
        }
        super.onBackPressed();
    }

    // ── radio: kumpulkan tag tumpukan (daya Dekat) ──────────────────────────
    @Override boolean usesTrigger() { return true; }

    @Override
    void onTriggerDown() {
        if (step == STEP_DONE) return;
        if (step != STEP_SCAN) { banner.show(Ui.TONE_INFO, "Pilih PT, gudang, dan tujuan dulu, lalu tekan Lanjut."); return; }
        if (sending || checking) { banner.show(Ui.TONE_INFO, "Tunggu sebentar — ERP sedang memproses."); return; }
        if (locked()) { banner.show(Ui.TONE_WARN, "Kiriman tadi belum pasti sampai — tekan Kirim ulang dulu."); return; }
        if (app.profile.triggerHold) { if (!reading) startRead(); }
        else if (reading) stopRead();
        else startRead();
    }

    @Override void onTriggerUp() { if (app.profile.triggerHold) stopRead(); }

    private void onUi(Runnable r) { runOnUiThread(() -> { if (!isFinishing() && !isDestroyed()) r.run(); }); }

    /**
     * Baca tag dengan daya preset Dekat ({@link ManualIssue#RANGE_KIND}) selama picu ditahan (paling lama
     * {@link #READ_MAX_MS}); radio dipegang eksklusif, daya SELALU kembali ke normal profil, lalu semua tag terkumpul
     * diperiksa ke ERP. Bacaan dari beberapa kali pindai terkumpul (tidak dikosongkan).
     */
    private void startRead() {
        if (step == STEP_DONE) { again(); return; }
        if (reading || sending || checking || locked() || step != STEP_SCAN || options == null) return;
        final C72HardwareAdapter hw = app.hardware;
        final ScanController sc = app.scanner;
        if (hw == null || sc == null) { banner.show(Ui.TONE_WARN, "Radio RFID belum siap — buka Lainnya › Diagnostik."); return; }
        reading = true;
        stopAsked = false;
        final int gen = scanGen;
        final ReadAggregator agg = new ReadAggregator(options.maxEpcs);
        windowAgg = agg;
        banner.show(Ui.TONE_MUTED, "Membaca tag… arahkan alat ke tumpukan roll yang keluar.");
        render();
        app.main.removeCallbacks(liveTick);
        app.main.postDelayed(liveTick, 250);
        final int power = app.profile.range(ManualIssue.RANGE_KIND).dbm(RangeMode.Preset.NEAR);
        final int normal = app.profile.powerDbm;
        final long until = System.currentTimeMillis() + READ_MAX_MS;
        app.radio.execute(() -> {
            if (!hw.ready()) { onUi(() -> readDone(gen, null, "Radio RFID belum siap — buka Lainnya › Diagnostik.")); return; }
            if (!sc.acquire(ScanController.Mode.COLLECTING)) { onUi(() -> readDone(gen, null, "Radio sedang dipakai layar lain. Coba lagi sebentar.")); return; }
            boolean started = false;
            String fail = null;
            try {
                // Daya Dekat WAJIB terpasang — tidak membaca diam-diam dengan daya normal (roll lain di sekitar ikut terbaca).
                if (!hw.setPower(power)) fail = "Radio tidak bisa diatur ke jarak dekat — tidak membaca supaya roll lain tidak ikut. Coba lagi, atau buka Lainnya › Diagnostik.";
                else {
                    started = hw.beginInventory((e, tid, rssi, mono, wall) -> agg.offer(e, tid, rssi, mono, wall));
                    if (!started) fail = "Radio menolak mulai membaca. Coba lagi.";
                }
                while (started && !stopAsked && !destroyed && System.currentTimeMillis() < until) {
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
                    finally { sc.release(ScanController.Mode.COLLECTING); }
                }
            }
            final String f = fail;
            final List<String> raw = new ArrayList<>(agg.epcs());   // salinan di utas radio: pembacaan sudah berhenti
            onUi(() -> readDone(gen, raw, f));
        });
    }

    private void stopRead() { if (reading) { stopAsked = true; paintFoot(); } }

    private void readDone(int gen, List<String> raw, String fail) {
        reading = false;
        windowAgg = null;
        app.main.removeCallbacks(liveTick);
        if (gen != scanGen || step != STEP_SCAN) { render(); return; }   // pindaian sudah dibuang (ganti PT/gudang, dokumen baru)
        int before = draft.epcCount();
        int fresh = raw == null ? 0 : draft.addReads(raw, options == null ? ManualIssue.MAX_EPCS : options.maxEpcs);
        boolean full = options != null && draft.epcCount() >= options.maxEpcs;
        if (fail != null) { beep(false); banner.show(Ui.TONE_WARN, fail); render(); if (fresh > 0) check(); return; }
        if (draft.epcCount() == 0) {
            beep(false);
            banner.show(Ui.TONE_WARN, "Tidak ada tag roll terbaca. Dekatkan alat ke tumpukan, lalu " + (app.profile.triggerHold ? "tahan" : "tekan") + " picu lagi.");
            render();
            return;
        }
        if (fresh == 0 && before > 0 && !draft.needsCheck()) {
            sound(SOUND_WARN);
            banner.show(Ui.TONE_INFO, "Tidak ada tag baru terbaca. Dekatkan alat ke roll yang belum masuk daftar.");
            render();
            return;
        }
        if (full) toast("Batas " + options.maxEpcs + " tag per pemeriksaan tercapai — keluarkan dulu, lalu pindai sisanya.");
        render();
        check();
    }

    @Override
    protected void onPause() {
        // Layar tertutup / alat tidur: hentikan baca (utas radio memulihkan daya normal); bacaan jendela ini tetap dipakai.
        stopAsked = true;
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        stopAsked = true;
        app.main.removeCallbacks(liveTick);
        super.onDestroy();
    }

}
