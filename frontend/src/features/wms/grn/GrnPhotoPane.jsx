import { useEffect, useState } from "react";
import { RotateCw, ZoomIn, ZoomOut } from "lucide-react";
import { grnApi } from "./grnApi";
import Button, { IconButton } from "../../../components/Button";

/** Putar gambar lewat canvas (bukan CSS) supaya foto yang diputar tetap utuh di dalam panel. */
function useRotated(url, rot) {
  const [out, setOut] = useState("");
  useEffect(() => {
    if (!url || !rot) { setOut(url); return undefined; }
    let alive = true, obj = "";
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      const side = rot % 180 !== 0;
      c.width = side ? img.height : img.width; c.height = side ? img.width : img.height;
      const ctx = c.getContext("2d");
      ctx.translate(c.width / 2, c.height / 2); ctx.rotate((rot * Math.PI) / 180); ctx.drawImage(img, -img.width / 2, -img.height / 2);
      c.toBlob((b) => { if (alive && b) { obj = URL.createObjectURL(b); setOut(obj); } }, "image/jpeg", 0.9);
    };
    img.src = url;
    return () => { alive = false; if (obj) URL.revokeObjectURL(obj); };
  }, [url, rot]);
  return out;
}

/** Foto SJ (kiri layar Review): dimuat lewat axios (header auth + entitas), zoom & putar. */
export default function GrnPhotoPane({ grn }) {
  const files = grn.files || [];
  const [page, setPage] = useState(1);
  const [url, setUrl] = useState("");
  const [zoom, setZoom] = useState(1);
  const [rot, setRot] = useState(0);
  const autoRot = (grn.extraction?.orientation || []).find((o) => o.page === page)?.rotate_cw || 0;
  useEffect(() => { setRot(autoRot); }, [autoRot, page]);
  useEffect(() => {
    if (!files.length) return undefined;
    let obj = "";
    grnApi.fileBlob(grn.id, page).then((b) => { obj = URL.createObjectURL(b); setUrl(obj); }).catch(() => setUrl(""));
    return () => { if (obj) URL.revokeObjectURL(obj); };
  }, [grn.id, page, files.length]);
  const shown = useRotated(url, rot);
  if (!files.length) return <div data-testid="grn-photo-empty" className="flex h-64 items-center justify-center rounded-xl border border-dashed border-kn-divider text-fs-12 text-kn-text-2">Belum ada foto surat jalan.</div>;
  const cur = files.find((f) => f.page === page) || files[0];
  return (
    <div data-testid="grn-photo-pane" className="rounded-xl border border-kn-divider bg-kn-neutral-soft">
      <div className="flex items-center gap-1 border-b border-kn-divider px-2 py-1.5 text-fs-12">
        {files.map((f) => (
          <Button key={f.page} kecil aria-pressed={f.page === page} className={f.page === page ? "!border-kn-action !text-kn-action" : ""}
            testId={`grn-photo-page-${f.page}`} onClick={() => setPage(f.page)}>{f.page}</Button>
        ))}
        <span className="flex-1" />
        <IconButton kecil icon={ZoomOut} label="Perkecil" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))} />
        <IconButton kecil icon={ZoomIn} label="Perbesar" testId="grn-photo-zoom" onClick={() => setZoom((z) => Math.min(3, z + 0.25))} />
        {autoRot > 0 && <span data-testid="grn-photo-auto-rotated" className="mr-1 rounded bg-kn-action-soft px-1.5 py-0.5 text-fs-12 font-semibold text-kn-action">diputar otomatis</span>}
        <IconButton kecil icon={RotateCw} label="Putar" testId="grn-photo-rotate" onClick={() => setRot((r) => (r + 90) % 360)} />
      </div>
      <div className="max-h-[55vh] overflow-auto p-2 lg:h-[60vh] lg:max-h-none">
        {cur?.content_type === "application/pdf"
          ? <iframe title="SJ" src={url} className="h-full w-full" />
          : shown && <img data-testid="grn-photo-img" src={shown} alt={`Surat jalan halaman ${page}`} style={{ transform: `scale(${zoom})`, transformOrigin: "top left" }} className="max-w-full transition-transform" />}
      </div>
    </div>
  );
}
