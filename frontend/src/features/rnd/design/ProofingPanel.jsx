/** ProofingPanel — rincian proofing R&D untuk satu desain: status tiap permintaan sample, hasil, dan master produk yang lahir. */
import { CheckCircle2, Clock, FlaskConical, PackageCheck, Trophy } from "lucide-react";
import { PROOFING_STATE_META } from "../rndMeta";
import { openRnd } from "../rndDeepLink";

const openRndSample = (id) => openRnd({ view: "rnd-samples", sampleId: id });

const fmtD = (iso) => (iso ? new Date(iso).toLocaleDateString("id-ID", { dateStyle: "medium" }) : "—");

export default function ProofingPanel({ design }) {
  const p = design.proofing || { state: "none", samples: [], specs: [] };
  const m = PROOFING_STATE_META[p.state] || PROOFING_STATE_META.none;
  return (
    <div className="space-y-3" data-testid="design-proofing-panel">
      <div className="rounded-lg border px-3 py-2" style={{ background: m.bg, borderColor: m.fg + "55" }} data-testid="design-proofing-state">
        <p className="flex items-center gap-1.5 text-fs-13 font-bold" style={{ color: m.fg }}>
          {p.state === "master" ? <PackageCheck size={14} /> : <FlaskConical size={14} />} {m.label}
        </p>
        <p className="text-fs-12 text-kn-neutral" data-testid="design-proofing-detail">{p.detail}</p>
        {design.on_hold && (
          <p className="mt-1 text-fs-12 font-semibold text-kn-warning-text" data-testid="design-proofing-hold-note">
            Desain sedang DITAHAN — permintaan proofing baru ditolak sampai penahanan dilepas.
          </p>
        )}
      </div>

      {p.master_product && (
        <div className="rounded-lg border border-kn-action bg-kn-action-soft p-3" data-testid="design-master-product">
          <p className="text-fs-12 font-bold text-kn-action">Master produk</p>
          <p className="text-fs-13 font-bold text-kn-text">
            <span className="font-mono">{p.master_product.sku}</span>{p.master_product.name ? ` — ${p.master_product.name}` : ""}
          </p>
          <p className="text-fs-12 text-kn-neutral">
            {p.master_product.spec_number ? <>dari spesifikasi <b>{p.master_product.spec_number}</b> · </> : null}
            lifecycle <b>{p.master_product.lifecycle === "produksi" ? "Produksi (boleh dijual)" : p.master_product.lifecycle === "disetujui" ? "Disetujui (belum rilis)" : p.master_product.lifecycle || "—"}</b>
            {p.master_product.since ? <> · sejak {fmtD(p.master_product.since)}</> : null}
          </p>
        </div>
      )}

      <div>
        <p className="mb-1 text-fs-12 font-bold text-kn-text-2">Permintaan proofing R&D · {(p.samples || []).length}</p>
        {(p.samples || []).length === 0 ? (
          <p className="text-fs-12 text-kn-text-2" data-testid="design-proofing-empty">Belum ada permintaan proofing yang merujuk desain ini.</p>
        ) : (
          <div className="space-y-1.5">
            {p.samples.map((s) => (
              <button key={s.id} type="button" onClick={() => openRndSample?.(s.id)} data-testid={`design-proofing-sample-${s.id}`}
                className="flex w-full flex-wrap items-center justify-between gap-2 rounded-lg border border-kn-divider bg-white px-3 py-2 text-left hover:border-kn-action">
                <span className="min-w-0">
                  <span className="font-mono text-fs-12 font-bold">{s.number}</span>
                  <span className="ml-1 truncate text-fs-12 text-kn-neutral">{s.title}</span>
                  <p className="text-fs-12 text-kn-text-2">{s.rounds} ronde · {s.acc_rounds} ACC{s.winner ? ` · pemenang ${s.winner}` : ""}</p>
                </span>
                <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-fs-12 font-semibold ${s.finished ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-special-soft text-kn-special-text"}`}
                  data-testid={`design-proofing-sample-status-${s.id}`}>
                  {s.finished ? <CheckCircle2 size={11} /> : <Clock size={11} />}
                  {/* G5-42: istilah Indonesia (dulu "Finished/On progress"). */}
                  {s.finished ? `Selesai · ${s.status_label}${s.finished_at ? ` · jadi ${fmtD(s.finished_at)}` : ""}` : `Berjalan · ${s.status_label}`}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>

      {(p.specs || []).length > 0 && (
        <div>
          <p className="mb-1 text-fs-12 font-bold text-kn-text-2">Spesifikasi terkait · {p.specs.length}</p>
          <div className="space-y-1">
            {p.specs.map((sp) => (
              <div key={sp.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-kn-divider px-3 py-1.5 text-fs-12" data-testid={`design-proofing-spec-${sp.id}`}>
                <span><b className="font-mono">{sp.number}</b> · {sp.title}</span>
                <span className="text-kn-text-2">
                  {sp.product_sku ? <><Trophy size={10} className="mr-1 inline" />produk <b>{sp.product_sku}</b></> : `status ${sp.status}`}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
