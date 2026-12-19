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
 * <p>Penghalusan sudut = rata-rata VEKTOR (sin/cos) 5 bacaan terakhir dalam 2 dtk (350° dan 10° → 0°, bukan 180°);
 * kekuatan = {@link LocateMeter} α 0.4. Tanpa satu pun bacaan tag selama {@code fallbackAfterMs} sejak {@link #start}
 * → {@link #shouldFallback} (layar jatuh ke cara lama {@code startLocate}/RSSI).
 */
public final class RadarModel {
    public static final long DEFAULT_FALLBACK_MS = 4000;
    /** Sudut dianggap basi bila bacaan tag terakhir lebih tua dari ini → {@link #relativeBearing} null. */
    public static final long BEARING_FRESH_MS = 3000;
    /** Jendela penghalusan sudut (dihitung dari bacaan terbaru) & umur maksimum titik jejak. */
    public static final long WINDOW_MS = 2000, TRAIL_MS = 2000;
    public static final int WINDOW_READS = 5, TRAIL_MAX = 8;

    private static final class Read {
        final double angle; final int value; final long at;
        Read(double angle, int value, long at) { this.angle = angle; this.value = value; this.at = at; }
    }

    private final long fallbackAfterMs;
    private final long holdMs;
    private LocateMeter meter;
    private final ArrayDeque<Read> reads = new ArrayDeque<>();
    private double heading;
    private long startMs;
    private boolean anyTag;

    public RadarModel(long fallbackAfterMs) { this(fallbackAfterMs, LocateMeter.DEFAULT_HOLD_MS); }

    /** {@code holdMs} = jeda tahan kekuatan ({@code locate_hold_ms} profil, K-RFID-13). */
    public RadarModel(long fallbackAfterMs, long holdMs) {
        this.fallbackAfterMs = Math.max(0, fallbackAfterMs);
        this.holdMs = holdMs;
        this.meter = new LocateMeter(0.4, holdMs);
    }

    /** Mulai satu pencarian: jejak, sudut, kekuatan & pewaktu jatuh-ke-cara-lama diatur ulang. */
    public synchronized void start(long nowMs) {
        startMs = nowMs;
        anyTag = false;
        reads.clear();
        meter = new LocateMeter(0.4, holdMs);
    }

    public synchronized void onHeading(int deg, long nowMs) { heading = norm(deg); }

    public synchronized void onTag(int angleDeg, int value, long nowMs) {
        int v = Math.max(0, Math.min(100, value));
        int smooth = meter.offer(v, true, nowMs);
        anyTag = true;
        reads.addLast(new Read(norm(angleDeg), smooth, nowMs));
        while (reads.size() > Math.max(WINDOW_READS, TRAIL_MAX)) reads.removeFirst();
    }

    /** Sudut tag relatif arah hadap (0 = depan, searah jarum jam, 0…360), null bila belum ada sudut ≤ 3 dtk. */
    public synchronized Double relativeBearing(long nowMs) {
        Read last = reads.peekLast();
        if (last == null || nowMs - last.at > BEARING_FRESH_MS) return null;
        double sx = 0, sy = 0;
        int n = 0;
        Iterator<Read> it = reads.descendingIterator();
        while (it.hasNext() && n < WINDOW_READS) {
            Read r = it.next();
            if (last.at - r.at > WINDOW_MS) break;
            double rad = Math.toRadians(r.angle);
            sx += Math.cos(rad);
            sy += Math.sin(rad);
            n++;
        }
        double abs = (Math.abs(sx) < 1e-9 && Math.abs(sy) < 1e-9) ? last.angle : Math.toDegrees(Math.atan2(sy, sx));
        return norm(abs - heading);
    }

    /** Kekuatan halus 0–100 (0 bila tag tidak terbaca lebih lama dari jeda tahan). */
    public synchronized int value(long nowMs) { return meter.value(nowMs); }

    /** 0 = tengah (terkuat) … 1 = tepi; = (100 − kekuatan halus)/100, dijepit 0…1. */
    public synchronized double radiusFraction(long nowMs) {
        return clamp01((100.0 - meter.value(nowMs)) / 100.0);
    }

    /** Jejak memudar: maks 8 titik {sudut relatif, jarak 0…1, alpha 0…1}, umur ≤ 2 dtk, terlama dulu. */
    public synchronized List<double[]> trail(long nowMs) {
        List<double[]> out = new ArrayList<>();
        for (Read r : reads) {
            long age = nowMs - r.at;
            if (age > TRAIL_MS || age < 0) continue;
            out.add(new double[]{norm(r.angle - heading), clamp01((100.0 - r.value) / 100.0), clamp01(1.0 - age / (double) TRAIL_MS)});
        }
        while (out.size() > TRAIL_MAX) out.remove(0);
        return out;
    }

    /** Petunjuk teks singkat untuk staf gudang. */
    public synchronized String hint(long nowMs) {
        Double rel = relativeBearing(nowMs);
        if (rel == null) return "Putar C5 pelan-pelan";
        double s = rel > 180 ? rel - 360 : rel;   // −180…180, negatif = kiri
        if (Math.abs(s) <= 30) return "Roll di depan";
        if (s > 30 && s <= 150) return "Roll di kanan";
        if (s < -30 && s >= -150) return "Roll di kiri";
        return "Roll di belakang";
    }

    /** true bila sejak {@link #start} sudah ≥ fallbackAfterMs tanpa satu pun {@link #onTag}. */
    public synchronized boolean shouldFallback(long nowMs) { return !anyTag && nowMs - startMs >= fallbackAfterMs; }

    static double norm(double deg) {
        double d = deg % 360.0;
        if (d < 0) d += 360.0;
        return d >= 360.0 ? 0 : d;
    }

    private static double clamp01(double v) { return Math.max(0, Math.min(1, v)); }
}
