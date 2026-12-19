package id.kainnusantara.handheld;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.view.View;

import java.util.Collections;
import java.util.List;

/**
 * Radar Cari roll (C5-RADAR): 3 cincin, garis "depan" C5 selalu di atas, titik roll di sudut RELATIF terhadap arah
 * hadap (0 = depan, searah jarum jam), jarak dari tengah = 100 − kekuatan (makin kuat makin ke tengah, makin besar &
 * terang), jejak titik sebelumnya memudar, angka kekuatan KECIL di tengah bawah (digambar LEBIH DULU supaya tidak menutupi
 * titik roll di belakang — ulasan M3). Jarak 0 = titik tepat di tengah (layar memakainya saat "sangat dekat", ulasan I3).
 * {@code arahAda=false} (cara lama tanpa sudut) → cincin terisi sesuai kekuatan saja, tanpa titik arah. Hanya menggambar;
 * nilai dari {@code core.RadarModel}.
 */
final class RadarView extends View {
    private final Paint ring = new Paint(Paint.ANTI_ALIAS_FLAG), front = new Paint(Paint.ANTI_ALIAS_FLAG),
            dot = new Paint(Paint.ANTI_ALIAS_FLAG), halo = new Paint(Paint.ANTI_ALIAS_FLAG), fill = new Paint(Paint.ANTI_ALIAS_FLAG),
            arc = new Paint(Paint.ANTI_ALIAS_FLAG), num = new Paint(Paint.ANTI_ALIAS_FLAG), cap = new Paint(Paint.ANTI_ALIAS_FLAG),
            pill = new Paint(Paint.ANTI_ALIAS_FLAG), center = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final Path tri = new Path();
    private Double rel;
    private double radius = 1;
    private List<double[]> trail = Collections.emptyList();
    private int value;
    private boolean arahAda = true;

    RadarView(Context c) {
        super(c);
        ring.setStyle(Paint.Style.STROKE);
        ring.setStrokeWidth(Math.max(1, Ui.dp(c, 1.5f)));
        ring.setColor(Ui.LINE2);
        front.setStyle(Paint.Style.STROKE);
        front.setStrokeWidth(Ui.dp(c, 2));
        front.setStrokeCap(Paint.Cap.ROUND);
        front.setColor(Ui.BRAND);
        arc.setStyle(Paint.Style.STROKE);
        arc.setStrokeWidth(Ui.dp(c, 8));
        arc.setStrokeCap(Paint.Cap.ROUND);
        num.setTextAlign(Paint.Align.CENTER);
        num.setTypeface(Ui.font(800));
        num.setTextSize(Ui.dp(c, 17));
        cap.setTextAlign(Paint.Align.CENTER);
        cap.setTypeface(Ui.font(700));
        cap.setTextSize(Ui.dp(c, 10));
        cap.setColor(Ui.MUTED);
        pill.setColor(Color.WHITE);
        center.setColor(Ui.BRAND);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    void render(Double relBearing, double radiusFraction, List<double[]> trail, int value, boolean arahAda) {
        this.rel = relBearing;
        this.radius = Math.max(0, Math.min(1, radiusFraction));
        this.trail = trail == null ? Collections.<double[]>emptyList() : trail;
        this.value = Math.max(0, Math.min(100, value));
        this.arahAda = arahAda;
        invalidate();
    }

    static int tone(int v) { return v >= 60 ? Ui.OK : v >= 25 ? Ui.BRAND : v > 0 ? Ui.WARN : Ui.FAINT; }

    @Override
    protected void onMeasure(int w, int h) {
        int size = Math.min(MeasureSpec.getSize(w), MeasureSpec.getSize(h));
        if (MeasureSpec.getMode(h) == MeasureSpec.UNSPECIFIED) size = MeasureSpec.getSize(w);
        setMeasuredDimension(size, size);
    }

    @Override
    protected void onDraw(Canvas c) {
        float cx = getWidth() / 2f, cy = getHeight() / 2f;
        float pad = Ui.dp(getContext(), 8);
        float r = Math.min(cx, cy) - pad;
        if (r <= 0) return;
        int color = tone(value);

        if (!arahAda && value > 0) {   // cara lama: cincin terisi sesuai kekuatan
            fill.setColor(Color.argb(46, Color.red(color), Color.green(color), Color.blue(color)));
            c.drawCircle(cx, cy, r * value / 100f, fill);
        }
        for (int i = 1; i <= 3; i++) c.drawCircle(cx, cy, r * i / 3f, ring);
        if (!arahAda && value > 0) {
            arc.setColor(color);
            box.set(cx - r, cy - r, cx + r, cy + r);
            c.drawArc(box, -90, 360f * value / 100f, false, arc);
        }

        // Arah depan C5 = selalu di atas.
        c.drawLine(cx, cy, cx, cy - r, front);
        float t = Ui.dp(getContext(), 7);
        tri.reset();
        tri.moveTo(cx, cy - r - t * 0.2f);
        tri.lineTo(cx - t, cy - r + t * 1.3f);
        tri.lineTo(cx + t, cy - r + t * 1.3f);
        tri.close();
        center.setStyle(Paint.Style.FILL);
        c.drawPath(tri, center);
        c.drawCircle(cx, cy, Ui.dp(getContext(), 4), center);

        // Angka kekuatan KECIL di tengah bawah (pil putih di atas cincin), SEBELUM titik: titik roll selalu di atasnya.
        String n = String.valueOf(value);
        float ny = cy + r * 0.70f;
        float pw = Ui.dp(getContext(), 30), ph = Ui.dp(getContext(), 17);
        box.set(cx - pw, ny - ph, cx + pw, ny + ph);
        c.drawRoundRect(box, ph, ph, pill);
        num.setColor(color);
        c.drawText(n, cx, ny + Ui.dp(getContext(), 1), num);
        c.drawText("kekuatan", cx, ny + Ui.dp(getContext(), 12), cap);

        if (arahAda) {
            for (double[] p : trail) {   // jejak memudar (alpha minimum supaya tetap terlihat)
                float[] xy = point(cx, cy, r, p[0], p[1]);
                dot.setColor(color);
                dot.setAlpha(60 + (int) Math.round(140 * Math.max(0, Math.min(1, p[2]))));
                c.drawCircle(xy[0], xy[1], Ui.dp(getContext(), 5), dot);
            }
            if (rel != null) {
                float[] xy = point(cx, cy, r, rel, radius);
                float d = Ui.dp(getContext(), 7 + 9 * value / 100f);
                halo.setColor(color);
                halo.setAlpha(60);
                c.drawCircle(xy[0], xy[1], d * 1.8f, halo);
                dot.setColor(color);
                dot.setAlpha(150 + Math.round(105 * value / 100f));
                c.drawCircle(xy[0], xy[1], d, dot);
            }
        }

    }

    /** Sudut relatif (0 = atas, searah jarum jam) + jarak 0…1 → titik layar. */
    private static float[] point(float cx, float cy, float r, double relDeg, double frac) {
        double rad = Math.toRadians(relDeg);
        double d = r * Math.max(0, Math.min(0.94, frac));
        return new float[]{(float) (cx + d * Math.sin(rad)), (float) (cy - d * Math.cos(rad))};
    }
}
