package id.kainnusantara.handheld.core;

import com.sun.net.httpserver.HttpServer;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Tes host Barang Keluar dari C5 (C5-BKL, APK 0.5.2-lab; kontrak {@code /api/handheld/manual-issues}): penanda ubin,
 * opsi (PT/gudang/tujuan/dua orang), isian & validasi, kumpulan EPC dari beberapa pindai, pratinjau (kelompok per artikel,
 * total per satuan, hapus/kembalikan roll, ditolak terpisah), badan kiriman + kunci idempotensi, 409 ROLL_BERUBAH,
 * tindakan per galat, hasil (diposting / DRAF dua orang), dan transport HTTP nyata tiga endpoint.
 */
public final class ManualIssueTest {
    static int passed;

    static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError("GAGAL: " + label);
        passed++;
        System.out.println("PASS " + label);
    }

    static final String E1 = "E28011700000000000000001", E2 = "E28011700000000000000002", E3 = "E28011700000000000000003",
            E4 = "E28011700000000000000004", E5 = "E280117000000000000000A5", E6 = "E280117000000000000000B6";

    static final String OPTIONS = "{\"entities\":["
            + "{\"id\":\"ent_kanda\",\"name\":\"KANDA\",\"dua_orang\":false,\"warehouse_ids\":[\"wh_1\",\"wh_2\"],\"tujuan\":["
            + "{\"kode\":\"dijual_luar\",\"label\":\"Dijual di luar sistem\",\"status_akhir\":\"delivered\",\"keterangan_wajib\":false},"
            + "{\"kode\":\"sampel\",\"label\":\"Sampel ke pelanggan\",\"status_akhir\":\"delivered\",\"keterangan_wajib\":false},"
            + "{\"kode\":\"lainnya\",\"label\":\"Lainnya\",\"status_akhir\":\"delivered\",\"keterangan_wajib\":true}],\"tujuan_error\":\"\"},"
            + "{\"id\":\"ent_ksc\",\"name\":\"KSC\",\"dua_orang\":true,\"warehouse_ids\":[\"wh_2\"],\"tujuan\":["
            + "{\"kode\":\"internal\",\"label\":\"Pemakaian internal\",\"status_akhir\":\"consumed\",\"keterangan_wajib\":false}],\"tujuan_error\":\"\"},"
            + "{\"id\":\"ent_rusak\",\"name\":\"PT Rusak\",\"dua_orang\":false,\"warehouse_ids\":[\"wh_1\"],\"tujuan\":[],"
            + "\"tujuan_error\":\"Pengaturan tujuan tidak valid.\"}],"
            + "\"warehouses\":[{\"id\":\"wh_1\",\"code\":\"SRG-01\",\"name\":\"Gudang Soreang\"},{\"id\":\"wh_2\",\"code\":\"JKT-01\",\"name\":\"Gudang Jakarta\"}],"
            + "\"max_rolls\":500,\"max_epcs\":2000,\"whole_rolls_only\":true}";

    static final String PREVIEW = "{\"entity_id\":\"ent_kanda\",\"warehouse_id\":\"wh_1\",\"accepted\":["
            + "{\"epc\":\"" + E1 + "\",\"roll_id\":\"roll_1\",\"roll_no\":\"RL-0001\",\"product_id\":\"prod_1\",\"product_name\":\"Katun Jepang Putih\","
            + "\"sku\":\"KTJ-01\",\"lot\":\"LOT 7\",\"qty\":52.5,\"unit\":\"yard\",\"status\":\"available\",\"status_label\":\"Tersedia\",\"bin_code\":\"A-01\"},"
            + "{\"epc\":\"" + E2 + "\",\"roll_id\":\"roll_2\",\"roll_no\":\"RL-0002\",\"product_id\":\"prod_1\",\"product_name\":\"Katun Jepang Putih\","
            + "\"sku\":\"KTJ-01\",\"lot\":\"LOT 7\",\"qty\":48,\"unit\":\"yard\",\"status\":\"available\",\"status_label\":\"Tersedia\",\"bin_code\":\"A-01\"},"
            + "{\"epc\":\"" + E3 + "\",\"roll_id\":\"roll_3\",\"roll_no\":\"RL-0003\",\"product_id\":\"prod_2\",\"product_name\":\"batik Mega\","
            + "\"sku\":\"BTK-02\",\"lot\":\"\",\"qty\":20,\"unit\":\"meter\",\"status\":\"available\",\"status_label\":\"Tersedia\",\"bin_code\":\"\"},"
            + "{\"epc\":\"" + E3 + "\",\"roll_id\":\"roll_3\",\"roll_no\":\"RL-0003\",\"product_id\":\"prod_2\",\"product_name\":\"batik Mega\",\"qty\":20,\"unit\":\"meter\"}],"
            + "\"rejected\":["
            + "{\"epc\":\"" + E4 + "\",\"code\":\"TAG_TIDAK_DIKENAL\",\"reason\":\"Tag tidak dikenal ERP — pasang tag dulu.\"},"
            + "{\"epc\":\"" + E5 + "\",\"roll_id\":\"roll_9\",\"roll_no\":\"RL-0009\",\"product_name\":\"Katun\",\"qty\":30,\"unit\":\"yard\","
            + "\"status\":\"reserved\",\"status_label\":\"Dipesan\",\"code\":\"ROLL_TIDAK_TERSEDIA\",\"reason\":\"Roll dicadangkan pesanan SO-2612-0003 — lepas dulu dari dokumen itu.\"},"
            + "{\"epc\":\"" + E6 + "\",\"roll_id\":\"\",\"roll_no\":\"\",\"code\":\"ROLL_PT_LAIN\",\"reason\":\"Roll milik PT lain.\"}],"
            + "\"groups\":[],\"total_rolls\":3,\"totals\":[{\"unit\":\"yard\",\"qty\":100.5},{\"unit\":\"meter\",\"qty\":20}],"
            + "\"dua_orang\":false,\"max_rolls\":500}";

    public static void main(String[] a) throws Exception {
        feature(); options(); setup(); reads(); preview(); removal(); submitRules(); body(); keys(); changed(); classify(); result(); http();
        System.out.println("ManualIssueTest: " + passed + " PASS");
    }

    static ManualIssue.Options opts() { return ManualIssue.Options.parse(Json.parse(OPTIONS)); }

    /** Draf siap tinjau: KANDA · Soreang · dijual_luar, pratinjau contoh sudah diterapkan. */
    static ManualIssue.Draft ready() {
        ManualIssue.Options o = opts();
        ManualIssue.Draft d = new ManualIssue.Draft();
        d.chooseEntity(o, "ent_kanda");
        d.chooseWarehouse("wh_1");
        d.tujuanKode = "dijual_luar";
        d.addReads(Arrays.asList(E1, E2, E3, E4, E5, E6), 2000);
        d.applyPreview(ManualIssue.Preview.parse(Json.parse(PREVIEW)), d.epcs());
        return d;
    }

    static void feature() {
        JSONObject on = Json.parse("{\"features\":{\"manual_issue\":true}}"), off = Json.parse("{\"features\":{\"manual_issue\":false}}");
        check(ManualIssue.featureOn(on, new JSONObject()) && ManualIssue.featureOn(new JSONObject(), on), "ubin: features.manual_issue true di /me ATAU ringkasan → tampil");
        check(!ManualIssue.featureOn(off, off) && !ManualIssue.featureOn(new JSONObject(), null) && !ManualIssue.featureOn(null, null),
                "ubin: false / kunci features tidak ada (ERP lama) → disembunyikan");
    }

    static void options() {
        ManualIssue.Options o = opts();
        check(o.entities.size() == 3 && o.warehouses.size() == 2 && o.maxRolls == 500 && o.maxEpcs == 2000, "opsi: PT, gudang, batas dari server");
        ManualIssue.Entity k = o.entity("ent_kanda");
        check(k.tujuan.size() == 3 && "dijual_luar".equals(k.tujuan.get(0).kode) && "Lainnya".equals(k.tujuan.get(2).label)
                && k.tujuan.get(2).keteranganWajib && !k.tujuan.get(0).keteranganWajib, "opsi: tujuan urutan pengaturan ERP + keterangan_wajib");
        check(o.entity("ent_ksc").duaOrang && !k.duaOrang, "opsi: kontrol dua orang per PT");
        List<ManualIssue.Warehouse> ws = o.warehousesFor(o.entity("ent_ksc"));
        check(ws.size() == 1 && "wh_2".equals(ws.get(0).id) && o.warehousesFor(k).size() == 2, "opsi: gudang disaring warehouse_ids PT");
        check("Gudang Soreang (SRG-01)".equals(o.warehouse("wh_1").label()) && "Gudang Soreang".equals(o.warehouse("wh_1").shortName()), "opsi: label gudang");
        check(o.blockText().isEmpty(), "opsi: ada PT → layar bisa dipakai");
        ManualIssue.Options none = ManualIssue.Options.parse(Json.parse("{\"entities\":[],\"warehouses\":[]}"));
        check(none.blockText().startsWith("Mode adaptasi belum aktif untuk PT Anda"), "opsi: entities kosong → \"Mode adaptasi belum aktif untuk PT Anda\"");
        ManualIssue.Options odd = ManualIssue.Options.parse(Json.parse("{\"entities\":[{\"id\":\"e\"}],\"max_rolls\":9999,\"max_epcs\":0}"));
        check(odd.maxRolls == 500 && odd.maxEpcs == 1 && "e".equals(odd.entities.get(0).name), "opsi: batas dibatasi rentang aman; nama kosong → id");
    }

    static void setup() {
        ManualIssue.Options o = opts();
        ManualIssue.Draft d = new ManualIssue.Draft();
        check("Pilih PT dulu.".equals(d.setupError(o)), "isian: tanpa PT → \"Pilih PT dulu.\"");
        d.chooseEntity(o, "ent_ksc");
        check("wh_2".equals(d.warehouseId), "isian: PT dengan satu gudang → gudang otomatis terpilih");
        check(d.setupError(o).startsWith("Pilih tujuan"), "isian: tanpa tujuan → minta pilih tujuan");
        d.tujuanKode = "internal";
        check(d.setupError(o).isEmpty(), "isian: PT + gudang + tujuan lengkap → boleh lanjut");
        d.chooseEntity(o, "ent_kanda");
        check("wh_2".equals(d.warehouseId) && d.tujuanKode.isEmpty(), "isian: ganti PT → gudang yang masih berlaku tetap, tujuan yang tidak berlaku dikosongkan");
        ManualIssue.Draft two = new ManualIssue.Draft();
        two.chooseEntity(o, "ent_kanda");
        check(two.warehouseId.isEmpty() && "Pilih gudang dulu.".equals(two.setupError(o)), "isian: PT dua gudang → harus pilih gudang");
        d.chooseWarehouse("wh_1");
        d.tujuanKode = "lainnya";
        check(d.setupError(o).contains("wajib diberi keterangan"), "isian: tujuan keterangan_wajib + keterangan kosong → ditolak");
        d.note = "   ";
        check(d.setupError(o).contains("wajib diberi keterangan"), "isian: keterangan spasi saja tetap dianggap kosong");
        d.note = "Kain untuk pameran";
        check(d.setupError(o).isEmpty(), "isian: keterangan terisi → boleh lanjut");
        d.chooseEntity(o, "ent_rusak");
        check(d.setupError(o).startsWith("Daftar tujuan PT ini tidak terbaca: Pengaturan tujuan tidak valid."), "isian: tujuan_error → tampil, tidak boleh lanjut");
        ManualIssue.Draft one = new ManualIssue.Draft();
        ManualIssue.Options single = ManualIssue.Options.parse(Json.parse("{\"entities\":[{\"id\":\"e1\",\"name\":\"A\",\"warehouse_ids\":[\"w1\"],"
                + "\"tujuan\":[{\"kode\":\"x\",\"label\":\"X\"}]}],\"warehouses\":[{\"id\":\"w1\",\"name\":\"G\"}]}"));
        one.autoPick(single);
        check("e1".equals(one.entityId) && "w1".equals(one.warehouseId), "isian: satu PT & satu gudang → keduanya otomatis terpilih");
    }

    static void reads() {
        ManualIssue.Draft d = new ManualIssue.Draft();
        int n1 = d.addReads(Arrays.asList(E1, "e2801170-0000-0000-0000-0002", "PABRIK123", "", null), 2000);
        check(n1 == 2 && d.epcCount() == 2 && d.ignored() == 1, "pindai: EPC KN dinormalisasi; bacaan bukan label KN dihitung diabaikan");
        int n2 = d.addReads(Arrays.asList(E1, E3, "pabrik123"), 2000);
        check(n2 == 1 && d.epcCount() == 3 && d.ignored() == 1, "pindai lagi: EPC terkumpul (ganda tidak dihitung), diabaikan tidak dobel");
        check(d.needsCheck() && !d.checked(), "pindai: belum diperiksa ERP → perlu pemeriksaan");
        d.applyPreview(ManualIssue.Preview.parse(new JSONObject()), d.epcs());
        check(!d.needsCheck(), "pindai: semua EPC sudah terkirim di pemeriksaan → tidak perlu periksa ulang");
        d.addReads(Arrays.asList(E4), 2000);
        check(d.needsCheck(), "pindai: tag baru sesudah pemeriksaan → perlu periksa ulang (kirim SEMUA EPC lagi)");
        check(d.epcs().equals(Arrays.asList(E1, "E28011700000000000000002", E3, E4)), "pindai: daftar EPC yang dikirim = semua terkumpul, urutan baca");
        ManualIssue.Draft cap = new ManualIssue.Draft();
        cap.addReads(Arrays.asList(E1, E2, E3), 2);
        check(cap.epcCount() == 2, "pindai: batas max_epcs tidak dilampaui");
        ManualIssue.Draft r = ready();
        r.chooseWarehouse("wh_2");
        check(r.epcCount() == 0 && !r.checked() && r.count() == 0, "pindai: ganti gudang → pindaian lama dibuang (cakupan berubah)");
    }

    static void preview() {
        ManualIssue.Preview p = ManualIssue.Preview.parse(Json.parse(PREVIEW));
        check(p.accepted.size() == 3 && p.rejected.size() == 3, "pratinjau: roll ganda di accepted diabaikan (3 roll unik), ditolak 3");
        ManualIssue.Draft d = ready();
        check(d.count() == 3 && d.rollIds().equals(Arrays.asList("roll_1", "roll_2", "roll_3")), "pratinjau: semua roll diterima masuk daftar");
        List<ManualIssue.Group> gs = d.groups();
        check(gs.size() == 2 && "batik Mega".equals(gs.get(0).title()) && "Katun Jepang Putih".equals(gs.get(1).title()),
                "pratinjau: kelompok per artikel, urut nama (tanpa beda huruf besar)");
        check("2 roll · 100,5 yd".equals(gs.get(1).summary()) && "1 roll · 20 m".equals(gs.get(0).summary()), "pratinjau: jumlah roll + total per kelompok");
        check("100,5 yd + 20 m".equals(d.totalsText()), "pratinjau: total semua \"100,5 yd + 20 m\" (lebih dari satu satuan)");
        List<ManualIssue.Roll> rej = d.rejected();
        check(rej.size() == 3 && "Tag …00000004".equals(rej.get(0).title()) && "RL-0009".equals(rej.get(1).title())
                && "Tag …000000B6".equals(rej.get(2).title()), "pratinjau: ditolak tampil nomor roll, atau 8 huruf terakhir tag bila tanpa rincian");
        check(rej.get(1).reason.contains("SO-2612-0003") && "ROLL_PT_LAIN".equals(rej.get(2).code), "pratinjau: alasan tolak = kalimat ERP apa adanya");
        ManualIssue.Roll r1 = d.kept().get(0);
        check("52,5 yd".equals(r1.qtyText()) && "Lot LOT 7 · Rak A-01".equals(r1.detailText()), "pratinjau: baris roll qty + lot + rak");
        check(!d.rollIds().contains("roll_9"), "pratinjau: roll ditolak tidak pernah ikut dikeluarkan");
    }

    static void removal() {
        ManualIssue.Draft d = ready();
        d.remove("roll_2");
        check(d.count() == 2 && !d.rollIds().contains("roll_2") && d.removedRolls().size() == 1, "hapus: roll dihapus staf tidak ikut, tampil di \"Dihapus\"");
        check("52,5 yd + 20 m".equals(d.totalsText()) && d.groups().get(1).rolls.size() == 1, "hapus: total & kelompok dihitung ulang");
        d.addReads(Arrays.asList("E28011700000000000000007"), 2000);
        JSONObject p2 = Json.parse(PREVIEW);
        d.applyPreview(ManualIssue.Preview.parse(p2), d.epcs());
        check(!d.rollIds().contains("roll_2"), "hapus: pindai lagi → roll yang dihapus tetap terhapus (tidak muncul diam-diam)");
        d.restore("roll_2");
        check(d.count() == 3 && d.removedRolls().isEmpty(), "hapus: Kembalikan → roll masuk daftar lagi");
        d.remove("roll_1"); d.remove("roll_2"); d.remove("roll_3");
        check(d.groups().isEmpty() && d.totalsText().isEmpty() && d.count() == 0, "hapus: semua dihapus → daftar kosong");
    }

    static void submitRules() {
        ManualIssue.Options o = opts();
        ManualIssue.Draft d = ready();
        check(d.submitError(o).isEmpty(), "Keluarkan: daftar diperiksa & lengkap → boleh");
        d.addReads(Arrays.asList("E28011700000000000000008"), 2000);
        check(d.submitError(o).contains("Periksa ulang"), "Keluarkan: ada tag belum diperiksa → harus Periksa ulang dulu");
        ManualIssue.Draft e = new ManualIssue.Draft();
        e.chooseEntity(o, "ent_kanda"); e.chooseWarehouse("wh_1"); e.tujuanKode = "sampel";
        check(e.submitError(o).startsWith("Belum ada roll terpindai"), "Keluarkan: belum memindai → ditolak");
        ManualIssue.Draft z = ready();
        z.remove("roll_1"); z.remove("roll_2"); z.remove("roll_3");
        check("Belum ada roll yang bisa dikeluarkan.".equals(z.submitError(o)), "Keluarkan: semua roll dihapus → ditolak");
        ManualIssue.Draft k = ready();
        k.tujuanKode = "lainnya";
        check(k.submitError(o).contains("wajib diberi keterangan"), "Keluarkan: tujuan keterangan_wajib tanpa keterangan → ditolak");
        ManualIssue.Options small = ManualIssue.Options.parse(Json.parse(OPTIONS.replace("\"max_rolls\":500", "\"max_rolls\":2")));
        ManualIssue.Draft m = ready();
        check(m.submitError(small).startsWith("Paling banyak 2 roll per dokumen"), "Keluarkan: lebih dari max_rolls → ditolak");
        String c = ready().confirmText(o);
        check(c.startsWith("3 roll keluar UTUH dari Gudang Soreang (KANDA).") && c.contains("Total: 100,5 yd + 20 m")
                && c.contains("Tujuan: Dijual di luar sistem") && c.contains("langsung diposting"), "konfirmasi: N roll, total, tujuan, langsung diposting");
        ManualIssue.Draft ksc = new ManualIssue.Draft();
        ksc.chooseEntity(o, "ent_ksc"); ksc.tujuanKode = "internal"; ksc.recipient = "Bagian jahit";
        String c2 = ksc.confirmText(o);
        check(c2.contains("DRAF") && c2.contains("orang lain") && c2.contains("Penerima: Bagian jahit"), "konfirmasi: kontrol dua orang → DRAF, posting orang lain; penerima tampil");
    }

    static void body() {
        ManualIssue.Draft d = ready();
        d.note = "  nota 12 ";
        d.recipient = " Toko Maju ";
        d.remove("roll_3");
        JSONObject b = d.body("bkl-uji-0001", "hos_1", "usr_1");
        check("bkl-uji-0001".equals(Json.str(b, "client_request_id")) && "hos_1".equals(Json.str(b, "operator_session_id"))
                && "usr_1".equals(Json.str(b, "user_id")) && "ent_kanda".equals(Json.str(b, "entity_id")) && "wh_1".equals(Json.str(b, "warehouse_id"))
                && "dijual_luar".equals(Json.str(b, "tujuan")), "badan: kunci, operator, PT, gudang, tujuan");
        check("nota 12".equals(Json.str(b, "note")) && "Toko Maju".equals(Json.str(b, "recipient_name")), "badan: catatan & penerima dirapikan");
        JSONArray ids = b.optJSONArray("roll_ids");
        check(ids.length() == 2 && "roll_1".equals(ids.optString(0)) && "roll_2".equals(ids.optString(1)), "badan: roll_ids = diterima − dihapus staf");
        check(!b.has("qty") && !b.toString().contains("\"qty\""), "badan: tanpa qty — roll selalu keluar UTUH");
        check(!d.payload("hos_1", "usr_1").has("client_request_id"), "badan: sidik tanpa kunci");
    }

    static void keys() {
        ManualIssue.Draft d = ready();
        ReprintKeys keys = new ReprintKeys();
        int[] gen = {0};
        java.util.function.Supplier<String> g = () -> "bkl-k" + (++gen[0]);
        String fp = d.fingerprint("hos_1", "usr_1");
        String k1 = keys.keyFor(fp, g);
        check(keys.failed(fp, 0, "NETWORK", true) && k1.equals(keys.keyFor(d.fingerprint("hos_1", "usr_1"), g)),
                "kunci: jaringan putus → kirim ulang badan SAMA memakai kunci SAMA (tidak dobel)");
        check(keys.failed(fp, 503, "", null) && keys.failed(fp, 409, "REQUEST_IN_PROGRESS", null) && keys.failed(fp, 429, "", null)
                && k1.equals(keys.keyFor(fp, g)), "kunci: 5xx / 429 / REQUEST_IN_PROGRESS → kunci tetap");
        d.remove("roll_2");
        String fp2 = d.fingerprint("hos_1", "usr_1");
        check(!fp2.equals(fp) && !k1.equals(keys.keyFor(fp2, g)), "kunci: badan berubah (roll dihapus) → kunci baru");
        check(!keys.failed(fp, 409, "ROLL_BERUBAH", false) && !keys.pending(fp), "kunci: galat final (409 ROLL_BERUBAH) → kunci dibuang");
        String k3 = keys.keyFor(fp, g);
        check(!k3.equals(k1), "kunci: sesudah hasil final → kunci baru untuk kiriman berikutnya");
        keys.succeeded(fp);
        check(!keys.pending(fp), "kunci: sukses → kunci dibuang");
    }

    static void changed() {
        ManualIssue.Draft d = ready();
        JSONObject detail = Json.parse("{\"code\":\"ROLL_BERUBAH\",\"message\":\"1 roll tidak bisa dikeluarkan lagi\",\"rolls\":["
                + "{\"roll_id\":\"roll_2\",\"roll_no\":\"RL-0002\",\"code\":\"ROLL_TIDAK_TERSEDIA\",\"reason\":\"Roll dicadangkan pesanan SO-2612-0009.\"},"
                + "{\"roll_id\":\"roll_x\",\"roll_no\":\"\",\"code\":\"ROLL_TIDAK_ADA\",\"reason\":\"Roll tidak ditemukan di PT dan gudang perangkat ini.\"}]}");
        int n = d.markChanged(detail.optJSONArray("rolls"));
        check(n == 2 && d.count() == 2 && !d.rollIds().contains("roll_2"), "409 ROLL_BERUBAH: roll berubah keluar dari daftar");
        List<ManualIssue.Roll> rej = d.rejected();
        check(rej.size() == 5 && "RL-0002".equals(rej.get(0).title()) && rej.get(0).reason.contains("SO-2612-0009")
                && "Katun Jepang Putih".equals(rej.get(0).productName) && "ROLL_TIDAK_TERSEDIA".equals(rej.get(0).code),
                "409 ROLL_BERUBAH: roll pindah ke \"Tidak ikut\" dengan alasan ERP + rincian pratinjau");
        check("Roll".equals(rej.get(1).title()) || "roll_x".equals(rej.get(1).rollId), "409 ROLL_BERUBAH: roll tak dikenal tetap tampil dengan alasannya");
        check(d.markChanged(detail.optJSONArray("rolls")) == 0, "409 ROLL_BERUBAH: tanda ganda tidak dihitung lagi");
        d.applyPreview(ManualIssue.Preview.parse(Json.parse(PREVIEW)), d.epcs());
        check(d.count() == 3 && d.rejected().size() == 3, "Periksa ulang: pratinjau baru menggantikan tanda berubah (ERP menilai ulang)");
    }

    static void classify() {
        JSONObject rolls = Json.parse("{\"rolls\":[{\"roll_id\":\"roll_1\"}]}");
        check(ManualIssue.classify(0, "NETWORK", true, null) == ManualIssue.Outcome.RETRY
                && ManualIssue.classify(502, "", null, null) == ManualIssue.Outcome.RETRY
                && ManualIssue.classify(409, "REQUEST_IN_PROGRESS", null, null) == ManualIssue.Outcome.RETRY, "galat: jaringan / 5xx / sedang diproses → kirim ulang");
        check(ManualIssue.classify(409, "ROLL_BERUBAH", false, rolls) == ManualIssue.Outcome.ROLLS_CHANGED, "galat: 409 ROLL_BERUBAH + rolls → tandai roll");
        check(ManualIssue.classify(409, "ROLL_BERUBAH", false, new JSONObject()) == ManualIssue.Outcome.RECHECK, "galat: ROLL_BERUBAH tanpa rolls → periksa ulang");
        check(ManualIssue.classify(409, "ROLL_TIDAK_TERSEDIA", false, Json.parse("{\"number\":\"BKL-1\",\"cancelled\":true}")) == ManualIssue.Outcome.RECHECK,
                "galat: posting ditolak, draf dibatalkan otomatis → periksa ulang");
        check(ManualIssue.classify(409, "ROLL_TIDAK_TERSEDIA", false, Json.parse("{\"number\":\"BKL-1\",\"cancelled\":false}")) == ManualIssue.Outcome.FINAL,
                "galat: dokumen tertahan posting (cancelled false) → pesan \"Selesaikan di ERP\"");
        check(ManualIssue.classify(400, "KETERANGAN_WAJIB", false, null) == ManualIssue.Outcome.FIX_INPUT
                && ManualIssue.classify(400, "TUJUAN_TIDAK_DIKENAL", false, null) == ManualIssue.Outcome.FIX_INPUT, "galat: isian ditolak → kembali ke isian");
        check(ManualIssue.classify(403, "MODE_ADAPTASI_MATI", false, null) == ManualIssue.Outcome.FINAL
                && ManualIssue.classify(409, "HTTP_409", false, null) == ManualIssue.Outcome.FINAL
                && ManualIssue.classify(403, "PERMISSION_DENIED", false, null) == ManualIssue.Outcome.FINAL, "galat: izin / mode adaptasi / periode buku → final");
        String t = ManualIssue.submitErrorText(0, "NETWORK", "Tidak tersambung ke ERP: timeout", ManualIssue.Outcome.RETRY);
        check(t.startsWith("Belum pasti terkirim: Tidak tersambung ke ERP.") && t.contains("tidak akan tercatat dua kali"), "galat: teks kirim ulang untuk staf");
        check("Periode buku Desember sudah ditutup.".equals(ManualIssue.submitErrorText(409, "HTTP_409", "Periode buku Desember sudah ditutup.", ManualIssue.Outcome.FINAL))
                && ErrorPolicy.SERVER_TROUBLE.equals(ManualIssue.submitErrorText(500, "", "ERP HTTP 500", ManualIssue.Outcome.FINAL)),
                "galat: kalimat ERP apa adanya; teks transport mentah diganti");
        check(ManualIssue.submitErrorText(409, "IDEMPOTENCY_CONFLICT", "x", ManualIssue.Outcome.FINAL).contains("periksa di ERP"), "galat: bentrok kunci → periksa di ERP");
    }

    static void result() {
        ManualIssue.Result p = ManualIssue.Result.parse(Json.parse("{\"status\":\"applied\",\"posted\":true,\"needs_second_person\":false,"
                + "\"message\":\"BKL-2612-0007 sudah diposting — 12 roll keluar (Dijual di luar sistem). Stok sudah berkurang.\","
                + "\"issue\":{\"id\":\"bkl_1\",\"number\":\"BKL-2612-0007\",\"status\":\"posted\",\"status_label\":\"Sudah diposting\","
                + "\"warehouse_name\":\"Gudang Soreang\",\"tujuan_label\":\"Dijual di luar sistem\",\"line_count\":12},"
                + "\"total_rolls\":12,\"totals\":[{\"unit\":\"yard\",\"qty\":540.5}],\"replay\":false}"));
        check(p.posted && !p.needsSecondPerson && "BKL-2612-0007".equals(p.number) && p.totalRolls == 12 && "540,5 yd".equals(p.totalsText()),
                "hasil: diposting → nomor BKL, jumlah, total");
        check("Sudah diposting — stok sudah berkurang".equals(p.statusText()) && p.messageText().startsWith("BKL-2612-0007 sudah diposting"),
                "hasil: status diposting + kalimat ERP");
        ManualIssue.Result d = ManualIssue.Result.parse(Json.parse("{\"status\":\"applied\",\"posted\":false,\"needs_second_person\":true,"
                + "\"message\":\"\",\"issue\":{\"number\":\"BKL-2612-0008\",\"status\":\"draft\",\"status_label\":\"Draf\"},\"total_rolls\":2,"
                + "\"totals\":[{\"unit\":\"yard\",\"qty\":80},{\"unit\":\"meter\",\"qty\":20}],\"replay\":true}"));
        check(!d.posted && d.needsSecondPerson && d.replay && "Draf — harus diposting orang lain di ERP".equals(d.statusText())
                && "80 yd + 20 m".equals(d.totalsText()), "hasil: kontrol dua orang → \"Draf — harus diposting orang lain di ERP\"");
        check(d.messageText().contains("DRAF") && d.messageText().contains("BKL-2612-0008"), "hasil: pesan cadangan bila ERP tanpa kalimat");
        boolean threw = false;
        try { ManualIssue.Result.parse(Json.parse("{\"status\":\"applied\"}")); } catch (IllegalArgumentException e) { threw = true; }
        check(threw, "hasil: jawaban tanpa nomor dokumen → galat (tidak menampilkan hasil palsu)");
    }

    static void http() throws Exception {
        HttpServer srv = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        List<String> log = new ArrayList<>(), bodies = new ArrayList<>();
        srv.createContext("/", ex -> {
            String path = ex.getRequestURI().getRawPath();
            String body;
            try (InputStream in = ex.getRequestBody(); ByteArrayOutputStream o = new ByteArrayOutputStream()) {
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) != -1) o.write(buf, 0, n);
                body = o.toString("UTF-8");
            }
            String idem = ex.getRequestHeaders().getFirst("Idempotency-Key");
            log.add(ex.getRequestMethod() + " " + path + " idem=" + idem + " dk=" + ex.getRequestHeaders().getFirst("X-Device-Key")
                    + " auth=" + ex.getRequestHeaders().getFirst("Authorization"));
            bodies.add(body);
            int status = 200;
            String out;
            if (path.endsWith("/manual-issues/options")) out = OPTIONS;
            else if (path.endsWith("/manual-issues/preview")) out = PREVIEW;
            else if (body.contains("roll_2")) {
                status = 409;
                out = "{\"detail\":{\"code\":\"ROLL_BERUBAH\",\"message\":\"1 roll tidak bisa dikeluarkan lagi — periksa ulang daftar.\",\"retryable\":false,"
                        + "\"rolls\":[{\"roll_id\":\"roll_2\",\"roll_no\":\"RL-0002\",\"code\":\"ROLL_TIDAK_TERSEDIA\",\"reason\":\"Roll sudah keluar.\"}],\"replay\":false}}";
            } else out = "{\"status\":\"applied\",\"posted\":true,\"needs_second_person\":false,\"message\":\"BKL-2612-0007 sudah diposting.\","
                    + "\"issue\":{\"id\":\"bkl_1\",\"number\":\"BKL-2612-0007\",\"status\":\"posted\"},\"total_rolls\":1,\"totals\":[{\"unit\":\"yard\",\"qty\":52.5}]}";
            byte[] b = out.getBytes(StandardCharsets.UTF_8);
            ex.getResponseHeaders().add("Content-Type", "application/json");
            ex.sendResponseHeaders(status, b.length);
            try (OutputStream o = ex.getResponseBody()) { o.write(b); }
        });
        srv.start();
        String base = "http://127.0.0.1:" + srv.getAddress().getPort();
        ApiClient.Credentials creds = new ApiClient.Credentials() {
            public String baseUrl() { return base; }
            public String deviceKey() { return "dk_uji"; }
            public String userToken() { return "tok"; }
        };
        try {
            ApiClient api = new ApiClient(new ApiClient.HttpTransport(3000, 5000, true), creds, null, () -> 0);
            ManualIssue.Options o = ManualIssue.Options.parse(api.manualIssueOptions());
            check(o.entities.size() == 3 && log.get(0).startsWith("GET /api/handheld/manual-issues/options") && log.get(0).contains("dk=dk_uji")
                    && log.get(0).contains("auth=Bearer tok"), "HTTP opsi: GET /manual-issues/options + kunci perangkat + Bearer operator");
            ManualIssue.Draft d = new ManualIssue.Draft();
            d.chooseEntity(o, "ent_kanda"); d.chooseWarehouse("wh_1"); d.tujuanKode = "dijual_luar";
            d.addReads(Arrays.asList(E1, E2, E3), 2000);
            List<String> sent = d.epcs();
            d.applyPreview(ManualIssue.Preview.parse(api.manualIssuePreview(d.entityId, d.warehouseId, sent)), sent);
            JSONObject pb = Json.parse(bodies.get(1));
            check(log.get(1).startsWith("POST /api/handheld/manual-issues/preview") && log.get(1).contains("idem=null")
                    && "ent_kanda".equals(Json.str(pb, "entity_id")) && "wh_1".equals(Json.str(pb, "warehouse_id")) && pb.optJSONArray("epcs").length() == 3
                    && d.count() == 3, "HTTP pratinjau: POST /preview tanpa kunci, badan PT + gudang + SEMUA EPC");
            String key = "bkl-uji-0001";
            try { api.manualIssueSubmit(d.body(key, "hos_1", "usr_1"), key); check(false, "409 harus melempar"); }
            catch (ApiClient.ApiException e) {
                check(e.status == 409 && "ROLL_BERUBAH".equals(e.code) && log.get(2).startsWith("POST /api/handheld/manual-issues ")
                        && log.get(2).contains("idem=" + key) && key.equals(Json.str(Json.parse(bodies.get(2)), "client_request_id")),
                        "HTTP Keluarkan: POST /manual-issues + Idempotency-Key (juga di badan)");
                check(ManualIssue.classify(e.status, e.code, e.retryable, e.detail) == ManualIssue.Outcome.ROLLS_CHANGED
                        && d.markChanged(e.detail.optJSONArray("rolls")) == 1 && !d.rollIds().contains("roll_2"),
                        "HTTP Keluarkan: 409 ROLL_BERUBAH membawa detail.rolls → roll ditandai, tidak ikut");
            }
            d.remove("roll_3");
            ManualIssue.Result r = ManualIssue.Result.parse(api.manualIssueSubmit(d.body("bkl-uji-0002", "hos_1", "usr_1"), "bkl-uji-0002"));
            check(r.posted && "BKL-2612-0007".equals(r.number) && Json.parse(bodies.get(3)).optJSONArray("roll_ids").length() == 1,
                    "HTTP Keluarkan: badan baru (roll berubah & dihapus dibuang) → BKL diposting");
            boolean threw = false;
            try { api.manualIssueSubmit(d.body("", "hos_1", "usr_1"), " "); } catch (IllegalArgumentException e) { threw = true; }
            check(threw && log.size() == 4, "HTTP Keluarkan: tanpa Idempotency-Key tidak dikirim sama sekali");
        } finally {
            srv.stop(0);
        }
    }
}
