// DS-T17 — pembantu "data seketika" untuk layar RFID/gerbang/perangkat (spec §13; inventaris RFID G1, G3, G6, G9, G11, G13, G16).
// * Data gerbang/perangkat/lintasan/kasus/insiden dipisah per GUDANG (gudang dipakai bersama semua PT), bukan per PT →
//   semua layar di sini memakai `anyEntity: true` (sinyal `exact` milik PT lain tidak boleh dibuang di klien; datanya
//   tetap disaring API).
// * `usePolling` yang sudah ada TETAP (jaring pengaman + liveness kios); sinyal hanya mempercepat muat ulang.
// * Sinyal selalu memanggil pemuat RINGAN/diam (`{quiet: true}`): tanpa spinner, halaman/saringan tetap, galat muat ulang
//   diam tidak mengosongkan layar dan tidak menutupi galat muat lain (aturan `useLoadTurn`).
import { useCallback, useRef } from "react";
import { useLive, useLoadTurn } from "../../hooks/useLiveList";

/** Topik per layar (sama dengan tabel Task 17). `handheld` = tulis tag/perangkat dari C5; `inventory` = status roll/stok.
 *  Pemuat BERAT (daftar ≥ 500 baris, agregasi, GET yang menulis) wajib `minIntervalMs: LIVE_HEAVY_MIN_MS` (ulasan akhir I1). */
export const RFID_TOPICS = {
  tags: ["rfid", "handheld", "inventory"],      // Tag & Cetak, Cetak & Verifikasi
  printer: ["rfid"],                            // antrean printer, rincian job, widget status printer
  gate: ["rfid"],                               // monitor/kios/lampu/riwayat lintasan, operasi U300
  review: ["rfid"],                             // antrean & rincian kasus periksa
  security: ["rfid"],                           // insiden & laporan susut (Keamanan)
  locations: ["rfid"],                          // lokasi tag & pembaca area
  health: ["rfid"],                             // dasbor kesehatan gudang (insiden, gate, printer, perangkat)
  devices: ["rfid", "handheld"],                // HH4: /api/handheld/devices mengubah rfid_devices
  cycleCount: ["rfid", "cycle-count"],          // sapu RFID
  pendingCuts: ["rfid", "inventory"],           // potong tertunda
};

/** `useLive` untuk layar RFID: lintas PT (`anyEntity`) kecuali ditimpa. */
export function useRfidLive(topics, onChange, opsi = {}) {
  useLive(topics, onChange, { anyEntity: true, ...opsi });
}

/**
 * Pemuat dengan giliran muat + mode diam. `ambil(turn)` mengambil data (identitasnya menentukan identitas pemuat; bungkus
 * dengan `useCallback`), `terapkan(data, turn)` memasangnya ke state — hanya dipanggil bila giliran masih yang terbaru.
 * `load(opts)`: `opts.quiet === true` (sinyal) → tanpa `setBusy(true)`, galat tidak ditampilkan; selain itu (klik, mount,
 * aksi) = muat biasa dengan spinner & galat. Mengembalikan promise (dihitung "sedang memuat" oleh `useLive`).
 * `setError` = galat MUAT saja (dihapus muat yang berhasil, juga muat diam). Galat AKSI disimpan di state terpisah
 * yang hanya dihapus pengguna (tutup) atau aksi berikutnya — ulasan akhir I3.
 */
export function useTurnLoader(ambil, terapkan, { setBusy, setError, formatError } = {}) {
  const giliran = useLoadTurn();
  const terapkanRef = useRef(terapkan);
  terapkanRef.current = terapkan;
  return useCallback(async (opts) => {
    const turn = giliran(opts);
    if (!turn.quiet) { if (setBusy) setBusy(true); if (setError) setError(null); }
    try {
      const data = await ambil(turn);
      if (!turn.current()) return;
      terapkanRef.current(data, turn);
      if (setError) setError(null);
    } catch (e) {
      if (!turn.current() || turn.quiet) return;
      if (setError) setError(formatError ? formatError(e) : e);
    } finally {
      if (turn.end() && setBusy) setBusy(false);
    }
  }, [giliran, ambil, setBusy, setError, formatError]);
}
