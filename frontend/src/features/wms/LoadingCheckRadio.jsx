/**
 * LoadingCheckRadio (DS-T21, spec §14) — bukti radio pada hasil cek muat: jangkauan terakhir ("Normal · 10 dBm"),
 * bacaan yang DIKELUARKAN operator (roll, alasan, siapa, kapan) dan jumlah "roll di sekitar" (tidak memblokir).
 * Sumber: sesi terbuka atau hasil terakhir (`scan_ranges`, `excluded_reads`, `nearby_reads`); aplikasi lama = kosong.
 */
import { formatDateTime } from "../../utils/formatters";
import { PRESET_LABEL, EXCLUDE_REASON } from "../rfid/handheldRadioProfile";

export default function LoadingCheckRadio({ data }) {
  const ranges = data?.scan_ranges || [];
  const excluded = data?.excluded_reads || [];
  const nearby = data?.nearby_reads || [];
  if (!ranges.length && !excluded.length && !nearby.length) return null;
  const last = ranges[ranges.length - 1];
  return (
    <div data-testid="lc-radio" className="space-y-1 rounded border border-kn-divider bg-white px-2 py-1.5 text-fs-12">
      {last && (
        <p data-testid="lc-radio-range" className="text-kn-neutral">
          Jangkauan terakhir: <b>{PRESET_LABEL[last.preset] || last.preset} · {last.power_dbm} dBm</b>
          {last.by ? ` · ${last.by}` : ""}{last.at ? ` · ${formatDateTime(last.at)}` : ""}
        </p>
      )}
      {nearby.length > 0 && (
        <p data-testid="lc-radio-nearby" className="text-kn-text-2">
          {nearby.length} roll di sekitar terbaca lemah — tidak dihitung asing, tidak memblokir.
        </p>
      )}
      {excluded.length > 0 && (
        <div data-testid="lc-radio-excluded">
          <p className="font-semibold text-kn-warning-text">Dikeluarkan operator ({excluded.length})</p>
          <ul className="divide-y divide-kn-divider">
            {excluded.map((x, i) => (
              <li key={`${x.epc}-${i}`} data-testid={`lc-radio-excluded-${i}`} className="flex flex-wrap items-center gap-x-1.5 py-0.5">
                <span className="font-mono font-semibold">{x.roll_no || x.epc}</span>
                <span>· {EXCLUDE_REASON[x.reason] || x.reason}{x.note ? ` (${x.note})` : ""}</span>
                <span className="text-kn-text-2">· {x.by || "—"}</span>
                <span className="ml-auto text-kn-text-2">{x.at ? formatDateTime(x.at) : ""}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
