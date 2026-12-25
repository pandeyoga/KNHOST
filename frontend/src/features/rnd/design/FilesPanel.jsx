/** FilesPanel — satu jenis berkas desain: foto referensi, mockup, file desain asli, atau PNG cetak. */
import { Download, Trash2 } from "lucide-react";
import Button from "../../../components/Button";
import { downloadFile } from "../../../hooks/useBlobUrl";
import { formatDate, formatDecimal } from "../../../utils/formatters";
import { Bagian } from "../../purchasing/daftarBagian";
import { designFileUrl } from "../rndApi";
import BerkasGaleri, { hapusBerkas, TombolUnggah } from "./BerkasGaleri";

const KIND_META = {
  artwork: { label: "Berkas desain", accept: "image/*,.pdf" },
  reference: { label: "Foto referensi", hint: "Contoh atau acuan dari pembuat desain.", accept: "image/*" },
  colorway: { label: "Varian warna final", hint: "Satu berkas untuk tiap warna.", accept: "image/*" },
  mockup: { label: "Mockup", hint: "Contoh desain di produknya. Wajib sebelum desain diaktifkan.", accept: "image/*" },
  source: { label: "File desain asli", hint: "AI, PSD, EPS, PDF, atau ZIP. Wajib, bisa diunduh lagi.", accept: "*/*" },
  // UAT 24 Okt (P3.3) — gambar pattern yang dicetak di surat perintah proofing ke supplier.
  print_png: { label: "PNG cetak", hint: "Paling kecil 600 piksel. Wajib, dicetak di surat perintah proofing.", accept: "image/png" },
};

const fmtBytes = (n) => { const b = Number(n) || 0; return b < 1024 * 1024 ? `${(b / 1024).toFixed(0)} KB` : `${formatDecimal(b / 1024 / 1024, 1)} MB`; };

export default function FilesPanel({ design, kind, canEdit, onDone, onError }) {
  const meta = KIND_META[kind];
  const files = (design.files || []).filter((f) => (f.kind || "artwork") === kind);
  const nama = kind === "print_png" ? meta.label : meta.label.toLowerCase();
  return (
    <Bagian testId={`design-files-${kind}`} judul={`${meta.label}${files.length ? ` (${files.length})` : ""}`} kanan={canEdit && (
      <TombolUnggah design={design} kind={kind} accept={meta.accept} label={`Unggah ${nama}`} pesan={(n) => `${n} ${nama} terunggah.`} onDone={onDone} onError={onError} />)}>
      {meta.hint && <p className="mb-2 text-fs-12 text-kn-text-2">{meta.hint}</p>}
      {files.length === 0 ? <p className="text-fs-14 text-kn-text-2">Belum ada {nama}.</p> : kind === "source" ? (
        <ul className="divide-y divide-kn-row border-y border-kn-divider text-fs-14">
          {files.map((f) => (
            <li key={f.id} className="flex flex-wrap items-center justify-between gap-2 py-2" data-testid={`design-file-${f.id}`}>
              <span className="min-w-0 flex-1 basis-48"><span className="block truncate font-semibold" title={f.filename}>{f.filename}</span>
                <span className="block text-fs-12 text-kn-text-2">{[fmtBytes(f.size), f.uploaded_by, f.uploaded_at && formatDate(f.uploaded_at)].filter(Boolean).join(", ")}</span></span>
              <span className="flex items-center gap-2">
                <Button icon={Download} testId={`design-file-download-${f.id}`} onClick={() => downloadFile(`${designFileUrl(design.id, f.id)}?download=1`, f.filename)}>Unduh</Button>
                {canEdit && <button type="button" className="icon-button" title="Hapus berkas" aria-label={`Hapus ${f.filename}`} data-testid={`design-file-delete-${f.id}`} onClick={() => hapusBerkas(design, f, onDone, onError)}><Trash2 size={16} /></button>}
              </span>
            </li>
          ))}
        </ul>
      ) : <BerkasGaleri design={design} files={files} bisaHapus={canEdit} onDone={onDone} onError={onError} testId={`design-files-lightbox-${kind}`} />}
    </Bagian>
  );
}
