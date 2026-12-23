package id.kubusteknologi.kn.u300.core;

import java.util.Map;

/**
 * Uji meja K-RFID-03 (audit pra-perangkat 10 Des, RB-02/RB-03/RB-05/RL-03): urutan anjuran, butir yang memakai
 * pilihan port / memancar, isian kode region, nama berkas hasil, hitungan init() sejak boot. Tanpa Android.
 */
public final class BenchPlan {
    private BenchPlan() {}

    public static final int ITEMS = 9;
    /**
     * Urutan anjuran: 9 (layanan bawaan, WAJIB pertama setelah reboot — init() butir lain mematikannya) → 5 (region:
     * baca saja dulu, lalu dengan izin set region + tag = bukti pita; terbukti 920–923 MHz → region dibiarkan terpasang,
     * {@link BenchRegion}) → 6 (daya, tidak memancar) → 4 (Gen2) → 1 → 2 → 3 → 8 → 7 (pemancar: hanya pada region
     * terbukti di mode + sesi + boot ini).
     */
    public static final int[] ORDER = {9, 5, 6, 4, 1, 2, 3, 8, 7};
    /** Kode region bawaan isian butir 5: kandidat 63 (0x3F) — arti pita WAJIB dibuktikan (bukti frekuensi). */
    public static final int DEFAULT_REGION = 63;

    /** Langkah ke-n (1-based) butir dalam urutan anjuran; 0 bila bukan butir 1..9. */
    public static int step(int item) {
        for (int i = 0; i < ORDER.length; i++) if (ORDER[i] == item) return i + 1;
        return 0;
    }

    /** Butir yang menampilkan pilihan port di dialog (port tercentang = yang dipakai butir itu). */
    public static boolean usesPorts(int item) {
        return item == 1 || item == 2 || item == 3 || item == 5 || item == 6 || item == 7 || item == 8;
    }

    /**
     * Butir yang menyalakan inventory (memancar): 1, 2, 3, 7 selalu; 5 hanya bila set region diizinkan (bukti pita);
     * 8 hanya bila ada port terpilih (latensi GPI saat inventory menyala). 4, 6, 9 tidak pernah.
     */
    public static boolean transmits(int item, boolean allowRegion, boolean anyPortSelected) {
        switch (item) {
            case 1: case 2: case 3: case 7: return true;
            case 5: return allowRegion;
            case 8: return anyPortSelected;
            default: return false;
        }
    }

    /** Session 0 / target A wajib disetel + baca-balik sebelum putaran (RB-07/RB-08). */
    public static boolean needsSession0(int item) { return item == 3 || item == 7; }

    /** Gen2 hasil baca-balik sudah session 0 / target A? (null = tidak terbaca → tidak). */
    public static boolean session0(Map<String, Integer> gen2) {
        if (gen2 == null) return false;
        Integer s = gen2.get("query_session"), t = gen2.get("query_target");
        return s != null && t != null && s == 0 && t == 0;
    }

    /** Isian kode region (angka 0..255); kosong → bawaan 63. */
    public static int parseRegion(String text) {
        String v = text == null ? "" : text.trim();
        if (v.isEmpty()) return DEFAULT_REGION;
        if (!v.matches("[0-9]{1,3}")) throw new IllegalArgumentException("Kode region harus angka 0–255.");
        int n = Integer.parseInt(v);
        if (n > 255) throw new IllegalArgumentException("Kode region harus angka 0–255.");
        return n;
    }

    /** Nama berkas hasil satu sesi — aman untuk FAT/Windows (tanpa ':'), mode SIMULASI tertulis di nama. */
    public static String fileName(String run, boolean simulation) {
        return "KN-U300-uji-meja-" + (simulation ? "SIMULASI-" : "") + safe(run) + ".json";
    }

    /** Nama berkas ekspor seluruh hasil (semua sesi) di mode itu. */
    public static String allFileName(boolean simulation) {
        return "KN-U300-uji-meja-" + (simulation ? "SIMULASI-" : "") + "semua.json";
    }

    static String safe(String run) {
        String s = run == null ? "" : run.replaceAll("[^0-9A-Za-z-]", "-").replaceAll("-{2,}", "-").replaceAll("^-|-$", "");
        return s.isEmpty() ? "tanpa-sesi" : s;
    }

    /** Awalan identitas boot cadangan terakhir (jam dinding − uptime, per menit) — bisa berubah di boot yang sama. */
    public static final String WALL_BOOT_PREFIX = "boot_wall_min:";

    /** Identitas boot andal (/proc boot_id atau BOOT_COUNT), bukan cadangan jam dinding. */
    public static boolean reliableBootId(String bootId) {
        return bootId != null && !bootId.isEmpty() && !bootId.startsWith(WALL_BOOT_PREFIX);
    }

    /**
     * Butir 9 tercemar init() sebelumnya? {@code null} = tidak diketahui (identitas boot tidak andal: NTP/pembulatan
     * menit bisa membuat hitungan kembali 0 di boot yang sama) — jangan dilaporkan "tidak tercemar".
     */
    public static Boolean contaminated(long initsBefore, boolean reliableBoot) {
        if (initsBefore > 0) return Boolean.TRUE;
        return reliableBoot ? Boolean.FALSE : null;
    }

    /** Jumlah init() uji meja sebelum ini pada boot yang sama; boot berbeda / tak tercatat → 0 (RB-05). */
    public static long initsBefore(String storedBoot, String storedCount, String currentBoot) {
        if (currentBoot == null || !currentBoot.equals(storedBoot)) return 0;
        try {
            return Math.max(0, Long.parseLong(storedCount == null ? "" : storedCount.trim()));
        } catch (NumberFormatException e) {
            return 0;
        }
    }
}
