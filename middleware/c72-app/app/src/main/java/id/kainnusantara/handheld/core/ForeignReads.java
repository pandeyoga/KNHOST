package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Bacaan bukan-dokumen saat cek muat (K-RFID-12, spec §14 butir 2–3):
 * <ul>
 *   <li>roll asing KUAT (RSSI ≥ {@code strong_rssi_dbm}, atau tanpa RSSI = aman) → merah, dihitung, memblokir, dikirim
 *       sebagai bacaan (seperti dulu);</li>
 *   <li>roll asing LEMAH → abu-abu "Roll di sekitar": tidak dihitung, tidak memblokir, TIDAK dikirim sebagai bacaan —
 *       hanya sebagai bukti {@code nearby_reads};</li>
 *   <li>bacaan merah yang belum terkirim boleh DIKELUARKAN pemegang C5 dengan alasan (Sudah dikeluarkan dari truk /
 *       Bacaan nyasar / Lainnya + catatan) → dikirim sebagai {@code excluded_reads}, tidak sebagai bacaan.</li>
 * </ul>
 * Bukti yang sudah masuk antrean dicatat PER JENIS ({@code nearby_reads} / {@code excluded_reads}) supaya tidak dikirim
 * ulang di batch berikutnya — terpisah, karena roll yang terkirim sebagai "di sekitar" bisa naik sinyalnya jadi merah
 * dan tetap boleh dikeluarkan (ulasan T22 #1). Tanpa ambang (bukan cek muat) semua bacaan asing dianggap kuat.
 */
public final class ForeignReads {
    public static final String REMOVED = "removed", NEARBY = "nearby", OTHER = "other";
    /** Urutan pilihan di dialog "Keluarkan" (pemilik 9 Des, spec §14 butir 3). */
    public static final String[] REASONS = {REMOVED, NEARBY, OTHER};
    public static final int MAX_EXCLUDED = 50, MAX_NEARBY = 200, MAX_NOTE = 200;

    public static final class Excluded {
        public final String epc, reason, note;
        public final Double rssi;
        public final long atMs;

        Excluded(String epc, Double rssi, String reason, String note, long atMs) {
            this.epc = epc; this.rssi = rssi; this.reason = reason; this.note = note; this.atMs = atMs;
        }
    }

    /** Pembagian {@code extra} DocMatcher: merah (dihitung), dikeluarkan operator, roll di sekitar. */
    public static final class Split {
        public final List<String> strong, excluded, nearby;

        Split(List<String> strong, List<String> excluded, List<String> nearby) {
            this.strong = Collections.unmodifiableList(strong);
            this.excluded = Collections.unmodifiableList(excluded);
            this.nearby = Collections.unmodifiableList(nearby);
        }
    }

    private volatile Integer threshold;
    /** Bukti cek muat dipakai (ulasan akhir I3a): false = ERP lama tanpa {@code rfid.range} → perilaku lama. */
    private volatile boolean evidence = true;
    private final Map<String, Excluded> excluded = new LinkedHashMap<>();
    /** EPC yang sudah masuk antrean sebagai {@code nearby_reads} / sebagai {@code excluded_reads}. */
    private final Set<String> sentNearby = new HashSet<>(), sentExcluded = new HashSet<>();
    /** Bukti yang ditolak ERP per butir (EPC → pesan ERP) — ulasan akhir I3b. */
    private final Map<String, String> rejectedMsg = new LinkedHashMap<>();
    /**
     * DS-FR4 (K-RFID-12): EPC yang PENGECUALIANNYA ditolak ERP dan belum dikeluarkan lagi dengan alasan sah — ERP
     * menghitungnya roll asing saat Selesaikan (hasil TIDAK BERSIH), walau bacaannya sudah dihapus dengan Ulangi pindai.
     */
    private final Set<String> rejectedExcl = new java.util.LinkedHashSet<>();

    public ForeignReads(Integer strongRssiDbm) { this.threshold = strongRssiDbm; }

    public void threshold(Integer strongRssiDbm) { threshold = strongRssiDbm; }
    public Integer threshold() { return threshold; }

    /**
     * Ulasan akhir I3a: tanpa bukti (ERP lama) semua roll asing merah & dikirim sebagai bacaan, "Keluarkan" ditolak, dan
     * bacaan yang dikeluarkan di draf lama tidak berlaku — ERP lama membuang {@code excluded_reads} diam-diam.
     */
    public void evidence(boolean on) { evidence = on; }
    public boolean evidence() { return evidence; }

    /** Kuat = tanpa ambang, tanpa RSSI (diperlakukan aman, sama dengan server), atau RSSI ≥ ambang. */
    public static boolean strong(Double rssi, Integer threshold) { return threshold == null || rssi == null || rssi >= threshold; }

    public static String label(String reason) {
        if (REMOVED.equals(reason)) return "Sudah dikeluarkan dari truk";
        if (NEARBY.equals(reason)) return "Bacaan nyasar — roll di sekitar, tidak dimuat";
        if (OTHER.equals(reason)) return "Lainnya";
        return reason == null ? "" : reason;
    }

    public static boolean known(String reason) { return REMOVED.equals(reason) || NEARBY.equals(reason) || OTHER.equals(reason); }

    /** Kekuatan sinyal untuk layar operator, mis. "−72,0 dBm". */
    public static String dbm(Double v) { return BenchRunner.dbm(v); }

    public synchronized Split split(Collection<String> extras, ReadAggregator agg) {
        List<String> s = new ArrayList<>(), x = new ArrayList<>(), n = new ArrayList<>();
        boolean on = evidence;
        Integer th = on ? threshold : null;
        for (String e : extras) {
            if (on && excluded.containsKey(e)) x.add(e);
            else if (strong(agg == null ? null : agg.rssiMax(e), th)) s.add(e);
            else n.add(e);
        }
        return new Split(s, x, n);
    }

    /**
     * Keluarkan satu bacaan merah dengan alasan. Pemanggil hanya menawarkan bacaan yang BELUM terkirim.
     * @return null bila berhasil, selain itu pesan untuk operator.
     */
    public synchronized String exclude(String epc, Double rssi, String reason, String note, long nowMs) {
        String n = note == null ? "" : Parse.clip(strip(note), MAX_NOTE);
        if (!evidence) return "ERP ini belum mencatat bacaan yang dikeluarkan — keluarkan roll dari truk lalu Ulangi pindai.";
        if (epc == null || epc.isEmpty()) return "Bacaan tidak dikenal.";
        if (!known(reason)) return "Pilih alasannya dulu.";
        if (OTHER.equals(reason) && n.isEmpty()) return "Isi catatan untuk alasan Lainnya.";
        if (sentExcluded.contains(epc)) return "Bacaan ini sudah terkirim sebagai bacaan dikeluarkan.";
        if (!excluded.containsKey(epc) && excluded.size() >= MAX_EXCLUDED)
            return "Maksimal " + MAX_EXCLUDED + " bacaan dikeluarkan per pindai — tekan Ulangi pindai.";
        excluded.put(epc, new Excluded(epc, rssi, reason, n, nowMs));
        rejectedMsg.remove(epc);
        rejectedExcl.remove(epc);   // DS-FR4 — alasan baru yang sah menggantikan yang ditolak ERP
        return null;
    }

    /**
     * Buang spasi di kedua tepi termasuk spasi tak-terputus (U+00A0, U+2007, U+202F, U+3000 …) — sama dengan
     * {@code str.strip()} server; {@code String.trim()} Java tidak membuangnya (catatan "Lainnya" berisi NBSP saja dulu
     * lolos di alat lalu ditolak ERP, ulasan akhir I3b).
     */
    static String strip(String s) {
        int a = 0, b = s.length();
        while (a < b && blank(s.charAt(a))) a++;
        while (b > a && blank(s.charAt(b - 1))) b--;
        return s.substring(a, b);
    }

    private static boolean blank(char c) { return Character.isWhitespace(c) || Character.isSpaceChar(c) || c == '\u0085'; }

    /** Batalkan keluarkan (hanya sebelum terkirim). */
    public synchronized boolean undo(String epc) {
        if (epc == null || sentExcluded.contains(epc)) return false;
        rejectedMsg.remove(epc);
        return excluded.remove(epc) != null;
    }

    public synchronized Excluded get(String epc) { return excluded.get(epc); }
    /** Bacaan dikeluarkan ini sudah masuk antrean (tidak bisa dibatalkan lagi). */
    public synchronized boolean excludedSent(String epc) { return sentExcluded.contains(epc); }

    /** Bacaan yang dikirim sebagai muatan = {@code toSend} tanpa roll di sekitar & yang dikeluarkan. */
    public List<String> sendable(Collection<String> toSend, Split s) {
        Set<String> drop = new HashSet<>(s.nearby);
        drop.addAll(s.excluded);
        List<String> out = new ArrayList<>();
        for (String e : toSend) if (!drop.contains(e)) out.add(e);
        return out;
    }

    /** {@code nearby_reads} yang belum terkirim (maks. 200 per batch; sisanya ikut batch berikutnya). */
    public synchronized JSONArray nearbyJson(Split s, ReadAggregator agg) {
        JSONArray a = new JSONArray();
        if (!evidence) return a;
        for (String e : s.nearby) {
            if (sentNearby.contains(e)) continue;
            if (a.length() >= MAX_NEARBY) break;
            a.put(Json.obj("epc", e, "rssi", agg == null ? null : agg.rssiMax(e)));
        }
        return a;
    }

    /** {@code excluded_reads} yang belum terkirim (maks. 50). */
    public synchronized JSONArray excludedJson(Split s) {
        JSONArray a = new JSONArray();
        if (!evidence) return a;
        for (String e : s.excluded) {
            Excluded x = excluded.get(e);
            if (x == null || sentExcluded.contains(e)) continue;
            if (a.length() >= MAX_EXCLUDED) break;
            a.put(Json.obj("epc", x.epc, "rssi", x.rssi, "reason", x.reason, "note", x.note));
        }
        return a;
    }

    /** Bukti sudah masuk antrean (persist-before-send) → tidak dikirim ulang. */
    public synchronized void markSent(JSONArray nearby, JSONArray excludedReads) {
        for (int i = 0; nearby != null && i < nearby.length(); i++) sentNearby.add(Json.str(nearby.optJSONObject(i), "epc"));
        for (int i = 0; excludedReads != null && i < excludedReads.length(); i++) sentExcluded.add(Json.str(excludedReads.optJSONObject(i), "epc"));
    }

    /** Masih ada bukti (di sekitar / dikeluarkan) yang belum masuk antrean. */
    public synchronized boolean unsent(Split s) {
        for (String e : s.nearby) if (!sentNearby.contains(e)) return true;
        for (String e : s.excluded) if (!sentExcluded.contains(e)) return true;
        return false;
    }

    // ── Ulasan akhir I3b: ERP membuang butir bukti yang tidak sah (jawaban batch `evidence_rejected`) ──────────

    /** Butir bukti yang dibuang ERP: {@code [{field, index, epc, message}]}; kosong bila tidak ada (atau ERP lama). */
    public static JSONArray rejectedOf(JSONObject res) {
        JSONArray a = res == null ? null : res.optJSONArray("evidence_rejected");
        return a == null ? new JSONArray() : a;
    }

    /**
     * Bukti yang ditolak ERP TIDAK dianggap terkirim. Roll di sekitar ikut kiriman berikutnya. Pengecualian yang ditolak
     * (alasannya tidak tercatat di ERP) DIBATALKAN: bacaannya kembali merah — dihitung roll asing, tombol Keluarkan
     * tersedia lagi untuk memilih alasan yang benar (DS-FR4, ulasan ulang N1) — dan butir tidak sah yang sama tidak
     * dikirim ulang saat Selesaikan (M1). Alasan penolakan disimpan per bacaan untuk baris di layar.
     * @return jumlah bukti yang dibatalkan tanda terkirimnya.
     */
    public synchronized int unmarkRejected(JSONArray rejected) {
        int n = 0;
        for (int i = 0; rejected != null && i < rejected.length(); i++) {
            JSONObject r = rejected.optJSONObject(i);
            String field = Json.str(r, "field"), epc = Json.str(r, "epc");
            if (epc.isEmpty()) continue;
            boolean excl = "excluded_reads".equals(field);
            boolean hit = excl ? sentExcluded.remove(epc) : "nearby_reads".equals(field) && sentNearby.remove(epc);
            if (!hit) continue;
            n++;
            rejectedMsg.put(epc, Json.str(r, "message"));
            if (excl) {
                excluded.remove(epc);
                rejectedExcl.add(epc);
            }
        }
        return n;
    }

    /** DS-FR4 — jumlah pengecualian yang ditolak ERP & belum dikeluarkan lagi dengan alasan sah (dialog Selesaikan). */
    public synchronized int rejectedExclusions() { return rejectedExcl.size(); }

    /** DS-FR4 — alasan ERP menolak PENGECUALIAN bacaan ini (baris merah lagi); null bila tidak (juga penolakan "di sekitar"). */
    public synchronized String rejectedExclusionNote(String epc) { return rejectedExcl.contains(epc) ? rejectedMsg.get(epc) : null; }

    /**
     * Ringkasan dialog Selesaikan cek muat (sebelum "Hasil akhir ditentukan ERP."). BERSIH hanya bila tidak ada roll
     * kurang, roll asing, DAN pengecualian yang ditolak ERP — ERP menghitung yang terakhir roll asing (DS-FR4, ulasan ulang M1).
     */
    public static String completeSummary(int missing, int extra, int rejected) {
        if (missing == 0 && extra == 0 && rejected == 0) return "Semua roll cocok — hasil BERSIH bila ERP sudah menerima semua kiriman.\n\n";
        return "Hasil akan TIDAK BERSIH dan pengiriman diblokir:\n" + (missing > 0 ? "• " + missing + " roll belum terbaca\n" : "")
                + (extra > 0 ? "• " + extra + " roll asing\n" : "")
                + (rejected > 0 ? "• " + rejected + " pengecualian ditolak ERP — alasannya tidak tercatat, dihitung roll asing. "
                   + "Pindai rollnya lalu Keluarkan lagi dengan alasan yang benar.\n" : "") + "\n";
    }

    /** Alasan ERP menolak bukti bacaan ini (null bila tidak ditolak). */
    public synchronized String rejectedNote(String epc) { return rejectedMsg.get(epc); }

    /** Peringatan operator, mis. "ERP menolak 1 bukti cek muat: Catatan … Bukti itu tidak tercatat di ERP — …". */
    public static String rejectedText(JSONArray rejected) {
        int n = rejected == null ? 0 : rejected.length();
        String first = n == 0 ? "" : Json.str(rejected.optJSONObject(0), "message").replaceAll("[.\\s]+$", "");
        return "ERP menolak " + n + " bukti cek muat" + (first.isEmpty() ? "" : ": " + first + (n > 1 ? " (dan lainnya)" : ""))
                + ". Bukti itu tidak tercatat di ERP — roll yang dikeluarkan kembali merah (dihitung roll asing); tekan Keluarkan lagi dengan alasan yang benar.";
    }

    /** Draf tahan-mati layar yang sedang tertutup ikut diperbarui (bukti ditolak → tidak terkirim). "" tetap "". */
    public static String unmarkDraft(String draft, JSONArray rejected) {
        if (draft == null || draft.isEmpty()) return draft == null ? "" : draft;
        JSONObject d = Json.parseOrEmpty(draft);
        ForeignReads f = new ForeignReads(null);
        f.restore(d.optJSONObject("foreign"));
        if (f.unmarkRejected(rejected) == 0) return draft;
        Json.put(d, "foreign", f.toJson());
        return d.toString();
    }

    /** Sesi baru: semua dibuang. */
    public synchronized void clear() {
        excluded.clear();
        sentNearby.clear();
        sentExcluded.clear();
        rejectedMsg.clear();
        rejectedExcl.clear();
    }

    /**
     * Ulangi pindai: bacaan dikeluarkan & tanda terkirim dibuang, tetapi pengecualian yang DITOLAK ERP tetap diingat
     * (DS-FR4) — sesi ERP masih menghitungnya roll asing sampai roll itu dikeluarkan lagi dengan alasan sah.
     */
    public synchronized void clearReads() {
        Map<String, String> keep = new LinkedHashMap<>();
        for (String e : rejectedExcl) keep.put(e, rejectedMsg.get(e) == null ? "" : rejectedMsg.get(e));
        clear();
        rejectedExcl.addAll(keep.keySet());
        rejectedMsg.putAll(keep);
    }

    /** Untuk draf tahan-mati. */
    public synchronized JSONObject toJson() {
        JSONArray x = new JSONArray();
        for (Excluded e : excluded.values()) x.put(Json.obj("epc", e.epc, "rssi", e.rssi, "reason", e.reason, "note", e.note, "at", e.atMs));
        return Json.obj("excluded", x, "sent_nearby", new JSONArray(sentNearby), "sent_excluded", new JSONArray(sentExcluded),
                "rejected", new JSONObject(rejectedMsg), "rejected_excluded", new JSONArray(rejectedExcl));
    }

    public synchronized void restore(JSONObject o) {
        clear();
        if (o == null) return;
        JSONArray x = o.optJSONArray("excluded"), legacy = o.optJSONArray("sent");
        for (int i = 0; x != null && i < x.length(); i++) {
            JSONObject e = x.optJSONObject(i);
            String epc = Json.str(e, "epc"), reason = Json.str(e, "reason");
            if (epc.isEmpty() || !known(reason)) continue;   // alasan tak dikenal (draf lama) → dibuang
            excluded.put(epc, new Excluded(epc, e.isNull("rssi") ? null : e.optDouble("rssi"), reason, Json.str(e, "note"), e.optLong("at")));
        }
        addAll(sentNearby, o.optJSONArray("sent_nearby"));
        addAll(sentExcluded, o.optJSONArray("sent_excluded"));
        addAll(sentNearby, legacy);     // draf lama (satu himpunan "sent") → dianggap terkirim untuk kedua jenis
        addAll(sentExcluded, legacy);
        JSONObject rj = o.optJSONObject("rejected");
        for (java.util.Iterator<String> it = rj == null ? null : rj.keys(); it != null && it.hasNext(); ) {
            String k = it.next();
            rejectedMsg.put(k, rj.optString(k));
        }
        JSONArray re = o.optJSONArray("rejected_excluded");
        if (re != null) { addAll(rejectedExcl, re); return; }
        // Draf versi sebelumnya (f47b8e27): pengecualian yang ditolak tetap "dikeluarkan" belum terkirim + pesan ERP →
        // kini merah lagi (DS-FR4), sama dengan penolakan yang tiba sekarang.
        for (String k : rejectedMsg.keySet()) {
            if (excluded.containsKey(k) && !sentExcluded.contains(k)) {
                excluded.remove(k);
                rejectedExcl.add(k);
            }
        }
    }

    private static void addAll(Set<String> into, JSONArray a) {
        for (int i = 0; a != null && i < a.length(); i++) if (!a.optString(i).isEmpty()) into.add(a.optString(i));
    }
}
