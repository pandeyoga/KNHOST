package id.kubusteknologi.kn.u300.core;

/**
 * Kunci PIN pemeliharaan ({@code Provision.checkPin}): 5 PIN salah → terkunci 60 dtk. RL-04: kunci yang sudah tidak
 * berlaku mereset hitungan gagal (salah berikutnya tidak langsung mengunci lagi). Review T2 M9: {@code locked_until}
 * memakai jam dinding; bila jam mundur (RTC tanpa baterai / NTP belum sinkron) sehingga kunci tampak lebih jauh dari 60 dtk
 * di depan, kunci dianggap habis — PIN tidak terkunci berjam-jam. Tanpa Android.
 */
public final class PinLock {
    private PinLock() {}

    public static final int MAX_FAILS = 5;
    public static final long LOCK_MS = 60_000L;

    /** Kunci berlaku: sekarang sebelum {@code lockedUntil} dan tidak lebih dari {@link #LOCK_MS} di depan. */
    public static boolean locked(long lockedUntil, long now) {
        return now < lockedUntil && lockedUntil - now <= LOCK_MS;
    }

    /** Hitungan gagal sebelumnya yang dipakai: pernah terkunci tetapi kunci sudah tidak berlaku → 0. */
    public static int priorFails(int stored, long lockedUntil, long now) {
        return lockedUntil > 0 && !locked(lockedUntil, now) ? 0 : Math.max(0, stored);
    }

    /** {@code locked_until} baru sesudah percobaan dengan hitungan gagal {@code fails}; 0 = tidak terkunci. */
    public static long lockedUntilAfter(int fails, long now) {
        return fails >= MAX_FAILS ? now + LOCK_MS : 0;
    }
}
