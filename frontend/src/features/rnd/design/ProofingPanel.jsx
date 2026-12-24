/** ProofingPanel — proofing satu desain: permintaan sample yang memakainya, spesifikasinya, dan barang yang lahir. */
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { formatDate } from "../../../utils/formatters";
import { Bagian } from "../../purchasing/daftarBagian";
import { openRnd } from "../rndDeepLink";
import { lifecycleMeta, PROOFING_STATE_META, SPEC_STATUS_META } from "../rndMeta";

const NADA = { none: "neutral", in_progress: "info", finished: "success", master: "success" };

export default function ProofingPanel({ design }) {
  const p = design.proofing || { state: "none", samples: [], specs: [] };
  const m = PROOFING_STATE_META[p.state] || PROOFING_STATE_META.none;
  const mp = p.master_product;
  return (
    <div className="grid gap-5" data-testid="design-proofing-panel">
      <p className="flex flex-wrap items-center gap-2 text-fs-14" data-testid="design-proofing-state"><StatusBadge tone={NADA[p.state] || "neutral"} label={m.label} /><span className="text-kn-text-2" data-testid="design-proofing-detail">{p.detail}</span></p>
      {design.on_hold && <p className="notice-bar warning" data-testid="design-proofing-hold-note"><span>Desain sedang ditahan. Permintaan proofing baru ditolak sampai dilepas.</span></p>}
      {mp && (
        <Bagian judul="Barang yang lahir" testId="design-master-product">
          <p className="text-fs-14"><b>{mp.sku}</b>{mp.name ? `, ${mp.name}` : ""}</p>
          <p className="text-fs-14 text-kn-text-2">{[lifecycleMeta(mp.lifecycle).label, mp.spec_number && `dari spesifikasi ${mp.spec_number}`, mp.since && `sejak ${formatDate(mp.since)}`].filter(Boolean).join(", ")}</p>
        </Bagian>
      )}
      <Bagian judul="Permintaan proofing">
        {(p.samples || []).length === 0 ? <p className="text-fs-14 text-kn-text-2" data-testid="design-proofing-empty">Belum ada permintaan proofing untuk desain ini.</p> : (
          <ResponsiveTable testId="design-proofing" what="permintaan" rows={p.samples} rowKey="id" rowTestId={(s) => `design-proofing-sample-${s.id}`} onRowClick={(s) => openRnd({ view: "rnd-samples", sampleId: s.id })} columns={[
            { key: "number", header: "Nomor", mobile: "title", render: (s) => <b>{s.number}</b> },
            { key: "title", header: "Judul", mobile: "subtitle", lebar: 220 },
            { key: "rounds", header: "Ronde", align: "right", render: (s) => `${s.rounds}${s.acc_rounds ? `, ${s.acc_rounds} ACC` : ""}` },
            { key: "winner", header: "Pemenang", render: (s) => s.winner },
            { key: "finished_at", header: "Jadi", render: (s) => (s.finished_at ? formatDate(s.finished_at) : "—") },
            { key: "status", header: "Status", mobile: "badge", render: (s) => <span data-testid={`design-proofing-sample-status-${s.id}`}><StatusBadge tone={s.finished ? "success" : "info"} label={s.finished ? "Selesai" : s.status_label || "Berjalan"} /></span> },
          ]} />
        )}
      </Bagian>
      {(p.specs || []).length > 0 && (
        <Bagian judul="Spesifikasi terkait">
          <ResponsiveTable testId="design-proofing-specs" what="spesifikasi" rows={p.specs} rowKey="id" rowTestId={(sp) => `design-proofing-spec-${sp.id}`} columns={[
            { key: "number", header: "Nomor", mobile: "title", render: (sp) => <b>{sp.number}</b> },
            { key: "title", header: "Judul", mobile: "subtitle", lebar: 260 },
            { key: "product_sku", header: "Barang", render: (sp) => sp.product_sku },
            { key: "status", header: "Status", mobile: "badge", render: (sp) => (SPEC_STATUS_META[sp.status] || {}).label || sp.status },
          ]} />
        </Bagian>
      )}
    </div>
  );
}
