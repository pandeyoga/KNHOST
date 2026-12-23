package id.kubusteknologi.kn.u300.core;

import java.util.Collection;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

/**
 * Daya uji meja (audit RB-02). Indonesia 920–923 MHz: batas ±400 mW EIRP (≈26 dBm) → dengan antena 12 dBi
 * ±15–16 dBm konduksi (KEPUTUSAN_GATE_RFID §2). Daya bawaan modul tidak diketahui (bisa 30 dBm). Aturan: daya uji
 * diterapkan ke port terpilih lalu dibaca balik; memancar DITOLAK bila ada port yang baca-baliknya di atas isian atau
 * tidak terbaca. Isian operator dibatasi 5–16 dBm: batas atas = batas daya konduksi bawaan agent
 * ({@link RadioSetup#DEFAULT_MAX_CONDUCTED_DBM}, K10 audit 18 Des — dulu 20 dBm ≈ 32 dBm EIRP dengan antena 12 dBi).
 */
public final class BenchPower {
    private BenchPower() {}

    public static final int DEFAULT_DBM = 15;
    public static final int MIN_DBM = 5;
    public static final int MAX_DBM = RadioSetup.DEFAULT_MAX_CONDUCTED_DBM;

    /** Isian "daya uji (dBm)": kosong → bawaan 15; bukan angka / di luar 5..16 → ditolak dengan pesan operator. */
    public static int parse(String text) {
        String v = text == null ? "" : text.trim();
        if (v.isEmpty()) return DEFAULT_DBM;
        if (!v.matches("[0-9]{1,2}")) throw new IllegalArgumentException("Daya uji harus angka " + MIN_DBM + "–" + MAX_DBM + " dBm.");
        int n = Integer.parseInt(v);
        if (n < MIN_DBM || n > MAX_DBM) throw new IllegalArgumentException("Daya uji harus " + MIN_DBM + "–" + MAX_DBM + " dBm (bawaan " + DEFAULT_DBM
                + "; maks " + MAX_DBM + " = batas daya konduksi bawaan agent untuk antena 12 dBi).");
        return n;
    }

    /** Nilai opsi tersimpan; di luar rentang → bawaan (fail-closed ke 15, bukan ke daya modul). */
    public static int sanitize(int dbm) { return dbm >= MIN_DBM && dbm <= MAX_DBM ? dbm : DEFAULT_DBM; }

    /** Port terpilih yang melanggar: baca-balik tidak ada / &lt; 0 (tak terbaca) / &gt; batas. Kosong = boleh memancar. */
    public static Map<Integer, Integer> violations(Map<Integer, Integer> readback, Collection<Integer> selected, int capDbm) {
        Map<Integer, Integer> out = new TreeMap<>();
        if (selected == null) return out;
        for (Integer p : new TreeSet<>(selected)) {
            Integer v = readback == null ? null : readback.get(p);
            if (v == null || v < 0 || v > capDbm) out.put(p, v == null ? -1 : v);
        }
        return out;
    }

    /** @return {@code null} bila boleh memancar; selain itu alasan penolakan. */
    public static String refusal(Map<Integer, Integer> violations, int capDbm) {
        if (violations == null || violations.isEmpty()) return null;
        StringBuilder b = new StringBuilder();
        for (Map.Entry<Integer, Integer> e : violations.entrySet()) {
            if (b.length() > 0) b.append("; ");
            b.append("port ").append(e.getKey()).append(' ').append(e.getValue() < 0 ? "tidak terbaca" : e.getValue() + " dBm");
        }
        return "Daya baca-balik melebihi batas uji " + capDbm + " dBm atau tidak terbaca (" + b + ") — tidak memancar.";
    }

    /**
     * Review akhir M-7 (butir 5): firmware bisa mengatur ulang daya/antena saat region berganti → sesudah
     * {@code setFrequencyMode} daya port terpilih dan mask antena DIBACA ULANG sebelum inventory bukti pita.
     * @return {@code null} bila boleh memancar; selain itu alasan penolakan (daya &gt; batas / tak terbaca, atau mask
     *         bukan lagi HANYA port terpilih).
     */
    public static String afterRegionChange(Map<Integer, Integer> power, Map<Integer, Boolean> mask, Set<Integer> selected, int capDbm) {
        String p = refusal(violations(power, selected, capDbm), capDbm);
        if (p != null) return "Sesudah set region: " + p;
        if (!BenchPorts.readbackMatches(mask, selected)) {
            String now = mask == null || mask.isEmpty() ? "tidak terbaca" : BenchPorts.join(BenchPorts.enabled(mask));
            return "Sesudah set region: antena aktif berubah (baca-balik " + (now.isEmpty() ? "tidak ada port aktif" : now)
                    + ", seharusnya HANYA port " + BenchPorts.join(selected) + ") — tidak memancar.";
        }
        return null;
    }
}
