package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONException;

/**
 * Kotak penolakan bukti cek muat ({@code evidence_rejected} di jawaban batch) yang belum dilihat layar pindai
 * dokumennya — DS-FR4, ulasan ulang N1.
 * <p>
 * Kait App (utas sinkron, layar apa pun yang terbuka) menyimpan penolakan per dokumen dan memperbarui draf tersimpan
 * (layar tertutup). Layar pindai menguras kotak ini saat tampil lagi ({@code onResume}) dan saat jawaban tiba selagi
 * tampil ({@code onSynced}), lalu menerapkannya ke memorinya ({@link ForeignReads#unmarkRejected}), menyimpan draf, dan
 * memperingatkan sekali. Dulu layar yang DIJEDA (Cari roll, layar mati, Home) tidak pernah tahu: baris itu tetap
 * "Tercatat di ERP" dan simpan draf berikutnya menimpa koreksi App.
 */
public final class RejectedInbox {
    /** Batas butir tersimpan per dokumen (di atas batas bukti satu batch C5: 50 dikeluarkan + 200 di sekitar). */
    public static final int MAX = 500;
    private static final Object LOCK = new Object();

    private RejectedInbox() { }

    public static String key(String kind, String docId) { return "rejected." + kind + "." + docId; }

    /** Draf tahan-mati layar pindai (= {@code ScanActivity.draftKey()}). */
    public static String draftKey(String kind, String docId) { return "draft." + kind + "." + docId; }

    /** Simpan penolakan sampai layar pindai dokumen itu menguras kotaknya; draf tersimpannya ikut diperbarui. */
    public static void park(Store s, String kind, String docId, JSONArray rejected) {
        if (rejected == null || rejected.length() == 0) return;
        synchronized (LOCK) {
            JSONArray all = read(s.kv(key(kind, docId), ""));
            for (int i = 0; i < rejected.length() && all.length() < MAX; i++) all.put(rejected.opt(i));
            s.set(key(kind, docId), all.toString());
            String draft = s.kv(draftKey(kind, docId), "");
            if (!draft.isEmpty()) s.set(draftKey(kind, docId), ForeignReads.unmarkDraft(draft, rejected));
        }
    }

    /** Ambil & kosongkan penolakan yang menunggu (kosong bila tidak ada) — tiap penolakan diperingatkan sekali. */
    public static JSONArray drain(Store s, String kind, String docId) {
        synchronized (LOCK) {
            String v = s.kv(key(kind, docId), "");
            if (v.isEmpty()) return new JSONArray();
            s.set(key(kind, docId), null);
            return read(v);
        }
    }

    private static JSONArray read(String v) {
        if (v == null || v.isEmpty()) return new JSONArray();
        try {
            return new JSONArray(v);
        } catch (JSONException e) {
            return new JSONArray();
        }
    }
}
