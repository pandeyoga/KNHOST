/** Perubahan — "naik 12,5%" / "turun 3%" dengan panah; arah tidak hanya dibedakan warna. */
import { ArrowDown, ArrowUp } from "lucide-react";
import { formatPct } from "../../../utils/formatters";

export default function Perubahan({ pct, kini, dulu, ringkas = false }) {
  if (pct === null || pct === undefined) {
    if (ringkas) return "–";
    return <span className="text-kn-text-2">{Number(dulu) || !Number(kini) ? "tidak berubah" : "sebelumnya kosong"}</span>;
  }
  if (Number(pct) === 0) return <span className="text-kn-text-2">{ringkas ? "0%" : "tidak berubah"}</span>;
  const naik = pct > 0;
  const Panah = naik ? ArrowUp : ArrowDown;
  return (
    <span className={`inline-flex items-baseline gap-0.5 whitespace-nowrap ${naik ? "text-kn-success-text" : "text-kn-danger-text"}`}>
      <Panah size={12} className="shrink-0 self-center" aria-hidden="true" />
      <span className={ringkas ? "sr-only" : ""}>{naik ? "naik" : "turun"} </span>{formatPct(Math.abs(pct), 1, { trim: true })}
    </span>
  );
}
