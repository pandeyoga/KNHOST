/** Bukti foto/berkas permintaan perubahan: dipilih dulu, diunggah sesudah permintaannya tercatat. */
import { useRef, useState } from "react";
import { Camera, FileText, Paperclip, X } from "lucide-react";
import AttachmentGallery from "../../../components/AttachmentThumb";
import Button, { IconButton } from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { buktiOf, unggahBukti } from "./perubahanApi";

export const JENIS_BERKAS = "image/*,.pdf";

/** Bukti pada permintaan yang sudah tercatat: dibuka di halaman yang sama; selama menunggu, bukti masih bisa ditambah. */
export function BuktiPermintaan({ amd, bolehTambah = false, onBerubah, testId = "bukti" }) {
  const pilih = useRef(null);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState(null);
  const { berkas, tautan } = buktiOf(amd);
  if (!berkas.length && !tautan.length && !bolehTambah) return null;
  const unggah = async (e) => {
    const isi = Array.from(e.target.files || []);
    e.target.value = "";
    setSibuk(true); setGalat(null);
    try {
      for (const f of isi) onBerubah?.(await unggahBukti(amd.id, f));   // eslint-disable-line no-await-in-loop
    } catch (err) { setGalat(err); } finally { setSibuk(false); }
  };
  return (
    <div data-testid={testId}>
      <p className="text-fs-12 font-semibold text-kn-text-2">Bukti</p>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <AttachmentGallery items={berkas} testId={testId} />
        {tautan.map((a) => <a key={a.url} href={a.url} target="_blank" rel="noopener noreferrer" className="text-fs-13 text-kn-action underline">{a.name || a.url}</a>)}
        {bolehTambah && <>
          <Button kecil icon={Paperclip} sibuk={sibuk} onClick={() => pilih.current?.click()} testId={`${testId}-tambah`}>Tambah bukti</Button>
          <input ref={pilih} type="file" accept={JENIS_BERKAS} multiple className="hidden" onChange={unggah} data-testid={`${testId}-berkas`} /></>}
      </div>
      {galat && <div className="mt-1"><ErrorNotice message={galat} testId={`${testId}-galat`} /></div>}
    </div>
  );
}

export default function BuktiUnggah({ berkas, setBerkas, disabled = false, testId = "ubah-bukti" }) {
  const pilih = useRef(null);
  const kamera = useRef(null);
  const tambah = (e) => {
    const baru = Array.from(e.target.files || []);
    e.target.value = "";
    if (baru.length) setBerkas((kini) => [...kini, ...baru]);
  };
  return (
    <div data-testid={testId}>
      <span className="field-label">Bukti (foto percakapan, surat, atau berkas)</span>
      <div className="flex flex-wrap gap-2">
        <Button icon={Paperclip} disabled={disabled} onClick={() => pilih.current?.click()} testId={`${testId}-pilih`}>Pilih berkas</Button>
        <Button icon={Camera} disabled={disabled} className="sm:hidden" onClick={() => kamera.current?.click()} testId={`${testId}-kamera`}>Foto</Button>
        <input ref={pilih} type="file" accept={JENIS_BERKAS} multiple className="hidden" onChange={tambah} data-testid={`${testId}-berkas`} />
        <input ref={kamera} type="file" accept="image/*" capture="environment" className="hidden" onChange={tambah} data-testid={`${testId}-foto`} />
      </div>
      {berkas.length > 0 && (
        <ul className="mt-1.5" data-testid={`${testId}-daftar`}>
          {berkas.map((f, i) => (
            <li key={`${f.name}-${i}`} className="flex items-center gap-2 text-fs-13 text-kn-text">
              <FileText size={14} className="shrink-0 text-kn-text-2" aria-hidden="true" /><span className="min-w-0 flex-1 truncate">{f.name}</span>
              <IconButton kecil icon={X} label={`Hapus ${f.name}`} disabled={disabled} onClick={() => setBerkas((kini) => kini.filter((_, j) => j !== i))} testId={`${testId}-hapus-${i}`} />
            </li>))}
        </ul>)}
    </div>
  );
}
