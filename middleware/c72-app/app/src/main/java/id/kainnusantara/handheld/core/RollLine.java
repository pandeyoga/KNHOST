package id.kainnusantara.handheld.core;

/**
 * Teks baris roll RINGKAS di layar pindai (C5-RADAR, permintaan pemilik 19 Des: ≥ 5 roll terlihat tanpa gulir):
 * baris utama "RL-1 · 30 m · Lot A" (nomor roll tebal = {@link #headLength} karakter pertama), baris kecil
 * "FIFO · kain · Rak B-01", status kecil di kanan. Logika murni (teruji host); tampilan di {@code ScanActivity}.
 */
public final class RollLine {
    private RollLine() {}

    /** Jumlah untuk mata manusia: 30.0 → "30", 28.5 → "28,5"; null → "". */
    public static String qty(Double q) {
        if (q == null) return "";
        String s = q % 1 == 0 ? String.valueOf(q.longValue()) : String.valueOf(q);
        return s.replace('.', ',');
    }

    /** Nomor roll, atau "Roll …ABCDEF" bila roll belum bernomor. */
    public static String head(String rollNo, String epc) {
        String no = rollNo == null ? "" : rollNo.trim();
        return no.isEmpty() ? "Roll " + Epc.tail(epc) : no;
    }

    public static int headLength(String rollNo, String epc) { return head(rollNo, epc).length(); }

    /**
     * Baris utama: nomor roll · panjang + satuan · Lot … (bagian kosong dilewati). Panjang SEBELUM lot (ulasan M5): lot
     * panjang yang terpotong "…" tidak lagi memotong panjang/yard (kunci di Kirim makloon).
     */
    public static String main(String rollNo, String epc, String lot, Double qty, String unit) {
        StringBuilder b = new StringBuilder(head(rollNo, epc));
        if (qty != null) {
            b.append(" · ").append(qty(qty));
            String u = unit == null ? "" : unit.trim();
            if (!u.isEmpty()) b.append(' ').append(u);
        }
        String l = lot == null ? "" : lot.trim();
        if (!l.isEmpty()) b.append(" · Lot ").append(l);
        return b.toString();
    }

    /** Baris kecil: saran FIFO · kain (atau SKU) · Rak …; "" bila semuanya kosong. */
    public static String detail(boolean suggested, String productName, String sku, String bin) {
        StringBuilder b = new StringBuilder();
        if (suggested) b.append("Saran FIFO");
        String name = productName == null || productName.trim().isEmpty() ? (sku == null ? "" : sku.trim()) : productName.trim();
        if (!name.isEmpty()) b.append(b.length() > 0 ? " · " : "").append(name);
        String r = bin == null ? "" : bin.trim();
        if (!r.isEmpty()) b.append(b.length() > 0 ? " · " : "").append("Rak ").append(r);
        return b.toString();
    }

    /** Status kecil di kanan baris; "" untuk roll belum terbaca (tombol Cari yang tampil). */
    public static String status(DocMatcher.Status s) {
        if (s == null) return "";
        switch (s) {
            case READ: return "Terbaca";
            case QUEUED: return "Menunggu kirim";
            case DONE: return "Diterima ERP";
            case CONFLICT: return "Bermasalah";
            default: return "";
        }
    }
}
