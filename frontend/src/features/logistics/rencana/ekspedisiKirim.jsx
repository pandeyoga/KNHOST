/**
 * Bagian yang hanya dipunyai kiriman lewat ekspedisi: urutan kerjanya (diserahkan, resi, sampai), nomor resi per surat jalan, dan Tandai sampai.
 * Dipakai rincian pengiriman, rincian satu kiriman, daftar Kiriman lewat ekspedisi, dan HP gudang, jadi aturannya sama di semuanya.
 *
 * `kirim` = { id, status, tracking_no, sampai, bisa_resi } satu surat jalan (server: `perjalanan_service.rinci`).
 */
import { useState } from "react";
import { Check, PackageCheck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate, formatDateTime, todayWib } from "../../../utils/formatters";
import TanggalTerima from "../TanggalTerima";
import { simpanResi, tandaiSampai } from "./rencanaApi";

export const sudahSampai = (k) => ["delivered", "completed"].includes(k?.status);
const sebutGagal = (rows) => rows.map((x) => [x.surat_jalan, x.pesan].filter(Boolean).join(": ")).join(" ");

/** Kirim isian resi, lalu tampilkan yang tersimpan dan yang tidak. → yang tersimpan, atau null bila permintaannya sendiri gagal. */
export function useResi(onSelesai) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const simpan = async (isian) => {
    setSibuk(true); setGalat("");
    try {
      const r = await simpanResi(isian);
      if (r.tersimpan.length) notifySuccess(r.tersimpan.length > 1 ? `Resi ${r.tersimpan.length} surat jalan tersimpan.` : "Resi tersimpan.");
      if (r.gagal.length) setGalat(sebutGagal(r.gagal));
      setSibuk(false);
      await onSelesai?.(r);
      return r.tersimpan;
    } catch (e) { setGalat(apiErrorText(e, "Resi belum tersimpan. Coba lagi.")); setSibuk(false); return null; }
  };
  return { sibuk, galat, setGalat, simpan };
}

/** Resi satu surat jalan: terbaca, atau diisi dan diganti di tempat. */
export function ResiSurat({ kirim: k, bolehIsi = false, hp = false, onSelesai, testId = "resi" }) {
  const [isi, setIsi] = useState(null);      // null = tidak sedang mengganti yang sudah ada
  const r = useResi(onSelesai);
  if (!k) return null;
  const mengisi = bolehIsi && k.bisa_resi !== false && (!k.tracking_no || isi !== null);
  const teks = (isi ?? k.tracking_no ?? "").trim();
  const simpan = async () => { if ((await r.simpan([{ id: k.id, resi: teks, dilihat: k.tracking_no || "" }]))?.length) setIsi(null); };
  if (!mengisi) {
    return (
      <p className="flex flex-wrap items-center gap-x-2 text-fs-13 text-kn-text" data-testid={testId}><span className="text-kn-text-2">Resi</span>{k.tracking_no ? <b className="break-all">{k.tracking_no}</b> : <span className="text-kn-text-2">belum diisi</span>}
        {bolehIsi && k.bisa_resi !== false && <Button kecil={!hp} className={hp ? "btn-touch" : ""} jenis="teks" onClick={() => setIsi(k.tracking_no)} testId={`${testId}-ganti`}>Ganti</Button>}</p>
    );
  }
  return (
    <div className="grid gap-1" data-testid={testId}>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (teks && teks !== k.tracking_no) simpan(); }}>
        <label className="min-w-[180px] flex-1"><span className="field-label">Nomor resi</span>
          <input className="field" value={isi ?? ""} maxLength={60} placeholder="Isi nanti juga bisa" autoComplete="off" onChange={(e) => setIsi(e.target.value)} data-testid={`${testId}-isian`} /></label>
        <Button kecil={!hp} className={hp ? "btn-touch" : ""} type="submit" sibuk={r.sibuk} disabled={!teks || teks === k.tracking_no} testId={`${testId}-simpan`}>Simpan resi</Button>
        {k.tracking_no && <Button kecil={!hp} className={hp ? "btn-touch" : ""} jenis="teks" onClick={() => { setIsi(null); r.setGalat(""); }}>Tidak jadi</Button>}
      </form>
      <ErrorNotice message={r.galat} onDismiss={() => r.setGalat("")} testId={`${testId}-galat`} />
    </div>
  );
}

/** Diserahkan ke kurir → Isi nomor resi → Sampai. `surat` = [kirim] surat jalan yang masih dibawa pengiriman ini. */
export function LangkahEkspedisi({ diserahkan = "", surat = [], testId = "langkah-ekspedisi" }) {
  const resi = surat.filter((k) => k.tracking_no).length, tiba = surat.filter(sudahSampai).length, n = surat.length;
  const langkah = [["Diserahkan ke kurir", Boolean(diserahkan), diserahkan ? formatDateTime(diserahkan) : "Belum"], ["Isi nomor resi", n > 0 && resi === n, n ? `${resi} dari ${n} terisi` : "Boleh menyusul"], ["Sampai", n > 0 && tiba === n, tiba ? `${tiba} dari ${n} surat jalan` : "Ditandai, tanpa foto"]];
  const kini = langkah.findIndex((l) => !l[1]);
  return (
    <ol className="grid grid-cols-3 gap-2" data-testid={testId}>
      {langkah.map(([judul, jadi, ket], i) => (
        <li key={judul} className="grid min-w-0 justify-items-center gap-1 text-center" aria-current={i === kini ? "step" : undefined} data-testid={`${testId}-${i + 1}`} data-jadi={jadi ? "ya" : "tidak"}>
          <span className={`grid h-7 w-7 place-items-center rounded-full text-fs-13 font-semibold ${jadi ? "bg-kn-success-text text-white" : i === kini ? "bg-kn-action text-white" : "border border-kn-field-border text-kn-text-2"}`} aria-hidden="true">{jadi ? <Check size={16} /> : i + 1}</span>
          <span className="text-fs-13 font-medium text-kn-text">{judul}<span className="sr-only">{jadi ? ", selesai" : ""}</span></span>
          <span className="text-fs-12 text-kn-text-2">{ket}</span>
        </li>))}
    </ol>
  );
}

/** Kiriman ekspedisi sampai di tujuan, satu atau beberapa sekaligus. `kiriman` = [{ id, surat_jalan, nama, berangkat }]. Fotonya tidak diminta. */
export function SampaiForm({ kiriman, onClose, onSaved }) {
  const [f, setF] = useState({ tanggal: todayWib(), penerima: "" });
  const [ids, setIds] = useState(() => kiriman.map((k) => k.id));      // tiap toko bisa tiba di hari yang berbeda
  // Tanggalnya paling awal hari berangkat yang paling akhir di antara yang dicentang: satu tanggal berlaku untuk semuanya.
  const berangkat = kiriman.filter((k) => ids.includes(k.id)).map((k) => k.berangkat || "").sort().at(-1);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const r = await tandaiSampai(ids, f);
      if (r.tersimpan.length) notifySuccess(r.tersimpan.length > 1 ? `${r.tersimpan.length} surat jalan ditandai sampai.` : "Ditandai sampai.");
      setSibuk(false);
      if (r.gagal.length) setGalat(sebutGagal(r.gagal));
      await onSaved?.(r);
      if (!r.gagal.length) onClose();
    } catch (e) { setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} icon={PackageCheck} title="Tandai sampai" size="sm" testId="sampai-form" busy={sibuk} error={galat} onSubmit={simpan} submitLabel={ids.length > 1 ? `Tandai ${ids.length} surat jalan` : "Tandai sampai"} submitDisabled={!f.tanggal || !ids.length}>
      <div className="grid gap-3">
        {kiriman.length === 1 ? <p className="text-fs-13" data-testid="sampai-kiriman"><b>{kiriman[0].surat_jalan}</b>{kiriman[0].nama ? `, ${kiriman[0].nama}` : ""}</p> : (
          <fieldset data-testid="sampai-kiriman"><legend className="field-label">Yang sudah sampai</legend>
            <div className="max-h-56 overflow-y-auto">{kiriman.map((k) => (
              <label key={k.id} className="flex min-h-11 items-center gap-2 border-t border-kn-divider text-fs-13 first:border-t-0"><input type="checkbox" checked={ids.includes(k.id)} data-testid={`sampai-pilih-${k.id}`} onChange={(e) => setIds((x) => (e.target.checked ? [...x, k.id] : x.filter((i) => i !== k.id)))} />
                <span className="min-w-0"><b>{k.surat_jalan}</b>{k.nama ? `, ${k.nama}` : ""}</span></label>))}</div></fieldset>)}
        <TanggalTerima label="Tanggal sampai" value={f.tanggal} berangkat={berangkat} onChange={(tanggal) => setF((x) => ({ ...x, tanggal }))} testId="sampai-tanggal" />
        <label className="block"><span className="field-label">Nama penerima</span><input className="field" value={f.penerima} maxLength={80} placeholder="Boleh kosong" onChange={(e) => setF((x) => ({ ...x, penerima: e.target.value }))} data-testid="sampai-penerima" /></label>
        <p className="text-fs-12 text-kn-text-2">Fotonya tidak diminta. Pesanannya selesai bila semua surat jalannya sudah sampai.</p>
      </div>
    </FormModal>
  );
}

/** "Sampai 27 Des 2026", dengan nama penerimanya bila tercatat. */
export const sebutSampai = (pod) => (pod ? [`Sampai ${formatDate(pod.received_at)}`, pod.receiver_name && `diterima ${pod.receiver_name}`].filter(Boolean).join(", ") : "");
