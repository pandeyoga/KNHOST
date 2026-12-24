/**
 * Isian "Selesai kunjungan": hasil + pesanan + catatan (`hr/VisitResultFields`), dokumen toko itu yang dibuat hari ini,
 * tindak lanjut lama yang sudah dibereskan, dan tindak lanjut berikutnya (tanggal + isi, diingatkan pada harinya).
 */
import { useEffect, useState } from "react";
import VisitResultFields, { HASIL_KOSONG, isiHasil } from "../hr/VisitResultFields";
import { formatDate } from "../../utils/formatters";
import { ambilBahanSelesai } from "./kunjunganApi";
import TanggalCepat from "./TanggalCepat";

export const SELESAI_KOSONG = { ...HASIL_KOSONG, tanggal: "", isi: "", tutup: [], pilih: {} };
const pilihan = (v, items) => items.find((x) => x.value === v.outcome);
const dipakai = (v, d) => v.pilih[d.id] ?? d.during;

/** Isi yang dikirim saat selesai. Dokumen tidak ikut bila daftarnya belum termuat → server menautkan sendiri. */
export const isiSelesai = (v, items, dokumen) => ({
  ...isiHasil(v, items),
  ...(v.tanggal ? { follow_up_date: v.tanggal, follow_up_note: v.isi.trim() } : {}),
  ...(v.tutup.length ? { done_follow_ups: v.tutup } : {}),
  ...(dokumen?.length ? { links: dokumen.filter((d) => dipakai(v, d)).map(({ type, id }) => ({ type, id })) } : {}),
});
export const siapSelesai = (v, items) => Boolean(v.outcome) && !(pilihan(v, items)?.asks_follow_up && !v.tanggal);

export function useBahanSelesai(visitId) {
  const [bahan, setBahan] = useState({ documents: [], follow_ups: [] });
  useEffect(() => {
    let hidup = true;
    setBahan({ documents: [], follow_ups: [] });
    if (visitId) {
      ambilBahanSelesai(visitId).then((d) => { if (hidup) setBahan({ documents: d?.documents || [], follow_ups: d?.follow_ups || [] }); })
        .catch(() => {});   // tanpa sinyal: form tetap bisa diisi, dokumen ditautkan server
    }
    return () => { hidup = false; };
  }, [visitId]);
  return bahan;
}

function Centang({ nilai, onUbah, testId, children }) {
  return (
    <label className="flex min-h-[44px] items-center gap-2.5 text-fs-13 sm:min-h-[32px]">
      <input type="checkbox" className="h-5 w-5 shrink-0 sm:h-4 sm:w-4" checked={nilai} onChange={(e) => onUbah(e.target.checked)} data-testid={testId} />
      <span className="min-w-0">{children}</span>
    </label>
  );
}

export default function HasilFields({ visit, value, onChange, items, bahan, touch, testIdPrefix }) {
  const wajibTanggal = Boolean(pilihan(value, items)?.asks_follow_up);
  const pesananBaru = bahan.documents.find((d) => d.type === "sales_order" && d.during);
  const ubah = (p) => {
    // Pesanan yang baru dibuat di kunjungan ini langsung terpilih saat hasilnya "Pesanan".
    if (p.outcome && items.find((x) => x.value === p.outcome)?.asks_order && !value.linked_so_id && pesananBaru) onChange({ ...p, linked_so_id: pesananBaru.id });
    else onChange(p);
  };
  const dokumen = bahan.documents.filter((d) => d.id !== value.linked_so_id);
  return (
    <div className={touch ? "grid gap-3" : "grid gap-x-6 gap-y-3 lg:grid-cols-2"}>
      <div className="grid content-start gap-3">
        <VisitResultFields touch={touch} testIdPrefix={testIdPrefix} visit={visit} value={value} onChange={ubah} />
        {dokumen.length > 0 && (
          <div data-testid={`${testIdPrefix}-dokumen`}>
            <p className="field-label">Dokumen toko ini hari ini</p>
            {dokumen.map((d) => (
              <Centang key={d.id} nilai={dipakai(value, d)} testId={`${testIdPrefix}-dokumen-${d.id}`}
                onUbah={(x) => onChange({ pilih: { ...value.pilih, [d.id]: x } })}>{d.label} {d.number}</Centang>
            ))}
          </div>
        )}
      </div>
      <div className="grid content-start gap-3">
        {bahan.follow_ups.length > 0 && (
          <div data-testid={`${testIdPrefix}-janji`}>
            <p className="field-label">Tindak lanjut yang sudah dibereskan</p>
            {bahan.follow_ups.map((f) => (
              <Centang key={f.id} nilai={value.tutup.includes(f.id)} testId={`${testIdPrefix}-janji-${f.id}`}
                onUbah={(x) => onChange({ tutup: x ? [...value.tutup, f.id] : value.tutup.filter((i) => i !== f.id) })}>{formatDate(f.date)}: {f.note}</Centang>
            ))}
          </div>
        )}
        <TanggalCepat touch={touch} value={value.tanggal} onChange={(tanggal) => onChange({ tanggal })} testId={`${testIdPrefix}-lanjut`}
          label={wajibTanggal ? "Tindak lanjut berikutnya *" : "Tindak lanjut berikutnya (boleh kosong)"} />
        {value.tanggal && (
          <label className="grid gap-1">
            <span className="field-label">Yang harus dilakukan</span>
            <input className={touch ? "field field-touch" : "field"} value={value.isi} maxLength={500} placeholder="cth: bawa contoh warna navy"
              onChange={(e) => onChange({ isi: e.target.value })} data-testid={`${testIdPrefix}-lanjut-isi`} />
          </label>
        )}
      </div>
    </div>
  );
}
