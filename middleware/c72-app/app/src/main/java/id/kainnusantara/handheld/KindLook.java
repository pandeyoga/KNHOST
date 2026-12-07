package id.kainnusantara.handheld;

import id.kainnusantara.handheld.core.TaskKind;

/**
 * Tampilan jenis tugas untuk operator: nama sehari-hari, keterangan, ikon, warna ubin. Kode & label teknis tetap di
 * {@link TaskKind} (dipakai ERP, antrean, uji) — kelas ini hanya bahasa layar.
 */
final class KindLook {
    final String name, hint, verb;
    final int icon, fg, bg;

    private KindLook(String name, String hint, String verb, int icon, int fg, int bg) {
        this.name = name; this.hint = hint; this.verb = verb; this.icon = icon; this.fg = fg; this.bg = bg;
    }

    static KindLook of(TaskKind k) {
        switch (k) {
            case PUTAWAY_IN: return new KindLook("Terima barang", "Roll tiba dari produksi", "Terima", R.drawable.ic_package, Ui.OK, Ui.OK_SOFT);
            case OUTBOUND_SO: return new KindLook("Cek muat SO", "Pindai roll sebelum dikirim", "Cek muat", R.drawable.ic_truck, Ui.BRAND, Ui.BRAND_SOFT);
            case OUTBOUND_SAMPLE: return new KindLook("Kirim sampel", "Cek muat pesanan sampel", "Cek muat", R.drawable.ic_tag, Ui.INDIGO, Ui.INDIGO_SOFT);
            case TRANSFER_IN: return new KindLook("Transfer masuk", "Terima roll dari gudang lain", "Terima", R.drawable.ic_transfer, Ui.BRAND, Ui.BRAND_SOFT);
            case CUTTING: return new KindLook("Potong sampel", "Pilih roll induk lalu potong", "Potong", R.drawable.ic_scissors, Ui.WARN, Ui.WARN_SOFT);
            case CYCLE_COUNT: return new KindLook("Stock opname", "Hitung roll di gudang", "Opname", R.drawable.ic_count, Ui.INDIGO, Ui.INDIGO_SOFT);
            case PRINT_VERIFY: return new KindLook("Cek label cetak", "Cocokkan label yang baru dicetak", "Cek label", R.drawable.ic_verify, Ui.MUTED, Ui.GREY_SOFT);
            default: return new KindLook("Daftar Awal", "Daftar roll lama + pasang tag", "Daftar Awal", R.drawable.ic_plus, Ui.OK, Ui.OK_SOFT);
        }
    }
}
