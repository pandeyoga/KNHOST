package id.kubusteknologi.kn.u300.core;

/**
 * Sesi pemeliharaan setelah PIN benar (audit RB-04/RL-04): selama sesi aktif tindakan ber-PIN tidak meminta PIN lagi.
 * Durasi = pengaturan lokal (menit, bawaan 5, 0 = PIN setiap tindakan, maks 30); sesi bergeser — setiap tindakan
 * terotorisasi memperpanjang sampai {@code durasi} sejak tindakan terakhir. Disimpan di memori proses saja (proses
 * mati = sesi habis). Waktu = jam monotonik dari pemanggil. Tanpa Android.
 */
public final class MaintenanceSession {
    public static final int DEFAULT_MINUTES = 5;
    public static final int MAX_MINUTES = 30;

    private long until;

    /** Nilai tersimpan → menit; rusak/kosong → bawaan 5; di luar 0..30 → dijepit. */
    public static int minutes(String stored) {
        try {
            int v = Integer.parseInt(stored == null ? "" : stored.trim());
            return Math.max(0, Math.min(MAX_MINUTES, v));
        } catch (NumberFormatException e) {
            return DEFAULT_MINUTES;
        }
    }

    /** Isian operator (menit 0..30); kosong → bawaan 5; selain itu ditolak dengan pesan. */
    public static int parseMinutes(String text) {
        String v = text == null ? "" : text.trim();
        if (v.isEmpty()) return DEFAULT_MINUTES;
        if (!v.matches("[0-9]{1,2}") || Integer.parseInt(v) > MAX_MINUTES)
            throw new IllegalArgumentException("Durasi sesi harus 0–" + MAX_MINUTES + " menit (0 = PIN setiap tindakan).");
        return Integer.parseInt(v);
    }

    /** PIN benar → sesi mulai (0 menit = tanpa sesi). */
    public synchronized void grant(long now, int minutes) { until = minutes <= 0 ? 0 : now + minutes * 60_000L; }

    public synchronized boolean active(long now) { return until > 0 && now < until; }

    /** Tindakan baru: bila sesi masih aktif → diperpanjang & true; bila habis/0 menit → false (minta PIN). */
    public synchronized boolean touch(long now, int minutes) {
        if (minutes <= 0) { until = 0; return false; }
        if (!active(now)) { until = 0; return false; }
        until = now + minutes * 60_000L;
        return true;
    }

    public synchronized void end() { until = 0; }

    public synchronized long remainingMs(long now) { return active(now) ? until - now : 0; }

    /**
     * RL-04: kunci 60 dtk setelah 5 PIN salah sudah lewat → hitungan gagal direset, sehingga salah berikutnya tidak
     * langsung mengunci lagi (Provision menyimpan {@code locked_until} > 0 hanya saat terkunci).
     */
    public static boolean lockExpired(long lockedUntil, long nowWall) { return lockedUntil > 0 && nowWall >= lockedUntil; }
}
