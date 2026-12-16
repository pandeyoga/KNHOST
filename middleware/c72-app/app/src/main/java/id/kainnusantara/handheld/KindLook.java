package id.kainnusantara.handheld;

import id.kainnusantara.handheld.core.TaskKind;

/**
 * Tampilan jenis tugas untuk operator: nama sehari-hari, keterangan, ikon, warna ubin, dan kartu "cara pakai" 3 langkah.
 * Kode & label teknis tetap di {@link TaskKind} (dipakai ERP, antrean, uji) — kelas ini hanya bahasa layar.
 * Nama web ERP dicantumkan di kartu cara pakai supaya operator & supervisor memakai istilah yang sama (U-19).
 */
final class KindLook {
    final String name, hint, verb, tip;
    final int icon, fg, bg;

    private KindLook(String name, String hint, String verb, int icon, int fg, int bg, String tip) {
        this.name = name; this.hint = hint; this.verb = verb; this.icon = icon; this.fg = fg; this.bg = bg; this.tip = tip;
    }

    static KindLook of(TaskKind k) {
        switch (k) {
            case PUTAWAY_IN: return new KindLook("Terima barang", "Roll tiba dari produksi", "Terima", R.drawable.ic_package, Ui.OK, Ui.OK_SOFT,
                    "Di web: Putaway Order.\n1. Buka dokumen PA, tahan tombol picu di dekat roll yang tiba.\n"
                    + "2. Tekan Konfirmasi N roll tiba (boleh bertahap per trip).\n3. Taruh roll di area terima — penataan ke rak dilakukan admin di web.");
            case OUTBOUND_SO: return new KindLook("Cek muat SO", "Pindai roll sebelum dikirim", "Cek muat", R.drawable.ic_truck, Ui.BRAND, Ui.BRAND_SOFT,
                    "Di web: Final Loading Check. Referensi = nomor SO (surat jalan dibuat SETELAH cek bersih).\n"
                    + "1. Pilih SO berlabel Siap muat, tekan Mulai sesi, pindai semua roll di truk.\n"
                    + "2. Roll asing (merah, bunyi tet-tet) = keluarkan dari truk, tekan Ulangi pindai.\n"
                    + "3. Kirim, lalu Selesaikan. Hasil BERSIH = boleh dikirim; TIDAK BERSIH = kirim diblokir.");
            case OUTBOUND_SAMPLE: return new KindLook("Kirim sampel", "Cek muat pesanan sampel", "Cek muat", R.drawable.ic_tag, Ui.INDIGO, Ui.INDIGO_SOFT,
                    "Di web: Final Loading Check (sampel).\n1. Mulai sesi, pindai sampel yang akan dikirim.\n"
                    + "2. Tag asing = keluarkan, tekan Ulangi pindai.\n3. Kirim, lalu Selesaikan.");
            // GRG — teks spec greige keluar per yard §8.2 (baris baru hanya pemisah langkah).
            case OUTBOUND_MAKLOON: return new KindLook("Kirim makloon", "Cek muat bahan ke mitra makloon", "Cek muat", R.drawable.ic_truck, Ui.WARN, Ui.WARN_SOFT,
                    "Di web: Order Makloon › Daftar kirim.\n1. Pilih daftar, tekan Mulai sesi, pindai semua roll di truk.\n"
                    + "2. Roll MERAH = bukan daftar: KEMBALIKAN ke rak, lalu keluarkan dengan alasan.\n"
                    + "3. Selesaikan. Hanya roll daftar yang terbaca yang dicatat keluar — admin menekan Kirim bahan di ERP.");
            case TRANSFER_IN: return new KindLook("Transfer masuk", "Terima roll dari gudang lain", "Terima", R.drawable.ic_transfer, Ui.BRAND, Ui.BRAND_SOFT,
                    "Di web: Transfer (TRF).\n1. Pilih rak tujuan (otomatis dari saran ERP, atau pindai label rak). Rak penuh tidak bisa dipilih.\n"
                    + "2. Tahan tombol picu di dekat roll transfer.\n3. Tekan Konfirmasi N roll diterima.");
            case CUTTING: return new KindLook("Potong sampel", "Pilih roll induk lalu potong", "Potong", R.drawable.ic_scissors, Ui.WARN, Ui.WARN_SOFT,
                    "1. Cari roll saran FIFO (lihat raknya), pindai roll induk.\n2. Isi panjang yang dipotong.\n"
                    + "3. Tekan Potong sekarang (perlu sinyal), lalu tulis tag untuk roll potongan.");
            case CYCLE_COUNT: return new KindLook("Stock opname", "Hitung roll di gudang", "Opname", R.drawable.ic_count, Ui.INDIGO, Ui.INDIGO_SOFT,
                    "Di web: Opname RFID.\n1. Pilih gedung, tekan Mulai sesi.\n2. Sapu rak demi rak dengan tombol picu ditahan.\n"
                    + "3. Kirim, lalu Selesaikan. Opname tidak mengubah stok otomatis.");
            case PRINT_VERIFY: return new KindLook("Cek label cetak", "Cocokkan label yang baru dicetak", "Cek label", R.drawable.ic_verify, Ui.MUTED, Ui.GREY_SOFT,
                    "Di web: Print job RFID.\n1. Mulai sesi untuk print job.\n2. Pindai tumpukan label yang baru dicetak.\n3. Kirim, lalu Selesaikan.");
            default: return new KindLook("Daftar Awal", "Daftar roll lama + pasang tag", "Daftar Awal", R.drawable.ic_plus, Ui.OK, Ui.OK_SOFT,
                    "Di web: Pendaftaran Awal (REG).\n1. Pilih rak, lalu produk.\n2. Isi panjang & kualitas.\n3. Tulis/baca tag lalu simpan — roll berikutnya mulai dari panjang.");
        }
    }
}
