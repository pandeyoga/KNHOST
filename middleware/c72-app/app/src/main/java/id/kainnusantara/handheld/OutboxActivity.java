package id.kainnusantara.handheld;

import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;

import id.kainnusantara.handheld.core.ErrorPolicy;
import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.OutboxItem;
import id.kainnusantara.handheld.core.Pin;

/**
 * Antrean kirim: status tiap kiriman (label berwarna + teks), kirim sekarang, peninjauan ber-PIN (kirim ulang item
 * tertahan dengan ID SAMA, atau arsipkan konflik setelah ditinjau — bukti TIDAK dihapus), ekspor JSON untuk diagnosis.
 */
public final class OutboxActivity extends BaseActivity {
    private LinearLayout list;
    private Ui.Bar bar;
    private Ui.Banner banner;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout root = Ui.screen(this);
        bar = Ui.subHead(this, root, "Antrean kirim", "");
        Ui.action(bar, R.drawable.ic_refresh, "Muat ulang", false, v -> render());
        LinearLayout body = Ui.scrollBody(root);
        banner = Ui.banner(body);
        list = Ui.col(this);
        body.addView(list, Ui.fill());
        TextView export = Ui.plain(this, "Ekspor antrean (JSON) untuk teknisi", 14, Ui.BRAND, 700);
        export.setGravity(android.view.Gravity.CENTER);
        export.setPadding(0, Ui.dp(this, 14), 0, Ui.dp(this, 10));
        export.setOnClickListener(v -> export());
        body.addView(export, Ui.fill());
        LinearLayout foot = Ui.footer(root);
        Ui.action(foot, R.drawable.ic_upload, "Kirim sekarang", v -> { app.requestSync(); banner.show(Ui.TONE_MUTED, "Mengirim…"); app.main.postDelayed(this::render, 1500); });
    }

    @Override protected void onResume() { super.onResume(); render(); }

    private void render() {
        int pending = app.store.count(OutboxItem.PENDING), bad = app.store.count(OutboxItem.CONFLICT) + app.store.count(OutboxItem.REJECTED),
                held = app.store.count(OutboxItem.BLOCKED);
        bar.sub.setText(pending + " menunggu · " + (bad + held) + " perlu ditinjau");
        if (!app.online) banner.show(Ui.TONE_WARN, "Offline — kiriman tersimpan aman di alat dan terkirim otomatis saat ada sinyal.");
        else if (app.lastPass != null && app.lastPass.blockedBy != null && app.lastPass.blockedBy != ErrorPolicy.Action.RETRY)
            banner.show(Ui.TONE_WARN, ErrorPolicy.label(app.lastPass.blockedBy));
        else if (pending == 0 && bad == 0 && held == 0) banner.show(Ui.TONE_OK, "Semua kiriman sudah diterima ERP.");
        else banner.hide();
        list.removeAllViews();
        List<OutboxItem> items = app.store.recent(200);
        if (items.isEmpty()) {
            LinearLayout c = Ui.card(this);
            Ui.body(c, "Belum ada kiriman dari alat ini.");
            list.addView(c);
            return;
        }
        for (OutboxItem it : items) list.addView(card(it));
    }

    private View card(OutboxItem it) {
        LinearLayout c = Ui.card(this);
        LinearLayout r = Ui.row(this);
        TextView t = Ui.plain(this, it.label, 15, Ui.INK, 800);
        t.setMaxLines(2);
        r.addView(t, Ui.weight(1f));
        int[] tone = tone(it.status);
        TextView p = Ui.pill(r, statusLabel(it), tone[0], tone[1]);
        p.setBackground(Ui.round(this, tone[1], 6, 0, 0));
        c.addView(r);
        String who = app.store.kv("user.name." + it.userId, "");
        c.addView(Ui.plain(this, typeLabel(it) + " · " + wib(it.createdMs) + (who.isEmpty() ? "" : " · " + who), 12, Ui.MUTED, 600));
        if (!it.lastError.isEmpty()) {
            TextView e = Ui.plain(this, it.lastError, 13, OutboxItem.PENDING.equals(it.status) ? Ui.WARN : Ui.BAD, 600);
            e.setPadding(0, Ui.dp(this, 4), 0, 0);
            c.addView(e);
        }
        if (OutboxItem.BLOCKED.equals(it.status) || OutboxItem.CONFLICT.equals(it.status) || OutboxItem.REJECTED.equals(it.status)) {
            LinearLayout g = Ui.col(this);
            g.setPadding(0, Ui.dp(this, 8), 0, 0);
            c.addView(g);
            Ui.action(g, R.drawable.ic_settings, "Tinjau (perlu PIN)", v -> review(it)).tone(android.graphics.Color.WHITE, Ui.INK, Ui.LINE2);
        }
        return c;
    }

    private static String typeLabel(OutboxItem it) {
        switch (it.type) {
            case "batch": return "registration".equals(it.kind) ? "Daftar Awal" : "Hasil pindai";
            case "complete": return "Selesaikan dokumen";
            case "tag_confirm": return "Konfirmasi tag baru";
            case "tag_fail": return "Catatan tulis gagal";
            default: return it.type;
        }
    }

    private static String statusLabel(OutboxItem it) {
        switch (it.status) {
            case OutboxItem.PENDING: return it.attempts == 0 ? "Menunggu" : "Dicoba ulang " + it.attempts + "×";
            case OutboxItem.DONE: return "Terkirim";
            case OutboxItem.CONFLICT: return "Bermasalah";
            case OutboxItem.REJECTED: return "Ditolak";
            case OutboxItem.BLOCKED: return "Tertahan";
            case OutboxItem.ARCHIVED: return "Diarsipkan";
            default: return it.status;
        }
    }

    private static int[] tone(String status) {
        switch (status) {
            case OutboxItem.DONE: return new int[]{Ui.OK, Ui.OK_SOFT};
            case OutboxItem.PENDING: return new int[]{Ui.BRAND, Ui.BRAND_SOFT};
            case OutboxItem.BLOCKED: return new int[]{Ui.WARN, Ui.WARN_SOFT};
            case OutboxItem.CONFLICT: case OutboxItem.REJECTED: return new int[]{Ui.BAD, Ui.BAD_SOFT};
            default: return new int[]{Ui.MUTED, Ui.GREY_SOFT};
        }
    }

    private void review(OutboxItem it) {
        LinearLayout box = Ui.dialogBox(this);
        Ui.muted(box, "Kirim ulang memakai ID & isi SAMA (aman, tidak menggandakan). Arsipkan = tandai sudah ditinjau; bukti tetap tersimpan.");
        EditText pin = Ui.field(box, "PIN", "", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        new android.app.AlertDialog.Builder(this).setTitle(it.label).setView(box)
                .setPositiveButton("Kirim ulang", (d, w) -> act(it, pin.getText().toString(), OutboxItem.PENDING))
                .setNeutralButton("Arsipkan", (d, w) -> act(it, pin.getText().toString(), OutboxItem.ARCHIVED))
                .setNegativeButton("Batal", null).show();
    }

    private void act(OutboxItem it, String pin, String to) {
        String err = Pin.check(app.store, pin, System.currentTimeMillis());
        if (err != null) { banner.show(Ui.TONE_BAD, err); return; }
        it.status = to;
        it.nextDueMs = 0;
        app.store.update(it);
        app.store.audit("Antrean " + it.id + " → " + to + " (ditinjau ber-PIN)");
        if (OutboxItem.PENDING.equals(to)) app.requestSync();
        render();
    }

    private void export() {
        JSONArray a = new JSONArray();
        for (OutboxItem it : app.store.recent(5000)) {
            a.put(Json.obj("id", it.id, "type", it.type, "status", it.status, "kind", it.kind, "doc_id", it.docId, "user_id", it.userId,
                    "attempts", it.attempts, "created", Json.iso(it.createdMs), "last_error", it.lastError, "label", it.label,
                    "body", Json.parseOrEmpty(it.body), "response", Json.parseOrEmpty(it.response)));
        }
        try {
            File dir = getExternalFilesDir("ekspor");
            File f = new File(dir, "antrean-" + System.currentTimeMillis() + ".json");
            try (FileOutputStream o = new FileOutputStream(f)) { o.write(Json.obj("exported_at", Json.now(), "items", a).toString(2).getBytes(StandardCharsets.UTF_8)); }
            Ui.alert(this, "Ekspor selesai", "Berkas: " + f.getAbsolutePath() + "\n(ambil lewat USB/adb). Berisi bukti pindai — jangan disebar.");
        } catch (Exception e) {
            banner.show(Ui.TONE_BAD, "Ekspor gagal: " + e.getMessage());
        }
    }
}
