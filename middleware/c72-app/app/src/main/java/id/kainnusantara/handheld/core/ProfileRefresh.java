package id.kainnusantara.handheld.core;

import org.json.JSONObject;

/**
 * Kapan profil alat diambil ulang dari ERP ({@code GET /api/handheld/device/config}) — K-RFID-14: nilai "Radio C5" yang
 * disimpan admin di ERP harus sampai ke C5 tanpa provisioning ulang atau tombol Diagnostik ber-PIN.
 * <ul>
 *   <li>dipaksa: aplikasi mulai, sesudah operator login;</li>
 *   <li>layar pindai / cari roll dibuka: hanya bila pengambilan BERHASIL terakhir lebih tua dari {@link #MAX_AGE_MS};</li>
 *   <li>satu pengambilan pada satu waktu; gagal → profil tersimpan tetap dipakai dan stempel lama tidak berubah
 *       (dicoba lagi saat layar berikutnya dibuka).</li>
 * </ul>
 * Waktu = jam monoton perangkat (ms sejak boot); jam mundur dianggap basi.
 */
public final class ProfileRefresh {
    /** Umur maksimum profil sebelum layar pindai / cari roll memicu ambil ulang. */
    public static final long MAX_AGE_MS = 60_000;

    private long lastOkMs = -1;
    private boolean busy;

    /** @return true bila pemanggil boleh mulai mengambil (lalu WAJIB memanggil {@link #end}). */
    public synchronized boolean begin(long nowMs, boolean force) {
        if (busy) return false;
        if (!force && !due(nowMs, lastOkMs)) return false;
        busy = true;
        return true;
    }

    public synchronized void end(long nowMs, boolean ok) {
        busy = false;
        if (ok) lastOkMs = nowMs;
    }

    /** Basi = belum pernah berhasil, lebih tua dari {@link #MAX_AGE_MS}, atau jam mundur. */
    public static boolean due(long nowMs, long lastOkMs) {
        if (lastOkMs < 0) return true;
        long age = nowMs - lastOkMs;
        return age < 0 || age > MAX_AGE_MS;
    }

    /** Isi profil ERP berubah dibanding konfigurasi tersimpan (bentuk kanonik — urutan kunci & data perangkat diabaikan). */
    public static boolean changed(String storedConfigJson, JSONObject freshConfig) {
        JSONObject old = Json.parseOrEmpty(storedConfigJson).optJSONObject("profile");
        JSONObject now = freshConfig == null ? null : freshConfig.optJSONObject("profile");
        if (old == null || now == null) return old != now;
        return !Json.canonical(old).equals(Json.canonical(now));
    }
}
