package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Aturan "muat ulang diam" untuk layar yang mengikuti sinyal ERP (tanpa Android, bisa diuji di host):
 * topik cocok → muat; layar SIBUK (radio sedang menulis) → tunda dan muat SEKALI sesudahnya; sinyal yang datang
 * saat muat berjalan digabung jadi satu muat susulan. Pola sama dengan livePending/snapAgain di ScanActivity.
 * Dipakai dari utas UI saja (tanpa kunci).
 */
public final class LiveReload {
    private final String[] topics;
    private boolean pending, loading, again;

    public LiveReload(String... topics) { this.topics = topics; }

    /** Salah satu topik layar ada di sinyal; sinyal "presence" saja (detak "sedang dikerjakan") tidak dihitung. */
    public boolean wants(JSONObject c) {
        JSONArray t = c == null ? null : c.optJSONArray("topics");
        for (int i = 0; t != null && i < t.length(); i++)
            for (String w : topics) if (w.equals(t.optString(i))) return true;
        return false;
    }

    /** true = muat SEKARANG (pemanggil lalu wajib memanggil {@link #finish()} saat muat selesai). */
    public boolean onSignal(JSONObject c, boolean busy) { return wants(c) && request(busy); }

    /** Sambung ulang / hello meminta muat ulang menyeluruh. */
    public boolean onResync(boolean busy) { return request(busy); }

    /** Dipanggil saat layar kembali tidak sibuk: true = ada muat tertunda, jalankan sekarang. */
    public boolean release(boolean busy) {
        if (!pending || busy) return false;
        pending = false;
        return request(false);
    }

    /** Muat selesai (berhasil atau gagal). true = ada sinyal susulan saat muat berjalan → muat sekali lagi (sudah dihitung berjalan). */
    public boolean finish() {
        if (again) { again = false; return true; }
        loading = false;
        return false;
    }

    private boolean request(boolean busy) {
        if (busy) { pending = true; return false; }
        if (loading) { again = true; return false; }
        loading = true;
        return true;
    }
}
