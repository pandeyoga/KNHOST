/**
 * LoadingCheckRadio (DS-T21, spec §14) — bukti radio pada hasil cek muat: jangkauan terakhir ("Normal · 10 dBm"),
 * bacaan yang DIKELUARKAN operator (roll, alasan, siapa, kapan, alat) dan jumlah "roll di sekitar" (tidak memblokir).
 * Sumber: sesi terbuka atau hasil terakhir (`scan_ranges`, `excluded_reads`, `nearby_reads`); aplikasi lama = kosong.
 *
 * DS-FR3 (ulasan akhir I2) — hasil tersimpan membawa `excluded_count`, `nearby_count` dan daftar ringkas `excluded`
 * (cadangan bila bukti sesi tidak terbaca). Rincian pengecualian tampil saat diperluas; kepala hasil cek muat
 * ("BERSIH · N dikeluarkan operator") bisa membuka rincian yang sama lewat `open` / `onToggle`.
 *
 * DS-FR4 (K-RFID-12) — pengecualian yang DITOLAK ERP (`rejected_exclusions`: sesi terbuka atau hasil tersimpan) tidak
 * punya alasan sah di ERP → dihitung roll asing (hasil TIDAK BERSIH). Rinciannya (+ galat ERP) lewat `rjOpen` / `onRjToggle`.
 */
import { useState } from "react";
import Button from "../../components/Button";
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

/** DS-FR4 — pengecualian yang ditolak ERP (sesi terbuka / hasil tersimpan). */
export function rejectedOf(data) {
  return data?.rejected_exclusions || [];
}

/** DS-FR4 — jumlah pengecualian yang ditolak ERP — 0 bila tidak ada. */
export function rejectedCount(data) {
  return Math.max(Number(data?.rejected_exclusion_count) || 0, rejectedOf(data).length);
}

/** Satu bagian rincian (dilipat): roll/EPC · alasan (catatan) · [galat ERP] · siapa · alat · kapan. */
function Rincian({ id, judul, items, terbuka, toggle, warna }) {
  return (
    <div data-testid={id}>
      <p className={`flex items-center justify-between gap-2 font-semibold ${warna}`}>
        <span>{judul}</span>
        <Button jenis="teks" kecil testId={`${id}-toggle`} aria-expanded={terbuka} onClick={toggle}>{terbuka ? "Sembunyikan" : "Lihat rincian"}</Button>
      </p>
      {terbuka && (
        <ul data-testid={`${id}-list`} className="divide-y divide-kn-divider">
          {items.map((x, i) => (
            <li key={`${x.epc}-${i}`} data-testid={`${id}-${i}`} className="flex flex-wrap items-center gap-x-1.5 py-0.5">
              <span className="font-mono font-semibold">{x.roll_no || x.epc}</span>
              <span>· {EXCLUDE_REASON[x.reason] || x.reason || "—"}{x.note ? ` (${x.note})` : ""}</span>
              {x.error && <span className="text-kn-danger-text">· Tidak diterima: {x.error}</span>}
              <span className="text-kn-text-2">· {x.by || "—"}{x.device_name ? ` · ${x.device_name}` : ""}</span>
              <span className="ml-auto text-kn-text-2">{x.at ? formatDateTime(x.at) : ""}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function LoadingCheckRadio({ data, open, onToggle, rjOpen, onRjToggle }) {
  const [sendiri, setSendiri] = useState(false);
  const [sendiriRj, setSendiriRj] = useState(false);
  const ranges = data?.scan_ranges || [];
  const excluded = excludedOf(data);
  const rejected = rejectedOf(data);
  const nearbyCount = Math.max(Number(data?.nearby_count) || 0, (data?.nearby_reads || []).length);
  if (!ranges.length && !excluded.length && !nearbyCount && !rejected.length) return null;
  const last = ranges[ranges.length - 1];
  return (
    <div data-testid="lc-radio" className="grid gap-1 text-fs-13">
      {last && (
        <p data-testid="lc-radio-range" className="text-kn-neutral">
          Jangkauan terakhir: <b>{PRESET_LABEL[last.preset] || last.preset} · {last.power_dbm} dBm</b>
          {last.by ? ` · ${last.by}` : ""}{last.at ? ` · ${formatDateTime(last.at)}` : ""}
        </p>
      )}
      {nearbyCount > 0 && (
        <p data-testid="lc-radio-nearby" className="text-kn-text-2">
          {nearbyCount} roll di sekitar terbaca lemah. Tidak dihitung dan tidak menahan pengiriman.
        </p>
      )}
      {rejected.length > 0 && (
        <Rincian id="lc-radio-rejected" warna="text-kn-danger-text" items={rejected}
          judul={`Pengecualian tidak diterima (${rejected.length}), dihitung roll asing karena alasannya tidak sah`}
          terbuka={rjOpen ?? sendiriRj} toggle={onRjToggle || (() => setSendiriRj((v) => !v))} />
      )}
      {excluded.length > 0 && (
        <Rincian id="lc-radio-excluded" warna="text-kn-warning-text" items={excluded}
          judul={`Dikeluarkan petugas (${excluded.length})`}
          terbuka={open ?? sendiri} toggle={onToggle || (() => setSendiri((v) => !v))} />
      )}
    </div>
  );
}
