/**
 * ReportTable — isi laporan keuangan yang seragam (G7-L5): satu baris teks per akun, angka rata kanan, baris jumlah tebal.
 * Dipakai Laba Rugi, Neraca, Arus Kas, Perubahan Ekuitas, dan Konsolidasi supaya susunannya terbaca sama.
 *
 *   <ReportTable testId="fs-pl-table" kolom={[{ key: "nilai", header: "Jumlah (Rp)" }]} rows={rows} onAkun={(kode) => …} />
 *
 * Baris: `{ id, kode?, nama, jenis: "akun" | "judul" | "jumlah" | "akhir", catatan?, testId?, klik?, <kolom>: angka | node, <kolom>Id?: testid }`.
 * Kolom: `{ key, header, selisih? (bertanda +/-), utama? (angka besar di HP; bawaan kolom pertama) }`.
 * `onAkun(kode, baris)` ada → nama akun jadi tautan ke mutasinya di Buku Besar (`fs-line-<kode>` atau `baris.klikId`).
 */
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatCurrency } from "../../utils/formatters";

/** Rupiah tanpa awalan "Rp" — satuannya sudah tertulis di kepala kolom. */
export const angkaRp = (v) => formatCurrency(v || 0).replace(/Rp[\s\u00a0]*/, "");
/** Selisih bertanda: "+1.000" / "-1.000" / "0". */
export const selisihRp = (v) => {
  const n = Number(v || 0);
  if (Math.abs(n) < 0.005) return "0";
  return `${n > 0 ? "+" : "-"}${angkaRp(Math.abs(n))}`;
};

const KELAS = { judul: "kn-lap-judul", jumlah: "kn-lap-jumlah", akhir: "kn-lap-akhir" };

function NamaAkun({ row, onAkun }) {
  const isi = (
    <>
      {row.kode ? <span className="inline-block w-[84px] tabular-nums text-kn-text-2 max-sm:block max-sm:text-fs-12 max-sm:font-normal">{row.kode}</span> : null}
      {row.nama}
      {row.catatan ? <span className="ml-2 text-fs-12 font-normal text-kn-text-2" data-testid={row.catatanId}>{row.catatan}</span> : null}
    </>
  );
  if (!onAkun || !row.kode || row.klik === false) return <span>{isi}</span>;
  return (
    <button type="button" className="kn-lap-akun" data-testid={row.klikId || `fs-line-${row.kode}`} title="Lihat mutasi akun ini"
      aria-label={`Lihat mutasi akun ${row.kode} ${row.nama}`} onClick={() => onAkun(row.kode, row)}>{isi}</button>
  );
}

export default function ReportTable({ testId, kolom = [], rows = [], onAkun, kepala = "Akun", ...rest }) {
  return (
    <ResponsiveTable halaman={false} testId={testId} rows={rows} rowKey="id" rowTestId={(r) => r.testId} className="kn-laporan"
      rowClassName={(r) => KELAS[r.jenis] || ""} {...rest}
      columns={[
        { key: "nama", header: kepala, mobile: "title", lebar: 520, render: (r) => <NamaAkun row={r} onAkun={onAkun} /> },
        ...kolom.map((k, i) => ({ key: k.key, header: k.header, align: "right", mobile: (kolom.some((x) => x.utama) ? k.utama : i === 0) ? "amount" : "field", priority: i,
          render: (r) => {
            if (r.jenis === "judul" && (r[k.key] === undefined || r[k.key] === null)) return <span aria-hidden="true" />;
            const v = r[k.key];
            const teks = typeof v === "number" ? (k.selisih ? selisihRp(v) : angkaRp(v)) : v;
            return <span data-testid={r[`${k.key}Id`]}>{teks}</span>;
          } })),
      ]} />
  );
}
