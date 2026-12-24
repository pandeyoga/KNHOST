/**
 * BerkasGaleri — deretan berkas desain (gambar kecil; klik = `MediaLightbox`). Dipakai ronde, mockup, referensi, dan PNG cetak.
 * Tombol hapus selalu terlihat (layar sentuh tidak punya sorot) dan selalu minta kepastian.
 */
import { useRef, useState } from "react";
import { Trash2, Upload } from "lucide-react";
import Button from "../../../components/Button";
import MediaLightbox from "../../../components/MediaLightbox";
import { askConfirm } from "../../../services/confirmService";
import { deleteDesignFile, designFileUrl, uploadDesignKindFile } from "../rndApi";
import { errMsg } from "../rndMeta";
import DesignImage from "./DesignImage";

/** Hapus satu berkas sesudah ditanya. */
export async function hapusBerkas(design, f, onDone, onError) {
  if (!await askConfirm({ title: "Hapus berkas ini?", message: f.filename, confirmLabel: "Hapus", danger: true })) return;
  try { await deleteDesignFile(design.id, f.id); onDone?.("Berkas dihapus."); } catch (e) { onError?.(errMsg(e, "Berkas belum terhapus.")); }
}

/** Tombol unggah (boleh beberapa berkas sekaligus). `pesan(n)` = kalimat sesudah berhasil. */
export function TombolUnggah({ design, kind, accept, label, utama = false, pesan, onDone, onError }) {
  const ref = useRef(null);
  const [sibuk, setSibuk] = useState(false);
  const unggah = async (list) => {
    let n = 0;
    setSibuk(true);
    for (const file of list) {
      try { await uploadDesignKindFile(design.id, kind, file); n += 1; } catch (e) { onError?.(errMsg(e, `${file.name} belum terunggah.`)); }
    }
    setSibuk(false);
    if (n) onDone?.(pesan(n));
  };
  return (
    <>
      <input ref={ref} type="file" className="hidden" accept={accept} multiple data-testid={`design-upload-${kind}`}
        onChange={(e) => { const list = Array.from(e.target.files || []); e.target.value = ""; if (list.length) unggah(list); }} />
      <Button icon={Upload} jenis={utama ? "utama" : undefined} sibuk={sibuk} testId={`design-upload-${kind}-label`} onClick={() => ref.current?.click()}>{label}</Button>
    </>
  );
}

export default function BerkasGaleri({ design, files, bisaHapus = false, onDone, onError, testId, bukaTestId = (f) => `design-file-open-${f.id}` }) {
  const [view, setView] = useState(-1);
  const items = files.map((f) => ({ url: designFileUrl(design.id, f.id), filename: f.filename, content_type: f.content_type }));
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(112px,1fr))] gap-2">
      {view >= 0 && <MediaLightbox items={items} index={view} onClose={() => setView(-1)} testId={testId} />}
      {files.map((f, i) => (
        <div key={f.id} className="min-w-0 overflow-hidden rounded-md border border-kn-divider" data-testid={`design-file-${f.id}`}>
          <button type="button" onClick={() => setView(i)} aria-label={`Buka ${f.filename}`} className="block aspect-square w-full bg-kn-neutral-soft" data-testid={bukaTestId(f)}>
            {f.content_type?.startsWith("image/")
              ? <DesignImage src={designFileUrl(design.id, f.id)} alt={f.filename} className="h-full w-full object-cover" loading="lazy" />
              : <span className="flex h-full items-center justify-center text-fs-14 font-semibold text-kn-text-2">PDF</span>}
          </button>
          <div className="flex items-center gap-1 px-2 py-1">
            <p className="min-w-0 flex-1 truncate text-fs-12 text-kn-text-2" title={[f.filename, f.uploaded_by].filter(Boolean).join(", ")}>{f.filename}</p>
            {bisaHapus && (
              <button type="button" className="icon-button btn-sm shrink-0" title="Hapus berkas" aria-label={`Hapus ${f.filename}`} data-testid={`design-file-delete-${f.id}`}
                onClick={() => hapusBerkas(design, f, onDone, onError)}><Trash2 size={14} /></button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
