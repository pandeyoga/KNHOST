/**
 * InspectionDetailParts — bagian jendela SPK inspeksi yang tidak memegang aksi sendiri. Tabel barangnya di
 * `InspectionLinesTable.jsx`.
 */
import Button from "../../components/Button";
import { formatDateTime, formatQty } from "../../utils/formatters";
import { Bagian, RiwayatDaftar } from "../purchasing/daftarBagian";

/** Waktu dalam WIB lewat formatter tunggal (dulu dipotong dari ISO UTC, lalu zona perangkat). */
export const localTs = (iso) => (iso ? formatDateTime(iso) : "");

/** Pemilih roll untuk "Buat SPK 4 titik" dari SPK MD Quality (`pick` = daftar roll_id terpilih). */
export function Qc4Picker({ lines, pick, setPick, busy, onSubmit }) {
  const roll = lines.filter((ln) => ln.roll_id);
  return (
    <Bagian testId="ins-qc4-picker" judul={`Roll untuk SPK 4 titik (${pick.length} dari ${roll.length})`} kanan={(
      <span className="flex gap-2">
        <Button kecil testId="ins-qc4-all" onClick={() => setPick(roll.map((ln) => ln.roll_id))}>Semua</Button>
        <Button kecil testId="ins-qc4-none" onClick={() => setPick([])}>Kosongkan</Button>
      </span>)}>
      <div className="max-h-56 divide-y divide-kn-row overflow-y-auto border-y border-kn-divider">
        {roll.map((ln) => (
          <label key={ln.id} className="flex min-h-touch cursor-pointer items-center gap-3 text-fs-14">
            <input type="checkbox" className="h-4 w-4 accent-kn-action" data-testid={`ins-qc4-roll-${ln.roll_id}`} checked={pick.includes(ln.roll_id)}
              onChange={() => setPick((cur) => (cur.includes(ln.roll_id) ? cur.filter((x) => x !== ln.roll_id) : [...cur, ln.roll_id]))} />
            <span className="font-semibold">{ln.roll_no || ln.sku}</span>
            <span className="text-kn-text-2">{formatQty(ln.quantity)} {ln.unit}{ln.lot ? `, lot ${ln.lot}` : ""}{ln.md_quality_at ? ", sudah dicek MD Quality" : ""}</span>
          </label>
        ))}
      </div>
      <div className="kn-modal-actions mt-2">
        <Button onClick={() => setPick(null)}>Batal</Button>
        <Button jenis="utama" testId="ins-qc4-submit" disabled={busy || pick.length === 0} onClick={onSubmit}>Buat SPK untuk {pick.length} roll</Button>
      </div>
    </Bagian>
  );
}

/** Riwayat SPK (terbaru di atas). */
export const InspectionHistory = ({ doc }) => (
  <Bagian judul="Riwayat">
    <RiwayatDaftar testId="ins-detail-history" isi={(doc.history || []).slice().reverse().map((h) => ({ judul: h.label, catatan: h.note, oleh: h.actor, kapan: localTs(h.at) }))} />
  </Bagian>
);
