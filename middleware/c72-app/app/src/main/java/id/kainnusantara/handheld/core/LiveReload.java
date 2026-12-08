package id.kainnusantara.handheld.core;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Aturan "muat ulang diam" untuk layar yang mengikuti sinyal ERP (tanpa Android, bisa diuji di host):
 * topik cocok → muat; layar SIBUK (radio sedang menulis) → tunda dan muat SEKALI sesudahnya; sinyal yang datang
 * saat muat berjalan digabung jadi satu muat susulan. Pola sama dengan livePending/snapAgain di ScanActivity.
 * Ulasan akhir M1: jarak minimum {@link #MIN_GAP_MS} antar-MULAI muat; sinyal di dalam jarak itu (juga susulan dan muat
 * tertunda) digabung jadi SATU muat di ujung jarak lewat satu jam {@link Timer} → {@link #onTick(boolean)}.
 * Dipakai dari utas UI saja (tanpa kunci).
 */
public final class LiveReload {
    /** Jarak minimum antar-muat ulang dari sinyal (baterai & Wi-Fi C5 di lokasi ramai). */
    public static final long MIN_GAP_MS = 3000L;

    /** Jam monoton ms (Android: {@code SystemClock.uptimeMillis}, dasar yang sama dengan {@code Handler.postDelayed}). */
    public interface Clock { long now(); }

    /** Jadwalkan SATU panggilan {@link #onTick(boolean)} sesudah {@code delayMs} (Android: {@code Handler.postDelayed}). */
    public interface Timer { void after(long delayMs); }

    /** Tulis Tag: {@code rfid} (tulis tag C5/web, roll baru dari rute inventori, cetak & verifikasi) + {@code inventory}
     *  (penerimaan barang, transfer, putaway, batch handheld — sampai ke C5 karena datang bersama topik langganannya).
     *  {@code handheld} tidak lagi: tulis tag kini membawa {@code rfid}. */
    public static LiveReload tagWrite(Clock clock, Timer timer) {
        return new LiveReload(clock, timer, "inventory", "rfid");
    }

    /** Pendaftaran: sesi registrasi berubah (web {@code /registration} → {@code handheld}; tulisan handheld lain). */
    public static LiveReload registration(Clock clock, Timer timer) {
        return new LiveReload(clock, timer, "handheld", "registration");
    }

    private final String[] topics;
    private final Clock clock;
    private final Timer timer;
    private boolean pending, loading, again, waiting, started;
    private long lastStart;

    public LiveReload(Clock clock, Timer timer, String... topics) {
        this.clock = clock;
        this.timer = timer;
        this.topics = topics;
    }

    /** Salah satu topik layar ada di sinyal; sinyal "presence" saja (detak "sedang dikerjakan") tidak dihitung. */
    public boolean wants(JSONObject c) {
        JSONArray t = c == null ? null : c.optJSONArray("topics");
        for (int i = 0; t != null && i < t.length(); i++)
            for (String w : topics) if (w.equals(t.optString(i))) return true;
        return false;
    }

    /** true = muat SEKARANG (pemanggil lalu wajib memanggil {@link #finish(boolean)} saat muat selesai). */
    public boolean onSignal(JSONObject c, boolean busy) { return wants(c) && request(busy); }

    /** Sambung ulang / hello meminta muat ulang menyeluruh. */
    public boolean onResync(boolean busy) { return request(busy); }

    /** Dipanggil saat layar kembali tidak sibuk: true = ada muat tertunda, jalankan sekarang (di dalam jarak → dijadwalkan). */
    public boolean release(boolean busy) {
        if (!pending || busy) return false;
        pending = false;
        return request(false);
    }

    /** Jam ujung jarak berbunyi (dijadwalkan lewat {@link Timer}): true = muat SEKARANG; sibuk → tunggu {@link #release}. */
    public boolean onTick(boolean busy) {
        waiting = false;
        return request(busy);
    }

    /** Muat selesai (berhasil atau gagal). true = ada sinyal susulan saat muat berjalan → muat sekali lagi SEKARANG (sudah
     *  dihitung berjalan); susulan di dalam jarak dijadwalkan, saat sibuk ditunda sampai {@link #release}. */
    public boolean finish(boolean busy) {
        loading = false;
        if (!again) return false;
        again = false;
        return request(busy);
    }

    private boolean request(boolean busy) {
        if (busy) { pending = true; return false; }
        if (loading) { again = true; return false; }
        if (waiting) return false;   // sudah ada satu muat di ujung jarak: sinyal ini ikut di dalamnya
        long now = clock.now();
        long wait = started ? lastStart + MIN_GAP_MS - now : 0;
        if (wait > 0) { waiting = true; timer.after(wait); return false; }
        loading = true;
        pending = false;   // muat ini juga melunasi muat tertunda
        started = true;
        lastStart = now;
        return true;
    }
}
