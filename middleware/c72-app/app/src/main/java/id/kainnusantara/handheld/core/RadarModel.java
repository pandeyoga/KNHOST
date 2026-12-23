package id.kainnusantara.handheld.core;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;

/**
 * Radar Cari roll (C5-RADAR, rancangan 19 Des 2026): logika murni tanpa API Android, teruji host.
 * <p>Masukan dari radar SDK Chainway ({@code startRadarLocation}): {@link #onHeading} = arah hadap alat (derajat
 * kompas, dari {@code getAngleValue}); {@link #onTag} = sudut tag (arah hadap alat saat tag terbaca kuat, kerangka
 * yang sama) + kekuatan 0–100. Keluaran: sudut tag RELATIF terhadap arah hadap SAAT INI (0 = depan, searah jarum jam)
 * — alat diputar sementara tag diam → titik bergerak berlawanan arah putar; jarak titik dari tengah = 100 − kekuatan.
 * <p>Penghalusan sudut = rata-rata VEKTOR (sin/cos) 5 sampel terakhir dalam 2 dtk (350° dan 10° → 0°, bukan 180°).
 * SDK mengirim ulang sudut yang sama ±50×/dtk, jadi sampel sudut & titik jejak baru diambil bila sudut berubah atau
 * tiap {@link #SAMPLE_MS} (jejak: tiap {@link #SAMPLE_MS}). Arah hadap (kompas mentah) dihaluskan rata-rata vektor
 * {@link #HEADING_WINDOW_MS}. Kekuatan = {@link LocateMeter} α 0.4.
 * <p>Ulasan I3 (+ ulasan ulang): SDK menimpa sudut tag dengan arah hadap SAAT ITU bila nilai lama &gt; 60, jadi dekat roll
 * sudut tidak berarah — juga untuk bacaan lemah yang datang sesudahnya (mis. staf berbalik menjauh). Karena itu mode
 * {@link #close} LENGKET: masuk bila kekuatan halus &gt; {@link #CLOSE_VALUE}; keluar HANYA bila tag tidak terbaca
 * ≥ {@link #CLOSE_EXIT_IDLE_MS} atau kekuatan halus &lt; {@link #CLOSE_EXIT_VALUE}. Selama mode dekat SEMUA sudut diabaikan
 * (penghalusan, jejak, petunjuk arah); saat keluar sampel & jejak dikosongkan supaya arah berikutnya berasal dari bacaan
 * jauh yang baru. Bacaan tunggal &gt; {@link #CLOSE_VALUE} di luar mode dekat juga tidak berarah.
 * <p>Ulasan I1: {@link #shouldFallback} hanya bila TIDAK ADA arah hadap sama sekali (alat tanpa kompas/radar) — arah hadap
 * ada tetapi tag belum terbaca = roll belum terjangkau, tetap radar.
 */
public final class RadarModel {
    public static final long DEFAULT_FALLBACK_MS = 4000;
    /** Sudut dianggap basi bila bacaan berarah terakhir lebih tua dari ini → {@link #relativeBearing} null. */
    public static final long BEARING_FRESH_MS = 3000;
    /** Jendela penghalusan sudut (dihitung dari sampel terbaru) & umur maksimum titik jejak. */
    public static final long WINDOW_MS = 2000, TRAIL_MS = 2000;
    /** Jarak waktu minimum antar-sampel sudut yang sama & antar-titik jejak. */
    public static final long SAMPLE_MS = 250;
    /** Jendela rata-rata vektor arah hadap (dari arah hadap terbaru). */
    public static final long HEADING_WINDOW_MS = 400;
    /** Di atas kekuatan ini sudut tag dari SDK = arah hadap saat itu (tidak berarah). */
    public static final int CLOSE_VALUE = 60;
    /** Keluar mode dekat: kekuatan halus di bawah ini, atau tag tidak terbaca selama ini. */
    public static final int CLOSE_EXIT_VALUE = 35;
    public static final long CLOSE_EXIT_IDLE_MS = 1000;
    public static final int WINDOW_READS = 5, TRAIL_MAX = 8;
    private static final int HEADING_MAX = 64;

    public static final String HINT_TURN = "Putar C5 pelan-pelan";
    public static final String HINT_NO_READ = "Belum ada bacaan — dekatkan ke rak / putar C5 pelan-pelan";
    public static final String HINT_CLOSE = "Sangat dekat — sapu pelan di sekitar sini";

    private static final class Sample {
        final double angle; final int value; final long at;
        Sample(double angle, int value, long at) { this.angle = angle; this.value = value; this.at = at; }
    }

    private final long fallbackAfterMs;
    private final long holdMs;
    private LocateMeter meter;
    private final ArrayDeque<Sample> samples = new ArrayDeque<>(), trail = new ArrayDeque<>();
    private final ArrayDeque<double[]> headings = new ArrayDeque<>();
    private long startMs, lastAngleAt, lastTagAt;
    private boolean anyTag, anyHeading, closeMode;

    public RadarModel(long fallbackAfterMs) { this(fallbackAfterMs, LocateMeter.DEFAULT_HOLD_MS); }

    /** {@code holdMs} = jeda tahan kekuatan ({@code locate_hold_ms} profil, K-RFID-13). */
    public RadarModel(long fallbackAfterMs, long holdMs) {
        this.fallbackAfterMs = Math.max(0, fallbackAfterMs);
        this.holdMs = holdMs;
        this.meter = new LocateMeter(0.4, holdMs);
    }

    /** Mulai satu pencarian: jejak, sudut, arah hadap, kekuatan & pewaktu jatuh-ke-cara-lama diatur ulang. */
    public synchronized void start(long nowMs) {
        startMs = nowMs;
        anyTag = anyHeading = closeMode = false;
        samples.clear();
        trail.clear();
        headings.clear();
        meter = new LocateMeter(0.4, holdMs);
    }

    public synchronized void onHeading(int deg, long nowMs) {
        anyHeading = true;
        headings.addLast(new double[]{norm(deg), nowMs});
        while (headings.size() > HEADING_MAX) headings.removeFirst();
    }

    public synchronized void onTag(int angleDeg, int value, long nowMs) {
        int v = Math.max(0, Math.min(100, value));
        int smooth = meter.offer(v, true, nowMs);
        anyTag = true;
        refreshClose(nowMs);   // keluar karena lama tak terbaca dihitung SEBELUM bacaan ini
        lastTagAt = nowMs;
        if (closeMode) {
            if (smooth < CLOSE_EXIT_VALUE) leaveClose();   // sudut bacaan pemicu keluar pun tidak dipakai
            return;
        }
        if (smooth > CLOSE_VALUE) { closeMode = true; return; }
        if (v > CLOSE_VALUE) return;   // bacaan kuat tunggal: sudut dari SDK = arah hadap saat ini, bukan arah tag
        double a = norm(angleDeg);
        lastAngleAt = nowMs;
        Sample s = samples.peekLast();
        if (s == null || s.angle != a || nowMs - s.at >= SAMPLE_MS) {
            samples.addLast(new Sample(a, smooth, nowMs));
            while (samples.size() > WINDOW_READS) samples.removeFirst();
        }
        Sample t = trail.peekLast();
        if (t == null || nowMs - t.at >= SAMPLE_MS) {
            trail.addLast(new Sample(a, smooth, nowMs));
            while (trail.size() > TRAIL_MAX) trail.removeFirst();
        }
    }

    /** Arah hadap halus (rata-rata vektor dalam {@link #HEADING_WINDOW_MS} dari arah hadap terbaru); 0 bila belum ada. */
    public synchronized double heading() {
        double[] last = headings.peekLast();
        if (last == null) return 0;
        double sx = 0, sy = 0;
        Iterator<double[]> it = headings.descendingIterator();
        while (it.hasNext()) {
            double[] h = it.next();
            if (last[1] - h[1] > HEADING_WINDOW_MS) break;
            sx += Math.cos(Math.toRadians(h[0]));
            sy += Math.sin(Math.toRadians(h[0]));
        }
        return (Math.abs(sx) < 1e-9 && Math.abs(sy) < 1e-9) ? last[0] : norm(Math.toDegrees(Math.atan2(sy, sx)));
    }

    private void refreshClose(long nowMs) {
        if (closeMode && nowMs - lastTagAt >= CLOSE_EXIT_IDLE_MS) leaveClose();
    }

    private void leaveClose() {
        closeMode = false;
        samples.clear();
        trail.clear();
    }

    /** Sudut tag relatif arah hadap (0 = depan, searah jarum jam, 0…360), null bila belum ada sudut berarah ≤ 3 dtk
     *  atau selama mode dekat. */
    public synchronized Double relativeBearing(long nowMs) {
        refreshClose(nowMs);
        if (closeMode) return null;
        Sample last = samples.peekLast();
        if (last == null || nowMs - lastAngleAt > BEARING_FRESH_MS) return null;
        double sx = 0, sy = 0;
        Iterator<Sample> it = samples.descendingIterator();
        while (it.hasNext()) {
            Sample r = it.next();
            if (last.at - r.at > WINDOW_MS) break;
            sx += Math.cos(Math.toRadians(r.angle));
            sy += Math.sin(Math.toRadians(r.angle));
        }
        double abs = (Math.abs(sx) < 1e-9 && Math.abs(sy) < 1e-9) ? last.angle : Math.toDegrees(Math.atan2(sy, sx));
        return norm(abs - heading());
    }

    /** Kekuatan halus 0–100 (0 bila tag tidak terbaca lebih lama dari jeda tahan). */
    public synchronized int value(long nowMs) { return meter.value(nowMs); }

    /** Mode dekat (lengket, lihat kelas): arah tidak berarti, titik di tengah, ikuti angka. */
    public synchronized boolean close(long nowMs) { refreshClose(nowMs); return closeMode; }

    /** Arah hadap pernah masuk sejak {@link #start} (kompas/radar alat bekerja). */
    public synchronized boolean hasHeading() { return anyHeading; }

    /** 0 = tengah (terkuat) … 1 = tepi; = (100 − kekuatan halus)/100, dijepit 0…1. */
    public synchronized double radiusFraction(long nowMs) {
        return clamp01((100.0 - meter.value(nowMs)) / 100.0);
    }

    /** Jejak memudar: maks 8 titik {sudut relatif, jarak 0…1, alpha 0…1}, satu per ≥ 250 ms, umur ≤ 2 dtk, terlama dulu. */
    public synchronized List<double[]> trail(long nowMs) {
        List<double[]> out = new ArrayList<>();
        refreshClose(nowMs);
        if (closeMode) return out;
        double h = heading();
        for (Sample r : trail) {
            long age = nowMs - r.at;
            if (age > TRAIL_MS || age < 0) continue;
            out.add(new double[]{norm(r.angle - h), clamp01((100.0 - r.value) / 100.0), clamp01(1.0 - age / (double) TRAIL_MS)});
        }
        while (out.size() > TRAIL_MAX) out.remove(0);
        return out;
    }

    /** Petunjuk teks singkat untuk staf gudang. */
    public synchronized String hint(long nowMs) {
        if (close(nowMs)) return HINT_CLOSE;
        Double rel = relativeBearing(nowMs);
        if (rel == null) return anyHeading ? HINT_NO_READ : HINT_TURN;
        double s = rel > 180 ? rel - 360 : rel;   // −180…180, negatif = kiri
        if (Math.abs(s) <= 30) return "Roll di depan";
        if (s > 30 && s <= 150) return "Roll di kanan";
        if (s < -30 && s >= -150) return "Roll di kiri";
        return "Roll di belakang";
    }

    /** true bila sejak {@link #start} sudah ≥ fallbackAfterMs tanpa satu pun arah hadap (radar tidak tersedia di alat). */
    public synchronized boolean shouldFallback(long nowMs) { return !anyHeading && nowMs - startMs >= fallbackAfterMs; }

    static double norm(double deg) {
        double d = deg % 360.0;
        if (d < 0) d += 360.0;
        return d >= 360.0 ? 0 : d;
    }

    private static double clamp01(double v) { return Math.max(0, Math.min(1, v)); }
}
