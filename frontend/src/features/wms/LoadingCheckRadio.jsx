/**
 * LoadingCheckRadio (DS-T21, spec §14) — bukti radio pada hasil cek muat: jangkauan terakhir ("Normal · 10 dBm"),
 * bacaan yang DIKELUARKAN operator (roll, alasan, siapa, kapan, alat) dan jumlah "roll di sekitar" (tidak memblokir).
 * Sumber: sesi terbuka atau hasil terakhir (`scan_ranges`, `excluded_reads`, `nearby_reads`); aplikasi lama = kosong.
 *
 * DS-FR3 (ulasan akhir I2) — hasil tersimpan membawa `excluded_count`, `nearby_count` dan daftar ringkas `excluded`
 * (cadangan bila bukti sesi tidak terbaca). Rincian pengecualian tampil saat diperluas; kepala hasil cek muat
 * ("BERSIH · N dikeluarkan operator") bisa membuka rincian yang sama lewat `open` / `onToggle`.
 */
import { useState } from "react";
import { formatDateTime } from "../../utils/formatters";
import { PRESET_LABEL, EXCLUDE_REASON } from "../rfid/handheldRadioProfile";

/** Pengecualian operator: bukti sesi, atau daftar ringkas yang tersimpan di hasil cek muat. */
export function excludedOf(data) {
  const sesi = data?.excluded_reads || [];
  return sesi.length ? sesi : data?.excluded || [];
}

/** Jumlah pengecualian (hasil tersimpan atau bukti sesi) — 0 bila tidak ada. */
export function excludedCount(data) {
  return Math.max(Number(data?.excluded_count) || 0, excludedOf(data).length);
}

export default function LoadingCheckRadio({ data, open, onToggle }) {
  const [sendiri, setSendiri] = useState(false);
  const ranges = data?.scan_ranges || [];
  const excluded = excludedOf(data);
  const nearbyCount = Math.max(Number(data?.nearby_count) || 0, (data?.nearby_reads || []).length);
  if (!ranges.length && !excluded.length && !nearbyCount) return null;
  const last = ranges[ranges.length - 1];
  const terbuka = open ?? sendiri;
  const toggle = onToggle || (() => setSendiri((v) => !v));
  return (
    <div data-testid="lc-radio" className="space-y-1 rounded border border-kn-divider bg-white px-2 py-1.5 text-fs-12">
      {last && (
        <p data-testid="lc-radio-range" className="text-kn-neutral">
          Jangkauan terakhir: <b>{PRESET_LABEL[last.preset] || last.preset} · {last.power_dbm} dBm</b>
          {last.by ? ` · ${last.by}` : ""}{last.at ? ` · ${formatDateTime(last.at)}` : ""}
        </p>
      )}
      {nearbyCount > 0 && (
        <p data-testid="lc-radio-nearby" className="text-kn-text-2">
          {nearbyCount} roll di sekitar terbaca lemah — tidak dihitung asing, tidak memblokir.
        </p>
      )}
      {excluded.length > 0 && (
        <div data-testid="lc-radio-excluded">
          <p className="flex items-center justify-between gap-2 font-semibold text-kn-warning-text">
            <span>Dikeluarkan operator ({excluded.length})</span>
            <button type="button" data-testid="lc-radio-excluded-toggle" aria-expanded={terbuka} onClick={toggle}
              className="link-button">{terbuka ? "Sembunyikan" : "Lihat rincian"}</button>
          </p>
          {terbuka && (
            <ul data-testid="lc-radio-excluded-list" className="divide-y divide-kn-divider">
              {excluded.map((x, i) => (
                <li key={`${x.epc}-${i}`} data-testid={`lc-radio-excluded-${i}`} className="flex flex-wrap items-center gap-x-1.5 py-0.5">
                  <span className="font-mono font-semibold">{x.roll_no || x.epc}</span>
                  <span>· {EXCLUDE_REASON[x.reason] || x.reason}{x.note ? ` (${x.note})` : ""}</span>
                  <span className="text-kn-text-2">· {x.by || "—"}{x.device_name ? ` · ${x.device_name}` : ""}</span>
                  <span className="ml-auto text-kn-text-2">{x.at ? formatDateTime(x.at) : ""}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
