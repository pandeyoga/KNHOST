package id.kubusteknologi.kn.u300.core;

/**
 * Kunci PIN pemeliharaan ({@code Provision.checkPin}): 5 PIN salah → terkunci 60 dtk. Kunci disimpan sebagai jam monotonik
 * {@code SystemClock.elapsedRealtime()} + identitas boot, BUKAN jam dinding (review T2 N-2: jam dinding bisa dimundurkan/
 * dimajukan untuk melewati kunci). Aturan:
 * <ul>
 *   <li>boot sama dan {@code elapsed < akhir kunci} → terkunci (ubah jam dinding tidak berpengaruh);</li>
 *   <li>boot sama dan kunci sudah lewat → habis, hitungan gagal mulai dari 0 (RL-04: salah berikutnya tidak langsung
 *       mengunci lagi);</li>
 *   <li>boot lain (reboot; atau sisa kunci &gt; 60 dtk yang mustahil di boot yang sama) → tidak terkunci, tetapi hitungan
 *       gagal DIPERTAHANKAN sehingga satu PIN salah berikutnya langsung mengunci lagi (reboot hanya memberi satu
 *       percobaan).</li>
 * </ul>
 * Tanpa Android.
 */
public final class PinLock {
    private PinLock() {}

    public static final int MAX_FAILS = 5;
    public static final long LOCK_MS = 60_000L;

    public enum State { NONE, ACTIVE, EXPIRED, OTHER_BOOT }

    /**
     * @param lockBoot identitas boot saat kunci dipasang ("" bila tidak ada)
     * @param lockEnd  {@code elapsedRealtime} akhir kunci (0 = tidak pernah/tidak terkunci)
     * @param boot     identitas boot sekarang
     * @param elapsed  {@code elapsedRealtime} sekarang
     */
    public static State state(String lockBoot, long lockEnd, String boot, long elapsed) {
        if (lockEnd <= 0) return State.NONE;
        if (boot == null || boot.isEmpty() || !boot.equals(lockBoot) || lockEnd - elapsed > LOCK_MS) return State.OTHER_BOOT;
        return elapsed < lockEnd ? State.ACTIVE : State.EXPIRED;
    }

    /** Terkunci: PIN tidak diperiksa sama sekali. */
    public static boolean locked(String lockBoot, long lockEnd, String boot, long elapsed) {
        return state(lockBoot, lockEnd, boot, elapsed) == State.ACTIVE;
    }

    /** Hitungan gagal sebelumnya yang dipakai: kunci di boot yang sama sudah habis → 0; selain itu nilai tersimpan. */
    public static int priorFails(int stored, String lockBoot, long lockEnd, String boot, long elapsed) {
        return state(lockBoot, lockEnd, boot, elapsed) == State.EXPIRED ? 0 : Math.max(0, stored);
    }

    /** Akhir kunci baru ({@code elapsedRealtime}) sesudah percobaan dengan hitungan gagal {@code fails}; 0 = tidak terkunci. */
    public static long lockEndAfter(int fails, long elapsed) {
        return fails >= MAX_FAILS ? elapsed + LOCK_MS : 0;
    }
}
