package id.kainnusantara.handheld.core;

import org.json.JSONObject;

/**
 * Penghitung sesudah dokumen sesi selesai (spec §14 butir 5; uji alat 9 Des). Sesudah cek muat/opname/verifikasi
 * diselesaikan, ERP tidak lagi mengirim daftar yang diharapkan (sesi tertutup → {@code needs_start}, baris kosong);
 * dulu semua bacaan di alat lalu dihitung asing ("0 dari 0 · Roll asing 3 · Semua roll sudah terbaca"). Kini dasar
 * hitungan = daftar sesi TERAKHIR yang dipindai, sehingga angka Belum/Sudah/asing tetap = hasil pindaian terakhir.
 * Bila daftar itu tidak ada di alat (dibuka ulang di alat lain / diselesaikan dari web), angka diambil dari
 * {@code last_result} ERP.
 */
public final class LastScan {
    private LastScan() {}

    /** Snapshot tanpa sesi berjalan (selesai atau belum dimulai): ERP tidak mengirim baris. */
    public static boolean finished(Snapshot s) { return s != null && s.needsStart && s.rows.isEmpty(); }

    /**
     * Daftar sesi terakhir yang disimpan sebagai dasar hitungan sesudah selesai.
     * @param kept   dasar yang tersimpan sekarang (boleh null)
     * @param before snapshot sebelum muat ulang (boleh null)
     * @param after  snapshot hasil muat ulang
     * @return dasar baru: snapshot sesi berjalan yang baru saja ditutup; null bila sesi berjalan lagi (Ulang).
     */
    public static Snapshot keep(Snapshot kept, Snapshot before, Snapshot after) {
        if (after == null) return kept;
        if (!finished(after)) return null;
        if (before != null && !before.needsStart && !before.rows.isEmpty()) return before;
        return kept;
    }

    /** Snapshot yang dipakai untuk mencocokkan bacaan. */
    public static Snapshot basis(Snapshot current, Snapshot kept) { return finished(current) && kept != null ? kept : current; }

    public static final class Tally {
        public final int expected, read, missing, foreign, conflict;
        /** true = angka adalah hasil terakhir dokumen yang sudah selesai (bukan pindaian berjalan). */
        public final boolean finished;

        Tally(int expected, int read, int missing, int foreign, int conflict, boolean finished) {
            this.expected = expected; this.read = read; this.missing = missing; this.foreign = foreign; this.conflict = conflict;
            this.finished = finished;
        }

        /** Ringkasan bahasa operator, mis. "2 cocok · 1 kurang · 1 asing". */
        public String text() {
            return read + " cocok · " + missing + " kurang · " + foreign + " asing" + (conflict > 0 ? " · " + conflict + " bermasalah" : "");
        }
    }

    /**
     * Angka cincin & chip.
     * @param r       hasil DocMatcher terhadap {@link #basis}
     * @param foreign jumlah roll asing yang DIHITUNG (kuat, tidak dikeluarkan)
     */
    public static Tally tally(Snapshot current, Snapshot kept, DocMatcher.Result r, int foreign) {
        boolean fin = finished(current);
        if (fin && kept == null) {
            JSONObject lr = current.raw.optJSONObject("last_result");
            if (lr == null || !lr.has("result")) return new Tally(0, 0, 0, 0, 0, false);   // belum pernah dimulai
            int matched = lr.optInt("matched"), missing = lr.optInt("missing");
            return new Tally(lr.optInt("expected", matched + missing), matched, missing, lr.optInt("extra"), 0, true);
        }
        return new Tally(r.expected, r.read, r.missing, foreign, r.conflict, fin);
    }
}
