/**
 * SampleProofGallery — foto hasil satu jenis, satu kolom per pemasok, supaya bisa dibandingkan dengan mata. Hanya muncul bila
 * lebih dari satu pemasok sudah mengirim foto (diputuskan pemanggil); bukti satu pemasok sudah tampil di rondenya. Klik foto = `MediaLightbox` bersama.
 */
import { useMemo, useState } from "react";
import MediaLightbox from "../../components/MediaLightbox";
import { roundProofUrl } from "./rndApi";
import { ROUND_RESULT_META } from "./rndMeta";
import { roundTypeOf } from "./sampleTypeMeta";
import ProofImage from "./ProofImage";

/** Keterangan foto: "Pemasok · Ronde 2 · Lolos · skor 86". */
function captionOf(it) {
  const rm = ROUND_RESULT_META[it.round.result || ""] || ROUND_RESULT_META[""];
  return [it.supplierName, `Ronde ${it.round.round_no}`, rm.label, it.round.score != null ? `skor ${it.round.score}` : ""]
    .filter(Boolean).join(" · ");
}

export default function SampleProofGallery({ sample, code }) {
  const [openIdx, setOpenIdx] = useState(-1);
  const cols = useMemo(() => (sample.participants || []).map((p) => {
    const rounds = (sample.rounds || []).filter((r) => r.supplier_id === p.supplier_id && roundTypeOf(r, sample) === code);
    const items = rounds.flatMap((round) => (round.attachments || []).map((a) => ({
      a, round, url: roundProofUrl(sample.id, round.id, a.id), supplierName: p.supplier_name,
    })));
    return { p, rounds, items };
  }).filter((c) => c.rounds.length > 0), [sample, code]);
  const all = useMemo(() => cols.flatMap((c) => c.items), [cols]);
  if (cols.length === 0) return null;
  const openFile = (fileId) => setOpenIdx(all.findIndex((x) => x.a.id === fileId));

  return (
    <div data-testid={`sample-proof-gallery-${code}`}>
      {all.length === 0 ? (
        <p className="text-fs-14 text-kn-text-2" data-testid={`sample-proof-empty-${code}`}>Belum ada foto bukti untuk jenis ini. Unggah dari ronde yang sedang terbuka.</p>
      ) : (
        <div className="grid grid-cols-1 gap-x-4 gap-y-3 sm:grid-cols-[repeat(auto-fit,minmax(200px,1fr))]">
          {cols.map(({ p, items }) => (
            <div key={p.supplier_id} className="min-w-0" data-testid={`sample-proof-col-${code}-${p.supplier_id}`}>
              <p className="mb-1.5 truncate text-fs-14 font-semibold">{p.supplier_name}</p>
              {items.length === 0 ? <p className="text-fs-12 text-kn-text-2">Belum ada bukti</p> : (
                <div className="grid grid-cols-[repeat(auto-fill,minmax(84px,1fr))] gap-1.5">
                  {items.map((it) => (
                    <button key={it.a.id} type="button" onClick={() => openFile(it.a.id)} title={it.a.filename} data-testid={`sample-proof-thumb-${it.a.id}`}
                      className="overflow-hidden rounded-md border border-kn-divider text-left hover:border-kn-action">
                      <ProofImage url={it.url} attachment={it.a} alt={it.a.filename} className="aspect-square w-full" />
                      <span className="block px-1.5 py-1 text-fs-12 text-kn-text-2">Ronde {it.round.round_no}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {openIdx >= 0 && (
        <MediaLightbox index={openIdx} onClose={() => setOpenIdx(-1)} testId="sample-proof-lightbox"
          items={all.map((it) => ({ url: it.url, filename: it.a.filename, content_type: it.a.content_type, caption: captionOf(it) }))} />
      )}
    </div>
  );
}
