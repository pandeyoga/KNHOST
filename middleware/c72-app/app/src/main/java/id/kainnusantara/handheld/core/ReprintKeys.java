package id.kainnusantara.handheld.core;

import java.util.HashMap;
import java.util.Map;
import java.util.function.Supplier;

/**
 * Kunci idempotensi Cetak ulang label per roll (ADAPTASI P4, APK 0.5.0-lab; kontrak dok 02 §4b). Server menyimpan hasil
 * FINAL per kunci (sukses / penolakan 4xx) dan memutarnya ulang; galat sementara (jaringan, 5xx, 429, sedang diproses)
 * tidak disimpan. Jadi:
 * <ul>
 *   <li>kunci roll dipertahankan selama percobaan terakhir roll ITU berakhir sementara — kirim ulang tidak membuat job
 *       ganda walau jawaban pertama hilang di jalan (juga sesudah layar memuat ulang / membaca roll yang sama lagi);</li>
 *   <li>kunci baru hanya sesudah hasil final tersimpan, atau untuk roll lain (tiap roll punya kuncinya sendiri).</li>
 * </ul>
 * Hidup selama layar Info roll (memori), sengaja tidak disimpan permanen: kunci lama yang hasilnya sukses akan diputar ulang
 * (tidak mencetak) bila dipakai hari lain. Logika murni (teruji host, {@code tests/RollInfoTest}).
 */
public final class ReprintKeys {
    private final Map<String, String> pending = new HashMap<>();

    public static String generate() { return "rpl-" + Json.uuid(); }

    /** Kunci untuk roll ini: kunci percobaan sementara sebelumnya, atau kunci baru. */
    public synchronized String keyFor(String rollId, Supplier<String> gen) {
        String k = pending.get(rollId);
        if (k == null) { k = gen.get(); pending.put(rollId, k); }
        return k;
    }

    /** Ada percobaan roll ini yang berakhir sementara (kirim ulang memakai kunci yang sama). */
    public synchronized boolean pending(String rollId) { return pending.containsKey(rollId); }

    /** Sukses (2xx) = final tersimpan → kunci roll dibuang. */
    public synchronized void succeeded(String rollId) { pending.remove(rollId); }

    /**
     * Galat: sementara ({@link ErrorPolicy#classify} = RETRY) → kunci DIPERTAHANKAN; selain itu (penolakan final / di luar
     * idempotensi server) → kunci dibuang. @return true bila sementara (staf boleh menekan lagi tanpa risiko dobel).
     */
    public synchronized boolean failed(String rollId, int status, String code, Boolean retryable) {
        boolean again = ErrorPolicy.classify(status, code, retryable) == ErrorPolicy.Action.RETRY;
        if (!again) pending.remove(rollId);
        return again;
    }
}
