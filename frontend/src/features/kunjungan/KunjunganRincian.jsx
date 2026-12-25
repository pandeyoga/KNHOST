/** Rincian satu kunjungan: jam, jarak ke toko, hasil, dokumen yang terjadi, tindak lanjut, dan foto. */
import { useCallback, useEffect, useState } from "react";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";
import useDomainEnums from "../../hooks/useDomainEnums";
import { apiErrorText } from "../../utils/apiError";
import { formatDate } from "../../utils/formatters";
import { VisitOutcomePill } from "../hr/VisitResultFields";
import Obrolan from "../kerja/Obrolan";
import FotoKunjungan from "./FotoKunjungan";
import { ambilKunjungan, hariIni, jam, lama, namaHari, teksJarak } from "./kunjunganApi";

const JENIS = { sales_order: "Pesanan", sample: "Pesanan sample", special_order: "Pesanan khusus", payment_report: "Laporan bayar", receipt: "Kwitansi" };

function Isi({ label, children }) {
  if (!children) return null;
  return <div><dt className="text-fs-12 text-kn-text-2">{label}</dt><dd className="whitespace-pre-line text-fs-13">{children}</dd></div>;
}
const saat = (t) => (t?.ts ? [jam(t.ts), teksJarak(t)].filter(Boolean).join(", ") : "");

export default function KunjunganRincian({ id, userId, onClose, onBerubah }) {
  const [v, setV] = useState(null);
  const [galat, setGalat] = useState("");
  const { labelOf } = useDomainEnums();
  const muat = useCallback(async () => {
    setGalat("");
    try { setV(await ambilKunjungan(id)); } catch (e) { setGalat(apiErrorText(e, "Rincian kunjungan gagal dimuat.")); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);
  const milik = Boolean(v && userId && v.user_id === userId);
  return (
    <DetailPopup open onClose={onClose} testId="kunjungan-rincian" maxWidth="max-w-2xl" title={v?.customer_name || "Kunjungan"}
      subtitle={v ? `${namaHari(v.date)}, ${v.employee_name}` : ""}
      badges={v && (
        <>
          {v.status === "done" ? <VisitOutcomePill visit={{ ...v, linked_so_id: "" }} /> : <StatusBadge tone="info" label="Sedang berjalan" />}
          {v.check_in?.far && <StatusBadge tone="warning" label="Jauh dari toko" />}
        </>
      )}>
      <ErrorNotice message={galat} onRetry={muat} testId="kunjungan-rincian-galat" />
      {!v && !galat && <p className="text-fs-13 text-kn-text-2">Memuat kunjungan…</p>}
      {v && (
        <div className="space-y-4">
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isi label="Masuk">{saat(v.check_in)}</Isi>
            <Isi label="Keluar">{v.check_out ? `${saat(v.check_out)} (${lama(v.duration_min)})` : ""}</Isi>
            <Isi label="Tujuan">{v.purpose && labelOf("visit_purpose", v.purpose)}</Isi>
            <Isi label="Dokumen">{(v.links || []).map((d) => `${JENIS[d.type] || "Dokumen"} ${d.number}`).join("\n") || v.linked_so_number}</Isi>
            <Isi label="Catatan">{v.notes}</Isi>
            <Isi label="Tindak lanjut">{v.follow_up_date && `${formatDate(v.follow_up_date)}${v.follow_up_note ? `: ${v.follow_up_note}` : ""}`}</Isi>
          </dl>
          <FotoKunjungan visit={v} bolehTambah={milik && v.date === hariIni()} onUbah={(b) => { setV(b); onBerubah?.(); }} testId="kunjungan-rincian-foto" />
          <Obrolan tipe="visit" id={v.id} judul="Obrolan kunjungan ini" />
        </div>
      )}
    </DetailPopup>
  );
}
