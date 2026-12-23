package id.kainnusantara.handheld.core;

/**
 * Cache baca lokal (snapshot + daftar sesi terakhir {@code kept.*}) tidak memperhatikan operator, jadi harus dibuang
 * saat operator yang masuk BERBEDA dari pemilik cache — kalau tidak, operator B melihat daftar operator A (mis. opname
 * gudang yang sama) ketika ERP membalas "sesi belum dimulai". Antrean/draf tidak disentuh (lihat {@link Store#clearReadCache}).
 */
public final class OperatorCache {
    private OperatorCache() { }

    /** Awalan kunci kv "daftar sesi terakhir" (= {@code ScanActivity.keptKey()}). */
    public static final String KEPT_PREFIX = "kept.";
    /** Id pengguna pemilik cache baca saat ini. Sengaja BUKAN {@code user.id} (itu dikosongkan saat logout). */
    public static final String OWNER_KEY = "cache.owner";

    /**
     * Panggil sesudah login berhasil, sebelum layar tugas dibuka.
     * @return true bila cache dibuang (operator berbeda atau pemilik belum tercatat).
     */
    public static boolean onLogin(Store s, String userId) {
        String id = userId == null ? "" : userId;
        if (id.equals(s.kv(OWNER_KEY, ""))) return false;
        s.clearReadCache();
        s.set(OWNER_KEY, id.isEmpty() ? null : id);
        return true;
    }
}
