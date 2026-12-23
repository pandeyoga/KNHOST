package id.kubusteknologi.kn.u300.core;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.TreeSet;

/**
 * B1 (audit 18 Des): uji meja hanya memancar pada region yang TERBUKTI 920–923 MHz di mode + sesi + boot ini.
 *
 * <ul>
 * <li>Bukti = butir 5 dengan "izinkan set region" pada kode KANDIDAT tercatat ({@link #CANDIDATES}; kode lain hanya
 *     dengan sakelar sadar + alasan, M15 review 18 Des): region diset + dibaca balik, inventory {@link #PROOF_MS} ms di
 *     SATU port pada daya uji dengan frequency point. TERBUKTI ({@link BandProof}, C1 review 18 Des) hanya bila CAKUPAN
 *     cukup — ≥ {@link #MIN_READS} bacaan berfrekuensi, ≥ {@link #MIN_DISTINCT} frekuensi berbeda, sebaran min–maks ≥
 *     {@link #MIN_SPAN_KHZ} kHz — DAN semuanya di 920–923 MHz → region DIBIARKAN terpasang (tidak dikembalikan) dan
 *     tercatat terbukti untuk mode + sesi + boot ini.</li>
 * <li>Cakupan kurang ({@code null}: termasuk tanpa bacaan — ulangi dengan tag di depan antena), ada frekuensi di luar
 *     pita ({@code false}), atau region tidak diterima firmware → region asal DIKEMBALIKAN, tidak terbukti, STOP (catat di
 *     KEPUTUSAN K-RFID-05). Kesimpulan pita tetap keputusan tim berdasarkan data yang dicatat.</li>
 * <li>Butir pemancar lain (1/2/3/7, 8 bila port dicentang) DITOLAK sebelum inventory apa pun bila region aktif (dibaca
 *     dari SDK saat butir mulai) ≠ region terbukti. Bukti pita butir 5 sendiri = satu-satunya pancaran sebelum bukti.
 *     Tidak ada sakelar pengecualian.</li>
 * <li>Pengikatan = pola konfirmasi kabel ({@link BenchPorts#confirmationToken}): ganti mode, sesi baru, atau reboot
 *     membatalkan bukti. Butir 5 dengan izin yang tidak membuktikan pita (termasuk ditolak/gagal) juga menghapusnya.</li>
 * </ul>
 * Tanpa Android (teruji host).
 */
public final class BenchRegion {
    private BenchRegion() {}

    /** Kunci tabel state lokal (production-v1.db, sama dengan konfirmasi kabel) penyimpan token bukti. */
    public static final String STATE_KEY = "bench_region_proven";
    /** Opsi butir: kode region terbukti untuk mode + sesi + boot ini (-1 = belum ada), diisi dialog dari token. */
    public static final String OPTION = "proven_region";
    /** Region "pabrik" tiruan mode SIMULASI (probe simulasi melapor 2 = China2 920–925 MHz, bukan pita Indonesia). */
    public static final int SIM_FACTORY_REGION = 2;
    private static final String MARK = "|region:";

    // ---- C1 (review 18 Des): ambang bukti pita — SATU tempat; dicatat di hasil (band_proof.thresholds) & pesan layar.
    // Pita 920–923 MHz dengan jarak kanal 500/600 kHz hanya memuat ±5–6 kanal: MIN_DISTINCT 5 dan sebaran 1 MHz masih
    // tercapai (5 kanal × 500 kHz = sebaran 2 MHz); jendela 15 dtk = puluhan lompatan kanal pada dwell 200–400 ms.
    /** Lama inventory bukti pita (satu port, daya uji). */
    public static final int PROOF_MS = 15_000;
    /** Minimal bacaan yang membawa frequency point (≠ 0). */
    public static final int MIN_READS = 30;
    /** Minimal frekuensi berbeda (dibulatkan ke kHz). */
    public static final int MIN_DISTINCT = 5;
    /** Minimal sebaran frekuensi maks − min, kHz (1,0 MHz). */
    public static final int MIN_SPAN_KHZ = 1_000;
    /** Batas pita Indonesia (inklusif), kHz — sama dengan {@link BenchStats#BAND_LOW_MHZ}/{@link BenchStats#BAND_HIGH_MHZ}. */
    public static final long BAND_LOW_KHZ = Math.round(BenchStats.BAND_LOW_MHZ * 1000), BAND_HIGH_KHZ = Math.round(BenchStats.BAND_HIGH_MHZ * 1000);

    // ---- M15 (review 18 Des): kode region yang boleh diisi butir 5 tanpa sakelar sadar.
    /** Kandidat tercatat (README "Batas penting" 3; KEPUTUSAN K-RFID-05): 63 = 0x3F, kandidat Indonesia 920–923 MHz. */
    public static final int[] CANDIDATES = {63};
    /** Alasan sakelar "kode di luar daftar kandidat" minimal sekian huruf (pola skrip lab `--alasan-cek-antena`). */
    public static final int MIN_OVERRIDE_REASON = 10;
    public static final String OPTION_OVERRIDE = "region_code_override", OPTION_OVERRIDE_REASON = "region_code_reason";

    public static boolean candidate(int code) { for (int c : CANDIDATES) if (c == code) return true; return false; }

    public static String candidatesText() {
        StringBuilder b = new StringBuilder();
        for (int c : CANDIDATES) { if (b.length() > 0) b.append(", "); b.append(c); }
        return b.toString();
    }

    /**
     * M15: kode region butir 5 dengan izin set region. {@code null} = boleh; selain itu alasan penolakan (tidak memancar).
     * Kandidat tercatat selalu boleh; kode lain hanya dengan sakelar sadar dan alasan ≥ {@link #MIN_OVERRIDE_REASON} huruf.
     */
    public static String codeRefusal(int code, boolean override, String reason) {
        if (candidate(code)) return null;
        if (!override)
            return "Kode region " + code + " bukan kandidat tercatat (" + candidatesText() + ") — tidak memancar. Salah ketik (mis. 2 = "
                    + "China2, 8 = FCC) memancar di luar pita. Kode lain hanya dengan centang 'kode di luar daftar kandidat' + alasan "
                    + "(tercatat di hasil; keputusan tim, catat di KEPUTUSAN K-RFID-05).";
        String r = reason == null ? "" : reason.trim();
        if (r.length() < MIN_OVERRIDE_REASON)
            return "Kode region " + code + " di luar daftar kandidat: alasan wajib ≥ " + MIN_OVERRIDE_REASON + " huruf (tercatat di hasil) — tidak memancar.";
        return null;
    }

    /** Token bukti: mode + sesi + boot (token konfirmasi kabel) + kode region. {@code null} bila run/boot kosong. */
    public static String proofToken(boolean device, String run, String bootId, int region) {
        String base = BenchPorts.confirmationToken(device, run, bootId);
        if (base == null || region < 0 || region > 255) return null;
        return base + MARK + region;
    }

    /** Kode region yang terbukti untuk mode, sesi DAN boot ini; -1 bila belum ada, token lain, atau rusak. */
    public static int proven(String stored, boolean device, String run, String bootId) {
        String base = BenchPorts.confirmationToken(device, run, bootId);
        if (base == null || stored == null || !stored.startsWith(base + MARK)) return -1;
        String code = stored.substring(base.length() + MARK.length());
        if (!code.matches("[0-9]{1,3}")) return -1;
        int n = Integer.parseInt(code);
        return n <= 255 ? n : -1;
    }

    /** Butir yang wajib region terbukti sebelum memancar: semua butir pemancar KECUALI bukti pita butir 5. */
    public static boolean requiresProof(int item, boolean allowRegion, boolean anyPortSelected) {
        return item != 5 && BenchPlan.transmits(item, allowRegion, anyPortSelected);
    }

    /** Bukti pita lulus hanya bila region diterima (baca-balik = kode) DAN {@link BandProof} = terbukti (cakupan + pita). */
    public static boolean bandProven(boolean accepted, BandProof proof) {
        return accepted && proof != null && Boolean.TRUE.equals(proof.verdict);
    }

    private static String mhz(long khz) { return String.format(Locale.ROOT, "%.3f", khz / 1000.0).replace('.', ','); }

    /**
     * C1: penilaian bukti pita dari frequency point bacaan (MHz; 0/NaN = tidak dilaporkan, dikecualikan).
     * {@link #verdict}: {@code FALSE} = ada frekuensi di luar 920–923 MHz (berapa pun cakupannya); {@code null} = cakupan
     * kurang (termasuk tanpa bacaan) — belum terbukti, ulangi; {@code TRUE} = semua ambang terpenuhi dan semua di pita.
     */
    public static final class BandProof {
        public final Boolean verdict;
        public final int reads, readsWithFrequency, distinct;
        public final long minKhz, maxKhz, spanKhz;
        public final List<Long> frequenciesKhz = new ArrayList<>(), outsideKhz = new ArrayList<>();
        public final List<String> shortfalls = new ArrayList<>();

        private BandProof(float[] freqMhz) {
            TreeSet<Long> all = new TreeSet<>(), out = new TreeSet<>();
            int n = 0;
            if (freqMhz != null) for (float f : freqMhz) {
                if (f == 0f || Float.isNaN(f) || Float.isInfinite(f)) continue;
                long k = Math.round(f * 1000.0);
                n++; all.add(k);
                if (k < BAND_LOW_KHZ || k > BAND_HIGH_KHZ) out.add(k);
            }
            reads = freqMhz == null ? 0 : freqMhz.length; readsWithFrequency = n; distinct = all.size();
            frequenciesKhz.addAll(all); outsideKhz.addAll(out);
            minKhz = all.isEmpty() ? 0 : all.first(); maxKhz = all.isEmpty() ? 0 : all.last(); spanKhz = maxKhz - minKhz;
            if (n < MIN_READS) shortfalls.add(n + " bacaan berfrekuensi (min " + MIN_READS + ")");
            if (distinct < MIN_DISTINCT) shortfalls.add(distinct + " frekuensi berbeda (min " + MIN_DISTINCT + ")");
            if (spanKhz < MIN_SPAN_KHZ) shortfalls.add("sebaran " + mhz(spanKhz) + " MHz (min " + mhz(MIN_SPAN_KHZ) + ")");
            verdict = !out.isEmpty() ? Boolean.FALSE : shortfalls.isEmpty() ? Boolean.TRUE : null;
        }

        public static BandProof of(float[] freqMhz) { return new BandProof(freqMhz); }

        /** Ringkasan untuk pesan layar: jumlah bacaan, frekuensi berbeda, min–maks. */
        public String summary() {
            return readsWithFrequency + " bacaan berfrekuensi, " + distinct + " frekuensi berbeda"
                    + (distinct == 0 ? "" : ", " + mhz(minKhz) + "–" + mhz(maxKhz) + " MHz");
        }

        /** Data hasil butir: angka, daftar frekuensi (MHz), frekuensi di luar pita, kekurangan cakupan, ambang yang dipakai. */
        public JSONObject json() {
            try {
                JSONArray fs = new JSONArray(), os = new JSONArray(), sf = new JSONArray();
                for (Long k : frequenciesKhz) fs.put((Object) (k / 1000.0));   // put(Object): Android put(double) melempar JSONException
                for (Long k : outsideKhz) os.put((Object) (k / 1000.0));
                for (String x : shortfalls) sf.put(x);
                JSONObject t = new JSONObject().put("proof_ms", PROOF_MS).put("min_reads_with_frequency", MIN_READS)
                        .put("min_distinct", MIN_DISTINCT).put("min_span_mhz", (Object) (MIN_SPAN_KHZ / 1000.0))
                        .put("band_mhz", new JSONArray().put((Object) BenchStats.BAND_LOW_MHZ).put((Object) BenchStats.BAND_HIGH_MHZ));
                return new JSONObject().put("verdict", verdict == null ? JSONObject.NULL : verdict).put("reads", reads)
                        .put("reads_with_frequency", readsWithFrequency).put("distinct", distinct)
                        .put("min_mhz", distinct == 0 ? JSONObject.NULL : (Object) (minKhz / 1000.0))
                        .put("max_mhz", distinct == 0 ? JSONObject.NULL : (Object) (maxKhz / 1000.0))
                        .put("span_mhz", (Object) (spanKhz / 1000.0)).put("frequencies_mhz", fs).put("outside_mhz", os)
                        .put("shortfalls", sf).put("thresholds", t);
            } catch (JSONException e) {
                throw new IllegalStateException(e);
            }
        }
    }

    /**
     * Pemeriksaan di awal butir pemancar (status SDK terbaru, sebelum setANT/daya/inventory).
     * @return {@code null} = boleh memancar; selain itu alasan penolakan untuk operator.
     */
    public static String refusal(int provenRegion, int currentRegion) {
        if (provenRegion < 0)
            return "Region aktif " + show(currentRegion) + " belum terbukti 920–923 MHz di mode, sesi dan boot ini — tidak memancar. "
                    + "Jalankan dulu butir 5 dengan 'Izinkan set region' dan tag di depan antena (bukti pita).";
        if (currentRegion != provenRegion)
            return "Region aktif " + show(currentRegion) + " ≠ region terbukti " + provenRegion + " (butir 5, mode/sesi/boot ini) — tidak "
                    + "memancar. Region berubah sesudah bukti (aplikasi lain, terapkan profil, init ulang?): jalankan lagi butir 5 dengan "
                    + "'Izinkan set region' dan tag di depan antena.";
        return null;
    }

    /** Pemeriksaan dialog (sebelum SDK dibaca): hanya ada/tidaknya bukti; region aktif diperiksa lagi di awal butir. */
    public static String missingProof(int provenRegion) {
        return provenRegion >= 0 ? null : "Region belum terbukti 920–923 MHz di mode, sesi dan boot ini — butir pemancar ditolak "
                + "(tidak memancar). Jalankan dulu butir 5 dengan 'Izinkan set region' dan tag di depan antena.";
    }

    /**
     * Frequency point tiruan mode SIMULASI (C1: syarat bukti sama dengan PERANGKAT): kandidat 63 = 6 kanal 920,25–922,75 MHz
     * × 8 lompatan (48 bacaan → terbukti); kode lain (hanya dengan sakelar sadar) = tabel lebar sampai 924,375 MHz (di luar
     * pita → STOP).
     */
    public static float[] simulatedFrequencies(int code) {
        float[] ch = code == BenchPlan.DEFAULT_REGION ? new float[]{920.25f, 920.75f, 921.25f, 921.75f, 922.25f, 922.75f}
                : new float[]{920.625f, 921.625f, 922.625f, 923.625f, 924.375f};
        float[] f = new float[ch.length * 8];
        for (int i = 0; i < f.length; i++) f[i] = ch[i % ch.length];
        return f;
    }

    public static String keptMessage(int region, BandProof proof) {
        return "Region " + region + " terbukti 920–923 MHz dan dibiarkan terpasang (" + (proof == null ? "" : proof.summary() + "; ")
                + "berlaku untuk mode, sesi dan boot ini; butir pemancar 1/2/3/7/8 hanya jalan selama region aktif = " + region
                + "). Kesimpulan pita = keputusan tim: catat angka ini di KEPUTUSAN K-RFID-05 sebelum uji lab ERP.";
    }

    public static String stopMessage(String reason) {
        return "Pita belum terbukti / di luar 920–923 MHz — STOP, jangan lanjut butir pemancar, catat di KEPUTUSAN K-RFID-05"
                + (reason == null || reason.isEmpty() ? "." : " (" + reason + ").");
    }

    /**
     * Hasil butir 5 dengan izin set region — keputusan simpan/kembalikan region dan teks layar dalam satu tempat.
     * {@link #restore} = region asal wajib dikembalikan; {@code false} HANYA bila pita terbukti (atau set tidak dicoba).
     */
    public static final class Outcome {
        public final boolean proven, restore;
        public final int before, wanted;
        public final String message;

        private Outcome(boolean proven, boolean restore, int before, int wanted, String message) {
            this.proven = proven; this.restore = restore; this.before = before; this.wanted = wanted; this.message = message;
        }

        /** Region {@code wanted} sudah diset (diterima = baca-balik sama); {@code proof} = hasil bukti pita (null bila tidak dijalankan). */
        public static Outcome of(int before, int wanted, boolean accepted, BandProof proof) {
            if (bandProven(accepted, proof)) return new Outcome(true, false, before, wanted, keptMessage(wanted, proof));
            String why;
            if (!accepted) why = "region " + wanted + " tidak diterima firmware (baca-balik berbeda)";
            else if (proof == null) why = "bukti pita tidak dijalankan";
            else if (Boolean.FALSE.equals(proof.verdict)) {
                StringBuilder o = new StringBuilder();
                for (Long k : proof.outsideKhz) { if (o.length() > 0) o.append(", "); o.append(mhz(k)); }
                why = "ada frekuensi terukur di luar 920–923 MHz: " + o + " MHz (" + proof.summary() + ")";
            } else why = "cakupan belum cukup: " + String.join(", ", proof.shortfalls) + " — ulangi dengan tag tepat di depan antena";
            return new Outcome(false, true, before, wanted, stopMessage(why + "; region asal " + before + " dikembalikan"));
        }

        /** Set region tidak dicoba (region asal tidak terbaca): tidak terbukti, tidak ada yang perlu dikembalikan. */
        public static Outcome skipped(int before, int wanted) {
            return new Outcome(false, false, before, wanted, stopMessage("region asal tidak terbaca (" + before + ") — set region " + wanted + " dilewati"));
        }

        /** Tulis ke data hasil butir: {@code region_proven}, {@code region_kept}, {@code region_proven_code}, {@code region_message}. */
        public void write(JSONObject data) {
            try {
                data.put("region_proven", proven).put("region_kept", proven).put("region_message", message);
                if (proven) data.put("region_proven_code", wanted);
                else data.remove("region_proven_code");
            } catch (JSONException e) {
                throw new IllegalStateException(e);
            }
        }
    }

    /**
     * Nilai state sesudah butir 5: {@code null} = biarkan (butir 5 baca saja); {@code ""} = hapus bukti (butir 5 dengan
     * izin yang TIDAK membuktikan pita — termasuk ditolak/gagal sebelum bukti); token = region terbukti & dibiarkan.
     */
    public static String afterItem5(JSONObject options, JSONObject data, boolean device, String run, String bootId) {
        if (options == null || !options.optBoolean("allow_region")) return null;
        if (data == null || !data.optBoolean("region_proven") || !data.optBoolean("region_kept")) return "";
        String token = proofToken(device, run, bootId, data.optInt("region_proven_code", -1));
        return token == null ? "" : token;
    }

    private static String show(int region) { return region < 0 ? "(tidak terbaca " + region + ")" : String.valueOf(region); }
}
