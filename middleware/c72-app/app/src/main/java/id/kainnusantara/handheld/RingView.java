package id.kainnusantara.handheld;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.View;

/** Cincin progres (0–100) untuk layar Pindai dan Cari roll. Angka di tengah = TextView terpisah di atasnya. */
final class RingView extends View {
    private final Paint track = new Paint(Paint.ANTI_ALIAS_FLAG), arc = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private float value;

    RingView(Context c) { this(c, 9); }

    RingView(Context c, float strokeDp) {
        super(c);
        float w = Ui.dp(c, strokeDp);
        for (Paint p : new Paint[]{track, arc}) { p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(w); p.setStrokeCap(Paint.Cap.ROUND); }
        track.setColor(Ui.LINE);
        arc.setColor(Ui.OK);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    void set(float percent, int color) {
        value = Math.max(0f, Math.min(100f, percent));
        arc.setColor(color);
        invalidate();
    }

    @Override
    protected void onDraw(Canvas c) {
        float half = track.getStrokeWidth() / 2f;
        box.set(half, half, getWidth() - half, getHeight() - half);
        c.drawArc(box, 0, 360, false, track);
        if (value > 0) c.drawArc(box, -90, 360f * value / 100f, false, arc);
    }
}
