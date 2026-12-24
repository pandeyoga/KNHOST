/**
 * DesignCards — kartu layar **Desain & Pattern** (fase 3 · P6, D-09).
 *  · `DesignCard`   — kartu mode Master (kode, ronde, ditahan, proofing, berkas final).
 *  · `ShowcaseCard` — kartu mode Galeri (sampul besar, kepemilikan, sudah diproduksi) — dulu milik layar
 *    showcase `DesignGalleryView`; kini klik kartu membuka rincian desain yang SAMA dengan mode Master.
 * Diekstrak dari `RndDesignsView.jsx` / `hr/DesignGalleryView.jsx` supaya layar gabungan tetap < 500 baris.
 */
import { ImageOff } from "lucide-react";
import StatusBadge from "../../../components/StatusBadge";
import DesignImage from "./DesignImage";
import { designFileUrl } from "../rndApi";
import { DESIGN_STATUS_META, PROOFING_STATE_META, fmtScore, nadaPil } from "../rndMeta";
import { OwnershipBadge } from "../../hr/DesignOwnershipPanel";
import { actorLabel } from "../../../utils/actorLabel";
import { ACC_STATUSES } from "./designFilters";

const artworkCover = (d, version) => (d.files || []).find((x) => (x.kind || "artwork") === "artwork" && (x.version || 1) === version)
  || (d.files || []).find((x) => (x.kind || "artwork") === "artwork");

/** Gambar sampul + satu lencana di pojok; tanpa gambar = penjelasan pendek. */
function Sampul({ d, version, children, testId }) {
  const cover = artworkCover(d, version);
  return (
    <span className="relative block aspect-[4/3] bg-kn-neutral-soft">
      {cover ? <DesignImage src={designFileUrl(d.id, cover.id)} alt={d.title} data-testid={testId} className="h-full w-full object-cover" loading="lazy" />
        : <span className="flex h-full w-full flex-col items-center justify-center gap-1 text-fs-12 text-kn-text-2"><ImageOff size={22} />Belum ada gambar</span>}
      {children && <span className="absolute left-2 top-2">{children}</span>}
    </span>
  );
}
const kategoriDari = (d) => [d.category_name || d.category_code, d.design_category_name || d.design_category_code, d.created_by && actorLabel(d.created_by)].filter(Boolean).join(", ") || "—";
const KARTU = "min-w-0 overflow-hidden rounded-lg border border-kn-divider bg-white text-left hover:border-kn-action";

/** Kartu "Semua desain": gambar, kode, judul, status, dan satu baris kemajuan. Rinciannya di halaman desain. */
export function DesignCard({ d, onOpen }) {
  const meta = DESIGN_STATUS_META[d.status || "draft"] || DESIGN_STATUS_META.draft;
  const fin = d.final || {};
  const acc = ACC_STATUSES.includes(d.status);
  const revisi = d.revision_count ?? Math.max(0, (d.version || 1) - 1);
  const proofing = d.proofing?.state && d.proofing.state !== "none" ? (PROOFING_STATE_META[d.proofing.state] || {}).label : "";
  const maju = [
    revisi > 0 && `Revisi ke-${revisi}`,
    acc && !((fin.mockup_files ?? 0) > 0 && (fin.source_files ?? 0) > 0) && "Berkas final belum lengkap",
    d.rounds_total > 0 && `Print paper ${d.paper_rounds_done || 0} dari ${d.rounds_total} ronde`,
    proofing, d.proofing?.master_product?.sku && `Jadi ${d.proofing.master_product.sku}`,
  ].filter(Boolean).join(", ") || (d.artwork_count ? `${d.artwork_count} berkas` : "Belum ada berkas");
  return (
    <button type="button" onClick={onOpen} data-testid={`design-card-${d.id}`} className={KARTU}>
      <Sampul d={d} version={d.version} testId={`design-cover-${d.id}`}>{d.on_hold && <StatusBadge status="hold" tone="warning" label="Ditahan" testId={`design-hold-${d.id}`} title={d.hold?.reason} />}</Sampul>
      <span className="block p-2.5">
        <span className="flex min-w-0 items-center justify-between gap-2 text-fs-12">
          <span className="min-w-0 truncate font-semibold text-kn-action" data-testid={`design-code-${d.id}`}>{d.code || "Tanpa kode"}</span>
          {acc && d.final_score != null && <span className="shrink-0 tabular-nums" data-testid={`design-score-${d.id}`}>Nilai {fmtScore(d.final_score)}</span>}
        </span>
        <span className="mt-0.5 block truncate text-fs-14 font-semibold">{d.title}</span>
        <span className="mt-0.5 block truncate text-fs-12 text-kn-text-2" data-testid={`design-meta-${d.id}`}>{kategoriDari(d)}</span>
        <span className="mt-1.5 block"><StatusBadge status={d.status || "draft"} tone={nadaPil(meta.cls)} label={meta.label} testId={`design-status-${d.id}`} /></span>
        <span className="mt-1.5 block truncate text-fs-12 text-kn-text-2" title={maju} data-testid={`design-maju-${d.id}`}>{maju}</span>
      </span>
    </button>
  );
}

/** Kartu "Galeri": hanya desain ACC; yang penting di sini kepemilikan dan sudah/belum diproduksi. */
export function ShowcaseCard({ g, onOpen }) {
  return (
    <button type="button" onClick={onOpen} data-testid={`gallery-card-${g.id}`} className={KARTU}>
      <Sampul d={g} version={g.approved_version || g.version} />
      <span className="block p-2.5">
        <span className="flex min-w-0 items-center justify-between gap-2 text-fs-12">
          <span className="min-w-0 truncate font-semibold text-kn-action">{g.code}</span>
          {g.final_score != null && <span className="shrink-0 tabular-nums" data-testid={`gallery-card-score-${g.id}`}>Nilai {fmtScore(g.final_score)}</span>}
        </span>
        <span className="mt-0.5 block truncate text-fs-14 font-semibold">{g.title}</span>
        <span className="mt-0.5 block truncate text-fs-12 text-kn-text-2" data-testid={`gallery-card-meta-${g.id}`}>{kategoriDari(g)}</span>
        <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <OwnershipBadge d={g} testId={`gallery-card-ownership-${g.id}`} />
          <span className="text-fs-12 text-kn-text-2" data-testid={`gallery-card-produced-${g.id}`}>{g.produced ? "Sudah diproduksi" : "Belum diproduksi"}</span>
        </span>
      </span>
    </button>
  );
}

export function FilterField({ label, children }) {
  return <div className="min-w-0"><p className="field-label">{label}</p>{children}</div>;
}
