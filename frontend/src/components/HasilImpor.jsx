/**
 * HasilImpor — isi pratinjau dan hasil semua impor (G2-D): jumlah, barang yang harganya berubah, nilai lama → baru per
 * baris, dan kolom yang tidak ikut ditulis. Isinya dari `services/impor_master.Catatan`.
 */
import { formatCurrency } from "../utils/formatters";

const UANG = ["price", "last_price", "sell_price"];
const TAMPIL = 100;
const nilai = (kolom, v) => (v === null || v === undefined || v === "" ? "kosong" : UANG.includes(kolom) ? formatCurrency(v) : String(v));

/** Kaidah yang sama di semua layar impor. */
export const KAIDAH_IMPOR = "Data yang sudah ada: kolom yang tidak ada di berkas atau dikosongkan tidak diubah. Angka 0 yang ditulis tetap dianggap isian.";

/** Satu kalimat jumlah, mis. "3 baru, 5 berubah, 40 tidak berubah, 2 ditolak". */
export const ringkasImpor = (d) => {
  const ditolak = d.invalid ?? (d.errors || []).length;
  const berubah = d.berubah ?? d.updated ?? 0;
  return [
    `${(d.dry_run ? d.will_create : null) ?? d.created ?? 0} baru`, `${berubah} berubah`,
    d.tidak_berubah ? `${d.tidak_berubah} tidak berubah` : "", ditolak ? `${ditolak} ditolak` : "",
  ].filter(Boolean).join(", ");
};

export default function HasilImpor({ data, testId = "hasil-impor" }) {
  const ubah = data?.perubahan || [], abai = data?.diabaikan || [];
  if (!ubah.length && !abai.length) return null;
  return (
    <div className="grid min-w-0 gap-3 text-fs-12" data-testid={testId}>
      {data.harga_berubah > 0 && (
        <p className="notice-bar warning"><span data-testid={`${testId}-harga`}>{data.harga_berubah} barang berubah harganya.</span></p>
      )}
      {ubah.length > 0 && (
        <div className="min-w-0">
          <p className="font-semibold">Yang berubah</p>
          <ul className="max-h-72 divide-y divide-kn-row overflow-y-auto">
            {ubah.slice(0, TAMPIL).map((r) => (
              <li key={`${r.baris}-${r.kode}`} data-testid={`${testId}-baris-${r.baris}`} className="py-1.5">
                <p className="break-words">Baris {r.baris}, <b>{r.kode}</b> {r.nama}</p>
                {r.ubah.map((u) => (
                  <p key={u.kolom} className="break-words text-kn-text-2">{u.label}: {nilai(u.kolom, u.lama)} → <b className="text-kn-text">{nilai(u.kolom, u.baru)}</b></p>
                ))}
              </li>
            ))}
          </ul>
          {(data.berubah || ubah.length) > TAMPIL && <p className="text-kn-text-2">{TAMPIL} baris pertama dari {data.berubah || ubah.length} yang berubah.</p>}
        </div>
      )}
      {abai.length > 0 && (
        <div className="min-w-0" data-testid={`${testId}-diabaikan`}>
          <p className="font-semibold">Kolom yang tidak ikut ditulis</p>
          <ul className="max-h-40 overflow-y-auto text-kn-text-2">
            {abai.slice(0, TAMPIL).map((r, i) => <li key={i} className="break-words py-0.5">Baris {r.baris}, {r.kode}: {r.kolom} {r.alasan}</li>)}
          </ul>
          {abai.length > TAMPIL && <p className="text-kn-text-2">dan {abai.length - TAMPIL} lainnya.</p>}
        </div>
      )}
    </div>
  );
}
