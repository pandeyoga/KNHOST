import id.kubusteknologi.kn.u300.core.*;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.*;

/**
 * Logika murni uji meja K-RFID-03 (audit pra-perangkat 10 Des): pilihan port dari status sambungan + pilihan operator,
 * batas daya uji, tunggu callback sunyi, ringkasan RSSI/phase/frekuensi, urutan anjuran, papan angka, sesi PIN.
 */
public class BenchCoreTest {
    static int checks;
    static void check(boolean v, String label) { checks++; if (!v) throw new AssertionError("check " + checks + ": " + label); }
    static Set<Integer> set(Integer... v) { return new TreeSet<>(Arrays.asList(v)); }
    static Map<Integer, Boolean> connected(int... ports) { Map<Integer, Boolean> m = new TreeMap<>(); for (int p = 1; p <= 16; p++) m.put(p, false); for (int p : ports) m.put(p, true); return m; }
    /** {@code n} bacaan berfrekuensi, kanal diulang bergiliran (meniru lompatan kanal). */
    static float[] band(int n, float... channels) { float[] f = new float[n]; for (int i = 0; i < n; i++) f[i] = channels[i % channels.length]; return f; }
    static boolean throwsIae(Runnable r) { try { r.run(); return false; } catch (IllegalArgumentException e) { return e.getMessage() != null && !e.getMessage().isEmpty(); } }

    public static void main(String[] args) throws Exception {
        // ---- RB-01: kandidat & pra-centang dari getAntennaConnectState + daftar daya
        Map<Integer, Integer> power = new TreeMap<>(); for (int p = 1; p <= 4; p++) power.put(p, 30); power.put(5, -1);
        Map<Integer, Boolean> one = connected(1);
        check(BenchPorts.candidates(one, power, 8).equals(Arrays.asList(1, 2, 3, 4)), "kandidat = port berdaya (≥0); port daya -1 tidak tampil");
        check(BenchPorts.candidates(connected(1, 9), power, 8).equals(Arrays.asList(1, 2, 3, 4, 9)), "kandidat ∪ port terdeteksi tersambung");
        check(BenchPorts.candidates(new TreeMap<>(), new TreeMap<>(), 8).size() == 8, "status tak terbaca → 1..8");
        check(BenchPorts.candidates(null, null, 40).size() == 16, "fallback dijepit 16");
        check(BenchPorts.preselected(one, BenchPorts.candidates(one, power, 8), true).equals(set(1)), "pra-centang hanya isConnected()==true (sesudah konfirmasi)");
        check(BenchPorts.preselected(new TreeMap<>(), Arrays.asList(1, 2), true).isEmpty(), "status tak terbaca → tanpa pra-centang");
        // review I-1: status SDK belum terbukti — true palsu (semua port "terdeteksi") tidak boleh mencentang apa pun sebelum konfirmasi
        Map<Integer, Boolean> allTrue = connected(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16);
        check(BenchPorts.preselected(allTrue, BenchPorts.candidates(allTrue, power, 8), false).isEmpty(), "belum dikonfirmasi di sesi → tidak ada pra-centang walau SDK bilang semua tersambung");
        check(BenchPorts.preselected(one, Arrays.asList(1, 2), false).isEmpty(), "belum dikonfirmasi → kosong");
        // review N-1/N-2: konfirmasi = mode + sesi + boot
        String runA = "2026-12-10T05:00:00Z", runB = "2026-12-10T06:00:00Z", bootA = "0f1e2d3c-aaaa", bootB = "9a8b7c6d-bbbb";
        String devTok = BenchPorts.confirmationToken(true, runA, bootA);
        check(devTok != null && BenchPorts.confirmed(devTok, true, runA, bootA), "konfirmasi PERANGKAT berlaku di sesi & boot yang sama");
        String simTok = BenchPorts.confirmationToken(false, runA, bootA);
        check(!BenchPorts.confirmed(simTok, true, runA, bootA), "konfirmasi di SIMULASI tidak berlaku di PERANGKAT (run sama)");
        check(!BenchPorts.confirmed(devTok, false, runA, bootA), "konfirmasi PERANGKAT tidak berlaku di SIMULASI");
        check(!BenchPorts.confirmed(devTok, true, runB, bootA), "sesi baru → konfirmasi ulang (memindahkan antena)");
        check(!BenchPorts.confirmed(devTok, true, runA, bootB), "reboot (boot id berubah) → konfirmasi ulang");
        check(!BenchPorts.confirmed(runA, true, runA, bootA), "nilai lama (hanya run id) tidak berlaku");
        check(!BenchPorts.confirmed("", true, runA, bootA) && !BenchPorts.confirmed(null, true, runA, bootA), "kosong / dibatalkan → belum dikonfirmasi");
        check(BenchPorts.confirmationToken(true, "", bootA) == null && BenchPorts.confirmationToken(true, runA, null) == null && BenchPorts.confirmationToken(true, null, "") == null, "run/boot kosong → tanpa token");
        check(!BenchPorts.confirmed(null, true, runA, null) && !BenchPorts.confirmed(devTok, true, null, bootA), "run/boot tak diketahui → tidak pernah dikonfirmasi");

        // ---- B1 (audit 18 Des): butir pemancar hanya pada region terbukti 920–923 MHz di mode + sesi + boot ini
        // (a0) C1 (review 18 Des): bukti pita mensyaratkan CAKUPAN — ambang konstanta bernama di BenchRegion
        check(BenchRegion.PROOF_MS == 15_000 && BenchRegion.MIN_READS == 30 && BenchRegion.MIN_DISTINCT == 5 && BenchRegion.MIN_SPAN_KHZ == 1_000, "ambang bukti pita: 15 dtk, 30 bacaan, 5 frekuensi, 1,0 MHz");
        check(BenchRegion.BAND_LOW_KHZ == 920_000 && BenchRegion.BAND_HIGH_KHZ == 923_000, "pita 920–923 MHz (kHz)");
        float[] edge = band(30, 920.5f, 920.75f, 921.0f, 921.25f, 921.5f);          // tepat di semua ambang
        BenchRegion.BandProof pEdge = BenchRegion.BandProof.of(edge);
        check(Boolean.TRUE.equals(pEdge.verdict) && pEdge.readsWithFrequency == 30 && pEdge.distinct == 5 && pEdge.spanKhz == 1000 && pEdge.shortfalls.isEmpty(), "tepat di ambang (30 bacaan, 5 frekuensi, sebaran 1,0 MHz) → terbukti");
        BenchRegion.BandProof p29 = BenchRegion.BandProof.of(band(29, 920.5f, 920.75f, 921.0f, 921.25f, 921.5f));
        check(p29.verdict == null && p29.shortfalls.size() == 1 && p29.shortfalls.get(0).contains("29 bacaan"), "kurang satu bacaan (29) → null (belum terbukti), bukan true");
        BenchRegion.BandProof p4 = BenchRegion.BandProof.of(band(40, 920.5f, 921.0f, 921.25f, 921.5f));
        check(p4.verdict == null && p4.distinct == 4 && String.join(";", p4.shortfalls).contains("4 frekuensi berbeda"), "kurang satu frekuensi berbeda (4) → null");
        BenchRegion.BandProof pSpan = BenchRegion.BandProof.of(band(40, 920.5f, 920.75f, 921.0f, 921.25f, 921.499f));
        check(pSpan.verdict == null && pSpan.spanKhz == 999 && String.join(";", pSpan.shortfalls).contains("sebaran 0,999 MHz"), "sebaran kurang 1 kHz (0,999 MHz) → null");
        float[] oneOut = band(60, 920.25f, 920.75f, 921.25f, 921.75f, 922.25f, 922.75f); oneOut[17] = 923.125f;
        BenchRegion.BandProof pOut = BenchRegion.BandProof.of(oneOut);
        check(Boolean.FALSE.equals(pOut.verdict) && pOut.outsideKhz.equals(Collections.singletonList(923_125L)), "SATU frekuensi di luar pita di antara 60 bacaan → false");
        check(Boolean.FALSE.equals(BenchRegion.BandProof.of(new float[]{924.375f}).verdict), "di luar pita walau cakupan kurang → false (bukti negatif menang)");
        check(Boolean.FALSE.equals(BenchRegion.BandProof.of(band(40, 919.999f, 920.5f, 921.0f, 921.5f, 922.0f)).verdict), "919,999 MHz → di luar pita");
        check(Boolean.TRUE.equals(BenchRegion.BandProof.of(band(40, 920.0f, 920.75f, 921.5f, 922.25f, 923.0f)).verdict), "batas 920,000 & 923,000 MHz inklusif");
        BenchRegion.BandProof p0 = BenchRegion.BandProof.of(new float[0]);
        check(p0.verdict == null && p0.reads == 0 && p0.distinct == 0 && p0.shortfalls.size() == 3, "nol bacaan → null, ketiga ambang kurang");
        BenchRegion.BandProof pZero = BenchRegion.BandProof.of(new float[100]);
        check(pZero.verdict == null && pZero.reads == 100 && pZero.readsWithFrequency == 0, "100 bacaan tanpa frequency point (0) → null");
        check(BenchRegion.BandProof.of(null).verdict == null, "null aman");
        check(BenchRegion.BandProof.of(new float[]{920.25f, 920.25f, 920.25f}).verdict == null, "C1 lama: beberapa bacaan satu kanal di pita (dulu 'terbukti') → kini null");
        JSONObject proofJson = pEdge.json();
        check(proofJson.getInt("reads_with_frequency") == 30 && proofJson.getInt("distinct") == 5 && proofJson.getDouble("min_mhz") == 920.5 && proofJson.getDouble("max_mhz") == 921.5
                && proofJson.getJSONArray("frequencies_mhz").length() == 5 && proofJson.getJSONObject("thresholds").getInt("min_distinct") == 5
                && proofJson.getJSONObject("thresholds").getInt("proof_ms") == 15000 && proofJson.getBoolean("verdict"), "hasil mencatat jumlah, frekuensi berbeda, min/maks, daftar frekuensi, ambang");
        check(p0.json().isNull("verdict") && p0.json().isNull("min_mhz") && pOut.json().getJSONArray("outside_mhz").getDouble(0) == 923.125, "json: null & frekuensi di luar pita");
        check(Boolean.TRUE.equals(BenchRegion.BandProof.of(BenchRegion.simulatedFrequencies(63)).verdict), "SIMULASI kode 63: tiruan memenuhi syarat cakupan baru → terbukti");
        check(Boolean.FALSE.equals(BenchRegion.BandProof.of(BenchRegion.simulatedFrequencies(2)).verdict), "SIMULASI kode lain: tiruan di luar pita → STOP");
        check(BenchRegion.BandProof.of(new float[]{920.25f, 920.75f, 922.25f}).verdict == null, "tiruan SIMULASI lama (3 frekuensi) kini tidak cukup → null");
        // (a) bukti pita butir 5 → keputusan simpan/kembalikan region
        BenchRegion.Outcome ok63 = BenchRegion.Outcome.of(2, 63, true, pEdge);
        check(ok63.proven && !ok63.restore && ok63.wanted == 63, "cakupan cukup & seluruhnya 920–923 → terbukti, region TIDAK dikembalikan");
        check(ok63.message.contains("Region 63 terbukti 920–923 MHz dan dibiarkan terpasang") && ok63.message.contains("30 bacaan berfrekuensi, 5 frekuensi berbeda, 920,500–921,500 MHz") && ok63.message.contains("K-RFID-05"), "pesan layar: terbukti, dibiarkan, angka cakupan, catat K-RFID-05");
        BenchRegion.Outcome nil63 = BenchRegion.Outcome.of(2, 63, true, p0);
        check(!nil63.proven && nil63.restore && nil63.message.contains("STOP") && nil63.message.contains("K-RFID-05") && nil63.message.contains("cakupan belum cukup") && nil63.message.contains("0 bacaan"), "tanpa bacaan (null) → tidak terbukti, region asal dikembalikan, STOP");
        BenchRegion.Outcome few63 = BenchRegion.Outcome.of(2, 63, true, p29);
        check(!few63.proven && few63.restore && few63.message.contains("29 bacaan berfrekuensi (min 30)") && few63.message.contains("tag tepat di depan antena"), "cakupan kurang → STOP + angka kekurangan");
        BenchRegion.Outcome out63 = BenchRegion.Outcome.of(2, 63, true, pOut);
        check(!out63.proven && out63.restore && out63.message.startsWith("Pita belum terbukti / di luar 920–923 MHz — STOP, jangan lanjut butir pemancar, catat di KEPUTUSAN K-RFID-05") && out63.message.contains("923,125"), "frekuensi di luar pita (false) → dikembalikan, STOP, frekuensinya disebut");
        BenchRegion.Outcome rej63 = BenchRegion.Outcome.of(2, 63, false, pEdge);
        check(!rej63.proven && rej63.restore && rej63.message.contains("tidak diterima"), "region tidak diterima firmware → tidak terbukti walau pita terbukti, dikembalikan");
        check(!BenchRegion.Outcome.of(2, 63, true, null).proven, "bukti pita tidak dijalankan → tidak terbukti");
        BenchRegion.Outcome skip63 = BenchRegion.Outcome.skipped(-1, 63);
        check(!skip63.proven && !skip63.restore && skip63.message.contains("STOP"), "region asal tak terbaca → set dilewati: tidak terbukti, tidak ada yang dikembalikan");
        check(BenchRegion.bandProven(true, pEdge) && !BenchRegion.bandProven(true, p29) && !BenchRegion.bandProven(true, pOut) && !BenchRegion.bandProven(false, pEdge) && !BenchRegion.bandProven(true, null), "pemulihan dilewati HANYA bila diterima & bukti cakupan terbukti");
        // (a2) M15 (review 18 Des): kode region butir 5 dibatasi ke kandidat tercatat
        check(BenchRegion.candidate(63) && !BenchRegion.candidate(2) && !BenchRegion.candidate(8) && "63".equals(BenchRegion.candidatesText()) && BenchPlan.DEFAULT_REGION == 63, "kandidat tercatat = 63 (bawaan isian)");
        check(BenchRegion.codeRefusal(63, false, "") == null && BenchRegion.codeRefusal(63, true, "") == null, "kandidat → boleh tanpa sakelar");
        String c2 = BenchRegion.codeRefusal(2, false, "alasan panjang sekali");
        check(c2 != null && c2.contains("bukan kandidat") && c2.contains("tidak memancar"), "kode 2 tanpa sakelar → ditolak (alasan saja tidak cukup)");
        check(BenchRegion.codeRefusal(8, true, "pendek") != null && BenchRegion.codeRefusal(8, true, "         ").contains("≥ 10"), "sakelar tanpa alasan ≥ 10 huruf → ditolak");
        check(BenchRegion.codeRefusal(8, true, " uji tabel FCC atas arahan PT Kubus ") == null && BenchRegion.codeRefusal(8, true, "0123456789") == null, "sakelar sadar + alasan ≥ 10 huruf → boleh");
        JSONObject d5 = new JSONObject(); ok63.write(d5);
        check(d5.getBoolean("region_proven") && d5.getBoolean("region_kept") && d5.getInt("region_proven_code") == 63 && d5.getString("region_message").contains("dibiarkan terpasang"), "data hasil eksplisit: region_proven/region_kept/kode/pesan");
        JSONObject d5b = new JSONObject(); out63.write(d5b);
        check(!d5b.getBoolean("region_proven") && !d5b.getBoolean("region_kept") && !d5b.has("region_proven_code") && d5b.getString("region_message").contains("STOP"), "data hasil tidak terbukti: tanpa kode, pesan STOP");
        // (b) token bukti tersimpan sesudah butir 5 (pola konfirmasi kabel: mode + sesi + boot)
        JSONObject allow = new JSONObject().put("allow_region", true), readOnly = new JSONObject().put("allow_region", false);
        String tok = BenchRegion.afterItem5(allow, d5, true, runA, bootA);
        check(tok != null && tok.equals(BenchRegion.proofToken(true, runA, bootA, 63)) && BenchRegion.proven(tok, true, runA, bootA) == 63, "butir 5 terbukti → token bukti region 63 untuk mode+sesi+boot ini");
        check(BenchRegion.afterItem5(readOnly, d5, true, runA, bootA) == null && BenchRegion.afterItem5(new JSONObject(), null, true, runA, bootA) == null, "butir 5 baca saja → bukti lama dibiarkan");
        check("".equals(BenchRegion.afterItem5(allow, d5b, true, runA, bootA)), "butir 5 dengan izin tidak terbukti → bukti lama DIHAPUS");
        check("".equals(BenchRegion.afterItem5(allow, null, true, runA, bootA)) && "".equals(BenchRegion.afterItem5(allow, new JSONObject(), true, runA, bootA)), "butir 5 dengan izin ditolak/gagal (tanpa data bukti) → bukti dihapus");
        JSONObject provenNotKept = new JSONObject().put("region_proven", true).put("region_kept", false).put("region_proven_code", 63);
        check("".equals(BenchRegion.afterItem5(allow, provenNotKept, true, runA, bootA)), "terbukti tapi tidak dibiarkan → tidak ada bukti");
        check("".equals(BenchRegion.afterItem5(allow, d5, true, "", bootA)), "run kosong → tidak ada token (fail-closed)");
        check(BenchRegion.proven(tok, true, runB, bootA) == -1, "sesi baru → bukti batal");
        check(BenchRegion.proven(tok, true, runA, bootB) == -1, "reboot (boot id berubah) → bukti batal");
        check(BenchRegion.proven(tok, false, runA, bootA) == -1 && BenchRegion.proven(BenchRegion.proofToken(false, runA, bootA, 63), true, runA, bootA) == -1, "ganti mode PERANGKAT↔SIMULASI → bukti batal");
        check(BenchRegion.proven("", true, runA, bootA) == -1 && BenchRegion.proven(null, true, runA, bootA) == -1 && BenchRegion.proven(devTok, true, runA, bootA) == -1, "kosong/dihapus/token kabel → belum terbukti");
        check(BenchRegion.proven(devTok + "|region:x", true, runA, bootA) == -1 && BenchRegion.proven(devTok + "|region:999", true, runA, bootA) == -1 && BenchRegion.proven(devTok + "|region:", true, runA, bootA) == -1, "token rusak → belum terbukti");
        check(BenchRegion.proofToken(true, runA, bootA, -1) == null && BenchRegion.proofToken(true, runA, bootA, 256) == null && BenchRegion.proofToken(true, null, bootA, 63) == null, "kode/run tidak sah → tanpa token");
        // (c) butir pemancar lain: wajib region aktif (baca SDK) = region terbukti; tanpa sakelar pengecualian
        for (int it : new int[]{1, 2, 3, 7}) check(BenchRegion.requiresProof(it, false, true) && BenchRegion.requiresProof(it, true, false), "butir " + it + " wajib region terbukti");
        check(BenchRegion.requiresProof(8, false, true) && !BenchRegion.requiresProof(8, false, false), "butir 8 wajib bukti hanya bila port dicentang (inventory menyala)");
        check(!BenchRegion.requiresProof(5, true, true) && !BenchRegion.requiresProof(5, false, true), "bukti pita butir 5 sendiri = satu-satunya pancaran sebelum bukti");
        check(!BenchRegion.requiresProof(4, true, true) && !BenchRegion.requiresProof(6, true, true) && !BenchRegion.requiresProof(9, true, true), "4/6/9 tidak memancar → tanpa syarat bukti");
        check(BenchRegion.refusal(63, 63) == null, "terbukti 63 & region aktif 63 → butir lain boleh memancar");
        String unproven = BenchRegion.refusal(-1, 2);
        check(unproven != null && unproven.contains("belum terbukti") && unproven.contains("butir 5") && unproven.contains("tag di depan antena") && unproven.contains("tidak memancar"), "belum terbukti → ditolak, operator disuruh butir 5 dengan izin + tag");
        String changed = BenchRegion.refusal(63, 2);
        check(changed != null && changed.contains("≠") && changed.contains("63") && changed.contains("butir 5"), "region aktif berubah sesudah bukti → ditolak");
        check(BenchRegion.refusal(63, -1) != null && BenchRegion.refusal(63, -1).contains("tidak terbaca"), "region aktif tak terbaca → ditolak");
        check(BenchRegion.refusal(BenchRegion.proven(tok, true, runA, bootB), 63) != null && BenchRegion.refusal(BenchRegion.proven(tok, true, runB, bootA), 63) != null, "sesudah reboot / sesi baru, region 63 masih terpasang tetap ditolak sampai dibuktikan ulang");
        check(BenchRegion.refusal(BenchRegion.proven(tok, true, runA, bootA), 63) == null, "alur lengkap: butir 5 terbukti → token → butir 1 dengan region 63 boleh");
        check(BenchRegion.refusal(BenchRegion.proven(BenchRegion.afterItem5(allow, d5b, true, runA, bootA), true, runA, bootA), 63) != null, "alur lengkap: butir 5 tidak terbukti → token dihapus → butir 1 ditolak");
        check(BenchRegion.missingProof(-1) != null && BenchRegion.missingProof(-1).contains("butir 5") && BenchRegion.missingProof(63) == null, "dialog: tanpa bukti → pesan tolak");
        check(BenchRegion.SIM_FACTORY_REGION == 2 && BenchRegion.refusal(-1, BenchRegion.SIM_FACTORY_REGION) != null, "SIMULASI: region pabrik tiruan 2 tanpa bukti → ditolak juga");

        // ---- RB-01: penolakan
        check(BenchPorts.refusal(set(), one, false, true, true).contains("ditolak"), "tanpa port → butir pemancar ditolak");
        check(BenchPorts.refusal(set(), one, true, false, true) != null, "tanpa port → butir 6 ditolak juga");
        check(BenchPorts.refusal(set(1), one, false, true, true) == null, "port tersambung → boleh");
        String r = BenchPorts.refusal(set(1, 2), one, false, true, true);
        check(r != null && r.contains("Port 2") && r.contains("50 Ω"), "port tanpa antena → ditolak dengan nama port");
        check(BenchPorts.refusal(set(1, 2), one, true, true, true) == null, "abaikan status (operator memastikan) → boleh");
        check(BenchPorts.refusal(set(2), one, false, false, true) == null, "butir tidak memancar (6) → port tak tersambung boleh");
        check(BenchPorts.refusal(set(1), new TreeMap<>(), false, true, true) != null, "status tak terbaca → pemancar ditolak (fail-closed)");
        check(BenchPorts.refusal(set(1), null, false, true, true) != null, "status null → ditolak");
        check(BenchPorts.refusal(set(0, 17), one, true, true, true).contains("1..16"), "port di luar 1..16 ditolak walau diabaikan");
        String unconfirmed = BenchPorts.refusal(set(1), one, false, true, false);
        check(unconfirmed != null && unconfirmed.contains("dicocokkan") && unconfirmed.contains("tidak memancar"), "pemancar tanpa konfirmasi pencocokan → ditolak");
        check(BenchPorts.refusal(set(1), one, true, true, false) != null, "abaikan status tidak menggantikan konfirmasi pencocokan");
        check(BenchPorts.refusal(set(2), one, false, false, false) == null, "butir tidak memancar (6) tidak butuh konfirmasi");
        check(BenchPorts.refusal(set(), one, false, true, false).contains("Tidak ada port"), "tanpa port tetap alasan pertama");

        // ---- RB-01: mask setANT HANYA port terpilih + baca-balik wajib
        List<Integer> sdk = new ArrayList<>(); for (int p = 1; p <= 16; p++) sdk.add(p);
        Map<Integer, Boolean> mask = BenchPorts.enableOnly(sdk, set(1, 3));
        check(mask.size() == 16 && mask.get(1) && mask.get(3) && !mask.get(2) && !mask.get(16), "mask: 16 entri, hanya 1 & 3 aktif");
        check(BenchPorts.readbackMatches(mask, set(1, 3)), "baca-balik cocok");
        Map<Integer, Boolean> all = BenchPorts.enableOnly(sdk, set(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16));
        check(!BenchPorts.readbackMatches(all, set(1)), "baca-balik semua aktif ≠ pilihan → tidak cocok");
        Map<Integer, Boolean> missing1 = new TreeMap<>(mask); missing1.put(1, false);
        check(!BenchPorts.readbackMatches(missing1, set(1, 3)), "port terpilih mati di baca-balik → tidak cocok");
        Map<Integer, Boolean> nulls = new TreeMap<>(mask); nulls.put(7, null);
        check(!BenchPorts.readbackMatches(nulls, set(1, 3)), "port lain tak jelas (null) → tidak cocok");
        check(!BenchPorts.readbackMatches(new TreeMap<>(), set(1)) && !BenchPorts.readbackMatches(null, set(1)) && !BenchPorts.readbackMatches(mask, set()), "baca-balik kosong / pilihan kosong → tidak cocok");
        check(BenchPorts.first(set(3, 2)) == 2 && BenchPorts.first(set()) == -1, "port pertama (bukti pita SATU port)");
        check(BenchPorts.enabled(mask).equals(set(1, 3)), "port aktif dari mask");

        // ---- RB-09: sapuan daya hanya port terpilih yang dayanya terbaca
        Map<Integer, Integer> orig = new TreeMap<>(); orig.put(1, 30); orig.put(2, -1); orig.put(3, 20);
        check(BenchPorts.sweepPorts(orig, set(1, 2, 3, 9)).equals(Arrays.asList(1, 3)), "sapuan: lewati asal -1 & port tanpa daya");
        check(BenchPorts.sweepPorts(orig, set()).isEmpty() && BenchPorts.sweepPorts(null, set(1)).isEmpty(), "sapuan kosong");

        // ---- JSON ↔ peta port (probe dialog / opsi)
        JSONObject cj = BenchPorts.json(one);
        check(cj.length() == 16 && cj.getBoolean("1") && !cj.getBoolean("2"), "peta → JSON");
        check(BenchPorts.flags(cj).equals(one), "JSON → peta flag");
        JSONObject pj = new JSONObject().put("1", 15).put("x", 3).put("40", 1).put("2", "30");
        check(BenchPorts.values(pj).size() == 1 && BenchPorts.values(pj).get(1) == 15, "JSON → peta daya (kunci rusak/teks diabaikan)");
        check(BenchPorts.selection(new JSONArray().put(2).put(1).put("x")).equals(set(1, 2)), "opsi ports → set");
        check(BenchPorts.array(set(3, 1)).toString().equals("[1,3]") && BenchPorts.join(set(4, 2)).equals("2,4"), "array/join urut");
        check(BenchPorts.flags(null).isEmpty() && BenchPorts.values(null).isEmpty() && BenchPorts.selection(null).isEmpty(), "null aman");

        // ---- RB-02: daya uji
        check(BenchPower.parse("") == 15 && BenchPower.parse(null) == 15 && BenchPower.parse(" 12 ") == 12, "isian daya: bawaan 15");
        // K10 (audit 18 Des): batas atas = batas daya konduksi bawaan agent 16 dBm (bukan 20)
        check(BenchPower.MAX_DBM == 16 && BenchPower.MAX_DBM == RadioSetup.DEFAULT_MAX_CONDUCTED_DBM, "batas atas daya uji = batas konduksi bawaan agent 16 dBm");
        check(BenchPower.parse("5") == 5 && BenchPower.parse("16") == 16, "isian daya: batas 5..16");
        check(throwsIae(() -> BenchPower.parse("17")) && throwsIae(() -> BenchPower.parse("20")) && throwsIae(() -> BenchPower.parse("21")) && throwsIae(() -> BenchPower.parse("4")) && throwsIae(() -> BenchPower.parse("30")), "isian daya di luar 5..16 ditolak (17/20 juga)");
        boolean msg16 = false; try { BenchPower.parse("20"); } catch (IllegalArgumentException e) { msg16 = e.getMessage().contains("5–16") && e.getMessage().contains("bawaan 15"); }
        check(msg16, "pesan tolak daya menyebut 5–16 dan bawaan 15");
        check(throwsIae(() -> BenchPower.parse("1a")) && throwsIae(() -> BenchPower.parse("-5")) && throwsIae(() -> BenchPower.parse("150")), "isian daya bukan angka ditolak");
        check(BenchPower.sanitize(33) == 15 && BenchPower.sanitize(20) == 15 && BenchPower.sanitize(17) == 15 && BenchPower.sanitize(0) == 15 && BenchPower.sanitize(10) == 10 && BenchPower.sanitize(16) == 16, "opsi tersimpan rusak / di atas 16 → 15");
        Map<Integer, Integer> rb = new TreeMap<>(); rb.put(1, 15); rb.put(2, 30); rb.put(3, -1);
        Map<Integer, Integer> v = BenchPower.violations(rb, set(1, 2, 3, 4), 15);
        check(v.size() == 3 && v.get(2) == 30 && v.get(3) == -1 && v.get(4) == -1 && !v.containsKey(1), "pelanggaran: > batas, tak terbaca, tidak ada");
        check(BenchPower.violations(rb, set(1), 15).isEmpty(), "baca-balik = batas → boleh");
        Map<Integer, Integer> low = new TreeMap<>(); low.put(1, 10);
        check(BenchPower.violations(low, set(1), 15).isEmpty(), "baca-balik di bawah batas → boleh");
        String pr = BenchPower.refusal(v, 15);
        check(pr != null && pr.contains("port 2 30 dBm") && pr.contains("port 3 tidak terbaca") && pr.contains("tidak memancar"), "alasan tolak daya");
        check(BenchPower.refusal(new TreeMap<>(), 15) == null && BenchPower.refusal(null, 15) == null, "tanpa pelanggaran → null");

        // ---- review akhir M-7: butir 5 — daya & mask dibaca ULANG sesudah set region, sebelum inventory bukti pita
        Map<Integer, Boolean> only2 = new TreeMap<>(); for (int p = 1; p <= 4; p++) only2.put(p, p == 2);
        Map<Integer, Integer> p15 = new TreeMap<>(); p15.put(2, 15);
        check(BenchPower.afterRegionChange(p15, only2, set(2), 15) == null, "sesudah region: daya = batas, mask tetap → boleh");
        Map<Integer, Integer> p30 = new TreeMap<>(); p30.put(2, 30);
        String ar = BenchPower.afterRegionChange(p30, only2, set(2), 15);
        check(ar != null && ar.startsWith("Sesudah set region") && ar.contains("port 2 30 dBm") && ar.contains("tidak memancar"), "sesudah region: daya naik ke 30 → tolak");
        Map<Integer, Integer> pna = new TreeMap<>(); pna.put(2, -1);
        check(BenchPower.afterRegionChange(pna, only2, set(2), 15) != null && BenchPower.afterRegionChange(new TreeMap<>(), only2, set(2), 15) != null, "sesudah region: daya tak terbaca/tidak ada → tolak");
        Map<Integer, Boolean> allOn = new TreeMap<>(); for (int p = 1; p <= 4; p++) allOn.put(p, true);
        String am = BenchPower.afterRegionChange(p15, allOn, set(2), 15);
        check(am != null && am.contains("antena aktif berubah") && am.contains("1,2,3,4") && am.contains("HANYA port 2"), "sesudah region: mask kembali ke semua port → tolak");
        Map<Integer, Boolean> allOff = new TreeMap<>(); for (int p = 1; p <= 4; p++) allOff.put(p, false);
        check(BenchPower.afterRegionChange(p15, allOff, set(2), 15).contains("tidak ada port aktif"), "sesudah region: port terpilih ikut mati → tolak");
        check(BenchPower.afterRegionChange(p15, new TreeMap<>(), set(2), 15).contains("tidak terbaca") && BenchPower.afterRegionChange(p15, null, set(2), 15) != null, "sesudah region: getANT() kosong/null → tolak");
        Map<Integer, Integer> p20 = new TreeMap<>(); p20.put(2, 20);
        check(BenchPower.afterRegionChange(p20, allOn, set(2), 15).contains("Daya baca-balik"), "daya & mask sama-sama berubah → alasan daya dulu");

        // ---- RB-07/RL-01: tunggu callback sunyi ≥ 1 dtk, maks 3 dtk
        CallbackSilence q = CallbackSilence.standard();
        check(q.quietMs == 1000 && q.maxMs == 3000, "sunyi 1 dtk / maks 3 dtk");
        check(q.state(10_000, 0, 10_500) == CallbackSilence.State.WAIT, "belum 1 dtk sejak stop → tunggu");
        check(q.state(10_000, 0, 11_000) == CallbackSilence.State.QUIET, "tanpa callback 1 dtk sejak stop → sunyi");
        check(q.state(10_000, 9_000, 11_000) == CallbackSilence.State.QUIET, "callback terakhir sebelum stop → dihitung dari stop");
        check(q.state(10_000, 10_800, 11_500) == CallbackSilence.State.WAIT, "callback sisa buffer sesudah stop → tunggu lagi");
        check(q.state(10_000, 10_800, 11_800) == CallbackSilence.State.QUIET, "1 dtk sesudah callback terakhir → sunyi");
        check(q.state(10_000, 12_500, 13_000) == CallbackSilence.State.TIMEOUT, "callback masih datang 3 dtk sesudah stop → TIMEOUT");
        check(q.state(10_000, 12_100, 12_999) == CallbackSilence.State.WAIT, "callback 2,1 dtk sesudah stop, belum 3 dtk → masih tunggu");
        check(q.state(10_000, 11_900, 12_900) == CallbackSilence.State.QUIET, "sunyi tercapai tepat sebelum batas → QUIET");
        check(CallbackSilence.stopProven(CallbackSilence.State.QUIET, 12), "sunyi sesudah callback → berhenti terbukti");
        check(!CallbackSilence.stopProven(CallbackSilence.State.QUIET, 0), "sunyi tanpa callback (tanpa tag) → TIDAK terbukti (review I-2)");
        check(!CallbackSilence.stopProven(CallbackSilence.State.TIMEOUT, 50) && !CallbackSilence.stopProven(CallbackSilence.State.WAIT, 5), "timeout/tunggu → tidak terbukti");

        // ---- review I-2: urutan penutupan — RF di-free SEBELUM setelan asal ditulis balik
        List<BenchTeardown.Step> t1 = BenchTeardown.plan(true, false, true);
        check(t1.equals(Arrays.asList(BenchTeardown.Step.FREE_RF, BenchTeardown.Step.REINIT, BenchTeardown.Step.RESTORE, BenchTeardown.Step.FREE)), "inventory dimulai → free, init ulang, pulihkan, free");
        check(t1.indexOf(BenchTeardown.Step.FREE_RF) < t1.indexOf(BenchTeardown.Step.RESTORE), "free() selalu sebelum restore bila inventory pernah dimulai");
        check(BenchTeardown.plan(true, true, true).equals(Arrays.asList(BenchTeardown.Step.REINIT, BenchTeardown.Step.RESTORE, BenchTeardown.Step.FREE)), "sudah di-free (timeout sunyi) → tidak free dua kali, init ulang lalu pulihkan");
        check(BenchTeardown.plan(false, false, true).equals(Arrays.asList(BenchTeardown.Step.RESTORE, BenchTeardown.Step.FREE)), "tanpa inventory (butir 6, ditolak sebelum start) → pulihkan langsung");
        check(BenchTeardown.plan(false, false, false).equals(Collections.singletonList(BenchTeardown.Step.FREE)), "tanpa perubahan → hanya free");
        check(BenchTeardown.plan(true, false, false).equals(Arrays.asList(BenchTeardown.Step.FREE_RF, BenchTeardown.Step.FREE)), "inventory tanpa perubahan → tetap free");
        for (boolean inv : new boolean[]{false, true}) for (boolean fr : new boolean[]{false, true}) for (boolean ch : new boolean[]{false, true}) {
            List<BenchTeardown.Step> pl = BenchTeardown.plan(inv, fr, ch);
            int restore = pl.indexOf(BenchTeardown.Step.RESTORE);
            boolean rfOffBeforeRestore = !inv || fr || (pl.contains(BenchTeardown.Step.FREE_RF) && pl.indexOf(BenchTeardown.Step.FREE_RF) < restore);
            check(restore < 0 || rfOffBeforeRestore, "invarian: RESTORE tidak pernah saat RF mungkin menyala (" + inv + "," + fr + "," + ch + ")");
            check(restore < 0 || !(inv || fr) || pl.indexOf(BenchTeardown.Step.REINIT) == restore - 1, "invarian: init ulang tepat sebelum restore bila modul di-free (" + inv + "," + fr + "," + ch + ")");
            check(pl.get(pl.size() - 1) == BenchTeardown.Step.FREE && pl.indexOf(BenchTeardown.Step.FREE) == pl.size() - 1, "invarian: free() terakhir, sekali");
            check((restore >= 0) == ch, "invarian: restore hanya bila ada perubahan");
        }
        boolean bad = false; try { new CallbackSilence(0, 10); } catch (IllegalArgumentException e) { bad = true; }
        check(bad, "parameter sunyi tidak sah ditolak");

        // ---- RB-11 / AUD-MW-23: RSSI min/maks hanya dari bacaan sah
        JSONObject none = BenchStats.rssi(Arrays.asList("N/A", "N/A", "abc"));
        check(none.isNull("parsed_min") && none.isNull("parsed_max") && none.getInt("missing_or_na") == 2 && none.getInt("invalid") == 1 && none.getInt("valid") == 0, "tanpa bacaan sah → min/maks null (bukan 0/-200)");
        JSONObject empty = BenchStats.rssi(new ArrayList<>());
        check(empty.isNull("parsed_min") && empty.getBoolean("no_reads") && empty.getInt("reads") == 0, "tanpa bacaan → null + no_reads");
        JSONObject some = BenchStats.rssi(Arrays.asList("-58,30", "-61.5", "N/A", "-49,00"));
        check(some.getDouble("parsed_min") == -61.5 && some.getDouble("parsed_max") == -49.0 && some.getInt("comma_decimal") == 2 && some.getInt("valid") == 3, "min/maks bacaan sah, koma locale");
        check(BenchStats.rssi(null).getInt("reads") == 0, "RSSI null aman");

        // ---- RB-06/RB-08: phase & frekuensi per putaran, bukti pita
        JSONObject pf = BenchStats.phaseFrequency(new int[]{0, 12, 40, 0}, new float[]{920.625f, 0f, 922.875f, 920.625f});
        check(pf.getInt("reads") == 4 && pf.getInt("phase_nonzero") == 2 && pf.getInt("phase_min") == 12 && pf.getInt("phase_max") == 40, "phase min/maks tanpa 0");
        check(pf.getInt("frequency_nonzero") == 3 && pf.getDouble("frequency_min_mhz") == 920.625 && pf.getDouble("frequency_max_mhz") == 922.875 && pf.getInt("frequency_distinct_count") == 2, "frekuensi min/maks/distinct (MHz)");
        check(pf.getJSONArray("frequency_distinct_mhz").length() == 2, "daftar frekuensi distinct");
        JSONObject pf0 = BenchStats.phaseFrequency(new int[]{0, 0}, new float[]{0f, 0f});
        check(pf0.isNull("phase_min") && pf0.isNull("frequency_min_mhz") && pf0.getInt("frequency_distinct_count") == 0, "tanpa phase/frekuensi → null");
        check(BenchStats.phaseFrequency(null, null).getInt("reads") == 0, "phase/frekuensi null aman");
        float[] many = new float[200]; for (int i = 0; i < many.length; i++) many[i] = 900f + i * 0.25f;
        check(BenchStats.phaseFrequency(null, many).getJSONArray("frequency_distinct_mhz").length() == BenchStats.MAX_DISTINCT, "daftar distinct dibatasi");
        check(Boolean.TRUE.equals(BenchStats.withinBand(new float[]{920.25f, 922.75f, 0f}, 920.0, 923.0)), "pita 920–923: semua di dalam");
        check(Boolean.FALSE.equals(BenchStats.withinBand(new float[]{920.25f, 924.0f}, 920.0, 923.0)), "pita: satu di luar → false");
        check(Boolean.FALSE.equals(BenchStats.withinBand(new float[]{919.75f}, 920.0, 923.0)), "pita: di bawah → false");
        check(BenchStats.withinBand(new float[]{0f}, 920.0, 923.0) == null && BenchStats.withinBand(null, 920.0, 923.0) == null, "pita tanpa frekuensi → null (bukan bukti)");
        JSONObject c = BenchStats.counts(new int[]{1, 1, 1});
        check(c.getInt("count_min") == 1 && c.getInt("count_max") == 1 && c.getDouble("count_mean") == 1.0, "count SDK");
        check(BenchStats.counts(new int[0]).isNull("count_min"), "count tanpa bacaan → null");
        JSONObject lat = BenchStats.latency(new long[]{3, 1, 7});
        check(lat.getLong("wall_minus_sdk_timestamp_ms_min") == 1 && lat.getLong("wall_minus_sdk_timestamp_ms_max") == 7 && BenchStats.latency(null).isNull("wall_minus_sdk_timestamp_ms_min"), "latensi parse→callback");

        // ---- RB-07: representatif
        check(!BenchStats.representative(2) && !BenchStats.representative(19) && BenchStats.representative(20) && !BenchStats.representative(-1), "representatif bila ≥ 20 tag");
        check(BenchStats.parseTags("") == -1 && BenchStats.parseTags("2") == 2 && throwsIae(() -> BenchStats.parseTags("x")) && throwsIae(() -> BenchStats.parseTags("20000")), "isian jumlah tag");

        // ---- RB-02/RB-05: urutan anjuran & butir pemancar
        check(Arrays.equals(BenchPlan.ORDER, new int[]{9, 5, 6, 4, 1, 2, 3, 8, 7}), "urutan 9 → 5 → 6 → 4 → 1 → 2 → 3 → 8 → 7");
        Set<Integer> seen = new TreeSet<>(); for (int i : BenchPlan.ORDER) seen.add(i);
        check(seen.size() == BenchPlan.ITEMS && seen.contains(1) && seen.contains(9), "urutan memuat 9 butir unik");
        check(BenchPlan.step(9) == 1 && BenchPlan.step(5) == 2 && BenchPlan.step(7) == 9 && BenchPlan.step(10) == 0, "langkah ke-n");
        check(BenchPlan.transmits(1, false, false) && BenchPlan.transmits(7, false, false) && BenchPlan.transmits(3, false, false), "1/3/7 memancar");
        check(!BenchPlan.transmits(5, false, true) && BenchPlan.transmits(5, true, true), "5 memancar hanya bila set region");
        check(!BenchPlan.transmits(8, false, false) && BenchPlan.transmits(8, false, true), "8 memancar hanya bila ada port terpilih");
        check(!BenchPlan.transmits(4, true, true) && !BenchPlan.transmits(6, true, true) && !BenchPlan.transmits(9, true, true), "4/6/9 tidak memancar");
        check(BenchPlan.usesPorts(6) && BenchPlan.usesPorts(8) && !BenchPlan.usesPorts(4) && !BenchPlan.usesPorts(9), "butir dengan pilihan port");
        check(BenchPlan.needsSession0(3) && BenchPlan.needsSession0(7) && !BenchPlan.needsSession0(1), "session 0 untuk 3 & 7");
        Map<String, Integer> g = new HashMap<>(); g.put("query_session", 0); g.put("query_target", 0);
        check(BenchPlan.session0(g), "session 0/target A terbaca");
        g.put("query_session", 1); check(!BenchPlan.session0(g), "session 1 → bukan");
        g.remove("query_session"); check(!BenchPlan.session0(g) && !BenchPlan.session0(null), "Gen2 tak lengkap → bukan");

        // ---- RB-06: isian region
        check(BenchPlan.parseRegion("") == 63 && BenchPlan.parseRegion(null) == 63 && BenchPlan.parseRegion("2") == 2 && BenchPlan.parseRegion("255") == 255, "isian region (bawaan 63)");
        check(throwsIae(() -> BenchPlan.parseRegion("256")) && throwsIae(() -> BenchPlan.parseRegion("-1")) && throwsIae(() -> BenchPlan.parseRegion("x")), "region di luar 0..255 ditolak");

        // ---- RL-03: nama berkas aman untuk adb pull ke Windows
        String f = BenchPlan.fileName("2026-12-10T05:06:07Z", false);
        check(f.equals("KN-U300-uji-meja-2026-12-10T05-06-07Z.json") && !f.contains(":"), "nama berkas tanpa ':'");
        check(BenchPlan.fileName("2026-12-10T05:06:07.123Z", true).equals("KN-U300-uji-meja-SIMULASI-2026-12-10T05-06-07-123Z.json"), "nama berkas SIMULASI");
        check(BenchPlan.fileName("../../x", false).equals("KN-U300-uji-meja-x.json") && BenchPlan.fileName(null, false).contains("tanpa-sesi"), "nama berkas tanpa path traversal");
        check(BenchPlan.allFileName(true).equals("KN-U300-uji-meja-SIMULASI-semua.json"), "nama berkas semua");

        // ---- RB-05: init() sejak boot
        check(BenchPlan.initsBefore("boot-a", "3", "boot-a") == 3, "boot sama → hitungan lanjut");
        check(BenchPlan.initsBefore("boot-a", "3", "boot-b") == 0 && BenchPlan.initsBefore(null, "3", "boot-b") == 0, "boot baru → 0");
        check(BenchPlan.reliableBootId("0f1e2d3c-aaaa-bbbb-cccc-111122223333") && BenchPlan.reliableBootId("boot_count:12"), "boot id /proc & BOOT_COUNT andal");
        check(!BenchPlan.reliableBootId(BenchPlan.WALL_BOOT_PREFIX + "29400000") && !BenchPlan.reliableBootId("") && !BenchPlan.reliableBootId(null), "boot id cadangan jam dinding tidak andal");
        check(Boolean.TRUE.equals(BenchPlan.contaminated(2, true)) && Boolean.TRUE.equals(BenchPlan.contaminated(1, false)), "ada init() sebelumnya → tercemar");
        check(Boolean.FALSE.equals(BenchPlan.contaminated(0, true)), "boot andal & 0 init → tidak tercemar");
        check(BenchPlan.contaminated(0, false) == null, "review M-7: boot id tidak andal & 0 init → tidak diketahui (bukan 'tidak tercemar')");
        check(BenchPlan.initsBefore("boot-a", "x", "boot-a") == 0 && BenchPlan.initsBefore("boot-a", "-4", "boot-a") == 0 && BenchPlan.initsBefore("boot-a", "3", null) == 0, "hitungan rusak → 0");

        // ---- RB-04: papan angka 3×4
        check(Digits.KEYS.length == 12, "papan 3×4");
        check(Digits.press("12", "3", 12).equals("123") && Digits.press("123", Digits.BACK, 12).equals("12") && Digits.press("123", Digits.CLEAR, 12).isEmpty(), "angka, hapus, kosongkan");
        check(Digits.press("", Digits.BACK, 12).isEmpty() && Digits.press(null, "7", 12).equals("7"), "hapus pada kosong / null aman");
        check(Digits.press("123456789012", "3", 12).equals("123456789012"), "batas panjang");
        check(Digits.press("1a2", "x", 4).equals("12") && Digits.press("12", "", 4).equals("12"), "non-digit dibuang");

        // ---- RB-04/RL-04: sesi pemeliharaan & kunci PIN
        check(MaintenanceSession.minutes(null) == 5 && MaintenanceSession.minutes("x") == 5 && MaintenanceSession.minutes("0") == 0 && MaintenanceSession.minutes("99") == 30 && MaintenanceSession.minutes("-3") == 0, "durasi tersimpan (bawaan 5, jepit 0..30)");
        check(MaintenanceSession.parseMinutes("") == 5 && MaintenanceSession.parseMinutes("10") == 10 && throwsIae(() -> MaintenanceSession.parseMinutes("31")) && throwsIae(() -> MaintenanceSession.parseMinutes("a")), "isian durasi");
        MaintenanceSession s = new MaintenanceSession();
        check(!s.active(0) && !s.touch(0, 5), "belum PIN → tidak aktif");
        s.grant(1_000, 5);
        check(s.active(1_000 + 299_999) && !s.active(1_000 + 300_000), "sesi 5 menit");
        check(s.touch(200_000, 5) && s.active(200_000 + 299_000), "tindakan memperpanjang (bergeser)");
        check(s.remainingMs(200_000) == 300_000, "sisa sesi");
        check(!s.touch(200_000 + 300_001, 5) && !s.active(200_000 + 1), "lewat batas tanpa tindakan → habis, PIN lagi");
        s.grant(0, 5); check(!s.touch(1, 0) && !s.active(2), "durasi diubah ke 0 → sesi berakhir");
        s.grant(0, 0); check(!s.active(0), "0 menit → tanpa sesi");
        s.grant(0, 5); s.end(); check(!s.active(1) && s.remainingMs(1) == 0, "kunci sekarang");

        System.out.println("PASS: " + checks + " uji meja (port/daya/sunyi/ringkasan/urutan/papan angka/sesi) assertions");
    }
}
