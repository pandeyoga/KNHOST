package id.kubusteknologi.kn.u300.core;

/**
 * Bukti berhenti inventory (audit RB-07/RB-08/RL-01). {@code stopInventory()} SDK selalu mengembalikan true, dan
 * thread inventory SDK masih menyalurkan sisa buffer UART sampai ±2 dtk sesudahnya. Berhenti dianggap terbukti bila
 * tidak ada callback selama {@code quietMs} (dihitung dari yang terakhir di antara stop dan callback terakhir), paling
 * lama {@code maxMs} sejak stop. Lewat batas dengan callback masih datang → TIMEOUT (pemanggil free() modul, butir gagal).
 * Waktu = jam monotonik (elapsedRealtime) yang diberikan pemanggil.
 */
public final class CallbackSilence {
    public enum State { WAIT, QUIET, TIMEOUT }

    public static final long QUIET_MS = 1000;
    public static final long MAX_MS = 3000;

    public final long quietMs, maxMs;

    public CallbackSilence(long quietMs, long maxMs) {
        if (quietMs <= 0 || maxMs < quietMs) throw new IllegalArgumentException("quietMs > 0 dan maxMs ≥ quietMs");
        this.quietMs = quietMs;
        this.maxMs = maxMs;
    }

    public static CallbackSilence standard() { return new CallbackSilence(QUIET_MS, MAX_MS); }

    /**
     * Sunyi hanya membuktikan berhenti bila putaran itu memang menerima callback: tanpa tag di medan, sunyi juga terjadi
     * saat RF masih menyala. Karena itu pemanggil tetap mem-free() modul sebelum memulihkan setelan asal.
     */
    public static boolean stopProven(State state, long callbacksInRound) {
        return state == State.QUIET && callbacksInRound > 0;
    }

    /**
     * @param stoppedAt    waktu stopInventory() dipanggil
     * @param lastCallback waktu callback terakhir (0 = belum ada)
     * @param now          sekarang
     */
    public State state(long stoppedAt, long lastCallback, long now) {
        long since = Math.max(stoppedAt, lastCallback);
        if (now - since >= quietMs) return State.QUIET;
        if (now - stoppedAt >= maxMs) return State.TIMEOUT;
        return State.WAIT;
    }
}
