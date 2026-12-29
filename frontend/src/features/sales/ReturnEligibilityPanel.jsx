/**
 * ReturnEligibilityPanel — KELAYAKAN RETUR TAMPAK (2026-06).
 * Sebelum menyetujui, pemutus perlu tahu: masih di dalam jendela retur atau tidak,
 * sisa harinya, jenis retur yang diizinkan kebijakan, dan biaya restocking.
 * Sumber: `GET /sales-return-policies/eligibility` — mesin yang SAMA dengan yang
 * menjaga pembuatan retur (R0), jadi angkanya tidak mungkin berselisih.
 * Batas QTY per produk tetap dijaga server saat retur dibuat (assert_return_within_limits).
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { AlertTriangle, CalendarClock, CheckCircle2, ShieldAlert } from "lucide-react";
import { fmtDate } from "./ReturnShared";
import { kalimatDasar } from "./retur/batasRetur";
import { formatDecimal } from "../../utils/formatters";

const ACTIVE = ["draft", "pending_approval", "approved", "inspecting", "inspected"];

export default function ReturnEligibilityPanel({ ret }) {
  const [el, setEl] = useState(null);
  useEffect(() => {
    let on = true;
    if (!ret?.order_id || !ACTIVE.includes(ret?.status)) { setEl(null); return undefined; }
    axios.get(`${API}/sales-return-policies/eligibility`,
      { params: { order_id: ret.order_id, return_id: ret.id, return_type: ret.return_type || "" } })
      .then((r) => { if (on) setEl(r.data); })
      .catch(() => { if (on) setEl(null); });
    return () => { on = false; };
  }, [ret?.order_id, ret?.id, ret?.return_type, ret?.status]);

  if (!el || !ACTIVE.includes(ret?.status)) return null;

  const late = el.deadline && !el.within_window;
  const pending = el.decision === "pending_decision";
  const tone = pending
    ? { cls: "border-kn-action bg-kn-action-soft text-kn-action", Icon: CalendarClock, label: "Dalam batas, sebagian aturan menunggu keputusan owner" }
    : el.eligible && !late
    ? { cls: "border-kn-success-text bg-kn-success-soft text-kn-success-text", Icon: CheckCircle2, label: "Dalam jendela retur" }
    : el.blocked
      ? { cls: "border-kn-danger-text bg-kn-danger-soft text-kn-danger-text", Icon: ShieldAlert, label: "Di luar jendela, kebijakan MEMBLOKIR" }
      : { cls: "border-kn-warning-text bg-kn-warning-soft text-kn-warning-text", Icon: AlertTriangle, label: "Perlu perhatian kebijakan" };
  const { Icon } = tone;

  return (
    <div className={`mb-3 rounded-lg border px-3 py-2 ${tone.cls}`} data-testid="return-eligibility-panel">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-fs-12 font-semibold">
        <span className="inline-flex items-center gap-1.5"><Icon size={13} /> {tone.label}</span>
        {el.deadline && (
          <span className="inline-flex items-center gap-1 font-normal" data-testid="return-eligibility-deadline">
            <CalendarClock size={12} /> Batas {el.window_days} hari sejak {kalimatDasar(el.reference_source) || "tanggal pesanan"}, sampai <b>{fmtDate(el.deadline)}</b>
            {el.days_remaining != null && (
              <b className="tabular-nums">
                {el.days_remaining >= 0 ? ` (sisa ${el.days_remaining} hari)` : ` (lewat ${Math.abs(el.days_remaining)} hari)`}
              </b>
            )}
          </span>
        )}
        {el.restocking_fee_pct > 0 && (
          <span className="font-normal">Biaya restocking <b>{formatDecimal(el.restocking_fee_pct)}%</b></span>
        )}
        {(el.allowed_return_types || []).length > 0 && (
          <span className="font-normal">Tipe diizinkan: <b>{el.allowed_return_types.join(", ")}</b></span>
        )}
      </div>
      {(el.pending_decisions || []).map((p) => (
        <p key={p.code} className="mt-1 text-fs-12 font-normal" data-testid={`return-eligibility-pending-${p.code}`}>• <b>{p.code}</b>: {p.message}</p>
      ))}
      {(el.supplier_linked?.receivings || []).length > 0 && (
        <p className="mt-1 text-fs-12 font-normal" data-testid="return-eligibility-supplier">
          Klaim ke supplier (terpisah, tidak memengaruhi customer):{" "}
          {el.supplier_linked.receivings.map((g) => `${g.po_number || "PO"} terima ${fmtDate(g.receipt_date)} → batas ${fmtDate(g.deadline)}${g.within_window ? "" : " (lewat)"}`).join(" · ")}
        </p>
      )}
      {el.assumptions?.is_assumption && (
        <p className="mt-1 text-fs-12 font-normal opacity-80">Asumsi sementara: customer {el.assumptions.customer_window_days} hari, supplier {el.assumptions.supplier_window_days} hari (dapat diubah di Kebijakan Retur).</p>
      )}
      {(el.warnings || []).map((w, i) => (
        <p key={i} className="mt-1 text-fs-12 font-normal" data-testid={`return-eligibility-warning-${i}`}>• {w}</p>
      ))}
    </div>
  );
}
