import { useState } from "react";
import { toast } from "@/hooks/use-toast";
import { BookOpen } from "lucide-react";
import { SAMPLE_KINDS, sampleLimit } from "../utils/sampleOrder";
import { formatQty } from "../utils/formatters";
import CatalogueCreateModal from "../features/samples/CatalogueCreateModal";
import { canCurrent } from "../config/roles";

/** L06 LN-060 — tiga jenis Pesanan Sample di POS: Standar · Hanger (per baris) · Catalogue (per artikel, pesanan sendiri). */
export default function SampleKindChooser({ product, kind, onKind, templateId = "", customerId = "", entityId = "", testIdPrefix = "quickview" }) {
  const [catOpen, setCatOpen] = useState(false);
  const unit = sampleLimit(product, kind).unit;
  const catOk = (product?.base_unit || "yard") === "yard";
  const canCreate = canCurrent("sample_order", "create");
  return (
    <div className="mt-2" data-testid={`${testIdPrefix}-sample-kinds`}>
      <p className="mb-1 text-fs-12 font-semibold text-kn-warning-text">Jenis sample</p>
      <div className="grid grid-cols-3 gap-1.5">
        {Object.entries(SAMPLE_KINDS).map(([k, v]) => (
          <button key={k} type="button" data-testid={`${testIdPrefix}-sample-kind-${k}`} onClick={() => onKind(k)}
            className={`rounded-md border px-1.5 py-1.5 text-center text-fs-12 font-semibold leading-tight ${kind === k ? "border-kn-warning-text bg-kn-warning-text text-white" : "border-kn-divider bg-white text-kn-warning-text"}`}>
            {v.label}<span className="block text-fs-12 font-medium opacity-80">maks {formatQty(sampleLimit(product, k).max_qty)} {unit}</span>
          </button>
        ))}
        <button type="button" data-testid={`${testIdPrefix}-sample-kind-catalogue`} onClick={() => setCatOpen(true)} disabled={!catOk || !canCreate}
          title={!canCreate ? "Tidak punya izin membuat Pesanan Sample" : catOk ? "Buat Pesanan Sample Catalogue untuk artikel ini" : "Catalogue hanya untuk kain woven (yard)"}
          className="rounded-md border border-kn-divider bg-white px-1.5 py-1.5 text-center text-fs-12 font-semibold leading-tight text-kn-warning-text disabled:opacity-40">
          <span className="inline-flex items-center gap-1"><BookOpen size={11} /> Catalogue</span>
          <span className="block text-fs-12 font-medium opacity-80">1 yd/warna + 2 yd soft</span>
        </button>
      </div>
      <CatalogueCreateModal open={catOpen} onClose={() => setCatOpen(false)} entityId={entityId}
        initialTemplateId={templateId} initialCustomerId={customerId}
        onCreated={(so) => toast({ title: `${so?.number || "Pesanan sample"} (catalogue) dibuat`, description: "Lihat menu Pesanan Sample." })} />
    </div>
  );
}
