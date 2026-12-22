package id.kainnusantara.handheld;

import android.content.Intent;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.ManualIssue;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.TaskKind;

/**
 * Beranda (gaya aplikasi HP ERP): app bar "Halo, nama" + lokasi, status alat (koneksi · antrean · RFID), lanjutkan
 * dokumen terakhir, ubin per JENIS tugas yang diizinkan beserta jumlah dokumen terbuka (hanya dari gedung cakupan
 * perangkat ∩ lokasi kerja operator — disaring ERP), tab bawah. Alat teknis ada di tab Lainnya.
 */
public final class HomeActivity extends BaseActivity {
    private Ui.Bar bar;
    private TextView queueBadge, tasksBadge, netVal, queueVal, radioVal;
    private Ui.Banner banner;
    private LinearLayout resume, grid;
    /** C5-BKL (0.5.2-lab): ubin "Barang Keluar" — hanya bila {@code features.manual_issue} (izin BKL + pindai). */
    private View bklTile;
    private final Map<String, TextView[]> tiles = new HashMap<>();
    private boolean summaryBusy, summaryAgain;
    /** Angka tugas & status menyegar sendiri tiap 60 dtk (5 menit bila aliran seketika tersambung) selama Beranda terbuka. */
    private final Runnable autoRefresh = new Runnable() {
        public void run() {
            if (isFinishing()) return;
            showStatus();
            refreshSummary();
            app.main.postDelayed(this, pollDelay(60_000));
        }
    };

    /** Muat diam ringkasan; sinyal yang datang saat muat berjalan cukup memicu SATU muat ulang susulan. */
    private void refreshSummary() {
        if (!app.online) return;
        if (summaryBusy) { summaryAgain = true; return; }
        summaryBusy = true;
        bg(() -> app.api.summary(), s -> {
            summaryBusy = false;
            app.store.set("summary", s.toString());
            applySummary(s);
            showStatus();
            if (summaryAgain) { summaryAgain = false; refreshSummary(); }
        }, e -> { summaryBusy = false; summaryAgain = false; });
    }

    /** Detak "sedang dikerjakan" (topik hanya presence) tidak mengubah angka Beranda → abaikan. */
    @Override
    protected void onLive(JSONObject change) {
        JSONArray t = change.optJSONArray("topics");
        if (t != null && t.length() == 1 && "presence".equals(t.optString(0))) return;
        refreshSummary();
    }
    @Override protected void onLiveResync() { refreshSummary(); }

    @Override
    protected void onLiveStatus(String prev, String now) {
        if ("live".equals(prev) && !"live".equals(now)) {
            app.main.removeCallbacks(autoRefresh);
            app.main.postDelayed(autoRefresh, 60_000);
        }
    }

    @Override
    protected void onPause() {
        app.main.removeCallbacks(autoRefresh);
        super.onPause();
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout root = Ui.screen(this);
        bar = Ui.appBar(root, "Halo", "");
        queueBadge = Ui.action(bar, R.drawable.ic_upload, "Antrean kirim", true, v -> startActivity(new Intent(this, OutboxActivity.class)));
        LinearLayout body = Ui.scrollBody(root);
        LinearLayout st = Ui.row(this);
        body.addView(st, Ui.fill());
        netVal = statTile(st, "Koneksi");
        queueVal = statTile(st, "Antrean kirim");
        radioVal = statTile(st, "Alat RFID");
        banner = Ui.banner(body);
        resume = Ui.col(this);
        body.addView(resume, Ui.fill());
        body.addView(infoTile());   // kartu membawa jarak atas/bawahnya sendiri
        bklTile = bklTile();
        body.addView(bklTile);
        Ui.section(body, "Tugas Saya");
        grid = Ui.col(this);
        body.addView(grid, Ui.fill());
        buildTiles();
        tasksBadge = Ui.tabBar(this, root, Ui.TAB_HOME);
    }

    /** ADAPTASI P3 (0.5.0-lab) — ubin "Info roll": tahan picu di dekat roll → tag terkuat → data, riwayat & dokumen roll. */
    private View infoTile() {
        LinearLayout c = Ui.card(this);
        c.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 10));
        LinearLayout r = Ui.row(this);
        r.setMinimumHeight(Ui.dp(this, 48));
        r.addView(Ui.iconTile(this, R.drawable.ic_info, Ui.BRAND, Ui.BRAND_SOFT, 40, 20, 12));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 6), 0);
        tx.addView(Ui.plain(this, "Info roll", 16, Ui.INK, 800));
        TextView s = Ui.plain(this, "Tahan picu di dekat roll — lihat data, riwayat & dokumennya", 12, Ui.MUTED, 500);
        s.setMaxLines(2);
        tx.addView(s);
        r.addView(tx, Ui.weight(1f));
        r.addView(Ui.icon(this, R.drawable.ic_chevron, Ui.FAINT, 20));
        c.addView(r);
        c.setClickable(true);
        c.setFocusable(true);
        c.setContentDescription("Info roll");
        c.setOnClickListener(v -> startActivity(new Intent(this, RollInfoActivity.class)));
        return c;
    }

    /** C5-BKL (pemilik 22 Des 2026) — ubin "Barang Keluar": pindai tumpukan roll utuh yang keluar → BKL di ERP. */
    private View bklTile() {
        LinearLayout c = Ui.card(this);
        c.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 10));
        LinearLayout r = Ui.row(this);
        r.setMinimumHeight(Ui.dp(this, 48));
        r.addView(Ui.iconTile(this, R.drawable.ic_send, Ui.WARN, Ui.WARN_SOFT, 40, 20, 12));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 6), 0);
        tx.addView(Ui.plain(this, "Barang Keluar", 16, Ui.INK, 800));
        TextView s = Ui.plain(this, "Pindai tumpukan roll yang keluar (roll utuh) — tercatat di ERP", 12, Ui.MUTED, 500);
        s.setMaxLines(2);
        tx.addView(s);
        r.addView(tx, Ui.weight(1f));
        r.addView(Ui.icon(this, R.drawable.ic_chevron, Ui.FAINT, 20));
        c.addView(r);
        c.setClickable(true);
        c.setFocusable(true);
        c.setContentDescription("Barang Keluar");
        c.setOnClickListener(v -> startActivity(new Intent(this, ManualIssueActivity.class)));
        c.setVisibility(View.GONE);
        return c;
    }

    /** Ubin Barang Keluar: {@code features.manual_issue} dari {@code /me} (login) atau ringkasan terakhir. */
    private void showFeatures() {
        boolean on = ManualIssue.featureOn(Json.parseOrEmpty(app.store.kv("me", "")), Json.parseOrEmpty(app.store.kv("summary", "")));
        bklTile.setVisibility(on ? View.VISIBLE : View.GONE);
    }

    private TextView statTile(LinearLayout row, String label) {
        LinearLayout t = Ui.col(this);
        t.setBackground(Ui.round(this, Ui.CARD, 12, Ui.LINE, 1));
        t.setPadding(Ui.dp(this, 10), Ui.dp(this, 8), Ui.dp(this, 10), Ui.dp(this, 8));
        t.addView(Ui.plain(this, label, 11, Ui.MUTED, 700));
        TextView v = Ui.plain(this, "…", 13, Ui.INK, 800);
        v.setSingleLine(true);
        t.addView(v);
        LinearLayout.LayoutParams p = Ui.weight(1f);
        p.setMargins(row.getChildCount() == 0 ? 0 : Ui.dp(this, 8), 0, 0, 0);
        row.addView(t, p);
        return v;
    }

    private List<TaskKind> allowedKinds() {
        JSONArray kinds = Json.parseOrEmpty(app.store.kv("me", "")).optJSONArray("kinds");
        Map<String, Boolean> allowed = new HashMap<>();
        for (int i = 0; kinds != null && i < kinds.length(); i++) allowed.put(Json.str(kinds.optJSONObject(i), "code"), kinds.optJSONObject(i).optBoolean("allowed"));
        List<TaskKind> out = new ArrayList<>();
        for (TaskKind k : TaskKind.values()) if (allowed.isEmpty() || Boolean.TRUE.equals(allowed.get(k.code))) out.add(k);
        return out;
    }

    private void buildTiles() {
        grid.removeAllViews();
        tiles.clear();
        List<TaskKind> ks = allowedKinds();
        if (ks.isEmpty()) {
            LinearLayout c = Ui.card(this);
            Ui.body(c, "Akun ini belum punya izin tugas gudang. Minta admin menambahkan izin di ERP.");
            grid.addView(c);
            return;
        }
        LinearLayout row = null;
        for (int i = 0; i < ks.size(); i++) {
            if (i % 2 == 0) {
                row = Ui.row(this);
                row.setGravity(Gravity.TOP);
                LinearLayout.LayoutParams rp = Ui.fill();
                rp.setMargins(0, 0, 0, Ui.dp(this, 10));
                grid.addView(row, rp);
            }
            row.addView(tile(ks.get(i)), tileParams(i % 2 == 1));
        }
        if (ks.size() % 2 == 1 && row != null) row.addView(new View(this), tileParams(true));
    }

    private LinearLayout.LayoutParams tileParams(boolean right) {
        LinearLayout.LayoutParams p = Ui.weight(1f);
        p.setMargins(right ? Ui.dp(this, 5) : 0, 0, right ? 0 : Ui.dp(this, 5), 0);
        return p;
    }

    private View tile(TaskKind k) {
        KindLook look = KindLook.of(k);
        LinearLayout t = Ui.col(this);
        t.setBackground(Ui.round(this, Ui.CARD, 14, Ui.LINE, 1));
        t.setPadding(Ui.dp(this, 12), Ui.dp(this, 12), Ui.dp(this, 12), Ui.dp(this, 12));
        LinearLayout head = Ui.row(this);
        head.addView(Ui.iconTile(this, look.icon, look.fg, look.bg, 32, 18, 9));
        TextView name = Ui.plain(this, look.name, 13, Ui.MUTED, 800);
        name.setPadding(Ui.dp(this, 8), 0, 0, 0);
        name.setMaxLines(2);
        head.addView(name, Ui.weight(1f));
        t.addView(head);
        TextView count = Ui.plain(this, "–", 28, Ui.INK, 800);
        count.setPadding(0, Ui.dp(this, 6), 0, 0);
        t.addView(count);
        TextView sub = Ui.plain(this, look.hint, 12, Ui.MUTED, 500);
        sub.setMaxLines(2);
        t.addView(sub);
        t.setClickable(true);
        t.setFocusable(true);
        t.setContentDescription(look.name);
        t.setOnClickListener(v -> open(k));
        tiles.put(k.code, new TextView[]{count, sub});
        return t;
    }

    @Override
    protected void onResume() {
        super.onResume();
        JSONObject me = Json.parseOrEmpty(app.store.kv("me", ""));
        JSONObject u = me.optJSONObject("user"), d = me.optJSONObject("device");
        JSONObject cfg = Json.parseOrEmpty(app.store.kv("device.config", "")).optJSONObject("device");
        String first = Json.str(u, "name").trim().split("\\s+")[0];
        bar.title.setText(first.isEmpty() ? "Halo" : "Halo, " + first);
        String place = Json.str(cfg, "site_name");
        if (place.isEmpty()) {
            StringBuilder whs = new StringBuilder();
            JSONArray w = me.optJSONArray("warehouses");
            for (int i = 0; w != null && i < w.length(); i++) whs.append(i == 0 ? "" : ", ").append(Json.str(w.optJSONObject(i), "code"));
            place = whs.toString();
        }
        bar.sub.setText((place.isEmpty() ? "Gudang belum diatur" : place) + " · " + Json.str(d, "code"));
        showStatus();
        showResume();
        applySummary(Json.parseOrEmpty(app.store.kv("summary", "")));
        bg(() -> app.api.summary(), s -> {
            app.store.set("summary", s.toString());
            applySummary(s);
            showStatus();
        }, e -> {
            showStatus();
            banner.show(Ui.TONE_WARN, "Tidak tersambung ke ERP — jumlah tugas dari data terakhir di alat.");
        });
        app.main.removeCallbacks(autoRefresh);
        app.main.postDelayed(autoRefresh, pollDelay(60_000));
    }

    private void showStatus() {
        int pending = app.store.count(OutboxItem.PENDING), bad = app.store.count(OutboxItem.CONFLICT) + app.store.count(OutboxItem.REJECTED);
        netVal.setText(app.online ? "● Online" : "○ Offline");
        netVal.setTextColor(app.online ? Ui.OK : Ui.WARN);
        queueVal.setText(bad > 0 ? bad + " bermasalah" : pending == 0 ? "0 · beres" : pending + " menunggu");
        queueVal.setTextColor(bad > 0 ? Ui.BAD : pending > 0 ? Ui.WARN : Ui.INK);
        Ui.badgeCount(queueBadge, pending + bad);
        boolean radioBad = !app.hardwareError.isEmpty();
        radioVal.setText(radioBad ? "Galat" : app.simulation() ? "Simulasi" : "Siap");
        radioVal.setTextColor(radioBad ? Ui.BAD : app.simulation() ? Ui.WARN : Ui.OK);
        if (radioBad) banner.show(Ui.TONE_BAD, "Radio RFID galat: " + app.hardwareError + ". Buka Lainnya › Diagnostik.");
        else if (app.simulation()) banner.show(Ui.TONE_WARN, "Mode simulasi aktif — bacaan bukan dari radio.");
        else banner.hide();
    }

    private void showResume() {
        resume.removeAllViews();
        JSONObject last = Json.parseOrEmpty(app.store.kv("last.doc", ""));
        TaskKind k = TaskKind.of(Json.str(last, "kind"));
        if (k == null || Json.str(last, "doc_id").isEmpty()) return;
        KindLook look = KindLook.of(k);
        LinearLayout c = Ui.card(this);
        c.setPadding(0, 0, 0, 0);
        TextView h = Ui.plain(this, "Lanjutkan pekerjaan", 14, Ui.INK, 800);
        h.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 14), Ui.dp(this, 10));
        c.addView(h);
        View line = new View(this);
        line.setBackgroundColor(Ui.LINE);
        c.addView(line, Ui.lp(-1, Math.max(1, Ui.dp(this, 1))));
        LinearLayout r = Ui.row(this);
        r.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 10));
        r.addView(Ui.iconTile(this, look.icon, look.fg, look.bg, 36, 20, 10));
        LinearLayout tx = Ui.col(this);
        tx.setPadding(Ui.dp(this, 10), 0, 0, 0);
        TextView a = Ui.plain(this, Json.str(last, "number") + " · " + look.name, 14, Ui.INK, 800);
        a.setSingleLine(true);
        tx.addView(a);
        TextView s = Ui.plain(this, Json.str(last, "title"), 12, Ui.MUTED, 500);
        s.setSingleLine(true);
        tx.addView(s);
        r.addView(tx, Ui.weight(1f));
        r.addView(Ui.icon(this, R.drawable.ic_chevron, Ui.FAINT, 20));
        c.addView(r);
        c.setClickable(true);
        c.setOnClickListener(v -> {
            Intent i = new Intent(this, k == TaskKind.REGISTRATION ? RegistrationActivity.class : ScanActivity.class);
            i.putExtra("kind", k.code);
            i.putExtra("doc_id", Json.str(last, "doc_id"));
            i.putExtra("title", Json.str(last, "number"));
            i.putExtra("wh_name", Json.str(last, "wh_name"));
            startActivity(i);
        });
        resume.addView(c);
    }

    private void applySummary(JSONObject s) {
        showFeatures();
        JSONArray ks = s.optJSONArray("kinds");
        int total = 0;
        for (int i = 0; ks != null && i < ks.length(); i++) {
            JSONObject k = ks.optJSONObject(i);
            TextView[] t = tiles.get(Json.str(k, "code"));
            TaskKind tk = TaskKind.of(Json.str(k, "code"));
            if (t == null || tk == null || !k.optBoolean("allowed")) continue;
            int n = k.optInt("open_count");
            total += n;
            t[0].setText(String.valueOf(n));
            t[0].setTextColor(n > 0 ? Ui.INK : Ui.FAINT);
            t[1].setText(n > 0 ? KindLook.of(tk).hint : "Tidak ada dokumen");
        }
        if (tasksBadge != null) Ui.badgeCount(tasksBadge, total);
    }

    private void open(TaskKind k) {
        app.store.set("last.kind", k.code);
        Intent i = new Intent(this, TaskListActivity.class);
        i.putExtra("kind", k.code);
        startActivity(i);
    }

    @Override
    protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); }
}
