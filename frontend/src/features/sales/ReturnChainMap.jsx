/**
 * ReturnChainMap — diagram visual rantai retur (pelanggan → retur pelanggan → retur
 * antar-PT → retur ke supplier / disimpan). Dipakai di dalam ReturnChainPanel.
 * Read-only: hanya menggambar `steps` & `rolls` dari GET /api/returns/chain/{id}.
 */
import { ArrowDown, ArrowRight, Boxes, Building2, EyeOff, Factory, Truck, User, Warehouse } from "lucide-react";
import { docStatusLabel } from "../../utils/docStatus";      // 23 Okt — tanpa kode status mentah
import { formatDate, formatQty } from "../../utils/formatters";

const IKON = { sales_return: Building2, interco_return: Truck, purchase_return: Factory, kept: Warehouse };

function Terminal({ icon: Icon, label, sub, testId }) {
  return (
    <div data-testid={testId} className="flex flex-col items-center text-center shrink-0 w-[92px]">
      <span className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-kn-divider bg-white text-kn-text-2"><Icon size={16} /></span>
      <span className="mt-1 text-fs-12 font-semibold text-kn-text-2">{label}</span>
      {sub && <span className="text-fs-12 leading-tight text-kn-neutral line-clamp-2">{sub}</span>}
    </div>
  );
}

function Connector({ label }) {
  return (
    <div className="flex items-center justify-center shrink-0 sm:w-[84px] sm:flex-col sm:pt-4" data-testid="return-chain-map-connector">
      <span className="hidden sm:flex items-center w-full"><i className="h-px flex-1 bg-kn-text-2" /><ArrowRight size={12} className="text-kn-text-2 -ml-1" /></span>
      <ArrowDown size={12} className="sm:hidden text-kn-text-2" />
      {label && <span className="mt-0.5 max-w-[80px] break-all text-center text-fs-12 leading-tight text-kn-text-2" title={label}>{label}</span>}
    </div>
  );
}

function StageNode({ step, current }) {
  const Icon = IKON[step.stage] || Warehouse;
  return (
    <div data-testid={`return-chain-map-node-${step.stage}`}
         className={`relative w-[176px] shrink-0 rounded-lg border bg-white ${step.redacted ? "border-dashed" : ""} ${current ? "border-kn-action" : "border-kn-divider"}`}>
      {/* UAT 24 Okt (audit UI tahap 2) — G2-27: lencana "dokumen ini" di DALAM kepala kartu (dulu `absolute -top-2`
          menumpuk di atas ikon & label tahap). */}
      <div className={`flex items-center gap-1.5 rounded-t-lg px-2 py-1 text-fs-12 font-semibold ${current ? "bg-kn-action-soft text-kn-action" : "bg-kn-neutral-soft text-kn-neutral"}`}>
        <Icon size={11} className="shrink-0" /> <span className="min-w-0 truncate">{step.stage_label}</span>
        {current && <span data-testid="return-chain-map-current" className="ml-auto shrink-0 font-normal">dokumen ini</span>}
        {step.redacted && <EyeOff size={10} className={`${current ? "" : "ml-auto"} shrink-0`} aria-label="Milik PT lain, ringkasan" />}
      </div>
      <div className="px-2 py-1.5 text-fs-12 leading-snug">
        {step.number ? <b className="block">{step.number}</b> : <b className="block text-kn-text-2">—</b>}
        {step.entity_name && <span className="block truncate text-kn-neutral">{step.entity_name}</span>}
        {step.stage === "interco_return" && step.party && <span className="block truncate text-kn-neutral">ke {step.party}</span>}
        <span className="mt-0.5 flex items-center justify-between gap-1 text-fs-12 text-kn-text-2">
          <span className="truncate">{docStatusLabel(step.status)}</span>
          <span className="shrink-0">{step.date ? formatDate(step.date) : ""}</span>
        </span>
      </div>
    </div>
  );
}

export default function ReturnChainMap({ steps = [], rolls = [], currentId }) {
  if (!steps.length) return null;
  const first = steps[0];
  const last = steps[steps.length - 1];
  const supplierStep = steps.find((s) => s.stage === "purchase_return");
  const totalQty = rolls.reduce((a, r) => a + Number(r.qty || 0), 0);
  const unit = rolls[0]?.unit || "";
  const holder = last.stage === "kept" ? last.entity_name : rolls[0]?.owner_entity_name;
  const connectorLabel = (s) => s.warehouse_transfer_code || (s.stage === "purchase_return" && s.po_number) || "";
  return (
    <div data-testid="return-chain-map" className="overflow-x-auto pb-1">
      <div className="flex flex-col items-center gap-1 sm:flex-row sm:items-start sm:gap-0 sm:min-w-max">
        {first.stage === "sales_return" && (<>
          <Terminal icon={User} label="Pelanggan" sub={first.party} testId="return-chain-map-customer" />
          <Connector label={first.order_number} />
        </>)}
        {steps.map((s, i) => (
          <div key={`${s.stage}-${s.doc_id || i}`} className="flex flex-col items-center sm:flex-row sm:items-start">
            {i > 0 && <Connector label={connectorLabel(s)} />}
            <StageNode step={s} current={!!currentId && (s.doc_id === currentId || s.counterpart_doc_id === currentId)} />
          </div>
        ))}
        {supplierStep && last.stage !== "kept" && (<>
          <Connector />
          <Terminal icon={Factory} label="Supplier" sub={supplierStep.party} testId="return-chain-map-supplier" />
        </>)}
        {rolls.length > 0 && (<>
          <Connector label={`${formatQty(totalQty)} ${unit}`} />
          <Terminal icon={Boxes} label="Barang kini" sub={holder ? `di ${holder}` : `${rolls.length} roll`} testId="return-chain-map-goods" />
        </>)}
      </div>
    </div>
  );
}
