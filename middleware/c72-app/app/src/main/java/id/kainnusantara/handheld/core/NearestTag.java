package id.kainnusantara.handheld.core;

import java.util.ArrayList;
import java.util.List;

/**
 * Pilih tag roll TERDEKAT dari satu jendela baca (ubin Beranda "Info roll": tahan picu → tag terkuat → lookup → info;
 * ADAPTASI P3, APK 0.5.0-lab). Aturan sama dengan tulis tag ({@link WriteFlow}): terkuat dipilih hanya bila selisih RSSI
 * dengan tag kedua ≥ {@code minGapDb} ({@code write.min_rssi_gap_db} profil ERP); sinyal mirip → AMBIGUOUS (tidak menebak
 * roll yang salah — staf bisa salah mengubah data roll lain). Bacaan yang bukan EPC KNHOST (24 hex) diabaikan.
 * Daya baca layar = preset Dekat baris {@link #RANGE_KIND} profil {@code rfid.range} (tanpa baris sendiri → baris default).
 */
public final class NearestTag {
    public enum Result { NONE, AMBIGUOUS, OK }

    /** Baris {@code rfid.range} untuk Info roll (ERP boleh menambah baris sendiri; tanpa itu → baris {@code default}). */
    public static final String RANGE_KIND = "roll_info";

    public final Result result;
    /** EPC terpilih (hanya bila {@link Result#OK}). */
    public final String epc;
    /** Jumlah tag KNHOST yang terbaca di jendela ini. */
    public final int count;

    private NearestTag(Result result, String epc, int count) { this.result = result; this.epc = epc; this.count = count; }

    /** @param byStrength hasil {@link ReadAggregator#byStrength()} (terkuat dulu). */
    public static NearestTag pick(List<ReadAggregator.Tag> byStrength, double minGapDb) {
        List<ReadAggregator.Tag> tags = new ArrayList<>();
        if (byStrength != null) for (ReadAggregator.Tag t : byStrength) if (t != null && t.valid) tags.add(t);
        if (tags.isEmpty()) return new NearestTag(Result.NONE, null, 0);
        ReadAggregator.Tag best = tags.get(0);
        if (tags.size() == 1) return new NearestTag(Result.OK, best.epc, 1);
        ReadAggregator.Tag second = tags.get(1);
        boolean clear = best.rssiMax != null && (second.rssiMax == null || best.rssiMax - second.rssiMax >= minGapDb);
        return clear ? new NearestTag(Result.OK, best.epc, tags.size()) : new NearestTag(Result.AMBIGUOUS, null, tags.size());
    }
}
