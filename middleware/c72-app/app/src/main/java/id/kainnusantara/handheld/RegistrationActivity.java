package id.kainnusantara.handheld;

import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Epc;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.LiveReload;
import id.kainnusantara.handheld.core.Outbox;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.ReadAggregator;
import id.kainnusantara.handheld.core.RegistrationForm;
import id.kainnusantara.handheld.core.ScanController;
import id.kainnusantara.handheld.core.Snapshot;
import id.kainnusantara.handheld.core.WriteFlow;

/**
 * Daftar Awal (pendaftaran ulang roll fisik + tag) dalam 4 LANGKAH: Rak → Produk → Panjang → Tag. Isian tetap LENGKAP
 * sama dengan HP/desktop; hanya dipecah supaya satu layar = satu pertanyaan. Mode EPC sistem (K-OPN-05): EPC dari
 * CADANGAN perangkat (diminta saat online) → ditulis ke tag terdekat + baca ulang → baris masuk antrean (offline boleh).
 * Mode EPC bawaan: EPC tag terkuat dibaca. Rak, produk, satuan, PT & lot tetap untuk roll berikutnya (satu rak biasanya
 * produk sama) → setelah simpan, roll berikutnya mulai di langkah Panjang. Tombol picu: langkah 1–3 = Lanjut,
 * langkah 4 = tulis/baca tag (dengan jeda anti-dobel; dulu pemicu langsung menulis dari layar mana pun).
 */
public final class RegistrationActivity extends BaseActivity {
    private static final int PHOTO = 41;
    private static final int S_BIN = 0, S_PRODUCT = 1, S_LENGTH = 2, S_TAG = 3;
    private static final String[] STEP_NAMES = {"Rak", "Produk", "Panjang", "Tag"};
    private static final String[] GRADE_LABELS = {"A", "B", "BS", "C"};
    private static final String[] GRADE_VALUES = {"", "B", "BS", "C"};   // "" = bawaan ERP (A)

    private String sid;
    private Snapshot snap;
    private boolean system, busy;
    /** Jam ujung jarak muat ulang (LiveReload.MIN_GAP_MS) → {@link #liveTick()}. */
    private final Runnable liveTicker = this::liveTick;
    /** Sesi mengikuti sinyal ERP: ditunda selama menulis/membaca tag, paling sering sekali per 3 dtk (ulasan akhir M1). */
    private final LiveReload live = LiveReload.registration(android.os.SystemClock::uptimeMillis,
            ms -> { app.main.removeCallbacks(liveTicker); app.main.postDelayed(liveTicker, ms); });
    private long lastTrigger;
    private final RegistrationForm form = new RegistrationForm();
    private JSONArray bins = new JSONArray(), owners = new JSONArray(), products = new JSONArray();
    private String[] units = {"meter", "yard", "kg"};
    private String unit = "meter", grade = "";
    private int step = S_BIN;
    private Spinner binSp, ownerSp;
    private EditText search, note, qty, lot, dye, oldNo;
    private CheckBox unrec, fromLabel;
    private TextView productView, epcView, poolView, sumBin, sumProduct;
    private LinearLayout results, recent, recentCard, unitRow, gradeRow, unrecBox, more, summary;
    private final LinearLayout[] panels = new LinearLayout[4];
    private final TextView[] dots = new TextView[4], dotLabels = new TextView[4];
    private final View[] links = new View[3];
    private ScrollView scroller;
    private Ui.Bar bar;
    private Ui.Banner banner;
    private Ui.Action mainBtn;
    private View backBtn;
    private String productName = "";
    private String readEpc;
    private String pendingPhoto;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        sid = getIntent().getStringExtra("doc_id");
        LinearLayout root = Ui.screen(this);
        bar = Ui.subHead(this, root, "Daftar Awal · " + getIntent().getStringExtra("title"), "Memuat sesi…");
        buildStepper(root);
        LinearLayout body = Ui.scrollBody(root);
        scroller = (ScrollView) body.getParent();
        banner = Ui.banner(body);
        buildSummary(body);
        panels[S_BIN] = buildBinPanel(body);
        panels[S_PRODUCT] = buildProductPanel(body);
        panels[S_LENGTH] = buildLengthPanel(body);
        panels[S_TAG] = buildTagPanel(body);
        recentCard = Ui.card(this);
        recentCard.addView(Ui.plain(this, "Roll terakhir di alat ini", 14, Ui.INK, 800));
        recent = Ui.col(this);
        recentCard.addView(recent);
        body.addView(recentCard);

        LinearLayout foot = Ui.footer(root);
        backBtn = Ui.squareIcon(foot, R.drawable.ic_back, "Kembali ke langkah sebelumnya", v -> goTo(step - 1));
        backBtn.setLayoutParams(Ui.margins(this, Ui.lp(Ui.dp(this, 52), Ui.dp(this, 52)), 0, 0, 8, 0));
        mainBtn = Ui.action(foot, R.drawable.ic_arrow_right, "Lanjut", v -> onMain());
        mainBtn.view.setLayoutParams(new LinearLayout.LayoutParams(0, Ui.dp(this, 52), 1f));

        String j = app.store.snapshot("registration", sid);
        if (j != null) apply(new Snapshot(Json.parse(j)));
        products = Json.parseOrEmpty(app.store.kv("catalog", "")).optJSONArray("products");
        if (products == null) products = new JSONArray();
        goTo(S_BIN);
        load();
    }

    // ── kerangka langkah ────────────────────────────────────────────────────
    private void buildStepper(LinearLayout root) {
        LinearLayout r = Ui.row(this);
        r.setBackgroundColor(android.graphics.Color.WHITE);
        r.setGravity(Gravity.TOP);
        r.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), Ui.dp(this, 14), Ui.dp(this, 12));
        for (int i = 0; i < 4; i++) {
            LinearLayout n = Ui.col(this);
            n.setGravity(Gravity.CENTER_HORIZONTAL);
            TextView d = Ui.plain(this, String.valueOf(i + 1), 13, Ui.MUTED, 800);
            d.setGravity(Gravity.CENTER);
            n.addView(d, Ui.lp(Ui.dp(this, 28), Ui.dp(this, 28)));
            TextView l = Ui.plain(this, STEP_NAMES[i], 11, Ui.MUTED, 700);
            l.setPadding(0, Ui.dp(this, 3), 0, 0);
            n.addView(l);
            final int idx = i;
            n.setOnClickListener(v -> { if (idx < step) goTo(idx); });
            r.addView(n, Ui.lp(Ui.dp(this, 58), ViewGroup.LayoutParams.WRAP_CONTENT));
            dots[i] = d;
            dotLabels[i] = l;
            if (i < 3) {
                View link = new View(this);
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, Ui.dp(this, 3), 1f);
                lp.setMargins(0, Ui.dp(this, 13), 0, 0);
                r.addView(link, lp);
                links[i] = link;
            }
        }
        root.addView(r, Ui.fill());
        View line = new View(this);
        line.setBackgroundColor(Ui.LINE);
        root.addView(line, Ui.lp(-1, Math.max(1, Ui.dp(this, 1))));
    }

    private void buildSummary(LinearLayout body) {
        summary = Ui.card(this);
        summary.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), Ui.dp(this, 6), Ui.dp(this, 6));
        sumBin = summaryRow(summary, () -> goTo(S_BIN));
        sumProduct = summaryRow(summary, () -> goTo(S_PRODUCT));
        body.addView(summary);
    }

    private TextView summaryRow(LinearLayout parent, Runnable edit) {
        LinearLayout r = Ui.row(this);
        r.setMinimumHeight(Ui.dp(this, 44));
        TextView t = Ui.plain(this, "", 14, Ui.INK, 600);
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        r.addView(t, Ui.weight(1f));
        TextView e = Ui.plain(this, "Ubah", 14, Ui.BRAND, 800);
        e.setPadding(Ui.dp(this, 12), Ui.dp(this, 8), Ui.dp(this, 10), Ui.dp(this, 8));
        r.addView(e);
        r.setOnClickListener(v -> edit.run());
        parent.addView(r, Ui.fill());
        return t;
    }

    private LinearLayout panel(LinearLayout body, String question, String hint) {
        LinearLayout p = Ui.col(this);
        LinearLayout c = Ui.card(this);
        p.addView(c);
        c.addView(Ui.plain(this, question, 18, Ui.INK, 800));
        if (hint != null) {
            TextView h = Ui.plain(this, hint, 13, Ui.MUTED, 500);
            h.setPadding(0, Ui.dp(this, 2), 0, Ui.dp(this, 6));
            c.addView(h);
        }
        body.addView(p, Ui.fill());
        return p;
    }

    private LinearLayout card0(LinearLayout panel) { return (LinearLayout) panel.getChildAt(0); }

    private LinearLayout buildBinPanel(LinearLayout body) {
        LinearLayout p = panel(body, "Di rak mana roll ini?", "Pindai label rak, atau pilih dari daftar.");
        LinearLayout c = card0(p);
        Ui.action(c, R.drawable.ic_barcode, "Pindai label rak", v -> scanBarcode(true)).tone(Ui.BRAND_SOFT, Ui.BRAND, 0);
        Ui.label(c, "Rak / bin");
        binSp = Ui.spinner(c, new String[]{"(memuat rak…)"});
        binSp.setBackground(Ui.round(this, Ui.CARD, 12, Ui.LINE2, 1));
        binSp.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> a, View v, int i, long id) { app.store.set("reg.bin." + sid, String.valueOf(i)); updateSummary(); }
            public void onNothingSelected(AdapterView<?> a) { }
        });
        TextView done = Ui.plain(this, "Rak ini selesai didaftarkan", 14, Ui.BRAND, 700);
        done.setGravity(Gravity.CENTER);
        done.setPadding(0, Ui.dp(this, 14), 0, Ui.dp(this, 4));
        done.setOnClickListener(v -> rackDone());
        c.addView(done, Ui.fill());
        return p;
    }

    private LinearLayout buildProductPanel(LinearLayout body) {
        LinearLayout p = panel(body, "Kain apa ini?", "Pindai label pabrik/supplier, atau cari produknya.");
        LinearLayout c = card0(p);
        productView = Ui.plain(this, "Belum dipilih", 15, Ui.MUTED, 700);
        productView.setPadding(0, 0, 0, Ui.dp(this, 6));
        c.addView(productView);
        Ui.action(c, R.drawable.ic_barcode, "Pindai label pabrik", v -> scanBarcode(false)).tone(Ui.BRAND_SOFT, Ui.BRAND, 0);
        search = Ui.field(c, "Cari SKU / nama produk", "", InputType.TYPE_CLASS_TEXT);
        search.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int cc, int d) { }
            public void onTextChanged(CharSequence s, int a, int cc, int d) { }
            public void afterTextChanged(Editable e) { showResults(e.toString()); }
        });
        results = Ui.col(this);
        c.addView(results);
        unrec = Ui.check(c, "Produk belum dikenali", false);
        unrecBox = Ui.col(this);
        c.addView(unrecBox);
        Ui.label(unrecBox, "Ciri kain (warna / motif / kode di kain)");
        note = Ui.field(unrecBox, "mis. biru dongker, motif parang, kode 7731", "", InputType.TYPE_CLASS_TEXT);
        LinearLayout ph = Ui.col(this);
        ph.setPadding(0, Ui.dp(this, 6), 0, 0);
        unrecBox.addView(ph);
        Ui.action(ph, R.drawable.ic_plus, "Foto kain", v -> takePhoto()).tone(android.graphics.Color.WHITE, Ui.INK, Ui.LINE2);
        unrecBox.setVisibility(View.GONE);
        unrec.setOnCheckedChangeListener((v, on) -> { unrecBox.setVisibility(on ? View.VISIBLE : View.GONE); updateSummary(); });
        return p;
    }

    private LinearLayout buildLengthPanel(LinearLayout body) {
        LinearLayout p = panel(body, "Berapa panjang roll ini?", null);
        LinearLayout c = card0(p);
        qty = new EditText(this);
        qty.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        qty.setTextSize(26);
        qty.setTypeface(Ui.font(800));
        qty.setTextColor(Ui.INK);
        qty.setHint("0");
        qty.setBackground(Ui.round(this, Ui.CARD, 12, Ui.BRAND, 2));
        qty.setPadding(Ui.dp(this, 14), 0, Ui.dp(this, 14), 0);
        c.addView(qty, Ui.margins(this, Ui.lp(ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 56)), 0, 6, 0, 8));
        unitRow = Ui.chipRow(c);   // satuan dari ERP bisa banyak (m, yd, cm, inch, kg) → baris geser sendiri
        fromLabel = Ui.check(c, "Sesuai label pabrik (terverifikasi)", false);

        LinearLayout c2 = Ui.card(this);
        p.addView(c2);
        LinearLayout two = Ui.row(this);
        two.setGravity(Gravity.TOP);
        c2.addView(two, Ui.fill());
        LinearLayout a = Ui.col(this), bb = Ui.col(this);
        two.addView(a, Ui.margins(this, Ui.weight(1f), 0, 0, 4, 0));
        two.addView(bb, Ui.margins(this, Ui.weight(1f), 4, 0, 0, 0));
        Ui.label(a, "Lot");
        lot = Ui.field(a, "", "", InputType.TYPE_CLASS_TEXT);
        Ui.label(bb, "Dye lot");
        dye = Ui.field(bb, "boleh kosong", "", InputType.TYPE_CLASS_TEXT);
        Ui.label(c2, "Kualitas");
        gradeRow = Ui.row(this);
        c2.addView(gradeRow, Ui.fill());
        for (int i = 0; i < GRADE_LABELS.length; i++) {
            final String val = GRADE_VALUES[i];
            Button g = Ui.chip(gradeRow, GRADE_LABELS[i], v -> { grade = val; paintChips(gradeRow, grade, GRADE_VALUES); });
            g.setLayoutParams(Ui.margins(this, new LinearLayout.LayoutParams(0, Ui.dp(this, 44), 1f), i == 0 ? 0 : 3, 0, i == 3 ? 0 : 3, 0));
        }
        paintChips(gradeRow, grade, GRADE_VALUES);
        TextView toggle = Ui.plain(this, "+ Lainnya: PT pemilik, nomor roll lama", 14, Ui.BRAND, 700);
        toggle.setPadding(0, Ui.dp(this, 14), 0, Ui.dp(this, 4));
        c2.addView(toggle);
        more = Ui.col(this);
        more.setVisibility(View.GONE);
        c2.addView(more);
        toggle.setOnClickListener(v -> more.setVisibility(more.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE));
        Ui.label(more, "PT pemilik");
        ownerSp = Ui.spinner(more, new String[]{"(PT pemilik)"});
        ownerSp.setBackground(Ui.round(this, Ui.CARD, 12, Ui.LINE2, 1));
        Ui.label(more, "Nomor roll lama (dari label lama, boleh kosong)");
        oldNo = Ui.field(more, "", "", InputType.TYPE_CLASS_TEXT);
        return p;
    }

    private LinearLayout buildTagPanel(LinearLayout body) {
        LinearLayout p = panel(body, "Pasang tag", null);
        LinearLayout c = card0(p);
        LinearLayout r = Ui.row(this);
        r.setGravity(Gravity.TOP);
        r.setPadding(0, Ui.dp(this, 4), 0, 0);
        r.addView(Ui.iconTile(this, R.drawable.ic_tag, Ui.OK, Ui.OK_SOFT, 48, 24, 14));
        epcView = Ui.plain(this, "", 15, Ui.INK, 600);
        epcView.setPadding(Ui.dp(this, 12), 0, 0, 0);
        r.addView(epcView, Ui.weight(1f));
        c.addView(r, Ui.fill());
        poolView = Ui.plain(this, "", 12, Ui.OK, 800);
        poolView.setPadding(Ui.dp(this, 10), Ui.dp(this, 5), Ui.dp(this, 10), Ui.dp(this, 5));
        LinearLayout.LayoutParams pp = Ui.wrap();
        pp.setMargins(0, Ui.dp(this, 10), 0, 0);
        c.addView(poolView, pp);
        return p;
    }

    private void paintChips(LinearLayout row, String selected, String[] values) {
        for (int i = 0; i < row.getChildCount() && i < values.length; i++) Ui.chipOn((Button) row.getChildAt(i), values[i].equalsIgnoreCase(selected));
    }

    private void buildUnitChips() {
        unitRow.removeAllViews();
        for (String u : units) {
            Button b = Ui.chip(unitRow, shortUnit(u), v -> { unit = u; paintChips(unitRow, unit, units); });
            b.setMinWidth(Ui.dp(this, 48));
        }
        if (unit.isEmpty() || !contains(units, unit)) unit = units.length == 0 ? "" : units[0];
        paintChips(unitRow, unit, units);
    }

    private static boolean contains(String[] a, String v) { for (String x : a) if (x.equalsIgnoreCase(v)) return true; return false; }

    private static String shortUnit(String u) {
        switch (u.toLowerCase(Locale.ROOT)) { case "meter": return "m"; case "yard": return "yd"; default: return u; }
    }

    // ── navigasi langkah ────────────────────────────────────────────────────
    private void goTo(int s) {
        step = Math.max(S_BIN, Math.min(S_TAG, s));
        for (int i = 0; i < 4; i++) panels[i].setVisibility(i == step ? View.VISIBLE : View.GONE);
        for (int i = 0; i < 4; i++) {
            boolean done = i < step, cur = i == step;
            dots[i].setText(done ? "✓" : String.valueOf(i + 1));
            dots[i].setTextColor(done || cur ? android.graphics.Color.WHITE : Ui.MUTED);
            dots[i].setBackground(Ui.round(this, done ? Ui.OK : cur ? Ui.BRAND : Ui.LINE, 999, 0, 0));
            dotLabels[i].setTextColor(cur ? Ui.BRAND : Ui.MUTED);
            if (i < 3) links[i].setBackgroundColor(i < step ? Ui.OK : Ui.LINE2);
        }
        summary.setVisibility(step > S_BIN ? View.VISIBLE : View.GONE);
        recentCard.setVisibility(step == S_BIN || step == S_TAG ? View.VISIBLE : View.GONE);
        backBtn.setVisibility(step > S_BIN ? View.VISIBLE : View.GONE);
        updateSummary();
        updateMain();
        if (step == S_TAG) updateEpc();
        scroller.post(() -> scroller.scrollTo(0, 0));
    }

    private void updateSummary() {
        if (sumBin == null) return;
        int bi = binSp.getSelectedItemPosition();
        JSONObject bn = bi >= 0 && bi < bins.length() ? bins.optJSONObject(bi) : null;
        sumBin.setText("Rak  " + (bn == null ? "—" : Json.str(bn, "code")));
        boolean un = unrec.isChecked();
        sumProduct.setText("Produk  " + (un ? "belum dikenali" : !productName.isEmpty() ? productName : form.productLabel.isEmpty() ? "—" : form.productLabel));
        ((View) sumProduct.getParent()).setVisibility(step > S_PRODUCT ? View.VISIBLE : View.GONE);
    }

    private void updateMain() {
        if (step == S_BIN) mainBtn.set(R.drawable.ic_arrow_right, "Lanjut: produk");
        else if (step == S_PRODUCT) mainBtn.set(R.drawable.ic_arrow_right, "Lanjut: panjang");
        else if (step == S_LENGTH) mainBtn.set(R.drawable.ic_arrow_right, "Lanjut: pasang tag");
        else if (system) mainBtn.set(R.drawable.ic_pen, "Tulis tag & simpan");
        else mainBtn.set(readEpc == null ? R.drawable.ic_radio : R.drawable.ic_check, readEpc == null ? "Baca tag" : "Simpan roll");
        mainBtn.tone(step == S_TAG && !system && readEpc != null ? Ui.OK : Ui.BRAND, android.graphics.Color.WHITE, 0).enabled(!busy && snap != null);
    }

    private void onMain() {
        if (busy) return;
        if (step < S_TAG) next(); else act();
    }

    /** Lanjut bila isian langkah ini lengkap — pesan galat sama dengan validasi akhir (RegistrationForm). */
    private void next() {
        collect();
        List<String> errs = stepErrors(step);
        if (!errs.isEmpty()) {
            for (String e : errs) if (e.startsWith("PT")) more.setVisibility(View.VISIBLE);   // isian PT ada di "Lainnya"
            banner.show(Ui.TONE_WARN, TextUtils.join("\n", errs));
            beep(false);
            return;
        }
        banner.hide();
        goTo(step + 1);
    }

    private List<String> stepErrors(int s) {
        List<String> out = new ArrayList<>();
        for (String e : form.validate(false, null)) if (stepOf(e) == s) out.add(e);
        return out;
    }

    private static int stepOf(String error) {
        if (error.startsWith("Bin")) return S_BIN;
        if (error.startsWith("Produk")) return S_PRODUCT;
        if (error.startsWith("EPC")) return S_TAG;
        return S_LENGTH;   // panjang, satuan, PT pemilik
    }

    @Override boolean usesTrigger() { return true; }

    @Override void onTriggerDown() {
        long now = SystemClock.elapsedRealtime();
        if (busy || now - lastTrigger < 800) return;
        lastTrigger = now;
        onMain();
    }

    // ── data sesi ───────────────────────────────────────────────────────────
    private void load() {
        bg(() -> app.api.expected("registration", sid, false, 5000), raw -> {
            app.store.putSnapshot("registration", sid, raw.toString(), System.currentTimeMillis());
            apply(new Snapshot(raw));
            refillPool();
        }, e -> banner.show(snap == null ? Ui.TONE_BAD : Ui.TONE_WARN, snap == null ? "Sesi belum tersimpan di alat dan ERP tidak terjangkau. " + friendly(e) : "Offline — memakai data sesi di alat."));
        if (products.length() == 0 || System.currentTimeMillis() - Long.parseLong(app.store.kv("catalog.at", "0")) > 6 * 3600_000L) {
            bg(() -> app.api.catalog(), c -> { app.store.set("catalog", c.toString()); app.store.set("catalog.at", String.valueOf(System.currentTimeMillis()));
                products = c.optJSONArray("products") == null ? new JSONArray() : c.optJSONArray("products"); }, e -> { });
        }
    }

    private void apply(Snapshot s) {
        snap = s;
        JSONObject reg = s.registration() == null ? new JSONObject() : s.registration();
        system = "system".equals(Json.str(reg, "epc_mode"));
        bins = reg.optJSONArray("bins") == null ? new JSONArray() : reg.optJSONArray("bins");
        owners = reg.optJSONArray("owners") == null ? new JSONArray() : reg.optJSONArray("owners");
        JSONArray u = reg.optJSONArray("units");
        if (u != null && u.length() > 0) { units = new String[u.length()]; for (int i = 0; i < u.length(); i++) units[i] = u.optString(i); }
        buildUnitChips();
        String[] bl = new String[Math.max(1, bins.length())];
        if (bins.length() == 0) bl[0] = "(tidak ada rak di cakupan sesi)";
        for (int i = 0; i < bins.length(); i++) { JSONObject x = bins.optJSONObject(i); bl[i] = Json.str(x, "code") + " · " + Json.str(x, "zone") + " › " + Json.str(x, "rack"); }
        binSp.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, bl));
        int saved = Integer.parseInt(app.store.kv("reg.bin." + sid, "0"));
        if (saved < bl.length) binSp.setSelection(saved);
        String[] ol = new String[Math.max(1, owners.length())];
        int def = 0;
        if (owners.length() == 0) ol[0] = "(PT pemilik)";
        for (int i = 0; i < owners.length(); i++) { ol[i] = Json.str(owners.optJSONObject(i), "name"); if (Json.str(owners.optJSONObject(i), "id").equals(Json.str(reg, "default_owner"))) def = i; }
        ownerSp.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, ol));
        ownerSp.setSelection(def);
        bar.title.setText("Daftar Awal · " + (s.number.isEmpty() ? sid : s.number));
        updateHeaderSub();
        if (s.closed) banner.show(Ui.TONE_BAD, "Sesi ini tidak berjalan (" + s.statusLabel + ") — roll baru tidak akan diterima ERP.");
        updateSummary();
        updateMain();
        updateEpc();
        renderRecent();
    }

    private void updateHeaderSub() {
        int n = app.store.regLines(sid, 1000).size();
        bar.sub.setText((system ? "Kode tag dibuat sistem" : "Kode tag bawaan") + " · " + n + " roll dicatat alat ini");
    }

    private void refillPool() {
        if (!system || app.store.poolFree(sid) >= 20) { updateEpc(); return; }
        bg(() -> app.api.epcPool(sid, 50), r -> {
            JSONArray e = r.optJSONArray("epcs");
            List<String> l = new ArrayList<>();
            for (int i = 0; e != null && i < e.length(); i++) l.add(e.optString(i));
            app.store.poolAdd(sid, l);
            updateEpc();
        }, e -> updateEpc());
    }

    private void updateEpc() {
        String how = app.profile.triggerHold ? "tahan" : "tekan";
        if (system) {
            int free = app.store.poolFree(sid);
            epcView.setText("Tempel tag baru di roll, dekatkan alat (±5–10 cm), lalu tekan Tulis tag — atau " + how + " tombol picu.");
            poolView.setText(free < 5 ? "Cadangan kode tag tinggal " + free + " — sambungkan ke ERP" : "Cadangan kode tag: " + free + " (cukup untuk offline)");
            poolView.setTextColor(free < 5 ? Ui.WARN : Ui.OK);
            poolView.setBackground(Ui.round(this, free < 5 ? Ui.WARN_SOFT : Ui.OK_SOFT, 999, 0, 0));
            poolView.setVisibility(View.VISIBLE);
        } else {
            epcView.setText(readEpc == null ? "Dekatkan alat ke tag roll, lalu tekan Baca tag — tag terkuat dipakai." : "Tag terbaca: " + Epc.display(readEpc) + "\nTekan Simpan roll.");
            poolView.setVisibility(View.GONE);
        }
        if (step == S_TAG) updateMain();
    }

    // ── produk ──────────────────────────────────────────────────────────────
    private void showResults(String term) {
        results.removeAllViews();
        String t = term.trim().toLowerCase(Locale.ROOT);
        if (t.length() < 2) return;
        int n = 0;
        for (int i = 0; i < products.length() && n < 8; i++) {
            JSONObject pr = products.optJSONObject(i);
            if ((Json.str(pr, "sku") + " " + Json.str(pr, "name")).toLowerCase(Locale.ROOT).contains(t)) {
                n++;
                LinearLayout r = Ui.row(this);
                r.setMinimumHeight(Ui.dp(this, 52));
                r.setPadding(Ui.dp(this, 4), Ui.dp(this, 6), Ui.dp(this, 4), Ui.dp(this, 6));
                LinearLayout tx = Ui.col(this);
                tx.addView(Ui.plain(this, Json.str(pr, "name"), 15, Ui.INK, 700));
                tx.addView(Ui.plain(this, Json.str(pr, "sku") + " · " + Json.str(pr, "base_unit"), 12, Ui.MUTED, 600));
                r.addView(tx, Ui.weight(1f));
                r.addView(Ui.icon(this, R.drawable.ic_chevron, Ui.FAINT, 18));
                r.setOnClickListener(v -> pick(pr));
                results.addView(r, Ui.fill());
            }
        }
        if (n == 0) Ui.muted(results, products.length() == 0 ? "Daftar produk belum terunduh (perlu sinyal sekali)." : "Tidak ada produk yang cocok.");
    }

    private void pick(JSONObject pr) {
        form.productId = Json.str(pr, "id");
        form.productLabel = Json.str(pr, "sku") + " — " + Json.str(pr, "name");
        productName = Json.str(pr, "name");
        productView.setText("✓ " + Json.str(pr, "name") + " (" + Json.str(pr, "sku") + ")"
                + (Json.str(pr, "superseded_by").isEmpty() ? "" : "\nProduk ini sudah diganti — ERP mengalihkan ke penggantinya."));
        productView.setTextColor(Ui.OK);
        selectUnit(Json.str(pr, "base_unit"));
        unrec.setChecked(false);
        results.removeAllViews();
        search.setText("");
        updateSummary();
    }

    private void selectUnit(String u) {
        for (String x : units) if (x.equalsIgnoreCase(u)) { unit = x; paintChips(unitRow, unit, units); return; }
    }

    private void scanBarcode(boolean forBin) {
        C72HardwareAdapter hw = app.hardware;
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) { hw.stopBarcode(); runOnUiThread(() -> { if (forBin) bin(data); else label(data); }); }
                public void onBarcodeError(String reason) { runOnUiThread(() -> banner.show(Ui.TONE_WARN, "Barcode tidak terbaca. Coba lagi.")); }
            });
            if (!ok || !hw.startBarcode()) runOnUiThread(() -> banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — pilih manual."));
        });
    }

    private void bin(String code) {
        String c = code.trim();
        for (int i = 0; i < bins.length(); i++) {
            JSONObject x = bins.optJSONObject(i);
            if (Json.str(x, "code").equalsIgnoreCase(c) || Json.str(x, "id").equals(c)) {
                binSp.setSelection(i);
                beep(true);
                banner.show(Ui.TONE_OK, "Rak " + Json.str(x, "code") + " dipilih.");
                if (step == S_BIN) goTo(form.productId.isEmpty() && !unrec.isChecked() ? S_PRODUCT : S_LENGTH);
                return;
            }
        }
        beep(false);
        banner.show(Ui.TONE_WARN, "Rak " + c + " di luar cakupan sesi ini.");
    }

    private void label(String raw) {
        form.labelRaw = raw;
        banner.show(Ui.TONE_MUTED, "Membaca label…");
        bg(() -> app.api.labelDecode(sid, raw), d -> {
            JSONObject pr = d.optJSONObject("product");
            if (pr != null) pick(pr);
            if (d.has("length") && !d.isNull("length")) { qty.setText(d.optString("length")); fromLabel.setChecked(true); selectUnit(Json.str(d, "length_unit")); }
            if (!Json.str(d, "lot").isEmpty()) lot.setText(Json.str(d, "lot"));
            if (!Json.str(d, "old_roll_no").isEmpty()) oldNo.setText(Json.str(d, "old_roll_no"));
            banner.show(pr != null ? Ui.TONE_OK : Ui.TONE_WARN, Json.str(d, "message").isEmpty() ? (pr != null ? "Label terbaca." : "Produk dari label tidak dikenali — cari manual.") : Json.str(d, "message"));
            if (pr != null && step == S_PRODUCT) goTo(S_LENGTH);
        }, e -> {   // offline: cocokkan SKU di katalog lokal
            for (int i = 0; i < products.length(); i++) {
                String sku = Json.str(products.optJSONObject(i), "sku");
                if (!sku.isEmpty() && raw.toUpperCase(Locale.ROOT).contains(sku.toUpperCase(Locale.ROOT))) {
                    pick(products.optJSONObject(i));
                    banner.show(Ui.TONE_OK, "Produk dikenali dari label (offline).");
                    return;
                }
            }
            banner.show(Ui.TONE_WARN, "Label tidak bisa dibaca tanpa sinyal — pilih produk manual.");
        });
    }

    private void takePhoto() {
        String name = "reg-" + System.currentTimeMillis() + ".jpg";
        pendingPhoto = new File(PhotoProvider.dir(this), name).getAbsolutePath();
        Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        i.putExtra(MediaStore.EXTRA_OUTPUT, PhotoProvider.uriFor(name));
        i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try { startActivityForResult(i, PHOTO); } catch (RuntimeException e) { banner.show(Ui.TONE_WARN, "Aplikasi kamera tidak tersedia."); }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == PHOTO && res == RESULT_OK && pendingPhoto != null && new File(pendingPhoto).length() > 0) {
            form.photoPath = pendingPhoto;
            banner.show(Ui.TONE_OK, "Foto tersimpan — diunggah setelah roll diterima ERP.");
        }
    }

    // ── simpan ──────────────────────────────────────────────────────────────
    private void collect() {
        int bi = binSp.getSelectedItemPosition();
        JSONObject bn = bi >= 0 && bi < bins.length() ? bins.optJSONObject(bi) : null;
        form.binId = bn == null ? "" : Json.str(bn, "id");
        form.binCode = bn == null ? "" : Json.str(bn, "code");
        int oi = ownerSp.getSelectedItemPosition();
        form.ownerEntityId = oi >= 0 && oi < owners.length() ? Json.str(owners.optJSONObject(oi), "id") : "";
        form.unrecognized = unrec.isChecked();
        form.note = note.getText().toString();
        form.qty = qty.getText().toString();
        form.unit = unit;
        form.lengthFromLabel = fromLabel.isChecked();
        form.lot = lot.getText().toString();
        form.dyeLot = dye.getText().toString();
        form.grade = grade;
        form.oldRollNo = oldNo.getText().toString();
    }

    private void act() {
        if (snap == null) { banner.show(Ui.TONE_WARN, "Sesi belum dimuat."); return; }
        if (busy) return;
        collect();
        List<String> pre = form.validate(false, null);
        if (!pre.isEmpty()) {
            banner.show(Ui.TONE_WARN, TextUtils.join("\n", pre));
            beep(false);
            goTo(stepOf(pre.get(0)));
            return;
        }
        if (!system && readEpc == null) { readTag(); return; }
        List<String> errs = form.validate(!system, readEpc);
        if (!errs.isEmpty()) { banner.show(Ui.TONE_WARN, TextUtils.join("\n", errs)); beep(false); return; }
        if (system) writeAndSave(); else save(readEpc, false);
    }

    private void setBusy(boolean on, String label) {
        busy = on;
        if (on) mainBtn.set(R.drawable.ic_refresh, label).enabled(false);
        else { updateMain(); liveFlush(); }
    }

    // ── ikut sinyal ERP: daftar yang diharapkan (sesi) dimuat ulang DIAM ─────
    // Tidak menyentuh isian operator (rak/produk/panjang/PT), bacaan tag, maupun cadangan EPC.
    @Override
    protected void onLive(JSONObject c) { if (app.online && snap != null && live.onSignal(c, busy)) liveLoad(); }

    @Override
    protected void onLiveResync() { if (app.online && snap != null && live.onResync(busy)) liveLoad(); }

    private void liveFlush() { if (app.online && snap != null && live.release(busy)) liveLoad(); }

    private void liveLoad() {
        if (isFinishing()) { live.finish(busy); return; }
        bg(() -> app.api.expected("registration", sid, false, 5000), raw -> {
            app.store.putSnapshot("registration", sid, raw.toString(), System.currentTimeMillis());
            Snapshot before = snap;
            snap = new Snapshot(raw);
            bar.title.setText("Daftar Awal · " + (snap.number.isEmpty() ? sid : snap.number));
            updateHeaderSub();
            renderRecent();
            // Ulasan akhir T18-b — hanya saat status berubah (muat diam berikutnya tidak memunculkannya lagi).
            if (Snapshot.closedNews(before, snap)) banner.show(Ui.TONE_BAD, "Sesi ini tidak berjalan (" + snap.statusLabel + ") — roll baru tidak akan diterima ERP.");
            updateMain();
            if (live.finish(busy)) liveLoad();
        }, e -> { if (live.finish(busy)) liveLoad(); });
    }

    /** Ujung jarak minimum: muat ulang yang digabung. onTick SELALU dipanggil (melepas jam); luring → muat dibatalkan. */
    private void liveTick() { if (live.onTick(busy)) { if (app.online && snap != null) liveLoad(); else live.finish(busy); } }

    @Override
    protected void onDestroy() {
        if (app != null) app.main.removeCallbacks(liveTicker);
        super.onDestroy();
    }

    private void readTag() {
        ScanController sc = app.scanner;
        setBusy(true, "Membaca tag…");
        app.radio.execute(() -> {
            if (!sc.acquire(ScanController.Mode.WRITING)) { runOnUiThread(() -> { setBusy(false, null); banner.show(Ui.TONE_WARN, "Radio sedang dipakai layar lain."); }); return; }
            List<ReadAggregator.Tag> tags;
            try {
                ReadAggregator agg = new ReadAggregator(50);
                app.hardware.beginInventory((e, tid, r, m, w) -> agg.offer(e, tid, r, m, w));
                try { Thread.sleep(app.profile.writeScanMs); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); }
                app.hardware.stopInventory();
                tags = agg.byStrength();
            } finally { sc.release(ScanController.Mode.WRITING); }
            List<ReadAggregator.Tag> t = tags;
            runOnUiThread(() -> {
                setBusy(false, null);
                if (t.isEmpty() || !t.get(0).valid) { banner.show(Ui.TONE_WARN, "Tidak ada tag terbaca. Dekatkan alat ke tag roll."); beep(false); return; }
                if (t.size() > 1 && t.get(0).rssiMax != null && t.get(1).rssiMax != null && t.get(0).rssiMax - t.get(1).rssiMax < app.profile.minRssiGapDb) {
                    banner.show(Ui.TONE_WARN, "Ada beberapa tag berdekatan — jauhkan roll lain, lalu baca lagi."); beep(false); return;
                }
                readEpc = t.get(0).epc;
                beep(true);
                banner.hide();
                updateEpc();
            });
        });
    }

    private void writeAndSave() {
        String epc = app.store.poolTake(sid);
        if (epc == null) { refillPool(); Ui.alert(this, "Cadangan kode tag habis", "Sambungkan ke ERP untuk mengambil cadangan kode tag, lalu ulangi."); return; }
        ScanController sc = app.scanner;
        setBusy(true, "Menulis tag…");
        app.radio.execute(() -> {
            if (!sc.acquire(ScanController.Mode.WRITING)) { runOnUiThread(() -> { setBusy(false, null); banner.show(Ui.TONE_WARN, "Radio sedang dipakai layar lain."); }); return; }
            WriteFlow.Result r;
            try { r = new WriteFlow(app.hardware, app.profile, Thread::sleep).write(epc, null); }
            finally { sc.release(ScanController.Mode.WRITING); }
            WriteFlow.Result res = r;
            runOnUiThread(() -> {
                setBusy(false, null);
                if (!res.ok()) {
                    // EPC ini sengaja TIDAK dipakai ulang (chip mungkin sudah tertulis sebagian) — percobaan berikut memakai EPC baru.
                    beep(false);
                    buzz(250);
                    banner.show(Ui.TONE_BAD, "Tulis tag gagal: " + res.message + " Kode " + Epc.tail(epc) + " tidak dipakai — tekan Tulis tag lagi untuk mencoba kode berikutnya.");
                    updateEpc();
                    return;
                }
                save(epc, true);
            });
        });
    }

    private void save(String epc, boolean written) {
        String cid = "l-" + Json.uuid();
        JSONObject line = form.toLine(cid, epc, written, Json.iso(app.clock.now()));
        JSONObject local = Json.parseOrEmpty(line.toString());
        Json.put(local, "photo_path", form.photoPath);
        Json.put(local, "product_label", form.productLabel);
        Json.put(local, "bin_code", form.binCode);
        app.store.regLine(cid, sid, epc, local.toString(), "queued", null, "");
        if (system) app.store.poolUsed(epc, cid);
        List<JSONObject> lines = new ArrayList<>();
        lines.add(line);
        OutboxItem it = Outbox.registrationLines(sid, snap.number, lines, app.who(), System.currentTimeMillis());
        app.store.enqueue(it);
        app.store.audit("Daftar Awal " + sid + " baris " + cid + " EPC " + epc + (written ? " (ditulis)" : " (dibaca)"));
        beep(true);
        buzz(60);
        boolean wasUnrec = form.unrecognized;
        form.nextRoll();
        qty.setText("");
        fromLabel.setChecked(false);
        oldNo.setText("");
        if (wasUnrec) note.setText("");
        readEpc = null;
        banner.show(Ui.TONE_OK, "Roll tersimpan (tag " + Epc.tail(epc) + ")" + (app.online ? ", mengirim ke ERP." : ", terkirim saat ada sinyal.")
                + " Roll berikutnya: " + (wasUnrec ? "isi ciri kainnya." : "isi panjangnya."));
        updateHeaderSub();
        renderRecent();
        app.requestSync();
        if (system && app.store.poolFree(sid) < 20) refillPool();
        goTo(wasUnrec ? S_PRODUCT : S_LENGTH);
    }

    private void rackDone() {
        int bi = binSp.getSelectedItemPosition();
        JSONObject bn = bi >= 0 && bi < bins.length() ? bins.optJSONObject(bi) : null;
        if (bn == null) return;
        String rack = Json.str(bn, "rack_id");
        Ui.confirm(this, "Rak selesai?", "Tandai rak " + Json.str(bn, "rack") + " selesai didaftarkan?", "Tandai", () -> bg(() -> app.api.rackDone(sid, rack),
                r -> banner.show(Ui.TONE_OK, "Rak ditandai selesai (" + r.optInt("racks_done") + " dari " + r.optInt("racks_total") + " rak)."),
                e -> banner.show(Ui.TONE_WARN, "Menandai rak perlu sinyal. " + friendly(e))));
    }

    private void renderRecent() {
        recent.removeAllViews();
        List<String[]> rows = app.store.regLines(sid, 5);
        if (rows.isEmpty()) { recent.addView(Ui.plain(this, "Belum ada roll.", 13, Ui.MUTED, 500)); return; }
        for (String[] r : rows) {
            JSONObject j = Json.parseOrEmpty(r[2]);
            String st = r[3];
            LinearLayout row = Ui.row(this);
            row.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 6));
            LinearLayout tx = Ui.col(this);
            String pl = Json.str(j, "product_label");
            int cut = pl.indexOf(" — ");
            TextView a = Ui.plain(this, (j.optBoolean("unrecognized") ? "Belum dikenali" : cut >= 0 ? pl.substring(cut + 3) : pl), 14, Ui.INK, 700);
            a.setSingleLine(true);
            a.setEllipsize(TextUtils.TruncateAt.END);
            tx.addView(a);
            tx.addView(Ui.plain(this, "Rak " + Json.str(j, "bin_code") + " · " + j.optString("qty", "-") + " " + Json.str(j, "unit") + " · tag " + Epc.tail(r[1]), 12, Ui.MUTED, 600));
            row.addView(tx, Ui.weight(1f));
            boolean ok = "saved".equals(st), q = "queued".equals(st);
            TextView p = Ui.pill(row, ok ? "Diterima" : q ? "Menunggu" : "Bermasalah", ok ? Ui.OK : q ? Ui.BRAND : Ui.BAD, ok ? Ui.OK_SOFT : q ? Ui.BRAND_SOFT : Ui.BAD_SOFT);
            p.setBackground(Ui.round(this, ok ? Ui.OK_SOFT : q ? Ui.BRAND_SOFT : Ui.BAD_SOFT, 6, 0, 0));
            recent.addView(row, Ui.fill());
            if (!ok && !q && !r[5].isEmpty()) recent.addView(Ui.plain(this, r[5], 12, Ui.BAD, 600));
        }
    }
}
