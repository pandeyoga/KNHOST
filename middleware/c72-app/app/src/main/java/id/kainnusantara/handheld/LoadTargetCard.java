package id.kainnusantara.handheld;

import android.content.Context;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.Set;

import id.kainnusantara.handheld.core.LoadTarget;
import id.kainnusantara.handheld.core.Snapshot;

/**
 * GRG — kartu target cek muat "Kirim makloon" di atas penghitung (spec greige keluar per yard §8.2), mis.
 * "Terpindai 4.980 / 5.000 yard · 32 roll · batas 4.850–5.150". Warna: abu-abu = di bawah batas bawah, hijau = di dalam
 * batas, merah = di atas batas atas; status juga ditulis (bukan warna saja). Hanya tampilan — semua hitungan di
 * {@link LoadTarget} (diuji di host). C5-RADAR (ulasan I2): RINGKAS ±39 dp — baris 1 "Terpindai … · N roll", baris 2
 * "batas … · status"; diketuk = teks utuh.
 */
final class LoadTargetCard {
    private final Context c;
    private final LinearLayout view;
    private final FrameLayout tile;
    private final ImageView icon;
    private final TextView line, hint;
    private String shown = "", full = "";

    /** Dipasang tersembunyi di {@code parent}; tampil begitu snapshot membawa blok {@code makloon}. */
    LoadTargetCard(Context c, LinearLayout parent) {
        this.c = c;
        view = Ui.row(c);
        view.setPadding(Ui.dp(c, 12), Ui.dp(c, 4), Ui.dp(c, 12), Ui.dp(c, 4));
        tile = Ui.iconTile(c, R.drawable.ic_truck, Ui.MUTED, Ui.CARD, 28, 16, 9);
        icon = (ImageView) tile.getChildAt(0);
        view.addView(tile);
        LinearLayout tx = Ui.col(c);
        tx.setPadding(Ui.dp(c, 10), 0, 0, 0);
        line = Ui.plain(c, "", 12, Ui.INK, 800);
        line.setSingleLine(true);
        line.setEllipsize(android.text.TextUtils.TruncateAt.END);
        hint = Ui.plain(c, "", 11, Ui.MUTED, 600);
        hint.setSingleLine(true);
        hint.setEllipsize(android.text.TextUtils.TruncateAt.END);
        tx.addView(line);
        tx.addView(hint);
        view.addView(tx, Ui.weight(1f));
        view.setClickable(true);
        view.setOnClickListener(v -> { if (c instanceof ScanActivity && !full.isEmpty()) ((ScanActivity) c).showFull("Target kirim", full); });
        LinearLayout.LayoutParams p = Ui.fill();
        p.setMargins(0, 0, 0, Ui.dp(c, 4));
        parent.addView(view, p);
        view.setVisibility(View.GONE);
    }

    /** @param t null = dokumen tanpa blok {@code makloon} → kartu disembunyikan. */
    void show(LoadTarget t, Snapshot s, Set<String> seenEpcs) {
        if (t == null || s == null) { view.setVisibility(View.GONE); shown = ""; full = ""; return; }
        LoadTarget.Card card = t.card(s, seenEpcs);
        LoadTarget.Status st = card.status;
        String text = card.shortLine, sub = card.bounds.isEmpty() ? card.hint : card.bounds + " · " + card.hint;
        full = card.line + "\n" + card.hint;
        view.setVisibility(View.VISIBLE);
        String key = st + "|" + text + "|" + sub;
        if (key.equals(shown)) return;
        shown = key;
        int fg = st == LoadTarget.Status.PAS ? Ui.OK : st == LoadTarget.Status.LEBIH ? Ui.BAD : Ui.MUTED;
        int bg = st == LoadTarget.Status.PAS ? Ui.OK_SOFT : st == LoadTarget.Status.LEBIH ? Ui.BAD_SOFT : Ui.GREY_SOFT;
        view.setBackground(Ui.round(c, bg, 14, fg, 1));
        icon.setColorFilter(fg, android.graphics.PorterDuff.Mode.SRC_IN);
        line.setText(text);
        line.setTextColor(st == LoadTarget.Status.KURANG ? Ui.INK : fg);
        hint.setText(sub);
        hint.setTextColor(fg);
        view.setContentDescription(card.line + ". " + card.hint);
    }
}
