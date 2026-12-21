package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.function.Supplier;
import java.util.regex.Pattern;

/**
 * Isian layar Ubah data roll C5 (ADAPTASI P4, APK 0.5.0-lab; kontrak dok 02 §4b, spec 2026-12-20 §8). Hanya online:
 * koreksi stok butuh validasi seketika, jadi tidak lewat antrean offline.
 * <ul>
 *   <li>Data "sebelum" = {@code expected} info roll (qty, lot tampil, grade, rak) + kode rak &amp; catatan kartu.
 *       {@code expected} dikirim balik PERSIS (compare-and-set server).</li>
 *   <li>{@link #toBody()} hanya memuat field yang BERUBAH + {@code reason} + {@code expected}. Qty dalam satuan roll
 *       (koma desimal diterima). Qty 0 (roll habis) tidak dibuka di C5 — dicatat dari ERP.</li>
 *   <li>Rak = kode rak hasil ketik / pindai label; server mengurai id ATAU kode rak (resolver alamat ERP).</li>
 *   <li>Panjang alasan minimal dari server ({@code aturan_koreksi.alasan_min}), tidak dikunci di aplikasi.</li>
 *   <li>409 {@code ROLL_CHANGED} → {@link #rebase(JSONObject)} dengan {@code detail.roll} (data terbaru = expected baru);
 *       galat lain → {@link #classify}. Kunci idempotensi: {@link RequestKey}.</li>
 * </ul>
 * Logika murni (teruji host, {@code tests/RollEditFormTest}); tampilan di {@code RollEditActivity}.
 */
public final class RollEditForm {
    /** Isian tidak sah — pesan siap tampil. */
    public static final class Invalid extends Exception {
        public Invalid(String m) { super(m); }
    }

    /** Tindakan layar sesudah galat kirim (HTTP 4xx/5xx endpoint {@code /correct}). */
    public enum Outcome {
        /** 409 ROLL_CHANGED + {@code detail.roll}: isi ulang dari data terbaru, kirim berikutnya dengan kunci BARU. */
        REBASE,
        /** Sebagian sudah berlaku ({@code status: partial}) / data tidak pasti: muat ulang info dulu, kunci BARU. */
        RELOAD,
        /** Sementara (jaringan, ROLL_BUSY, sedang diproses, 5xx tanpa perubahan, 503 mode): ulang dengan kunci SAMA. */
        RETRY,
        /** Sesi login habis. */
        LOGIN,
        /** Final (validasi, roll dipegang dokumen, izin, tidak ada): tampilkan pesan, kunci BARU. */
        REJECTED
    }

    static final double EPS = 1e-6;
    /**
     * Batas panjang yang sama dengan server (lot dipotong 80, catatan 500, alasan ≤ 500 di skema permintaan) — server tidak
     * mengirim batas ini di {@code aturan_koreksi}, jadi C5 MENOLAK isian yang lebih panjang dengan pesan (tidak memotong diam-diam).
     */
    public static final int LOT_MAX = 80, NOTE_MAX = 500, REASON_MAX = 500;
    private static final Pattern QTY = Pattern.compile("^-?[0-9]+([.,][0-9]+)?$");
    private static final Set<String> TRANSIENT = new HashSet<>(Arrays.asList(
            "ROLL_BUSY", "REQUEST_IN_PROGRESS", "SAGA_IN_PROGRESS", "MODE_ADAPTASI_TAK_TERBACA"));

    private final int reasonMin;
    private JSONObject expected;
    private Double qtyBefore;
    private String unit = "", lotBefore = "", gradeBefore = "", binIdBefore = "", binCodeBefore = "", noteBefore = "";
    private String qtyIn = "", lotIn = "", gradeIn = "", binIn = "", noteIn = "", reasonIn = "";

    private RollEditForm(JSONObject expected, String unit, String binCode, String note, int reasonMin) {
        this.reasonMin = Math.max(1, reasonMin);
        base(expected, unit, binCode, note);
    }

    public static RollEditForm of(RollInfo info) { return new RollEditForm(info.expected, info.unit, info.binCode, info.note, info.reasonMin); }

    public static RollEditForm of(JSONObject expected, String unit, String binCode, String note, int reasonMin) {
        return new RollEditForm(expected, unit, binCode, note, reasonMin);
    }

    private void base(JSONObject exp, String unitName, String binCode, String note) {
        expected = exp == null ? new JSONObject() : Json.parse(exp.toString());
        qtyBefore = RollInfo.number(expected, "length_remaining");
        lotBefore = Json.str(expected, "lot");
        gradeBefore = Json.str(expected, "grade");
        binIdBefore = Json.str(expected, "bin_id");
        if (unitName != null && !unitName.isEmpty()) unit = unitName;
        binCodeBefore = binCode == null ? "" : binCode;
        noteBefore = note == null ? "" : note;
        qtyIn = qtyBefore == null ? "" : RollInfo.plain(qtyBefore);
        lotIn = lotBefore;
        gradeIn = gradeBefore;
        binIn = binCodeBefore;   // kode rak saja (id rak = kode teknis, tidak ditampilkan)
        noteIn = noteBefore;
    }

    /**
     * Data roll terbaru dari 409 {@code ROLL_CHANGED} ({@code detail.roll}): menjadi data "sebelum" + {@code expected}
     * kiriman berikutnya (apa adanya, kontrak §4b). Isian kembali ke data terbaru (staf mengisi ulang); alasan tetap.
     */
    public void rebase(JSONObject latest) {
        if (latest == null) return;
        base(latest, Json.str(latest, "unit"), Json.str(latest, "bin_code"), Json.str(latest, "note"));
    }

    // ── isian ───────────────────────────────────────────────────────────────
    public RollEditForm qty(String v) { qtyIn = v == null ? "" : v; return this; }
    public RollEditForm lot(String v) { lotIn = v == null ? "" : v; return this; }
    public RollEditForm grade(String v) { gradeIn = v == null ? "" : v; return this; }
    public RollEditForm bin(String v) { binIn = v == null ? "" : v; return this; }
    public RollEditForm note(String v) { noteIn = v == null ? "" : v; return this; }
    public RollEditForm reason(String v) { reasonIn = v == null ? "" : v; return this; }

    public String qtyInput() { return qtyIn; }
    public String lotInput() { return lotIn; }
    public String gradeInput() { return gradeIn; }
    public String binInput() { return binIn; }
    public String noteInput() { return noteIn; }
    public String reasonInput() { return reasonIn; }
    public int reasonMin() { return reasonMin; }
    public String unit() { return unit; }

    /** Qty ketikan staf ("52,5" atau "52.5") dalam satuan roll; harus &gt; 0. */
    public static double parseQty(String raw) throws Invalid {
        String s = raw == null ? "" : raw.trim().replace(" ", "");
        if (s.isEmpty()) throw new Invalid("Qty wajib diisi");
        Double v = QTY.matcher(s).matches() ? Parse.decimal(s) : null;
        if (v == null) throw new Invalid("Qty harus angka, mis. 52,5");
        if (v <= 0) throw new Invalid("Qty harus lebih dari 0");
        return v;
    }

    /** Roll sudah di rak yang berkode → isian rak tidak boleh dikosongkan (rak tanpa kode: kosong = tidak berubah). */
    private boolean hadBin() { return !binCodeBefore.isEmpty(); }

    /** Semua galat isian (urut tampil); kosong = sah. */
    public List<String> errors() {
        List<String> e = new ArrayList<>();
        try { parseQty(qtyIn); } catch (Invalid x) { e.add(x.getMessage()); }
        if (lotIn.trim().isEmpty() && !lotBefore.isEmpty()) e.add("Lot tidak boleh kosong");
        String tooLong = tooLong("Lot", lotIn, LOT_MAX);
        if (tooLong != null) e.add(tooLong);
        if (gradeIn.trim().isEmpty() && !gradeBefore.isEmpty()) e.add("Grade tidak boleh kosong");
        if (binIn.trim().isEmpty() && hadBin()) e.add("Rak tidak boleh kosong — isi atau pindai kode rak");
        tooLong = tooLong("Catatan", noteIn, NOTE_MAX);
        if (tooLong != null) e.add(tooLong);
        if (reasonIn.trim().length() < reasonMin) e.add("Alasan minimal " + reasonMin + " huruf");
        tooLong = tooLong("Alasan", reasonIn, REASON_MAX);
        if (tooLong != null) e.add(tooLong);
        return e;
    }

    /** "Lot paling panjang 80 huruf (sekarang 93)" atau null. */
    static String tooLong(String label, String raw, int max) {
        int n = raw == null ? 0 : raw.trim().length();
        return n > max ? label + " paling panjang " + max + " huruf (sekarang " + n + ")" : null;
    }

    /** Hanya field yang berubah (sudah dirapikan). @throws Invalid bila isian tidak sah. */
    public JSONObject changes() throws Invalid {
        JSONObject c = new JSONObject();
        double q = parseQty(qtyIn);
        if (qtyBefore == null || Math.abs(q - qtyBefore) > EPS) Json.put(c, "qty", q);
        String lot = lotIn.trim();
        if (lot.isEmpty()) { if (!lotBefore.isEmpty()) throw new Invalid("Lot tidak boleh kosong"); }
        else if (lot.length() > LOT_MAX) throw new Invalid(tooLong("Lot", lot, LOT_MAX));
        else if (!lot.equals(lotBefore.trim())) Json.put(c, "lot", lot);
        String g = gradeIn.trim().toUpperCase(Locale.ROOT);
        if (g.isEmpty()) { if (!gradeBefore.isEmpty()) throw new Invalid("Grade tidak boleh kosong"); }
        else if (!g.equalsIgnoreCase(gradeBefore.trim())) Json.put(c, "grade", g);
        String b = binIn.trim();
        if (b.isEmpty()) { if (hadBin()) throw new Invalid("Rak tidak boleh kosong — isi atau pindai kode rak"); }
        else if (!b.equalsIgnoreCase(binCodeBefore.trim()) && !b.equals(binIdBefore)) Json.put(c, "bin_id", b);
        String n = noteIn.trim();
        if (n.length() > NOTE_MAX) throw new Invalid(tooLong("Catatan", n, NOTE_MAX));
        n = Parse.clip(n, NOTE_MAX);   // hanya membuang karakter kontrol (panjang sudah diperiksa)
        if (!n.equals(noteBefore.trim())) Json.put(c, "note", n);
        return c;
    }

    /** Ada isian yang beda dari data sekarang (isian tidak sah dihitung berubah). */
    public boolean hasChanges() {
        try { return changes().length() > 0; } catch (Invalid e) { return true; }
    }

    /** Tombol simpan: isian sah, alasan cukup, dan ada perubahan. */
    public boolean canSave() { return errors().isEmpty() && hasChanges(); }

    /** Badan {@code POST /rolls/{id}/correct}: {@code {changes, reason, expected}} — expected persis dari server. */
    public JSONObject toBody() throws Invalid {
        List<String> e = errors();
        if (!e.isEmpty()) throw new Invalid(e.get(0));
        JSONObject c = changes();
        if (c.length() == 0) throw new Invalid("Tidak ada data yang berubah");
        return Json.obj("changes", c, "reason", reasonIn.trim(), "expected", Json.parse(expected.toString()));
    }

    /** Baris konfirmasi "sebelum → sesudah" per field yang berubah (kosong bila tidak ada / isian tidak sah). */
    public List<String> summary() {
        List<String> out = new ArrayList<>();
        JSONObject c;
        try { c = changes(); } catch (Invalid e) { return out; }
        String u = RollInfo.unitShort(unit);
        String us = u.isEmpty() ? "" : " " + u;
        if (c.has("qty")) out.add("Qty: " + (qtyBefore == null ? "(kosong)" : RollInfo.num(qtyBefore) + us) + " → " + RollInfo.num(c.optDouble("qty")) + us);
        if (c.has("lot")) out.add("Lot: " + shown(lotBefore) + " → " + Json.str(c, "lot"));
        if (c.has("grade")) out.add("Grade: " + shown(gradeBefore) + " → " + Json.str(c, "grade"));
        if (c.has("bin_id")) out.add("Rak: " + (binCodeBefore.isEmpty() ? "(belum ada)" : binCodeBefore) + " → " + Json.str(c, "bin_id"));
        if (c.has("note")) out.add("Catatan: " + shown(noteBefore) + " → " + shown(Json.str(c, "note")));
        return out;
    }

    private static String shown(String s) { return s == null || s.trim().isEmpty() ? "(kosong)" : s.trim(); }

    // ── galat kirim ─────────────────────────────────────────────────────────
    /**
     * Tindakan layar untuk galat {@code POST /correct} (HTTP 4xx/5xx — bukan 200 + status:conflict seperti batch).
     * Urutan: 401 → login; {@code detail.status == "partial"} (sebagian sudah berlaku) → muat ulang info;
     * ROLL_CHANGED + roll → isi ulang dari data terbaru; sementara → kunci sama; sisanya final.
     */
    public static Outcome classify(int status, String code, JSONObject detail) {
        String c = code == null ? "" : code;
        if (status == 401) return Outcome.LOGIN;
        if ("partial".equals(Json.str(detail, "status"))) return Outcome.RELOAD;
        if ("ROLL_CHANGED".equals(c)) return detail != null && detail.optJSONObject("roll") != null ? Outcome.REBASE : Outcome.RELOAD;
        if ("IDEMPOTENCY_CONFLICT".equals(c)) return Outcome.RELOAD;
        if (TRANSIENT.contains(c)) return Outcome.RETRY;
        if (status <= 0 || status == 408 || status == 425 || status == 429 || status >= 500) return Outcome.RETRY;
        return Outcome.REJECTED;
    }

    /** Nama field dalam bahasa layar: ["qty","bin_id"] → "Qty, Rak"; kunci tak dikenal → "data lain" (kode tidak tampil). */
    public static String fieldList(JSONArray applied) {
        java.util.LinkedHashSet<String> out = new java.util.LinkedHashSet<>();
        for (int i = 0; applied != null && i < applied.length(); i++) {
            String f = applied.optString(i, "");
            if (f.trim().isEmpty()) continue;
            switch (f) {
                case "qty": out.add("Qty"); break;
                case "unit": out.add("Satuan"); break;
                case "lot": out.add("Lot"); break;
                case "grade": out.add("Grade"); break;
                case "bin_id": out.add("Rak"); break;
                case "note": out.add("Catatan"); break;
                default: out.add("data lain"); break;
            }
        }
        return String.join(", ", out);
    }

    /**
     * Kunci idempotensi satu kiriman Ubah data: badan SAMA → kunci sama (ulang sesudah gangguan sementara tidak
     * mencatat dua kali); badan berbeda → kunci baru; {@link #settle()} sesudah hasil final (sukses / ditolak / data
     * berubah) → kiriman berikutnya memakai kunci baru.
     */
    public static final class RequestKey {
        private String key, body;

        public static String generate() { return "kor-" + Json.uuid(); }

        public synchronized String keyFor(String canonicalBody, Supplier<String> gen) {
            if (key == null || !canonicalBody.equals(body)) { key = gen.get(); body = canonicalBody; }
            return key;
        }

        public synchronized void settle() { key = null; body = null; }
    }
}
