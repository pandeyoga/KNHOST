package id.kainnusantara.handheld.core;

import org.json.JSONObject;

/**
 * Preset jangkauan per jenis tugas (spec §14, K-RFID-13/14): admin di ERP menetapkan daya (dBm) untuk Dekat / Normal /
 * Jauh + preset bawaan per jenis tugas di profil {@code rfid.range}; operator boleh memilih preset di layar pindai.
 * Jarak baca dikendalikan DAYA PANCAR (kalibrasi 9 Des: sinyal hanya turun ±10 dB dari 1 m ke 7 m); ambang
 * {@code strong_rssi_dbm} hanya penyaring tambahan roll asing saat cek muat.
 *
 * <p>Jenis tugas tanpa baris sendiri memakai baris {@code default}. Profil ERP tanpa {@code range} (server lama) →
 * {@link #BUILTIN} = titik awal spec §14 (pemilik 9 Des: muat = Dekat, opname = Jauh, lainnya = Normal). Nilai dibatasi
 * {@code min_power_dbm..max_power_dbm}, ambang −90…−30, preset tak dikenal → preset bawaan baris default.
 */
public final class RangeMode {
    public enum Preset {
        NEAR("near", "Dekat"), NORMAL("normal", "Normal"), FAR("far", "Jauh");

        public final String code, label;
        Preset(String code, String label) { this.code = code; this.label = label; }

        /** @return null bila kode tidak dikenal. */
        public static Preset of(String code) {
            for (Preset p : values()) if (p.code.equals(code)) return p;
            return null;
        }
    }

    /** Titik awal spec §14 (sama dengan bawaan server) — dipakai bila profil ERP tidak membawa {@code range}. */
    static final JSONObject BUILTIN = Json.obj(
            "default", Json.obj("near", 14, "normal", 20, "far", 30, "default_preset", "normal"),
            "outbound_so", Json.obj("near", 8, "normal", 10, "far", 14, "default_preset", "near", "strong_rssi_dbm", -60),
            "outbound_sample", Json.obj("near", 8, "normal", 10, "far", 14, "default_preset", "near", "strong_rssi_dbm", -60),
            // GRG — cek muat kirim makloon = baris muat (K-RFID-13: cek muat ±2 m), sama dengan bawaan server.
            "outbound_makloon", Json.obj("near", 8, "normal", 10, "far", 14, "default_preset", "near", "strong_rssi_dbm", -60),
            "cycle_count", Json.obj("near", 14, "normal", 20, "far", 30, "default_preset", "far"));

    public static final int STRONG_MIN = -90, STRONG_MAX = -30;

    /** Baris profil yang dipakai: kode jenis tugas, atau {@code "default"} bila jenis itu tidak punya baris sendiri. */
    public final String kind;
    public final int near, normal, far;
    public final Preset defaultPreset;
    /** Ambang roll asing "kuat" (dBm); null = semua bacaan asing dianggap kuat (perilaku lama). */
    public final Integer strongRssiDbm;
    /**
     * Profil ERP membawa {@code rfid.range} = server sudah mencatat bukti radio (Task 20). False = ERP lama: nilai dari
     * {@link #BUILTIN}; bukti cek muat (asing lemah, Keluarkan) TIDAK dipakai (ulasan akhir I3a, lihat {@link ScanRange}).
     */
    public final boolean fromErp;

    private RangeMode(String kind, int near, int normal, int far, Preset defaultPreset, Integer strongRssiDbm, boolean fromErp) {
        this.kind = kind; this.near = near; this.normal = normal; this.far = far;
        this.defaultPreset = defaultPreset; this.strongRssiDbm = strongRssiDbm; this.fromErp = fromErp;
    }

    public int dbm(Preset p) {
        if (p == Preset.NEAR) return near;
        if (p == Preset.FAR) return far;
        return normal;
    }

    /** Teks kecil di layar pindai, mis. "Jangkauan: Dekat · 8 dBm". */
    public String text(Preset p) { return "Jangkauan: " + p.label + " · " + dbm(p) + " dBm"; }

    /** @param range {@code rfid.range} profil ERP (null = server lama → {@link #BUILTIN}). */
    static RangeMode of(JSONObject range, String kind, int minPower, int maxPower) {
        JSONObject r = range == null ? BUILTIN : range;
        JSONObject builtinDef = BUILTIN.optJSONObject("default");
        JSONObject def = r.optJSONObject("default");
        if (def == null) def = builtinDef;
        // Baris default efektif: nilai yang hilang diambil dari titik awal.
        int dNear = power(def, "near", builtinDef.optInt("near"), minPower, maxPower);
        int dNormal = power(def, "normal", builtinDef.optInt("normal"), minPower, maxPower);
        int dFar = power(def, "far", builtinDef.optInt("far"), minPower, maxPower);
        Preset dPreset = Preset.of(Json.str(def, "default_preset"));
        if (dPreset == null) dPreset = Preset.NORMAL;
        Integer dStrong = strong(def);
        JSONObject row = kind == null || "default".equals(kind) ? null : r.optJSONObject(kind);
        if (row == null) return new RangeMode("default", dNear, dNormal, dFar, dPreset, dStrong, range != null);
        Preset p = Preset.of(Json.str(row, "default_preset"));
        Integer s = strong(row);
        return new RangeMode(kind, power(row, "near", dNear, minPower, maxPower), power(row, "normal", dNormal, minPower, maxPower),
                power(row, "far", dFar, minPower, maxPower), p == null ? dPreset : p, s == null ? dStrong : s, range != null);
    }

    private static int power(JSONObject o, String k, int fallback, int lo, int hi) {
        int v = o != null && o.has(k) && !o.isNull(k) ? o.optInt(k, fallback) : fallback;
        return Profile.clamp(v, lo, hi);
    }

    private static Integer strong(JSONObject o) {
        if (o == null || !o.has("strong_rssi_dbm") || o.isNull("strong_rssi_dbm")) return null;
        return Profile.clamp(o.optInt("strong_rssi_dbm", -60), STRONG_MIN, STRONG_MAX);
    }
}
