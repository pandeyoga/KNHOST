/**
 * PP-27 — jumlah barang di "Permintaan perubahan" yang bukan satu angka: per kiriman (pesanan yang dipecah) dan per roll (barang yang
 * dibeli per roll). Yang sudah disiapkan gudang disebut angkanya dan tidak bisa dikurangi di bawah itu; server yang memeriksa.
 */
import { useState } from "react";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatDate, formatQty } from "../../../utils/formatters";
import { jumlahKiriman, jumlahRoll } from "./perubahanApi";

const SEKALI = 8;   // baris roll yang tampil sebelum "tampilkan semua"

/** Satu isian per kiriman; jumlah pesanannya dijumlahkan sendiri. */
export function PerKiriman({ pid, kiriman, satuan, nilai = {}, onChange }) {
  const isi = kiriman.map((k) => ({ ...k, b: k.baris.find((b) => b.product_id === pid) })).filter((k) => k.b);
  return (
    <div className="mt-2 grid gap-2 sm:grid-cols-3" data-testid={`ubah-kiriman-${pid}`}>
      {isi.map((k) => (
        <label key={k.id} className="block min-w-0">
          <span className="field-label">Kiriman {k.ke}{k.tanggal ? `, ${formatDate(k.tanggal)}` : ""}</span>
          <DecimalInput data-testid={`ubah-kiriman-${pid}-${k.ke}`} suffix={satuan} value={nilai[k.id] ?? k.b.qty} onChange={(x) => onChange({ ...nilai, [k.id]: x })} />
          {Number(k.b.disiapkan) > 0 && <span className="block text-fs-12 text-kn-text-2">{formatQty(k.b.disiapkan)} {satuan} sudah disiapkan gudang</span>}
        </label>))}
      <p className="text-fs-12 text-kn-text-2 sm:col-span-3">Jumlah pesanan menjadi <b className="tabular-nums text-kn-text">{formatQty(jumlahKiriman(isi, nilai))} {satuan}</b>.</p>
    </div>
  );
}

function DaftarRoll({ judul, rolls, pilih, onKlik, testId, kosong }) {
  const [semua, setSemua] = useState(false);
  return (
    <div data-testid={testId}>
      <p className="field-label">{judul}</p>
      {rolls.length === 0 ? <p className="text-fs-12 text-kn-text-2">{kosong}</p> : (
        <ul className="rounded-md border border-kn-divider">
          {(semua ? rolls : rolls.slice(0, SEKALI)).map((r) => (
            <li key={r.id} className="border-b border-kn-divider last:border-0">
              <label className={`flex min-h-10 items-center gap-2 px-2 py-1.5 text-fs-13 max-sm:min-h-touch ${r.terkunci ? "text-kn-text-2" : "cursor-pointer"}`}>
                <input type="checkbox" checked={r.terkunci || pilih(r.id)} disabled={r.terkunci} onChange={() => onKlik(r.id)} data-testid={`ubah-roll-${r.id}`} />
                <span className="min-w-0 flex-1"><b className="break-words">{r.roll_no}</b>{r.lot ? <span className="text-kn-text-2">, lot {r.lot}</span> : null}
                  {r.terkunci && <span className="block text-fs-12">{r.di_jalan ? "Masih di jalan antar gudang" : r.kendala ? "Menunggu keputusan kendala ambil" : "Sudah disiapkan gudang"}</span>}
                  {r.other_lot && <span className="block text-fs-12 text-kn-warning-text">Lot lain, perlu persetujuan toko</span>}</span>
                <span className="shrink-0 tabular-nums">{formatQty(r.length)}</span>
              </label>
            </li>))}
        </ul>)}
      {rolls.length > SEKALI && <Button kecil onClick={() => setSemua((x) => !x)} testId={`${testId}-semua`}>{semua ? "Ringkas" : `Tampilkan semua ${rolls.length} roll`}</Button>}
    </div>
  );
}

/** Barang per roll: hilangkan centang untuk melepas, centang untuk menambah, atau ketik jumlah rollnya. */
export function PerRoll({ pid, data, nilai = {}, onChange }) {
  const lepas = nilai.lepas || [], tambah = nilai.tambah || [];
  const { n, panjang } = jumlahRoll(data, nilai);
  const bebas = data.dipegang.filter((r) => !r.terkunci);
  const [teks, setTeks] = useState(null);   // yang sedang diketik; kosong tidak berarti nol roll
  const ubah = (isi) => { setTeks(null); onChange({ ...nilai, ...isi }); };
  const balik = (daftar, id) => (daftar.includes(id) ? daftar.filter((x) => x !== id) : [...daftar, id]);
  const ketik = (isian) => {   // jumlah roll → roll yang belum disentuh dilepas dari yang terakhir; tambahan dari yang paling lama di gudang
    const mau = Math.round(parseDecimal(isian) ?? NaN);
    if (isian !== "" && Number.isFinite(mau) && mau >= 0) {
      const beda = mau - data.dipegang.length;
      ubah(beda < 0 ? { lepas: bebas.slice(beda).map((r) => r.id), tambah: [] } : { lepas: [], tambah: data.tersedia.slice(0, beda).map((r) => r.id) });
    }
    setTeks(isian);
  };
  const diminta = teks === null || teks === "" ? null : Math.round(parseDecimal(teks));
  return (
    <div className="mt-2 space-y-2" data-testid={`ubah-per-roll-${pid}`}>
      <div className="flex flex-wrap items-end gap-3">
        <label className="block w-32"><span className="field-label">Jumlah roll</span>
          <DecimalInput data-testid={`ubah-jumlah-roll-${pid}`} suffix="roll" value={teks ?? n} onChange={ketik} onBlur={() => setTeks(null)} /></label>
        <p className="pb-2 text-fs-13 text-kn-text" data-testid={`ubah-panjang-roll-${pid}`}>{n} roll, <b className="tabular-nums">{formatQty(panjang)} {data.unit}</b>
          {diminta !== null && diminta !== n && <span className="text-kn-warning-text">, paling {diminta > n ? "banyak" : "sedikit"} {n} roll sekarang</span>}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <DaftarRoll judul="Roll pesanan ini (hilangkan centang untuk melepas)" rolls={data.dipegang} pilih={(id) => !lepas.includes(id)}
          onKlik={(id) => ubah({ lepas: balik(lepas, id) })} testId={`ubah-roll-dipegang-${pid}`} kosong="Belum ada roll yang dipegang." />
        <DaftarRoll judul="Tambah roll" rolls={data.tersedia} pilih={(id) => tambah.includes(id)}
          onKlik={(id) => ubah({ tambah: balik(tambah, id) })} testId={`ubah-roll-tersedia-${pid}`} kosong="Tidak ada roll utuh lain yang bebas." />
      </div>
      {Number(data.ditunggu) > 0 && (
        <label className="flex min-h-10 cursor-pointer items-center gap-2 text-fs-13">
          <input type="checkbox" checked={Boolean(nilai.tanpaTunggu)} onChange={(e) => ubah({ tanpaTunggu: e.target.checked })} data-testid={`ubah-tanpa-tunggu-${pid}`} />
          Yang masih ditunggu ({formatQty(data.ditunggu)} {data.unit}) tidak jadi dipesan
        </label>)}
    </div>
  );
}
