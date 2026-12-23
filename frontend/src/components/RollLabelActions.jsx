import { Printer } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { printRollLabelsBulk } from "../utils/rollLabels";
import KirimLabelQrButton from "../features/rfid/KirimLabelQr";   // G1-B — pilih printer tujuan dulu

/** Dua jalur cetak label QR roll: popup browser ATAU antrean printer gudang (job kind=qr_label). */
export default function RollLabelActions({ rolls, ctx = {}, source = "", testPrefix = "roll-labels", compact = false }) {
  const n = (rolls || []).length;
  if (!n) return null;
  const kata = rolls.every((r) => r.bentuk === "karung") ? "karung" : "roll";   // BSK-T9 — label karung BS kiloan
  const popup = async () => {
    await printRollLabelsBulk(rolls.map((r) => ({ ...r, product_name: r.product_name || ctx.product_name })), ctx);
    await Promise.allSettled(rolls.filter((r) => r.id).map((r) => axios.post(`${API}/rfid/rolls/${r.id}/label-prints`, { channel: "browser" })));
  };
  const cls = compact ? "btn-secondary !px-2 !py-1 !text-[10.5px]" : "secondary-button text-[11px]";
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5" data-testid={`${testPrefix}-actions`}>
      <button type="button" className={cls} onClick={popup} data-testid={`${testPrefix}-popup`} title="Cetak dari browser (popup)">
        <span className="flex items-center gap-1"><Printer size={11} /> Cetak label {n} {kata}</span>
      </button>
      <KirimLabelQrButton rolls={rolls} source={source} className={cls} testId={`${testPrefix}-queue`} infoTestId={`${testPrefix}-info`} />
    </div>
  );
}
