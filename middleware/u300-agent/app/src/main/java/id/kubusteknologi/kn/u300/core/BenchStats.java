package id.kubusteknologi.kn.u300.core;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;
import java.util.TreeSet;

/**
 * Ringkasan data uji meja yang jujur (audit RB-06/RB-07/RB-08/RB-11): min/maks hanya dari bacaan sah (tanpa bacaan
 * sah → null, bukan 0 / -200), phase & frekuensi per putaran (0 = tidak dilaporkan SDK), bukti pita region dari
 * frequency point, penanda representatif butir 7. Tanpa Android.
 */
public final class BenchStats {
    private BenchStats() {}

    /** Butir 7 hanya representatif untuk muatan gate bila tag di depan antena ≥ 20 (target 50–100). */
    public static final int REPRESENTATIVE_TAGS = 20;
    /** Pita acuan Indonesia (KEPUTUSAN_GATE_RFID §2) untuk bukti region butir 5. */
    public static final double BAND_LOW_MHZ = 920.0, BAND_HIGH_MHZ = 923.0;
    /** Paling banyak frekuensi distinct yang dicantumkan. */
    public static final int MAX_DISTINCT = 64;

    /** RSSI mentah SDK (string locale): jumlah per jenis + min/maks dari bacaan sah saja. */
    public static JSONObject rssi(List<String> raw) {
        int n = 0, valid = 0, missing = 0, invalid = 0, comma = 0;
        double min = Double.POSITIVE_INFINITY, max = Double.NEGATIVE_INFINITY;
        if (raw != null) for (String r : raw) {
            n++;
            int k = Parse.rssiKind(r);
            if (k == Parse.RSSI_MISSING) missing++;
            else if (k == Parse.RSSI_INVALID) invalid++;
            else {
                Double v = Parse.rssi(r);
                if (v == null) { invalid++; } else { valid++; min = Math.min(min, v); max = Math.max(max, v); }
            }
            if (r != null && r.contains(",")) comma++;
        }
        return obj("reads", n, "valid", valid, "missing_or_na", missing, "invalid", invalid, "comma_decimal", comma,
                "parsed_min", valid == 0 ? null : min, "parsed_max", valid == 0 ? null : max, "no_reads", n == 0);
    }

    /** Phase & frequency point satu putaran; nilai 0 = tidak dilaporkan (dikecualikan dari min/maks/distinct). */
    public static JSONObject phaseFrequency(int[] phase, float[] freqMhz) {
        int n = Math.max(phase == null ? 0 : phase.length, freqMhz == null ? 0 : freqMhz.length);
        int pNon = 0, pMin = Integer.MAX_VALUE, pMax = Integer.MIN_VALUE;
        if (phase != null) for (int p : phase) if (p != 0) { pNon++; pMin = Math.min(pMin, p); pMax = Math.max(pMax, p); }
        TreeSet<Long> khz = new TreeSet<>();
        int fNon = 0;
        if (freqMhz != null) for (float f : freqMhz) if (f != 0f && !Float.isNaN(f) && !Float.isInfinite(f)) { fNon++; khz.add(Math.round(f * 1000.0)); }
        JSONArray distinct = new JSONArray();
        int i = 0;
        for (Long k : khz) { if (i++ >= MAX_DISTINCT) break; distinct.put((Object) (k / 1000.0)); } // put(Object): Android put(double) melempar JSONException
        return obj("reads", n, "phase_nonzero", pNon, "phase_min", pNon == 0 ? null : pMin, "phase_max", pNon == 0 ? null : pMax,
                "frequency_nonzero", fNon, "frequency_min_mhz", khz.isEmpty() ? null : khz.first() / 1000.0,
                "frequency_max_mhz", khz.isEmpty() ? null : khz.last() / 1000.0, "frequency_distinct_count", khz.size(),
                "frequency_distinct_mhz", distinct);
    }

    /** Semua frekuensi terlapor di dalam [low, high] MHz? {@code null} bila tidak ada frekuensi (bukan bukti). */
    public static Boolean withinBand(float[] freqMhz, double lowMhz, double highMhz) {
        boolean any = false;
        if (freqMhz != null) for (float f : freqMhz) {
            if (f == 0f || Float.isNaN(f) || Float.isInfinite(f)) continue;
            any = true;
            double v = Math.round(f * 1000.0) / 1000.0;
            if (v < lowMhz || v > highMhz) return false;
        }
        return any ? Boolean.TRUE : null;
    }

    /** Sebaran getCount() (SDK tidak mengisinya di jalur UART: selalu 1). Tanpa bacaan → null. */
    public static JSONObject counts(int[] counts) {
        int n = counts == null ? 0 : counts.length;
        long min = Long.MAX_VALUE, max = Long.MIN_VALUE, sum = 0;
        if (counts != null) for (int c : counts) { min = Math.min(min, c); max = Math.max(max, c); sum += c; }
        return obj("count_min", n == 0 ? null : min, "count_max", n == 0 ? null : max, "count_mean", n == 0 ? null : sum / (double) n);
    }

    /** Selisih jam callback − getTimestamp() SDK (ms); keduanya jam Android, jadi ini latensi parse→callback. */
    public static JSONObject latency(long[] wallMinusSdkMs) {
        int n = wallMinusSdkMs == null ? 0 : wallMinusSdkMs.length;
        long min = Long.MAX_VALUE, max = Long.MIN_VALUE;
        if (wallMinusSdkMs != null) for (long v : wallMinusSdkMs) { min = Math.min(min, v); max = Math.max(max, v); }
        return obj("wall_minus_sdk_timestamp_ms_min", n == 0 ? null : min, "wall_minus_sdk_timestamp_ms_max", n == 0 ? null : max);
    }

    public static boolean representative(int tagsPresent) { return tagsPresent >= REPRESENTATIVE_TAGS; }

    /** Isian "jumlah tag di depan antena": kosong → -1 (tidak diisi = tidak representatif); 0..10000. */
    public static int parseTags(String text) {
        String v = text == null ? "" : text.trim();
        if (v.isEmpty()) return -1;
        if (!v.matches("[0-9]{1,5}") || Integer.parseInt(v) > 10000) throw new IllegalArgumentException("Jumlah tag harus angka 0–10000.");
        return Integer.parseInt(v);
    }

    private static JSONObject obj(Object... kv) {
        JSONObject o = new JSONObject();
        try {
            for (int i = 0; i < kv.length; i += 2) o.put((String) kv[i], kv[i + 1] == null ? JSONObject.NULL : kv[i + 1]);
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
        return o;
    }
}
