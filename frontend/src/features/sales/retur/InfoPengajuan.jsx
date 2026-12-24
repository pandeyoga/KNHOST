/** Isi pengajuan retur (G6-C): alasan, yang diminta toko, dan cara barang kembali. Dipakai rincian komputer & HP dan dialog
 *  persetujuan. Retur lama tidak punya data ini → tidak tampil. */
import { formatDate } from "../../../utils/formatters";
import { teksAlamat } from "../../../utils/alamatPelanggan";

export default function InfoPengajuan({ ret, className = "" }) {
  if (!ret?.customer_wish && !ret?.return_plan?.cara) return null;
  const r = ret.return_plan || {};
  const alasan = [...new Set((ret.items || []).flatMap((it) => Object.values(it.roll_details || {}).map((d) => d.reason || it.reason)).filter(Boolean))];
  const isi = [
    ["alasan", "Alasan", alasan.length > 1 ? alasan.join(", ") : ret.complaint_label],
    ["minta", "Permintaan toko", ret.customer_wish_label],
    ["kembali", "Barang kembali", [r.cara_label, r.date && formatDate(r.date)].filter(Boolean).join(", "), r.cara === "dijemput" && [r.address?.label, teksAlamat(r.address)].filter(Boolean).join(", ")],
  ].filter(([, , nilai]) => nilai);
  return (
    <dl className={`grid grid-cols-1 gap-x-6 gap-y-2 rounded-md border border-kn-divider bg-white px-3 py-2.5 sm:grid-cols-3 ${className}`.trim()} data-testid="retur-info">
      {isi.map(([k, label, nilai, rinci]) => (
        <div key={k} className="min-w-0" data-testid={`retur-info-${k}`}>
          <dt className="text-fs-12 text-kn-text-2">{label}</dt>
          <dd className="text-fs-13 font-semibold text-kn-text">{nilai}{rinci && <span className="block text-fs-12 font-normal text-kn-text-2">{rinci}</span>}</dd>
        </div>))}
    </dl>
  );
}
