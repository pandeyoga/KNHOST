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
        bearing(); wrap(); radius(); hint(); fallback(); trail(); close(); headingSmooth(); sim();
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
        m.onHeading(30, 1000);
        check(near(m.relativeBearing(1100), 60, 1), "radar: alat diputar 30° ke kanan, tag diam → titik bergeser 30° ke kiri (90 → 60)");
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
        f.onTag(0, 50, 100);
        for (int i = 0; i < 5; i++) f.onTag(80 + i * 5, 50, 200 + i * 10);
        check(near(f.relativeBearing(300), 90, 1), "radar: hanya 5 sampel terakhir dirata-rata (0° lama tidak ikut)");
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
        // Ulasan I1: arah hadap ada tetapi tag belum terbaca = roll belum terjangkau → TETAP radar, terus mencari.
        RadarModel t = new RadarModel(4000);
        t.start(0);
        t.onHeading(45, 500);
        check(!t.shouldFallback(9000) && RadarModel.HINT_NO_READ.equals(t.hint(9000)),
                "radar: arah hadap ada, tag belum terbaca → tetap radar + 'Belum ada bacaan — dekatkan ke rak / putar C5 pelan-pelan'");
        RadarModel n = new RadarModel(4000);
        n.start(0);
        n.onTag(10, 40, 1000);
        check(n.shouldFallback(4000), "radar: tanpa arah hadap sama sekali (kompas/radar alat tidak jalan) → cara lama walau ada bacaan");
        RadarModel g = new RadarModel(4000);
        g.start(0);
        g.onHeading(10, 1000);
        check(!g.shouldFallback(9000) && g.hasHeading(), "radar: arah hadap masuk di 1000 ms → tidak jatuh ke cara lama (9000 ms)");
        g.start(10000);
        check(!g.shouldFallback(13999) && g.shouldFallback(14000) && g.relativeBearing(10001) == null, "radar: start ulang mengatur ulang pewaktu & sudut");
    }

    static void trail() {
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        for (int i = 0; i <= 8; i++) m.onTag(i * 10, 50, i * 250);
        List<double[]> t = m.trail(2000);
        check(t.size() == 8, "radar: jejak maks 8 titik");
        boolean ok = true;
        for (double[] p : t) ok &= p.length == 3 && p[1] >= 0 && p[1] <= 1 && p[2] >= 0 && p[2] <= 1;
        check(ok && t.get(t.size() - 1)[2] > t.get(0)[2], "radar: titik jejak {sudut, jarak 0…1, alpha 0…1}; terbaru paling terang");
        check(m.trail(4100).isEmpty(), "radar: titik jejak > 2 dtk dibuang");
        // Ulasan M2: SDK mengirim ulang sudut yang sama ±50×/dtk → satu titik jejak per ≥ 250 ms (jejak terlihat ±2 dtk).
        RadarModel d = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        d.start(0);
        for (int i = 0; i < 50; i++) d.onTag(40, 50, i * 20);
        check(d.trail(1000).size() == 4, "radar: 50 bacaan ulang dalam 1 dtk → 4 titik jejak (satu per 250 ms), bukan 8 titik 160 ms");
        RadarModel r = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        r.start(0);
        r.onHeading(90, 0);
        r.onTag(90, 50, 100);
        r.onHeading(0, 1000);
        check(Math.abs(r.trail(1100).get(0)[0] - 90) < 1e-6, "radar: jejak ikut berputar dengan arah hadap terkini");
    }

    /** Ulasan I3 + ulasan ulang: mode dekat lengket — masuk > 60, keluar hanya tak terbaca ≥ 1 dtk atau < 35. */
    static void close() {
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        m.onHeading(0, 0);
        m.onTag(90, 50, 100);
        check(!m.close(150) && near(m.relativeBearing(150), 90, 1) && m.trail(150).size() == 1, "radar dekat: kekuatan 50 → berarah (90°)");
        m.onTag(0, 90, 200);   // EMA 50 → 66 > 60: masuk mode dekat; sudut bacaan ini (= arah hadap) tidak dipakai
        check(m.close(300) && RadarModel.HINT_CLOSE.equals(m.hint(300)) && !"Roll di depan".equals(m.hint(300)),
                "radar dekat: kekuatan halus > 60 → mode dekat 'Sangat dekat — sapu pelan di sekitar sini' (bukan 'Roll di depan')");
        check(m.relativeBearing(300) == null && m.trail(300).isEmpty(), "radar dekat: selama mode dekat tidak ada sudut & jejak (titik di tengah)");
        // Staf berbalik MENJAUH: bacaan lemah ber-sudut = arah hadap sekarang (aturan SDK). Tetap mode dekat, sudut diabaikan.
        m.onHeading(180, 401);
        m.onTag(180, 45, 401);   // EMA 66 → 57,6 (≥ 35)
        check(m.close(450) && m.relativeBearing(450) == null && RadarModel.HINT_CLOSE.equals(m.hint(450)),
                "radar dekat: bacaan lemah ber-sudut selama mode dekat diabaikan (bukan 'Roll di depan' sambil menghadap menjauh)");
        m.onTag(180, 10, 500);   // 57,6 → 38,6 (masih ≥ 35)
        check(m.close(550), "radar dekat: kekuatan halus 38,6 (≥ 35) → tetap mode dekat");
        m.onTag(180, 10, 600);   // 38,6 → 27,2 < 35 → keluar; sudut bacaan pemicu tidak dipakai, sampel lama dikosongkan
        check(!m.close(650) && m.relativeBearing(650) == null && m.trail(650).isEmpty() && RadarModel.HINT_NO_READ.equals(m.hint(650)),
                "radar dekat: kekuatan halus < 35 → keluar mode dekat; sampel & jejak lama dikosongkan");
        m.onTag(270, 20, 700);   // bacaan jauh yang baru → berarah lagi
        check(near(m.relativeBearing(750), 90, 1) && "Roll di kanan".equals(m.hint(750)), "radar dekat: sesudah keluar, sudut dari bacaan jauh yang baru (270 − 180 = 90)");

        RadarModel t = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        t.start(0);
        t.onHeading(0, 0);
        t.onTag(30, 50, 100);
        t.onTag(0, 95, 200);   // 50 → 68: mode dekat
        check(t.close(1199) && RadarModel.HINT_CLOSE.equals(t.hint(1199)), "radar dekat: tag tak terbaca 999 ms → masih mode dekat");
        check(!t.close(1200) && t.relativeBearing(1200) == null, "radar dekat: tag tak terbaca ≥ 1 dtk → keluar mode dekat, sampel lama dikosongkan");
        t.onTag(90, 30, 1300);
        check(!t.close(1350) && near(t.relativeBearing(1350), 90, 1), "radar dekat: bacaan sesudah keluar karena diam dipakai lagi (tidak langsung masuk lagi)");

        RadarModel f = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        f.start(0);
        f.onHeading(0, 0);
        f.onTag(0, 60, 100);
        check(!f.close(200) && "Roll di depan".equals(f.hint(200)), "radar dekat: kekuatan tepat 60 masih berarah");
        RadarModel g = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        g.start(0);
        g.onTag(90, 40, 100);
        g.onTag(0, 70, 200);   // bacaan kuat tunggal (EMA 52, belum mode dekat): sudutnya tetap diabaikan
        check(!g.close(250) && near(g.relativeBearing(250), 90, 1), "radar dekat: bacaan tunggal > 60 di luar mode dekat tidak menggeser sudut");
    }

    static void headingSmooth() {
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        m.onHeading(350, 0);
        m.onHeading(10, 100);
        check(gap(m.heading(), 0) <= 1, "radar: arah hadap dihaluskan rata-rata vektor (350° & 10° → 0°)");
        m.onHeading(90, 1000);
        check(gap(m.heading(), 90) <= 1, "radar: arah hadap lebih tua dari 400 ms tidak ikut rata-rata");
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

        // Ulasan I1: EPC tak terjangkau → arah hadap tetap masuk → model TETAP radar (bukan cara lama).
        RadarModel m = new RadarModel(RadarModel.DEFAULT_FALLBACK_MS);
        m.start(0);
        m.onHeading(10, 100);
        check(!m.shouldFallback(9000) && RadarModel.HINT_NO_READ.equals(m.hint(9000)), "radar simulasi: roll tak terjangkau → tetap radar, petunjuk 'Belum ada bacaan'");

        hw.radarOk = false;
        check(!hw.startRadar(KNOWN, l), "radar simulasi: SDK menolak radar → startRadar false (layar pakai startLocate)");
        hw.radarOk = true;
        SimulatedHardware off = new SimulatedHardware(false);
        check(!off.startRadar(KNOWN, l), "radar simulasi: radio belum siap → startRadar false");
    }
}
