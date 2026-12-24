/** FilesPanel — berkas berjenis: artwork (per ronde), foto referensi, mockup, file desain asli (source). */
import { useState } from "react";
import MediaLightbox from "../../../components/MediaLightbox";   // UAT 24 Okt (P17) — pratinjau di halaman
import { downloadFile } from "../../../hooks/useBlobUrl";
import DesignImage from "./DesignImage";
import { Download, FileArchive, Image as ImageIcon, Trash2, Upload } from "lucide-react";
import { deleteDesignFile, designFileUrl, uploadDesignKindFile } from "../rndApi";
import { errMsg, roundLabel } from "../rndMeta";

const KIND_META = {
  artwork: { label: "Berkas desain", hint: "hasil kerja ronde berjalan — boleh unggah 1–7 file sekaligus", accept: "image/*,.pdf" },
  reference: { label: "Foto referensi", hint: "inspirasi / acuan dari pembuat desain", accept: "image/*" },
  colorway: { label: "Varian warna final", hint: "satu file per warna dari desain yang di-ACC", accept: "image/*" },
  mockup: { label: "Mockup", hint: "visual penerapan desain ACC di produk — WAJIB sebelum aktif", accept: "image/*" },
  source: { label: "File desain asli", hint: "AI / PSD / EPS / PDF / ZIP — WAJIB, bisa diunduh kembali", accept: "*/*" },
  // UAT 24 Okt (P3.3) — gambar pattern yang dicetak di surat perintah proofing ke supplier.
  print_png: { label: "PNG cetak", hint: "PNG desain ACC (min. 600 px sisi terpendek) — WAJIB, dicetak di surat perintah proofing", accept: "image/png" },
};

const fmtBytes = (n) => { const b = Number(n) || 0; return b < 1024 * 1024 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`; };

export default function FilesPanel({ design, kind, canEdit, onDone, onError }) {
  const meta = KIND_META[kind];
  const files = (design.files || []).filter((f) => (f.kind || "artwork") === kind);
  const [view, setView] = useState(-1);
  const items = files.map((f) => ({ url: designFileUrl(design.id, f.id), filename: f.filename, content_type: f.content_type }));

  const uploadAll = async (list) => {
    let ok = 0;
    for (const file of list) {
      try { await uploadDesignKindFile(design.id, kind, file); ok += 1; }
      catch (e) { onError?.(errMsg(e, `Unggah "${file.name}" gagal.`)); }
    }
    if (ok) onDone?.(`${ok} ${meta.label.toLowerCase()} terunggah${kind === "artwork" ? ` pada ${roundLabel(design.version)}` : ""}.`);
  };

  const del = (f) => deleteDesignFile(design.id, f.id).then(() => onDone?.("Berkas dihapus.")).catch((e) => onError?.(errMsg(e)));

  return (
    <div data-testid={`design-files-${kind}`}>
      {view >= 0 && <MediaLightbox items={items} index={view} onClose={() => setView(-1)} testId={`design-files-lightbox-${kind}`} />}
      <div className="mb-2 flex items-center justify-between gap-2">
        <p className="text-fs-12 text-kn-text-2"><b>{meta.label}</b> · {meta.hint} · {files.length} berkas</p>
        {canEdit && (
          <label className="secondary-button cursor-pointer !py-1 text-fs-12" data-testid={`design-upload-${kind}-label`}>
            <Upload size={12} /> Unggah {meta.label.toLowerCase()}
            <input type="file" className="hidden" accept={meta.accept} multiple data-testid={`design-upload-${kind}`}
              onChange={(e) => { uploadAll(Array.from(e.target.files || [])); e.target.value = ""; }} />
          </label>
        )}
      </div>
      {files.length === 0 ? (
        <div className="flex h-24 flex-col items-center justify-center rounded-lg border border-dashed border-kn-divider text-fs-12 text-kn-text-2">
          {kind === "source" ? <FileArchive size={18} className="mb-1" /> : <ImageIcon size={18} className="mb-1" />} belum ada {meta.label.toLowerCase()}
        </div>
      ) : kind === "source" ? (
        <ul className="divide-y divide-kn-divider rounded-lg border border-kn-divider">
          {files.map((f) => (
            <li key={f.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2" data-testid={`design-file-${f.id}`}>
              <span className="flex min-w-0 items-center gap-2 text-fs-12">
                <FileArchive size={14} className="shrink-0 text-kn-action" />
                <span className="min-w-0">
                  <p className="truncate font-semibold" title={f.filename}>{f.filename}</p>
                  <p className="text-fs-12 text-kn-text-2">{fmtBytes(f.size)} · {f.uploaded_by || ""} · {f.uploaded_at ? new Date(f.uploaded_at).toLocaleDateString("id-ID", { dateStyle: "medium" }) : ""}</p>
                </span>
              </span>
              <span className="flex items-center gap-1.5">
                <button type="button" className="secondary-button !py-1 text-fs-12" onClick={() => downloadFile(`${designFileUrl(design.id, f.id)}?download=1`, f.filename)} data-testid={`design-file-download-${f.id}`}>
                  <Download size={12} /> Unduh
                </button>
                {canEdit && <button className="icon-button text-kn-danger-text" title="Hapus" data-testid={`design-file-delete-${f.id}`} onClick={() => del(f)}><Trash2 size={13} /></button>}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-6">
          {files.map((f) => (
            <div key={f.id} className="group relative overflow-hidden rounded-lg border border-kn-divider bg-kn-neutral-soft" data-testid={`design-file-${f.id}`}>
              <button type="button" onClick={() => setView(files.indexOf(f))} className="block aspect-square w-full" data-testid={`design-file-open-${f.id}`}>
                {f.content_type?.startsWith("image/")
                  ? <DesignImage src={designFileUrl(design.id, f.id)} alt={f.filename} className="h-full w-full object-cover" loading="lazy" />
                  : <span className="flex h-full items-center justify-center text-fs-12 font-bold">PDF</span>}
              </button>
              {kind === "artwork" && (
                <span className="absolute left-1 top-1 rounded bg-white/90 px-1 py-0.5 text-fs-12 font-bold text-kn-action">{roundLabel(f.version || 1)}</span>
              )}
              <div className="px-1.5 py-1 text-fs-12 leading-tight">
                <p className="truncate font-semibold" title={f.filename}>{f.filename}</p>
                <p className="text-kn-text-2">{f.uploaded_by || ""}</p>
              </div>
              {canEdit && (
                <button className="absolute right-1 top-1 hidden rounded bg-white/90 p-1 text-kn-danger-text shadow group-hover:block"
                  data-testid={`design-file-delete-${f.id}`} title="Hapus berkas" onClick={() => del(f)}>
                  <Trash2 size={11} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
