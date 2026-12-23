package id.kainnusantara.handheld;

import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.DocMatcher;
import id.kainnusantara.handheld.core.Epc;
import id.kainnusantara.handheld.core.ForeignReads;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.LastScan;
import id.kainnusantara.handheld.core.LoadTarget;
import id.kainnusantara.handheld.core.Outbox;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.Parse;
import id.kainnusantara.handheld.core.RangeMode;
import id.kainnusantara.handheld.core.ReadAggregator;
import id.kainnusantara.handheld.core.RejectedInbox;
import id.kainnusantara.handheld.core.RollLine;
import id.kainnusantara.handheld.core.ScanController;
import id.kainnusantara.handheld.core.ScanRange;
import id.kainnusantara.handheld.core.Snapshot;
import id.kainnusantara.handheld.core.SyncEngine;
import id.kainnusantara.handheld.core.TaskKind;

/**
 * Layar pindai PER DOKUMEN: buka dokumen → baca massal (pemicu fisik / tombol) → cincin progres "Tinggal N roll lagi" →
 * kirim SEKALI. Roll BELUM terbaca tampil lebih dulu, tiap baris punya tombol Cari; roll dokumen yang baru terbaca
 * berbunyi + bergetar + kabar hijau. Bacaan = draf tahan-mati; kirim = batch antrean (offline boleh). Potong sampel
 * memakai mode identifikasi (panel potong).
 * <p>Revisi radio 9 Des (spec §14): chip jangkauan Dekat/Normal/Jauh (daya preset dipasang saat layar dibuka & saat
 * diganti, daya normal profil saat keluar); cek muat: roll asing lemah = abu-abu "Roll di sekitar", roll asing merah
 * boleh "Keluarkan" dengan alasan; penghitung sesudah dokumen selesai = hasil pindaian terakhir. Logika di
 * {@link RangeMode}, {@link ForeignReads}, {@link LastScan}; di sini hanya penyambung layar.
 */
public final class ScanActivity extends BaseActivity implements ScanController.Listener {
    private static final int F_MISSING = 0, F_DONE = 1, F_EXTRA = 2, F_CONFLICT = 3;
    private static final int A_NONE = 0, A_START = 1, A_SEND = 2, A_COMPLETE = 3;

    private TaskKind kind;
    private KindLook look;
    private String docId, whName;
    private Snapshot snap;
    private final Set<String> labels = new LinkedHashSet<>();
    /** Nomor roll dokumen yang belum bertag (ditampilkan di baris rollnya) + roll tanpa tag di luar baris dokumen. */
    private final Set<String> untaggedNos = new HashSet<>();
    private final List<JSONObject> looseUntagged = new ArrayList<>();
    private String netKey = "";
    private Ui.Bar bar;
    private TextView netPill, ringCount, ringOf, heroTitle, heroHint, listHead, listEmpty;
    private RingView ring;
    private Ui.Action scanBtn, mainBtn;
    private Ui.Banner banner;
    private final ChipTile[] chips = new ChipTile[4];
    private int filterIdx = F_MISSING, actionMode = A_NONE;
    private final RowsAdapter adapter = new RowsAdapter();
    private DocMatcher.Result last;
    private boolean dirty, scanning, draftRestored;
    private int restoredTags;
    private long lastDraftSave, lastBeep, lastWarn, lastPresence, lastQuietLoad, lastIdent;
    private boolean identBusy;
    /** Muat ulang seketika (sinyal ERP): satu muat berjalan, sinyal susulan digabung; tertunda selama memindai. */
    private boolean snapBusy, snapAgain, livePending, liveLoad;
    private int prevMissing = -1;
    private String othersShown = "";
    /** Identitas tag bukan-dokumen dari ERP (nomor roll, kain, SO pemilik) — U-13. */
    private final java.util.Map<String, JSONObject> idents = new java.util.HashMap<>();
    /** Roll asing yang sudah diperingatkan (bunyi sekali per tag). */
    private final Set<String> warned = new HashSet<>();
    /** Jangkauan layar ini: preset operator + dBm & ambang dari profil SAAT INI (ulasan akhir I1) + daya hasil baca ulang. */
    private ScanRange sr;
    private int powerNow = -1;
    /** Jangkauan = satu baris tipis yang diketuk untuk memilih preset (C5-RADAR: ruang untuk ≥ 5 baris roll). */
    private TextView rangeText;
    private LinearLayout rangeBox;
    /** Cek muat (K-RFID-12): roll asing kuat/lemah + bacaan yang dikeluarkan operator. */
    private final ForeignReads foreign = new ForeignReads(null);
    private ForeignReads.Split split;
    /** Bacaan yang dikirim sebagai muatan = toSend tanpa roll di sekitar & yang dikeluarkan. */
    private List<String> sendEpcs = new ArrayList<>();
    /** Daftar sesi terakhir — dasar penghitung sesudah dokumen selesai (spec §14 butir 5). */
    private Snapshot kept;
    private TextView resetLink;
    private LinearLayout binCard;
    private TextView binText, binSub;
    private EditText lengthField, reasonField;
    private TextView pickedView;
    /** GRG — Kirim makloon: target SPK ± toleransi dari blok {@code makloon} snapshot (null = jenis lain) + kartunya. */
    private LoadTarget target;
    private LoadTargetCard targetCard;
    private final Runnable tick = new Runnable() {
        public void run() {
            refresh();
            long now = System.currentTimeMillis();
            if (app.online && now - lastPresence > 60_000) touchPresence(true);
            // Dokumen menyegar sendiri saat tidak memindai: pindaian alat lain di sesi yang sama, dokumen ditutup di web.
            if (livePending && !scanning) { livePending = false; liveReload(); }
            if (app.online && !scanning && snap != null && now - lastQuietLoad > pollDelay(60_000)) { lastQuietLoad = now; loadSnapshot(false, true); }
            if (!isFinishing()) app.main.postDelayed(this, 500);
        }
    };

    /** Cek muat SO / sampel / kirim makloon (GRG): aturan KETAT pemilik (7 Des 2026) — satu roll asing = hasil tidak bersih. */
    private boolean isLoading() { return kind == TaskKind.OUTBOUND_SO || kind == TaskKind.OUTBOUND_SAMPLE || kind == TaskKind.OUTBOUND_MAKLOON; }

    private static final class ChipTile {
        LinearLayout view;
        TextView count, label;
        int fg;
    }

    /** Baris "bukan dokumen ini" di daftar Roll asing: merah (dihitung), dikeluarkan operator, atau roll di sekitar. */
    private static final class Other {
        static final int STRONG = 0, EXCLUDED = 1, NEARBY = 2;
        final String epc;
        final int type;
        Other(String epc, int type) { this.epc = epc; this.type = type; }
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        kind = TaskKind.of(getIntent().getStringExtra("kind"));
        docId = getIntent().getStringExtra("doc_id");
        if (kind == null || docId == null) { finish(); return; }
        look = KindLook.of(kind);
        sr = new ScanRange(app.profile, kind.code, isLoading());
        foreign.threshold(sr.threshold());
        foreign.evidence(sr.evidence());   // ulasan akhir I3a — ERP lama (tanpa rfid.range): tanpa Keluarkan / di sekitar
        whName = getIntent().getStringExtra("wh_name") == null ? "" : getIntent().getStringExtra("wh_name");
        LinearLayout root = Ui.screen(this);
        bar = Ui.subHead(this, root, look.verb + " " + getIntent().getStringExtra("title"), "Memuat dokumen…");
        bar.view.setPadding(Ui.dp(this, 4), Ui.dp(this, 2), Ui.dp(this, 12), Ui.dp(this, 2));   // C5-RADAR: kepala 52 dp
        netPill = Ui.pill(bar.view, "Online", Ui.OK, Ui.OK_SOFT);
        Ui.action(bar, R.drawable.ic_refresh, "Muat ulang dokumen", false, v -> loadSnapshot(false));

        // C5-RADAR (pemilik 19 Des): kepala ringkas supaya daftar roll memperlihatkan ≥ 5 baris tanpa gulir di C5.
        LinearLayout body = Ui.col(this);
        body.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), Ui.dp(this, 14), Ui.dp(this, 4));
        root.addView(body, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        if (kind == TaskKind.OUTBOUND_MAKLOON) targetCard = new LoadTargetCard(this, body);   // GRG — kartu target di atas penghitung
        buildHero(body);
        buildRange(body);
        if (kind == TaskKind.TRANSFER_IN) buildBinCard(body);
        if (kind.flow == TaskKind.Flow.IDENTIFY) buildCutPanel(body);
        buildChips(body);
        // Ulasan I2: kabar dibatasi 2 baris (1 baris bila ada kartu target/rak) — teks utuh saat diketuk.
        banner = Ui.banner(body);
        banner.text.setTextSize(13);
        banner.text.setMaxLines(targetCard != null || kind == TaskKind.TRANSFER_IN ? 1 : 2);
        banner.text.setEllipsize(TextUtils.TruncateAt.END);
        banner.view.setPadding(Ui.dp(this, 12), Ui.dp(this, 6), Ui.dp(this, 12), Ui.dp(this, 6));
        ((LinearLayout.LayoutParams) banner.view.getLayoutParams()).setMargins(0, Ui.dp(this, 4), 0, 0);
        banner.view.setOnClickListener(v -> showFull("Kabar", banner.text.getText().toString()));

        LinearLayout listCard = Ui.col(this);
        listCard.setBackground(Ui.round(this, Ui.CARD, 14, Ui.LINE, 1));
        LinearLayout.LayoutParams lcp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        lcp.setMargins(0, Ui.dp(this, 4), 0, 0);
        body.addView(listCard, lcp);
        LinearLayout lh = Ui.row(this);
        listHead = Ui.plain(this, "Belum terbaca", 14, Ui.INK, 800);
        listHead.setPadding(Ui.dp(this, 14), Ui.dp(this, 7), Ui.dp(this, 6), Ui.dp(this, 7));
        lh.addView(listHead, Ui.weight(1f));
        resetLink = Ui.plain(this, "Ulangi pindai", 13, Ui.BRAND, 800);
        resetLink.setPadding(Ui.dp(this, 10), Ui.dp(this, 7), Ui.dp(this, 14), Ui.dp(this, 7));
        resetLink.setOnClickListener(v -> resetReads());
        resetLink.setVisibility(View.GONE);
        lh.addView(resetLink);
        listCard.addView(lh, Ui.fill());
        View line = new View(this);
        line.setBackgroundColor(Ui.LINE);
        listCard.addView(line, Ui.lp(-1, Math.max(1, Ui.dp(this, 1))));
        FrameLayout lf = new FrameLayout(this);
        ListView list = new ListView(this);
        list.setAdapter(adapter);
        list.setDivider(new android.graphics.drawable.ColorDrawable(Ui.LINE));
        list.setDividerHeight(Math.max(1, Ui.dp(this, 1)));
        list.setOnItemLongClickListener((a, v, i, id) -> { locate(adapter.items.get(i)); return true; });
        list.setOnItemClickListener((a, v, i, id) -> { if (i >= 0 && i < adapter.items.size()) openInfo(adapter.items.get(i)); });   // ADAPTASI P3
        lf.addView(list, new FrameLayout.LayoutParams(-1, -1));
        listEmpty = Ui.plain(this, "", 14, Ui.MUTED, 600);
        listEmpty.setGravity(Gravity.CENTER);
        listEmpty.setPadding(Ui.dp(this, 16), Ui.dp(this, 16), Ui.dp(this, 16), Ui.dp(this, 16));
        lf.addView(listEmpty, new FrameLayout.LayoutParams(-1, -2, Gravity.CENTER));
        list.setEmptyView(listEmpty);
        listCard.addView(lf, new LinearLayout.LayoutParams(-1, 0, 1f));

        if (kind.flow != TaskKind.Flow.IDENTIFY) {
            LinearLayout foot = Ui.footer(root);
            foot.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), Ui.dp(this, 14), Ui.dp(this, 6));
            View bc = Ui.squareIcon(foot, R.drawable.ic_barcode, "Pindai barcode label roll", v -> scanLabel());
            bc.setLayoutParams(Ui.lp(Ui.dp(this, 48), Ui.dp(this, 48)));
            View gap = new View(this);
            foot.addView(gap, Ui.lp(Ui.dp(this, 8), 1));
            mainBtn = Ui.action(foot, R.drawable.ic_send, "Kirim", v -> onMain());
            mainBtn.view.setMinimumHeight(Ui.dp(this, 48));
            mainBtn.view.setLayoutParams(new LinearLayout.LayoutParams(0, Ui.dp(this, 48), 1f));
        }
        selectFilter(F_MISSING);
        loadCached();
        restoreDraft();
        loadSnapshot(false);
    }

    /**
     * Penghitung ringkas satu baris (C5-RADAR): cincin kecil + judul + petunjuk 1 baris; tinggi 56 dp. Baris petunjuk
     * juga membawa status antrean kirim (dulu garis terpisah di bawah daftar — ulasan I2). Diketuk = teks utuh.
     */
    private void buildHero(LinearLayout body) {
        LinearLayout hero = Ui.row(this);
        hero.setBackground(Ui.round(this, Ui.CARD, 14, Ui.LINE, 1));
        hero.setPadding(Ui.dp(this, 12), Ui.dp(this, 6), Ui.dp(this, 12), Ui.dp(this, 6));
        FrameLayout rf = new FrameLayout(this);
        ring = new RingView(this, 4);
        rf.addView(ring, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout mid = Ui.col(this);
        mid.setGravity(Gravity.CENTER);
        ringCount = Ui.plain(this, "0", 14, Ui.INK, 800);
        ringCount.setGravity(Gravity.CENTER);
        ringOf = Ui.plain(this, "dari 0", 8, Ui.MUTED, 700);
        ringOf.setGravity(Gravity.CENTER);
        mid.addView(ringCount);
        mid.addView(ringOf);
        rf.addView(mid, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
        hero.addView(rf, Ui.lp(Ui.dp(this, 44), Ui.dp(this, 44)));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        heroTitle = Ui.plain(this, "Memuat…", 16, Ui.INK, 800);
        heroTitle.setSingleLine(true);
        heroTitle.setEllipsize(TextUtils.TruncateAt.END);
        tx.addView(heroTitle);
        heroHint = Ui.plain(this, "", 12, Ui.MUTED, 500);
        heroHint.setSingleLine(true);
        heroHint.setEllipsize(TextUtils.TruncateAt.END);
        tx.addView(heroHint);
        hero.addView(tx, Ui.weight(1f));
        hero.setClickable(true);
        hero.setOnClickListener(v -> showFull(heroTitle.getText().toString(), hintText + (syncText.isEmpty() ? "" : "\n\n" + syncText)));
        body.addView(hero, Ui.fill());
    }

    /** Petunjuk penghitung & status antrean kirim (satu baris di kartu penghitung; antrean didahulukan). */
    private String hintText = "", syncText = "";
    private boolean syncBad;

    private void paintHint() {
        if (heroHint == null) return;
        if (!syncText.isEmpty()) { heroHint.setText(syncText); heroHint.setTextColor(syncBad ? Ui.BAD : Ui.BRAND); }
        else { heroHint.setText(hintText); heroHint.setTextColor(Ui.MUTED); }
    }

    /** Teks utuh (kabar / penghitung / kartu yang diringkas) dalam dialog; pindai mode tahan dihentikan dulu (picu fisik
     *  tidak sampai ke layar selama dialog terbuka — ulasan M4). */
    void showFull(String title, String msg) {
        if (isFinishing() || msg == null || msg.trim().isEmpty()) return;
        stopScanForDialog();
        Ui.alert(this, title, msg);
    }

    private void stopScanForDialog() {
        if (scanning && app.profile.triggerHold) { ScanController sc = app.scanner; app.radio.execute(sc::stop); }
    }

    /**
     * Baris kendali tipis (C5-RADAR): tombol Mulai pindai + jangkauan (K-RFID-14: admin menetapkan daya per preset di ERP;
     * operator memilih preset di sini — ketuk baris jangkauan → pilihan Dekat/Normal/Jauh).
     */
    private void buildRange(LinearLayout body) {
        LinearLayout row = Ui.row(this);
        LinearLayout.LayoutParams rp = Ui.lp(ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 44));
        rp.setMargins(0, Ui.dp(this, 4), 0, 0);
        body.addView(row, rp);
        scanBtn = Ui.action(row, R.drawable.ic_play, "Mulai pindai", v -> toggleScan());
        scanBtn.view.setMinimumHeight(Ui.dp(this, 44));
        LinearLayout.LayoutParams sp = Ui.lp(-2, Ui.dp(this, 44));
        sp.setMargins(0, 0, Ui.dp(this, 8), 0);
        scanBtn.view.setLayoutParams(sp);
        scanBtn.label.setTextSize(14);
        scanBtn.tone(Ui.BRAND_SOFT, Ui.BRAND, 0);
        rangeBox = Ui.row(this);
        rangeBox.setBackground(Ui.round(this, Ui.CARD, 12, Ui.LINE2, 1));
        rangeBox.setPadding(Ui.dp(this, 10), 0, Ui.dp(this, 8), 0);
        rangeBox.addView(Ui.icon(this, R.drawable.ic_radio, Ui.BRAND, 16));
        rangeText = Ui.plain(this, "", 13, Ui.INK, 700);
        rangeText.setSingleLine(true);
        rangeText.setEllipsize(TextUtils.TruncateAt.END);
        rangeText.setPadding(Ui.dp(this, 6), 0, Ui.dp(this, 4), 0);
        rangeBox.addView(rangeText, Ui.weight(1f));
        rangeBox.addView(Ui.icon(this, R.drawable.ic_chevron_down, Ui.MUTED, 16));
        rangeBox.setClickable(true);
        rangeBox.setOnClickListener(v -> pickRange());
        row.addView(rangeBox, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f));
        paintRange();
    }

    private void paintRange() {
        int want = sr.dbm();
        boolean off = powerNow > 0 && powerNow != want;
        rangeText.setText(sr.preset().label + " · " + want + " dBm" + (off ? " (radio " + powerNow + ")" : ""));
        rangeText.setTextColor(off ? Ui.WARN : Ui.INK);
        rangeBox.setContentDescription(sr.text() + (off ? ", radio " + powerNow + " dBm" : "") + ". Ketuk untuk mengganti jangkauan.");
    }

    /** Pilihan jangkauan Dekat/Normal/Jauh (dBm dari profil ERP saat ini). */
    private void pickRange() {
        if (isFinishing()) return;
        stopScanForDialog();
        RangeMode.Preset[] all = RangeMode.Preset.values();
        String[] labels = new String[all.length];
        int sel = 0;
        for (int i = 0; i < all.length; i++) {
            labels[i] = all[i].label + " · " + sr.dbm(all[i]) + " dBm";
            if (all[i] == sr.preset()) sel = i;
        }
        new android.app.AlertDialog.Builder(this).setTitle("Jangkauan baca")
                .setSingleChoiceItems(labels, sel, (d, w) -> { d.dismiss(); choosePreset(all[w]); })
                .setNegativeButton("Batal", null).show();
    }

    private void choosePreset(RangeMode.Preset p) {
        if (p == sr.preset()) return;
        sr.choose(p);
        paintRange();
        applyRange(true);
    }

    /**
     * Pasang daya preset aktif lewat utas radio. Saat memindai, ScanController menghentikan inventori dulu, memasang
     * daya, lalu melanjutkan — daya tidak pernah diubah saat inventori berjalan.
     */
    private void applyRange(boolean announce) {
        final RangeMode.Preset p = sr.preset();
        final int dbm = sr.dbm();
        final String text = sr.text();
        ScanController sc = app.scanner;
        app.screenPowerDbm = dbm;   // profil baru yang diterapkan selama layar tampil tidak menimpa daya preset
        app.radio.execute(() -> {
            int got = sc.applyPower(dbm);
            runOnUiThread(() -> {
                if (isFinishing() || p != sr.preset() || dbm != sr.dbm()) return;
                powerNow = got;
                paintRange();
                if (got > 0 && got != dbm) banner.show(Ui.TONE_WARN, "Daya radio tidak bisa dipasang ke " + dbm + " dBm (terbaca " + got + " dBm).");
                else if (announce) banner.show(Ui.TONE_INFO, text + (p == RangeMode.Preset.NEAR ? " — hanya roll dekat yang terbaca."
                        : p == RangeMode.Preset.FAR ? " — roll lebih jauh ikut terbaca." : "."));
            });
        });
    }

    /**
     * Profil ERP baru diterapkan selagi layar ini tampil (ambil ulang otomatis, K-RFID-14). Daya dipasang ulang hanya bila
     * dBm preset operator berubah.
     */
    @Override
    protected void onProfileChanged() {
        if (isFinishing() || sr == null) return;
        if (syncRange()) applyRange(false);
    }

    /**
     * dBm & ambang dari profil SAAT INI; preset yang dipilih operator TETAP. Dipanggil di onResume dan saat profil baru
     * diterapkan: profil yang diambil ulang selagi layar ini di belakang (mis. operator di Cari roll) dulu tidak pernah
     * sampai ke layar ini — daya & ambang lama terpakai sampai layar ditutup (ulasan akhir I1).
     * @return true bila dBm preset aktif berubah.
     */
    private boolean syncRange() {
        boolean changed = sr.sync(app.profile);
        foreign.threshold(sr.threshold());
        foreign.evidence(sr.evidence());
        dirty = true;
        paintRange();
        return changed;
    }

    private void buildChips(LinearLayout body) {
        LinearLayout row = Ui.row(this);
        LinearLayout.LayoutParams rp = Ui.fill();
        rp.setMargins(0, Ui.dp(this, 4), 0, 0);
        body.addView(row, rp);
        String[] names = {"Belum", "Sudah", isLoading() ? "Roll asing" : "Tag lain", "Bermasalah"};
        int[] fgs = {Ui.BRAND, Ui.OK, isLoading() ? Ui.BAD : Ui.WARN, Ui.BAD};
        for (int i = 0; i < 4; i++) {
            ChipTile c = new ChipTile();
            c.fg = fgs[i];
            c.view = Ui.col(this);
            c.view.setGravity(Gravity.CENTER);
            c.view.setMinimumHeight(Ui.dp(this, 40));
            c.view.setPadding(Ui.dp(this, 4), Ui.dp(this, 2), Ui.dp(this, 4), Ui.dp(this, 2));
            c.count = Ui.plain(this, "0", 15, c.fg, 800);
            c.count.setGravity(Gravity.CENTER);
            c.label = Ui.plain(this, names[i], 10, c.fg, 700);
            c.label.setGravity(Gravity.CENTER);
            c.label.setSingleLine(true);
            c.view.addView(c.count);
            c.view.addView(c.label);
            final int idx = i;
            c.view.setClickable(true);
            c.view.setContentDescription(names[i]);
            c.view.setOnClickListener(v -> selectFilter(idx));
            LinearLayout.LayoutParams p = Ui.weight(1f);
            p.setMargins(i == 0 ? 0 : Ui.dp(this, 6), 0, 0, 0);
            row.addView(c.view, p);
            chips[i] = c;
        }
    }

    private void selectFilter(int idx) {
        filterIdx = idx;
        for (int i = 0; i < chips.length; i++) {
            ChipTile c = chips[i];
            boolean on = i == idx;
            c.view.setBackground(on ? Ui.round(this, Ui.BRAND_SOFT, 12, Ui.BRAND, 2) : Ui.round(this, Ui.CARD, 12, Ui.LINE, 1));
        }
        dirty = true;
        adapter.rebuild();
    }

    @Override boolean usesTrigger() { return true; }
    @Override void onTriggerDown() { ScanController sc = app.scanner; app.radio.execute(() -> { if (app.profile.triggerHold) sc.start(); else sc.toggle(); }); }
    @Override void onTriggerUp() { ScanController sc = app.scanner; if (app.profile.triggerHold) app.radio.execute(sc::stop); }

    @Override
    protected void onResume() {
        super.onResume();
        app.scanner.listener(this);
        app.syncEngine.listener(this::onSynced);
        // Daya preset aktif dipasang setiap layar tampil (buka, kembali dari Cari roll / layar lain) — dBm & ambang dari
        // profil SAAT INI (ulasan akhir I1: profil yang diambil ulang di layar lain tetap berlaku di sini).
        syncRange();
        applyRange(false);
        // DS-FR4 (ulasan ulang N1) — bukti yang ditolak ERP selagi layar ini dijeda (Cari roll, layar mati, Home): dulu
        // memori layar tetap "Tercatat di ERP" dan simpan draf berikutnya menimpa koreksi App. Kini dikuras di sini.
        applyRejected(RejectedInbox.drain(app.store, kind.code, docId));
        app.refreshProfile(false);   // profil ERP lebih tua dari 60 dtk → ambil ulang di latar (tidak menahan pindai)
        app.main.post(tick);
        touchPresence(true);
    }

    /** Penanda "sedang dikerjakan" ke ERP (bukan kunci). Gagal = diam (penanda saja). */
    private void touchPresence(boolean active) {
        lastPresence = System.currentTimeMillis();
        final String k = kind.code, d = docId;
        app.io.execute(() -> {
            try {
                JSONObject r = app.api.presence(k, d, active);
                if (active) runOnUiThread(() -> showOthers(r.optJSONArray("working")));
            } catch (Exception ignored) { }
        });
    }

    /** Operator lain sedang membuka dokumen ini → peringatan sekali (keputusan pemilik: cegah kerja dobel). */
    private void showOthers(JSONArray w) {
        if (isFinishing() || w == null) return;
        String txt = TaskListActivity.workingText(w);
        if (txt.isEmpty() || TaskListActivity.mineOnly(w)) {
            // Operator lain sudah pergi → hapus peringatan lama.
            if (!othersShown.isEmpty()) { othersShown = ""; banner.hide(); }
            return;
        }
        if (txt.equals(othersShown)) return;
        othersShown = txt;
        banner.show(Ui.TONE_WARN, txt + " — koordinasikan supaya tidak dikerjakan dobel.");
        sound(SOUND_WARN);
    }

    /** Sinyal yang menyebut dokumen ini (perubahan dokumen atau "sedang dikerjakan") → muat ulang diam. */
    @Override
    protected void onLive(JSONObject c) {
        JSONArray topics = c.optJSONArray("topics");
        boolean presenceOnly = topics != null && topics.length() == 1 && "presence".equals(topics.optString(0));
        if (presenceOnly) {
            JSONObject a = c.optJSONObject("actor");
            if (a != null && !app.userId().isEmpty() && app.userId().equals(Json.str(a, "id"))) return; // detak sendiri
        }
        // Opname: tulis web ke /api/cycle-count/sessions/{cc_…} membawa id sesi opname, bukan id gedung (docId) →
        // cocokkan topik "cycle-count" secara luas (dijaga satu muat + satu susulan).
        for (int i = 0; kind == TaskKind.CYCLE_COUNT && topics != null && i < topics.length(); i++)
            if ("cycle-count".equals(topics.optString(i))) { liveReload(); return; }
        if (target != null && LoadTarget.webChange(topics)) { liveReload(); return; }   // GRG — daftar kirim diubah di web
        // Cek muat: docId = "<so_id>~<gudang>"; tulis web membawa [so_…] atau id sesi [rvs_…].
        String order = docId.contains("~") ? docId.substring(0, docId.indexOf('~')) : "";
        String sess = snap == null ? "" : snap.sessionId;
        JSONArray ids = c.optJSONArray("ids");
        for (int i = 0; ids != null && i < ids.length(); i++) {
            String id = ids.optString(i);
            if (id.isEmpty()) continue;
            if (docId.equals(id) || (isLoading() && id.equals(order)) || (!sess.isEmpty() && sess.equals(id))) { liveReload(); return; }
        }
    }

    @Override protected void onLiveResync() { liveReload(); }

    /** Hanya memuat ulang daftar yang diharapkan + label "sedang dikerjakan"; bacaan belum terkirim & draf tidak disentuh. */
    private void liveReload() {
        if (!app.online || snap == null || isFinishing()) return;
        if (scanning) { livePending = true; return; }
        if (snapBusy) { snapAgain = true; return; }
        lastQuietLoad = System.currentTimeMillis();
        liveLoad = true;
        loadSnapshot(false, true);
    }

    @Override
    protected void onPause() {
        app.main.removeCallbacks(tick);
        ScanController sc = app.scanner;
        // Keluar layar: berhenti memindai lalu SELALU kembali ke daya normal profil (juga bila berhenti gagal).
        app.screenPowerDbm = -1;
        final int normal = app.profile.powerDbm;
        app.radio.execute(() -> sc.leave(normal));   // tidak pernah melempar galat (dicatat di audit alat)
        sc.listener(null);
        app.syncEngine.listener(null);
        saveDraft();
        if (isFinishing()) touchPresence(false);
        super.onPause();
    }

    // ── snapshot ────────────────────────────────────────────────────────────
    private String keptKey() { return "kept." + kind.code + "." + docId; }

    private void loadCached() {
        String k = app.store.kv(keptKey(), "");
        if (!k.isEmpty()) kept = new Snapshot(Json.parseOrEmpty(k));
        String j = app.store.snapshot(kind.code, docId);
        if (j != null) apply(new Snapshot(Json.parse(j)), true);
    }

    private void loadSnapshot(boolean start) { loadSnapshot(start, false); }

    /** {@code quiet} = muat ulang otomatis: tanpa kabar "siap memindai" & tanpa kabar galat (daftar di alat tetap). */
    private void loadSnapshot(boolean start, boolean quiet) {
        if (!quiet) lastQuietLoad = System.currentTimeMillis();
        snapBusy = true;
        bg(() -> app.api.expected(kind.code, docId, start, 5000), raw -> {
            snapBusy = false;
            app.store.putSnapshot(kind.code, docId, raw.toString(), System.currentTimeMillis());
            apply(new Snapshot(raw), false, quiet);
            liveLoad = false;
            if (snapAgain) { snapAgain = false; liveReload(); }
        }, e -> {
            snapBusy = false;
            snapAgain = false;
            liveLoad = false;
            if (quiet) return;
            if (snap == null) banner.show(Ui.TONE_BAD, "Dokumen belum tersimpan di alat dan ERP tidak terjangkau. " + friendly(e));
            else banner.show(Ui.TONE_WARN, "Offline — memakai daftar di alat (" + Math.round(snap.ageHours(app.clock.now()) * 10) / 10.0 + " jam lalu).");
        });
    }

    private void apply(Snapshot s, boolean cached) { apply(s, cached, false); }

    private void apply(Snapshot s, boolean cached, boolean quiet) {
        // U-12: sesi ERP berganti (cek muat/opname diulang) → status & bacaan sesi lama dibuang, pindai ulang dari nol.
        boolean newSession = !cached && SyncEngine.rollSession(app.store, kind.code, docId, s.sessionId);
        if (newSession) {
            app.scanner.resetWindow();
            labels.clear();
            warned.clear();
            foreign.clear();
            app.store.set(draftKey(), null);
            RejectedInbox.drain(app.store, kind.code, docId);   // DS-FR4 — penolakan sesi lama tidak berlaku lagi
            restoredTags = 0;
            prevMissing = -1;
        }
        // Spec §14 butir 5: sesudah dokumen selesai ERP mengirim daftar kosong → hitung terhadap daftar sesi terakhir.
        Snapshot keep = LastScan.keep(kept, snap, s);
        if (keep != kept) {
            kept = keep;
            app.store.set(keptKey(), keep == null ? null : keep.raw.toString());
        }
        snap = s;
        untaggedNos.clear();
        looseUntagged.clear();
        for (JSONObject u : s.untagged) {
            String no = Json.str(u, "roll_no");
            if (!no.isEmpty() && s.byLabel(no) != null) untaggedNos.add(no.trim().toUpperCase(java.util.Locale.ROOT));
            else looseUntagged.add(u);
        }
        bar.title.setText(look.verb + " " + (s.number.isEmpty() ? docId : s.number));
        bar.sub.setText(s.title + (whName.isEmpty() ? "" : " · " + whName));
        target = LoadTarget.of(s.raw);   // GRG — hasil cek makloon = makloon.last_check
        JSONObject lastRes = target != null ? target.lastCheck : s.raw.optJSONObject("last_result");
        if (newSession) banner.show(Ui.TONE_INFO, look.verb + " baru dimulai — pindai ulang SEMUA roll" + (isLoading() ? " di truk." : "."));
        else if (s.needsStart && quiet) { /* tetap tampilkan kabar sebelumnya */ }
        else if (s.needsStart && lastRes != null && lastRes.has("result")) showResult(lastRes, false);
        else if (s.needsStart) banner.show(Ui.TONE_WARN, "Sesi belum dimulai. Tekan Mulai sesi (perlu sinyal).");
        else if (s.closed) banner.show(Ui.TONE_BAD, "Dokumen sudah ditutup di ERP (" + s.statusLabel + ") — pindaian tidak akan dipakai.");
        else if (s.ageHours(app.clock.now()) > app.profile.snapshotMaxAgeHours) banner.show(Ui.TONE_WARN, "Daftar di alat sudah lama — muat ulang saat ada sinyal.");
        else if (!cached && !quiet) banner.show(Ui.TONE_INFO, "Siap memindai " + s.rows.size() + " roll."
                + (restoredTags > 0 ? " Pindaian sebelumnya dipulihkan (" + restoredTags + " tag)." : "")
                + (kind == TaskKind.PUTAWAY_IN ? " Setelah tiba, taruh roll di area terima — penataan ke rak dilakukan admin di web." : ""));
        if (!cached) restoredTags = 0;
        if (!cached && (!quiet || liveLoad)) showOthers(s.raw.optJSONArray("working"));
        if (binCard != null) updateBinCard();
        dirty = true;
        refresh();
    }

    // ── pindai ──────────────────────────────────────────────────────────────
    private void toggleScan() {
        if (snap == null || snap.needsStart) { banner.show(Ui.TONE_WARN, "Muat / mulai dokumen dulu."); return; }
        ScanController sc = app.scanner;
        app.radio.execute(sc::toggle);
    }

    @Override public void onState(ScanController.Mode mode, String message) {
        runOnUiThread(() -> {
            scanning = mode == ScanController.Mode.SCANNING;
            if (scanning) scanBtn.set(R.drawable.ic_stop, "Berhenti").tone(Ui.BAD, android.graphics.Color.WHITE, 0);
            else scanBtn.set(R.drawable.ic_play, "Mulai pindai").tone(Ui.BRAND_SOFT, Ui.BRAND, 0);
            if (!scanning) saveDraft();
            // "Berhenti." = berhenti normal; selain itu galat radio yang perlu dilihat operator.
            if (message != null && !message.isEmpty() && !scanning && !"Berhenti.".equals(message)) banner.show(Ui.TONE_WARN, "Radio: " + message);
            dirty = true;
        });
    }

    @Override public void onNewTag(String epc) {
        dirty = true;
        runOnUiThread(() -> {
            String e = Epc.normalizeRead(epc);
            Snapshot.Row r = snap == null ? null : snap.byEpc(e);
            long now = SystemClock.elapsedRealtime();
            if (r == null) {
                // Cek muat: hanya roll asing KUAT yang berbunyi; yang lemah = "roll di sekitar" (diam). Bila sinyalnya
                // naik di atas ambang, refresh() memperingatkannya kemudian.
                if (isLoading() && e != null && ForeignReads.strong(app.scanner.aggregator().rssiMax(e), foreign.threshold())) warnForeign(e);
                return;
            }
            if (now - lastBeep > 120) { sound(SOUND_OK); lastBeep = now; }
            banner.show(Ui.TONE_OK, (r.rollNo.isEmpty() ? "Roll " + Epc.tail(r.epc) : r.rollNo) + " terbaca");
        });
    }

    /** Peringatan roll asing merah — sekali per tag (bunyi dibatasi 1,5 dtk). */
    private void warnForeign(String e) {
        if (!warned.add(e) || foreign.get(e) != null) return;
        long now = SystemClock.elapsedRealtime();
        if (now - lastWarn > 1500) { sound(SOUND_WARN); lastWarn = now; }
        if (target != null) { banner.show(Ui.TONE_BAD, LoadTarget.foreignWarn(sr.evidence())); return; }   // GRG
        // Tindakan lebih dulu: kabar dibatasi 2 baris (teks utuh saat diketuk).
        banner.show(Ui.TONE_BAD, "Roll asing — keluarkan dari truk, lalu Ulangi pindai. Bukan milik " + (snap == null ? "dokumen ini" : snap.number)
                + (sr.evidence() ? "; atau tekan Keluarkan di barisnya bila roll itu memang tidak dimuat." : "."));
    }

    private void scanLabel() {
        C72HardwareAdapter hw = app.hardware;
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) { hw.stopBarcode(); runOnUiThread(() -> addLabel(data)); }
                public void onBarcodeError(String reason) { runOnUiThread(() -> banner.show(Ui.TONE_WARN, "Barcode tidak terbaca. Coba lagi.")); }
            });
            if (!ok || !hw.startBarcode()) runOnUiThread(this::typeLabel);
        });
    }

    private void typeLabel() {
        LinearLayout box = Ui.col(this);
        box.setPadding(Ui.dp(this, 20), Ui.dp(this, 8), Ui.dp(this, 20), 0);
        EditText e = Ui.field(box, "Nomor roll / isi label", "", InputType.TYPE_CLASS_TEXT);
        new android.app.AlertDialog.Builder(this).setTitle("Ketik nomor roll").setView(box)
                .setPositiveButton("Tambah", (d, w) -> addLabel(e.getText().toString())).setNegativeButton("Batal", null).show();
    }

    private void addLabel(String raw) {
        String code = Parse.clip(raw == null ? "" : raw.trim(), 120).toUpperCase(java.util.Locale.ROOT);
        if (code.isEmpty()) return;
        if (Epc.valid(code)) { app.scanner.aggregator().restore(code, null, 1, System.currentTimeMillis(), System.currentTimeMillis(), null); }
        else labels.add(code);
        Snapshot.Row r = snap == null ? null : snap.byLabel(code);
        sound(r != null ? SOUND_OK : SOUND_WARN);
        banner.show(r != null ? Ui.TONE_OK : Ui.TONE_WARN, r != null ? "Label " + code + " cocok dengan roll dokumen." : "Label " + code + " bukan roll dokumen ini.");
        dirty = true;
        saveDraft();
    }

    // ── tampilan ────────────────────────────────────────────────────────────
    private void refresh() {
        updateNet();
        if (snap == null) return;
        if (!dirty && !scanning) return;
        dirty = false;
        ReadAggregator agg = app.scanner.aggregator();
        DocMatcher.Local local = SyncEngine.localState(app.store, kind.code, docId);
        // Sesudah dokumen selesai: cocokkan terhadap daftar sesi terakhir. Tanpa daftar itu (dibuka ulang / selesai dari
        // web) bacaan di alat tidak dicocokkan — angka diambil dari hasil terakhir ERP, bukan "semua bacaan asing".
        Snapshot basis = LastScan.basis(snap, kept);
        boolean blind = LastScan.finished(snap) && kept == null;
        List<String> none = new ArrayList<>();
        last = DocMatcher.match(basis, blind ? none : agg.epcs(), blind ? none : labels, local);
        split = foreign.split(last.extra, agg);
        sendEpcs = foreign.sendable(last.toSend, split);
        int strong = isLoading() ? split.strong.size() : last.extra.size();
        LastScan.Tally t = LastScan.tally(snap, kept, last, strong);
        int exp = t.expected, ok = t.read, miss = t.missing;
        ring.set(exp == 0 ? 0 : ok * 100f / exp, t.conflict > 0 ? Ui.WARN : Ui.OK);
        ringCount.setText(String.valueOf(ok));
        ringOf.setText("dari " + exp);
        String how = app.profile.triggerHold ? "Tahan" : "Tekan";
        if (t.finished) {
            heroTitle.setText("Hasil pindaian terakhir");
            hintText = t.text() + ". Tekan tombol Ulang di bawah untuk memindai lagi.";
        } else {
            if (exp == 0) heroTitle.setText("Belum ada roll di dokumen ini");
            else if (miss > 0) heroTitle.setText("Tinggal " + miss + " roll lagi");
            else if (t.conflict > 0) heroTitle.setText(t.conflict + " roll bermasalah");
            else heroTitle.setText("Semua roll sudah terbaca");
            hintText = scanning ? "Sedang memindai… " + (app.profile.triggerHold ? "lepas tombol picu untuk berhenti." : "tekan tombol picu lagi untuk berhenti.")
                    : how + " tombol picu di samping alat, lalu dekatkan ke tumpukan roll."
                    + (snap.untagged.isEmpty() ? "" : " " + snap.untagged.size() + " roll tanpa tag: pindai labelnya.");
        }
        paintHint();
        setChip(F_MISSING, miss + looseUntagged.size());
        setChip(F_DONE, ok);
        setChip(F_EXTRA, t.foreign);
        setChip(F_CONFLICT, t.conflict);
        if (targetCard != null) targetCard.show(target, basis, LoadTarget.seen(last));   // GRG
        updateMain();
        // Roll yang mula-mula terbaca lemah lalu sinyalnya naik di atas ambang → diperingatkan saat itu juga.
        if (isLoading() && scanning && !t.finished) for (String e : split.strong) warnForeign(e);
        if (!t.finished && prevMissing > 0 && miss == 0 && exp > 0 && t.conflict == 0) {
            boolean bad = isLoading() && strong > 0;
            sound(bad ? SOUND_WARN : SOUND_DONE);
            banner.show(bad ? Ui.TONE_BAD : Ui.TONE_OK, "Semua " + exp + " roll dokumen terbaca"
                    + (bad ? " — tetapi ada " + strong + " roll asing. Keluarkan dari truk lalu Ulangi pindai" + (sr.evidence() ? ", atau tekan Keluarkan di barisnya." : ".")
                    : ". Tekan tombol di bawah."));
        }
        prevMissing = t.finished ? -1 : miss;
        if (!last.extra.isEmpty()) identifyExtras(last.extra);
        resetLink.setVisibility(last.toSend.size() + last.labelsToSend.size() > 0 ? View.VISIBLE : View.GONE);
        if (pickedView != null) updatePicked();
        adapter.rebuild();
        if (System.currentTimeMillis() - lastDraftSave > 3000) saveDraft();
    }

    private void setChip(int i, int n) {
        ChipTile c = chips[i];
        c.count.setText(String.valueOf(n));
        int fg = (i == F_CONFLICT || i == F_EXTRA) && n == 0 ? Ui.MUTED : c.fg;
        c.count.setTextColor(fg);
        c.label.setTextColor(fg);
    }

    /** Pil Online/Offline + baris antrean — hanya digambar ulang bila berubah (hemat baterai). */
    private void updateNet() {
        int pending = app.store.countForDoc(kind.code, docId, OutboxItem.PENDING);
        int bad = app.store.count(OutboxItem.CONFLICT) + app.store.count(OutboxItem.REJECTED);
        String key = app.online + "|" + pending + "|" + bad;
        if (key.equals(netKey)) return;
        netKey = key;
        Ui.pillTone(netPill, app.online ? Ui.OK : Ui.WARN, app.online ? Ui.OK_SOFT : Ui.WARN_SOFT);
        netPill.setText(app.online ? "Online" : "Offline");
        syncText = pending == 0 && bad == 0 ? "" : (pending > 0 ? "⟳ " + pending + " kiriman menunggu " + (app.online ? "terkirim…" : "sinyal") : "")
                + (bad > 0 ? (pending > 0 ? " · " : "") + "! " + bad + " kiriman bermasalah — lihat Antrean kirim" : "");
        syncBad = bad > 0;
        paintHint();
    }

    /** {roll dokumen baru, tag lain baru} yang belum terkirim — tag lain ikut dikirim sebagai bukti, bukan roll diterima.
     *  Cek muat: roll di sekitar & bacaan yang dikeluarkan tidak dihitung (bukan muatan). */
    private int[] newCounts() {
        int doc = last.labelsToSend.size(), other = 0;
        for (String e : sendEpcs) { if (snap.byEpc(e) != null) doc++; else other++; }
        return new int[]{doc, other};
    }

    /** Ringkasan bukti cek muat yang ikut terkirim (bukan muatan): roll di sekitar & bacaan dikeluarkan. */
    private String evidenceText(ForeignReads.Split sp) {
        if (!isLoading() || sp == null) return "";
        int nb = foreign.nearbyJson(sp, app.scanner.aggregator()).length(), ex = foreign.excludedJson(sp).length();
        if (nb + ex == 0) return "";
        return "\n\nIkut dicatat sebagai bukti (bukan muatan): " + (ex > 0 ? ex + " bacaan dikeluarkan" : "")
                + (ex > 0 && nb > 0 ? " · " : "") + (nb > 0 ? nb + " roll di sekitar" : "") + ".";
    }

    /** Daya yang tercatat di batch: hasil baca ulang radio, atau daya preset bila belum terbaca. */
    private int powerSent() { return powerNow > 0 ? powerNow : sr.dbm(); }

    /** Satu tombol utama yang menyesuaikan keadaan: Mulai sesi → Kirim N roll → Selesaikan dokumen. */
    private void updateMain() {
        if (mainBtn == null || last == null) return;
        int[] nc = newCounts();
        int pend = app.store.countForDoc(kind.code, docId, OutboxItem.PENDING);
        String block = binBlock(nc[0]);
        if (snap.needsStart) {
            actionMode = A_START;
            boolean again = (target != null ? target.lastCheck : snap.raw.optJSONObject("last_result")) != null;
            mainBtn.set(again ? R.drawable.ic_refresh : R.drawable.ic_play, again ? "Ulang " + look.verb.toLowerCase(java.util.Locale.ROOT) : "Mulai sesi")
                    .tone(Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(true);
        } else if (nc[0] > 0 && !block.isEmpty()) {
            actionMode = A_NONE;
            mainBtn.set(R.drawable.ic_pin, block).tone(Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(false);
        } else if (nc[0] > 0) {
            actionMode = A_SEND;
            String t = kind.mutatesOnSend ? "Konfirmasi " + nc[0] + " roll " + (kind == TaskKind.PUTAWAY_IN ? "tiba" : "diterima") : "Kirim " + nc[0] + " roll baru";
            mainBtn.set(R.drawable.ic_send, t).tone(Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(!snap.closed);
        } else if (nc[1] > 0 && kind.mutatesOnSend) {
            // Hanya tag lain: tidak ada roll yang diterima. Tag lain ikut terkirim bersama roll dokumen berikutnya.
            actionMode = A_NONE;
            mainBtn.set(R.drawable.ic_send, "Belum ada roll dokumen").tone(Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(false);
        } else if (nc[1] > 0) {
            actionMode = A_SEND;
            mainBtn.set(R.drawable.ic_send, "Kirim bukti " + nc[1] + " tag lain").tone(Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(!snap.closed);
        } else if (kind.needsComplete) {
            actionMode = A_COMPLETE;
            if (pend > 0) mainBtn.set(R.drawable.ic_upload, "Mengirim " + pend + " kiriman…").tone(Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(false);
            else mainBtn.set(R.drawable.ic_check, "Selesaikan dokumen").tone(Ui.OK, android.graphics.Color.WHITE, 0)
                    .enabled(!snap.closed && !snap.sessionId.isEmpty());
        } else {
            actionMode = A_NONE;
            mainBtn.set(R.drawable.ic_send, pend > 0 ? "Mengirim " + pend + " kiriman…" : "Belum ada roll baru").tone(Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(false);
        }
    }

    private void onMain() {
        if (actionMode == A_START) loadSnapshot(true);
        else if (actionMode == A_SEND) send();
        else if (actionMode == A_COMPLETE) complete();
    }

    private void onSynced(OutboxItem it, JSONObject res) {
        if (!docId.equals(it.docId) || !kind.code.equals(it.kind)) return;
        runOnUiThread(() -> {
            dirty = true;
            String st = Json.str(res, "status");
            JSONObject sum = res.optJSONObject("summary");
            if ("conflict".equals(st) || "rejected".equals(st)) {
                JSONObject e = res.optJSONObject("error");
                banner.show(Ui.TONE_BAD, "ERP menolak kiriman: " + (e == null ? st : Json.str(e, "message")));
                sound(SOUND_ERROR);
            } else if ("complete".equals(it.type)) {
                showResult(target != null ? res : Json.obj("result", Json.str(res, "result")), true);   // GRG — blok makloon
                app.store.set("last.doc", null);
                loadSnapshot(false);
            } else {
                int total = sum == null ? 0 : sum.optInt("total"), bad = sum == null ? 0 : sum.optInt("conflict"),
                        ex = sum == null ? 0 : sum.optInt("extra");
                if (isLoading() && ex > 0) {
                    banner.show(Ui.TONE_BAD, "Terkirim · " + (total - ex - bad) + " roll cocok · " + ex + " roll asing tercatat → cek muat akan TIDAK BERSIH.");
                    sound(SOUND_WARN);
                } else banner.show(bad > 0 ? Ui.TONE_WARN : Ui.TONE_OK, total > 0 ? "Terkirim · " + (total - bad) + " diterima ERP" + (bad > 0 ? " · " + bad + " bermasalah" : "") : "Terkirim ke ERP");
                // Ulasan akhir I3b — ERP membuang butir bukti yang tidak sah (bacaan tetap diterima): peringatan, dan bukti
                // itu TIDAK dianggap terkirim. Kait App (dipanggil SyncEngine sebelum pendengar ini) sudah menaruhnya di
                // kotak dokumen ini → dikuras sekali; kotak kosong = sudah diterapkan onResume (tidak diperingatkan dua kali).
                if (ForeignReads.rejectedOf(res).length() > 0) applyRejected(RejectedInbox.drain(app.store, kind.code, docId));
                if (res.optBoolean("snapshot_stale")) loadSnapshot(false);
            }
        });
    }

    /**
     * DS-FR4 (ulasan ulang N1) — bukti yang ditolak ERP, dari layar di depan, dijeda, atau tertutup: pengecualian yang
     * ditolak kembali merah & belum terkirim (tombol Keluarkan tersedia lagi), roll di sekitar ikut kiriman berikutnya;
     * draf langsung disimpan supaya koreksi tidak tertimpa, peringatan sekali.
     */
    private void applyRejected(JSONArray rj) {
        if (rj == null || rj.length() == 0) return;
        foreign.unmarkRejected(rj);
        dirty = true;
        saveDraft();
        banner.show(Ui.TONE_BAD, ForeignReads.rejectedText(rj));
        sound(SOUND_WARN);
    }

    // ── kirim & selesaikan ──────────────────────────────────────────────────
    private void send() {
        if (snap == null || last == null) return;
        if (app.simulation() && !kind.simulationAllowed()) {
            Ui.alert(this, "Mode simulasi", "Bacaan simulasi tidak boleh memindah stok (" + look.name + "). Matikan mode simulasi di Diagnostik.");
            return;
        }
        int miss = last.missing;
        int[] nc = newCounts();
        if (isLoading() && nc[1] > 0) {
            Ui.confirm(this, "Ada " + nc[1] + " roll asing", nc[1] + " roll asing akan ikut terkirim → hasil cek muat TIDAK BERSIH dan pengiriman DIBLOKIR.\n\n"
                    + "Sebaiknya keluarkan roll asing dari truk, tekan Ulangi pindai, lalu pindai ulang."
                    + (sr.evidence() ? " Bila roll itu sudah dikeluarkan atau bacaannya nyasar (tidak dimuat), tekan Keluarkan di barisnya dan pilih alasannya." : "")
                    + "\n\nKirim tetap?", "Kirim tetap", this::enqueueBatch);
            return;
        }
        JSONObject bin = kind == TaskKind.TRANSFER_IN ? chosenBin() : null;
        String msg = (bin != null ? "Rak tujuan: " + Json.str(bin, "code") + " (" + capText(bin) + ").\n\n" : "") + (nc[0] > 0 ? nc[0] + " roll dokumen" + (nc[1] > 0 ? " dan " : "") : "")
                + (nc[1] > 0 ? nc[1] + " tag lain (bukti, bukan roll dokumen)" : "") + " akan dikirim ke ERP."
                + (kind.mutatesOnSend ? "\n\nRoll ini langsung dicatat " + (kind == TaskKind.PUTAWAY_IN ? "TIBA" : "DITERIMA")
                + " di ERP. Roll yang belum terbaca tetap menunggu (bisa trip berikutnya)." : "")
                + (miss > 0 && !kind.mutatesOnSend ? "\n\n" + miss + " roll belum terbaca — boleh dikirim bertahap." : "")
                + evidenceText(split);
        Ui.confirm(this, mainBtn == null ? "Kirim" : mainBtn.label.getText().toString(), msg, "Kirim", this::enqueueBatch);
    }

    private void enqueueBatch() {
        ReadAggregator agg = app.scanner.aggregator();
        List<ReadAggregator.Tag> tags = agg.snapshot();
        ForeignReads.Split sp = foreign.split(last.extra, agg);
        List<String> epcs = foreign.sendable(last.toSend, sp), lbls = new ArrayList<>(last.labelsToSend);
        if (!lbls.isEmpty() && (kind == TaskKind.OUTBOUND_SO || kind == TaskKind.OUTBOUND_SAMPLE)) { askLabelReason(epcs, lbls, tags, sp); return; }
        doEnqueue(tags, epcs, lbls, "", sp);
    }

    private void askLabelReason(List<String> epcs, List<String> lbls, List<ReadAggregator.Tag> tags, ForeignReads.Split sp) {
        LinearLayout box = Ui.col(this);
        box.setPadding(Ui.dp(this, 20), Ui.dp(this, 8), Ui.dp(this, 20), 0);
        Ui.muted(box, "Roll tanpa tag hanya lolos bila supervisor menyetujui pengecualian. Tulis alasannya.");
        EditText e = Ui.field(box, "Alasan (min. 5 huruf)", "", InputType.TYPE_CLASS_TEXT);
        new android.app.AlertDialog.Builder(this).setTitle(lbls.size() + " roll tanpa tag").setView(box)
                .setPositiveButton("Kirim", (d, w) -> doEnqueue(tags, epcs, lbls, e.getText().toString().trim(), sp))
                .setNegativeButton("Kirim tanpa roll ini", (d, w) -> doEnqueue(tags, epcs, new ArrayList<>(), "", sp)).show();
    }

    /**
     * Simpan batch ke antrean. Setiap batch membawa preset jangkauan & daya yang dipakai; batch pertama juga membawa
     * bukti cek muat yang belum terkirim ({@code excluded_reads}, {@code nearby_reads}) — boleh tanpa bacaan.
     * @return jumlah kiriman yang dibuat.
     */
    private int doEnqueue(List<ReadAggregator.Tag> tags, List<String> epcs, List<String> lbls, String reason, ForeignReads.Split sp) {
        int max = app.profile.maxReads;
        long now = System.currentTimeMillis();
        Outbox.Who who = app.who();
        ScanController sc = app.scanner;
        boolean sim = app.simulation();
        JSONArray ex = foreign.excludedJson(sp), nb = foreign.nearbyJson(sp, sc.aggregator());
        boolean evidence = ex.length() + nb.length() > 0;
        List<List<String>> chunks = new ArrayList<>();
        for (int i = 0; i < epcs.size(); i += max) chunks.add(new ArrayList<>(epcs.subList(i, Math.min(i + max, epcs.size()))));
        if (chunks.isEmpty()) chunks.add(new ArrayList<>());
        int made = 0;
        for (int c = 0; c < chunks.size(); c++) {
            List<String> lchunk = c == 0 ? lbls : new ArrayList<>();
            if (chunks.get(c).isEmpty() && lchunk.isEmpty() && (c > 0 || !evidence)) continue;
            Outbox.Radio radio = new Outbox.Radio(sr.preset().code, powerSent(), c == 0 ? ex : null, c == 0 ? nb : null);
            OutboxItem it = Outbox.batch(snap, tags, new LinkedHashSet<>(chunks.get(c)), lchunk, reason, binIdForSend(), sim, who, app.clock, now,
                    sc.firstWall(), sc.lastWall(), radio);
            app.store.enqueue(it);
            app.syncEngine.markQueued(it);
            made++;
        }
        if (made == 0) return 0;
        foreign.markSent(nb, ex);
        app.store.audit("Batch " + kind.code + " " + docId + ": " + epcs.size() + " tag, " + lbls.size() + " label, " + ex.length() + " dikeluarkan, "
                + nb.length() + " di sekitar, jangkauan " + sr.preset().code + " " + powerSent() + " dBm (" + made + " kiriman)");
        labels.removeAll(lbls);
        app.store.set(draftKey(), null);
        banner.show(Ui.TONE_MUTED, app.online ? "Mengirim ke ERP…" : "Disimpan di alat — terkirim otomatis saat ada sinyal.");
        dirty = true;
        app.requestSync();
        return made;
    }

    private void complete() {
        if (snap == null || last == null) return;
        ForeignReads.Split sp = foreign.split(last.extra, app.scanner.aggregator());
        int extra = isLoading() ? sp.strong.size() : last.extra.size();
        // DS-FR4 (ulasan ulang M1) — pengecualian yang ditolak ERP disebut: ERP menghitungnya roll asing (TIDAK BERSIH).
        String msg = target != null   // GRG — roll daftar tidak terbaca = tidak dimuat (bukan kotor)
                ? target.completeText(LastScan.basis(snap, kept), LoadTarget.seen(last), last.missing, extra, foreign.rejectedExclusions())
                  + "Hasil akhir ditentukan ERP." + evidenceText(sp)
                : isLoading()
                ? ForeignReads.completeSummary(last.missing, extra, foreign.rejectedExclusions()) + "Hasil akhir ditentukan ERP." + evidenceText(sp)
                : (last.missing > 0 ? last.missing + " roll BELUM terbaca → hasil ERP 'bermasalah'.\n\n" : "Semua roll sudah terbaca.\n\n")
                  + (extra == 0 ? "" : extra + " tag bukan dokumen ini tercatat.\n\n") + "Hasil akhir ditentukan ERP.";
        Ui.confirm(this, "Selesaikan " + snap.number + "?", msg, "Selesaikan", () -> {
            // Bukti yang belum terkirim (dikeluarkan / roll di sekitar) masuk antrean LEBIH DULU — urutan per dokumen
            // dijaga SyncEngine, jadi tercatat di sesi sebelum sesi ditutup.
            ForeignReads.Split fresh = foreign.split(last.extra, app.scanner.aggregator());
            if (foreign.unsent(fresh)) doEnqueue(app.scanner.aggregator().snapshot(), new ArrayList<>(), new ArrayList<>(), "", fresh);
            OutboxItem it = Outbox.complete(snap, app.who(), System.currentTimeMillis());
            app.store.enqueue(it);
            banner.show(Ui.TONE_MUTED, "Permintaan selesai disimpan — dikirim setelah semua pindaian diterima ERP.");
            app.requestSync();
        });
    }

    // ── draf tahan-mati ─────────────────────────────────────────────────────
    private String draftKey() { return "draft." + kind.code + "." + docId; }

    /**
     * Simpan draf. Ditahan sampai {@link #restoreDraft()} selesai: dulu refresh() dari loadCached() menyimpan pembaca
     * (masih kosong setelah aplikasi mati, atau berisi tag dokumen LAIN) ke kunci dokumen ini sebelum draf dipulihkan —
     * draf tahan-mati terhapus / tercampur (temuan uji C5 7 Des 2026).
     */
    private void saveDraft() {
        if (!draftRestored) return;
        lastDraftSave = System.currentTimeMillis();
        List<ReadAggregator.Tag> tags = app.scanner.aggregator().snapshot();
        if (tags.isEmpty() && labels.isEmpty()) { app.store.set(draftKey(), null); return; }
        JSONArray a = new JSONArray();
        for (ReadAggregator.Tag t : tags) a.put(Json.obj("epc", t.epc, "rssi", t.rssiMax, "count", t.count, "first", t.firstWall, "last", t.lastWall, "tid", t.tid));
        app.store.set(draftKey(), Json.obj("tags", a, "labels", new JSONArray(labels), "foreign", foreign.toJson()).toString());
    }

    private void restoreDraft() {
        app.scanner.resetWindow();
        JSONObject d = Json.parseOrEmpty(app.store.kv(draftKey(), ""));
        JSONArray a = d.optJSONArray("tags"), l = d.optJSONArray("labels");
        ReadAggregator agg = app.scanner.aggregator();
        for (int i = 0; a != null && i < a.length(); i++) {
            JSONObject t = a.optJSONObject(i);
            agg.restore(Json.str(t, "epc"), t.isNull("rssi") ? null : t.optDouble("rssi"), t.optInt("count", 1), t.optLong("first"), t.optLong("last"), Json.str(t, "tid"));
        }
        for (int i = 0; l != null && i < l.length(); i++) labels.add(l.optString(i));
        foreign.restore(d.optJSONObject("foreign"));   // bacaan dikeluarkan + bukti terkirim ikut tahan-mati
        draftRestored = true;
        restoredTags = agg.unique();
        dirty = true;
        if ((a != null && a.length() > 0) || !labels.isEmpty()) banner.show(Ui.TONE_MUTED, "Pindaian sebelumnya dipulihkan (" + agg.unique() + " tag).");
    }

    /** Buka Cari roll untuk baris (roll dokumen) atau tag lebih (EPC). */
    private void locate(Object o) {
        if (o instanceof Other) o = ((Other) o).epc;
        String epc = null;
        Intent i = new Intent(this, LocateActivity.class);
        if (o instanceof DocMatcher.RowView) {
            Snapshot.Row r = ((DocMatcher.RowView) o).row;
            epc = r.epc;
            i.putExtra("roll_no", r.rollNo);
            if (!r.rollId.isEmpty()) i.putExtra("roll_id", r.rollId);   // ADAPTASI P3 — tombol Info di Cari roll
            i.putExtra("product", (r.productName.isEmpty() ? r.sku : r.productName) + (r.qty == null ? "" : " · " + fmtQty(r.qty) + " " + r.unit));
            i.putExtra("bin", r.binCode);
        } else if (o instanceof String) {
            epc = (String) o;
            JSONObject id = idents.get(epc);
            boolean known = id != null && id.optBoolean("known");
            i.putExtra("roll_no", known ? Json.str(id, "roll_no") + (isLoading() ? " · roll asing" : "") : (isLoading() ? "Roll asing" : "Tag bukan dokumen ini"));
            i.putExtra("product", known ? Json.str(id, "product_name") : Epc.display(epc));
            if (known) i.putExtra("bin", Json.str(id, "bin_code"));
        }
        if (epc == null || epc.isEmpty()) { banner.show(Ui.TONE_INFO, "Roll ini belum punya tag — tidak bisa dicari dengan sinyal."); return; }
        i.putExtra("epc", epc);
        i.putExtra("from", look.verb + " " + (snap == null ? "" : snap.number));
        startActivity(i);
    }

    /**
     * ADAPTASI P3 (0.5.0-lab) — ketuk baris = Info roll: roll dokumen / roll tanpa tag langsung lewat id roll; tag lain
     * (roll asing, bukan dokumen ini) lewat kode tag (lookup ERP di layar Info). Tahan lama tetap = Cari roll.
     */
    private void openInfo(Object o) {
        if (o instanceof Other) o = ((Other) o).epc;
        Intent i = new Intent(this, RollInfoActivity.class);
        if (o instanceof DocMatcher.RowView) {
            Snapshot.Row r = ((DocMatcher.RowView) o).row;
            if (!r.rollId.isEmpty()) i.putExtra("roll_id", r.rollId);
            else i.putExtra("code", !r.epc.isEmpty() ? r.epc : r.rollNo);
        } else if (o instanceof String) {
            i.putExtra("code", (String) o);
        } else if (o instanceof JSONObject) {
            JSONObject u = (JSONObject) o;
            String id = Json.str(u, "roll_id");
            if (!id.isEmpty()) i.putExtra("roll_id", id);
            else i.putExtra("code", Json.str(u, "roll_no"));
        } else return;
        String rid = i.getStringExtra("roll_id"), code = i.getStringExtra("code");
        if ((rid == null || rid.isEmpty()) && (code == null || code.trim().isEmpty())) { banner.show(Ui.TONE_INFO, "Roll ini belum dikenali ERP — tidak ada info."); return; }
        startActivity(i);
    }

    private static String fmtQty(Double q) {
        if (q == null) return "";
        String s = q % 1 == 0 ? String.valueOf(q.longValue()) : String.valueOf(q);
        return s.replace('.', ',');
    }

    /** Hasil akhir dokumen dalam bahasa operator + langkah berikutnya (U-15). {@code fresh} = baru saja selesai (bunyi). */
    private void showResult(JSONObject r, boolean fresh) {
        String res = Json.str(r, "result");
        String mk = target == null ? null : target.resultText(r);   // GRG — Kirim makloon (spec §8.2)
        if (mk != null) { banner.show("clean".equals(res) ? Ui.TONE_OK : Ui.TONE_BAD, mk); if (fresh) sound("clean".equals(res) ? SOUND_DONE : SOUND_ERROR); return; }
        int miss = r.optInt("missing"), extra = r.optInt("extra");
        long at = Json.time(Json.str(r, "checked_at"));
        String when = at > 0 ? " (" + wib(at) + ")" : "";
        if ("clean".equals(res) || "override".equals(res)) {
            banner.show(Ui.TONE_OK, (isLoading() ? "Cek muat BERSIH" : "Selesai — BERSIH") + when + ". "
                    + (isLoading() ? "Roll boleh dikirim — lanjutkan pembuatan surat jalan di ERP." : "Hasil tercatat di ERP."));
            if (fresh) sound(SOUND_DONE);
        } else if ("with_issues".equals(res)) {
            String why = (miss > 0 ? miss + " roll kurang" : "") + (miss > 0 && extra > 0 ? ", " : "") + (extra > 0 ? extra + " roll asing" : "");
            banner.show(Ui.TONE_BAD, (isLoading() ? "Cek muat TIDAK BERSIH" : "Selesai — ADA MASALAH") + when + (why.isEmpty() ? "" : ": " + why) + ". "
                    + (isLoading() ? "Pengiriman diblokir — keluarkan roll asing / cari roll kurang, lalu tekan Ulang cek muat." : "Tindak lanjut di ERP."));
            if (fresh) sound(SOUND_ERROR);
        } else if ("manual_unverified".equals(res)) {
            banner.show(Ui.TONE_WARN, "Hasil hanya dari kode yang diketik manual — bukan bukti fisik. Ulang dengan memindai roll.");
            if (fresh) sound(SOUND_WARN);
        } else if ("simulated".equals(res)) {
            banner.show(Ui.TONE_WARN, "Hasil SIMULASI — bukan bukti fisik dan tidak membuka pengiriman.");
            if (fresh) sound(SOUND_WARN);
        } else {
            banner.show(Ui.TONE_OK, "Dokumen selesai" + when + ". Hasil tercatat di ERP.");
            if (fresh) sound(SOUND_DONE);
        }
    }

    /** U-14: buang bacaan yang BELUM terkirim (mis. setelah roll asing dikeluarkan dari truk), lalu pindai ulang. */
    private void resetReads() {
        if (last == null) return;
        int n = last.toSend.size() + last.labelsToSend.size();
        Ui.confirm(this, "Ulangi pindai?", n + " bacaan yang belum terkirim akan dihapus dari alat. Roll yang sudah terkirim tetap tercatat di ERP.\n\n"
                + "Setelah ini pindai ulang semua roll" + (isLoading() ? " di truk." : "."), "Hapus & ulangi", () -> {
            ScanController sc = app.scanner;
            app.radio.execute(() -> { sc.resetWindow(); runOnUiThread(() -> { dirty = true; saveDraft(); }); });
            labels.clear();
            warned.clear();
            foreign.clearReads();   // DS-FR4 — pengecualian yang ditolak ERP tetap diingat (sesi ERP masih menghitungnya)
            prevMissing = -1;
            banner.show(Ui.TONE_INFO, "Bacaan dihapus. Pindai ulang sekarang.");
        });
    }

    // ── keluarkan roll asing merah (K-RFID-12, spec §14 butir 3) ────────────
    private void onRowAction(Object o) {
        if (!(o instanceof Other)) return;
        Other x = (Other) o;
        if (x.type == Other.STRONG) askExclude(x.epc);
        else if (x.type == Other.EXCLUDED && foreign.undo(x.epc)) {
            dirty = true;
            saveDraft();
            banner.show(Ui.TONE_WARN, rollName(x.epc) + " kembali dihitung sebagai roll asing.");
        }
    }

    /** GRG — alasan "removed" di Kirim makloon = "Sudah dikembalikan / dikeluarkan dari truk"; jenis lain tetap. */
    private String reasonLabel(String code) { return target != null ? LoadTarget.reasonLabel(code) : ForeignReads.label(code); }

    private String rollName(String epc) {
        JSONObject id = idents.get(epc);
        String no = id != null && id.optBoolean("known") ? Json.str(id, "roll_no") : "";
        return no.isEmpty() ? "Roll …" + Epc.tail(epc) : no;
    }

    /**
     * Pemegang C5 mengecualikan satu bacaan merah yang belum terkirim: rollnya sudah dikeluarkan dari truk, bacaannya
     * nyasar (roll di sekitar, tidak dimuat), atau alasan lain + catatan. Bacaan itu tidak dihitung & tidak dikirim
     * sebagai muatan; dikirim sebagai {@code excluded_reads} dan tampil di hasil cek muat ERP (siapa, kapan, alasan).
     */
    private void askExclude(String epc) {
        String name = rollName(epc);
        LinearLayout box = Ui.dialogBox(this);
        Ui.muted(box, "Bacaan ini tidak dihitung sebagai roll asing dan tidak dikirim sebagai muatan. Alasannya tercatat di ERP untuk admin gudang.");
        RadioGroup group = new RadioGroup(this);
        group.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 2));
        for (String code : ForeignReads.REASONS) {
            RadioButton rb = new RadioButton(this);
            rb.setId(View.generateViewId());
            rb.setText(reasonLabel(code) + (ForeignReads.OTHER.equals(code) ? " (isi catatan)" : ""));
            rb.setTag(code);
            rb.setTextSize(15);
            rb.setTextColor(Ui.INK);
            rb.setMinHeight(Ui.dp(this, 44));
            group.addView(rb);
        }
        box.addView(group, Ui.fill());
        EditText note = Ui.field(box, "Catatan (wajib untuk Lainnya)", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        note.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(ForeignReads.MAX_NOTE)});
        android.app.AlertDialog d = new android.app.AlertDialog.Builder(this).setTitle("Keluarkan " + name + "?").setView(box)
                .setPositiveButton("Keluarkan", null).setNegativeButton("Batal", null).create();
        d.setOnShowListener(x -> d.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            RadioButton picked = group.findViewById(group.getCheckedRadioButtonId());
            String reason = picked == null ? null : (String) picked.getTag();
            String err = foreign.exclude(epc, app.scanner.aggregator().rssiMax(epc), reason, note.getText().toString(), System.currentTimeMillis());
            if (err != null) {
                if (ForeignReads.OTHER.equals(reason)) note.setError(err); else toast(err);
                return;
            }
            d.dismiss();
            dirty = true;
            saveDraft();
            banner.show(Ui.TONE_INFO, name + " dikeluarkan: " + reasonLabel(reason) + ". Tidak dihitung sebagai roll asing.");
        }));
        d.show();
    }

    /** Identitas roll asing dari ERP (maks 50 per panggilan, jeda 2,5 dtk) — U-13. */
    private void identifyExtras(List<String> extras) {
        long now = System.currentTimeMillis();
        if (identBusy || !app.online || now - lastIdent < 2500) return;
        List<String> want = new ArrayList<>();
        for (String e : extras) if (!idents.containsKey(e) && want.size() < 50) want.add(e);
        if (want.isEmpty()) return;
        identBusy = true;
        lastIdent = now;
        bg(() -> app.api.identify(want), res -> {
            identBusy = false;
            JSONArray a = res.optJSONArray("tags");
            for (int i = 0; a != null && i < a.length(); i++) { JSONObject o = a.optJSONObject(i); idents.put(Json.str(o, "epc"), o); }
            dirty = true;
        }, e -> identBusy = false);
    }

    // ── rak tujuan terima transfer (keputusan pemilik 7 Des: wajib, otomatis/manual, tahu penuh/tidak) ──
    private void buildBinCard(LinearLayout body) {
        // C5-RADAR (ulasan I2): kartu rak ringkas 48 dp (Ganti & pindai label tetap 44 dp).
        binCard = Ui.row(this);
        binCard.setBackground(Ui.round(this, Ui.CARD, 14, Ui.LINE, 1));
        binCard.setPadding(Ui.dp(this, 10), Ui.dp(this, 2), Ui.dp(this, 2), Ui.dp(this, 2));
        binCard.addView(Ui.iconTile(this, R.drawable.ic_pin, Ui.BRAND, Ui.BRAND_SOFT, 30, 16, 9));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 9), 0, Ui.dp(this, 4), 0);
        binText = Ui.plain(this, "Rak tujuan: memuat…", 14, Ui.INK, 800);
        binText.setSingleLine(true);
        binText.setEllipsize(TextUtils.TruncateAt.END);
        binSub = Ui.plain(this, "", 11, Ui.MUTED, 600);
        binSub.setSingleLine(true);
        binSub.setEllipsize(TextUtils.TruncateAt.END);
        tx.addView(binText);
        tx.addView(binSub);
        binCard.addView(tx, Ui.weight(1f));
        TextView change = Ui.plain(this, "Ganti", 14, Ui.BRAND, 800);
        change.setGravity(Gravity.CENTER);
        change.setPadding(Ui.dp(this, 10), 0, Ui.dp(this, 10), 0);
        change.setOnClickListener(v -> pickBin());
        binCard.addView(change, Ui.lp(-2, Ui.dp(this, 44)));
        View scan = Ui.squareIcon(binCard, R.drawable.ic_barcode, "Pindai label rak tujuan", v -> scanBinLabel());
        scan.setLayoutParams(Ui.lp(Ui.dp(this, 44), Ui.dp(this, 44)));
        LinearLayout.LayoutParams p = Ui.fill();
        p.setMargins(0, Ui.dp(this, 4), 0, 0);
        body.addView(binCard, p);
    }

    private String binKey() { return "bin." + kind.code + "." + docId; }

    private JSONObject binById(String id) {
        JSONArray b = snap == null ? null : snap.raw.optJSONArray("bins");
        for (int i = 0; b != null && i < b.length() && id != null && !id.isEmpty(); i++) if (id.equals(Json.str(b.optJSONObject(i), "id"))) return b.optJSONObject(i);
        return null;
    }

    /** Rak terpilih: pilihan operator; bila belum memilih → saran ERP pertama (otomatis). */
    private JSONObject chosenBin() {
        JSONObject b = binById(app.store.kv(binKey(), ""));
        if (b != null) return b;
        JSONArray rec = snap == null ? null : snap.raw.optJSONArray("recommended_bins");
        return rec != null && rec.length() > 0 ? binById(Json.str(rec.optJSONObject(0), "bin_id")) : null;
    }

    private String binIdForSend() {
        if (kind != TaskKind.TRANSFER_IN) return "";
        JSONObject b = chosenBin();
        return b == null ? "" : Json.str(b, "id");
    }

    /** Alasan tombol kirim dikunci untuk terima transfer (rak belum dipilih / penuh / tidak cukup); kosong = boleh. */
    private String binBlock(int incoming) {
        if (kind != TaskKind.TRANSFER_IN || incoming == 0) return "";
        JSONObject b = chosenBin();
        if (b == null) return "Pilih rak tujuan dulu";
        if (b.optBoolean("full")) return "Rak " + Json.str(b, "code") + " penuh";
        if (!b.isNull("free_rolls") && b.has("free_rolls") && b.optInt("free_rolls") < incoming) return "Rak hanya muat " + b.optInt("free_rolls") + " roll lagi";
        return "";
    }

    static String capText(JSONObject b) {
        int n = b.optInt("roll_count");
        boolean cap = !b.isNull("capacity_rolls") && b.optInt("capacity_rolls") > 0;
        if (b.optBoolean("full")) return "PENUH " + n + "/" + b.optInt("capacity_rolls") + " roll";
        return cap ? "isi " + n + "/" + b.optInt("capacity_rolls") + " roll · sisa " + b.optInt("free_rolls") : "isi " + n + " roll · tanpa batas";
    }

    private void updateBinCard() {
        JSONObject b = chosenBin();
        if (b == null) {
            binText.setText("Rak tujuan: belum dipilih");
            binText.setTextColor(Ui.WARN);
            binSub.setText("Wajib — pindai label rak atau tekan Ganti.");
            return;
        }
        boolean auto = binById(app.store.kv(binKey(), "")) == null;
        binText.setText("Rak tujuan: " + Json.str(b, "code"));
        binText.setTextColor(b.optBoolean("full") ? Ui.BAD : Ui.INK);
        binSub.setText(capText(b) + (auto ? " · otomatis (saran ERP)" : " · dipilih"));
    }

    private void pickBin() {
        JSONArray all = snap == null ? null : snap.raw.optJSONArray("bins");
        if (all == null || all.length() == 0) { banner.show(Ui.TONE_WARN, "ERP tidak mengirim daftar rak — muat ulang dokumen."); return; }
        List<JSONObject> order = new ArrayList<>();
        Set<String> seen = new HashSet<>(), rec = new HashSet<>();
        JSONArray r = snap.raw.optJSONArray("recommended_bins");
        for (int i = 0; r != null && i < r.length(); i++) {
            JSONObject b = binById(Json.str(r.optJSONObject(i), "bin_id"));
            if (b != null && seen.add(Json.str(b, "id"))) { order.add(b); rec.add(Json.str(b, "id")); }
        }
        for (int i = 0; i < all.length(); i++) if (seen.add(Json.str(all.optJSONObject(i), "id"))) order.add(all.optJSONObject(i));
        String[] items = new String[order.size()];
        for (int i = 0; i < items.length; i++) {
            JSONObject b = order.get(i);
            items[i] = (rec.contains(Json.str(b, "id")) ? "★ " : "") + Json.str(b, "code") + " — " + capText(b);
        }
        new android.app.AlertDialog.Builder(this).setTitle("Pilih rak tujuan (★ = saran ERP)").setItems(items, (d, w) -> chooseBin(order.get(w)))
                .setNegativeButton("Batal", null).show();
    }

    private void chooseBin(JSONObject b) {
        if (b.optBoolean("full")) { sound(SOUND_WARN); banner.show(Ui.TONE_WARN, "Rak " + Json.str(b, "code") + " penuh — pilih rak lain."); return; }
        app.store.set(binKey(), Json.str(b, "id"));
        sound(SOUND_OK);
        updateBinCard();
        dirty = true;
    }

    private void scanBinLabel() {
        C72HardwareAdapter hw = app.hardware;
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) {
                    hw.stopBarcode();
                    runOnUiThread(() -> {
                        String c = data == null ? "" : data.trim();
                        JSONArray all = snap == null ? null : snap.raw.optJSONArray("bins");
                        for (int i = 0; all != null && i < all.length(); i++) {
                            JSONObject b = all.optJSONObject(i);
                            if (Json.str(b, "code").equalsIgnoreCase(c) || Json.str(b, "id").equals(c)) { chooseBin(b); return; }
                        }
                        sound(SOUND_WARN);
                        banner.show(Ui.TONE_WARN, "Rak " + c + " tidak ada di gudang tujuan.");
                    });
                }
                public void onBarcodeError(String reason) { runOnUiThread(() -> banner.show(Ui.TONE_WARN, "Label rak tidak terbaca. Coba lagi.")); }
            });
            if (!ok || !hw.startBarcode()) runOnUiThread(() -> banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — tekan Ganti untuk memilih rak."));
        });
    }

    // ── potong sampel (identifikasi) ────────────────────────────────────────
    private void buildCutPanel(LinearLayout root) {
        LinearLayout c = Ui.card(this);
        root.addView(c);
        c.addView(Ui.plain(this, "Roll induk", 14, Ui.INK, 800));
        pickedView = Ui.body(c, "Pindai roll induk (tag terkuat / label).");
        lengthField = Ui.field(c, "Panjang yang dipotong", "", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        reasonField = Ui.field(c, "Alasan bila bukan roll saran FIFO", "", InputType.TYPE_CLASS_TEXT);
        Ui.button(c, "Potong sekarang (perlu sinyal)", true, v -> cut());
    }

    private String[] picked() {
        if (snap == null) return null;
        for (ReadAggregator.Tag t : app.scanner.aggregator().byStrength()) {
            Snapshot.Row r = snap.byEpc(t.epc);
            if (r != null) return new String[]{r.rollId, r.rollNo, t.epc, r.suggested ? "1" : "0"};
        }
        for (String l : labels) {
            Snapshot.Row r = snap.byLabel(l);
            if (r != null) return new String[]{r.rollId, r.rollNo, "", r.suggested ? "1" : "0"};
        }
        return null;
    }

    private void updatePicked() {
        JSONObject task = snap.task();
        if (lengthField.getText().length() == 0 && task != null) lengthField.setText(task.optString("quantity", ""));
        String[] p = picked();
        if (p == null) pickedView.setText("Pindai roll induk. Saran FIFO: " + (task == null ? "-" : Json.str(task, "suggested_roll_no")));
        else pickedView.setText("✓ Roll terpilih: " + p[1] + ("1".equals(p[3]) ? " (saran FIFO)" : " (bukan saran — isi alasan)"));
    }

    private void cut() {
        String[] p = picked();
        if (p == null) { banner.show(Ui.TONE_WARN, "Belum ada roll induk yang terbaca."); return; }
        Double len = Parse.decimal(lengthField.getText().toString());
        if (len == null || len <= 0) { banner.show(Ui.TONE_WARN, "Isi panjang yang dipotong (lebih dari 0)."); return; }
        String reason = reasonField.getText().toString().trim();
        String id = "k-" + Json.uuid();
        JSONObject body = Json.obj("client_request_id", id, "operator_session_id", app.opSessionId(), "user_id", app.userId(),
                "roll_id", p[0], "epc", p[2], "actual_length", len, "reason", reason);
        Ui.confirm(this, "Potong " + p[1], "Potong " + len + " dari roll " + p[1] + "?", "Potong", () -> bg(
                () -> app.api.call("POST", "/api/handheld/tasks/cutting/" + docId + "/cut", body, id, true), res -> {
                    if (!"accepted".equals(Json.str(res, "status"))) { Ui.alert(this, "Ditolak ERP", Json.str(res.optJSONObject("error"), "message")); return; }
                    JSONObject cut = res.optJSONObject("cut");
                    Ui.confirm(this, "Berhasil dipotong", "Roll potongan " + Json.str(cut, "child_roll_no") + " belum punya tag.\nTempel tag baru lalu tulis sekarang?",
                            "Tulis tag", () -> {
                                Intent i = new Intent(this, TagWriteActivity.class);
                                i.putExtra("code", Json.str(cut, "child_roll_id"));
                                startActivity(i);
                                finish();
                            });
                }, e -> Ui.alert(this, "Potong gagal", friendly(e))));
    }

    // ── daftar baris ────────────────────────────────────────────────────────
    /** Pil 36 dp di dalam target sentuh 48 dp. */
    private android.graphics.drawable.Drawable pillBg(int color) {
        int in = Ui.dp(this, 6);
        return new android.graphics.drawable.InsetDrawable(Ui.round(this, color, 999, 0, 0), 0, in, 0, in);
    }

    private final class RowsAdapter extends BaseAdapter {
        final List<Object> items = new ArrayList<>();

        void rebuild() {
            items.clear();
            int n = 0;
            if (last != null) {
                // Roll asing merah (dihitung) dulu, lalu yang dikeluarkan operator, lalu roll di sekitar (abu-abu).
                if (filterIdx == F_EXTRA && split != null) {
                    for (String e : split.strong) items.add(new Other(e, Other.STRONG));
                    for (String e : split.excluded) items.add(new Other(e, Other.EXCLUDED));
                    for (String e : split.nearby) items.add(new Other(e, Other.NEARBY));
                }
                for (DocMatcher.RowView v : last.rows) {
                    boolean miss = v.status == DocMatcher.Status.MISSING, bad = v.status == DocMatcher.Status.CONFLICT;
                    if ((filterIdx == F_MISSING && miss) || (filterIdx == F_CONFLICT && bad) || (filterIdx == F_DONE && !miss && !bad)) items.add(v);
                }
                if (filterIdx == F_MISSING) items.addAll(looseUntagged);
                n = items.size();
            }
            String[] heads = {"Belum terbaca", "Sudah terbaca", isLoading() ? "Roll asing · bukan milik SO ini" : "Tag lain · bukan dokumen ini", "Bermasalah"};
            String[] empties = {"Semua roll sudah terbaca.", "Belum ada roll yang terbaca.",
                    isLoading() ? "Tidak ada roll asing. Bagus." : "Tidak ada tag lain yang terbaca.", "Tidak ada masalah."};
            if (filterIdx == F_EXTRA && split != null && isLoading()) {
                listHead.setText((target != null ? LoadTarget.foreignHead(split.strong.size()) : "Roll asing (" + split.strong.size() + ")")   // GRG
                        + (split.excluded.isEmpty() ? "" : " · " + split.excluded.size() + " dikeluarkan")
                        + (split.nearby.isEmpty() ? "" : " · " + split.nearby.size() + " di sekitar"));
            } else listHead.setText(heads[filterIdx] + " (" + n + ")");
            listEmpty.setText(last == null ? "Memuat daftar roll…" : empties[filterIdx]);
            notifyDataSetChanged();
        }

        @Override public int getCount() { return items.size(); }
        @Override public Object getItem(int i) { return items.get(i); }
        @Override public long getItemId(int i) { return i; }

        @Override
        public View getView(int i, View convert, ViewGroup parent) {
            RowHolder h = convert != null && convert.getTag() instanceof RowHolder ? (RowHolder) convert.getTag() : new RowHolder(parent);
            h.bind(items.get(i));
            return h.view;
        }
    }

    /**
     * Baris roll RINGKAS (C5-RADAR, pemilik 19 Des: "perbanyak misalkan 5"): baris utama tebal nomor roll · Lot · panjang,
     * baris kecil kain · rak, status kecil di kanan (roll belum terbaca: tombol Cari). Tinggi 48 dp (+ garis 1 dp);
     * catatan (belum bertag, ditolak ERP, roll asing) menambah satu baris hanya bila ada.
     */
    private final class RowHolder {
        final LinearLayout view;
        final FrameLayout tile;
        final ImageView icon;
        final TextView title, sub, note, find, act, status;
        Object item;

        RowHolder(ViewGroup parent) {
            view = Ui.row(ScanActivity.this);
            view.setPadding(Ui.dp(ScanActivity.this, 10), 0, Ui.dp(ScanActivity.this, 4), 0);
            view.setMinimumHeight(Ui.dp(ScanActivity.this, 48));
            tile = Ui.iconTile(ScanActivity.this, R.drawable.ic_radio, Ui.MUTED, Ui.GREY_SOFT, 30, 16, 9);
            icon = (ImageView) tile.getChildAt(0);
            view.addView(tile);
            LinearLayout tx = Ui.col(ScanActivity.this);
            tx.setPadding(Ui.dp(ScanActivity.this, 9), 0, Ui.dp(ScanActivity.this, 6), 0);
            title = Ui.plain(ScanActivity.this, "", 14, Ui.INK, 500);
            title.setSingleLine(true);
            title.setEllipsize(TextUtils.TruncateAt.END);
            sub = Ui.plain(ScanActivity.this, "", 11, Ui.MUTED, 500);
            sub.setSingleLine(true);
            sub.setEllipsize(TextUtils.TruncateAt.END);
            note = Ui.plain(ScanActivity.this, "", 11, Ui.BAD, 700);
            tx.addView(title);
            tx.addView(sub);
            tx.addView(note);
            view.addView(tx, Ui.weight(1f));
            status = Ui.plain(ScanActivity.this, "", 11, Ui.MUTED, 700);
            status.setSingleLine(true);
            status.setPadding(Ui.dp(ScanActivity.this, 4), 0, Ui.dp(ScanActivity.this, 6), 0);
            view.addView(status, Ui.wrap());
            status.setVisibility(View.GONE);
            // Tombol baris kedua: "Keluarkan" (roll asing merah, cek muat) / "Batalkan" (bacaan yang dikeluarkan).
            act = Ui.plain(ScanActivity.this, "Keluarkan", 13, Ui.BAD, 800);
            act.setGravity(Gravity.CENTER);
            act.setPadding(Ui.dp(ScanActivity.this, 12), 0, Ui.dp(ScanActivity.this, 12), 0);
            act.setFocusable(false);
            act.setOnClickListener(v -> onRowAction(item));
            // Target sentuh 48 dp = tinggi baris (ulasan M4); pil yang terlihat 36 dp (latar disisipkan 6 dp atas/bawah).
            LinearLayout.LayoutParams ap = Ui.lp(-2, Ui.dp(ScanActivity.this, 48));
            ap.setMargins(0, 0, Ui.dp(ScanActivity.this, 4), 0);
            view.addView(act, ap);
            act.setVisibility(View.GONE);
            find = Ui.plain(ScanActivity.this, "Cari", 13, Ui.BRAND, 800);
            find.setGravity(Gravity.CENTER);
            find.setBackground(pillBg(Ui.BRAND_SOFT));
            find.setPadding(Ui.dp(ScanActivity.this, 14), 0, Ui.dp(ScanActivity.this, 14), 0);
            find.setCompoundDrawablePadding(Ui.dp(ScanActivity.this, 5));
            android.graphics.drawable.Drawable d = getDrawable(R.drawable.ic_locate);
            if (d != null) {
                d = d.mutate();
                d.setBounds(0, 0, Ui.dp(ScanActivity.this, 16), Ui.dp(ScanActivity.this, 16));
                d.setTint(Ui.BRAND);
                find.setCompoundDrawables(d, null, null, null);
            }
            find.setFocusable(false);
            find.setOnClickListener(v -> locate(item));
            view.addView(find, Ui.lp(-2, Ui.dp(ScanActivity.this, 48)));
            view.setTag(this);
        }

        void statusTone(String text, int fg) {
            status.setText(text);
            status.setTextColor(fg);
            status.setVisibility(text.isEmpty() ? View.GONE : View.VISIBLE);
        }

        /** Tag bukan dokumen ini: merah "roll asing" saat cek muat, kuning "tag lain" di tugas lain. */
        void bindForeign(String e) {
            JSONObject id = idents.get(e);
            boolean bad = isLoading();
            tone(bad ? R.drawable.ic_alert : R.drawable.ic_tag, bad ? Ui.BAD : Ui.WARN, bad ? Ui.BAD_SOFT : Ui.WARN_SOFT);
            if (id != null && id.optBoolean("known")) {
                String no = Json.str(id, "roll_no"), so = Json.str(id, "reserved_so"), bin = Json.str(id, "bin_code"), wh = Json.str(id, "warehouse_name");
                title.setText((no.isEmpty() ? "Roll tanpa nomor" : no) + (bad ? " · roll asing" : " · bukan dokumen ini"));
                sub.setText(Json.str(id, "product_name") + (!so.isEmpty() ? " · milik " + so : !bin.isEmpty() ? " · Rak " + bin : !wh.isEmpty() ? " · " + wh : ""));
            } else {
                title.setText(id != null ? (bad ? "Tag asing · tidak terdaftar di ERP" : "Tag tidak terdaftar di ERP") : (bad ? "Roll asing" : "Tag bukan dokumen ini"));
                sub.setText(Epc.display(e));
            }
            find.setVisibility(View.VISIBLE);
        }

        void tone(int res, int fg, int bg) {
            icon.setImageResource(res);
            icon.setColorFilter(fg, android.graphics.PorterDuff.Mode.SRC_IN);
            tile.setBackground(Ui.round(ScanActivity.this, bg, 10, 0, 0));
        }

        void actTone(String text, int fg, int bg) {
            act.setText(text);
            act.setTextColor(fg);
            act.setBackground(pillBg(bg));
            act.setVisibility(View.VISIBLE);
        }

        /** Roll asing merah / dikeluarkan / roll di sekitar (cek muat K-RFID-12). */
        void bindOther(Other x) {
            String e = x.epc;
            JSONObject id = idents.get(e);
            boolean known = id != null && id.optBoolean("known");
            String no = known ? Json.str(id, "roll_no") : "";
            if (x.type == Other.NEARBY) {
                tone(R.drawable.ic_radio, Ui.MUTED, Ui.GREY_SOFT);
                title.setTextColor(Ui.MUTED);
                title.setText("Roll di sekitar" + (no.isEmpty() ? "" : " · " + no));
                sub.setText("Sinyal lemah " + ForeignReads.dbm(app.scanner.aggregator().rssiMax(e)) + " — tidak dihitung, tidak memblokir");
                find.setVisibility(View.VISIBLE);
                return;
            }
            if (x.type == Other.EXCLUDED) {
                ForeignReads.Excluded ex = foreign.get(e);
                boolean sent = foreign.excludedSent(e);
                tone(R.drawable.ic_x_circle, Ui.MUTED, Ui.GREY_SOFT);
                title.setTextColor(Ui.MUTED);
                title.setText((no.isEmpty() ? "Roll asing" : no) + " · dikeluarkan");
                sub.setText(ex == null ? Epc.display(e) : reasonLabel(ex.reason) + (ex.note.isEmpty() ? "" : ": " + ex.note));
                // DS-FR4 — pengecualian yang ditolak ERP tidak lagi di sini: barisnya kembali merah (lihat di bawah).
                note.setText(sent ? "Tercatat di ERP — tidak dihitung roll asing" : "Tidak dihitung roll asing · alasan ikut terkirim");
                note.setTextColor(Ui.MUTED);
                note.setVisibility(View.VISIBLE);
                if (!sent && !LastScan.finished(snap)) actTone("Batalkan", Ui.BRAND, Ui.BRAND_SOFT);
                find.setVisibility(View.GONE);
                return;
            }
            bindForeign(e);
            // Keluarkan hanya untuk bacaan merah yang BELUM terkirim, selama sesi cek muat berjalan, dan hanya bila ERP
            // mencatat bukti radio (ulasan akhir I3a — ERP lama membuang excluded_reads diam-diam).
            if (isLoading() && sr.evidence() && !LastScan.finished(snap) && sendEpcs.contains(e)) {
                actTone("Keluarkan", Ui.BAD, Ui.BAD_SOFT);
                String rejected = foreign.rejectedExclusionNote(e);   // DS-FR4 — pengecualiannya ditolak ERP → merah lagi
                if (rejected != null) {
                    note.setText("Ditolak ERP: " + rejected + " Dihitung roll asing — Keluarkan lagi dengan alasan yang benar.");
                    note.setTextColor(Ui.BAD);
                    note.setVisibility(View.VISIBLE);
                }
            } else if (isLoading() && !sendEpcs.contains(e)) {
                note.setText("Sudah terkirim ke ERP sebagai roll asing");
                note.setTextColor(Ui.MUTED);
                note.setVisibility(View.VISIBLE);
            }
            if (target != null) {   // GRG — roll bukan daftar kirim: KEMBALIKAN ke rak (spec §8.2), catatan yang ada tetap
                note.setText(LoadTarget.foreignNote(note.getVisibility() == View.VISIBLE ? note.getText().toString() : ""));
                note.setTextColor(Ui.BAD);
                note.setVisibility(View.VISIBLE);
            }
        }

        void bind(Object o) {
            item = o;
            note.setVisibility(View.GONE);
            act.setVisibility(View.GONE);
            status.setVisibility(View.GONE);
            sub.setVisibility(View.VISIBLE);
            title.setTextColor(Ui.INK);
            title.setTypeface(Ui.font(800));
            if (o instanceof Other) { bindOther((Other) o); return; }
            if (o instanceof String) {
                bindForeign((String) o);
            } else if (o instanceof DocMatcher.RowView) {
                DocMatcher.RowView v = (DocMatcher.RowView) o;
                Snapshot.Row r = v.row;
                // Baris utama: nomor roll TEBAL · Lot · panjang; sisanya normal (C5-RADAR baris ringkas).
                android.text.SpannableString main = new android.text.SpannableString(RollLine.main(r.rollNo, r.epc, r.lot, r.qty, r.unit));
                main.setSpan(new android.text.style.StyleSpan(android.graphics.Typeface.BOLD), 0, RollLine.headLength(r.rollNo, r.epc),
                        android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                title.setTypeface(Ui.font(500));
                title.setText(main);
                String detail = RollLine.detail(r.suggested, r.productName, r.sku, r.binCode);
                sub.setText(detail);
                sub.setVisibility(detail.isEmpty() ? View.GONE : View.VISIBLE);
                boolean noTag = r.epc.isEmpty() || untaggedNos.contains(r.rollNo.trim().toUpperCase(java.util.Locale.ROOT));
                String st = RollLine.status(v.status);
                switch (v.status) {
                    case MISSING:
                        tone(noTag ? R.drawable.ic_tag : R.drawable.ic_radio, Ui.MUTED, Ui.GREY_SOFT);
                        if (noTag) { note.setText("Belum bertag — pindai label barcodenya"); note.setTextColor(Ui.WARN); note.setVisibility(View.VISIBLE); }
                        break;
                    case READ: tone(R.drawable.ic_check_circle, Ui.OK, Ui.OK_SOFT); statusTone(st, Ui.OK); break;
                    case QUEUED: tone(R.drawable.ic_upload, Ui.BRAND, Ui.BRAND_SOFT); statusTone(st, Ui.BRAND); break;
                    case DONE: tone(R.drawable.ic_check_circle, Ui.OK, Ui.OK_SOFT); statusTone(st, Ui.OK); break;
                    default: tone(R.drawable.ic_alert, Ui.BAD, Ui.BAD_SOFT); statusTone(st, Ui.BAD); break;
                }
                if (!v.note.isEmpty()) { note.setText(v.note); note.setTextColor(Ui.BAD); note.setVisibility(View.VISIBLE); }
                find.setVisibility(v.status == DocMatcher.Status.MISSING && !r.epc.isEmpty() ? View.VISIBLE : View.GONE);
            } else {
                JSONObject u = (JSONObject) o;
                tone(R.drawable.ic_tag, Ui.MUTED, Ui.GREY_SOFT);
                title.setText(Json.str(u, "roll_no") + " · tanpa tag");
                sub.setText(u.optBoolean("resolved") ? "Pengecualian sudah tercatat" : "Pindai label barcodenya (tombol di kiri bawah)");
                String reason = Json.str(u, "reason");
                if (!reason.isEmpty()) { note.setText(reason); note.setTextColor(Ui.MUTED); note.setVisibility(View.VISIBLE); }
                find.setVisibility(View.GONE);
            }
        }
    }
}
