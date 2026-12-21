package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Tes host layar Ubah data roll C5 (ADAPTASI P4, kontrak dok 02 §4b): urai qty ketikan, validasi isian, hanya field yang
 * berubah + {@code expected} persis di badan, ringkasan sebelum → sesudah, isi ulang dari data terbaru (409), pemetaan
 * galat HTTP 4xx/5xx → tindakan layar, dan kunci idempotensi (badan sama = kunci sama).
 */
public final class RollEditFormTest {
    static int passed;

    static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError("GAGAL: " + label);
        passed++;
        System.out.println("PASS " + label);
    }

    public static void main(String[] a) throws Exception {
        qty(); reason(); noChange(); body(); fields(); limits(); summary(); rebase(); outcome(); staffText(); key();
        System.out.println("RollEditFormTest: " + passed + " PASS");
    }

    static RollInfo info() { return RollInfo.parse(Json.parse(RollInfoTest.SAMPLE)); }

    static RollEditForm form() { return RollEditForm.of(info()); }

    static String err(String raw) {
        try { RollEditForm.parseQty(raw); return null; } catch (RollEditForm.Invalid e) { return e.getMessage(); }
    }

    static void qty() throws Exception {
        check(RollEditForm.parseQty("52,5") == 52.5 && RollEditForm.parseQty("52.5") == 52.5 && RollEditForm.parseQty(" 7 ") == 7.0,
                "qty: \"52,5\" = 52.5 (koma desimal diterima, juga titik)");
        check("Qty harus lebih dari 0".equals(err("0")) && "Qty harus lebih dari 0".equals(err("0,0")) && "Qty harus lebih dari 0".equals(err("-3")),
                "qty: 0 / negatif → \"Qty harus lebih dari 0\"");
        check(err("abc") != null && err("abc").startsWith("Qty harus angka") && err("1.234,5") != null && err("52,") != null,
                "qty: bukan angka → galat berpesan");
        check("Qty wajib diisi".equals(err("  ")) && "Qty wajib diisi".equals(err(null)), "qty: kosong → wajib diisi");
    }

    static void reason() {
        RollEditForm f = form().qty("52").reason("ukur");
        List<String> e = f.errors();
        check(e.size() == 1 && e.get(0).equals("Alasan minimal 5 huruf") && !f.canSave(), "alasan < alasan_min (5, dari server) → galat, tidak bisa simpan");
        check(form().qty("52").reason("  ukur  ").errors().contains("Alasan minimal 5 huruf"), "alasan: spasi di tepi tidak dihitung");
        check(form().qty("52").reason("Diukur").canSave(), "alasan ≥ 5 huruf + ada perubahan → bisa simpan");
        JSONObject s = Json.parse(RollInfoTest.SAMPLE);
        Json.put(s.getJSONObject("aturan_koreksi"), "alasan_min", 8);
        check(RollEditForm.of(RollInfo.parse(s)).qty("52").reason("Diukur").errors().contains("Alasan minimal 8 huruf"),
                "alasan: panjang minimal mengikuti aturan_koreksi server");
    }

    static void noChange() {
        RollEditForm f = form().reason("Cek ulang saja");
        check(!f.hasChanges() && !f.canSave(), "tanpa perubahan → canSave() == false");
        check(!form().qty("52,50").lot(" LOT 7 ").grade("a").bin("a-01").note("").reason("Cek ulang saja").canSave(),
                "isian sama dengan data sekarang (52,50 · lot berspasi · grade huruf kecil · kode rak huruf kecil) → tetap tanpa perubahan");
        check("52,5".equals(form().qtyInput()) && "LOT 7".equals(form().lotInput()) && "A".equals(form().gradeInput())
                && "A-01".equals(form().binInput()) && "".equals(form().noteInput()), "isian awal = data sekarang (lot tampil, kode rak)");
    }

    static void body() throws Exception {
        RollInfo i = info();
        JSONObject b = RollEditForm.of(i).qty("52").reason("  Diukur ulang  ").toBody();
        Set<String> keys = new HashSet<>();
        java.util.Iterator<String> it = b.keys();
        while (it.hasNext()) keys.add(it.next());
        check(keys.equals(new HashSet<>(Arrays.asList("changes", "reason", "expected"))), "badan: hanya changes + reason + expected");
        JSONObject ch = b.getJSONObject("changes");
        check(ch.length() == 1 && ch.getDouble("qty") == 52.0, "badan: changes hanya field yang berubah (qty)");
        check(Json.canonical(b.getJSONObject("expected")).equals(Json.canonical(i.expected)), "badan: expected = info.expected apa adanya");
        check("Diukur ulang".equals(b.getString("reason")), "badan: alasan dirapikan");
        JSONObject s = Json.parse(RollInfoTest.SAMPLE);
        Json.put(s.getJSONObject("expected"), "bin_id", JSONObject.NULL);
        Json.put(s.getJSONObject("roll"), "bin_code", "");
        JSONObject nb = RollEditForm.of(RollInfo.parse(s)).grade("B").reason("Turun grade").toBody();
        check(nb.getJSONObject("expected").has("bin_id") && nb.getJSONObject("expected").isNull("bin_id")
                && nb.getJSONObject("changes").length() == 1 && "B".equals(nb.getJSONObject("changes").getString("grade")),
                "badan: expected.bin_id null tetap terkirim (kunci wajib server); roll tanpa rak + rak kosong = tidak berubah");
        boolean threw = false;
        try { form().reason("Cek ulang saja").toBody(); } catch (RollEditForm.Invalid e) { threw = e.getMessage().contains("Tidak ada"); }
        check(threw, "badan: tanpa perubahan → tidak dibuat");
    }

    static void fields() throws Exception {
        JSONObject ch = form().qty("52,5").lot("LOT 8").grade("b").bin("B-02").note(" Tepi kotor ").reason("Koreksi lengkap").toBody().getJSONObject("changes");
        check(!ch.has("qty") && "LOT 8".equals(ch.getString("lot")) && "B".equals(ch.getString("grade")) && "B-02".equals(ch.getString("bin_id"))
                && "Tepi kotor".equals(ch.getString("note")), "field: lot · grade (huruf besar) · rak (kode) · catatan dirapikan; qty sama tidak dikirim");
        check(form().bin("bin_a01").reason("Pindah rak").errors().isEmpty() && !form().bin("bin_a01").reason("Pindah rak").hasChanges(),
                "field: rak = id rak sekarang → tidak berubah");
        List<String> e = form().lot(" ").grade("").bin("").reason("Kosongkan semua").errors();
        check(e.contains("Lot tidak boleh kosong") && e.contains("Grade tidak boleh kosong") && e.contains("Rak tidak boleh kosong — isi atau pindai kode rak"),
                "field: lot/grade/rak yang sudah terisi tidak boleh dikosongkan");
        check(form().qty("abc").reason("Diukur ulang").hasChanges() && !form().qty("abc").reason("Diukur ulang").canSave(),
                "field: qty tidak sah = dianggap diubah tetapi tidak bisa simpan");
        JSONObject noCode = Json.parse(RollInfoTest.SAMPLE);
        Json.put(noCode.getJSONObject("roll"), "bin_code", "");
        RollEditForm nc = RollEditForm.of(RollInfo.parse(noCode)).reason("Cek data roll");
        check("".equals(nc.binInput()) && nc.errors().isEmpty() && !nc.hasChanges(),
                "field: rak tanpa kode → isian kosong (id rak tidak pernah tampil), kosong = tidak berubah");
    }

    static String rep(char ch, int n) {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < n; i++) b.append(ch);
        return b.toString();
    }

    /** Peninjauan Task 7 #3 — isian terlalu panjang DITOLAK dengan pesan batasnya, tidak dipotong diam-diam. */
    static void limits() throws Exception {
        RollEditForm n = form().note(rep('x', 501)).reason("Catatan panjang");
        check(n.errors().contains("Catatan paling panjang 500 huruf (sekarang 501)") && !n.canSave(), "batas: catatan 501 huruf → ditolak dengan pesan (bukan dipotong)");
        boolean threw = false;
        try { n.changes(); } catch (RollEditForm.Invalid e) { threw = e.getMessage().startsWith("Catatan paling panjang 500"); }
        check(threw, "batas: changes() juga menolak catatan terlalu panjang");
        check(form().note(rep('x', 500)).reason("Catatan panjang").toBody().getJSONObject("changes").getString("note").length() == 500,
                "batas: catatan tepat 500 huruf dikirim utuh");
        RollEditForm l = form().lot(rep('L', 81)).reason("Lot panjang");
        check(l.errors().contains("Lot paling panjang 80 huruf (sekarang 81)") && !l.canSave(), "batas: lot 81 huruf → ditolak dengan pesan");
        check(form().lot(rep('L', 80)).reason("Lot panjang").toBody().getJSONObject("changes").getString("lot").length() == 80, "batas: lot 80 huruf dikirim utuh");
        check(form().qty("52").reason(rep('a', 501)).errors().contains("Alasan paling panjang 500 huruf (sekarang 501)"),
                "batas: alasan > 500 huruf ditolak di alat (bukan galat validasi mentah dari ERP)");
    }

    static void summary() {
        List<String> s = form().qty("52").bin("B-02").note("Tepi kotor").reason("Diukur ulang").summary();
        check(s.equals(Arrays.asList("Qty: 52,5 yd → 52 yd", "Rak: A-01 → B-02", "Catatan: (kosong) → Tepi kotor")),
                "ringkasan konfirmasi: sebelum → sesudah per field yang berubah");
        check(form().reason("Diukur ulang").summary().isEmpty(), "ringkasan: tanpa perubahan → kosong");
    }

    static void rebase() throws Exception {
        RollEditForm f = form().qty("52").reason("Diukur ulang");
        JSONObject latest = Json.parse("{\"id\":\"roll_7\",\"roll_no\":\"RL-0007\",\"length_remaining\":50,\"unit\":\"yard\",\"lot\":\"LOT 9\","
                + "\"grade\":\"B\",\"bin_id\":\"bin_b02\",\"bin_code\":\"B-02\",\"status\":\"available\",\"status_label\":\"Tersedia\",\"note\":\"Dari ERP\"}");
        f.rebase(latest);
        check("50".equals(f.qtyInput()) && "LOT 9".equals(f.lotInput()) && "B".equals(f.gradeInput()) && "B-02".equals(f.binInput())
                && "Dari ERP".equals(f.noteInput()), "409: isian diisi ulang dari data terbaru");
        check("Diukur ulang".equals(f.reasonInput()) && !f.hasChanges(), "409: alasan tetap; perubahan harus diisi ulang staf");
        JSONObject b = f.qty("49").toBody();
        check(Json.canonical(b.getJSONObject("expected")).equals(Json.canonical(latest)) && b.getJSONObject("changes").getDouble("qty") == 49.0,
                "409: kiriman berikutnya memakai expected = detail.roll (data terbaru)");
    }

    static JSONObject det(String json) { return Json.parse(json); }

    static void outcome() {
        JSONObject changed = det("{\"code\":\"ROLL_CHANGED\",\"message\":\"x\",\"roll\":{\"length_remaining\":50}}");
        check(RollEditForm.classify(409, "ROLL_CHANGED", changed) == RollEditForm.Outcome.REBASE, "galat: 409 ROLL_CHANGED + roll → isi ulang dari data terbaru (kunci baru)");
        check(RollEditForm.classify(409, "ROLL_CHANGED", det("{\"code\":\"ROLL_CHANGED\"}")) == RollEditForm.Outcome.RELOAD, "galat: ROLL_CHANGED tanpa roll → muat ulang info");
        check(RollEditForm.classify(409, "ROLL_BUSY", det("{\"code\":\"ROLL_BUSY\",\"roll\":{}}")) == RollEditForm.Outcome.RETRY, "galat: 409 ROLL_BUSY → ulang dengan kunci SAMA");
        check(RollEditForm.classify(409, "REQUEST_IN_PROGRESS", null) == RollEditForm.Outcome.RETRY, "galat: REQUEST_IN_PROGRESS → ulang kunci sama");
        check(RollEditForm.classify(503, "MODE_ADAPTASI_TAK_TERBACA", null) == RollEditForm.Outcome.RETRY, "galat: 503 mode adaptasi tak terbaca → ulang kunci sama");
        check(RollEditForm.classify(500, "CORRECTION_FAILED", det("{\"status\":\"partial\",\"applied\":[\"qty\"]}")) == RollEditForm.Outcome.RELOAD,
                "galat: 500 CORRECTION_FAILED sebagian berlaku → muat ulang info (expected baru) sebelum mengulang");
        check(RollEditForm.classify(500, "CORRECTION_FAILED", det("{\"status\":\"failed\",\"applied\":[]}")) == RollEditForm.Outcome.RETRY,
                "galat: 500 tanpa perubahan berlaku → ulang kunci sama");
        check(RollEditForm.classify(409, "BIN_CAPACITY_FULL", det("{\"status\":\"partial\",\"applied\":[\"lot\"]}")) == RollEditForm.Outcome.RELOAD,
                "galat: penolakan apa pun dengan status partial → muat ulang info");
        check(RollEditForm.classify(0, "NETWORK", null) == RollEditForm.Outcome.RETRY, "galat: jaringan putus → ulang kunci sama (tidak tercatat dua kali)");
        check(RollEditForm.classify(400, "QTY_INVALID", det("{}")) == RollEditForm.Outcome.REJECTED
                && RollEditForm.classify(409, "ROLL_RESERVED", null) == RollEditForm.Outcome.REJECTED
                && RollEditForm.classify(404, "ROLL_NOT_FOUND", null) == RollEditForm.Outcome.REJECTED, "galat: validasi / roll dipegang / tidak ada → tampilkan, kunci baru");
        check(RollEditForm.classify(409, "IDEMPOTENCY_CONFLICT", null) == RollEditForm.Outcome.RELOAD, "galat: IDEMPOTENCY_CONFLICT → muat ulang info, kunci baru");
        check(RollEditForm.classify(409, "ROLL_MOVING", det("{\"code\":\"ROLL_MOVING\",\"message\":\"Roll RL-1 sedang dalam perpindahan\"}")) == RollEditForm.Outcome.REJECTED,
                "galat: 409 ROLL_MOVING (roll sedang dipindah) → final, tampilkan pesan, kunci baru (tidak diulang otomatis)");
        check(RollEditForm.classify(401, "", null) == RollEditForm.Outcome.LOGIN, "galat: 401 → login ulang");
        check("Qty, Rak".equals(RollEditForm.fieldList(new JSONArray(Arrays.asList("qty", "bin_id")))) && "".equals(RollEditForm.fieldList(null)),
                "galat: field yang sudah berlaku dalam bahasa layar");
        check("Lot, data lain".equals(RollEditForm.fieldList(new JSONArray(Arrays.asList("lot", "dye_lot", "lot_id")))),
                "galat: kunci field tak dikenal → \"data lain\" (sekali, kode tidak tampil)");
    }

    /** Peninjauan Task 7 #4 — teks transport mentah tidak pernah tampil ke staf. */
    static void staffText() {
        check(ErrorPolicy.SERVER_TROUBLE.equals(ErrorPolicy.staffText(502, "", "ERP HTTP 502"))
                && ErrorPolicy.SERVER_TROUBLE.equals(ErrorPolicy.staffText(500, "", "Internal Server Error"))
                && ErrorPolicy.SERVER_TROUBLE.equals(ErrorPolicy.staffText(504, "", "<html>Gateway Time-out</html>")),
                "teks staf: 5xx tanpa JSON (proxy 502/504, halaman HTML) → \"Server sedang bermasalah, coba lagi sebentar.\"");
        String pesan = "Ubah data roll terhenti karena galat sistem: x";
        check(pesan.equals(ErrorPolicy.staffText(500, "CORRECTION_FAILED", pesan)), "teks staf: 5xx berkode KNHOST → pesan server apa adanya");
        check(ErrorPolicy.staffText(404, "", "Not Found").startsWith("Fitur atau data ini belum ada di ERP")
                && ErrorPolicy.staffText(400, "VALIDATION", "Isi permintaan tidak valid: [{\"loc\":1}]").startsWith("Isian ditolak ERP")
                && ErrorPolicy.staffText(0, "NETWORK", "Tidak tersambung ke ERP: timeout").startsWith("Tidak tersambung ke ERP. Periksa Wi-Fi"),
                "teks staf: \"Not Found\" / JSON validasi / jaringan → kalimat sehari-hari");
        check("Roll belum punya tag RFID aktif".equals(ErrorPolicy.staffText(400, "", "Roll belum punya tag RFID aktif")),
                "teks staf: pesan Indonesia tanpa kode (detail teks) tetap tampil");
    }

    static void key() {
        AtomicInteger n = new AtomicInteger();
        RollEditForm.RequestKey k = new RollEditForm.RequestKey();
        String a = k.keyFor("{\"a\":1}", () -> "kor-" + n.incrementAndGet());
        check(a.equals(k.keyFor("{\"a\":1}", () -> "kor-" + n.incrementAndGet())), "kunci: badan sama (ulang sesudah gangguan) → kunci sama");
        String b = k.keyFor("{\"a\":2}", () -> "kor-" + n.incrementAndGet());
        check(!b.equals(a), "kunci: isian berubah → kunci baru");
        k.settle();
        check(!k.keyFor("{\"a\":2}", () -> "kor-" + n.incrementAndGet()).equals(b), "kunci: sesudah hasil final → kunci baru walau badan sama");
        String g = RollEditForm.RequestKey.generate();
        check(g.length() >= 8 && g.length() <= 80 && g.startsWith("kor-"), "kunci: 8–80 huruf (kontrak Idempotency-Key)");
    }
}
