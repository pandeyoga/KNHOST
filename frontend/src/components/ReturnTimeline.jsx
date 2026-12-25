/**
 * ReturnTimeline — satu-satunya linimasa retur: retur pelanggan dan retur ke pemasok, di komputer dan HP (G4-B).
 * Langkah, kejadian, dan posisinya dihitung server dari yang sudah tercatat (`GET …/{id}/timeline`); layar tidak menurunkan
 * keadaan apa pun sendiri.
 *
 *   ret     : dokumen returnya (`id`; `updated_at` berubah = dimuat ulang)
 *   jenis   : "jual" (bawaan) | "beli"
 *   ringkas : HP — langkahnya dulu, kejadiannya dibuka lewat tombol
 *   posisi  : false = kartu posisi tidak diulang karena sudah tampil di layar yang sama
 */
import { useCallback, useEffect, useState } from "react";
import { Check, Circle, Clock, Minus, Route, X } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { apiErrorText } from "../utils/apiError";
import { formatDateTime } from "../utils/formatters";
import Button from "./Button";
import ErrorNotice from "./ErrorNotice";
import PosisiRetur from "./PosisiRetur";

const ALAMAT = { jual: "sales-returns", beli: "purchase-returns" };
const KEADAAN = {
  selesai: { Ikon: Check, bulat: "bg-kn-success-soft text-kn-success-text", teks: "text-kn-text", kata: "" },
  sekarang: { Ikon: Clock, bulat: "bg-kn-action-soft text-kn-action", teks: "text-kn-action", kata: "Sedang ditunggu" },
  nanti: { Ikon: Circle, bulat: "bg-kn-neutral-soft text-kn-text-2", teks: "text-kn-text-2", kata: "Belum" },
  batal: { Ikon: X, bulat: "bg-kn-danger-soft text-kn-danger-text", teks: "text-kn-danger-text", kata: "Berhenti di sini" },
  lewat: { Ikon: Minus, bulat: "bg-kn-neutral-soft text-kn-text-2", teks: "text-kn-text-2", kata: "Tidak perlu" },
};

function Kejadian({ e }) {
  return (
    <li className="text-fs-12 text-kn-text-2" data-testid={`return-timeline-event-${e.tahap}`}>
      <span className="font-semibold text-kn-text">{e.title}</span>{e.doc_no && ` ${e.doc_no}`}
      <span className="block">{[e.at && formatDateTime(e.at), e.by].filter(Boolean).join(", ")}</span>
      {e.detail && <span className="block break-words">{e.detail}</span>}
    </li>
  );
}

function Langkah({ t, kejadian, terakhir, rinci }) {
  const { Ikon, bulat, teks, kata } = KEADAAN[t.keadaan] || KEADAAN.nanti;
  const kapan = t.keadaan === "selesai" || t.keadaan === "batal" ? [t.pada && formatDateTime(t.pada), t.oleh].filter(Boolean).join(", ") : "";
  const berinci = rinci && kejadian.length > 0;
  const keterangan = [kata, t.catatan].filter(Boolean).join(", ");   // sesudah waktu: gudang berikutnya bukan tempat penerimanya
  return (
    <li className="flex gap-3" data-testid={`return-timeline-step-${t.kunci}`} data-keadaan={t.keadaan}>
      <span className="flex flex-col items-center">
        <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${bulat}`}><Ikon size={15} aria-hidden="true" /></span>
        {!terakhir && <span className="my-1 w-px flex-1 bg-kn-divider" />}
      </span>
      <div className="min-w-0 flex-1 pb-4">
        <p className={`text-fs-14 font-semibold ${teks}`}>{t.label}</p>
        {!berinci && kapan && <p className="text-fs-12 text-kn-text-2">{kapan}</p>}
        {keterangan && <p className="text-fs-12 text-kn-text-2">{keterangan[0].toUpperCase() + keterangan.slice(1)}</p>}
        {berinci && <ul className="mt-1 space-y-1.5">{kejadian.map((e, i) => <Kejadian key={i} e={e} />)}</ul>}
      </div>
    </li>
  );
}

export default function ReturnTimeline({ ret, jenis = "jual", ringkas = false, posisi = true }) {
  const [data, setData] = useState(null);
  const [galat, setGalat] = useState("");
  const [rinci, setRinci] = useState(!ringkas);
  const [tertutup, setTertutup] = useState(false);   // akun ini tidak boleh membuka returnya: tidak ada yang ditampilkan
  const id = ret?.id;
  const muat = useCallback(async () => {
    if (!id) return;
    try { setData((await axios.get(`${API}/${ALAMAT[jenis]}/${id}/timeline`)).data); setGalat(""); }
    catch (e) { if ([403, 404].includes(e?.response?.status)) setTertutup(true); else setGalat(apiErrorText(e, "Perjalanan retur belum bisa dimuat.")); }
  }, [id, jenis]);
  useEffect(() => { muat(); }, [muat, ret?.updated_at]);
  if (!id || tertutup) return null;
  const tahap = data?.tahap || [];
  return (
    <section className="section-card !p-3" data-testid="return-timeline">
      <h3 className="mb-2 flex items-center gap-1.5 text-fs-14 font-semibold text-kn-text"><Route size={15} aria-hidden="true" /> Perjalanan retur</h3>
      <ErrorNotice message={galat} onRetry={muat} testId="return-timeline-error" />
      {!data && !galat && <p className="text-fs-13 text-kn-text-2" data-testid="return-timeline-loading">Memuat perjalanan retur…</p>}
      {data && posisi && <PosisiRetur posisi={data.posisi} className="mb-3" />}
      <ol>
        {tahap.map((t, i) => <Langkah key={t.kunci} t={t} rinci={rinci} terakhir={i === tahap.length - 1} kejadian={(data.events || []).filter((e) => e.tahap === t.kunci)} />)}
      </ol>
      {ringkas && tahap.length > 0 && (
        <Button jenis="teks" className="btn-touch w-full" onClick={() => setRinci((v) => !v)} testId="return-timeline-rinci">{rinci ? "Tutup rinciannya" : "Lihat semua kejadian"}</Button>)}
    </section>
  );
}
