package id.kainnusantara.handheld.core;

import com.sun.net.httpserver.HttpServer;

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
 * Tes host Info roll C5 (ADAPTASI P3/P4, APK 0.5.0-lab; kontrak dok 02 §4b): pengurai jawaban
 * {@code GET /api/handheld/rolls/{id}/info}, teks layar (qty, lot tampil, tag, riwayat), izin tombol dari server, pilih
 * tag terdekat (ubin Beranda "Info roll"), dan transport HTTP nyata tiga endpoint (galat 4xx membawa {@code detail}).
 */
public final class RollInfoTest {
    static int passed;

    static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError("GAGAL: " + label);
        passed++;
        System.out.println("PASS " + label);
    }

    /** Contoh jawaban info (bentuk spec §7 + dok 02 §4b). Lot kartu = nomor lot ERP; lot tampil = expected.lot. */
    static final String SAMPLE = "{"
            + "\"roll\":{\"id\":\"roll_7\",\"roll_no\":\"RL-0007\",\"product_name\":\"Katun Jepang Putih\",\"sku\":\"KTJ-01\","
            + "\"lot\":\"LOT-2026-0012\",\"dye_lot\":\"LOT 7\",\"grade\":\"A\",\"length_remaining\":52.5,\"unit\":\"yard\","
            + "\"status\":\"available\",\"status_label\":\"Tersedia\",\"warehouse_name\":\"Gudang Soreang\",\"bin_code\":\"A-01\","
            + "\"owner_name\":\"KSC\",\"epc_tail\":\"ABCD1234\",\"label_outdated\":true,\"warehouse_id\":\"wh_1\","
            + "\"bin_id\":\"bin_a01\",\"note\":\"\",\"length_initial\":55},"
            + "\"documents\":["
            + "{\"type\":\"manual_receipt\",\"id\":\"bmm_1\",\"number\":\"BMM-0001\",\"label\":\"Barang Masuk Manual\",\"status\":\"posted\",\"status_label\":\"Diposting\",\"link\":\"/x\"},"
            + "{\"type\":\"so\",\"id\":\"so_1\",\"number\":\"SO-0009\",\"label\":\"Sales Order\",\"status\":\"cancelled\",\"status_label\":\"Dibatalkan\",\"link\":null},"
            + "{\"type\":\"roll_correction\",\"id\":\"rcor_1\",\"number\":\"KOR-RL-0007-1\",\"label\":\"Koreksi roll\",\"status\":\"applied\",\"status_label\":\"Tersimpan\",\"link\":null}],"
            + "\"events\":["
            + "{\"at\":\"2026-12-20T01:00:00+00:00\",\"kind\":\"acquired\",\"title\":\"Barang masuk manual\",\"doc_number\":\"BMM-0001\",\"qty_delta\":55,\"from\":\"\",\"to\":\"A-01\",\"actor\":\"Sari\",\"note\":\"\"},"
            + "{\"at\":\"2026-12-20T02:00:00+00:00\",\"kind\":\"status\",\"title\":\"Dipesan lalu dilepas\",\"doc_number\":\"SO-0009\",\"qty_delta\":null,\"from\":\"\",\"to\":\"\",\"actor\":\"\",\"note\":\"\"},"
            + "{\"at\":\"2026-12-20T03:00:00+00:00\",\"kind\":\"correction\",\"title\":\"Koreksi roll\",\"doc_number\":\"KOR-RL-0007-1\",\"qty_delta\":-2.5,\"from\":\"\",\"to\":\"\",\"actor\":\"Budi\",\"note\":\"Diukur ulang\"},"
            + "{\"at\":\"2026-12-20T11:30:00+07:00\",\"kind\":\"movement\",\"title\":\"Pindah rak\",\"doc_number\":\"\",\"qty_delta\":null,\"from\":\"A-01\",\"to\":\"B-02\",\"actor\":\"Sari\",\"note\":\"\"}],"
            + "\"expected\":{\"length_remaining\":52.5,\"lot\":\"LOT 7\",\"grade\":\"A\",\"bin_id\":\"bin_a01\"},"
            + "\"aturan_koreksi\":{\"alasan_min\":5,\"status_boleh\":[\"available\",\"quarantine\",\"hold\",\"blocked\",\"damaged\"]},"
            + "\"can_correct\":true,\"can_reprint\":true}";

    static JSONObject sample() { return Json.parse(SAMPLE); }

    static JSONObject with(JSONObject o, String path, Object v) {
        String[] p = path.split("\\.");
        JSONObject t = o;
        for (int i = 0; i < p.length - 1; i++) t = t.getJSONObject(p[i]);
        Json.put(t, p[p.length - 1], v);
        return o;
    }

    public static void main(String[] a) throws Exception {
        parse(); texts(); events(); buttons(); rules(); numbers(); nearest(); slim(); reprintKeys(); reprintTexts(); http();
        System.out.println("RollInfoTest: " + passed + " PASS");
    }

    static void parse() {
        RollInfo i = RollInfo.parse(sample());
        check("roll_7".equals(i.id) && "RL-0007".equals(i.rollNo) && "Katun Jepang Putih".equals(i.productName) && "KTJ-01".equals(i.sku),
                "info: id, nomor roll, kain, SKU dari kartu");
        check("52,5 yd".equals(i.qtyText()), "info: qty besar \"52,5 yd\" (koma desimal, yard → yd)");
        check(i.documents.size() == 3 && i.events.size() == 4, "info: jumlah dokumen (3) dan riwayat (4) benar");
        check(i.needsReprint(), "info: label_outdated true → needsReprint()");
        check(!RollInfo.parse(with(sample(), "roll.label_outdated", false)).needsReprint(), "info: label_outdated false → tidak perlu cetak ulang");
        check("Tersedia".equals(i.statusLabel) && "available".equals(i.status), "info: label status dari server (tanpa kosakata sendiri)");
        RollInfo.Doc d = i.documents.get(1);
        check("so".equals(d.type) && "SO-0009".equals(d.number) && "Sales Order".equals(d.label) && "Dibatalkan".equals(d.statusLabel),
                "info: dokumen membawa label & status_label Indonesia dari server");
        check("Sales Order".equals(d.title()) && "SO-0009".equals(d.number), "info: judul baris dokumen = label server");
        JSONObject bare = Json.parse("{\"roll\":{\"id\":\"r1\",\"roll_no\":\"RL-1\"}}");
        RollInfo b = RollInfo.parse(bare);
        check(b.documents.isEmpty() && b.events.isEmpty() && !b.canCorrect && !b.canReprint && "–".equals(b.qtyText()),
                "info: kolom opsional hilang → daftar kosong, tombol mati, qty \"–\"");
        boolean threw = false;
        try { RollInfo.parse(Json.parse("{\"documents\":[]}")); } catch (IllegalArgumentException e) { threw = true; }
        check(threw, "info: jawaban tanpa roll.id ditolak (bukan layar kosong diam-diam)");
    }

    static void texts() {
        RollInfo i = RollInfo.parse(sample());
        check("LOT 7".equals(i.lotText()) && "LOT-2026-0012".equals(i.erpLot), "info: Lot tampil = expected.lot (teks di kain), bukan nomor lot ERP");
        check("Tag …ABCD1234".equals(i.tagText()), "info: tag = 8 huruf terakhir saja (tanpa EPC penuh)");
        check("Belum bertag".equals(RollInfo.parse(with(sample(), "roll.epc_tail", "")).tagText()), "info: tanpa tag aktif → \"Belum bertag\"");
        check("Gudang Soreang · Rak A-01".equals(i.placeText()), "info: tempat = gudang · rak");
        check("Gudang Soreang".equals(RollInfo.parse(with(sample(), "roll.bin_code", "")).placeText()), "info: tanpa rak → gudang saja");
        check("yd".equals(RollInfo.unitShort("Yard")) && "m".equals(RollInfo.unitShort("meter")) && "kg".equals(RollInfo.unitShort("kg"))
                && "pcs".equals(RollInfo.unitShort(" pcs ")) && "".equals(RollInfo.unitShort(null)), "info: singkatan satuan (yard → yd, meter → m)");
    }

    static void events() {
        RollInfo i = RollInfo.parse(sample());
        List<RollInfo.Event> nf = i.newestFirst();
        check("Pindah rak".equals(nf.get(0).title) && "Barang masuk manual".equals(nf.get(3).title), "riwayat: terbaru di atas (urutan server naik dibalik)");
        check("Barang masuk manual".equals(i.events.get(0).title), "riwayat: daftar asli tidak diubah");
        RollInfo.Event in = i.events.get(0), st = i.events.get(1), cor = i.events.get(2), mv = i.events.get(3);
        check("+55 yd".equals(in.qtyText(i.unit)) && "−2,5 yd".equals(cor.qtyText(i.unit)) && "".equals(st.qtyText(i.unit)),
                "riwayat: qty bertanda (+ masuk, − keluar), null = tanpa teks");
        check(in.qtyDelta == 55.0 && st.qtyDelta == null, "riwayat: qty_delta null tetap null (bukan 0)");
        check("A-01 → B-02".equals(mv.fromTo()) && "ke A-01".equals(in.fromTo()) && "".equals(st.fromTo()), "riwayat: asal → tujuan");
        check(mv.atMs() == Json.time("2026-12-20T04:30:00Z") && in.atMs() == Json.time("2026-12-20T01:00:00Z"), "riwayat: waktu ber-zona dibaca benar");
        check("Diukur ulang".equals(cor.note) && "Budi".equals(cor.actor) && "KOR-RL-0007-1".equals(cor.docNumber), "riwayat: catatan, pelaku, nomor dokumen");
    }

    static void buttons() {
        RollInfo i = RollInfo.parse(sample());
        check(i.correctAllowed() && i.reprintAllowed() && i.correctBlockedText().isEmpty(), "tombol: can_correct + status boleh → Ubah data aktif; bertag + can_reprint → Cetak ulang");
        RollInfo res = RollInfo.parse(with(with(sample(), "roll.status", "reserved"), "roll.status_label", "Dipesan"));
        check(res.canCorrect && !res.correctAllowed() && res.correctBlockedText().contains("Dipesan"),
                "tombol: status di luar aturan_koreksi.status_boleh → Ubah data mati + alasan berbahasa sehari-hari");
        check(res.correctBlockedText().contains("aturan ERP") && res.correctBlockedText().contains("Lepas dulu")
                && !res.correctBlockedText().contains("tidak dalam perjalanan"),
                "tombol: alasan disusun dari aturan server (status tidak di status_boleh) + langkah untuk roll dipesan; tanpa daftar status buatan aplikasi");
        RollInfo tr = RollInfo.parse(with(with(sample(), "roll.status", "in_transit_sales"), "roll.status_label", "Dalam perjalanan"));
        check(tr.correctBlockedText().contains("Dalam perjalanan") && !tr.correctBlockedText().contains("Lepas dulu")
                && !tr.correctBlockedText().contains("in_transit"), "tombol: status lain → label server, kode status tidak tampil");
        JSONObject wider = with(with(sample(), "roll.status", "in_transit_sales"), "roll.status_label", "Dalam perjalanan");
        Json.put(wider.getJSONObject("aturan_koreksi"), "status_boleh", new org.json.JSONArray(Arrays.asList("in_transit_sales")));
        check(RollInfo.parse(wider).correctAllowed() && RollInfo.parse(wider).correctBlockedText().isEmpty(),
                "tombol: server memperluas status_boleh → tombol ikut aktif tanpa ganti APK");
        check(!RollInfo.parse(with(sample(), "can_correct", false)).correctAllowed(), "tombol: tanpa izin inventory.correct_roll → Ubah data tidak ada");
        check(!RollInfo.parse(with(sample(), "roll.epc_tail", "")).reprintAllowed(), "tombol: roll tanpa tag aktif → Cetak ulang tidak ada");
        check(!RollInfo.parse(with(sample(), "can_reprint", false)).reprintAllowed(), "tombol: tanpa izin wms.print → Cetak ulang tidak ada");
    }

    static void rules() {
        JSONObject s = sample();
        with(s, "aturan_koreksi.alasan_min", 9);
        Json.put(s.getJSONObject("aturan_koreksi"), "status_boleh", new org.json.JSONArray(Arrays.asList("available", "reserved")));
        RollInfo i = RollInfo.parse(with(with(s, "roll.status", "reserved"), "roll.status_label", "Dipesan"));
        check(i.reasonMin == 9 && i.correctAllowed(), "aturan: alasan_min & status_boleh dibaca dari server (tidak dikunci di aplikasi)");
        JSONObject o = sample();
        o.remove("aturan_koreksi");
        RollInfo n = RollInfo.parse(o);
        check(n.reasonMin == 1 && n.correctAllowed(), "aturan: server tanpa aturan_koreksi → alasan tetap wajib, status diperiksa server");
        check(Json.canonical(i.expected).equals(Json.canonical(s.getJSONObject("expected"))), "aturan: expected disimpan persis");
    }

    static void numbers() {
        check("52,5".equals(RollInfo.num(52.5)) && "55".equals(RollInfo.num(55.0)) && "1.234,25".equals(RollInfo.num(1234.25))
                && "0,13".equals(RollInfo.num(0.125)) && "-2,5".equals(RollInfo.num(-2.5)) && "0".equals(RollInfo.num(-0.001)),
                "angka: tanpa locale — ribuan titik, ≤ 2 desimal koma");
        check("52,125".equals(RollInfo.plain(52.125)) && "55".equals(RollInfo.plain(55.0)) && "0,5".equals(RollInfo.plain(0.5)),
                "angka: isian awal persis (tanpa pembulatan) supaya tidak terhitung berubah");
    }

    static ReadAggregator agg(Object... epcRssi) {
        ReadAggregator g = new ReadAggregator(50);
        for (int i = 0; i < epcRssi.length; i += 2) g.offer((String) epcRssi[i], null, (String) epcRssi[i + 1], i, i);
        return g;
    }

    static final String E1 = "E2000000000000000000AAA1", E2 = "E2000000000000000000AAA2";

    static void nearest() {
        NearestTag none = NearestTag.pick(agg().byStrength(), 6);
        check(none.result == NearestTag.Result.NONE && none.epc == null, "tag terdekat: tidak ada bacaan → NONE");
        NearestTag one = NearestTag.pick(agg(E1, "-61,5").byStrength(), 6);
        check(one.result == NearestTag.Result.OK && E1.equals(one.epc), "tag terdekat: satu tag → dipilih");
        NearestTag clear = NearestTag.pick(agg(E1, "-48", E2, "-60").byStrength(), 6);
        check(clear.result == NearestTag.Result.OK && E1.equals(clear.epc), "tag terdekat: selisih ≥ 6 dB → terkuat dipilih");
        NearestTag amb = NearestTag.pick(agg(E1, "-50", E2, "-53").byStrength(), 6);
        check(amb.result == NearestTag.Result.AMBIGUOUS && amb.count == 2 && amb.epc == null,
                "tag terdekat: sinyal mirip → AMBIGUOUS (tidak menebak roll yang salah)");
        NearestTag junk = NearestTag.pick(agg("RUSAK-1", "-40", E2, "-62").byStrength(), 6);
        check(junk.result == NearestTag.Result.OK && E2.equals(junk.epc), "tag terdekat: bacaan bukan EPC KNHOST diabaikan");
        NearestTag noRssi = NearestTag.pick(agg(E1, "N/A", E2, "N/A").byStrength(), 6);
        check(noRssi.result == NearestTag.Result.AMBIGUOUS, "tag terdekat: dua tag tanpa RSSI → AMBIGUOUS");
    }

    static void slim() {
        RollInfo i = RollInfo.parse(sample());
        JSONObject s = i.slim();
        RollInfo back = RollInfo.parse(s);
        check(!s.has("events") && !s.has("documents") && back.rollNo.equals(i.rollNo) && back.reasonMin == 5 && back.canReprint
                && Json.canonical(back.expected).equals(Json.canonical(i.expected)), "info ringkas untuk layar Ubah data: tanpa riwayat, expected & aturan utuh");
    }

    /** Peninjauan Task 7 #1 — kunci cetak ulang per roll: tetap selama percobaan terakhir sementara; baru sesudah final / roll lain. */
    static void reprintKeys() {
        java.util.concurrent.atomic.AtomicInteger n = new java.util.concurrent.atomic.AtomicInteger();
        java.util.function.Supplier<String> gen = () -> "rpl-uji-" + n.incrementAndGet();
        ReprintKeys k = new ReprintKeys();
        String a1 = k.keyFor("roll_7", gen);
        check(k.failed("roll_7", 0, "NETWORK", true) && a1.equals(k.keyFor("roll_7", gen)), "cetak ulang: jaringan putus → kunci SAMA (tidak dobel walau jawaban hilang)");
        check(k.failed("roll_7", 502, "", null) && a1.equals(k.keyFor("roll_7", gen)), "cetak ulang: proxy 502 → kunci sama");
        check(k.failed("roll_7", 409, "REQUEST_IN_PROGRESS", true) && a1.equals(k.keyFor("roll_7", gen)), "cetak ulang: sedang diproses → kunci sama");
        // Layar memuat ulang / membaca roll yang SAMA lagi (dulu: info dikosongkan → kunci direset → job ganda).
        String b1 = k.keyFor("roll_8", gen);
        check(!b1.equals(a1) && a1.equals(k.keyFor("roll_7", gen)), "cetak ulang: roll lain → kunci sendiri; kembali ke roll pertama → kunci tertundanya tetap");
        k.succeeded("roll_7");
        String a2 = k.keyFor("roll_7", gen);
        check(!a2.equals(a1) && k.pending("roll_8"), "cetak ulang: sukses (final tersimpan) → kunci baru roll itu; kunci roll lain tidak terganggu");
        check(!k.failed("roll_7", 400, "HTTP_400", false) && !k.keyFor("roll_7", gen).equals(a2), "cetak ulang: ditolak final (400) → kunci baru");
        check(ReprintKeys.generate().startsWith("rpl-") && ReprintKeys.generate().length() <= 80, "cetak ulang: kunci 8–80 huruf");
    }

    /** 0.5.1-lab — ERP mengganti tag saat cetak ulang (KODE Task 8, R-T8a): teks staf menyuruh mencabut label lama. */
    static void reprintTexts() {
        String c = RollInfo.reprintConfirmText("RL-0007");
        check(c.contains("RL-0007") && c.contains("tag (EPC) baru") && c.contains("cabut label lama") && !c.contains("tetap sama"),
                "cetak ulang: konfirmasi menyebut tag (EPC) baru & cabut label lama (bukan \"tag tetap sama\")");
        String o = RollInfo.reprintOfferText("Data roll RL-0007 tersimpan.");
        check(o.startsWith("Data roll RL-0007 tersimpan.") && o.contains("Cetak ulang label sekarang?") && o.contains("cabut label lama"),
                "cetak ulang: tawaran sesudah Ubah data menyebut label lama dicabut");
        check("Label roll RL-0007 dikirim ke printer (PJ-0001). Label baru dengan tag (EPC) baru dicetak — cabut label lama dari roll, lalu tempel label baru."
                .equals(RollInfo.reprintDoneText("RL-0007", "PJ-0001", false)), "cetak ulang: kabar terkirim + cabut label lama");
        String r = RollInfo.reprintDoneText("RL-0007", "", true);
        check(r.contains("tidak dicetak dua kali") && !r.contains("()") && r.endsWith(RollInfo.REPRINT_NEW_TAG),
                "cetak ulang: kiriman ulang (replay) tanpa nomor job tetap menyuruh cabut label lama");
    }

    static void http() throws Exception {
        HttpServer srv = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        List<String> log = new ArrayList<>();
        List<String> bodies = new ArrayList<>();
        srv.createContext("/", ex -> {
            String path = ex.getRequestURI().getRawPath();
            InputStream in = ex.getRequestBody();
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int n;
            while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            bodies.add(buf.toString("UTF-8"));
            log.add(ex.getRequestMethod() + " " + path + " auth=" + ex.getRequestHeaders().getFirst("Authorization")
                    + " idem=" + ex.getRequestHeaders().getFirst("Idempotency-Key"));
            int status = 200;
            String body;
            if (path.endsWith("/info") && path.contains("proxy")) {
                status = 502;
                body = "<html><body><h1>502 Bad Gateway</h1></body></html>";
            } else if (path.endsWith("/info") && path.contains("hilang")) {
                status = 404;
                body = "{\"detail\":{\"code\":\"ROLL_NOT_FOUND\",\"message\":\"Roll tidak ditemukan di PT dan gudang perangkat ini.\"}}";
            } else if (path.endsWith("/info")) body = SAMPLE;
            else if (path.endsWith("/correct") && bodies.get(bodies.size() - 1).contains("\"lama\"")) {
                status = 409;
                body = "{\"detail\":{\"code\":\"ROLL_CHANGED\",\"message\":\"Data roll sudah berubah\",\"retryable\":false,\"details\":{},"
                        + "\"roll\":{\"id\":\"roll_7\",\"roll_no\":\"RL-0007\",\"length_remaining\":50,\"unit\":\"yard\",\"lot\":\"LOT 7\","
                        + "\"grade\":\"A\",\"bin_id\":\"bin_a01\",\"bin_code\":\"A-01\",\"status\":\"available\",\"note\":\"\"},\"replay\":true}}";
            } else if (path.endsWith("/correct")) {
                body = "{\"status\":\"applied\",\"number\":\"KOR-RL-0007-2\",\"applied\":[\"qty\"],\"label_outdated\":true,\"replay\":false,"
                        + "\"roll\":{\"id\":\"roll_7\",\"length_remaining\":52.5,\"lot\":\"LOT 7\",\"grade\":\"A\",\"bin_id\":\"bin_a01\"}}";
            } else if (path.endsWith("/reprint-label")) {
                body = "{\"status\":\"applied\",\"job_id\":\"rpj_1\",\"job_number\":\"PJ-0001\",\"printer_state\":\"offline\","
                        + "\"printer_warning\":\"Printer gudang sedang offline.\"}";
            } else body = "{}";
            byte[] b = body.getBytes(StandardCharsets.UTF_8);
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
            RollInfo i = RollInfo.parse(api.rollInfo("roll 7"));
            check("RL-0007".equals(i.rollNo) && log.get(0).startsWith("GET /api/handheld/rolls/roll%207/info") && log.get(0).contains("auth=Bearer tok"),
                    "HTTP info: GET /rolls/{id}/info (id di-encode) + Bearer operator");
            try { api.rollInfo("hilang"); check(false, "404 harus melempar"); }
            catch (ApiClient.ApiException e) {
                check(e.status == 404 && "ROLL_NOT_FOUND".equals(e.code) && e.getMessage().contains("tidak ditemukan"), "HTTP info: 404 ROLL_NOT_FOUND berpesan");
            }
            try { api.rollInfo("proxy"); check(false, "502 harus melempar"); }
            catch (ApiClient.ApiException e) {
                check(e.status == 502 && ErrorPolicy.SERVER_TROUBLE.equals(e.staffMessage()) && !e.staffMessage().contains("HTTP"),
                        "HTTP info: proxy 502 berisi HTML → staf melihat \"Server sedang bermasalah, coba lagi sebentar.\"");
            }
            JSONObject body = Json.obj("changes", Json.obj("qty", 52.5), "reason", "Diukur ulang", "expected", i.expected);
            JSONObject ok = api.rollCorrect("roll_7", body, "kor-uji-0001");
            check("KOR-RL-0007-2".equals(Json.str(ok, "number")) && log.get(3).startsWith("POST /api/handheld/rolls/roll_7/correct")
                    && log.get(3).contains("idem=kor-uji-0001") && Json.canonical(Json.parse(bodies.get(3))).equals(Json.canonical(body)),
                    "HTTP ubah data: POST /correct + Idempotency-Key + badan persis");
            try {
                api.rollCorrect("roll_7", Json.obj("changes", Json.obj("qty", 1), "reason", "lama", "expected", i.expected), "kor-uji-0002");
                check(false, "409 harus melempar");
            } catch (ApiClient.ApiException e) {
                JSONObject latest = e.detail == null ? null : e.detail.optJSONObject("roll");
                check(e.status == 409 && "ROLL_CHANGED".equals(e.code) && latest != null && latest.optDouble("length_remaining") == 50.0,
                        "HTTP ubah data: 409 ROLL_CHANGED → galat membawa detail.roll (data terbaru)");
                check(RollEditForm.classify(e.status, e.code, e.detail) == RollEditForm.Outcome.REBASE, "HTTP ubah data: 409 + roll terbaru → isi ulang dari data terbaru");
            }
            boolean threw = false;
            try { api.rollCorrect("roll_7", body, ""); } catch (IllegalArgumentException e) { threw = true; }
            check(threw && log.size() == 5, "HTTP ubah data: tanpa Idempotency-Key tidak dikirim sama sekali");
            JSONObject pr = api.rollReprint("roll_7", "rpl-uji-0001");
            check("PJ-0001".equals(Json.str(pr, "job_number")) && "offline".equals(Json.str(pr, "printer_state"))
                    && log.get(5).startsWith("POST /api/handheld/rolls/roll_7/reprint-label") && log.get(5).contains("idem=rpl-uji-0001"),
                    "HTTP cetak ulang: POST /reprint-label + kunci → nomor job + status printer");
            api.rollReprint("roll_7");
            check(log.get(6).contains("idem=null"), "HTTP cetak ulang: kunci opsional");
        } finally {
            srv.stop(0);
        }
    }
}
