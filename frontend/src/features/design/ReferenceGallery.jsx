/**
 * ReferenceGallery — gambar referensi brief pada Permintaan Desain.
 * Dipakai di modal buat (pratinjau lokal sebelum permintaan punya nomor) dan di panel
 * rincian (unggah/hapus ke server). Referensi ikut OTOMATIS ke tab Referensi desain Studio.
 */
import DesignImage from "../rnd/design/DesignImage";
import MediaLightbox from "../../components/MediaLightbox";
import { AttachmentThumb } from "../../components/AttachmentThumb";
import { kindOf } from "../../hooks/useBlobUrl";
import { useEffect, useMemo, useState } from "react";
import { Image as ImageIcon, Trash2, Upload } from "lucide-react";
import { referenceUrl } from "./designRequestsApi";

export default function ReferenceGallery({ requestId, files = [], localFiles = [], canEdit, onPick, onRemove, busy, testId = "dsr-references" }) {
  const previews = useMemo(() => localFiles.map((f) => ({ file: f, url: URL.createObjectURL(f) })), [localFiles]);
  useEffect(() => () => previews.forEach((p) => URL.revokeObjectURL(p.url)), [previews]);
  const total = files.length + localFiles.length;
  const [view, setView] = useState(-1);   // UAT 24 Okt (P17)
  const items = files.map((f) => ({ url: referenceUrl(requestId, f.id), filename: f.filename, content_type: f.content_type || "image/*" }));

  return (
    <div data-testid={testId}>
      <div className="mb-1.5 flex items-center justify-between">
        <p className="text-fs-12 text-kn-text-2"><b>Gambar referensi</b> · inspirasi / acuan untuk desainer · {total} gambar</p>
        {canEdit && (
          <label className={`secondary-button cursor-pointer !py-1 text-fs-12 ${busy ? "pointer-events-none opacity-60" : ""}`} data-testid={`${testId}-upload-label`}>
            <Upload size={12} /> Tambah gambar
            <input type="file" className="hidden" accept="image/*" multiple data-testid={`${testId}-upload`}
              onChange={(e) => { onPick?.(Array.from(e.target.files || [])); e.target.value = ""; }} />
          </label>
        )}
      </div>
      {view >= 0 && <MediaLightbox items={items} index={view} onClose={() => setView(-1)} testId={`${testId}-lightbox`} />}
      {total === 0 ? (
        <div className="flex h-16 flex-col items-center justify-center rounded-lg border border-dashed border-kn-divider text-fs-12 text-kn-text-2" data-testid={`${testId}-empty`}>
          <ImageIcon size={16} className="mb-0.5" /> belum ada gambar referensi
        </div>
      ) : (
        <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-6">
          {files.map((f) => (
            <figure key={f.id} className="group relative aspect-square overflow-hidden rounded-lg border border-kn-divider bg-kn-neutral-soft" data-testid={`${testId}-item-${f.id}`}>
              {/* UAT 24 Okt (P17) — dimuat lewat axios (header badan usaha) + lightbox; dulu <img src> polos (403 di PT lain).
                  Audit UI tahap 2 (G5-05): gagal muat → ikon + teks "Gambar tidak dapat dimuat" (dulu kotak abu kosong). */}
              {/* G1-A — referensi pesanan khusus boleh PDF: tampil sebagai berkas + namanya (dulu "Gambar tidak dapat dimuat"). */}
              {kindOf(items[files.indexOf(f)]) === "image" ? (
                <button type="button" className="block h-full w-full" title={f.filename || "Gambar referensi"}
                  data-testid={`${testId}-open-${f.id}`} data-url={items[files.indexOf(f)]?.url || ""} onClick={() => setView(files.indexOf(f))}>
                  <DesignImage src={items[files.indexOf(f)]?.url} alt={f.filename || ""} loading="lazy" className="h-full w-full object-cover" />
                </button>
              ) : (
                <>
                  <AttachmentThumb item={items[files.indexOf(f)]} fill testId={`${testId}-open-${f.id}`} onOpen={() => setView(files.indexOf(f))} />
                  <span className="pointer-events-none absolute inset-x-1 bottom-1 truncate text-center text-fs-12 text-kn-text-2">{f.filename}</span>
                </>
              )}
              {canEdit && (
                <button type="button" className="absolute right-1 top-1 hidden rounded bg-white/90 p-1 text-kn-danger-text shadow group-hover:block"
                  data-testid={`${testId}-delete-${f.id}`} title="Hapus" onClick={() => onRemove?.(f)}>
                  <Trash2 size={11} />
                </button>
              )}
            </figure>
          ))}
          {previews.map((p, i) => (
            <figure key={p.url} className="group relative aspect-square overflow-hidden rounded-lg border border-dashed border-kn-divider bg-kn-special-soft" data-testid={`${testId}-local-${i}`}>
              <img src={p.url} alt={p.file.name} className="h-full w-full object-cover" />
              <span className="absolute bottom-1 left-1 rounded bg-white/90 px-1 text-fs-12 font-bold text-kn-action">baru</span>
              {canEdit && (
                <button type="button" className="absolute right-1 top-1 hidden rounded bg-white/90 p-1 text-kn-danger-text shadow group-hover:block"
                  data-testid={`${testId}-local-remove-${i}`} title="Buang" onClick={() => onRemove?.(null, i)}>
                  <Trash2 size={11} />
                </button>
              )}
            </figure>
          ))}
        </div>
      )}
    </div>
  );
}
