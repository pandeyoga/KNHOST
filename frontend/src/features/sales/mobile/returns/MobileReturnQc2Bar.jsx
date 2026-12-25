import { useState } from "react";
import MobileReturnPickup from "./MobileReturnPickup";
import { GOODS_STAGE_LABEL } from "./qc2Text";
import StatusBadge from "../../../../components/StatusBadge";

const AMBIL = ["at_customer"];

/** Detail retur qc2 di HP: pil tahap barang + tombol "Ambil barang" / "Kembalikan ke pelanggan" (server yang memutus sah; kembalikan hanya bila ada roll tertahan yang harus pulang: `goods_return_pending`). */
export default function MobileReturnQc2Bar({ ret, onChanged }) {
  const [mode, setMode] = useState(null);
  const stage = ret.goods_stage || "";
  if (mode) return <MobileReturnPickup ret={ret} mode={mode} onBack={() => setMode(null)} onDone={() => { setMode(null); onChanged?.(); }} />;
  return (
    <div className="m-card space-y-2 p-3" data-testid="m-rqc-bar">
      {stage && <StatusBadge tone="neutral" icon="truck" label={GOODS_STAGE_LABEL[stage] || stage} testId="m-rqc-stage" />}
      {AMBIL.includes(stage) && !["draft", "rejected", "cancelled"].includes(ret.status) && <button type="button" className="primary-button w-full py-2.5" onClick={() => setMode("pickup")} data-testid="m-rqc-pickup">Ambil barang</button>}
      {Number(ret.goods_return_pending || 0) > 0 && <button type="button" className="secondary-button w-full py-2.5" onClick={() => setMode("return")} data-testid="m-rqc-return">Kembalikan ke pelanggan</button>}
    </div>
  );
}
