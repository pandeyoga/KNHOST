/** BarisMenu — satu baris menu di Lainnya: nama, jumlah pekerjaan di kanan, seluruh barisnya bisa ditekan. */
import { ChevronRight } from "lucide-react";
import { formatQty } from "../../../utils/formatters";

export default function BarisMenu({ label, jumlah = 0, onClick, testId }) {
  return (
    <button type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={onClick} data-testid={testId}>
      <span className="min-w-0 flex-1 kn-hp-info">{label}</span>
      {jumlah > 0 && <b className="tabular-nums kn-hp-info" data-testid={`${testId}-jumlah`}>{formatQty(jumlah)}</b>}
      <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
    </button>
  );
}
