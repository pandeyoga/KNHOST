package id.kubusteknologi.kn.u300.core;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

/**
 * Pilihan port uji meja (audit RB-01/RB-09). Fakta SDK (javap): {@code getANT()} selalu 16 entri apa pun jumlah port
 * fisik; {@code getAntennaConnectState()} melapor {@code isConnected()} per port; {@code getAntennaPower(ant)} = -1
 * untuk port yang tidak dikenal. Aturan: hanya port yang dicentang operator yang aktif; butir pemancar menolak port
 * yang tidak terdeteksi tersambung kecuali operator sengaja mengabaikan status itu (keandalan status SDK belum
 * terbukti di unit — UNVERIFIED); port lain DIMATIKAN dan baca-balik wajib cocok.
 */
public final class BenchPorts {
    private BenchPorts() {}

    public static final int SDK_PORTS = 16;

    /**
     * Port yang ditampilkan di dialog: port yang dayanya terbaca (≥ 0, daftar {@code getAntennaPower()}) ∪ port yang
     * terdeteksi tersambung. Keduanya kosong (status tak terbaca) → 1..fallback, tanpa pra-centang.
     */
    public static List<Integer> candidates(Map<Integer, Boolean> connected, Map<Integer, Integer> power, int fallback) {
        TreeSet<Integer> out = new TreeSet<>();
        if (power != null) for (Map.Entry<Integer, Integer> e : power.entrySet()) if (valid(e.getKey()) && e.getValue() != null && e.getValue() >= 0) out.add(e.getKey());
        if (connected != null) for (Map.Entry<Integer, Boolean> e : connected.entrySet()) if (valid(e.getKey()) && Boolean.TRUE.equals(e.getValue())) out.add(e.getKey());
        if (out.isEmpty()) for (int p = 1; p <= Math.min(SDK_PORTS, Math.max(1, fallback)); p++) out.add(p);
        return new ArrayList<>(out);
    }

    /**
     * Pra-centang: HANYA port yang {@code isConnected()==true}, dan HANYA setelah operator mencocokkan status
     * "terdeteksi" dengan kabel nyata di sesi ini. Status SDK belum terbukti di unit: true palsu (mis. firmware mengisi
     * 0xFF) tanpa konfirmasi akan mencentang port terbuka → sebelum konfirmasi tidak ada port yang dicentang.
     */
    public static Set<Integer> preselected(Map<Integer, Boolean> connected, Collection<Integer> candidates, boolean confirmedThisSession) {
        TreeSet<Integer> out = new TreeSet<>();
        if (!confirmedThisSession || connected == null || candidates == null) return out;
        for (Integer p : candidates) if (p != null && Boolean.TRUE.equals(connected.get(p))) out.add(p);
        return out;
    }

    /**
     * Token konfirmasi "status terdeteksi sudah dicocokkan dengan kabel": mode + sesi (run) + boot. Konfirmasi di
     * SIMULASI (data tiruan) tidak berlaku di PERANGKAT, sesi baru dan reboot membatalkannya (review N-1/N-2);
     * memindahkan antena = operator memulai sesi baru atau membatalkan konfirmasi. {@code null} bila run/boot kosong.
     */
    public static String confirmationToken(boolean device, String run, String bootId) {
        if (run == null || run.isEmpty() || bootId == null || bootId.isEmpty()) return null;
        return (device ? "perangkat" : "simulasi") + "|" + run + "|" + bootId;
    }

    /** Konfirmasi tersimpan berlaku hanya untuk mode, sesi DAN boot yang sama persis. */
    public static boolean confirmed(String stored, boolean device, String run, String bootId) {
        String token = confirmationToken(device, run, bootId);
        return token != null && token.equals(stored);
    }

    /**
     * Pemeriksaan pilihan sebelum butir berjalan (dialog) dan sekali lagi di awal butir dengan status terbaru.
     * Butir pemancar juga butuh konfirmasi pencocokan status terdeteksi ↔ kabel nyata di sesi ini.
     *
     * @return {@code null} = boleh; selain itu alasan penolakan untuk operator.
     */
    public static String refusal(Set<Integer> selected, Map<Integer, Boolean> connected, boolean ignoreConnectState, boolean transmitting, boolean confirmedThisSession) {
        if (selected == null || selected.isEmpty())
            return transmitting ? "Tidak ada port dipilih — butir pemancar ditolak (tidak memancar)." : "Tidak ada port dipilih.";
        List<Integer> outside = new ArrayList<>();
        for (Integer p : selected) if (!valid(p)) outside.add(p);
        if (!outside.isEmpty()) return "Port di luar 1.." + SDK_PORTS + ": " + join(outside) + ".";
        if (!transmitting) return null;
        if (!confirmedThisSession)
            return "Status 'terdeteksi' belum dicocokkan dengan kabel nyata di sesi ini — tidak memancar. Cocokkan label setiap "
                    + "port dengan kabel antena/terminator, lalu centang konfirmasi pencocokan.";
        if (ignoreConnectState) return null;
        List<Integer> missing = new ArrayList<>();
        for (Integer p : selected) if (connected == null || !Boolean.TRUE.equals(connected.get(p))) missing.add(p);
        if (missing.isEmpty()) return null;
        return "Port " + join(missing) + " tidak terdeteksi tersambung (getAntennaConnectState) — tidak memancar. Pasang antena "
                + "atau terminator 50 Ω, atau centang 'abaikan status sambungan' HANYA bila sudah dipastikan terpasang.";
    }

    /** Mask setANT: port terpilih aktif, SEMUA port lain (termasuk ANT5..16 yang mungkin tidak ada) dimatikan. */
    public static Map<Integer, Boolean> enableOnly(Collection<Integer> sdkPorts, Set<Integer> selected) {
        Map<Integer, Boolean> out = new TreeMap<>();
        if (sdkPorts != null) for (Integer p : sdkPorts) if (p != null) out.put(p, selected != null && selected.contains(p));
        return out;
    }

    /** Baca-balik {@code getANT()} cocok: setiap port terpilih aktif dan port lain mati. Kosong/null → tidak cocok. */
    public static boolean readbackMatches(Map<Integer, Boolean> readback, Set<Integer> selected) {
        if (readback == null || readback.isEmpty() || selected == null || selected.isEmpty()) return false;
        for (Integer p : selected) if (!Boolean.TRUE.equals(readback.get(p))) return false;
        for (Map.Entry<Integer, Boolean> e : readback.entrySet()) if (!selected.contains(e.getKey()) && !Boolean.FALSE.equals(e.getValue())) return false;
        return true;
    }

    /** Port terkecil yang dipilih (bukti pita butir 5 memakai SATU port); -1 bila kosong. */
    public static int first(Set<Integer> selected) {
        if (selected == null || selected.isEmpty()) return -1;
        return new TreeSet<>(selected).first();
    }

    /** Port sapuan daya butir 6: terpilih ∩ daya asal terbaca (≥ 0). Port lain dilewati ("tidak terbaca"). */
    public static List<Integer> sweepPorts(Map<Integer, Integer> original, Set<Integer> selected) {
        List<Integer> out = new ArrayList<>();
        if (selected == null || original == null) return out;
        for (Integer p : new TreeSet<>(selected)) { Integer v = original.get(p); if (v != null && v >= 0) out.add(p); }
        return out;
    }

    public static String join(Collection<Integer> ports) {
        StringBuilder b = new StringBuilder();
        if (ports != null) for (Integer p : new TreeSet<>(ports)) { if (b.length() > 0) b.append(','); b.append(p); }
        return b.toString();
    }

    // ------------------------------------------------------------ JSON ↔ peta port (probe dialog, data hasil)
    public static Map<Integer, Boolean> flags(JSONObject o) {
        Map<Integer, Boolean> out = new TreeMap<>();
        if (o == null) return out;
        for (Iterator<String> it = o.keys(); it.hasNext(); ) {
            String k = it.next();
            Integer p = port(k);
            Object v = o.opt(k);
            if (p != null && v instanceof Boolean) out.put(p, (Boolean) v);
        }
        return out;
    }

    public static Map<Integer, Integer> values(JSONObject o) {
        Map<Integer, Integer> out = new TreeMap<>();
        if (o == null) return out;
        for (Iterator<String> it = o.keys(); it.hasNext(); ) {
            String k = it.next();
            Integer p = port(k);
            Object v = o.opt(k);
            if (p != null && v instanceof Number) out.put(p, ((Number) v).intValue());
        }
        return out;
    }

    public static JSONObject json(Map<Integer, ?> m) {
        JSONObject o = new JSONObject();
        if (m == null) return o;
        try {
            for (Map.Entry<Integer, ?> e : new TreeMap<>(m).entrySet()) o.put(String.valueOf(e.getKey()), e.getValue() == null ? JSONObject.NULL : e.getValue());
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
        return o;
    }

    public static JSONArray array(Collection<Integer> ports) {
        JSONArray a = new JSONArray();
        if (ports != null) for (Integer p : new TreeSet<>(ports)) a.put(p);
        return a;
    }

    /** Pilihan port dari opsi butir ({@code "ports":[1,2]}); nilai rusak diabaikan. */
    public static Set<Integer> selection(JSONArray a) {
        TreeSet<Integer> out = new TreeSet<>();
        if (a == null) return out;
        for (int i = 0; i < a.length(); i++) { Object v = a.opt(i); if (v instanceof Number) out.add(((Number) v).intValue()); }
        return out;
    }

    /** Port aktif dari peta enable. */
    public static Set<Integer> enabled(Map<Integer, Boolean> m) {
        TreeSet<Integer> out = new TreeSet<>();
        if (m != null) for (Map.Entry<Integer, Boolean> e : m.entrySet()) if (Boolean.TRUE.equals(e.getValue())) out.add(e.getKey());
        return out;
    }

    private static boolean valid(Integer p) { return p != null && p >= 1 && p <= SDK_PORTS; }

    private static Integer port(String k) {
        try {
            int p = Integer.parseInt(k.trim());
            return valid(p) ? p : null;
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
