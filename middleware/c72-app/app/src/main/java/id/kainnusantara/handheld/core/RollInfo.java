package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Info roll C5 (ADAPTASI P3, APK 0.5.0-lab; kontrak dok 02 §4b, spec 2026-12-20 §7): model + pengurai jawaban
 * {@code GET /api/handheld/rolls/{id}/info}. Satu sumber dengan popup ERP: label status (roll & dokumen), aturan Ubah data
 * ({@code aturan_koreksi}) dan izin tombol ({@code can_correct}, {@code can_reprint}) datang dari SERVER — aplikasi tidak
 * menyimpan kosakata status atau angka aturan sendiri.
 * <p>"Lot" yang dilihat &amp; diubah staf = {@code expected.lot} (teks lot persis di kain), BUKAN {@code roll.lot} (nomor
 * lot ERP). {@code expected} disimpan persis untuk dikirim balik apa adanya saat Ubah data. Tag hanya tampil sebagai
 * 8 huruf terakhir ({@code epc_tail}). Logika murni (teruji host, {@code tests/RollInfoTest}); tampilan di
 * {@code RollInfoActivity}.
 */
public final class RollInfo {
    /** Dokumen terkait (tanpa duplikat) — {@code label} dan {@code status_label} berbahasa Indonesia dari server. */
    public static final class Doc {
        public final String type, id, number, label, status, statusLabel;

        Doc(JSONObject o) {
            type = Json.str(o, "type"); id = Json.str(o, "id"); number = Json.str(o, "number"); label = Json.str(o, "label");
            status = Json.str(o, "status"); statusLabel = Json.str(o, "status_label");
        }

        /** Judul baris: label jenis dokumen dari server (nomor tampil di baris kedua). */
        public String title() { return label.isEmpty() ? "Dokumen" : label; }
    }

    /** Satu kejadian riwayat roll ({@code kind} hanya untuk ikon — tidak pernah ditampilkan). */
    public static final class Event {
        public final String at, kind, title, docNumber, from, to, actor, note;
        /** Bertanda: masuk +, keluar −; null = kejadian tanpa perubahan qty. */
        public final Double qtyDelta;

        Event(JSONObject o) {
            at = Json.str(o, "at"); kind = Json.str(o, "kind"); title = Json.str(o, "title"); docNumber = Json.str(o, "doc_number");
            from = Json.str(o, "from"); to = Json.str(o, "to"); actor = Json.str(o, "actor"); note = Json.str(o, "note");
            qtyDelta = number(o, "qty_delta");
        }

        public long atMs() { return Json.time(at); }

        /** "+55 yd" / "−2,5 yd"; "" bila tanpa perubahan qty. */
        public String qtyText(String unit) {
            if (qtyDelta == null || Math.abs(qtyDelta) < 0.005) return "";
            String u = unitShort(unit);
            return (qtyDelta > 0 ? "+" : "−") + num(Math.abs(qtyDelta)) + (u.isEmpty() ? "" : " " + u);
        }

        /** "A-01 → B-02", "ke A-01", "dari A-01", atau "". */
        public String fromTo() {
            if (!from.isEmpty() && !to.isEmpty()) return from + " → " + to;
            if (!to.isEmpty()) return "ke " + to;
            if (!from.isEmpty()) return "dari " + from;
            return "";
        }
    }

    public final JSONObject raw, roll, expected;
    public final String id, rollNo, productName, sku, erpLot, dyeLot, grade, unit, status, statusLabel, warehouseName, binCode, binId,
            ownerName, epcTail, note;
    public final Double qty;
    public final boolean labelOutdated, canCorrect, canReprint;
    /** Panjang alasan minimal Ubah data (server {@code aturan_koreksi.alasan_min}); server tanpa aturan → 1 (tetap wajib). */
    public final int reasonMin;
    /** Status roll yang boleh diubah datanya (server); kosong = server tidak mengirim aturan → server yang memeriksa. */
    public final List<String> allowedStatuses;
    public final List<Doc> documents;
    /** Berurut waktu NAIK (urutan server). Tampilan memakai {@link #newestFirst()}. */
    public final List<Event> events;

    private RollInfo(JSONObject o) {
        raw = o;
        JSONObject r = o.optJSONObject("roll");
        if (r == null || Json.str(r, "id").isEmpty()) throw new IllegalArgumentException("Jawaban ERP tanpa data roll.");
        roll = r;
        JSONObject e = o.optJSONObject("expected");
        expected = e == null ? new JSONObject() : Json.parse(e.toString());
        id = Json.str(r, "id"); rollNo = Json.str(r, "roll_no"); productName = Json.str(r, "product_name"); sku = Json.str(r, "sku");
        erpLot = Json.str(r, "lot"); dyeLot = Json.str(r, "dye_lot"); grade = Json.str(r, "grade"); unit = Json.str(r, "unit");
        status = Json.str(r, "status"); statusLabel = Json.str(r, "status_label"); warehouseName = Json.str(r, "warehouse_name");
        binCode = Json.str(r, "bin_code"); binId = Json.str(r, "bin_id"); ownerName = Json.str(r, "owner_name");
        epcTail = Json.str(r, "epc_tail"); note = Json.str(r, "note");
        qty = number(r, "length_remaining");
        labelOutdated = r.optBoolean("label_outdated", false);
        canCorrect = o.optBoolean("can_correct", false);
        canReprint = o.optBoolean("can_reprint", false);
        JSONObject rules = o.optJSONObject("aturan_koreksi");
        reasonMin = Math.max(1, rules == null ? 1 : rules.optInt("alasan_min", 1));
        List<String> st = new ArrayList<>();
        JSONArray sa = rules == null ? null : rules.optJSONArray("status_boleh");
        for (int i = 0; sa != null && i < sa.length(); i++) st.add(sa.optString(i));
        allowedStatuses = Collections.unmodifiableList(st);
        List<Doc> ds = new ArrayList<>();
        JSONArray da = o.optJSONArray("documents");
        for (int i = 0; da != null && i < da.length(); i++) if (da.optJSONObject(i) != null) ds.add(new Doc(da.optJSONObject(i)));
        documents = Collections.unmodifiableList(ds);
        List<Event> es = new ArrayList<>();
        JSONArray ea = o.optJSONArray("events");
        for (int i = 0; ea != null && i < ea.length(); i++) if (ea.optJSONObject(i) != null) es.add(new Event(ea.optJSONObject(i)));
        events = Collections.unmodifiableList(es);
    }

    /** @throws IllegalArgumentException bila jawaban tidak membawa {@code roll.id}. */
    public static RollInfo parse(JSONObject o) { return new RollInfo(o == null ? new JSONObject() : o); }

    static Double number(JSONObject o, String k) {
        if (o == null || !o.has(k) || o.isNull(k)) return null;
        double v = o.optDouble(k, Double.NaN);
        return Double.isNaN(v) || Double.isInfinite(v) ? null : v;
    }

    // ── teks layar ──────────────────────────────────────────────────────────
    /** Qty besar di kartu: "52,5 yd"; "–" bila tidak ada. */
    public String qtyText() {
        if (qty == null) return "–";
        String u = unitShort(unit);
        return num(qty) + (u.isEmpty() ? "" : " " + u);
    }

    /** Lot yang dilihat staf: {@code expected.lot} → {@code dye_lot} → nomor lot ERP (data lama). */
    public String lotText() {
        String l = Json.str(expected, "lot");
        if (!l.isEmpty()) return l;
        return dyeLot.isEmpty() ? erpLot : dyeLot;
    }

    /** "Tag …ABCD1234" (8 huruf terakhir saja) atau "Belum bertag". */
    public String tagText() { return epcTail.isEmpty() ? "Belum bertag" : "Tag …" + epcTail; }

    /** "Gudang Soreang · Rak A-01" (bagian kosong dilewati). */
    public String placeText() {
        StringBuilder b = new StringBuilder(warehouseName);
        if (!binCode.isEmpty()) b.append(b.length() > 0 ? " · " : "").append("Rak ").append(binCode);
        return b.toString();
    }

    /** Label tidak lagi sesuai data (qty/lot/grade berubah sejak cetak terakhir) → tawarkan Cetak ulang label. */
    public boolean needsReprint() { return labelOutdated; }

    public boolean tagged() { return !epcTail.isEmpty(); }

    /** Tombol Cetak ulang label: izin {@code wms.print} dan roll bertag aktif (cetak tag baru lewat Cetak &amp; Verifikasi). */
    public boolean reprintAllowed() { return canReprint && tagged(); }

    /**
     * 0.5.1-lab (ERP KODE Task 8, ruling R-T8a, 22 Des 2026): Cetak ulang label = label RFID BARU dengan tag (EPC) BARU —
     * ERP menulis EPC baru ke chip dan memensiunkan tag lama (label teks saja di stok berchip = chip kosong → bacaan nyasar).
     * Kontrak API tidak berubah; teks staf wajib menyuruh mencabut label lama (dulu: "Tag di roll tetap sama").
     */
    public static final String REPRINT_NEW_TAG =
            "Label baru dengan tag (EPC) baru dicetak — cabut label lama dari roll, lalu tempel label baru.";

    /** Isi konfirmasi "Cetak ulang label?" (tombol kaki layar Info roll). */
    public static String reprintConfirmText(String rollNo) {
        return "Label roll " + rollNo + " dicetak ulang di printer gudang roll. " + REPRINT_NEW_TAG
                + " Tag lama tidak berlaku lagi.";
    }

    /** Isi tawaran cetak ulang sesudah Ubah data tersimpan (label tidak lagi sesuai data baru). */
    public static String reprintOfferText(String head) {
        return head + "\n\nLabel di roll sudah tidak sesuai data baru (qty, lot, atau grade). Cetak ulang label sekarang?\n\n"
                + REPRINT_NEW_TAG;
    }

    /** Kabar sesudah ERP menerima cetak ulang ({@code replay} = kiriman ulang yang sudah tercatat, tidak dicetak dua kali). */
    public static String reprintDoneText(String rollNo, String jobNumber, boolean replay) {
        String job = jobNumber == null || jobNumber.isEmpty() ? "" : " (" + jobNumber + ")";
        return (replay ? "Label roll " + rollNo + " sudah terkirim ke printer tadi" + job + " — tidak dicetak dua kali."
                : "Label roll " + rollNo + " dikirim ke printer" + job + ".") + " " + REPRINT_NEW_TAG;
    }

    /** Status roll termasuk {@code aturan_koreksi.status_boleh} (tanpa aturan dari server → server yang memeriksa). */
    public boolean statusEditable() { return allowedStatuses.isEmpty() || allowedStatuses.contains(status); }

    /** Tombol Ubah data aktif: izin {@code inventory.correct_roll} + status boleh (server tetap memeriksa ulang). */
    public boolean correctAllowed() { return canCorrect && statusEditable(); }

    /** Status roll dipesan dokumen (kode status roll ERP, transisi kontrak {@code reserved → delivered}). */
    public static final String STATUS_RESERVED = "reserved";

    /**
     * Alasan tombol Ubah data dimatikan; "" bila aktif atau tanpa izin. Disusun dari ATURAN SERVER: status roll (label server)
     * tidak termasuk {@code aturan_koreksi.status_boleh} — tanpa daftar status buatan aplikasi. {@code status_boleh} hanya
     * berisi kode (tanpa label), jadi kodenya tidak ditampilkan; roll yang dipesan dokumen mendapat langkah lanjutnya.
     */
    public String correctBlockedText() {
        if (!canCorrect || statusEditable()) return "";
        String s = statusLabel.isEmpty() ? "ini" : statusLabel;
        String base = "Roll berstatus " + s + " — menurut aturan ERP, data roll berstatus ini tidak bisa diubah.";
        if (STATUS_RESERVED.equals(status)) return base + " Lepas dulu roll dari dokumen pemesannya (lihat tab Dokumen), lalu ubah datanya.";
        return base + " Ubah statusnya lewat ERP dulu bila datanya memang perlu diperbaiki.";
    }

    /** Riwayat untuk layar: terbaru di atas (urutan server naik dibalik; daftar asli tidak diubah). */
    public List<Event> newestFirst() {
        List<Event> out = new ArrayList<>(events);
        Collections.reverse(out);
        return out;
    }

    /** Isi ringkas untuk layar Ubah data (intent): kartu, expected, aturan, izin — tanpa riwayat & dokumen. */
    public JSONObject slim() {
        JSONObject o = Json.obj("roll", Json.parse(roll.toString()), "expected", Json.parse(expected.toString()),
                "can_correct", canCorrect, "can_reprint", canReprint);
        JSONObject rules = raw.optJSONObject("aturan_koreksi");
        if (rules != null) Json.put(o, "aturan_koreksi", Json.parse(rules.toString()));
        return o;
    }

    // ── angka & satuan (tanpa locale, AUD-MW-23) ───────────────────────────
    /** Tampilan: ribuan titik, paling banyak 2 desimal koma; bilangan bulat tanpa desimal. 1234.25 → "1.234,25". */
    public static String num(double v) {
        if (Double.isNaN(v) || Double.isInfinite(v)) return "0";
        long hund = Math.round(Math.abs(v) * 100);
        long whole = hund / 100, dec = hund % 100;
        String s = Long.toString(whole);
        StringBuilder b = new StringBuilder();
        if (v < 0 && hund != 0) b.append('-');
        int lead = s.length() % 3 == 0 ? 3 : s.length() % 3;
        b.append(s, 0, lead);
        for (int i = lead; i < s.length(); i += 3) b.append('.').append(s, i, i + 3);
        if (dec != 0) b.append(',').append(dec % 10 == 0 ? Long.toString(dec / 10) : (dec < 10 ? "0" + dec : Long.toString(dec)));
        return b.toString();
    }

    /** Isian awal PERSIS (tanpa pembulatan/ribuan): 52.125 → "52,125", 55.0 → "55" — supaya isian sama tidak terhitung berubah. */
    public static String plain(double v) {
        if (Double.isNaN(v) || Double.isInfinite(v)) return "";
        String s = BigDecimal.valueOf(v).stripTrailingZeros().toPlainString();
        return s.replace('.', ',');
    }

    /** Singkatan satuan di layar: yard → yd, meter → m; satuan lain apa adanya. */
    public static String unitShort(String unit) {
        String u = unit == null ? "" : unit.trim();
        String l = u.toLowerCase(Locale.ROOT);
        if (l.equals("yard") || l.equals("yards") || l.equals("yd") || l.equals("yds")) return "yd";
        if (l.equals("meter") || l.equals("metre") || l.equals("m") || l.equals("mtr")) return "m";
        return u;
    }
}
