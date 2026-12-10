package id.kubusteknologi.kn.u300.core;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Map;

/**
 * Pemeriksaan sambungan antena sebelum inventory agent (audit pra-perangkat 10 Des, RE-03). {@code getANT()} SDK selalu
 * mendaftar 16 port, jadi hanya {@code getAntennaConnectState()} yang bisa menunjukkan port profil tanpa antena. Mode
 * dari profil {@code agent_tuning.antenna_connect_check}: {@code block} (bawaan) = port profil yang tidak terbukti
 * tersambung, atau status yang tidak terbaca, → inventory tidak dimulai; {@code warn} = dicatat di laporan setelan lalu
 * tetap dimulai. Keandalan {@code isConnected()} di unit U300 BELUM dibuktikan (uji meja butir 1). Tanpa Android.
 */
public final class AntennaGuard {
    private AntennaGuard() {}

    public static final String BLOCK = "block";
    public static final String WARN = "warn";

    /** Nilai profil: kosong/null → {@code block}; selain {@code block}/{@code warn} → ditolak (profil tidak valid). */
    public static String mode(Object value) {
        if (value == null || JSONObject.NULL.equals(value)) return BLOCK;
        if (BLOCK.equals(value) || WARN.equals(value)) return (String) value;
        throw new IllegalArgumentException("agent_tuning.antenna_connect_check wajib block/warn.");
    }

    /** Port profil yang tidak terbukti tersambung: false, tidak ada di daftar, atau daftar tidak terbaca. Urutan profil. */
    public static List<String> missing(Map<Integer, Boolean> connected, Collection<String> wanted) {
        List<String> out = new ArrayList<>();
        if (wanted == null) return out;
        for (String id : wanted) {
            Boolean c;
            try {
                c = connected == null ? null : connected.get(Integer.parseInt(id.trim()));
            } catch (RuntimeException e) {
                c = null;
            }
            if (!Boolean.TRUE.equals(c)) out.add(id);
        }
        return out;
    }

    /**
     * Peringatan mode {@code warn} dari laporan setelan radio (review T2 M3): catatan langkah {@code antenna_connect} yang
     * tidak {@code ok} tetapi tidak menghentikan start; "" bila tidak ada. Ditampilkan di layar & telemetry agent.
     */
    public static String warning(JSONArray report) {
        if (report == null) return "";
        for (int i = 0; i < report.length(); i++) {
            JSONObject s = report.optJSONObject(i);
            if (s != null && "antenna_connect".equals(s.optString("item")) && !s.optBoolean("ok", false) && !s.optBoolean("blocks", true))
                return s.optString("note");
        }
        return "";
    }

    /**
     * Langkah laporan setelan radio (masuk {@code radio_setup} audit/telemetry).
     *
     * @param connected status per port (kunci = nomor port SDK) atau null bila tidak terbaca
     * @param error     galat pembacaan (null bila terbaca)
     * @return {@code ok} = semua port profil terbukti tersambung; {@code blocks} = inventory tidak boleh dimulai
     */
    public static JSONObject step(Map<Integer, Boolean> connected, String error, Collection<String> wanted, String mode) {
        boolean known = error == null && connected != null && !connected.isEmpty();
        List<String> missing = missing(known ? connected : null, wanted);
        boolean ok = known && missing.isEmpty();
        boolean blocks = !ok && !WARN.equals(mode);
        String note;
        if (ok) note = "port profil terdeteksi tersambung (getAntennaConnectState; keandalan dibuktikan uji meja butir 1)";
        else {
            String why = !known
                    ? "Status sambungan antena tidak terbaca (" + (error != null ? error : "getAntennaConnectState() kosong") + ")"
                    : "Antena tidak terdeteksi tersambung di port profil " + String.join(", ", missing) + " (getAntennaConnectState)";
            note = blocks
                    ? why + " — inventory tidak dimulai (agent_tuning.antenna_connect_check=block). Pasang antena/terminator 50 Ω atau hapus port dari antenna_ids."
                    : "PERINGATAN: " + why + " — inventory tetap dimulai (agent_tuning.antenna_connect_check=warn).";
        }
        try {
            JSONObject state = new JSONObject();
            if (connected != null) for (Map.Entry<Integer, Boolean> e : connected.entrySet())
                state.put(String.valueOf(e.getKey()), e.getValue() == null ? JSONObject.NULL : e.getValue());
            return new JSONObject().put("item", "antenna_connect").put("wanted", new JSONArray(wanted))
                    .put("connected", connected == null ? JSONObject.NULL : state).put("missing", new JSONArray(missing))
                    .put("mode", mode).put("ok", ok).put("blocks", blocks).put("note", note)
                    .put("error", error == null ? JSONObject.NULL : error);
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }
}
