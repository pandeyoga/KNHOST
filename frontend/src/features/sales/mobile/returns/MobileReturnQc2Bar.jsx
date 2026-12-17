import { useState } from "react";
import MobileReturnPickup from "./MobileReturnPickup";
import { GOODS_STAGE_LABEL } from "./qc2Text";

const AMBIL = ["at_customer"];
const KEMBALIKAN = ["with_holder", "at_warehouse"];

/** Detail retur qc2 di HP: pil tahap barang + tombol "Ambil barang" / "Kembalikan ke pelanggan" (server yang memutus sah). */
export default function MobileReturnQc2Bar({ ret, onChanged }) {
  const [mode, setMode] = useState(null);
  const stage = ret.goods_stage || "";
  if (mode) return <MobileReturnPickup ret={ret} mode={mode} onBack={() => setMode(null)} onDone={() => { setMode(null); onChanged?.(); }} />;
  return (
    <div className="m-card space-y-2 p-3" data-testid="m-rqc-bar">
      {stage && <span className="status-pill pill-muted" data-testid="m-rqc-stage">{GOODS_STAGE_LABEL[stage] || stage}</span>}
      {AMBIL.includes(stage) && ret.status !== "draft" && <button type="button" className="primary-button w-full py-2.5" onClick={() => setMode("pickup")} data-testid="m-rqc-pickup">Ambil barang</button>}
      {KEMBALIKAN.includes(stage) && <button type="button" className="secondary-button w-full py-2.5" onClick={() => setMode("return")} data-testid="m-rqc-return">Kembalikan ke pelanggan</button>}
    </div>
  );
}
