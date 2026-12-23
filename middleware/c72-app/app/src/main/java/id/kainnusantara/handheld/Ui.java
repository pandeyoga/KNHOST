package id.kainnusantara.handheld;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.PorterDuff;
import android.graphics.Typeface;
import android.graphics.drawable.ClipDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.text.InputType;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

/**
 * Pembentuk UI programatik (tanpa pustaka tambahan — build offline). Gaya disamakan dengan aplikasi HP ERP
 * (frontend/src/styles/mobile.css: app bar biru bergradasi "Halo, nama", kartu putih membulat, ubin berikon warna,
 * tab bawah). Aturan layar handheld: tombol ≥ 48 dp (aksi utama 52 dp), hasil SELALU ikon/teks (warna hanya penguat).
 */
final class Ui {
    private Ui() {}

    // Palet aplikasi HP ERP. Nama lama (INK/MUTED/BG/OK/WARN/BAD/BRAND/CARD/LINE) dipertahankan untuk layar lain.
    static final int INK = Color.rgb(28, 28, 30), MUTED = Color.rgb(107, 107, 115), BG = Color.rgb(244, 245, 248),
            CARD = Color.WHITE, LINE = Color.rgb(239, 240, 242), LINE2 = Color.rgb(229, 229, 234),
            BRAND = Color.rgb(0, 88, 204), BRAND2 = Color.rgb(47, 123, 234), BRAND_SOFT = Color.rgb(229, 238, 250), BRAND_DARK = Color.rgb(0, 63, 148),
            OK = Color.rgb(27, 127, 75), OK_SOFT = Color.rgb(230, 246, 236),
            WARN = Color.rgb(138, 83, 0), WARN_SOFT = Color.rgb(255, 244, 229),
            BAD = Color.rgb(180, 35, 24), BAD_SOFT = Color.rgb(253, 236, 236),
            INDIGO = Color.rgb(75, 73, 184), INDIGO_SOFT = Color.rgb(238, 238, 251),
            GREY_SOFT = Color.rgb(241, 242, 244), FAINT = Color.rgb(181, 184, 192);

    static int dp(Context c, float v) { return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics()); }

    static Typeface font(int w) { return Typeface.create(Typeface.SANS_SERIF, w, false); }

    static GradientDrawable round(Context c, int fill, float radiusDp, int stroke, float strokeDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(c, radiusDp));
        if (strokeDp > 0) g.setStroke(Math.max(1, dp(c, strokeDp)), stroke);
        return g;
    }

    static LinearLayout.LayoutParams lp(int w, int h) { return new LinearLayout.LayoutParams(w, h); }
    static LinearLayout.LayoutParams fill() { return lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT); }
    static LinearLayout.LayoutParams wrap() { return lp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT); }
    static LinearLayout.LayoutParams weight(float w) { return new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, w); }
    static <T extends LinearLayout.LayoutParams> T margins(Context c, T p, int l, int t, int r, int b) { p.setMargins(dp(c, l), dp(c, t), dp(c, r), dp(c, b)); return p; }

    // ── kerangka layar ──────────────────────────────────────────────────────
    /** Halaman bergulir sederhana (layar lain: Login, Antrean, Diagnostik, Tulis tag, Daftar Awal). */
    static LinearLayout page(Activity a) {
        ScrollView s = new ScrollView(a);
        s.setBackgroundColor(BG);
        s.setFillViewport(true);
        LinearLayout l = col(a);
        int p = dp(a, 14);
        l.setPadding(p, p, p, dp(a, 24));
        s.addView(l);
        a.setContentView(s);
        return l;
    }

    /** Kerangka layar baru: kolom penuh berlatar abu muda. Isi = kepala + badan (gulir/ daftar) + kaki. */
    static LinearLayout screen(Activity a) {
        LinearLayout root = col(a);
        root.setBackgroundColor(BG);
        a.setContentView(root);
        return root;
    }

    /** Badan bergulir di antara kepala dan kaki (bobot 1). */
    static LinearLayout scrollBody(LinearLayout root) {
        Context c = root.getContext();
        ScrollView s = new ScrollView(c);
        s.setFillViewport(true);
        LinearLayout l = col(c);
        int p = dp(c, 14);
        l.setPadding(p, dp(c, 12), p, dp(c, 16));
        s.addView(l);
        root.addView(s, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        return l;
    }

    /** Kepala layar: judul + subjudul; {@link #action} menambah tombol ikon di kanan. */
    static final class Bar {
        final LinearLayout view;
        final TextView title, sub;
        Bar(LinearLayout v, TextView t, TextView s) { view = v; title = t; sub = s; }
    }

    /** App bar biru bergradasi (Beranda/Tugas) — sama dengan app bar aplikasi HP ERP. */
    static Bar appBar(LinearLayout root, String title, String sub) {
        Context c = root.getContext();
        LinearLayout bar = row(c);
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TL_BR, new int[]{BRAND, BRAND2});
        bar.setBackground(g);
        bar.setElevation(dp(c, 4));
        bar.setPadding(dp(c, 14), dp(c, 12), dp(c, 10), dp(c, 12));
        FrameLayout mark = iconTile(c, R.drawable.ic_layers, Color.WHITE, Color.argb(41, 255, 255, 255), 34, 18, 10);
        bar.addView(mark);
        LinearLayout t = col(c);
        t.setPadding(dp(c, 10), 0, dp(c, 6), 0);
        TextView a = plain(c, title, 17, Color.WHITE, 800);
        TextView b = plain(c, sub, 14, Color.argb(235, 255, 255, 255), 500);
        a.setSingleLine(true); a.setEllipsize(TextUtils.TruncateAt.END);
        b.setSingleLine(true); b.setEllipsize(TextUtils.TruncateAt.END);
        t.addView(a);
        t.addView(b);
        bar.addView(t, weight(1f));
        root.addView(bar, fill());
        return new Bar(bar, a, b);
    }

    /** Kepala sub-layar putih dengan tombol kembali (Pindai, Cari roll). */
    static Bar subHead(Activity act, LinearLayout root, String title, String sub) { return subHead(act, root, title, sub, v -> act.finish()); }

    /** Seperti di atas, dengan aksi tombol kembali sendiri (mis. Ubah data roll: tahan selama menyimpan). */
    static Bar subHead(Activity act, LinearLayout root, String title, String sub, View.OnClickListener onBack) {
        LinearLayout bar = row(act);
        bar.setBackgroundColor(Color.WHITE);
        bar.setPadding(dp(act, 4), dp(act, 6), dp(act, 12), dp(act, 6));
        ImageView back = icon(act, R.drawable.ic_back, BRAND, 26);
        FrameLayout bf = new FrameLayout(act);
        bf.addView(back, new FrameLayout.LayoutParams(dp(act, 26), dp(act, 26), Gravity.CENTER));
        bf.setContentDescription("Kembali");
        bf.setOnClickListener(onBack);
        bar.addView(bf, lp(dp(act, 48), dp(act, 48)));
        LinearLayout t = col(act);
        TextView a = plain(act, title, 16, INK, 800);
        TextView b = plain(act, sub, 13, MUTED, 500);
        a.setSingleLine(true); a.setEllipsize(TextUtils.TruncateAt.END);
        b.setSingleLine(true); b.setEllipsize(TextUtils.TruncateAt.END);
        t.addView(a);
        t.addView(b);
        bar.addView(t, weight(1f));
        root.addView(bar, fill());
        View line = new View(act);
        line.setBackgroundColor(LINE);
        root.addView(line, lp(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(act, 1))));
        return new Bar(bar, a, b);
    }

    /** Tombol ikon di kepala (opsional lencana angka merah). Kembalikan lencana (TextView) untuk diperbarui. */
    static TextView action(Bar bar, int icon, String desc, boolean onBlue, View.OnClickListener l) {
        Context c = bar.view.getContext();
        FrameLayout f = new FrameLayout(c);
        View bg = new View(c);
        if (onBlue) bg.setBackground(round(c, Color.argb(36, 255, 255, 255), 12, 0, 0));
        f.addView(bg, new FrameLayout.LayoutParams(dp(c, 44), dp(c, 44), Gravity.CENTER));
        f.addView(icon(c, icon, onBlue ? Color.WHITE : BRAND, 22), new FrameLayout.LayoutParams(dp(c, 22), dp(c, 22), Gravity.CENTER));
        TextView badge = plain(c, "", 11, Color.WHITE, 800);
        badge.setGravity(Gravity.CENTER);
        badge.setMinWidth(dp(c, 18));
        badge.setPadding(dp(c, 4), 0, dp(c, 4), 0);
        badge.setBackground(round(c, BAD, 9, 0, 0));
        badge.setVisibility(View.GONE);
        f.addView(badge, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(c, 18), Gravity.TOP | Gravity.END));
        f.setContentDescription(desc);
        f.setOnClickListener(l);
        bar.view.addView(f, lp(dp(c, 48), dp(c, 48)));
        return badge;
    }

    static void badgeCount(TextView badge, int n) {
        badge.setText(n > 99 ? "99+" : String.valueOf(n));
        badge.setVisibility(n > 0 ? View.VISIBLE : View.GONE);
    }

    /** Pil status kecil (Online/Offline, label status dokumen). */
    static TextView pill(ViewGroup parent, String text, int fg, int bg) {
        Context c = parent.getContext();
        TextView t = plain(c, text, 12, fg, 800);
        t.setBackground(round(c, bg, 999, 0, 0));
        t.setPadding(dp(c, 10), dp(c, 4), dp(c, 10), dp(c, 4));
        t.setSingleLine(true);
        parent.addView(t, wrap());
        return t;
    }

    static void pillTone(TextView t, int fg, int bg) {
        t.setTextColor(fg);
        t.setBackground(round(t.getContext(), bg, 999, 0, 0));
    }

    // ── tab bawah (Beranda · Tugas · Cari roll · Lainnya) ──────────────────
    static final int TAB_HOME = 0, TAB_TASKS = 1, TAB_LOCATE = 2, TAB_MORE = 3;

    /** Tab bawah seperti aplikasi HP ERP. Kembalikan lencana tab Tugas. */
    static TextView tabBar(BaseActivity a, LinearLayout root, int active) {
        View line = new View(a);
        line.setBackgroundColor(LINE2);
        root.addView(line, lp(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(a, 1))));
        LinearLayout bar = row(a);
        bar.setBackgroundColor(Color.WHITE);
        int[] icons = {R.drawable.ic_home, R.drawable.ic_tasks, R.drawable.ic_locate, R.drawable.ic_menu};
        String[] labels = {"Beranda", "Tugas", "Cari roll", "Lainnya"};
        TextView tasksBadge = null;
        for (int i = 0; i < icons.length; i++) {
            final int idx = i;
            boolean on = i == active;
            FrameLayout cell = new FrameLayout(a);
            LinearLayout v = col(a);
            v.setGravity(Gravity.CENTER);
            v.setPadding(0, dp(a, 8), 0, dp(a, 7));
            ImageView ic = icon(a, icons[i], on ? BRAND : MUTED, 22);
            v.addView(ic, lp(dp(a, 22), dp(a, 22)));
            TextView t = plain(a, labels[i], 12, on ? BRAND : MUTED, on ? 800 : 600);
            t.setGravity(Gravity.CENTER);
            v.addView(t, wrap());
            cell.addView(v, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
            if (i == TAB_TASKS) {
                TextView b = plain(a, "", 11, Color.WHITE, 800);
                b.setGravity(Gravity.CENTER);
                b.setMinWidth(dp(a, 18));
                b.setPadding(dp(a, 4), 0, dp(a, 4), 0);
                b.setBackground(round(a, BAD, 9, 0, 0));
                b.setVisibility(View.GONE);
                FrameLayout.LayoutParams bp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(a, 18), Gravity.TOP | Gravity.CENTER_HORIZONTAL);
                bp.setMargins(dp(a, 26), dp(a, 3), 0, 0);
                cell.addView(b, bp);
                tasksBadge = b;
            }
            cell.setContentDescription(labels[i]);
            if (!on || i == TAB_MORE) cell.setOnClickListener(x -> a.openTab(idx));
            bar.addView(cell, weight(1f));
        }
        root.addView(bar, fill());
        return tasksBadge;
    }

    // ── blok isi ────────────────────────────────────────────────────────────
    static LinearLayout col(Context c) { LinearLayout l = new LinearLayout(c); l.setOrientation(LinearLayout.VERTICAL); return l; }

    static LinearLayout row(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    /** Kartu putih membulat (radius 14, garis tipis) — sama dengan .m-card. */
    static LinearLayout card(Context c) {
        LinearLayout l = col(c);
        l.setBackground(round(c, CARD, 14, LINE, 1));
        int p = dp(c, 14);
        l.setPadding(p, dp(c, 12), p, dp(c, 12));
        LinearLayout.LayoutParams lp = fill();
        lp.setMargins(0, dp(c, 5), 0, dp(c, 5));
        l.setLayoutParams(lp);
        return l;
    }

    /** Judul bagian ("Tugas Saya") + opsional tautan di kanan. */
    static LinearLayout section(ViewGroup parent, String title) {
        Context c = parent.getContext();
        LinearLayout r = row(c);
        r.setPadding(dp(c, 2), dp(c, 10), dp(c, 2), dp(c, 6));
        r.addView(plain(c, title, 17, INK, 800), weight(1f));
        parent.addView(r, fill());
        return r;
    }

    static TextView plain(Context c, String s, float sp, int color, int weight) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        t.setTypeface(font(weight));
        return t;
    }

    static TextView text(ViewGroup parent, String s, float sp, int color, boolean bold) {
        TextView t = plain(parent.getContext(), s, sp, color, bold ? 700 : 400);
        t.setPadding(0, dp(parent.getContext(), 3), 0, dp(parent.getContext(), 3));
        parent.addView(t);
        return t;
    }

    static TextView title(ViewGroup p, String s) { return text(p, s, 20, INK, true); }
    static TextView body(ViewGroup p, String s) { return text(p, s, 15, INK, false); }
    static TextView muted(ViewGroup p, String s) { return text(p, s, 13, MUTED, false); }

    static ImageView icon(Context c, int res, int color, int sizeDp) {
        ImageView i = new ImageView(c);
        i.setImageResource(res);
        i.setColorFilter(color, PorterDuff.Mode.SRC_IN);
        i.setLayoutParams(lp(dp(c, sizeDp), dp(c, sizeDp)));
        return i;
    }

    /** Ubin ikon berwarna (kotak membulat berlatar lembut) — sama dengan MiniKpi aplikasi sales. */
    static FrameLayout iconTile(Context c, int res, int fg, int bg, int boxDp, int iconDp, int radiusDp) {
        FrameLayout f = new FrameLayout(c);
        f.setBackground(round(c, bg, radiusDp, 0, 0));
        ImageView i = icon(c, res, fg, iconDp);
        f.addView(i, new FrameLayout.LayoutParams(dp(c, iconDp), dp(c, iconDp), Gravity.CENTER));
        f.setLayoutParams(lp(dp(c, boxDp), dp(c, boxDp)));
        return f;
    }

    /** Garis progres tipis membulat (hijau). */
    static ProgressBar bar(Context c, int color, int heightDp) {
        ProgressBar b = new ProgressBar(c, null, android.R.attr.progressBarStyleHorizontal);
        GradientDrawable track = round(c, LINE, 999, 0, 0);
        ClipDrawable fillD = new ClipDrawable(round(c, color, 999, 0, 0), Gravity.START, ClipDrawable.HORIZONTAL);
        LayerDrawable ld = new LayerDrawable(new android.graphics.drawable.Drawable[]{track, fillD});
        ld.setId(0, android.R.id.background);
        ld.setId(1, android.R.id.progress);
        b.setProgressDrawable(ld);
        b.setMax(100);
        b.setLayoutParams(lp(ViewGroup.LayoutParams.MATCH_PARENT, dp(c, heightDp)));
        return b;
    }

    // ── tombol ──────────────────────────────────────────────────────────────
    /** Tombol besar — primer biru terisi, sekunder putih bergaris tipis. */
    static Button button(ViewGroup parent, String label, boolean primary, View.OnClickListener l) {
        Context c = parent.getContext();
        Button b = new Button(c);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        b.setTypeface(font(800));
        b.setMinHeight(dp(c, 52));
        b.setMinimumHeight(dp(c, 52));
        b.setStateListAnimator(null);
        styleButton(b, primary);
        LinearLayout.LayoutParams lp = fill();
        lp.setMargins(0, dp(c, 5), 0, dp(c, 5));
        b.setLayoutParams(lp);
        b.setOnClickListener(l);
        parent.addView(b);
        return b;
    }

    static void styleButton(Button b, boolean primary) {
        Context c = b.getContext();
        if (primary) { b.setBackground(round(c, BRAND, 14, 0, 0)); b.setTextColor(stateText(Color.WHITE)); }
        else { b.setBackground(round(c, Color.WHITE, 14, LINE2, 1)); b.setTextColor(stateText(INK)); }
    }

    private static ColorStateList stateText(int on) {
        return new ColorStateList(new int[][]{{-android.R.attr.state_enabled}, {}}, new int[]{Color.argb(140, Color.red(on), Color.green(on), Color.blue(on)), on});
    }

    static void tint(Button b, int color) {
        b.setBackground(round(b.getContext(), color, 14, 0, 0));
        b.setTextColor(Color.WHITE);
    }

    /** Tombol aksi berikon (ikon menempel di teks) — dipakai bilah kaki layar baru. */
    static final class Action {
        final LinearLayout view;
        final ImageView icon;
        final TextView label;
        private int fill = BRAND, fg = Color.WHITE, stroke = 0;
        Action(LinearLayout v, ImageView i, TextView t) { view = v; icon = i; label = t; }

        Action set(int iconRes, String text) {
            if (iconRes == 0) icon.setVisibility(View.GONE);
            else { icon.setVisibility(View.VISIBLE); icon.setImageResource(iconRes); }
            label.setText(text);
            return this;
        }

        /** Gaya: biru (utama), hijau (selesai), merah (berhenti), putih bergaris (sekunder). */
        Action tone(int fillColor, int textColor, int strokeColor) { fill = fillColor; fg = textColor; stroke = strokeColor; paint(); return this; }

        Action enabled(boolean on) { view.setEnabled(on); view.setAlpha(on ? 1f : 0.45f); return this; }

        private void paint() {
            Context c = view.getContext();
            view.setBackground(round(c, fill, 14, stroke, stroke == 0 ? 0 : 1));
            icon.setColorFilter(fg, PorterDuff.Mode.SRC_IN);
            label.setTextColor(fg);
        }
    }

    static Action action(ViewGroup parent, int iconRes, String text, View.OnClickListener l) {
        Context c = parent.getContext();
        LinearLayout v = row(c);
        v.setGravity(Gravity.CENTER);
        v.setMinimumHeight(dp(c, 52));
        v.setPadding(dp(c, 12), 0, dp(c, 12), 0);
        ImageView i = icon(c, iconRes == 0 ? R.drawable.ic_check : iconRes, Color.WHITE, 20);
        LinearLayout.LayoutParams ip = lp(dp(c, 20), dp(c, 20));
        ip.setMargins(0, 0, dp(c, 8), 0);
        v.addView(i, ip);
        TextView t = plain(c, text, 16, Color.WHITE, 800);
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        v.addView(t, wrap());
        v.setClickable(true);
        v.setFocusable(true);
        v.setOnClickListener(l);
        parent.addView(v, fill());
        Action a = new Action(v, i, t);
        a.set(iconRes, text).tone(BRAND, Color.WHITE, 0);
        return a;
    }

    /** Tombol ikon persegi putih bergaris (mis. pindai barcode di samping aksi utama). */
    static FrameLayout squareIcon(ViewGroup parent, int iconRes, String desc, View.OnClickListener l) {
        Context c = parent.getContext();
        FrameLayout f = new FrameLayout(c);
        f.setBackground(round(c, Color.WHITE, 14, LINE2, 1));
        f.addView(icon(c, iconRes, INK, 22), new FrameLayout.LayoutParams(dp(c, 22), dp(c, 22), Gravity.CENTER));
        f.setContentDescription(desc);
        f.setOnClickListener(l);
        parent.addView(f, lp(dp(c, 52), dp(c, 52)));
        return f;
    }

    /** Bilah kaki putih (aksi utama di jangkauan jempol). */
    static LinearLayout footer(LinearLayout root) {
        Context c = root.getContext();
        View line = new View(c);
        line.setBackgroundColor(LINE);
        root.addView(line, lp(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(c, 1))));
        LinearLayout f = row(c);
        f.setBackgroundColor(Color.WHITE);
        f.setPadding(dp(c, 14), dp(c, 10), dp(c, 14), dp(c, 12));
        root.addView(f, fill());
        return f;
    }

    /** Chip pil (saringan jenis tugas / status). */
    static Button chip(ViewGroup parent, String label, View.OnClickListener l) {
        Context c = parent.getContext();
        Button b = new Button(c);
        b.setAllCaps(false);
        b.setText(label);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        b.setStateListAnimator(null);
        b.setMinHeight(dp(c, 40));
        b.setMinimumHeight(dp(c, 40));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setPadding(dp(c, 14), 0, dp(c, 14), 0);
        b.setOnClickListener(l);
        LinearLayout.LayoutParams p = lp(ViewGroup.LayoutParams.WRAP_CONTENT, dp(c, 40));
        p.setMargins(0, 0, dp(c, 6), 0);
        parent.addView(b, p);
        chipOn(b, false);
        return b;
    }

    static void chipOn(Button b, boolean on) {
        Context c = b.getContext();
        b.setBackground(on ? round(c, BRAND, 999, 0, 0) : round(c, Color.WHITE, 999, LINE2, 1));
        b.setTextColor(on ? Color.WHITE : INK);
        b.setTypeface(font(on ? 800 : 700));
    }

    /** Baris chip yang bisa digeser ke samping. */
    static LinearLayout chipRow(ViewGroup parent) {
        Context c = parent.getContext();
        HorizontalScrollView h = new HorizontalScrollView(c);
        h.setHorizontalScrollBarEnabled(false);
        LinearLayout r = row(c);
        h.addView(r);
        parent.addView(h, fill());
        return r;
    }

    // ── kabar (banner) ──────────────────────────────────────────────────────
    static final int TONE_OK = 1, TONE_WARN = 2, TONE_BAD = 3, TONE_INFO = 4, TONE_MUTED = 5;

    /** Satu kabar berwarna lembut berikon (menggantikan baris teks yang tertimpa-timpa). */
    static final class Banner {
        final LinearLayout view;
        final ImageView icon;
        final TextView text;
        Banner(LinearLayout v, ImageView i, TextView t) { view = v; icon = i; text = t; }

        void show(int tone, String msg) {
            if (msg == null || msg.isEmpty()) { view.setVisibility(View.GONE); return; }
            int fg, bg, ic;
            switch (tone) {
                case TONE_OK: fg = OK; bg = OK_SOFT; ic = R.drawable.ic_check_circle; break;
                case TONE_WARN: fg = WARN; bg = WARN_SOFT; ic = R.drawable.ic_alert; break;
                case TONE_BAD: fg = BAD; bg = BAD_SOFT; ic = R.drawable.ic_x_circle; break;
                case TONE_INFO: fg = BRAND_DARK; bg = BRAND_SOFT; ic = R.drawable.ic_info; break;
                default: fg = MUTED; bg = GREY_SOFT; ic = R.drawable.ic_refresh; break;
            }
            view.setBackground(round(view.getContext(), bg, 12, 0, 0));
            icon.setImageResource(ic);
            icon.setColorFilter(fg, PorterDuff.Mode.SRC_IN);
            text.setTextColor(fg);
            text.setText(msg);
            view.setVisibility(View.VISIBLE);
        }

        void hide() { view.setVisibility(View.GONE); }
    }

    static Banner banner(ViewGroup parent) {
        Context c = parent.getContext();
        LinearLayout v = row(c);
        v.setPadding(dp(c, 12), dp(c, 9), dp(c, 12), dp(c, 9));
        ImageView i = icon(c, R.drawable.ic_info, BRAND, 20);
        LinearLayout.LayoutParams ip = lp(dp(c, 20), dp(c, 20));
        ip.setMargins(0, 0, dp(c, 10), 0);
        v.addView(i, ip);
        TextView t = plain(c, "", 14, INK, 700);
        v.addView(t, weight(1f));
        LinearLayout.LayoutParams p = fill();
        p.setMargins(0, dp(c, 5), 0, dp(c, 5));
        parent.addView(v, p);
        v.setVisibility(View.GONE);
        return new Banner(v, i, t);
    }

    // ── isian ───────────────────────────────────────────────────────────────
    static EditText field(ViewGroup parent, String hint, String value, int inputType) {
        Context c = parent.getContext();
        EditText e = new EditText(c);
        e.setHint(hint);
        e.setText(value == null ? "" : value);
        e.setSingleLine(true);
        e.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        e.setTextColor(INK);
        e.setHintTextColor(MUTED);
        e.setMinHeight(dp(c, 50));
        e.setBackground(round(c, Color.WHITE, 12, LINE2, 1));
        e.setPadding(dp(c, 12), 0, dp(c, 12), 0);
        e.setInputType(inputType == 0 ? InputType.TYPE_CLASS_TEXT : inputType);
        LinearLayout.LayoutParams p = fill();
        p.setMargins(0, dp(c, 4), 0, dp(c, 4));
        e.setLayoutParams(p);
        parent.addView(e);
        return e;
    }

    static Spinner spinner(ViewGroup parent, String[] labels) {
        Spinner s = new Spinner(parent.getContext());
        ArrayAdapter<String> a = new ArrayAdapter<>(parent.getContext(), android.R.layout.simple_spinner_dropdown_item, labels);
        s.setAdapter(a);
        s.setMinimumHeight(dp(parent.getContext(), 50));
        parent.addView(s);
        return s;
    }

    static CheckBox check(ViewGroup parent, String label, boolean checked) {
        CheckBox c = new CheckBox(parent.getContext());
        c.setText(label);
        c.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        c.setTextColor(INK);
        c.setChecked(checked);
        c.setMinHeight(dp(parent.getContext(), 48));
        parent.addView(c);
        return c;
    }

    /** Kotak angka: tanda + angka besar + label (layar lama). */
    static TextView counter(LinearLayout row, String glyph, String label) {
        Context c = row.getContext();
        LinearLayout box = col(c);
        box.setGravity(Gravity.CENTER);
        int p = dp(c, 6);
        box.setPadding(p, p, p, p);
        box.setLayoutParams(weight(1f));
        TextView n = plain(c, glyph + " 0", 24, INK, 800);
        n.setGravity(Gravity.CENTER);
        TextView l = plain(c, label, 13, MUTED, 600);
        l.setGravity(Gravity.CENTER);
        box.addView(n);
        box.addView(l);
        row.addView(box);
        return n;
    }

    /** Halaman sub-layar: kepala putih + tombol kembali + badan bergulir. Kembalikan badan. */
    static LinearLayout pageWithHead(Activity a, String title, String sub) {
        LinearLayout root = screen(a);
        subHead(a, root, title, sub);
        return scrollBody(root);
    }

    /** Kepala biru besar untuk layar masuk (Provisioning, Login): tanda merek + judul + keterangan. */
    static LinearLayout hero(Activity a, String title, String sub) {
        LinearLayout root = screen(a);
        LinearLayout h = col(a);
        h.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR, new int[]{BRAND, BRAND2}));
        h.setPadding(dp(a, 20), dp(a, 28), dp(a, 20), dp(a, 24));
        h.addView(iconTile(a, R.drawable.ic_layers, Color.WHITE, Color.argb(41, 255, 255, 255), 48, 26, 14));
        TextView app = plain(a, "KN Handheld", 13, Color.argb(220, 255, 255, 255), 700);
        app.setPadding(0, dp(a, 14), 0, 0);
        h.addView(app);
        h.addView(plain(a, title, 24, Color.WHITE, 800));
        TextView s = plain(a, sub, 14, Color.argb(235, 255, 255, 255), 500);
        s.setPadding(0, dp(a, 4), 0, 0);
        h.addView(s);
        root.addView(h, fill());
        return scrollBody(root);
    }

    /** Label isian di atas kotak isian (lebih jelas daripada hint yang hilang saat diketik). */
    static TextView label(ViewGroup parent, String s) {
        Context c = parent.getContext();
        TextView t = plain(c, s, 13, INK, 700);
        t.setPadding(dp(c, 2), dp(c, 8), 0, dp(c, 2));
        parent.addView(t);
        return t;
    }

    /** Wadah isi dialog berjarak tepi (kotak isian tidak menempel ke tepi dialog). */
    static LinearLayout dialogBox(Context c) {
        LinearLayout l = col(c);
        l.setPadding(dp(c, 20), dp(c, 8), dp(c, 20), 0);
        return l;
    }

    /** Baris menu berikon (dipakai lembar Lainnya). */
    static View menuRow(ViewGroup parent, int icon, int fg, int bg, String title, String sub, View.OnClickListener l) {
        Context c = parent.getContext();
        LinearLayout r = row(c);
        r.setPadding(dp(c, 18), dp(c, 10), dp(c, 18), dp(c, 10));
        r.setMinimumHeight(dp(c, 60));
        r.addView(iconTile(c, icon, fg, bg, 40, 20, 12));
        LinearLayout t = col(c);
        t.setPadding(dp(c, 12), 0, 0, 0);
        t.addView(plain(c, title, 16, INK, 800));
        if (sub != null && !sub.isEmpty()) t.addView(plain(c, sub, 12, MUTED, 500));
        r.addView(t, weight(1f));
        r.addView(icon(c, R.drawable.ic_chevron, FAINT, 18));
        r.setClickable(true);
        r.setOnClickListener(l);
        parent.addView(r, fill());
        return r;
    }

    // ── dialog ──────────────────────────────────────────────────────────────
    static void alert(Activity a, String title, String msg) {
        if (a.isFinishing()) return;
        new AlertDialog.Builder(a).setTitle(title).setMessage(msg).setPositiveButton("OK", null).show();
    }

    static void confirm(Activity a, String title, String msg, String yes, Runnable onYes) {
        if (a.isFinishing()) return;
        new AlertDialog.Builder(a).setTitle(title).setMessage(msg).setPositiveButton(yes, (d, w) -> onYes.run()).setNegativeButton("Batal", null).show();
    }

    /** Seperti {@link #confirm(Activity, String, String, String, Runnable)}, plus {@code onNo} saat Batal / ditutup (kembali,
     *  ketuk di luar) — tepat salah satu dari keduanya berjalan. */
    static void confirm(Activity a, String title, String msg, String yes, Runnable onYes, Runnable onNo) {
        if (a.isFinishing()) { onNo.run(); return; }
        new AlertDialog.Builder(a).setTitle(title).setMessage(msg).setPositiveButton(yes, (d, w) -> onYes.run())
                .setNegativeButton("Batal", (d, w) -> onNo.run()).setOnCancelListener(d -> onNo.run()).show();
    }

    static void notice(TextView t, String glyph, String msg, int color) {
        t.setText(glyph + "  " + msg);
        t.setTextColor(color);
    }
}
