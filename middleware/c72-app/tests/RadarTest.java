package id.kainnusantara.handheld.core;

import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

/** Tes host radar Cari roll (C5-RADAR): sudut relatif, penghalusan melintasi 0°, jarak titik, petunjuk, jatuh ke cara lama. */
public final class RadarTest {
    static int passed;

    static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError("GAGAL: " + label);
        passed++;
        System.out.println("PASS " + label);
    }

    /** Jarak sudut terpendek (0…180). */
    static double gap(double a, double b) {
        double d = Math.abs(((a - b) % 360 + 360) % 360);
        return Math.min(d, 360 - d);
    }

    static boolean near(Double v, double want, double tol) { return v != null && gap(v, want) <= tol; }

    public static void main(String[] a) throws Exception {
        bearing(); wrap(); radius(); hint(); fallback(); trail(); sim();
        System.out.println("RadarTest: " + passed + " PASS");
    }

    static RadarModel at(int heading, int tagAngle) {
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        m.onHeading(heading, 10);
        m.onTag(tagAngle, 50, 20);
        return m;
    }

    static void bearing() {
        check(near(at(0, 90).relativeBearing(100), 90, 1), "radar: arah hadap 0, tag 90 → relatif ≈ 90 (kanan)");
        check(near(at(90, 90).relativeBearing(100), 0, 1), "radar: arah hadap 90, tag 90 → relatif ≈ 0 (depan)");
        check(near(at(350, 10).relativeBearing(100), 20, 1), "radar: arah hadap 350, tag 10 → relatif ≈ 20 (melintasi 0°)");
        // Alat diputar, tag diam → titik berputar berlawanan arah putar (relatif dihitung dengan arah hadap TERKINI).
        RadarModel m = at(0, 90);
        m.onHeading(30, 200);
        check(near(m.relativeBearing(300), 60, 1), "radar: alat diputar 30° ke kanan, tag diam → titik bergeser 30° ke kiri (90 → 60)");
        check(m.relativeBearing(4000) == null, "radar: tanpa bacaan tag > 3 dtk → sudut tidak ada (null)");
    }

    static void wrap() {
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        m.onHeading(0, 0);
        m.onTag(350, 50, 100);
        m.onTag(10, 50, 200);
        Double r = m.relativeBearing(300);
        check(near(r, 0, 2) && gap(r, 180) > 90, "radar: tag 350° lalu 10° → rata-rata ≈ 0° (rata-rata vektor), BUKAN ≈ 180°");
        // Bacaan lebih tua dari 2 dtk dari bacaan terbaru tidak ikut rata-rata.
        RadarModel w = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        w.start(0);
        w.onTag(180, 50, 0);
        w.onTag(90, 50, 2500);
        check(near(w.relativeBearing(2600), 90, 1), "radar: bacaan > 2 dtk sebelum yang terbaru dibuang dari penghalusan");
        RadarModel f = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        f.start(0);
        for (int i = 0; i < 4; i++) f.onTag(270, 50, 100 + i * 10);
        for (int i = 0; i < 5; i++) f.onTag(90, 50, 200 + i * 10);
        check(near(f.relativeBearing(300), 90, 1), "radar: hanya 5 bacaan terakhir dirata-rata");
    }

    static void radius() {
        RadarModel s = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS); s.start(0); s.onTag(0, 100, 10);
        check(Math.abs(s.radiusFraction(20)) < 1e-9 && s.value(20) == 100, "radar: kekuatan 100 → titik di tengah (0)");
        RadarModel z = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS); z.start(0); z.onTag(0, 0, 10);
        check(Math.abs(z.radiusFraction(20) - 1) < 1e-9, "radar: kekuatan 0 → titik di tepi (1)");
        RadarModel hi = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS); hi.start(0); hi.onTag(0, 150, 10);
        RadarModel lo = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS); lo.start(0); lo.onTag(0, -5, 10);
        check(hi.radiusFraction(20) == 0 && lo.radiusFraction(20) == 1, "radar: kekuatan 150 / −5 dijepit ke 0…100 (jarak 0…1)");
        RadarModel e = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS); e.start(0);
        check(e.radiusFraction(10) == 1, "radar: belum ada bacaan → jarak di tepi (1)");
        RadarModel em = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS); em.start(0);
        em.onTag(0, 100, 10); em.onTag(0, 0, 20);
        check(em.value(30) == 60, "radar: kekuatan dihaluskan EMA α 0.4 (100 lalu 0 → 60)");
        check(em.value(10000) == 0 && em.radiusFraction(10000) == 1, "radar: tag hilang lebih lama dari jeda tahan → kekuatan 0, titik di tepi");
    }

    static void hint() {
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        check("Putar C5 pelan-pelan".equals(m.hint(100)) && m.relativeBearing(100) == null, "radar: tanpa bacaan tag → 'Putar C5 pelan-pelan', sudut null");
        check("Roll di depan".equals(at(0, 20).hint(100)), "radar: relatif 20 → 'Roll di depan'");
        check("Roll di depan".equals(at(0, 340).hint(100)), "radar: relatif 340 (−20) → 'Roll di depan'");
        check("Roll di kanan".equals(at(0, 90).hint(100)), "radar: relatif 90 → 'Roll di kanan'");
        check("Roll di kiri".equals(at(0, 270).hint(100)), "radar: relatif 270 → 'Roll di kiri'");
        check("Roll di belakang".equals(at(0, 180).hint(100)), "radar: relatif 180 → 'Roll di belakang'");
        check("Roll di kanan".equals(at(0, 150).hint(100)) && "Roll di belakang".equals(at(0, 151).hint(100))
                && "Roll di kiri".equals(at(0, 210).hint(100)) && "Roll di depan".equals(at(0, 330).hint(100)),
                "radar: batas petunjuk 150 kanan / 151 belakang / 210 kiri / 330 depan");
    }

    static void fallback() {
        RadarModel m = new RadarModel(4000);
        m.start(0);
        check(!m.shouldFallback(3999) && m.shouldFallback(4000), "radar: tanpa bacaan tag → cara lama tepat di 4000 ms (bukan 3999)");
        RadarModel t = new RadarModel(4000);
        t.start(0);
        t.onHeading(45, 500);
        check(!t.shouldFallback(1000) && t.shouldFallback(4000), "radar: arah hadap saja (tanpa tag) tetap jatuh ke cara lama");
        RadarModel g = new RadarModel(4000);
        g.start(0);
        g.onTag(10, 40, 1000);
        check(!g.shouldFallback(9000), "radar: ada bacaan tag di 1000 ms → tidak jatuh ke cara lama (9000 ms)");
        g.start(10000);
        check(!g.shouldFallback(13999) && g.shouldFallback(14000) && g.relativeBearing(10001) == null, "radar: start ulang mengatur ulang pewaktu & sudut");
    }

    static void trail() {
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        for (int i = 0; i < 12; i++) m.onTag(i * 10, 50, 1000 + i * 50);
        List<double[]> t = m.trail(1600);
        check(t.size() == 8, "radar: jejak maks 8 titik");
        boolean ok = true;
        for (double[] p : t) ok &= p.length == 3 && p[1] >= 0 && p[1] <= 1 && p[2] >= 0 && p[2] <= 1;
        check(ok && t.get(t.size() - 1)[2] > t.get(0)[2], "radar: titik jejak {sudut, jarak 0…1, alpha 0…1}; terbaru paling terang");
        check(m.trail(3700).isEmpty(), "radar: titik jejak > 2 dtk dibuang");
        RadarModel r = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        r.start(0);
        r.onHeading(90, 0);
        r.onTag(90, 50, 100);
        r.onHeading(0, 200);
        check(Math.abs(r.trail(300).get(0)[0] - 90) < 1e-6, "radar: jejak ikut berputar dengan arah hadap terkini");
    }

    static final String KNOWN = "E2000000000000000000BEEF", UNKNOWN = "E2000000000000000000DEAD";

    static void sim() throws Exception {
        SimulatedHardware hw = new SimulatedHardware(true);
        hw.initialize(Profile.defaults());
        hw.add(KNOWN, -45.0);
        AtomicInteger headings = new AtomicInteger(), tags = new AtomicInteger(), lastAngle = new AtomicInteger(-1), lastValue = new AtomicInteger(-1);
        C72HardwareAdapter.RadarListener l = new C72HardwareAdapter.RadarListener() {
            public void onHeading(int deg) { headings.incrementAndGet(); }
            public void onTag(int angleDeg, int value) { tags.incrementAndGet(); lastAngle.set(angleDeg); lastValue.set(value); }
        };
        check(hw.startRadar(KNOWN, l), "radar simulasi: startRadar EPC dikenal diterima");
        long until = System.currentTimeMillis() + 1000;
        while (System.currentTimeMillis() < until && (headings.get() < 2 || tags.get() < 2)) Thread.sleep(20);
        check(headings.get() >= 2 && tags.get() >= 2 && lastAngle.get() == 120 && lastValue.get() >= 0 && lastValue.get() <= 100,
                "radar simulasi: dalam 1 dtk onHeading & onTag(sudut 120, kekuatan 0–100)");
        check(!hw.startRadar(KNOWN, l), "radar simulasi: start kedua saat masih jalan ditolak");
        check(hw.stopRadar(), "radar simulasi: stopRadar");
        Thread.sleep(150);
        int h0 = headings.get(), t0 = tags.get();
        Thread.sleep(350);
        check(headings.get() == h0 && tags.get() == t0, "radar simulasi: sesudah stopRadar tidak ada callback lagi");

        AtomicInteger uh = new AtomicInteger(), ut = new AtomicInteger();
        C72HardwareAdapter.RadarListener u = new C72HardwareAdapter.RadarListener() {
            public void onHeading(int deg) { uh.incrementAndGet(); }
            public void onTag(int angleDeg, int value) { ut.incrementAndGet(); }
        };
        check(hw.startRadar(UNKNOWN, u), "radar simulasi: startRadar EPC tak dikenal tetap jalan (arah hadap saja)");
        Thread.sleep(400);
        hw.stopRadar();
        check(uh.get() >= 2 && ut.get() == 0, "radar simulasi: EPC tak dikenal → onHeading tanpa onTag");

        // Tanpa onTag ≥ 4 dtk → model meminta cara lama (alur layar Cari roll).
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        check(m.shouldFallback(4000), "radar simulasi: EPC tak dikenal → model jatuh ke cara lama sesudah 4 dtk");

        hw.radarOk = false;
        check(!hw.startRadar(KNOWN, l), "radar simulasi: SDK menolak radar → startRadar false (layar pakai startLocate)");
        hw.radarOk = true;
        SimulatedHardware off = new SimulatedHardware(false);
        check(!off.startRadar(KNOWN, l), "radar simulasi: radio belum siap → startRadar false");
    }
}
