/**
 * UAT 24 Okt (P17) — thumbnail lampiran yang bisa dipratinjau di halaman yang sama (tanpa unduh):
 *  · AttachmentThumb  — satu kotak thumbnail (foto: gambar; video/PDF/berkas: ikon + nama).
 *  · AttachmentGallery — deret thumbnail + MediaLightbox bersama (klik → lightbox, ←/→ antar-lampiran).
 * Berkas dimuat lewat axios (header badan usaha) — tidak ada `href` mentah / token di URL.
 * items: [{ url, filename?, content_type?, caption? }]. `onHapus(item, i)` (opsional) = tombol hapus di samping tiap thumbnail.
 */
import { useState } from "react";
import { FileText, Film, ImageOff, Loader2, Trash2 } from "lucide-react";
import { IconButton } from "./Button";
import MediaLightbox from "./MediaLightbox";
import { fileNameOf, kindOf, useBlobUrl } from "../hooks/useBlobUrl";

export function AttachmentThumb({ item, size = 56, onOpen, testId, showName = false, fill = false }) {
  const kind = kindOf(item);
  const { src, status } = useBlobUrl(item?.url, kind === "image");
  const box = fill ? { width: "100%", height: "100%" } : { width: size, height: size };
  let inner;
  if (kind === "image" && status === "ok") inner = <img src={src} alt={fileNameOf(item)} className="h-full w-full object-cover" loading="lazy" />;
  else if (kind === "image" && status === "loading") inner = <Loader2 size={14} className="animate-spin text-kn-text-2" />;
  else if (kind === "image") inner = <ImageOff size={14} className="text-kn-danger-text" />;
  else if (kind === "video") inner = <Film size={18} className="text-kn-neutral" />;
  else inner = <FileText size={18} className="text-kn-neutral" />;
  return (
    <button type="button" onClick={onOpen} title={fileNameOf(item)} data-testid={testId} data-url={item?.url || ""}
      className={`group ${fill ? "block h-full w-full" : "inline-flex flex-col items-center gap-0.5 align-top"}`}>
      <span style={box} className={`flex items-center justify-center overflow-hidden bg-kn-neutral-soft ${fill ? "" : "rounded-md border border-kn-divider group-hover:border-kn-action"}`}>{inner}</span>
      {showName && <span className="max-w-[88px] truncate text-fs-12 text-kn-text-2">{fileNameOf(item)}</span>}
    </button>
  );
}

export default function AttachmentGallery({ items, size = 56, showName = false, testId = "att", emptyText = "", onHapus = null }) {
  const [open, setOpen] = useState(-1);
  const list = (items || []).filter((x) => x && x.url);
  if (!list.length) return emptyText ? <span className="text-fs-12 text-kn-text-2">{emptyText}</span> : null;
  return (
    <>
      <span className="inline-flex flex-wrap gap-1.5" data-testid={`${testId}-gallery`}>
        {list.map((it, i) => {
          const kotak = <AttachmentThumb key={`${it.url}-${i}`} item={it} size={size} showName={showName} onOpen={(e) => { e?.stopPropagation?.(); setOpen(i); }}
            testId={`${testId}-thumb-${i}`} />;
          return onHapus ? (
            <span key={`${it.url}-${i}`} className="inline-flex items-start">{kotak}
              <IconButton kecil icon={Trash2} label={`Hapus ${fileNameOf(it)}`} testId={`${testId}-hapus-${i}`} onClick={() => onHapus(it, i)} /></span>) : kotak;
        })}
      </span>
      {open >= 0 && <MediaLightbox items={list} index={open} onClose={() => setOpen(-1)} testId={`${testId}-lightbox`} />}
    </>
  );
}
