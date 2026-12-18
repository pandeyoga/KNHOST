package id.kubusteknologi.kn.u300.core;

import org.json.JSONException;
import org.json.JSONObject;

/**
 * B1 (audit 18 Des): uji meja hanya memancar pada region yang TERBUKTI 920–923 MHz di mode + sesi + boot ini.
 *
 * <ul>
 * <li>Bukti = butir 5 dengan "izinkan set region": region diset + dibaca balik, inventory 2 dtk di SATU port pada daya
 *     uji dengan frequency point. Frekuensi terukur SELURUHNYA di 920–923 MHz ({@code band_within_920_923 == true}) →
 *     region DIBIARKAN terpasang (tidak dikembalikan) dan tercatat terbukti untuk mode + sesi + boot ini.</li>
 * <li>Tanpa bacaan ({@code null}), ada frekuensi di luar pita ({@code false}), atau region tidak diterima firmware →
 *     region asal DIKEMBALIKAN, tidak terbukti, STOP (catat di KEPUTUSAN K-RFID-05).</li>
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

    /** Bukti pita lulus hanya bila region diterima (baca-balik = kode) DAN semua frekuensi terlapor di 920–923 MHz. */
    public static boolean bandProven(boolean accepted, Boolean withinBand) {
        return accepted && Boolean.TRUE.equals(withinBand);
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

    public static String keptMessage(int region) {
        return "Region " + region + " terbukti 920–923 MHz dan dibiarkan terpasang (berlaku untuk mode, sesi dan boot ini; "
                + "butir pemancar 1/2/3/7/8 hanya jalan selama region aktif = " + region + ").";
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

        /** Region {@code wanted} sudah diset (diterima = baca-balik sama) dan bukti pita dijalankan bila diterima. */
        public static Outcome of(int before, int wanted, boolean accepted, Boolean withinBand) {
            if (bandProven(accepted, withinBand)) return new Outcome(true, false, before, wanted, keptMessage(wanted));
            String why = !accepted ? "region " + wanted + " tidak diterima firmware (baca-balik berbeda)"
                    : withinBand == null ? "tidak ada frekuensi terbaca — tanpa tag/bacaan; ulangi dengan tag di depan antena"
                    : "ada frekuensi terukur di luar 920–923 MHz";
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
