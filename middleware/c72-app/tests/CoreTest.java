package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Tes host logika inti (tanpa perangkat/Android): EPC, RSSI, agregasi, pencocokan dokumen, profil, PIN, form, cari. */
public final class CoreTest {
    static int passed;

    static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError("GAGAL: " + label);
        passed++;
        System.out.println("PASS " + label);
    }

    static final String E1 = "E2000000000000000000AAA1", E2 = "E2000000000000000000AAA2", E3 = "E2000000000000000000AAA3", EX = "E2FFFFFFFFFFFFFFFFFF0001";

    public static void main(String[] a) throws Exception {
        epc(); rssi(); aggregator(); matcher(); profile(); pin(); form(); locate(); errors(); clock();
        range(); foreign(); batchRadio(); lastScan(); profileRefresh(); scanRange(); evidence(); pausedRejection(); rejectedComplete();
        makloonKind(); loadTarget(); rollLine();
        System.out.println("CoreTest: " + passed + " PASS");
    }

    /** C5-RADAR Task 5 — baris roll ringkas layar pindai (≥ 5 roll terlihat). */
    static void rollLine() {
        check("RL-1 · 30 m · Lot A".equals(RollLine.main("RL-1", E1, "A", 30.0, "m")), "baris ringkas: nomor · panjang+satuan · Lot (panjang tidak terpotong lot panjang)");
        check("RL-UJI-3 · 28,5 kg".equals(RollLine.main(" RL-UJI-3 ", E1, "", 28.5, "kg")), "baris ringkas: lot kosong dilewati, desimal koma");
        check("Roll …00AAA1".equals(RollLine.main("", E1, null, null, null)) && RollLine.headLength("", E1) == "Roll …00AAA1".length(),
                "baris ringkas: tanpa nomor → Roll …akhir EPC (bagian tebal)");
        check(RollLine.headLength("RL-1", E1) == 4, "baris ringkas: panjang bagian tebal = nomor roll");
        check("Saran FIFO · Katun · Rak B-01".equals(RollLine.detail(true, "Katun", "SKU1", "B-01"))
                && "SKU1".equals(RollLine.detail(false, "", "SKU1", "")) && "".equals(RollLine.detail(false, null, null, null)),
                "baris ringkas: baris kecil FIFO · kain/SKU · Rak");
        check("Terbaca".equals(RollLine.status(DocMatcher.Status.READ)) && "".equals(RollLine.status(DocMatcher.Status.MISSING))
                && "Bermasalah".equals(RollLine.status(DocMatcher.Status.CONFLICT)) && "Diterima ERP".equals(RollLine.status(DocMatcher.Status.DONE)),
                "baris ringkas: status kecil kanan (belum terbaca → kosong, tombol Cari)");
    }

    static void epc() {
        check("E200000000000000000AAAA1".equals(Epc.canonical("e200-0000-0000-0000-000a-aaa1")), "EPC: pemisah & huruf kecil → kanonik 24 hex");
        check(Epc.canonical("E2000000") == null && Epc.canonical("E2000000000000000000AAAZ") == null, "EPC: panjang/karakter salah ditolak");
        check("E200-0000-0000-0000-0000-AAA1".equals(Epc.display(E1)), "EPC: tampilan berkelompok");
        check("RUSAK-123".equals(Epc.normalizeRead(" rusak-123 ")) && Epc.normalizeRead("  ") == null, "EPC: bacaan rusak tetap tercatat apa adanya, kosong dibuang");
    }

    static void rssi() {
        check(Parse.rssi("-58,30") == -58.3, "RSSI locale id-ID '-58,30' → -58.3");
        check(Parse.rssi("−58.3 dBm") == -58.3, "RSSI tanda minus unicode + satuan");
        check(Parse.rssi("N/A") == null && Parse.rssiKind("N/A") == Parse.RSSI_MISSING, "RSSI N/A = tidak ada (bukan 0)");
        check(Parse.rssi("-1.234,5") == null && Parse.rssiKind("abc") == Parse.RSSI_INVALID, "RSSI rusak = tidak valid");
        check(Parse.decimal("12,5") == 12.5 && Parse.decimal("x") == null, "angka desimal ketikan operator (koma)");
    }

    static void aggregator() {
        ReadAggregator g = new ReadAggregator(3);
        check(g.offer(E1, "T1", "-60,00", 1, 1000), "agregator: EPC baru");
        check(!g.offer(E1, "T1", "-50,00", 2, 1100), "agregator: bacaan ulang bukan EPC baru");
        g.offer(E2, null, "N/A", 3, 1200);
        g.offer("rusak", null, "-40", 4, 1300);
        check(g.unique() == 3 && g.totalReads() == 4, "agregator: unik 3 ≠ total bacaan 4");
        check(!g.offer(E3, null, "-30", 5, 1400) && g.full(), "agregator: kapasitas penuh → EPC baru ditolak (tidak menimpa diam-diam)");
        ReadAggregator.Tag t = g.get(E1);
        check(t.count == 2 && t.rssiMax == -50.0 && t.firstWall == 1000 && t.lastWall == 1100, "agregator: RSSI maks, hitungan & waktu pertama/terakhir");
        List<ReadAggregator.Tag> s = g.byStrength();
        check(s.get(0).epc.equals("RUSAK") && !s.get(0).valid, "agregator: urut sinyal terkuat (EPC rusak ditandai tidak valid)");
        check(g.rssiMissing() == 1, "agregator: RSSI hilang dihitung");
        ReadAggregator r = new ReadAggregator(10);
        r.restore(E1, -55.0, 4, 10, 20, "TID");
        check(r.unique() == 1 && r.get(E1).count == 4, "agregator: pulihkan draf");
    }

    static Snapshot snap() {
        JSONArray rows = new JSONArray()
                .put(Json.obj("roll_id", "r1", "roll_no", "RL-1", "epc", E1, "state", "pending", "qty", 30.0, "unit", "meter"))
                .put(Json.obj("roll_id", "r2", "roll_no", "RL-2", "epc", E2, "state", "done"))
                .put(Json.obj("roll_id", "r3", "roll_no", "RL-3", "epc", E3, "state", "pending"))
                .put(Json.obj("roll_id", "r4", "roll_no", "QR-4", "epc", "QR-4", "state", "pending"));
        return new Snapshot(Json.obj("kind", "putaway_in", "doc_id", "pa1", "number", "PA-1", "version", "v1", "rows", rows,
                "snapshot_at", Json.now(), "labels_allowed", true));
    }

    static void matcher() {
        Snapshot s = snap();
        DocMatcher.Result r = DocMatcher.match(s, Arrays.asList(E1, EX), Collections.singletonList("qr-4"), null);
        check(r.expected == 4 && r.read == 3 && r.missing == 1, "cocok: diharapkan 4, terbaca 3 (1 sudah di server), kurang 1");
        check(r.extra.equals(Collections.singletonList(EX)), "cocok: EPC asing = lebih");
        check(r.toSend.containsAll(Arrays.asList(E1, EX)) && r.labelsToSend.equals(Collections.singletonList("QR-4")), "cocok: yang dikirim = bacaan baru + label");
        DocMatcher.Local l = new DocMatcher.Local();
        l.queued.add(E1);
        l.conflicts.put(E3, "roll berubah");
        DocMatcher.Result r2 = DocMatcher.match(s, Arrays.asList(E1, E3), Collections.<String>emptyList(), l);
        check(r2.rows.get(0).status == DocMatcher.Status.QUEUED && r2.rows.get(2).status == DocMatcher.Status.CONFLICT, "cocok: antre & konflik tampil per baris");
        check(r2.toSend.isEmpty() && r2.conflict == 1, "cocok: kode yang sudah antre/konflik tidak dikirim ulang");
        check(r2.summary().contains("Konflik 1"), "cocok: ringkasan teks (bukan warna saja)");
        JSONObject p1 = Json.obj("version", "v1", "total_rows", 3, "rows", new JSONArray().put(1).put(2));
        Snapshot.merge(p1, Collections.singletonList(Json.obj("version", "v1", "rows", new JSONArray().put(3))));
        check(p1.getJSONArray("rows").length() == 3, "snapshot: halaman digabung");
        boolean threw = false;
        try { Snapshot.merge(Json.obj("version", "v1", "total_rows", 2, "rows", new JSONArray().put(1)), Collections.singletonList(Json.obj("version", "v2", "rows", new JSONArray().put(2)))); }
        catch (IllegalStateException e) { threw = true; }
        check(threw, "snapshot: versi berubah saat unduh → ditolak");
    }

    static void profile() {
        Profile d = Profile.defaults();
        check(d.powerDbm == 20 && d.writePowerDbm == 10 && !d.commissioned && d.triggerHold, "profil bawaan aman (belum commissioning)");
        check(d.isTrigger(293) && !d.isTrigger(4), "profil: kode pemicu bawaan C72 (belum terbukti) & tombol kembali bukan pemicu");
        Profile p = new Profile(Json.obj("rfid", Json.obj("power_dbm", 99, "session", 7), "trigger", Json.obj("keycodes", new JSONArray().put(500), "mode", "toggle")));
        check(p.powerDbm == 30 && p.session == 3 && p.isTrigger(500) && !p.triggerHold, "profil: nilai di luar rentang dibatasi; pemicu & mode dari ERP");
    }

    static void pin() {
        MemoryStore st = new MemoryStore();
        check(Pin.validate("12345") != null && Pin.validate("111111") != null && Pin.validate("123456") != null && Pin.validate("482913") == null, "PIN: aturan 6–12 angka, tidak trivial");
        st.set("pin.hash", Pin.hash("482913"));
        check(Pin.check(st, "482913", 1000) == null, "PIN: benar");
        for (int i = 0; i < 4; i++) Pin.check(st, "000000", 1000);
        check(Pin.check(st, "000000", 1000).contains("terkunci"), "PIN: 5 salah → terkunci");
        check(Pin.check(st, "482913", 2000).contains("terkunci") && Pin.check(st, "482913", 1000 + Pin.LOCK_MS + 1) == null, "PIN: terkunci 5 menit lalu pulih");
        check(!st.kv("pin.hash", "").contains("482913"), "PIN: tidak disimpan polos");
    }

    static void form() {
        RegistrationForm f = new RegistrationForm();
        List<String> e = f.validate(true, null);
        check(e.size() >= 4, "form Daftar Awal: bin, PT, produk, panjang, EPC wajib");
        f.binId = "b1"; f.ownerEntityId = "ent"; f.productId = "p1"; f.qty = "12,5"; f.unit = "yard"; f.grade = "b"; f.lot = " L1 ";
        check(f.validate(true, E1).isEmpty(), "form: lengkap → valid");
        JSONObject line = f.toLine("cl1", E1, true, "2026-11-09T00:00:00Z");
        check(line.getDouble("qty") == 12.5 && "B".equals(line.getString("grade")) && "L1".equals(line.getString("lot")) && line.getBoolean("written"),
                "form: baris batch (panjang, grade, lot, tertulis)");
        f.unrecognized = true; f.productId = ""; f.note = "ab"; f.qty = "";
        check(f.validate(false, null).size() == 1, "form: produk belum dikenali wajib keterangan ≥3 huruf");
        f.note = "motif bunga biru";
        check(f.validate(false, null).isEmpty() && f.toLine("c2", E2, false, "").getBoolean("unrecognized"), "form: belum dikenali tanpa panjang boleh");
        f.qty = "5"; f.oldRollNo = "OLD"; f.nextRoll();
        check(f.qty.isEmpty() && f.oldRollNo.isEmpty() && "b1".equals(f.binId) && "yard".equals(f.unit), "form: roll berikutnya — bin & satuan tetap");
    }

    static void locate() {
        check(LocateMeter.fromRssi(-80.0) == 0 && LocateMeter.fromRssi(-30.0) == 100 && LocateMeter.fromRssi(null) == 0, "cari: RSSI → 0–100");
        LocateMeter m = new LocateMeter(0.5, 1500);
        m.offer(80, true, 0);
        check(m.offer(40, true, 100) == 60 && m.value(2000) == 0, "cari: dihaluskan & turun ke 0 bila hilang");
        check(LocateMeter.beepIntervalMs(100) < LocateMeter.beepIntervalMs(10) && "Sangat dekat".equals(LocateMeter.label(90)), "cari: bunyi makin rapat & label teks");
        // K-RFID-13: penunjuk tidak jatuh ke "Tidak terbaca" sebelum tag hilang selama locate_hold_ms (bawaan 3000 ms).
        LocateMeter h = new LocateMeter(0.5, Profile.defaults().locateHoldMs);
        h.offer(80, true, 0);
        check(h.offer(0, false, 2000) == 80 && h.value(2900) == 80 && !"Tidak terbaca".equals(LocateMeter.label(h.value(2900)))
                && h.value(3100) == 0 && "Tidak terbaca".equals(LocateMeter.label(h.value(3100))),
                "cari: nilai ditahan selama locate_hold_ms (3000 ms) lalu baru 'Tidak terbaca'");
        check(new LocateMeter(0.5, 99999).holdMs() == 10000 && new LocateMeter(0.5, 10).holdMs() == 500, "cari: jeda tahan dibatasi 500–10000 ms");
    }

    // ── revisi radio C5 9 Des (spec §14, K-RFID-12/13/14) ───────────────────
    /** Profil {@code rfid} titik awal spec §14 (diubah pemilik 9 Des, d11e45b2: muat = Dekat, opname = Jauh). */
    static JSONObject specRfid() {
        return Json.obj("locate_power_dbm", 30, "locate_hold_ms", 3000, "range", Json.obj(
                "default", Json.obj("near", 14, "normal", 20, "far", 30, "default_preset", "normal"),
                "outbound_so", Json.obj("near", 8, "normal", 10, "far", 14, "default_preset", "near", "strong_rssi_dbm", -60),
                "outbound_sample", Json.obj("near", 8, "normal", 10, "far", 14, "default_preset", "near", "strong_rssi_dbm", -60),
                "cycle_count", Json.obj("near", 14, "normal", 20, "far", 30, "default_preset", "far")));
    }

    static void range() {
        RangeMode.Preset NEAR = RangeMode.Preset.NEAR, NORMAL = RangeMode.Preset.NORMAL, FAR = RangeMode.Preset.FAR;
        Profile p = new Profile(Json.obj("rfid", specRfid()));
        RangeMode so = p.range("outbound_so"), sample = p.range("outbound_sample");
        check(so.defaultPreset == NEAR && so.dbm(so.defaultPreset) == 8 && so.dbm(NORMAL) == 10 && so.dbm(FAR) == 14
                && Integer.valueOf(-60).equals(so.strongRssiDbm) && sample.defaultPreset == NEAR && sample.dbm(NEAR) == 8
                && Integer.valueOf(-60).equals(sample.strongRssiDbm),
                "jangkauan: cek muat (SO & sampel) → preset bawaan Dekat 8 dBm (Normal 10 · Jauh 14), ambang kuat −60");
        check("Jangkauan: Normal · 10 dBm".equals(so.text(NORMAL)) && "Jauh".equals(FAR.label) && "far".equals(FAR.code)
                && RangeMode.Preset.of("near") == NEAR && RangeMode.Preset.of("x") == null, "jangkauan: teks kecil preset + dBm, kode preset spec");
        RangeMode cc = p.range("cycle_count"), pa = p.range("putaway_in");
        check(cc.defaultPreset == FAR && cc.dbm(cc.defaultPreset) == 30, "jangkauan: opname → preset bawaan Jauh 30 dBm");
        check(pa.defaultPreset == NORMAL && pa.dbm(pa.defaultPreset) == 20 && pa.strongRssiDbm == null && "default".equals(pa.kind) && pa.dbm(FAR) == 30,
                "jangkauan: jenis tanpa baris sendiri memakai baris default (Normal 20 dBm, tanpa ambang)");
        Profile wild = new Profile(Json.obj("rfid", Json.obj("range", Json.obj(
                "outbound_so", Json.obj("near", 1, "far", 99, "default_preset", "sangat-jauh", "strong_rssi_dbm", -5),
                "print_verify", Json.obj("default_preset", "far")))));
        RangeMode w = wild.range("outbound_so"), sw = wild.range("outbound_sample");
        check(w.dbm(NEAR) == 5 && w.dbm(FAR) == 30 && w.dbm(NORMAL) == 20 && w.defaultPreset == NORMAL && Integer.valueOf(-30).equals(w.strongRssiDbm),
                "jangkauan: di luar batas dibatasi (5–30 dBm, ambang −90…−30), preset tak dikenal → bawaan baris default, nilai kosong dari baris default");
        check("default".equals(sw.kind) && sw.defaultPreset == NORMAL && sw.strongRssiDbm == null,
                "jangkauan: profil ERP ber-'range' tanpa baris jenis itu → baris default (spec)");
        RangeMode pv = wild.range("print_verify");
        check(pv.defaultPreset == FAR && pv.dbm(FAR) == 30 && pv.dbm(NEAR) == 14, "jangkauan: preset bawaan per jenis dari profil; baris default hilang → titik awal");
        Profile d = Profile.defaults();
        RangeMode dso = d.range("outbound_so"), dsa = d.range("outbound_sample"), dcc = d.range("cycle_count"), dti = d.range("transfer_in");
        check(dso.defaultPreset == NEAR && dso.dbm(NEAR) == 8 && Integer.valueOf(-60).equals(dso.strongRssiDbm)
                && dsa.defaultPreset == NEAR && dsa.dbm(NEAR) == 8 && Integer.valueOf(-60).equals(dsa.strongRssiDbm)
                && dcc.defaultPreset == FAR && dcc.dbm(FAR) == 30 && dti.defaultPreset == NORMAL && dti.dbm(NORMAL) == 20 && dti.dbm(FAR) == 30,
                "jangkauan: profil tanpa 'range' (ERP lama) → bawaan spec §14 (muat Dekat 8, opname Jauh 30, lainnya Normal 20)");
        check(d.locatePowerDbm == 30 && d.locateHoldMs == 3000, "cari roll: bawaan daya 30 dBm (maks. C5) & tahan 3000 ms");
        check(new Profile(Json.obj("rfid", Json.obj("locate_hold_ms", 99999))).locateHoldMs == 10000
                && new Profile(Json.obj("rfid", Json.obj("locate_hold_ms", 100))).locateHoldMs == 500, "cari roll: jeda tahan profil dibatasi 500–10000 ms");
    }

    static final String FW = "E2FFFFFFFFFFFFFFFFFF0072", FS = "E2FFFFFFFFFFFFFFFFFF0050", FN = "E2FFFFFFFFFFFFFFFFFF00AA";

    static ReadAggregator foreignReads() {
        ReadAggregator g = new ReadAggregator(10);
        g.offer(E1, null, "-55,00", 1, 1000);
        g.offer(FW, null, "-72,00", 2, 1000);
        g.offer(FS, null, "-50,00", 3, 1000);
        g.offer(FN, null, "N/A", 4, 1000);
        return g;
    }

    static void foreign() throws Exception {
        ReadAggregator g = foreignReads();
        ForeignReads f = new ForeignReads(-60);
        List<String> extras = Arrays.asList(FW, FS, FN), toSend = Arrays.asList(E1, FW, FS, FN);
        ForeignReads.Split s = f.split(extras, g);
        check(s.nearby.equals(Collections.singletonList(FW)) && s.strong.equals(Arrays.asList(FS, FN)) && s.excluded.isEmpty(),
                "asing: RSSI −72 (ambang −60) → roll di sekitar; −50 & tanpa RSSI → asing merah");
        check(f.sendable(toSend, s).equals(Arrays.asList(E1, FS, FN)), "asing: roll di sekitar tidak masuk bacaan kirim");
        JSONArray nb = f.nearbyJson(s, g);
        check(nb.length() == 1 && FW.equals(nb.getJSONObject(0).getString("epc")) && nb.getJSONObject(0).getDouble("rssi") == -72.0,
                "asing: roll di sekitar dikirim terpisah sebagai nearby_reads {epc, rssi}");
        check(new ForeignReads(null).split(extras, g).strong.size() == 3, "asing: tanpa ambang (bukan cek muat) → semua bacaan asing kuat");
        check(f.exclude(FS, -50.0, ForeignReads.OTHER, "  ", 5000) != null && f.exclude(FS, -50.0, "entah", "", 5000) != null
                && f.exclude(FS, -50.0, null, "", 5000) != null, "keluarkan: Lainnya wajib catatan; alasan kosong/tak dikenal ditolak");
        check(f.exclude(FS, -50.0, "misread", "", 5000) != null, "keluarkan: alasan lama 'Salah baca' tidak ada lagi (pemilik 9 Des)");
        check(f.exclude(FS, -50.0, ForeignReads.NEARBY, "", 5000) == null, "keluarkan: alasan 'Bacaan nyasar — roll di sekitar, tidak dimuat' diterima");
        ForeignReads.Split s2 = f.split(extras, g);
        check(s2.strong.equals(Collections.singletonList(FN)) && s2.excluded.equals(Collections.singletonList(FS))
                && f.sendable(toSend, s2).equals(Arrays.asList(E1, FN)), "keluarkan: bacaan keluar dari roll asing & dari bacaan kirim");
        JSONArray ex = f.excludedJson(s2);
        JSONObject x = ex.getJSONObject(0);
        check(ex.length() == 1 && FS.equals(x.getString("epc")) && "nearby".equals(x.getString("reason")) && x.getDouble("rssi") == -50.0
                && "".equals(x.getString("note")), "keluarkan: masuk excluded_reads {epc, rssi, reason, note}");
        check("Sudah dikeluarkan dari truk".equals(ForeignReads.label(ForeignReads.REMOVED))
                && "Bacaan nyasar — roll di sekitar, tidak dimuat".equals(ForeignReads.label(ForeignReads.NEARBY))
                && "Lainnya".equals(ForeignReads.label(ForeignReads.OTHER))
                && Arrays.asList(ForeignReads.REASONS).equals(Arrays.asList("removed", "nearby", "other")),
                "keluarkan: tiga alasan spec (removed / nearby / other) berlabel bahasa operator");
        check(f.exclude(FN, null, ForeignReads.REMOVED, "", 5100) == null && f.undo(FN) && f.split(extras, g).strong.equals(Collections.singletonList(FN)),
                "keluarkan: dibatalkan sebelum kirim → kembali jadi roll asing merah");
        StringBuilder longNote = new StringBuilder();
        for (int i = 0; i < 250; i++) longNote.append('x');
        check(f.exclude(FN, null, ForeignReads.OTHER, longNote.toString(), 5200) == null
                && f.get(FN).note.length() == ForeignReads.MAX_NOTE, "keluarkan: catatan Lainnya dipotong 200 huruf");
        ForeignReads.Split s3 = f.split(extras, g);
        JSONArray nb3 = f.nearbyJson(s3, g), ex3 = f.excludedJson(s3);
        check(f.unsent(s3) && nb3.length() == 1 && ex3.length() == 2, "bukti: roll di sekitar & yang dikeluarkan menunggu terkirim");
        f.markSent(nb3, ex3);
        check(!f.unsent(s3) && f.nearbyJson(s3, g).length() == 0 && f.excludedJson(s3).length() == 0 && f.excludedSent(FS) && !f.undo(FS),
                "bukti: yang sudah masuk antrean tidak dikirim ulang & tidak bisa dibatalkan");
        ForeignReads back = new ForeignReads(-60);
        back.restore(Json.parse(f.toJson().toString()));
        ForeignReads.Split sb = back.split(extras, g);
        check(sb.excluded.equals(s3.excluded) && sb.nearby.equals(s3.nearby) && !back.unsent(sb) && ForeignReads.OTHER.equals(back.get(FN).reason),
                "keluarkan: tersimpan di draf tahan-mati (alasan & status terkirim)");
        ForeignReads many = new ForeignReads(-60);
        for (int i = 0; i < ForeignReads.MAX_EXCLUDED; i++) many.exclude(String.format("E2FFFFFFFFFFFFFFFFFF%04X", i), -40.0, ForeignReads.REMOVED, "", 1);
        check(many.exclude("E2FFFFFFFFFFFFFFFFFFFFFF", -40.0, ForeignReads.REMOVED, "", 1) != null, "keluarkan: maks. 50 bacaan per pindai");
        f.clear();
        check(f.split(extras, g).excluded.isEmpty() && f.unsent(f.split(extras, g)), "keluarkan: Ulangi pindai / sesi baru mengosongkan");
        // Ulasan T22 #1: terkirim sebagai "roll di sekitar", lalu sinyalnya naik di atas ambang (merah) → tetap boleh
        // dikeluarkan (dulu ditolak "Bacaan ini sudah terkirim." karena satu himpunan 'terkirim' untuk dua jenis bukti).
        ReadAggregator up = new ReadAggregator(10);
        up.offer(FW, null, "-72,00", 1, 1000);
        ForeignReads fu = new ForeignReads(-60);
        List<String> one = Collections.singletonList(FW);
        ForeignReads.Split w1 = fu.split(one, up);
        JSONArray nb1 = fu.nearbyJson(w1, up);
        fu.markSent(nb1, new JSONArray());
        check(w1.nearby.equals(one) && nb1.length() == 1 && !fu.unsent(fu.split(one, up)), "bukti: roll di sekitar masuk antrean sebagai nearby_reads");
        up.offer(FW, null, "-55,00", 2, 1100);
        ForeignReads.Split w2 = fu.split(one, up);
        check(w2.strong.equals(one) && fu.exclude(FW, -55.0, ForeignReads.REMOVED, "", 1200) == null, "keluarkan: roll yang terkirim sebagai 'di sekitar' lalu jadi merah tetap bisa dikeluarkan");
        ForeignReads.Split w3 = fu.split(one, up);
        JSONArray ex3b = fu.excludedJson(w3);
        check(w3.excluded.equals(one) && ex3b.length() == 1 && FW.equals(ex3b.getJSONObject(0).getString("epc")) && fu.unsent(w3)
                && fu.nearbyJson(w3, up).length() == 0 && !fu.excludedSent(FW), "keluarkan: lalu masuk excluded_reads (bukti di sekitar tidak dikirim ulang)");
        ForeignReads round = new ForeignReads(-60);
        round.restore(Json.parse(fu.toJson().toString()));
        check(round.unsent(round.split(one, up)) && round.exclude(FW, -55.0, ForeignReads.REMOVED, "", 1300) == null,
                "keluarkan: status 'terkirim' per jenis bukti ikut draf tahan-mati");
        ForeignReads legacy = new ForeignReads(-60);
        legacy.restore(Json.obj("excluded", new JSONArray().put(Json.obj("epc", FS, "reason", "removed", "note", "")),
                "sent", new JSONArray().put(FS).put(FW)));
        check(legacy.excludedSent(FS) && !legacy.unsent(legacy.split(Arrays.asList(FW, FS), g)), "keluarkan: draf lama berkunci 'sent' dibaca untuk kedua jenis bukti");
    }

    /**
     * Ulasan akhir I1: profil ERP yang diambil ulang selagi layar pindai di belakang (mis. saat Cari roll) berlaku begitu
     * operator kembali — layar menghitung ulang daya & ambang dari profil SAAT INI di onResume, preset operator tetap.
     * Ulasan akhir I3a: pemilahan kuat/lemah & "Keluarkan" hanya bila profil ERP membawa {@code rfid.range}.
     */
    static void scanRange() {
        RangeMode.Preset NEAR = RangeMode.Preset.NEAR, NORMAL = RangeMode.Preset.NORMAL, FAR = RangeMode.Preset.FAR;
        ScanRange sr = new ScanRange(new Profile(Json.obj("rfid", specRfid())), "outbound_so", true);
        check(sr.preset() == NEAR && sr.dbm() == 8 && Integer.valueOf(-60).equals(sr.threshold()) && sr.evidence()
                && "Jangkauan: Dekat · 8 dBm".equals(sr.text()), "layar pindai: cek muat dari profil ERP → Dekat 8 dBm, ambang −60, Keluarkan tersedia");
        sr.choose(NORMAL);
        check(sr.preset() == NORMAL && sr.dbm() == 10 && sr.dbm(FAR) == 14, "layar pindai: operator memilih Normal → 10 dBm");
        JSONObject rf = specRfid();
        rf.getJSONObject("range").put("outbound_so", Json.obj("near", 6, "normal", 12, "far", 16, "default_preset", "far", "strong_rssi_dbm", -70));
        Profile baru = new Profile(Json.obj("rfid", rf));
        check(sr.sync(baru) && sr.preset() == NORMAL && sr.dbm() == 12 && Integer.valueOf(-70).equals(sr.threshold()),
                "layar pindai: profil berganti saat layar dijeda → saat kembali daya & ambang mengikuti profil baru, preset operator tetap");
        check(!sr.sync(baru) && sr.dbm() == 12, "layar pindai: profil sama saat kembali → daya tidak dipasang ulang");
        rf.getJSONObject("range").getJSONObject("outbound_so").put("strong_rssi_dbm", -66);
        check(!sr.sync(new Profile(Json.obj("rfid", rf))) && Integer.valueOf(-66).equals(sr.threshold()),
                "layar pindai: hanya ambang berubah → ambang baru dipakai tanpa memasang ulang daya");
        ScanRange lama = new ScanRange(Profile.defaults(), "outbound_so", true);
        check(lama.preset() == NEAR && lama.dbm() == 8 && lama.threshold() == null && !lama.evidence(),
                "ERP lama (profil tanpa rfid.range): semua roll asing merah, tanpa Keluarkan; preset tetap titik awal spec");
        check(sr.sync(Profile.defaults()) && sr.threshold() == null && !sr.evidence() && sr.preset() == NORMAL && sr.dbm() == 10,
                "layar pindai: profil baru tanpa rfid.range → bukti radio dimatikan saat kembali");
        ScanRange opn = new ScanRange(new Profile(Json.obj("rfid", specRfid())), "cycle_count", false);
        check(opn.preset() == FAR && opn.dbm() == 30 && opn.threshold() == null && !opn.evidence(), "opname: Jauh 30 dBm, tanpa ambang & tanpa Keluarkan");
    }

    /** Ulasan akhir I3a/I3b: bukti cek muat tidak bisa hilang diam-diam (ERP lama, atau bukti ditolak ERP per butir). */
    static void evidence() throws Exception {
        ReadAggregator g = foreignReads();
        List<String> extras = Arrays.asList(FW, FS, FN), toSend = Arrays.asList(E1, FW, FS, FN);
        // I3a — ERP tanpa rfid.range: perilaku lama; keluarkan lama di draf tidak berlaku (tidak ada "Tercatat di ERP").
        ForeignReads old = new ForeignReads(null);
        old.restore(Json.obj("excluded", new JSONArray().put(Json.obj("epc", FS, "reason", "removed", "note", "")),
                "sent_excluded", new JSONArray().put(FS)));
        old.evidence(false);
        ForeignReads.Split so = old.split(extras, g);
        check(!old.evidence() && so.strong.equals(extras) && so.excluded.isEmpty() && old.sendable(toSend, so).equals(toSend)
                && old.excludedJson(so).length() == 0 && old.nearbyJson(so, g).length() == 0,
                "ERP lama: semua roll asing merah & dikirim sebagai bacaan, tanpa bukti dikeluarkan / di sekitar");
        check(old.exclude(FN, null, ForeignReads.REMOVED, "", 1) != null && old.get(FN) == null, "ERP lama: Keluarkan ditolak");
        // Catatan 'Lainnya' hanya spasi tak-terputus: ditolak di alat (sama dengan str.strip() server).
        ForeignReads f = new ForeignReads(-60);
        check(f.exclude(FS, -50.0, ForeignReads.OTHER, "    ", 1) != null, "keluarkan: catatan Lainnya hanya spasi tak-terputus ditolak");
        check(f.exclude(FS, -50.0, ForeignReads.OTHER, " Tag rusak　", 1) == null && "Tag rusak".equals(f.get(FS).note),
                "keluarkan: spasi tak-terputus di tepi catatan dibuang");
        // I3b — ERP membuang butir bukti yang tidak sah → peringatan, TIDAK ditandai terkirim.
        ForeignReads.Split s = f.split(extras, g);
        JSONArray nb = f.nearbyJson(s, g), ex = f.excludedJson(s);
        f.markSent(nb, ex);
        JSONObject res = Json.obj("status", "accepted", "items", new JSONArray(), "evidence_rejected", new JSONArray()
                .put(Json.obj("field", "excluded_reads", "index", 0, "epc", FS, "message", "Catatan harus teks, maks. 200 karakter."))
                .put(Json.obj("field", "nearby_reads", "index", 0, "epc", FW, "message", "rssi harus angka (dBm)."))
                .put(Json.obj("field", "nearby_reads", "index", 1, "epc", "", "message", "EPC wajib diisi.")));
        JSONArray rj = ForeignReads.rejectedOf(res);
        check(rj.length() == 3 && ForeignReads.rejectedOf(Json.obj("status", "accepted")).length() == 0, "bukti ditolak: dibaca dari jawaban batch");
        String draft = Json.obj("tags", new JSONArray(), "foreign", f.toJson()).toString();
        check(f.unmarkRejected(rj) == 2 && !f.excludedSent(FS) && f.unsent(f.split(extras, g))
                && "Catatan harus teks, maks. 200 karakter.".equals(f.rejectedNote(FS)) && f.rejectedNote(FN) == null,
                "bukti ditolak: tidak ditandai terkirim (dikeluarkan & di sekitar), alasan penolakan tersimpan per bacaan");
        // DS-FR4 (ulasan ulang N1/M1): pengecualian yang ditolak ERP kembali MERAH (dihitung roll asing) dengan tombol
        // Keluarkan — bukan baris "dikeluarkan" yang menunggu butir tidak sah yang sama dikirim ulang saat Selesaikan.
        ForeignReads.Split sr = f.split(extras, g);
        check(sr.strong.contains(FS) && !sr.excluded.contains(FS) && f.get(FS) == null && f.excludedJson(sr).length() == 0
                && f.sendable(toSend, sr).contains(FS) && f.nearbyJson(sr, g).length() == 1 && f.rejectedExclusions() == 1,
                "pengecualian ditolak: kembali merah & belum terkirim (Keluarkan lagi), butir yang sama tidak dikirim ulang; di sekitar ikut kiriman berikutnya");
        String text = ForeignReads.rejectedText(rj);
        check(text.startsWith("ERP menolak 3 bukti cek muat") && text.contains("Catatan harus teks") && text.contains("tidak tercatat")
                && text.contains("Keluarkan lagi"), "bukti ditolak: teks peringatan operator — " + text);
        ForeignReads fromDraft = new ForeignReads(-60);
        fromDraft.restore(Json.parse(ForeignReads.unmarkDraft(draft, rj)).optJSONObject("foreign"));
        check(!fromDraft.excludedSent(FS) && fromDraft.get(FS) == null && fromDraft.rejectedExclusions() == 1
                && fromDraft.unsent(fromDraft.split(extras, g)) && fromDraft.rejectedNote(FS) != null
                && Json.parse(ForeignReads.unmarkDraft(draft, rj)).has("tags") && ForeignReads.unmarkDraft("", rj).isEmpty(),
                "bukti ditolak saat layar tertutup: draf tersimpan ikut diperbarui (merah lagi, tidak tampil 'Tercatat di ERP')");
        check(f.exclude(FS, -50.0, ForeignReads.REMOVED, "", 2) == null && f.rejectedNote(FS) == null && f.rejectedExclusions() == 0
                && f.split(extras, g).excluded.contains(FS) && f.excludedJson(f.split(extras, g)).length() == 1,
                "pengecualian ditolak: dikeluarkan lagi dengan alasan sah → bukti baru ikut kiriman berikutnya, tidak lagi dihitung ditolak");
    }

    static String draftOf(ForeignReads f) {
        return Json.obj("tags", new JSONArray(), "labels", new JSONArray(), "foreign", f.toJson()).toString();
    }

    /**
     * DS-FR4 (ulasan ulang N1): penolakan tiba saat layar pindai DIJEDA (Cari roll, layar mati, Home) — dulu pendengar
     * sinkron lepas, App hanya memperbarui draf tersimpan, memori layar tetap "Tercatat di ERP" dan simpan draf berikutnya
     * menimpa koreksi. Kini kotak per dokumen dikuras saat layar kembali.
     */
    static void pausedRejection() throws Exception {
        ReadAggregator g = foreignReads();
        List<String> extras = Arrays.asList(FW, FS, FN);
        MemoryStore st = new MemoryStore();
        String kind = "outbound_so", doc = "so1~wh1", dk = "draft." + kind + "." + doc;
        ForeignReads screen = new ForeignReads(-60);                  // memori layar pindai yang masih hidup
        screen.exclude(FS, -50.0, ForeignReads.REMOVED, "", 1);
        ForeignReads.Split s = screen.split(extras, g);
        screen.markSent(screen.nearbyJson(s, g), screen.excludedJson(s));   // Kirim saat offline → antrean
        st.set(dk, draftOf(screen));                                       // onPause: draf dari memori
        JSONArray rj = new JSONArray().put(Json.obj("field", "excluded_reads", "index", 0, "epc", FS, "reason", "removed",
                "note", "", "message", "Alasan harus removed, nearby, atau other."));
        RejectedInbox.park(st, kind, doc, rj);                              // jawaban batch tiba, layar dijeda (kait App)
        ForeignReads stored = new ForeignReads(-60);
        stored.restore(Json.parse(st.kv(dk, "")).optJSONObject("foreign"));
        check(screen.excludedSent(FS) && !stored.excludedSent(FS) && stored.get(FS) == null,
                "layar dijeda: draf tersimpan diperbarui, memori layar masih 'Tercatat di ERP'");
        JSONArray got = RejectedInbox.drain(st, kind, doc);                // onResume
        check(got.length() == 1 && FS.equals(Json.str(got.optJSONObject(0), "epc")) && RejectedInbox.drain(st, kind, doc).length() == 0,
                "layar kembali: penolakan tertunda dikuras sekali (peringatan sekali)");
        check(screen.unmarkRejected(got) == 1, "layar kembali: penolakan diterapkan ke memori layar");
        ForeignReads.Split s2 = screen.split(extras, g);
        check(s2.strong.contains(FS) && !screen.excludedSent(FS) && screen.get(FS) == null && screen.rejectedExclusions() == 1
                && "Alasan harus removed, nearby, atau other.".equals(screen.rejectedExclusionNote(FS)),
                "layar kembali: baris itu merah lagi dengan alasan penolakan ERP (bukan 'Tercatat di ERP')");
        ForeignReads nb = new ForeignReads(-60);   // penolakan bukti "di sekitar" bukan pengecualian yang ditolak
        nb.markSent(new JSONArray().put(Json.obj("epc", FW)), new JSONArray());
        nb.unmarkRejected(new JSONArray().put(Json.obj("field", "nearby_reads", "epc", FW, "message", "rssi harus angka (dBm).")));
        check(nb.rejectedNote(FW) != null && nb.rejectedExclusionNote(FW) == null && nb.rejectedExclusions() == 0,
                "penolakan bukti di sekitar: bukan pengecualian yang ditolak (tidak disebut di baris merah / dialog Selesaikan)");
        st.set(dk, draftOf(screen));                                       // saveDraft sesudah koreksi
        ForeignReads reopened = new ForeignReads(-60);
        reopened.restore(Json.parse(st.kv(dk, "")).optJSONObject("foreign"));
        check(!reopened.excludedSent(FS) && reopened.get(FS) == null && reopened.rejectedExclusions() == 1,
                "layar kembali: draf yang disimpan sesudahnya benar (koreksi tidak tertimpa)");
        check(screen.exclude(FS, -50.0, ForeignReads.NEARBY, "", 2) == null && screen.excludedJson(screen.split(extras, g)).length() == 1,
                "layar kembali: Keluarkan tersedia lagi → bukti baru ikut kiriman berikutnya");
        RejectedInbox.park(st, kind, "so2~wh1", rj);                        // dokumen lain, tanpa draf
        check(RejectedInbox.drain(st, kind, doc).length() == 0 && st.kv("draft." + kind + ".so2~wh1", "").isEmpty()
                && RejectedInbox.drain(st, kind, "so2~wh1").length() == 1, "kotak penolakan per dokumen; dokumen tanpa draf tetap tercatat");
        RejectedInbox.park(st, kind, doc, new JSONArray());
        check(RejectedInbox.drain(st, kind, doc).length() == 0, "jawaban tanpa penolakan: kotak tetap kosong");
    }

    /**
     * DS-FR4 (ulasan ulang M1): dialog Selesaikan menyebut pengecualian yang ditolak ERP → TIDAK BERSIH (ERP menghitungnya
     * roll asing); diingat walau Ulangi pindai (sesi ERP tetap menghitungnya), dibuang saat sesi baru. Draf f47b8e27 dibaca.
     */
    static void rejectedComplete() {
        String bersih = ForeignReads.completeSummary(0, 0, 0), ditolak = ForeignReads.completeSummary(0, 0, 1);
        check(bersih.contains("BERSIH") && !bersih.contains("TIDAK BERSIH") && ditolak.contains("TIDAK BERSIH")
                && ditolak.contains("1 pengecualian ditolak ERP") && ditolak.contains("roll asing"),
                "Selesaikan: pengecualian ditolak ERP disebut & hasil TIDAK BERSIH — " + ditolak.trim());
        String lama = ForeignReads.completeSummary(2, 1, 0);
        check(lama.contains("TIDAK BERSIH") && lama.contains("• 2 roll belum terbaca") && lama.contains("• 1 roll asing")
                && !lama.contains("ditolak"), "Selesaikan: tanpa penolakan teks lama tetap");
        ForeignReads f = new ForeignReads(-60);
        f.exclude(FS, -50.0, ForeignReads.REMOVED, "", 1);
        JSONArray ex = f.excludedJson(f.split(Arrays.asList(FS), foreignReads()));
        f.markSent(new JSONArray(), ex);
        f.unmarkRejected(new JSONArray().put(Json.obj("field", "excluded_reads", "epc", FS, "message", "Ditolak.")));
        f.clearReads();
        check(f.rejectedExclusions() == 1 && "Ditolak.".equals(f.rejectedNote(FS)) && f.get(FS) == null,
                "Ulangi pindai: pengecualian yang ditolak ERP tetap diingat (sesi ERP masih menghitungnya)");
        f.clear();
        check(f.rejectedExclusions() == 0 && f.rejectedNote(FS) == null, "sesi baru: pengecualian yang ditolak dibuang");
        ForeignReads v3 = new ForeignReads(-60);   // draf f47b8e27: tetap "dikeluarkan" + pesan penolakan
        v3.restore(Json.obj("excluded", new JSONArray().put(Json.obj("epc", FS, "reason", "removed", "note", "")),
                "sent_nearby", new JSONArray(), "sent_excluded", new JSONArray(), "rejected", Json.obj(FS, "Ditolak.")));
        check(v3.get(FS) == null && v3.rejectedExclusions() == 1 && "Ditolak.".equals(v3.rejectedNote(FS)),
                "draf versi sebelumnya: pengecualian yang ditolak dibaca sebagai merah lagi");
    }

    /** Ulasan T22 (putusan koordinator): profil ERP "Radio C5" sampai ke alat tanpa provisioning ulang / tombol ber-PIN. */
    static void profileRefresh() {
        check(ProfileRefresh.MAX_AGE_MS == 60_000, "profil: batas umur ambil ulang = 60 dtk (konstanta bernama)");
        ProfileRefresh r = new ProfileRefresh();
        check(r.begin(1_000, false), "profil: belum pernah diambil → ambil");
        check(!r.begin(1_000, false) && !r.begin(1_000, true), "profil: sedang mengambil → tidak dobel (juga yang dipaksa)");
        r.end(2_000, true);
        check(!r.begin(2_000 + 60_000, false) && r.begin(2_000 + 60_001, false), "profil: layar dibuka ≤ 60 dtk sesudah ambil → tidak; > 60 dtk → ambil");
        r.end(70_000, false);
        check(r.begin(70_001, false), "profil: ambil gagal → stempel lama tetap → dicoba lagi saat layar dibuka");
        r.end(80_000, true);
        check(!r.begin(80_500, false) && r.begin(80_500, true), "profil: mulai aplikasi / sesudah login (paksa) → ambil walau baru");
        r.end(81_000, true);
        check(r.begin(500, false), "profil: jam mundur (boot ulang) → dianggap basi → ambil");
        String old = Json.obj("device", Json.obj("code", "C5-1"), "profile", Json.obj("rfid", Json.obj("power_dbm", 20, "session", 0))).toString();
        check(!ProfileRefresh.changed(old, Json.obj("profile", Json.obj("rfid", Json.obj("session", 0, "power_dbm", 20)), "device", Json.obj("code", "C5-1", "last_seen", "x")))
                && ProfileRefresh.changed(old, Json.obj("profile", Json.obj("rfid", Json.obj("power_dbm", 20, "session", 1))))
                && ProfileRefresh.changed("", Json.obj("profile", new JSONObject())),
                "profil: diterapkan hanya bila isi profil berubah (urutan kunci & data perangkat lain diabaikan)");
    }

    static Snapshot loadSnap(String sessionId) {
        JSONArray rows = new JSONArray()
                .put(Json.obj("roll_id", "r1", "roll_no", "RL-1", "epc", E1, "state", "pending"))
                .put(Json.obj("roll_id", "r2", "roll_no", "RL-2", "epc", E2, "state", "pending"))
                .put(Json.obj("roll_id", "r3", "roll_no", "RL-3", "epc", E3, "state", "pending"));
        return new Snapshot(Json.obj("kind", "outbound_so", "doc_id", "so1~wh1", "number", "SO-1", "version", "v1", "rows", rows,
                "session_id", sessionId, "needs_start", false, "snapshot_at", Json.now(), "labels_allowed", true));
    }

    static void batchRadio() throws Exception {
        ReadAggregator g = foreignReads();
        ForeignReads f = new ForeignReads(-60);
        List<String> extras = Arrays.asList(FW, FS, FN), toSend = Arrays.asList(E1, FW, FS, FN);
        f.exclude(FS, -50.0, ForeignReads.NEARBY, "", 5000);
        ForeignReads.Split s = f.split(extras, g);
        Outbox.Who who = new Outbox.Who("u1", "op1");
        Outbox.Radio radio = new Outbox.Radio("normal", 10, f.excludedJson(s), f.nearbyJson(s, g));
        OutboxItem it = Outbox.batch(loadSnap("rvs1"), g.snapshot(), new java.util.LinkedHashSet<>(f.sendable(toSend, s)),
                Collections.<String>emptyList(), "", "", false, who, null, 1000, 0, 0, radio);
        JSONObject b = Json.parse(it.body);
        JSONArray reads = b.getJSONArray("reads");
        check("normal".equals(b.getString("range_preset")) && b.getInt("power_dbm") == 10 && reads.length() == 2
                && E1.equals(reads.getJSONObject(0).getString("epc")) && FN.equals(reads.getJSONObject(1).getString("epc"))
                && FS.equals(b.getJSONArray("excluded_reads").getJSONObject(0).getString("epc"))
                && FW.equals(b.getJSONArray("nearby_reads").getJSONObject(0).getString("epc")),
                "batch: preset & daya ikut; dikeluarkan → excluded_reads, di sekitar → nearby_reads, keduanya bukan bacaan");
        check(it.label.contains("1 dikeluarkan") && it.label.contains("1 di sekitar"), "batch: label antrean menyebut bacaan dikeluarkan & di sekitar — " + it.label);
        JSONObject old = Json.parse(Outbox.batch(loadSnap("rvs1"), g.snapshot(), Collections.singleton(E1), Collections.<String>emptyList(), "", "",
                false, who, null, 1000, 0, 0).body);
        check(!old.has("range_preset") && !old.has("power_dbm") && !old.has("excluded_reads") && !old.has("nearby_reads"),
                "batch tanpa data radio = isi lama persis (aplikasi/server lama tetap jalan)");
        JSONObject ev = Json.parse(Outbox.batch(loadSnap("rvs1"), g.snapshot(), Collections.<String>emptySet(), Collections.<String>emptyList(), "", "",
                false, who, null, 1000, 0, 0, new Outbox.Radio("near", 8, f.excludedJson(s), new JSONArray())).body);
        check(ev.getJSONArray("reads").length() == 0 && ev.getJSONArray("excluded_reads").length() == 1 && !ev.has("nearby_reads"),
                "batch bukti saja (sebelum Selesaikan): tanpa bacaan, hanya excluded_reads");
    }

    static void lastScan() {
        Snapshot open = loadSnap("rvs1");
        Snapshot done = new Snapshot(Json.obj("kind", "outbound_so", "doc_id", "so1~wh1", "number", "SO-1", "needs_start", true,
                "rows", new JSONArray(), "last_result", Json.obj("result", "with_issues", "matched", 2, "expected", 3, "missing", 1, "extra", 1,
                        "checked_at", "2026-12-09T04:25:00Z")));
        DocMatcher.Local l = new DocMatcher.Local();
        l.acked.add(E1);
        l.acked.add(E2);
        l.acked.add(EX);
        List<String> reads = Arrays.asList(E1, E2, EX), none = Collections.emptyList();
        DocMatcher.Result bug = DocMatcher.match(done, reads, none, l);
        check(bug.expected == 0 && bug.extra.size() == 3, "penghitung (uji alat 9 Des): daftar kosong sesudah selesai → semua bacaan jadi asing");
        Snapshot kept = LastScan.keep(null, open, done);
        check(kept == open && LastScan.basis(done, kept) == open && LastScan.finished(done) && !LastScan.finished(open),
                "penghitung: sesudah selesai, dasar hitungan = daftar sesi terakhir");
        DocMatcher.Result r = DocMatcher.match(LastScan.basis(done, kept), reads, none, l);
        LastScan.Tally t = LastScan.tally(done, kept, r, r.extra.size());
        check(t.expected == 3 && t.read == 2 && t.missing == 1 && t.foreign == 1 && t.finished && "2 cocok · 1 kurang · 1 asing".equals(t.text()),
                "penghitung: sesudah TIDAK BERSIH = hasil pindaian terakhir (2 cocok · 1 kurang · 1 asing)");
        LastScan.Tally t2 = LastScan.tally(done, null, DocMatcher.match(done, none, none, l), 0);
        check(t2.expected == 3 && t2.read == 2 && t2.missing == 1 && t2.foreign == 1 && t2.finished,
                "penghitung: dibuka ulang tanpa daftar tersimpan → angka hasil terakhir dari ERP (last_result)");
        Snapshot again = loadSnap("rvs2");
        check(LastScan.keep(kept, done, again) == null && LastScan.basis(again, null) == again && LastScan.keep(kept, null, done) == kept,
                "penghitung: sesi baru (Ulang cek muat) → hitungan berjalan lagi; muat ulang sesudah selesai → dasar tetap");
        Snapshot fresh = new Snapshot(Json.obj("kind", "outbound_so", "doc_id", "so2~wh1", "needs_start", true, "rows", new JSONArray()));
        LastScan.Tally t3 = LastScan.tally(fresh, null, DocMatcher.match(fresh, none, none, null), 0);
        check(LastScan.keep(null, null, fresh) == null && t3.expected == 0 && !t3.finished, "penghitung: dokumen belum dimulai → nol, bukan 'hasil terakhir'");
    }

    static void errors() {
        check(ErrorPolicy.classify(0, "NETWORK", true) == ErrorPolicy.Action.RETRY, "galat: jaringan → ulang");
        check(ErrorPolicy.classify(401, "", null) == ErrorPolicy.Action.LOGIN_REQUIRED, "galat: 401 sesi → login ulang");
        check(ErrorPolicy.classify(401, "DEVICE_KEY_INVALID", false) == ErrorPolicy.Action.DEVICE_BLOCKED, "galat: device key → perangkat diblokir");
        check(ErrorPolicy.classify(409, "IDEMPOTENCY_CONFLICT", false) == ErrorPolicy.Action.IDEMPOTENCY, "galat: isi berubah → peninjauan");
        check(ErrorPolicy.classify(409, "REQUEST_IN_PROGRESS", true) == ErrorPolicy.Action.RETRY, "galat: sedang diproses → ulang");
        check(ErrorPolicy.classify(403, "SCOPE_DENIED", false) == ErrorPolicy.Action.REJECTED, "galat: di luar cakupan → ditolak, tidak diulang");
        check(ErrorPolicy.backoffMs(1, 300000, 0, 0.5) == 2000 && ErrorPolicy.backoffMs(20, 300000, 0, 0.5) == 300000, "galat: backoff 2 dtk → maks");
        check(ErrorPolicy.backoffMs(1, 300000, 9000, 0) == 9000, "galat: Retry-After dihormati");
    }

    static void clock() {
        long[] mono = {1000};
        ClockSync c = new ClockSync(new ClockSync.Source() { public long mono() { return mono[0]; } public long deviceWall() { return 5_000; } }, 5000, 60000);
        check(!c.everSynced() && c.offsetMs() == 0, "jam: belum sinkron");
        c.offer(1_000_000, 1000, 1200);
        mono[0] = 1100;
        check(c.everSynced() && c.wallAt(1100) == 1_000_000 && c.offsetMs() == 1_000_000 - 5_000, "jam: koreksi setengah RTT & selisih jam perangkat");
    }

    // ── GRG Task 7: Kirim makloon (spec greige keluar per yard §8) ──────────
    /** Jenis tugas baru {@code outbound_makloon}: alur cek muat (Selesaikan, tidak memutasi saat kirim), radio = baris muat. */
    static void makloonKind() {
        TaskKind k = TaskKind.of("outbound_makloon");
        check(k == TaskKind.OUTBOUND_MAKLOON && k.flow == TaskKind.Flow.BULK && "Keluar · Makloon".equals(k.label),
                "makloon: kode outbound_makloon → OUTBOUND_MAKLOON (alur BULK, label server)");
        check(k.needsComplete && !k.mutatesOnSend && k.simulationAllowed() && "KIRIM HASIL PINDAI".equals(k.sendLabel()),
                "makloon: butuh Selesaikan, kirim tidak memindah stok (bukti saja)");
        check("makloon-orders".equals(TaskKind.liveTopic("outbound_makloon")), "makloon: topik seketika makloon-orders");
        check(Arrays.asList(LiveClient.HANDHELD_TOPICS.split(",")).contains("makloon-orders"), "makloon: C5 berlangganan makloon-orders");
        check(TaskKind.values()[TaskKind.OUTBOUND_SAMPLE.ordinal() + 1] == TaskKind.OUTBOUND_MAKLOON, "makloon: ubin sesudah Keluar · Sampel");
        RangeMode r = RangeMode.of(null, "outbound_makloon", 5, 30);
        check("outbound_makloon".equals(r.kind) && r.near == 8 && r.normal == 10 && r.far == 14 && r.defaultPreset == RangeMode.Preset.NEAR
                && Integer.valueOf(-60).equals(r.strongRssiDbm), "makloon: bawaan radio = baris muat (Dekat 8 · Normal 10 · Jauh 14, ambang −60)");
        ScanRange sr = new ScanRange(Profile.defaults(), "outbound_makloon", true);
        check(sr.preset() == RangeMode.Preset.NEAR && sr.dbm() == 8 && !sr.evidence(), "makloon: profil tanpa rfid.range → Dekat 8 dBm, tanpa bukti radio");
        RangeMode so = RangeMode.of(null, "outbound_so", 5, 30);
        check(TaskKind.of("outbound_so") == TaskKind.OUTBOUND_SO && "outbound".equals(TaskKind.liveTopic("outbound_so"))
                && TaskKind.OUTBOUND_SO.needsComplete && !TaskKind.OUTBOUND_SO.mutatesOnSend && so.near == 8 && so.defaultPreset == RangeMode.Preset.NEAR
                && Integer.valueOf(-60).equals(so.strongRssiDbm), "makloon: jenis lama outbound_so tidak berubah");
    }

    static final String E4 = "E2000000000000000000AAA4";

    /** Snapshot daftar kirim: target 600 yard ±3 % (582–618), roll 250/180/170/130. */
    static Snapshot makloonSnap(String e4State, boolean gate) {
        JSONArray rows = new JSONArray()
                .put(Json.obj("roll_id", "r1", "roll_no", "RG-1", "epc", E1, "state", "pending", "qty", 250.0, "unit", "yard"))
                .put(Json.obj("roll_id", "r2", "roll_no", "RG-2", "epc", E2, "state", "pending", "qty", 180.0, "unit", "yard"))
                .put(Json.obj("roll_id", "r3", "roll_no", "RG-3", "epc", E3, "state", "pending", "qty", 170.0, "unit", "yard"))
                .put(Json.obj("roll_id", "r4", "roll_no", "RG-4", "epc", E4, "state", e4State, "qty", 130.0, "unit", "yard"));
        return new Snapshot(Json.obj("kind", "outbound_makloon", "doc_id", "mip_1", "number", "KSC/MKO-00001/L1", "version", "v1",
                "rows", rows, "session_id", "rvs_1", "needs_start", false, "snapshot_at", Json.now(), "labels_allowed", false,
                "makloon", Json.obj("target_qty", 600.0, "unit", "yard", "toleransi_pct", 3.0, "batas_bawah", 582.0, "batas_atas", 618.0,
                        "mitra", "Pencelup", "mko_number", "KSC/MKO-00001", "step_seq", 1, "plan_status", "loading", "gerbang_out", gate,
                        "last_check", null)));
    }

    static java.util.Set<String> set(String... e) { return new java.util.LinkedHashSet<>(Arrays.asList(e)); }

    /** Kartu target (terpindai vs target SPK & batas toleransi), teks hasil & roll bukan daftar (spec §8.2). */
    static void loadTarget() {
        Snapshot s = makloonSnap("done", false);
        LoadTarget t = LoadTarget.of(s.raw);
        check(t != null && t.target == 600 && t.lo == 582 && t.hi == 618 && t.tolPct == 3 && "yard".equals(t.unit) && !t.gerbangOut && t.lastCheck == null,
                "target: blok makloon dibaca (600 yard ±3 % → 582–618)");
        // 250 + 180 (terpindai lokal) + 130 (E4 sudah done di server) = 560 < 582
        check(t.total(s, set(E1, E2)) == 560 && t.count(s, set(E1, E2)) == 3 && t.status(560) == LoadTarget.Status.KURANG,
                "target: terpindai E1+E2 + E4 done = 560 yard (3 roll) → KURANG");
        // 250 + 180 + 170 + 130 = 730 > 618
        check(t.total(s, set(E1, E2, E3)) == 730 && t.count(s, set(E1, E2, E3)) == 4 && t.status(730) == LoadTarget.Status.LEBIH,
                "target: semua terbaca = 730 yard → LEBIH");
        Snapshot p = makloonSnap("pending", false);
        // 250 + 180 + 170 = 600; E4 pending tidak dihitung
        check(t.total(p, set(E1, E2, E3)) == 600 && t.count(p, set(E1, E2, E3)) == 3 && t.status(600) == LoadTarget.Status.PAS,
                "target: E4 pending → 600 yard → PAS");
        check(t.total(p, set(EX)) == 0 && t.count(p, set()) == 0, "target: roll asing / belum terbaca tidak dihitung");
        check(t.status(581.996) == LoadTarget.Status.PAS && t.status(581.99) == LoadTarget.Status.KURANG
                && t.status(618.004) == LoadTarget.Status.PAS && t.status(618.01) == LoadTarget.Status.LEBIH && t.status(582) == LoadTarget.Status.PAS,
                "target: batas inklusif, ε 0,005");
        check("Terpindai 600 / 600 yard · 3 roll · batas 582–618".equals(t.line(600, 3)), "target: teks kartu");
        check("4.980,5".equals(LoadTarget.fmt(4980.5)) && "600".equals(LoadTarget.fmt(600)) && "5.150".equals(LoadTarget.fmt(5150))
                && "1.234.567".equals(LoadTarget.fmt(1234567)) && "582".equals(LoadTarget.fmt(582.04)) && "1.000".equals(LoadTarget.fmt(999.96))
                && "0".equals(LoadTarget.fmt(0)) && "-18,5".equals(LoadTarget.fmt(-18.5)) && "0,3".equals(LoadTarget.fmt(0.25)),
                "target: angka ribuan titik, satu desimal koma, bulat tanpa desimal (tanpa locale)");
        LoadTarget big = LoadTarget.of(Json.obj("makloon", Json.obj("target_qty", 5000, "unit", "yard", "toleransi_pct", 3)));
        check(big.lo == 4850 && big.hi == 5150 && "Terpindai 4.980 / 5.000 yard · 32 roll · batas 4.850–5.150".equals(big.line(4980, 32)),
                "target: batas tanpa batas_bawah/atas dihitung dari toleransi (contoh spec)");
        check(LoadTarget.of(loadSnap("rvs1").raw) == null && LoadTarget.of(null) == null, "target: snapshot SO tanpa blok makloon → null");
        check(t.statusText(LoadTarget.Status.PAS).contains("toleransi") && !t.statusText(LoadTarget.Status.KURANG).isEmpty()
                && !t.statusText(LoadTarget.Status.LEBIH).isEmpty(), "target: status juga berupa teks (bukan warna saja)");

        // Penghitung lokal: Terbaca / antre / diterima ERP = terlihat; Belum & Bermasalah tidak.
        DocMatcher.Local l = new DocMatcher.Local();
        l.queued.add(E2);
        l.conflicts.put(E3, "roll berubah");
        DocMatcher.Result m = DocMatcher.match(s, Arrays.asList(E1, E3, EX), Collections.<String>emptyList(), l);
        java.util.Set<String> seen = LoadTarget.seen(m);
        check(seen.equals(set(E1, E2, E4)) && t.total(s, seen) == 560, "target: terlihat = terbaca + antre + done (konflik & asing tidak)");

        // Hasil (spec §8.2)
        JSONObject done = Json.obj("status", "accepted", "result", "clean", "makloon", Json.obj("shipped_qty", 600.0, "shipped_count", 3,
                "dalam_toleransi", true, "selisih_pct", 0.0, "kembalikan_count", 0));
        check("Cek muat BERSIH — 3 roll · 600 yard. Admin menekan Kirim bahan di ERP.".equals(t.resultText(done)),
                "hasil: bersih (jawaban Selesaikan) — n roll · qty satuan");
        LoadTarget gate = LoadTarget.of(makloonSnap("done", true).raw);
        check(gate.gerbangOut && "Cek muat BERSIH — 3 roll · 600 yard. Admin menekan Kirim bahan di ERP. Truk lewat gerbang SESUDAH kiriman tercatat di ERP."
                .equals(gate.resultText(done)), "hasil: gedung bergerbang → kalimat gerbang ditambahkan");
        JSONObject lastCheck = Json.obj("result", "clean", "shipped_qty", 4980.5, "shipped_count", 32, "kembalikan_count", 0);
        check("Cek muat BERSIH — 32 roll · 4.980,5 yard. Admin menekan Kirim bahan di ERP.".equals(t.resultText(lastCheck)),
                "hasil: dari last_check snapshot (dibuka ulang)");
        check("Cek muat TIDAK BERSIH: kembalikan roll merah ke rak, keluarkan dengan alasan, lalu Ulang cek muat."
                .equals(t.resultText(Json.obj("result", "with_issues"))), "hasil: tidak bersih");
        check(t.resultText(Json.obj("result", "with_issues", "makloon", Json.obj("shipped_count", 0, "shipped_qty", 0, "kembalikan_count", 0)))
                .endsWith("Tidak ada roll daftar yang terbaca alat — pindai ulang roll di truk.")
                && t.resultText(Json.obj("result", "with_issues", "makloon", Json.obj("shipped_count", 2, "kembalikan_count", 1))).equals(LoadTarget.DIRTY),
                "hasil: tidak bersih tanpa roll merah & tanpa roll daftar terbaca → sebab disebut");
        check("Cek muat BERSIH. Admin menekan Kirim bahan di ERP.".equals(t.resultText(Json.obj("result", "clean"))),
                "hasil: bersih tanpa angka (putar ulang tanpa blok makloon) → tanpa 0 roll");
        check(t.resultText(Json.obj("result", "simulated")) == null && t.resultText(Json.obj("result", "manual_unverified")) == null,
                "hasil: simulasi / manual → teks umum yang ada");
        Snapshot checked = new Snapshot(Json.obj("kind", "outbound_makloon", "doc_id", "mip_1", "needs_start", true, "rows", new JSONArray(),
                "makloon", Json.obj("target_qty", 600.0, "unit", "yard", "toleransi_pct", 3.0, "batas_bawah", 582.0, "batas_atas", 618.0,
                        "plan_status", "checked", "last_check", lastCheck)));
        check(LoadTarget.of(checked.raw).lastCheck != null && "clean".equals(Json.str(LoadTarget.of(checked.raw).lastCheck, "result")),
                "hasil: last_check tersimpan di target (tombol Ulang cek muat)");
        // Kartu: sesi berjalan = hitungan alat; sudah dicek (needs_start + last_check) = angka ERP (alat lain / dibuka ulang).
        LoadTarget.Card live = t.card(p, set(E1, E2, E3));
        check("Terpindai 600 / 600 yard · 3 roll".equals(live.shortLine) && "batas 582–618".equals(live.bounds)
                && (live.shortLine + " · " + live.bounds).equals(live.line), "kartu ringkas: baris 1 terpindai/roll, baris 2 batas (C5-RADAR)");
        check(live.status == LoadTarget.Status.PAS && live.line.equals(t.line(600, 3)) && live.hint.equals(t.statusText(LoadTarget.Status.PAS)),
                "kartu: sesi berjalan → hitungan alat");
        LoadTarget ct = LoadTarget.of(checked.raw);
        LoadTarget.Card after = ct.card(checked, set());
        check(after.status == LoadTarget.Status.LEBIH && "Terpindai 4.980,5 / 600 yard · 32 roll · batas 582–618".equals(after.line)
                && after.hint.endsWith("· hasil cek terakhir di ERP"), "kartu: sudah dicek → angka last_check ERP, bukan nol di alat lain");
        Snapshot draft = new Snapshot(Json.obj("kind", "outbound_makloon", "doc_id", "mip_1", "needs_start", true, "rows", new JSONArray(),
                "makloon", Json.obj("target_qty", 600.0, "unit", "yard", "toleransi_pct", 3.0, "last_check", null)));
        LoadTarget.Card none = LoadTarget.of(draft.raw).card(draft, set());
        check(none.status == LoadTarget.Status.KURANG && none.line.startsWith("Terpindai 0 / 600 yard · 0 roll") && !none.hint.contains("hasil cek"),
                "kartu: belum pernah dicek → nol (bukan hasil terakhir)");

        // Dialog Selesaikan: roll daftar yang tidak terbaca TIDAK membuat hasil kotor (KP-10); roll bukan daftar = kotor.
        String ok = t.completeText(p, set(E1, E2, E3), 1, 0, 0);
        check(ok.contains("Terpindai 600 / 600 yard · 3 roll · batas 582–618") && ok.contains("1 roll daftar belum terbaca")
                && !ok.contains("TIDAK BERSIH") && ok.contains("BERSIH"), "selesaikan: roll daftar tidak terbaca = tidak dimuat, hasil tetap bersih");
        String over = t.completeText(s, set(E1, E2, E3), 0, 0, 0);
        check(over.contains("di luar batas") && !over.contains("TIDAK BERSIH"), "selesaikan: total di luar batas → peringatan persetujuan, bukan kotor");
        String bad = t.completeText(p, set(E1, E2, E3), 0, 2, 1);
        check(bad.contains("TIDAK BERSIH") && bad.contains("2 roll bukan daftar kirim — KEMBALIKAN ke rak") && bad.contains("1 pengecualian ditolak ERP"),
                "selesaikan: roll bukan daftar & pengecualian ditolak → TIDAK BERSIH");

        // Roll bukan daftar (asing kuat) & alasan Keluarkan (spec §8.1–§8.2)
        check("Bukan daftar kirim · KEMBALIKAN ke rak".equals(LoadTarget.FOREIGN) && LoadTarget.FOREIGN.equals(LoadTarget.foreignNote(""))
                && (LoadTarget.FOREIGN + "\nSudah terkirim ke ERP sebagai roll asing").equals(LoadTarget.foreignNote("Sudah terkirim ke ERP sebagai roll asing")),
                "asing: catatan baris 'Bukan daftar kirim · KEMBALIKAN ke rak' (+ catatan yang ada)");
        check("Bukan daftar kirim (2) · KEMBALIKAN ke rak".equals(LoadTarget.foreignHead(2)) && "Bukan daftar kirim (0)".equals(LoadTarget.foreignHead(0)),
                "asing: kepala daftar");
        check(LoadTarget.foreignWarn(true).contains("KEMBALIKAN ke rak") && LoadTarget.foreignWarn(true).contains("Keluarkan")
                && !LoadTarget.foreignWarn(false).contains("Keluarkan"), "asing: peringatan (Keluarkan hanya bila ERP mencatat bukti radio)");
        check("Sudah dikembalikan / dikeluarkan dari truk".equals(LoadTarget.reasonLabel(ForeignReads.REMOVED))
                && ForeignReads.label(ForeignReads.NEARBY).equals(LoadTarget.reasonLabel(ForeignReads.NEARBY))
                && "Lainnya".equals(LoadTarget.reasonLabel(ForeignReads.OTHER)) && "Sudah dikeluarkan dari truk".equals(ForeignReads.label(ForeignReads.REMOVED)),
                "asing: alasan removed di makloon = 'Sudah dikembalikan / dikeluarkan dari truk' (kode server sama, SO tetap)");

        // Sinyal seketika: tulisan web /api/makloon-orders (daftar diubah/dibatalkan) → muat ulang; tulisan /api/handheld/ dicocokkan per id.
        check(LoadTarget.webChange(new JSONArray().put("makloon-orders")) && LoadTarget.webChange(new JSONArray().put("makloon-orders").put("approvals"))
                && !LoadTarget.webChange(new JSONArray().put("handheld").put("makloon-orders")) && !LoadTarget.webChange(new JSONArray().put("wms"))
                && !LoadTarget.webChange(null), "seketika: hanya tulisan web makloon-orders (bukan handheld) memuat ulang layar");
    }
}
