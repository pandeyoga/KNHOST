import { useState } from "react";
import { toast } from "@/hooks/use-toast";
import Button from "./Button";
import FilterChips from "./FilterChips";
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
    <div className="mt-3" data-testid={`${testIdPrefix}-sample-kinds`}>
      <p className="field-label">Jenis sample</p>
      <div className="flex flex-wrap items-center gap-2">
        <FilterChips className="chips-isian" ariaLabel="Jenis sample" value={kind} onChange={onKind}
          options={Object.entries(SAMPLE_KINDS).map(([k, v]) => ({ key: k, testId: `${testIdPrefix}-sample-kind-${k}`, label: `${v.label}, paling banyak ${formatQty(sampleLimit(product, k).max_qty)} ${unit}` }))} />
        <Button testId={`${testIdPrefix}-sample-kind-catalogue`} onClick={() => setCatOpen(true)} disabled={!catOk || !canCreate}
          title={!canCreate ? "Tidak punya izin membuat pesanan sample" : catOk ? "1 yard per warna dan 2 yard untuk soft copy" : "Katalog hanya untuk kain woven (yard)"}>Buat katalog</Button>
      </div>
      <CatalogueCreateModal open={catOpen} onClose={() => setCatOpen(false)} entityId={entityId}
        initialTemplateId={templateId} initialCustomerId={customerId}
        onCreated={(so) => toast({ title: `${so?.number || "Pesanan sample"} (katalog) dibuat`, description: "Buka menu Pesanan Sample untuk melihatnya." })} />
    </div>
  );
}
