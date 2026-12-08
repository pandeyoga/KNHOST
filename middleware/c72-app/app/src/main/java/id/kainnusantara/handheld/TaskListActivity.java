package id.kainnusantara.handheld;

import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import id.kainnusantara.handheld.core.C72HardwareAdapter;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.TaskKind;

/**
 * Daftar dokumen per jenis tugas (gaya aplikasi HP ERP). ERP sudah menyaring ke gedung cakupan perangkat ∩ lokasi kerja
 * operator; di sini operator bisa mempersempit ke SATU gedung (mis. hanya Woven), mencari langsung saat mengetik, atau
 * memindai barcode surat jalan / SO untuk langsung membuka dokumennya. Offline → daftar terakhir di HP.
 */
public final class TaskListActivity extends BaseActivity {
    private TaskKind kind;
    private Ui.Bar bar;
    private LinearLayout chips, list;
    private TextView whText, tasksBadge;
    private View whBtn;
    private EditText search;
    private Ui.Banner banner;
    private JSONArray rows = new JSONArray();
    private boolean cached, openSingleMatch;
    private LinearLayout tip;
    private boolean loadBusy, loadAgain;
    /** Daftar menyegar sendiri tiap 30 dtk (5 menit bila aliran seketika tersambung) selama layar terbuka. */
    private final Runnable autoRefresh = new Runnable() {
        public void run() {
            if (isFinishing()) return;
            if (app.online) load(true);
            app.main.postDelayed(this, pollDelay(30_000));
        }
    };

    /** Topik jenis tugas ini ada di sinyal, atau sinyal "presence" untuk jenis yang sama. */
    @Override
    protected void onLive(JSONObject c) {
        String topic = TaskKind.liveTopic(kind.code);
        JSONArray topics = c.optJSONArray("topics");
        boolean hit = false;
        for (int i = 0; topics != null && i < topics.length(); i++) {
            String t = topics.optString(i);
            // "wms" luas dengan sengaja (spec 5.3): tugas keluar baru lahir lewat /api/sales-orders & /api/wms/.
            if ("wms".equals(t) || (topic != null && topic.equals(t))) hit = true;
            else if ("presence".equals(t) && kind.code.equals(Json.str(c, "kind"))) hit = true;
        }
        if (hit && app.online) load(true);
    }

    @Override protected void onLiveResync() { if (app.online) load(true); }

    @Override
    protected void onLiveStatus(String prev, String now) {
        if ("live".equals(prev) && !"live".equals(now)) {
            app.main.removeCallbacks(autoRefresh);
            app.main.postDelayed(autoRefresh, 30_000);
        }
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        kind = TaskKind.of(getIntent().getStringExtra("kind"));
        if (kind == null) kind = TaskKind.of(preferredKind());
        if (kind == null) { finish(); return; }
        LinearLayout root = Ui.screen(this);
        bar = Ui.appBar(root, "Tugas", "");
        Ui.action(bar, R.drawable.ic_refresh, "Muat ulang", true, v -> load());
        LinearLayout body = Ui.scrollBody(root);
        chips = Ui.chipRow(body);
        LinearLayout tools = Ui.row(this);
        tools.setPadding(0, Ui.dp(this, 10), 0, 0);
        body.addView(tools, Ui.fill());
        whBtn = buildingButton(tools);
        FrameLayout scan = new FrameLayout(this);
        scan.setBackground(Ui.round(this, Ui.BRAND, 12, 0, 0));
        scan.addView(Ui.icon(this, R.drawable.ic_barcode, android.graphics.Color.WHITE, 22), new FrameLayout.LayoutParams(Ui.dp(this, 22), Ui.dp(this, 22), Gravity.CENTER));
        scan.setContentDescription("Pindai barcode SO / dokumen");
        scan.setOnClickListener(v -> scanDocBarcode());
        LinearLayout.LayoutParams sp = Ui.lp(Ui.dp(this, 50), Ui.dp(this, 50));
        sp.setMargins(Ui.dp(this, 8), 0, 0, 0);
        tools.addView(scan, sp);
        search = Ui.field(body, "Cari nomor / pelanggan / gedung", "", InputType.TYPE_CLASS_TEXT);
        search.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int c, int d) { }
            public void onTextChanged(CharSequence s, int a, int c, int d) { }
            public void afterTextChanged(Editable e) { render(); }
        });
        banner = Ui.banner(body);
        tip = Ui.col(this);
        body.addView(tip, Ui.fill());
        list = Ui.col(this);
        body.addView(list, Ui.fill());
        tasksBadge = Ui.tabBar(this, root, Ui.TAB_TASKS);
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        TaskKind k = TaskKind.of(i.getStringExtra("kind"));
        if (k != null) kind = k;
    }

    @Override
    protected void onResume() {
        super.onResume();
        buildChips();
        updateBuildingLabel();
        showTip();
        load();
        app.main.removeCallbacks(autoRefresh);
        app.main.postDelayed(autoRefresh, pollDelay(30_000));
    }

    @Override
    protected void onPause() {
        app.main.removeCallbacks(autoRefresh);
        super.onPause();
    }

    /** Kartu "cara pakai" 3 langkah per jenis tugas — tampil sampai operator menekan "Mengerti" (U-22). */
    private void showTip() {
        tip.removeAllViews();
        if ("1".equals(app.store.kv("tip.seen." + kind.code, ""))) return;
        KindLook look = KindLook.of(kind);
        LinearLayout c = Ui.card(this);
        c.setBackground(Ui.round(this, Ui.BRAND_SOFT, 14, 0, 0));
        LinearLayout h = Ui.row(this);
        h.addView(Ui.icon(this, R.drawable.ic_info, Ui.BRAND_DARK, 20));
        TextView t = Ui.plain(this, "Cara " + look.name.toLowerCase(java.util.Locale.ROOT), 15, Ui.BRAND_DARK, 800);
        t.setPadding(Ui.dp(this, 8), 0, 0, 0);
        h.addView(t, Ui.weight(1f));
        c.addView(h);
        TextView body = Ui.plain(this, look.tip, 13, Ui.BRAND_DARK, 600);
        body.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 2));
        c.addView(body);
        TextView ok = Ui.plain(this, "Mengerti", 14, Ui.BRAND, 800);
        ok.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 2));
        ok.setOnClickListener(v -> { app.store.set("tip.seen." + kind.code, "1"); tip.removeAllViews(); });
        c.addView(ok);
        tip.addView(c);
    }

    /** "Sedang dikerjakan Budi (C5-02)" — penanda dari ERP; kosong bila tidak ada yang membuka dokumen. */
    static String workingText(JSONArray w) {
        if (w == null || w.length() == 0) return "";
        StringBuilder others = new StringBuilder();
        boolean mine = false;
        for (int i = 0; i < w.length(); i++) {
            JSONObject o = w.optJSONObject(i);
            if (o == null) continue;
            if (o.optBoolean("mine")) { mine = true; continue; }
            if (others.length() > 0) others.append(", ");
            others.append(Json.str(o, "name")).append(Json.str(o, "device").isEmpty() ? "" : " (" + Json.str(o, "device") + ")");
        }
        if (others.length() > 0) return "Sedang dikerjakan " + others;
        return mine ? "Sedang Anda kerjakan" : "";
    }

    static boolean mineOnly(JSONArray w) {
        for (int i = 0; w != null && i < w.length(); i++) if (!w.optJSONObject(i).optBoolean("mine")) return false;
        return true;
    }

    /** "Kirim 8 Des" dari tanggal kirim SO (ISO), kosong bila tidak ada. */
    static String shipText(String iso) {
        long t = Json.time(iso);
        if (t <= 0) return "";
        java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("d MMM", new java.util.Locale("id", "ID"));
        f.setTimeZone(java.util.TimeZone.getTimeZone("Asia/Jakarta"));
        return "Kirim " + f.format(new java.util.Date(t));
    }

    // ── chip jenis tugas ────────────────────────────────────────────────────
    private void buildChips() {
        chips.removeAllViews();
        JSONArray ks = Json.parseOrEmpty(app.store.kv("summary", "")).optJSONArray("kinds");
        List<TaskKind> shown = new ArrayList<>();
        int total = 0;
        Button active = null;
        // Chip = jenis yang punya dokumen + jenis yang sedang dibuka (jenis kosong tidak memenuhi baris).
        for (int i = 0; ks != null && i < ks.length(); i++) {
            JSONObject k = ks.optJSONObject(i);
            TaskKind tk = TaskKind.of(Json.str(k, "code"));
            if (tk == null || !k.optBoolean("allowed")) continue;
            int n = k.optInt("open_count");
            total += n;
            if (n == 0 && tk != kind) continue;
            shown.add(tk);
            Button c = Ui.chip(chips, KindLook.of(tk).name + " · " + n, v -> switchKind(tk));
            Ui.chipOn(c, tk == kind);
            if (tk == kind) active = c;
        }
        if (!shown.contains(kind)) { active = Ui.chip(chips, KindLook.of(kind).name, v -> { }); Ui.chipOn(active, true); }
        Ui.badgeCount(tasksBadge, total);
        final Button target = active;
        View scroller = (View) chips.getParent();
        if (target != null) scroller.post(() -> scroller.scrollTo(Math.max(0, target.getLeft() - Ui.dp(this, 14)), 0));
    }

    private void switchKind(TaskKind k) {
        if (k == kind) return;
        kind = k;
        app.store.set("last.kind", k.code);
        rows = new JSONArray();
        buildChips();
        showTip();
        render();
        load();
    }

    // ── saringan gedung ─────────────────────────────────────────────────────
    private JSONArray warehouses() { return Json.parseOrEmpty(app.store.kv("me", "")).optJSONArray("warehouses"); }

    private View buildingButton(LinearLayout parent) {
        LinearLayout b = Ui.row(this);
        b.setBackground(Ui.round(this, Ui.CARD, 12, Ui.LINE2, 1));
        b.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 10), 0);
        b.setMinimumHeight(Ui.dp(this, 50));
        b.addView(Ui.icon(this, R.drawable.ic_pin, Ui.BRAND, 18));
        whText = Ui.plain(this, "", 14, Ui.INK, 700);
        whText.setSingleLine(true);
        whText.setEllipsize(TextUtils.TruncateAt.END);
        whText.setPadding(Ui.dp(this, 8), 0, Ui.dp(this, 6), 0);
        b.addView(whText, Ui.weight(1f));
        b.addView(Ui.icon(this, R.drawable.ic_chevron_down, Ui.MUTED, 18));
        b.setClickable(true);
        b.setContentDescription("Pilih gedung");
        b.setOnClickListener(v -> pickBuilding());
        parent.addView(b, Ui.weight(1f));
        return b;
    }

    private String siteName() {
        String s = Json.str(Json.parseOrEmpty(app.store.kv("device.config", "")).optJSONObject("device"), "site_name");
        return s.isEmpty() ? "" : " " + s;
    }

    private void updateBuildingLabel() {
        JSONArray w = warehouses();
        whBtn.setVisibility(w != null && w.length() > 1 ? View.VISIBLE : View.GONE);
        String sel = app.store.kv("filter.wh", "");
        String name = "";
        for (int i = 0; w != null && i < w.length(); i++) if (sel.equals(Json.str(w.optJSONObject(i), "id"))) name = Json.str(w.optJSONObject(i), "name");
        if (name.isEmpty() && !sel.isEmpty()) app.store.set("filter.wh", null);
        whText.setText(name.isEmpty() ? "Semua gedung" + siteName() : name);
    }

    private void pickBuilding() {
        JSONArray w = warehouses();
        if (w == null) return;
        String[] labels = new String[w.length() + 1];
        labels[0] = "Semua gedung" + siteName();
        String sel = app.store.kv("filter.wh", "");
        int checked = 0;
        for (int i = 0; i < w.length(); i++) {
            JSONObject o = w.optJSONObject(i);
            labels[i + 1] = Json.str(o, "name").isEmpty() ? Json.str(o, "code") : Json.str(o, "name");
            if (sel.equals(Json.str(o, "id"))) checked = i + 1;
        }
        new AlertDialog.Builder(this).setTitle("Tampilkan tugas di").setSingleChoiceItems(labels, checked, (d, which) -> {
            app.store.set("filter.wh", which == 0 ? null : Json.str(w.optJSONObject(which - 1), "id"));
            d.dismiss();
            updateBuildingLabel();
            render();
        }).setNegativeButton("Batal", null).show();
    }

    // ── muat & tampilkan ────────────────────────────────────────────────────
    private void load() { load(false); }

    /** {@code quiet} = muat ulang otomatis: tanpa "Memuat…" dan tanpa kabar galat bila gagal (daftar lama tetap). */
    private void load(boolean quiet) {
        if (quiet && loadBusy) { loadAgain = true; return; }
        if (!quiet) bar.sub.setText("Memuat…");
        final TaskKind k = kind;
        loadBusy = true;
        bg(() -> app.api.tasks(k.code, ""), res -> {
            loadBusy = false;
            if (loadAgain) { loadAgain = false; load(true); }
            if (k != kind) return;
            app.store.set("tasks." + k.code, res.toString());
            rows = res.optJSONArray("tasks") == null ? new JSONArray() : res.optJSONArray("tasks");
            cached = false;
            banner.hide();
            int real = 0;
            for (int i = 0; i < rows.length(); i++) if (rows.optJSONObject(i).optBoolean("counts_as_task", true)) real++;
            patchSummaryCount(k, real);
            render();
        }, e -> {
            loadBusy = false;
            loadAgain = false;
            if (k != kind || quiet) return;
            JSONArray c = Json.parseOrEmpty(app.store.kv("tasks." + k.code, "")).optJSONArray("tasks");
            rows = c == null ? new JSONArray() : c;
            cached = true;
            banner.show(Ui.TONE_WARN, "Offline — menampilkan daftar terakhir di alat. " + friendly(e));
            render();
        });
    }

    /** Jumlah chip ikut daftar yang baru dimuat (ringkasan Beranda bisa lebih tua). */
    private void patchSummaryCount(TaskKind k, int n) {
        JSONObject s = Json.parseOrEmpty(app.store.kv("summary", ""));
        JSONArray ks = s.optJSONArray("kinds");
        for (int i = 0; ks != null && i < ks.length(); i++) {
            JSONObject o = ks.optJSONObject(i);
            if (o != null && k.code.equals(Json.str(o, "code"))) {
                try { o.put("open_count", n); } catch (org.json.JSONException ignored) { return; }
                app.store.set("summary", s.toString());
                buildChips();
                return;
            }
        }
    }

    private List<JSONObject> visible() {
        String term = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        String wh = app.store.kv("filter.wh", "");
        List<JSONObject> out = new ArrayList<>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject t = rows.optJSONObject(i);
            if (t == null) continue;
            if (!wh.isEmpty() && !wh.equals(Json.str(t, "warehouse_id"))) continue;
            if (!term.isEmpty()) {
                String hay = (Json.str(t, "number") + " " + Json.str(t, "title") + " " + Json.str(t, "subtitle") + " " + Json.str(t, "warehouse_name")).toLowerCase(Locale.ROOT);
                if (!hay.contains(term)) continue;
            }
            out.add(t);
        }
        return out;
    }

    private void render() {
        if (list == null) return;
        list.removeAllViews();
        List<JSONObject> v = visible();
        String term = search.getText().toString().trim();
        bar.title.setText(KindLook.of(kind).name);
        bar.sub.setText(v.size() + " dokumen" + (cached ? " · dari alat" : " menunggu"));
        if (v.isEmpty()) { empty(term); return; }
        for (JSONObject t : v) list.addView(card(t));
        if (openSingleMatch) {
            openSingleMatch = false;
            if (v.size() == 1) open(v.get(0));
        }
    }

    private void empty(String term) {
        LinearLayout c = Ui.card(this);
        c.setGravity(Gravity.CENTER_HORIZONTAL);
        c.setPadding(Ui.dp(this, 16), Ui.dp(this, 22), Ui.dp(this, 16), Ui.dp(this, 22));
        c.addView(Ui.iconTile(this, R.drawable.ic_check_circle, Ui.OK, Ui.OK_SOFT, 48, 26, 14));
        TextView a = Ui.plain(this, term.isEmpty() ? (cached ? "Belum ada daftar di alat" : "Semua beres") : "Tidak ada yang cocok", 16, Ui.INK, 800);
        a.setPadding(0, Ui.dp(this, 10), 0, Ui.dp(this, 2));
        a.setGravity(Gravity.CENTER);
        c.addView(a);
        TextView b = Ui.plain(this, term.isEmpty()
                ? (cached ? "Sambungkan ke ERP lalu tekan muat ulang." : "Tidak ada dokumen terbuka di gedung Anda untuk tugas ini.")
                : "Coba kata lain, atau pilih \"Semua gedung\".", 13, Ui.MUTED, 500);
        b.setGravity(Gravity.CENTER);
        c.addView(b);
        list.addView(c);
    }

    private View card(JSONObject t) {
        String doc = Json.str(t, "doc_id");
        int pending = app.store.countForDoc(kind.code, doc, OutboxItem.PENDING);
        boolean offline = app.store.snapshot(kind.code, doc) != null;
        LinearLayout c = Ui.card(this);
        LinearLayout r1 = Ui.row(this);
        TextView no = Ui.plain(this, Json.str(t, "number"), 15, Ui.INK, 800);
        no.setSingleLine(true);
        r1.addView(no, Ui.weight(1f));
        String st = Json.str(t, "status_label");
        if (!st.isEmpty()) {
            // Cek muat: hijau = siap muat, oranye = belum (masih diambil / dieskalasi). Jenis lain biru.
            boolean hasReady = t.has("ready"), ready = t.optBoolean("ready");
            int fg = !hasReady ? Ui.BRAND : ready ? Ui.OK : Ui.WARN, bg = !hasReady ? Ui.BRAND_SOFT : ready ? Ui.OK_SOFT : Ui.WARN_SOFT;
            TextView p = Ui.pill(r1, st, fg, bg);
            p.setBackground(Ui.round(this, bg, 6, 0, 0));
            p.setMaxWidth(Ui.dp(this, 180));
        }
        c.addView(r1);
        JSONArray working = t.optJSONArray("working");
        String who = workingText(working);
        if (!who.isEmpty()) {
            boolean mine = mineOnly(working);
            TextView w = Ui.plain(this, who, 12, mine ? Ui.BRAND : Ui.WARN, 800);
            w.setBackground(Ui.round(this, mine ? Ui.BRAND_SOFT : Ui.WARN_SOFT, 6, 0, 0));
            w.setPadding(Ui.dp(this, 8), Ui.dp(this, 3), Ui.dp(this, 8), Ui.dp(this, 3));
            LinearLayout.LayoutParams wp = Ui.wrap();
            wp.setMargins(0, Ui.dp(this, 6), 0, 0);
            c.addView(w, wp);
        }
        String title = Json.str(t, "title"), subtitle = Json.str(t, "subtitle");
        TextView ti = Ui.plain(this, title, 14, Ui.INK, 600);
        ti.setPadding(0, Ui.dp(this, 4), 0, 0);
        c.addView(ti);
        LinearLayout r3 = Ui.row(this);
        r3.setPadding(0, Ui.dp(this, 4), 0, 0);
        r3.addView(Ui.icon(this, R.drawable.ic_pin, Ui.MUTED, 14));
        String ship = shipText(Json.str(t, "ship_date"));
        TextView wh = Ui.plain(this, Json.str(t, "warehouse_name") + (subtitle.isEmpty() ? "" : " · " + subtitle) + (ship.isEmpty() ? "" : " · " + ship),
                12, Ui.MUTED, 600);
        wh.setPadding(Ui.dp(this, 5), 0, 0, 0);
        r3.addView(wh, Ui.weight(1f));
        c.addView(r3);
        int exp = t.optInt("expected_count"), done = t.optInt("done_count");
        if (exp > 0) {
            LinearLayout r4 = Ui.row(this);
            r4.setPadding(0, Ui.dp(this, 8), 0, 0);
            ProgressBar pb = Ui.bar(this, Ui.OK, 8);
            pb.setProgress(Math.min(100, done * 100 / exp));
            r4.addView(pb, new LinearLayout.LayoutParams(0, Ui.dp(this, 8), 1f));
            TextView n = Ui.plain(this, done + " / " + exp + " roll", 12, Ui.MUTED, 700);
            n.setPadding(Ui.dp(this, 10), 0, 0, 0);
            r4.addView(n);
            c.addView(r4);
        }
        if (pending > 0 || offline) {
            TextView x = Ui.plain(this, pending > 0 ? "⟳ " + pending + " kiriman menunggu sinyal" : "✓ Tersimpan di alat · bisa dikerjakan offline", 12,
                    pending > 0 ? Ui.WARN : Ui.OK, 700);
            x.setPadding(0, Ui.dp(this, 6), 0, 0);
            c.addView(x);
        }
        c.setClickable(true);
        c.setFocusable(true);
        c.setOnClickListener(v -> openChecked(t));
        return c;
    }

    /** Dokumen sedang dibuka operator lain → tanya dulu (keputusan pemilik 7 Des: cegah kerja dobel, bukan kunci). */
    private void openChecked(JSONObject t) {
        JSONArray w = t.optJSONArray("working");
        if (w == null || w.length() == 0 || mineOnly(w)) { open(t); return; }
        Ui.confirm(this, "Sedang dikerjakan orang lain", workingText(w) + ".\n\nKoordinasikan dulu supaya tidak dikerjakan dobel. Tetap buka dokumen ini?",
                "Tetap buka", () -> open(t));
    }

    // ── pindai barcode dokumen ──────────────────────────────────────────────
    private void scanDocBarcode() {
        C72HardwareAdapter hw = app.hardware;
        app.radio.execute(() -> {
            boolean ok = hw.openBarcode(new C72HardwareAdapter.BarcodeListener() {
                public void onBarcode(String data, String sym) {
                    hw.stopBarcode();
                    runOnUiThread(() -> { openSingleMatch = true; search.setText(data == null ? "" : data.trim()); });
                }
                public void onBarcodeError(String reason) { runOnUiThread(() -> banner.show(Ui.TONE_WARN, "Barcode tidak terbaca. Coba lagi atau ketik nomornya.")); }
            });
            if (!ok || !hw.startBarcode()) runOnUiThread(() -> {
                search.requestFocus();
                banner.show(Ui.TONE_INFO, "Pemindai barcode tidak tersedia — ketik nomor dokumen di kolom cari.");
            });
        });
    }

    private void open(JSONObject t) {
        String num = Json.str(t, "number"), wh = Json.str(t, "warehouse_name");
        app.store.set("last.kind", kind.code);
        app.store.set("last.doc", Json.obj("kind", kind.code, "doc_id", Json.str(t, "doc_id"), "number", num,
                "title", Json.str(t, "title"), "wh_name", wh).toString());
        Intent i = new Intent(this, kind == TaskKind.REGISTRATION ? RegistrationActivity.class : ScanActivity.class);
        i.putExtra("kind", kind.code);
        i.putExtra("doc_id", Json.str(t, "doc_id"));
        i.putExtra("title", num);
        i.putExtra("wh_name", wh);
        startActivity(i);
    }
}
