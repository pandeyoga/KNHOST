package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Barang Keluar dari C5 (C5-BKL, pemilik 22 Des 2026; APK 0.5.2-lab): model + logika layar {@code ManualIssueActivity}
 * di atas kontrak {@code /api/handheld/manual-issues} (opsi → pratinjau EPC → Keluarkan). Roll SELALU keluar UTUH; tidak
 * ada cetak. ERP memakai jalur BKL yang sama dengan form web ({@code manual_issue_service}).
 * <ul>
 *   <li>{@link Options} — PT bermode adaptasi + gudang + daftar tujuan (pengaturan ERP, urutan server) + kontrol dua orang.</li>
 *   <li>{@link Draft} — isian layar: PT/gudang/tujuan/catatan/penerima, EPC terkumpul dari beberapa kali pindai, hasil
 *       pratinjau terakhir, roll yang dihapus staf, roll yang berubah sejak pratinjau (409 {@code ROLL_BERUBAH}),
 *       kelompok per artikel + total per satuan, validasi, badan kiriman, sidik badan (kunci idempotensi).</li>
 *   <li>{@link Result} / {@link #classify} — jawaban Keluarkan (diposting / DRAF dua orang) dan tindakan per galat.</li>
 * </ul>
 * Kunci idempotensi memakai {@link ReprintKeys} dengan sidik badan sebagai kunci peta: kunci dipertahankan selama
 * percobaan terakhir badan YANG SAMA berakhir sementara; badan berubah / hasil final → kunci baru. Logika murni (teruji
 * host, {@code tests/ManualIssueTest}).
 */
public final class ManualIssue {
    private ManualIssue() {}

    /** Baris {@code rfid.range} layar ini (ERP tanpa baris sendiri → baris {@code default}); preset selalu Dekat. */
    public static final String RANGE_KIND = "manual_issue";
    public static final int MAX_ROLLS = 500, MAX_EPCS = 2000;

    /** Ubin Beranda: {@code features.manual_issue} dari {@code /me} (saat login) ATAU {@code /tasks/summary} (disegarkan). */
    public static boolean featureOn(JSONObject me, JSONObject summary) {
        return flag(me) || flag(summary);
    }

    private static boolean flag(JSONObject o) {
        JSONObject f = o == null ? null : o.optJSONObject("features");
        return f != null && f.optBoolean("manual_issue", false);
    }

    // ── opsi ────────────────────────────────────────────────────────────────
    public static final class Tujuan {
        public final String kode, label, statusAkhir;
        public final boolean keteranganWajib;

        Tujuan(JSONObject o) {
            kode = Json.str(o, "kode");
            String l = Json.str(o, "label");
            label = l.isEmpty() ? kode : l;
            statusAkhir = Json.str(o, "status_akhir");
            keteranganWajib = o.optBoolean("keterangan_wajib", false);
        }
    }

    public static final class Warehouse {
        public final String id, code, name;

        Warehouse(JSONObject o) { id = Json.str(o, "id"); code = Json.str(o, "code"); name = Json.str(o, "name"); }

        /** "Gudang Soreang (SRG-01)" / nama saja / kode saja. */
        public String label() {
            if (name.isEmpty()) return code.isEmpty() ? id : code;
            return code.isEmpty() ? name : name + " (" + code + ")";
        }

        public String shortName() { return name.isEmpty() ? (code.isEmpty() ? id : code) : name; }
    }

    public static final class Entity {
        public final String id, name, tujuanError;
        /** Kontrol dua orang "2" di PT ini → Keluarkan hanya menyimpan DRAF; posting oleh orang lain di ERP. */
        public final boolean duaOrang;
        public final List<String> warehouseIds;
        public final List<Tujuan> tujuan;

        Entity(JSONObject o) {
            id = Json.str(o, "id");
            String n = Json.str(o, "name");
            name = n.isEmpty() ? id : n;
            duaOrang = o.optBoolean("dua_orang", false);
            tujuanError = Json.str(o, "tujuan_error");
            List<String> w = new ArrayList<>();
            JSONArray wa = o.optJSONArray("warehouse_ids");
            for (int i = 0; wa != null && i < wa.length(); i++) if (!wa.optString(i, "").isEmpty()) w.add(wa.optString(i));
            warehouseIds = Collections.unmodifiableList(w);
            List<Tujuan> t = new ArrayList<>();
            JSONArray ta = o.optJSONArray("tujuan");
            for (int i = 0; ta != null && i < ta.length(); i++) {
                JSONObject x = ta.optJSONObject(i);
                if (x != null && !Json.str(x, "kode").isEmpty()) t.add(new Tujuan(x));
            }
            tujuan = Collections.unmodifiableList(t);
        }

        public Tujuan tujuan(String kode) {
            for (Tujuan t : tujuan) if (t.kode.equals(kode)) return t;
            return null;
        }
    }

    public static final class Options {
        public final List<Entity> entities;
        public final List<Warehouse> warehouses;
        public final int maxRolls, maxEpcs;

        private Options(JSONObject o) {
            List<Entity> es = new ArrayList<>();
            JSONArray ea = o.optJSONArray("entities");
            for (int i = 0; ea != null && i < ea.length(); i++) {
                JSONObject x = ea.optJSONObject(i);
                if (x != null && !Json.str(x, "id").isEmpty()) es.add(new Entity(x));
            }
            entities = Collections.unmodifiableList(es);
            List<Warehouse> ws = new ArrayList<>();
            JSONArray wa = o.optJSONArray("warehouses");
            for (int i = 0; wa != null && i < wa.length(); i++) {
                JSONObject x = wa.optJSONObject(i);
                if (x != null && !Json.str(x, "id").isEmpty()) ws.add(new Warehouse(x));
            }
            warehouses = Collections.unmodifiableList(ws);
            maxRolls = Profile.clamp(o.optInt("max_rolls", MAX_ROLLS), 1, MAX_ROLLS);
            maxEpcs = Profile.clamp(o.optInt("max_epcs", MAX_EPCS), 1, MAX_EPCS);
        }

        public static Options parse(JSONObject o) { return new Options(o == null ? new JSONObject() : o); }

        public Entity entity(String id) {
            for (Entity e : entities) if (e.id.equals(id)) return e;
            return null;
        }

        public Warehouse warehouse(String id) {
            for (Warehouse w : warehouses) if (w.id.equals(id)) return w;
            return null;
        }

        /** Gudang yang boleh dipakai PT ini (urutan daftar {@code warehouses} server). */
        public List<Warehouse> warehousesFor(Entity e) {
            List<Warehouse> out = new ArrayList<>();
            if (e == null) return out;
            for (Warehouse w : warehouses) if (e.warehouseIds.contains(w.id)) out.add(w);
            return out;
        }

        /** Layar tidak bisa dipakai sama sekali: "" bila ada PT. */
        public String blockText() {
            return entities.isEmpty() ? "Mode adaptasi belum aktif untuk PT Anda — Barang Keluar dari C5 belum bisa dipakai. "
                    + "Minta admin mengaktifkan mode adaptasi di ERP." : "";
        }
    }

    // ── pratinjau ───────────────────────────────────────────────────────────
    /** Satu roll diterima / ditolak (ditolak di luar cakupan operator: tanpa rincian, hanya EPC + alasan). */
    public static final class Roll {
        public final String epc, rollId, rollNo, productId, productName, sku, lot, unit, statusLabel, binCode, code, reason;
        public final Double qty;

        Roll(JSONObject o) {
            epc = Json.str(o, "epc"); rollId = Json.str(o, "roll_id"); rollNo = Json.str(o, "roll_no");
            productId = Json.str(o, "product_id"); productName = Json.str(o, "product_name"); sku = Json.str(o, "sku");
            lot = Json.str(o, "lot"); unit = Json.str(o, "unit"); statusLabel = Json.str(o, "status_label");
            binCode = Json.str(o, "bin_code"); code = Json.str(o, "code"); reason = Json.str(o, "reason");
            qty = RollInfo.number(o, "qty");
        }

        private Roll(Roll r, String code, String reason) {
            epc = r.epc; rollId = r.rollId; rollNo = r.rollNo; productId = r.productId; productName = r.productName; sku = r.sku;
            lot = r.lot; unit = r.unit; statusLabel = r.statusLabel; binCode = r.binCode; qty = r.qty;
            this.code = code; this.reason = reason;
        }

        /** Nomor roll, atau "Tag …ABCD1234" (8 huruf terakhir EPC) bila rincian tidak dibuka server. */
        public String title() {
            if (!rollNo.isEmpty()) return rollNo;
            String t = tail8(epc);
            return t.isEmpty() ? "Roll" : "Tag …" + t;
        }

        /** "52,5 yd" atau "" bila tanpa qty. */
        public String qtyText() {
            if (qty == null) return "";
            String u = RollInfo.unitShort(unit);
            return RollInfo.num(qty) + (u.isEmpty() ? "" : " " + u);
        }

        /** "LOT 7 · Rak A-01" (bagian kosong dilewati). */
        public String detailText() {
            StringBuilder b = new StringBuilder();
            if (!lot.isEmpty()) b.append("Lot ").append(lot);
            if (!binCode.isEmpty()) b.append(b.length() > 0 ? " · " : "").append("Rak ").append(binCode);
            return b.toString();
        }

        String groupKey() { return !productId.isEmpty() ? "id:" + productId : "nm:" + productName; }
    }

    public static String tail8(String epc) {
        String s = epc == null ? "" : epc.trim();
        return s.length() <= 8 ? s : s.substring(s.length() - 8);
    }

    public static final class Total {
        public final String unit;
        public final double qty;
        Total(String unit, double qty) { this.unit = unit; this.qty = qty; }
    }

    /** Kelompok per artikel/varian (produk), urut nama. */
    public static final class Group {
        public final String productId, productName, sku;
        public final List<Roll> rolls;
        public final List<Total> totals;

        Group(List<Roll> rolls) {
            Roll f = rolls.get(0);
            productId = f.productId; productName = f.productName; sku = f.sku;
            this.rolls = Collections.unmodifiableList(rolls);
            totals = sum(rolls);
        }

        public String title() { return productName.isEmpty() ? (sku.isEmpty() ? "Tanpa nama artikel" : sku) : productName; }
        public String totalsText() { return ManualIssue.totalsText(totals); }
        /** "12 roll · 540,5 yd". */
        public String summary() { String t = totalsText(); return rolls.size() + " roll" + (t.isEmpty() ? "" : " · " + t); }
    }

    public static final class Preview {
        public final String entityId, warehouseId;
        public final List<Roll> accepted, rejected;
        public final boolean duaOrang;
        public final int maxRolls;

        private Preview(JSONObject o) {
            entityId = Json.str(o, "entity_id"); warehouseId = Json.str(o, "warehouse_id");
            accepted = rolls(o.optJSONArray("accepted"), true);
            rejected = rolls(o.optJSONArray("rejected"), false);
            duaOrang = o.optBoolean("dua_orang", false);
            maxRolls = Profile.clamp(o.optInt("max_rolls", MAX_ROLLS), 1, MAX_ROLLS);
        }

        public static Preview parse(JSONObject o) { return new Preview(o == null ? new JSONObject() : o); }

        private static List<Roll> rolls(JSONArray a, boolean needId) {
            List<Roll> out = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            for (int i = 0; a != null && i < a.length(); i++) {
                JSONObject x = a.optJSONObject(i);
                if (x == null) continue;
                Roll r = new Roll(x);
                if (needId && (r.rollId.isEmpty() || !seen.add(r.rollId))) continue;   // diterima = pasti ber-roll, tanpa ganda
                out.add(r);
            }
            return Collections.unmodifiableList(out);
        }
    }

    // ── angka ───────────────────────────────────────────────────────────────
    /** Jumlah per satuan (urutan kemunculan satuan). */
    static List<Total> sum(Collection<Roll> rolls) {
        Map<String, Double> m = new LinkedHashMap<>();
        for (Roll r : rolls) {
            if (r.qty == null) continue;
            String u = RollInfo.unitShort(r.unit);
            m.put(u, (m.containsKey(u) ? m.get(u) : 0.0) + r.qty);
        }
        List<Total> out = new ArrayList<>();
        for (Map.Entry<String, Double> e : m.entrySet()) out.add(new Total(e.getKey(), e.getValue()));
        return out;
    }

    /** "540,5 yd + 20 m"; "" bila tanpa qty. */
    public static String totalsText(List<Total> totals) {
        StringBuilder b = new StringBuilder();
        for (Total t : totals) {
            if (b.length() > 0) b.append(" + ");
            b.append(RollInfo.num(t.qty)).append(t.unit.isEmpty() ? "" : " " + t.unit);
        }
        return b.toString();
    }

    /** {@code totals} jawaban server ({@code [{"unit","qty"}]}). */
    static List<Total> totals(JSONArray a) {
        List<Total> out = new ArrayList<>();
        for (int i = 0; a != null && i < a.length(); i++) {
            JSONObject x = a.optJSONObject(i);
            Double q = x == null ? null : RollInfo.number(x, "qty");
            if (q != null) out.add(new Total(RollInfo.unitShort(Json.str(x, "unit")), q));
        }
        return out;
    }

    // ── isian layar ─────────────────────────────────────────────────────────
    public static final class Draft {
        public String entityId = "", warehouseId = "", tujuanKode = "", note = "", recipient = "";
        private final Set<String> epcs = new LinkedHashSet<>();
        private int ignored;
        private final Set<String> ignoredSeen = new HashSet<>();
        private Preview preview;
        private final Set<String> checked = new HashSet<>();
        private final Set<String> removed = new LinkedHashSet<>();
        private final Map<String, Roll> changed = new LinkedHashMap<>();

        // ── PT/gudang/tujuan
        /** Ganti PT: gudang/tujuan yang tidak berlaku lagi dikosongkan; pindaian lama dibuang (cakupan berubah). */
        public void chooseEntity(Options o, String id) {
            if (id == null || id.equals(entityId)) return;
            entityId = id;
            Entity e = o.entity(id);
            if (e == null || !e.warehouseIds.contains(warehouseId)) warehouseId = "";
            if (e == null || e.tujuan(tujuanKode) == null) tujuanKode = "";
            autoPick(o);
            clearScan();
        }

        public void chooseWarehouse(String id) {
            if (id == null || id.equals(warehouseId)) return;
            warehouseId = id;
            clearScan();
        }

        /** Satu-satunya PT / gudang otomatis terpilih. */
        public void autoPick(Options o) {
            if (entityId.isEmpty() && o.entities.size() == 1) entityId = o.entities.get(0).id;
            Entity e = o.entity(entityId);
            List<Warehouse> ws = o.warehousesFor(e);
            if (warehouseId.isEmpty() && ws.size() == 1) warehouseId = ws.get(0).id;
        }

        public Tujuan tujuan(Options o) {
            Entity e = o.entity(entityId);
            return e == null ? null : e.tujuan(tujuanKode);
        }

        /** "" bila PT, gudang & tujuan lengkap (keterangan wajib diperiksa saat Keluarkan juga). */
        public String setupError(Options o) {
            String b = o.blockText();
            if (!b.isEmpty()) return b;
            Entity e = o.entity(entityId);
            if (e == null) return "Pilih PT dulu.";
            if (!e.tujuanError.isEmpty()) return "Daftar tujuan PT ini tidak terbaca: " + e.tujuanError;
            if (o.warehousesFor(e).isEmpty()) return "PT " + e.name + " tidak punya gudang yang bisa dipakai dari alat ini dan lokasi kerja Anda.";
            if (o.warehouse(warehouseId) == null || !e.warehouseIds.contains(warehouseId)) return "Pilih gudang dulu.";
            if (e.tujuan.isEmpty()) return "PT " + e.name + " belum punya daftar tujuan barang keluar — minta admin mengisi pengaturannya di ERP.";
            Tujuan t = e.tujuan(tujuanKode);
            if (t == null) return "Pilih tujuan barang keluar dulu.";
            if (t.keteranganWajib && note.trim().isEmpty()) return "Tujuan \"" + t.label + "\" wajib diberi keterangan — isi Keterangan.";
            return "";
        }

        // ── pindai
        /**
         * Tambah bacaan (EPC mentah). Hanya EPC KNHOST (24 hex) yang diperiksa ke ERP; bacaan lain dihitung sebagai diabaikan.
         * @return jumlah EPC KNHOST baru.
         */
        public int addReads(Collection<String> raw, int maxEpcs) {
            int fresh = 0;
            for (String s : raw) {
                if (s == null || s.trim().isEmpty()) continue;
                String c = Epc.canonical(s);
                if (c == null) { if (ignoredSeen.add(s.trim().toUpperCase(Locale.ROOT))) ignored++; continue; }
                if (epcs.contains(c) || epcs.size() >= maxEpcs) continue;
                epcs.add(c);
                fresh++;
            }
            return fresh;
        }

        public int epcCount() { return epcs.size(); }
        public int ignored() { return ignored; }
        public List<String> epcs() { return new ArrayList<>(epcs); }

        /** Ada EPC yang belum diperiksa ERP (pratinjau terakhir tidak mencakupnya / gagal). */
        public boolean needsCheck() { return !checked.containsAll(epcs); }

        public boolean checked() { return preview != null; }

        /** Hasil pratinjau untuk {@code sent} (SEMUA EPC saat itu). Roll yang dihapus staf tetap dihapus. */
        public void applyPreview(Preview p, Collection<String> sent) {
            preview = p;
            checked.clear();
            checked.addAll(sent);
            changed.clear();
        }

        /** Mulai dari awal (sesudah keluar berhasil / ganti PT atau gudang). PT, gudang, tujuan tetap. */
        public void clearScan() {
            epcs.clear(); ignored = 0; ignoredSeen.clear(); preview = null; checked.clear(); removed.clear(); changed.clear();
        }

        /** Sesudah berhasil: catatan & penerima dikosongkan juga (dokumen berikutnya). */
        public void reset() { clearScan(); note = ""; recipient = ""; }

        // ── daftar
        /** Roll yang akan keluar: diterima − dihapus staf − berubah sejak pratinjau. */
        public List<Roll> kept() {
            List<Roll> out = new ArrayList<>();
            if (preview == null) return out;
            for (Roll r : preview.accepted) if (!removed.contains(r.rollId) && !changed.containsKey(r.rollId)) out.add(r);
            return out;
        }

        public List<Roll> removedRolls() {
            List<Roll> out = new ArrayList<>();
            if (preview == null) return out;
            for (Roll r : preview.accepted) if (removed.contains(r.rollId) && !changed.containsKey(r.rollId)) out.add(r);
            return out;
        }

        /** Tidak ikut keluar: ditolak pratinjau + roll yang berubah sejak pratinjau (alasan dari ERP). */
        public List<Roll> rejected() {
            List<Roll> out = new ArrayList<>(changed.values());
            if (preview != null) out.addAll(preview.rejected);
            return out;
        }

        public void remove(String rollId) { if (rollId != null && !rollId.isEmpty()) removed.add(rollId); }
        public void restore(String rollId) { removed.remove(rollId); }

        public int count() { return kept().size(); }

        public List<String> rollIds() {
            List<String> out = new ArrayList<>();
            for (Roll r : kept()) out.add(r.rollId);
            return out;
        }

        public List<Total> totals() { return sum(kept()); }
        public String totalsText() { return ManualIssue.totalsText(totals()); }

        /** Per artikel/varian, urut nama (tanpa beda huruf besar), roll di dalamnya urut server (nama lalu nomor roll). */
        public List<Group> groups() {
            Map<String, List<Roll>> m = new LinkedHashMap<>();
            for (Roll r : kept()) {
                List<Roll> l = m.get(r.groupKey());
                if (l == null) { l = new ArrayList<>(); m.put(r.groupKey(), l); }
                l.add(r);
            }
            List<Group> out = new ArrayList<>();
            for (List<Roll> l : m.values()) out.add(new Group(l));
            Collections.sort(out, (a, b) -> {
                int c = a.title().toLowerCase(Locale.ROOT).compareTo(b.title().toLowerCase(Locale.ROOT));
                return c != 0 ? c : a.sku.compareTo(b.sku);
            });
            return out;
        }

        /**
         * 409 {@code ROLL_BERUBAH} ({@code detail.rolls = [{roll_id, roll_no, code, reason}]}): roll itu pindah ke "Tidak ikut"
         * dengan alasan ERP (rincian roll dari pratinjau). @return jumlah roll yang ditandai.
         */
        public int markChanged(JSONArray rolls) {
            int n = 0;
            Map<String, Roll> byId = new HashMap<>();
            if (preview != null) for (Roll r : preview.accepted) byId.put(r.rollId, r);
            for (int i = 0; rolls != null && i < rolls.length(); i++) {
                JSONObject x = rolls.optJSONObject(i);
                String id = Json.str(x, "roll_id");
                if (id.isEmpty() || changed.containsKey(id)) continue;
                Roll base = byId.get(id);
                String reason = Json.str(x, "reason");
                if (reason.isEmpty()) reason = "Roll berubah sejak diperiksa.";
                if (base == null) {
                    JSONObject o = Json.obj("roll_id", id, "roll_no", Json.str(x, "roll_no"), "code", Json.str(x, "code"), "reason", reason);
                    changed.put(id, new Roll(o));
                } else changed.put(id, new Roll(base, Json.str(x, "code"), reason));
                n++;
            }
            return n;
        }

        // ── Keluarkan
        /** "" bila boleh Keluarkan. */
        public String submitError(Options o) {
            String s = setupError(o);
            if (!s.isEmpty()) return s;
            if (epcs.isEmpty()) return "Belum ada roll terpindai — tahan picu di dekat tumpukan roll yang keluar.";
            if (needsCheck()) return "Ada tag yang belum diperiksa ERP — tekan Periksa ulang.";
            int n = count();
            if (n == 0) return "Belum ada roll yang bisa dikeluarkan.";
            int max = Math.min(o.maxRolls, preview == null ? MAX_ROLLS : preview.maxRolls);
            if (n > max) return "Paling banyak " + max + " roll per dokumen — hapus sebagian dari daftar (keluarkan sisanya di dokumen berikutnya).";
            return "";
        }

        /** Badan tanpa {@code client_request_id} — dasar sidik idempotensi. */
        public JSONObject payload(String opSessionId, String userId) {
            return Json.obj("operator_session_id", opSessionId == null ? "" : opSessionId, "user_id", userId == null ? "" : userId,
                    "entity_id", entityId, "warehouse_id", warehouseId, "tujuan", tujuanKode,
                    "note", note.trim(), "recipient_name", recipient.trim(), "roll_ids", new JSONArray(rollIds()));
        }

        /** Sidik badan: sama persis = kiriman ulang yang sama (kunci dipakai lagi bila percobaan terakhir sementara). */
        public String fingerprint(String opSessionId, String userId) { return Json.canonical(payload(opSessionId, userId)); }

        /** Badan kiriman lengkap (kunci juga di badan, sama dengan header {@code Idempotency-Key}). */
        public JSONObject body(String key, String opSessionId, String userId) {
            JSONObject b = payload(opSessionId, userId);
            Json.put(b, "client_request_id", key);
            return b;
        }

        /** Isi dialog konfirmasi Keluarkan. */
        public String confirmText(Options o) {
            Entity e = o.entity(entityId);
            Warehouse w = o.warehouse(warehouseId);
            Tujuan t = tujuan(o);
            StringBuilder b = new StringBuilder();
            b.append(count()).append(" roll keluar UTUH");
            if (w != null) b.append(" dari ").append(w.shortName());
            if (e != null) b.append(" (").append(e.name).append(")");
            b.append(".\n\nTotal: ").append(totalsText().isEmpty() ? "–" : totalsText());
            if (t != null) b.append("\nTujuan: ").append(t.label);
            if (!recipient.trim().isEmpty()) b.append("\nPenerima: ").append(recipient.trim());
            if (!note.trim().isEmpty()) b.append("\nKeterangan: ").append(note.trim());
            b.append("\n\n");
            if (e != null && e.duaOrang)
                b.append("Kontrol dua orang aktif di PT ini: dokumen disimpan sebagai DRAF, lalu orang lain yang memposting di ERP. Stok belum berkurang sampai diposting.");
            else b.append("Dokumen langsung diposting — stok berkurang.");
            return b.toString();
        }
    }

    // ── hasil Keluarkan ─────────────────────────────────────────────────────
    public static final class Result {
        public final boolean posted, needsSecondPerson, replay;
        public final String message, id, number, status, statusLabel, tujuanLabel, warehouseName, date;
        public final int totalRolls;
        public final List<Total> totals;

        private Result(JSONObject o) {
            JSONObject i = o.optJSONObject("issue");
            if (i == null) i = new JSONObject();
            status = Json.str(i, "status");
            posted = o.has("posted") ? o.optBoolean("posted") : "posted".equals(status);
            needsSecondPerson = o.optBoolean("needs_second_person", !posted);
            replay = o.optBoolean("replay", false);
            message = Json.str(o, "message");
            id = Json.str(i, "id"); number = Json.str(i, "number"); statusLabel = Json.str(i, "status_label");
            tujuanLabel = Json.str(i, "tujuan_label"); warehouseName = Json.str(i, "warehouse_name"); date = Json.str(i, "date");
            totalRolls = o.optInt("total_rolls", i.optInt("line_count", 0));
            totals = Collections.unmodifiableList(ManualIssue.totals(o.optJSONArray("totals")));
        }

        /** @throws IllegalArgumentException bila jawaban tanpa nomor dokumen. */
        public static Result parse(JSONObject o) {
            Result r = new Result(o == null ? new JSONObject() : o);
            if (r.number.isEmpty()) throw new IllegalArgumentException("Jawaban ERP tanpa nomor dokumen.");
            return r;
        }

        public String headline() { return posted ? "Barang keluar tercatat" : "Tersimpan sebagai draf"; }

        /** Pil status: diposting, atau draf yang harus diposting orang lain. */
        public String statusText() {
            return posted ? (statusLabel.isEmpty() ? "Sudah diposting" : statusLabel) + " — stok sudah berkurang"
                    : "Draf — harus diposting orang lain di ERP";
        }

        public String totalsText() { return ManualIssue.totalsText(totals); }

        /** Kalimat ERP apa adanya; cadangan bila kosong. */
        public String messageText() {
            if (!message.isEmpty()) return message;
            return posted ? number + " sudah diposting — " + totalRolls + " roll keluar. Stok sudah berkurang."
                    : number + " disimpan sebagai DRAF — posting harus dilakukan orang lain di ERP (Operasi Gudang › Stok, Transfer & Opname › Barang Keluar Manual). Stok belum berkurang.";
        }
    }

    // ── galat Keluarkan ─────────────────────────────────────────────────────
    public enum Outcome {
        /** Gangguan sementara: kirim ulang dengan kunci & badan SAMA (tidak dobel). */
        RETRY,
        /** 409 ROLL_BERUBAH: roll yang berubah ditandai "Tidak ikut"; staf meninjau lalu Keluarkan lagi (badan baru). */
        ROLLS_CHANGED,
        /** Draf dibatalkan otomatis / roll tidak bisa dipastikan: periksa ulang (pratinjau) lalu Keluarkan lagi. */
        RECHECK,
        /** Isian PT/gudang/tujuan/keterangan ditolak: kembali ke langkah isian. */
        FIX_INPUT,
        /** Penolakan final lain (izin, cakupan, periode buku, mode adaptasi, dokumen tertahan): tampilkan pesan. */
        FINAL
    }

    public static Outcome classify(int status, String code, Boolean retryable, JSONObject detail) {
        if (ErrorPolicy.classify(status, code, retryable) == ErrorPolicy.Action.RETRY) return Outcome.RETRY;
        String c = code == null ? "" : code;
        if ("ROLL_BERUBAH".equals(c) && detail != null && detail.optJSONArray("rolls") != null && detail.optJSONArray("rolls").length() > 0)
            return Outcome.ROLLS_CHANGED;
        if ("ROLL_BERUBAH".equals(c)) return Outcome.RECHECK;
        // Posting ditolak sesudah draf dibuat: draf dibatalkan otomatis → periksa ulang; tertahan "posting" → selesaikan di ERP.
        if (detail != null && detail.has("cancelled")) return detail.optBoolean("cancelled", false) ? Outcome.RECHECK : Outcome.FINAL;
        switch (c) {
            case "KETERANGAN_WAJIB": case "TUJUAN_TIDAK_DIKENAL": case "PT_WAJIB": case "GUDANG_WAJIB": return Outcome.FIX_INPUT;
            case "ROLL_TIDAK_TERSEDIA": case "ROLL_AREA_BEKU": case "TANPA_ROLL": return Outcome.RECHECK;
            default: return Outcome.FINAL;
        }
    }

    /** Pesan galat Keluarkan untuk staf (kalimat ERP apa adanya; teks transport mentah diganti). */
    public static String submitErrorText(int status, String code, String message, Outcome o) {
        if ("IDEMPOTENCY_CONFLICT".equals(code))
            return "Kiriman ini bentrok dengan kiriman sebelumnya — periksa di ERP (Operasi Gudang › Stok, Transfer & Opname › Barang Keluar Manual) apakah dokumennya sudah ada, lalu ulangi dari awal.";
        String m = ErrorPolicy.staffText(status, code, message);
        if (o == Outcome.RETRY) return "Belum pasti terkirim: " + m + " Tekan Keluarkan lagi — tidak akan tercatat dua kali.";
        return m;
    }
}
