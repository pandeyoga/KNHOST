/** Kartu "Sedang berkunjung": jarak ke toko, foto, hasil, tindak lanjut, dan tombol selesai (biru; merah hanya membatalkan). */
import { useEffect, useState } from "react";
import { AlertTriangle, Camera, CheckCircle2, MapPin } from "lucide-react";
import Button from "../../components/Button";
import useDomainEnums from "../../hooks/useDomainEnums";
import { VerificationSendDialog } from "../crm/verification/VerificationCapture";
import FotoKunjungan from "./FotoKunjungan";
import HasilFields, { SELESAI_KOSONG, isiSelesai, siapSelesai, useBahanSelesai } from "./HasilFields";
import { hariIni, jam, lama, menitSejak, namaHari, teksJarak } from "./kunjunganApi";

export default function KunjunganBerjalan({ visit, touch, sibuk, onSelesai, onUbah, onPesan, awalan }) {
  const [hasil, setHasil] = useState(SELESAI_KOSONG);
  const [kirimToko, setKirimToko] = useState(false);
  const [, setDetak] = useState(0);
  const { items, labelOf } = useDomainEnums();
  const bahan = useBahanSelesai(visit.id);
  const hasilnya = items("visit_outcome");
  const masuk = visit.check_in || {};
  useEffect(() => { setHasil(SELESAI_KOSONG); }, [visit.id]);
  useEffect(() => { const t = setInterval(() => setDetak((n) => n + 1), 30000); return () => clearInterval(t); }, []);
  return (
    <section className={`${touch ? "m-card" : "section-card"} grid gap-3 p-4`} data-testid={`${awalan}-ongoing`}>
      <div>
        <p className="flex items-center gap-1.5 text-fs-12 font-semibold text-kn-action"><MapPin size={16} aria-hidden="true" /> Sedang berkunjung</p>
        <h3 className="text-fs-16 font-semibold">{visit.customer_name}</h3>
        <p className="text-fs-12 text-kn-text-2">
          {[masuk.ts && `Mulai ${visit.date && visit.date !== hariIni() ? `${namaHari(visit.date)} ` : ""}${jam(masuk.ts)}, sudah ${lama(menitSejak(masuk.ts))}`, visit.purpose && labelOf("visit_purpose", visit.purpose), !masuk.far && masuk.store_located !== false && teksJarak(masuk)].filter(Boolean).join(" · ")}
        </p>
        {visit.notes && <p className="mt-1 whitespace-pre-line text-fs-13">{visit.notes}</p>}
      </div>
      {masuk.far && (
        <p className="flex gap-2 text-fs-13 text-kn-warning-text" role="status" data-testid={`${awalan}-jauh`}>
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>Anda masuk {teksJarak(masuk)}. Kunjungan tetap tercatat dengan tanda jauh. Pastikan tokonya benar.</span>
        </p>
      )}
      {masuk.store_located === false && visit.customer_id && (
        <div className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-text-2" data-testid={`${awalan}-tanpa-lokasi`}>
          <span>Lokasi toko ini belum tercatat, jadi jaraknya belum bisa dihitung.</span>
          <Button kecil icon={Camera} onClick={() => setKirimToko(true)} testId={`${awalan}-kirim-toko`}>Kirim foto dan lokasi toko</Button>
        </div>
      )}
      <FotoKunjungan visit={visit} bolehTambah onUbah={onUbah} testId={`${awalan}-foto`} />
      <div className="border-t border-kn-divider pt-3">
        <HasilFields visit={visit} value={hasil} onChange={(p) => setHasil((h) => ({ ...h, ...p }))} items={hasilnya} bahan={bahan} touch={touch} testIdPrefix={awalan} />
      </div>
      <div className={touch ? "grid" : "flex justify-end"}>
        <Button jenis="utama" icon={CheckCircle2} className={touch ? "btn-touch w-full justify-center" : ""} sibuk={sibuk} disabled={!siapSelesai(hasil, hasilnya)}
          onClick={() => onSelesai(visit, isiSelesai(hasil, hasilnya, bahan.documents))} testId={`${awalan}-checkout`}>Selesai kunjungan</Button>
      </div>
      {kirimToko && (
        <VerificationSendDialog customerId={visit.customer_id} customerName={visit.customer_name} entityId={visit.entity_id}
          onClose={() => setKirimToko(false)} onDone={(pesan) => { setKirimToko(false); onPesan(pesan); }} />
      )}
    </section>
  );
}
