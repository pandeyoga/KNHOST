package id.kainnusantara.handheld.core;

/**
 * Jangkauan layar pindai (spec §14, K-RFID-12/14): preset pilihan operator + dBm & ambang roll asing dari profil ERP
 * SAAT INI.
 *
 * <p>Ulasan akhir I1: dihitung ulang setiap layar tampil ({@code onResume}) dan saat profil baru diterapkan selagi layar
 * tampil. Profil yang diambil ulang selagi layar pindai di belakang (mis. operator sedang di Cari roll) dulu hanya sampai
 * ke layar yang tampil — layar pindai kembali dengan daya & ambang lama sampai ditutup. Preset yang dipilih operator
 * TETAP (Dekat/Normal/Jauh selalu ada di setiap baris profil); preset bawaan jenis tugas hanya saat layar dibuka.
 *
 * <p>Ulasan akhir I3a: pemilahan kuat/lemah & "Keluarkan" hanya untuk cek muat dan hanya bila profil ERP membawa
 * {@code rfid.range} (tanda server sudah mencatat bukti radio, Task 20). ERP lama → perilaku lama: semua roll asing merah,
 * tanpa Keluarkan (bukti yang dikirim ke ERP lama dibuang diam-diam, padahal cek muat jadi BERSIH).
 */
public final class ScanRange {
    private final String kind;
    private final boolean loading;
    private RangeMode range;
    private RangeMode.Preset preset;

    public ScanRange(Profile p, String kindCode, boolean loading) {
        this.kind = kindCode;
        this.loading = loading;
        sync(p);
    }

    /**
     * Hitung ulang dari profil saat ini; preset operator tetap.
     * @return true bila dBm preset aktif berubah (daya radio perlu dipasang ulang).
     */
    public boolean sync(Profile p) {
        int before = range == null ? -1 : range.dbm(preset);
        range = p.range(kind);
        if (preset == null) preset = range.defaultPreset;
        return range.dbm(preset) != before;
    }

    public void choose(RangeMode.Preset p) { if (p != null) preset = p; }
    public RangeMode.Preset preset() { return preset; }
    public int dbm() { return range.dbm(preset); }
    public int dbm(RangeMode.Preset p) { return range.dbm(p); }
    /** Teks kecil di layar pindai, mis. "Jangkauan: Dekat · 8 dBm". */
    public String text() { return range.text(preset); }

    /** Bukti radio cek muat (asing kuat/lemah, Keluarkan): cek muat + profil ERP ber-{@code rfid.range}. */
    public boolean evidence() { return loading && range.fromErp; }

    /** Ambang roll asing kuat; null = semua bacaan asing kuat (bukan cek muat, atau ERP lama). */
    public Integer threshold() { return evidence() ? range.strongRssiDbm : null; }
}
