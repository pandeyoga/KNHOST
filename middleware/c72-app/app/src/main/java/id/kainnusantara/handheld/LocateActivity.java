package id.kainnusantara.handheld;

import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.util.Collections;

import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Epc;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.LocateMeter;
import id.kainnusantara.handheld.core.Parse;
import id.kainnusantara.handheld.core.RadarModel;
import id.kainnusantara.handheld.core.ScanController;

/**
 * Cari roll: RADAR (C5-RADAR 0.4.0-lab) — titik roll di arah relatif terhadap depan C5 (radar SDK Chainway
 * {@code startRadarLocation}: arah hadap alat + sudut tag), makin kuat makin ke tengah, + angka kekuatan KECIL + petunjuk
 * "Roll di depan/kiri/kanan" + bunyi makin rapat. Bukan jarak/posisi rak (spesifikasi Kubus 02 §2.1).
 * Radar ditolak SDK / TANPA ARAH HADAP sama sekali {@link RadarModel#DEFAULT_FALLBACK_MS} (alat tidak mendukung radar)
 * → cara lama untuk layar ini: {@code startLocation} SDK bila profil mengizinkan, cadangan RSSI pindai terfilter; radar
 * tinggal cincin kekuatan (tanpa titik arah). Arah hadap ada tetapi tag belum terbaca = roll belum terjangkau → tetap
 * radar ("Belum ada bacaan …"). Gagal mulai SEMENTARA (SDK lambat) → cara lama untuk tahan-picu ini saja (ulasan I1).
 * Kekuatan &gt; 60: sudut dari SDK tidak berarah → titik di tengah, "Sangat dekat — sapu pelan …" (ulasan I3).
 * Sasaran = roll dari layar Pindai (nomor, kain, rak tampil), atau ketik nomor roll / kode tag.
 * Tombol picu: tahan = cari, lepas = berhenti (profil "tahan"), atau tekan untuk mulai/berhenti.
 * <p>K-RFID-13 (spec §14 butir 4): sepeka mungkin — daya cari {@code locate_power_dbm} profil (bawaan 30 dBm, maks. C5)
 * dan penunjuk ditahan {@code locate_hold_ms} (bawaan 3000 ms). Selesai/keluar/galat → daya normal profil.
 */
public final class LocateActivity extends BaseActivity {
    static final String MSG_NO_RADAR = "Radar arah tidak tersedia di alat ini — memakai kekuatan sinyal saja";
    static final String MSG_TEMP = "Radar belum bisa dimulai — sementara memakai kekuatan sinyal. Tahan picu lagi untuk mencoba radar.";
    static final String MSG_TIP = "Putar C5 pelan-pelan, ikuti titik di radar. Bunyi makin cepat = makin dekat.";
    static final String MSG_MANUAL = "Memakai kekuatan sinyal saja (dipilih). Ketuk \u201cCoba radar lagi\u201d untuk kembali ke radar.";
    static final String LINK_OLD = "Pakai kekuatan sinyal saja", LINK_RADAR = "Coba radar lagi";
    private EditText target;
    private TextView trend, tagLine;
    private RadarView radar;
    private Ui.Banner tip;
    private Ui.Action run;
    private volatile boolean active;
    /** Nomor pencarian: tugas radio lama berhenti walau picu ditekan lagi sebelum ia sempat melihat {@code active=false}. */
    private volatile int searchSeq;
    /** true = radar SDK (titik arah); false = cara lama (kekuatan saja). Ditulis utas radio, dibaca tick (UI). */
    private volatile boolean radarMode;
    /** Alat tidak mendukung radar (start ditolak / tanpa arah hadap) → pencarian berikutnya di layar ini langsung cara lama. */
    private volatile boolean radarSkip;
    /** Staf memilih cara lama lewat tautan (ulasan ulang N4): radar alat tidak membaca tag → tidak terjebak "Belum ada bacaan". */
    private volatile boolean manualOld;
    private TextView modeLink;
    /** Layar sudah dihancurkan: callback radar yang masih datang diabaikan. */
    private volatile boolean destroyed;
    /** Nomor permintaan cari-nomor-roll ke ERP (ulasan M7): jawaban yang datang sesudah picu dilepas/layar dijeda diabaikan. */
    private int lookupSeq;
    /** Dibuat di onCreate: jeda tahan dari profil ({@code app} belum ada saat field diinisialisasi). */
    private LocateMeter meter = new LocateMeter(0.35);
    private RadarModel model = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
    private long lastBeep;
    private final int[] history = new int[16];
    private int histPos;
    private final Runnable tick = new Runnable() {
        public void run() {
            if (isFinishing() || isDestroyed()) return;
            long now = System.currentTimeMillis();
            boolean rm = radarMode;
            int v = rm ? model.value(now) : meter.value(now);
            if (rm && model.close(now)) radar.render(0.0, 0, Collections.<double[]>emptyList(), v, true);   // dekat: titik di tengah
            else if (rm) radar.render(model.relativeBearing(now), model.radiusFraction(now), model.trail(now), v, true);
            else radar.render(null, 1 - v / 100.0, Collections.<double[]>emptyList(), v, false);
            show(v, rm ? model.hint(now) : null);
            long iv = LocateMeter.beepIntervalMs(v);
            if (active && iv > 0 && now - lastBeep > iv) { tick(); lastBeep = now; }
            if (active) app.main.postDelayed(this, 100);
        }
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        meter = new LocateMeter(0.35, app.profile.locateHoldMs);
        model = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS, app.profile.locateHoldMs);
        String from = getIntent().getStringExtra("from"), rollNo = getIntent().getStringExtra("roll_no"), epc0 = getIntent().getStringExtra("epc");
        tagLine = Ui.plain(this, tagText(Epc.canonical(epc0)), 12, Ui.MUTED, 600);
        LinearLayout root = Ui.screen(this);
        Ui.Bar head = Ui.subHead(this, root, "Cari roll", from == null || from.trim().isEmpty() ? "Arahkan alat ke rak untuk mencari" : "untuk " + from.trim());
        // ADAPTASI P3 (0.5.0-lab) — hasil Cari roll → Info roll (data, riwayat, dokumen, ubah data, cetak ulang label).
        TextView info = Ui.plain(this, "Info", 14, Ui.BRAND, 800);
        info.setGravity(Gravity.CENTER);
        info.setPadding(Ui.dp(this, 14), 0, Ui.dp(this, 14), 0);
        int in = Ui.dp(this, 6);
        info.setBackground(new android.graphics.drawable.InsetDrawable(Ui.round(this, Ui.BRAND_SOFT, 999, 0, 0), 0, in, 0, in));
        info.setContentDescription("Info roll");
        info.setOnClickListener(v -> openInfo());
        head.view.addView(info, Ui.lp(ViewGroup.LayoutParams.WRAP_CONTENT, Ui.dp(this, 48)));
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
            tx.addView(tagLine);   // ulasan M8: akhir kode tag di kartu roll (tidak tergeser ke bawah layar)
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
        gauge.setPadding(Ui.dp(this, 12), Ui.dp(this, 12), Ui.dp(this, 12), Ui.dp(this, 12));
        body.addView(gauge);
        TextView frontCap = Ui.plain(this, "Depan C5", 11, Ui.BRAND, 800);
        frontCap.setGravity(Gravity.CENTER);
        gauge.addView(frontCap, Ui.wrap());
        radar = new RadarView(this);
        gauge.addView(radar, Ui.lp(Ui.dp(this, 180), Ui.dp(this, 180)));
        radar.render(null, 1, null, 0, true);
        trend = Ui.plain(this, "Belum mencari", 16, Ui.MUTED, 800);
        trend.setGravity(Gravity.CENTER);
        trend.setPadding(Ui.dp(this, 16), Ui.dp(this, 8), Ui.dp(this, 16), Ui.dp(this, 8));
        LinearLayout.LayoutParams tp = Ui.wrap();
        tp.setMargins(0, Ui.dp(this, 6), 0, 0);
        gauge.addView(trend, tp);
        trendTone(Ui.MUTED, Ui.GREY_SOFT, 0);
        // Ulasan ulang N4: pindah manual radar ⇄ kekuatan sinyal saja (target sentuh 44 dp).
        modeLink = Ui.plain(this, LINK_OLD, 13, Ui.BRAND, 800);
        modeLink.setGravity(Gravity.CENTER);
        modeLink.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 12), 0);
        modeLink.setOnClickListener(v -> switchMode());
        gauge.addView(modeLink, Ui.lp(ViewGroup.LayoutParams.WRAP_CONTENT, Ui.dp(this, 44)));
        if (tagLine.getParent() == null) {   // ketik manual (tanpa kartu roll): akhir kode tag di bawah petunjuk
            tagLine.setGravity(Gravity.CENTER);
            tagLine.setPadding(0, Ui.dp(this, 6), 0, 0);
            gauge.addView(tagLine, Ui.wrap());
        }

        tip = Ui.banner(body);
        tip.show(Ui.TONE_INFO, MSG_TIP);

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
    protected void onProfileChanged() {
        if (active) return;
        meter = new LocateMeter(0.35, app.profile.locateHoldMs);
        model = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS, app.profile.locateHoldMs);
    }

    @Override boolean usesTrigger() { return true; }
    @Override void onTriggerDown() { if (app.profile.triggerHold) { if (!active) resolveAndStart(); } else toggle(); }
    @Override void onTriggerUp() { if (app.profile.triggerHold) stopLocate(); }

    @Override
    protected void onPause() {
        stopLocate();   // utas radio melihat active=false ≤ 100 ms → stopRadar/stopLocate/stopInventory + daya normal
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        active = false;
        searchSeq++;
        app.main.removeCallbacks(tick);
        super.onDestroy();
    }

    private static String tagText(String epc) { return epc == null ? "" : "Tag " + Epc.tail(epc); }

    /**
     * ADAPTASI P3 — Info roll untuk sasaran layar ini: id roll dari layar pindai, selain itu nomor roll / kode tag di isian
     * (lookup ERP di layar Info). Pencarian yang berjalan dihentikan dulu (radio dilepas sebelum layar Info membaca tag).
     */
    private void openInfo() {
        Intent i = new Intent(this, RollInfoActivity.class);
        String rollId = getIntent().getStringExtra("roll_id"), t = target.getText().toString().trim();
        if (rollId != null && !rollId.trim().isEmpty()) i.putExtra("roll_id", rollId.trim());
        else if (!t.isEmpty()) i.putExtra("code", t);
        else { target.requestFocus(); toast("Isi nomor roll atau kode tag dulu."); return; }
        if (active) stopLocate();
        startActivity(i);
    }

    private void toggle() { if (active) stopLocate(); else resolveAndStart(); }

    private void resolveAndStart() {
        String t = target.getText().toString().trim();
        String epc = Epc.canonical(t);
        if (epc != null) { startLocate(epc); return; }
        if (t.isEmpty()) { target.requestFocus(); toast("Isi nomor roll atau kode tag dulu."); return; }
        final int req = ++lookupSeq;
        bg(() -> app.api.lookup(t), res -> {
            JSONObject tag = res.optJSONObject("tag");
            String e = tag == null ? null : Epc.canonical(Json.str(tag, "epc"));
            if (e == null) { toast("Roll ini belum punya tag aktif."); return; }
            target.setText(e);
            // Ulasan M7: picu sudah dilepas / layar dijeda / diminta ulang selama menunggu ERP → jangan mulai radio.
            if (req != lookupSeq || isDestroyed() || active) return;
            startLocate(e);
        }, ex -> toast("Mencari nomor roll perlu sinyal ke ERP. " + friendly(ex)));
    }

    private static final int RADIO_NONE = 0, RADIO_RADAR = 1, RADIO_SDK_LOCATE = 2, RADIO_INVENTORY = 3;

    /** Jalankan pada utas UI hanya bila layar masih hidup (callback/tugas radio bisa datang saat layar ditutup). */
    private void onUi(Runnable r) { runOnUiThread(() -> { if (!isFinishing() && !isDestroyed()) r.run(); }); }

    private void startLocate(String epc) {
        ScanController sc = app.scanner;
        active = true;
        final int seq = ++searchSeq;
        final boolean tryRadar = !radarSkip && !manualOld;
        radarMode = tryRadar;
        paintModeLink();
        java.util.Arrays.fill(history, 0);
        tagLine.setText(tagText(epc));
        run.set(R.drawable.ic_stop, "Berhenti").tone(Ui.BAD, Color.WHITE, 0);
        tip.show(tryRadar ? Ui.TONE_INFO : Ui.TONE_WARN, tryRadar ? MSG_TIP : manualOld ? MSG_MANUAL : MSG_NO_RADAR);
        app.main.removeCallbacks(tick);
        app.main.post(tick);
        final LocateMeter m = meter;
        final RadarModel rm = model;
        final C72HardwareAdapter hw = app.hardware;
        app.radio.execute(() -> {
            if (!sc.acquire(ScanController.Mode.LOCATING)) { onUi(() -> { toast("Radio sedang dipakai layar lain."); stopUi(); }); return; }
            int radio = RADIO_NONE;
            try {
                if (!active || seq != searchSeq) return;
                // Daya dipasang SEBELUM cari dimulai (tidak pernah saat radio berjalan).
                hw.setPower(app.profile.locatePowerDbm);
                rm.start(System.currentTimeMillis());
                boolean radarOn = false;
                if (tryRadar) {
                    // Callback radar dari utas SDK/sensor/UI: hanya menyalin angka ke model (UI membaca model di tick);
                    // pencarian lama / layar yang sudah ditutup diabaikan.
                    try {
                        radarOn = hw.startRadar(epc, new C72HardwareAdapter.RadarListener() {
                            @Override public void onHeading(int deg) { if (!destroyed && seq == searchSeq) rm.onHeading(deg, System.currentTimeMillis()); }
                            @Override public void onTag(int angleDeg, int v) { if (!destroyed && seq == searchSeq) rm.onTag(angleDeg, v, System.currentTimeMillis()); }
                        });
                        if (!radarOn) { radarSkip = true; onUi(() -> { tip.show(Ui.TONE_WARN, MSG_NO_RADAR); paintModeLink(); }); }   // SDK menolak: alat
                    } catch (RuntimeException ex) {   // sementara (SDK lambat menjawab): tahan-picu berikutnya mencoba radar lagi
                        onUi(() -> tip.show(Ui.TONE_WARN, MSG_TEMP));
                    }
                }
                if (radarOn) radio = RADIO_RADAR;
                else { radarMode = false; radio = startOld(hw, epc, m); }
                while (active && seq == searchSeq) {
                    try { Thread.sleep(100); } catch (InterruptedException ie) { break; }
                    long now = System.currentTimeMillis();
                    // Tanpa arah hadap sama sekali = radar/kompas alat tidak jalan → cara lama untuk layar ini. Arah hadap ada
                    // tetapi tag belum terbaca = roll belum terjangkau → TETAP radar (petunjuk "Belum ada bacaan …").
                    if (radio == RADIO_RADAR && rm.shouldFallback(now)) {
                        try { hw.stopRadar(); } catch (RuntimeException ignored) { }
                        radio = RADIO_NONE;
                        radarMode = false;
                        radarSkip = true;
                        onUi(() -> { tip.show(Ui.TONE_WARN, MSG_NO_RADAR); paintModeLink(); });
                        radio = startOld(hw, epc, m);
                    }
                }
            } catch (RuntimeException ex) {
                onUi(() -> { toast("Cari roll berhenti: radio galat."); stopUi(); });
            } finally {
                // Selalu: hentikan radio, kembalikan daya NORMAL profil (bukan daya sebelum cari), lepas radio.
                try {
                    if (radio == RADIO_RADAR) hw.stopRadar();
                    else if (radio == RADIO_SDK_LOCATE) hw.stopLocate();
                    else if (radio == RADIO_INVENTORY) hw.stopInventory();
                }
                catch (RuntimeException ignored) { }
                finally {
                    try { hw.setPower(app.profile.powerDbm); }
                    catch (RuntimeException ignored) { }
                    finally { sc.release(ScanController.Mode.LOCATING); }
                }
            }
        });
    }

    /** Cara lama (utas radio): {@code startLocation} SDK bila profil mengizinkan, cadangan pindai terfilter (RSSI → 0–100). */
    private int startOld(C72HardwareAdapter hw, String epc, LocateMeter m) {
        if (app.profile.useSdkLocate && hw.startLocate(epc, (v, valid) -> m.offer(v, valid, System.currentTimeMillis()))) return RADIO_SDK_LOCATE;
        hw.beginInventory((e, tid, rssi, mono, wall) -> {
            if (epc.equals(Epc.normalizeRead(e))) m.offer(LocateMeter.fromRssi(Parse.rssi(rssi)), true, System.currentTimeMillis());
        });
        return RADIO_INVENTORY;
    }

    private void stopLocate() { lookupSeq++; active = false; stopUi(); }

    /** Tautan sesuai pencarian BERIKUTNYA: radar → "Pakai kekuatan sinyal saja"; cara lama → "Coba radar lagi". */
    private void paintModeLink() {
        if (modeLink == null) return;
        boolean radarNext = !radarSkip && !manualOld;
        modeLink.setText(radarNext ? LINK_OLD : LINK_RADAR);
        modeLink.setContentDescription(radarNext ? "Pakai kekuatan sinyal saja, tanpa radar arah" : "Coba radar arah lagi");
    }

    /**
     * Ulasan ulang N4: staf beralih manual. "Pakai kekuatan sinyal saja" → cara lama untuk layar ini; "Coba radar lagi" →
     * hapus pilihan manual DAN tanda "alat tidak mendukung" (ulasan ulang N3: false sementara dari SDK). Sedang mencari →
     * pencarian dimulai ulang dengan cara yang baru (nomor pencarian menghentikan tugas radio lama lebih dulu).
     */
    private void switchMode() {
        boolean radarNext = !radarSkip && !manualOld;
        if (radarNext) manualOld = true;
        else { manualOld = false; radarSkip = false; }
        paintModeLink();
        if (active) { stopLocate(); resolveAndStart(); }
        else tip.show(manualOld ? Ui.TONE_WARN : Ui.TONE_INFO, manualOld ? MSG_MANUAL : MSG_TIP);
    }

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

    /** {@code hint} = petunjuk arah radar (null = cara lama: petunjuk makin dekat/menjauh dari riwayat angka). */
    private void show(int v, String hint) {
        int past = history[histPos];
        history[histPos] = v;
        histPos = (histPos + 1) % history.length;
        if (!active) { trend.setText("Belum mencari"); trendTone(Ui.MUTED, Ui.GREY_SOFT, 0); return; }
        if (hint != null) {
            if (RadarModel.HINT_CLOSE.equals(hint)) {   // dekat: arah tidak berarti — kekuatan yang memandu
                if (v - past >= 6) { trend.setText("Sangat dekat — makin kuat, terus ke arah ini"); trendTone(Ui.OK, Ui.OK_SOFT, R.drawable.ic_arrow_up); }
                else if (past - v >= 6) { trend.setText("Sangat dekat — melemah, sapu balik pelan"); trendTone(Ui.WARN, Ui.WARN_SOFT, R.drawable.ic_arrow_down); }
                else { trend.setText(hint); trendTone(Ui.OK, Ui.OK_SOFT, R.drawable.ic_check_circle); }
            }
            else if (RadarModel.HINT_TURN.equals(hint) || RadarModel.HINT_NO_READ.equals(hint)) { trend.setText(hint); trendTone(Ui.MUTED, Ui.GREY_SOFT, R.drawable.ic_radio); }
            else if (hint.endsWith("depan")) { trend.setText(hint + ", terus maju"); trendTone(Ui.OK, Ui.OK_SOFT, R.drawable.ic_arrow_up); }
            else { trend.setText(hint + ", putar ke sana"); trendTone(Ui.BRAND, Ui.BRAND_SOFT, R.drawable.ic_radio); }
            return;
        }
        if (v == 0) { trend.setText("Belum terdeteksi"); trendTone(Ui.MUTED, Ui.GREY_SOFT, R.drawable.ic_radio); }
        else if (v >= 85) { trend.setText("Sangat dekat — di sini"); trendTone(Ui.OK, Ui.OK_SOFT, R.drawable.ic_check_circle); }
        else if (v - past >= 6) { trend.setText("Makin dekat, terus maju"); trendTone(Ui.OK, Ui.OK_SOFT, R.drawable.ic_arrow_up); }
        else if (past - v >= 6) { trend.setText("Menjauh, putar arah"); trendTone(Ui.WARN, Ui.WARN_SOFT, R.drawable.ic_arrow_down); }
        else { trend.setText(LocateMeter.label(v)); trendTone(Ui.BRAND, Ui.BRAND_SOFT, R.drawable.ic_radio); }
    }
}
