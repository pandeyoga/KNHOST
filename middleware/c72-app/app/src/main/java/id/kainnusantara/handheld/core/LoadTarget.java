package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.LinkedHashSet;
import java.util.Set;

/**
 * GRG — target cek muat "Kirim makloon" (spec greige keluar per yard §8.1–§8.2): jumlah terpindai vs target SPK dengan
 * pita toleransi, teks hasil, dan teks roll bukan daftar kirim. Murni Java 8 (tanpa Android) supaya diuji di host;
 * {@code ScanActivity} hanya memasang kait, {@code LoadTargetCard} hanya menampilkan.
 *
 * <p>Sumber = blok {@code makloon} snapshot {@code outbound_makloon} ({@code target_qty, unit, toleransi_pct, batas_bawah,
 * batas_atas, mitra, mko_number, step_seq, plan_status, gerbang_out, last_check}) dan {@code qty} per baris. Total =
 * Σ {@code qty} baris daftar yang terbaca di alat (terbaca / antre / diterima ERP) atau sudah {@code done} di server.
 * Roll daftar yang tidak terbaca = tidak dimuat (tidak membuat hasil kotor, KP-10); roll bukan daftar bersinyal kuat =
 * merah, KEMBALIKAN ke rak (K-RFID-12; yang lemah tetap abu-abu "di sekitar").
 */
public final class LoadTarget {
    public enum Status { KURANG, PAS, LEBIH }

    /** Sama dengan {@code makloon_kirim_toleransi.EPS} server: batas inklusif ± 0,005. */
    public static final double EPS = 0.005;
    public static final String FOREIGN = "Bukan daftar kirim · KEMBALIKAN ke rak";
    public static final String DIRTY = "Cek muat TIDAK BERSIH: kembalikan roll merah ke rak, keluarkan dengan alasan, lalu Ulang cek muat.";
    public static final String GATE = "Truk lewat gerbang SESUDAH kiriman tercatat di ERP.";
    /** Alasan {@code removed} di jenis ini (spec §8.1) — kode server sama dengan SO. */
    public static final String REMOVED_LABEL = "Sudah dikembalikan / dikeluarkan dari truk";

    public final double target, lo, hi, tolPct;
    public final String unit, mitra, mkoNumber, planStatus;
    /** Gudang bergerbang OUT → hasil bersih mengingatkan urutan: kiriman dicatat di ERP dulu, baru truk lewat (spec §9). */
    public final boolean gerbangOut;
    /** Hasil cek yang berlaku ({@code plan.check}); null bila belum pernah dicek / cek tidak berlaku lagi. */
    public final JSONObject lastCheck;

    private LoadTarget(JSONObject m) {
        target = num(m, "target_qty", 0);
        tolPct = num(m, "toleransi_pct", 0);
        double d = target * tolPct / 100.0;
        lo = num(m, "batas_bawah", round2(target - d));
        hi = num(m, "batas_atas", round2(target + d));
        unit = Json.str(m, "unit");
        mitra = Json.str(m, "mitra");
        mkoNumber = Json.str(m, "mko_number");
        planStatus = Json.str(m, "plan_status");
        gerbangOut = m.optBoolean("gerbang_out", false);
        lastCheck = m.optJSONObject("last_check");
    }

    /** @return null bila snapshot tidak membawa blok {@code makloon} (jenis tugas lain). */
    public static LoadTarget of(JSONObject snapshotRaw) {
        JSONObject m = snapshotRaw == null ? null : snapshotRaw.optJSONObject("makloon");
        return m == null ? null : new LoadTarget(m);
    }

    private static double num(JSONObject o, String k, double fallback) {
        if (!o.has(k) || o.isNull(k)) return fallback;
        double v = o.optDouble(k, fallback);
        return Double.isNaN(v) || Double.isInfinite(v) ? fallback : v;
    }

    private static double round2(double v) { return Math.round(v * 100) / 100.0; }

    private static boolean counted(Snapshot.Row r, Set<String> seenEpcs) {
        return r.done() || (!r.epc.isEmpty() && seenEpcs != null && seenEpcs.contains(r.epc));
    }

    /** Σ {@code qty} baris daftar yang EPC-nya terlihat di alat atau sudah {@code done} di server. */
    public double total(Snapshot s, Set<String> seenEpcs) {
        double t = 0;
        for (Snapshot.Row r : s.rows) if (counted(r, seenEpcs) && r.qty != null && !r.qty.isNaN()) t += r.qty;
        return t;
    }

    public int count(Snapshot s, Set<String> seenEpcs) {
        int n = 0;
        for (Snapshot.Row r : s.rows) if (counted(r, seenEpcs)) n++;
        return n;
    }

    public Status status(double total) {
        if (total < lo - EPS) return Status.KURANG;
        if (total > hi + EPS) return Status.LEBIH;
        return Status.PAS;
    }

    private String unitSfx() { return unit.isEmpty() ? "" : " " + unit; }

    /** Kartu target, mis. "Terpindai 4.980 / 5.000 yard · 32 roll · batas 4.850–5.150". */
    public String line(double total, int count) {
        return shortLine(total, count) + " · " + bounds();
    }

    /** Baris pertama kartu ringkas (C5-RADAR): "Terpindai 4.980 / 5.000 yard · 32 roll". */
    public String shortLine(double total, int count) {
        return "Terpindai " + fmt(total) + " / " + fmt(target) + unitSfx() + " · " + count + " roll";
    }

    /** "batas 4.850–5.150" — pindah ke baris kedua kartu ringkas. */
    public String bounds() { return "batas " + fmt(lo) + "–" + fmt(hi); }

    /** Status kartu dalam kata (bukan warna saja). */
    public String statusText(Status st) {
        if (st == Status.PAS) return "Di dalam toleransi (±" + fmt(tolPct) + "%)";
        if (st == Status.LEBIH) return "Melebihi batas atas — kirim perlu persetujuan selisih di ERP";
        return "Belum mencapai batas bawah";
    }

    /** Isi kartu target yang siap ditampilkan (tampilan tidak menghitung apa pun). */
    public static final class Card {
        public final Status status;
        public final String line, hint;
        /** Kartu ringkas (C5-RADAR): baris 1 = {@code shortLine}, baris 2 = {@code bounds} · {@code hint}. */
        public final String shortLine, bounds;

        Card(Status status, String line, String hint, String shortLine, String bounds) {
            this.status = status; this.line = line; this.hint = hint; this.shortLine = shortLine; this.bounds = bounds;
        }
    }

    /**
     * Isi kartu. Sesi berjalan = hitungan alat ({@link #total}); sudah dicek dan sesi belum dibuka lagi ({@code needs_start}
     * + {@code last_check}) = angka ERP {@code shipped_qty / shipped_count} — sama dengan banner hasil, juga di alat lain
     * yang tidak punya bacaan sesi itu.
     */
    public Card card(Snapshot s, Set<String> seenEpcs) {
        boolean erp = s != null && s.needsStart && lastCheck != null && lastCheck.has("shipped_qty") && !lastCheck.isNull("shipped_qty");
        double t = erp ? num(lastCheck, "shipped_qty", 0) : s == null ? 0 : total(s, seenEpcs);
        int n = erp ? lastCheck.optInt("shipped_count") : s == null ? 0 : count(s, seenEpcs);
        Status st = status(t);
        return new Card(st, line(t, n), statusText(st) + (erp ? " · hasil cek terakhir di ERP" : ""), shortLine(t, n), bounds());
    }

    /** Kode yang terlihat di alat: baris terbaca, antre kirim, atau diterima ERP (bukan Belum / Bermasalah / asing). */
    public static Set<String> seen(DocMatcher.Result r) {
        Set<String> out = new LinkedHashSet<>();
        if (r == null) return out;
        for (DocMatcher.RowView v : r.rows) {
            if (v.status == DocMatcher.Status.MISSING || v.status == DocMatcher.Status.CONFLICT || v.row.epc.isEmpty()) continue;
            out.add(v.row.epc);
        }
        return out;
    }

    /**
     * Banner hasil (spec §8.2) dari jawaban Selesaikan (blok {@code makloon}) atau {@code last_check} snapshot.
     * @return null bila bukan bersih / tidak bersih (simulasi dll.) — layar memakai teks umum yang ada.
     */
    public String resultText(JSONObject r) {
        String res = Json.str(r, "result");
        JSONObject m = r == null ? null : r.optJSONObject("makloon");
        if (m == null) m = r;
        if ("clean".equals(res)) {
            String n = m.has("shipped_count") && !m.isNull("shipped_count")
                    ? " — " + m.optInt("shipped_count") + " roll · " + fmt(num(m, "shipped_qty", 0)) + unitSfx() : "";
            return "Cek muat BERSIH" + n + ". Admin menekan Kirim bahan di ERP." + (gerbangOut ? " " + GATE : "");
        }
        if ("with_issues".equals(res)) {
            // Kotor tanpa roll merah & tanpa roll daftar terbaca = tidak ada bukti alat (mis. hanya ketikan manual).
            boolean none = m.has("shipped_count") && m.optInt("shipped_count", -1) == 0 && m.optInt("kembalikan_count", -1) == 0;
            return DIRTY + (none ? " Tidak ada roll daftar yang terbaca alat — pindai ulang roll di truk." : "");
        }
        return null;
    }

    /**
     * Isi dialog Selesaikan (sebelum "Hasil akhir ditentukan ERP."). Roll daftar yang belum terbaca = tidak dimuat, tidak
     * ikut dicatat keluar, dan TIDAK membuat hasil kotor; roll bukan daftar & pengecualian yang ditolak ERP = kotor.
     */
    public String completeText(Snapshot s, Set<String> seenEpcs, int missing, int extra, int rejected) {
        double t = total(s, seenEpcs);
        StringBuilder b = new StringBuilder(line(t, count(s, seenEpcs))).append(".\n");
        if (missing > 0) b.append(missing).append(" roll daftar belum terbaca → dianggap tidak dimuat, tidak ikut dicatat keluar.\n");
        if (status(t) != Status.PAS) b.append("Total di luar batas — kirim bahan di ERP perlu persetujuan selisih.\n");
        b.append('\n');
        if (extra == 0 && rejected == 0) return b.append("Hasil BERSIH bila ERP sudah menerima semua kiriman.\n\n").toString();
        b.append("Hasil akan TIDAK BERSIH:\n");
        if (extra > 0) b.append("• ").append(extra).append(" roll bukan daftar kirim — KEMBALIKAN ke rak\n");
        if (rejected > 0) b.append("• ").append(rejected).append(" pengecualian ditolak ERP — dihitung roll asing. ")
                .append("Pindai rollnya lalu Keluarkan lagi dengan alasan yang benar.\n");
        return b.append('\n').toString();
    }

    /** Catatan baris roll bukan daftar (merah); {@code extra} = catatan yang sudah ada di baris itu (boleh kosong). */
    public static String foreignNote(String extra) {
        return extra == null || extra.isEmpty() ? FOREIGN : FOREIGN + "\n" + extra;
    }

    /** Kepala daftar chip Roll asing. */
    public static String foreignHead(int strong) {
        return "Bukan daftar kirim (" + strong + ")" + (strong > 0 ? " · KEMBALIKAN ke rak" : "");
    }

    /** Banner saat roll bukan daftar bersinyal kuat terbaca. {@code canExclude} = ERP mencatat bukti radio (Keluarkan). */
    public static String foreignWarn(boolean canExclude) {
        return "KEMBALIKAN ke rak — roll bukan daftar kirim terbaca" + (canExclude
                ? ", lalu tekan Keluarkan di barisnya dengan alasan \"" + REMOVED_LABEL + "\"." : ", lalu Ulangi pindai.");
    }

    /** Label alasan Keluarkan di jenis ini: {@code removed} berbunyi "dikembalikan"; alasan lain sama dengan SO. */
    public static String reasonLabel(String code) {
        return ForeignReads.REMOVED.equals(code) ? REMOVED_LABEL : ForeignReads.label(code);
    }

    /**
     * Sinyal seketika dari tulisan WEB Order Makloon (daftar kirim diubah / dibatalkan / cek dibatalkan / dikirim): topik
     * {@code makloon-orders} tanpa {@code handheld}. Tulisan C5 ({@code /api/handheld/}) membawa topik {@code handheld} dan
     * id dokumen, jadi sudah dicocokkan per id oleh layar.
     */
    public static boolean webChange(JSONArray topics) {
        boolean mk = false;
        for (int i = 0; topics != null && i < topics.length(); i++) {
            String t = topics.optString(i);
            if ("handheld".equals(t)) return false;
            if ("makloon-orders".equals(t)) mk = true;
        }
        return mk;
    }

    /** Angka layar tanpa locale (AUD-MW-23): ribuan titik, satu desimal koma; bilangan bulat tanpa desimal. */
    public static String fmt(double v) {
        if (Double.isNaN(v) || Double.isInfinite(v)) return "0";
        long tenths = Math.round(Math.abs(v) * 10);
        long whole = tenths / 10, dec = tenths % 10;
        String s = Long.toString(whole);
        StringBuilder b = new StringBuilder();
        if (v < 0 && tenths != 0) b.append('-');
        int lead = s.length() % 3 == 0 ? 3 : s.length() % 3;
        b.append(s, 0, lead);
        for (int i = lead; i < s.length(); i += 3) b.append('.').append(s, i, i + 3);
        if (dec != 0) b.append(',').append(dec);
        return b.toString();
    }
}
