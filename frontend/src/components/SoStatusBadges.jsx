// F4 — Komponen badge & timeline berbasis STAGE+SUB-STATUS (SSOT 2-level).
// Reusable di OrderDetailPanel, OrdersView, OrderDashboard.
import { Check, Package, Truck, PackageCheck, Circle, X } from "lucide-react";
import StatusBadge from "./StatusBadge";
import {
  STAGE_FLOW, STAGE_LABEL_LONG, getStage, getSubStatus, stageMeta, stageIndex, subStatusLabel,
} from "../utils/soStatus";

const STAGE_ICON = {
  Reserved: Check, Approved: Check, Confirmed: Check,
  Picked: Package, Shipped: Truck, Delivered: PackageCheck,
};

// Lencana tahap (induk) — bentuk & warna dari `StatusBadge` + kosakata `sales_order`.
export function StagePill({ order, stage, testId }) {
  const s = stage || getStage(order);
  return <StatusBadge domain="sales_order" status={s} label={stageMeta(s).label} testId={testId} />;
}

/** Alasan yang perlu dikerjakan seseorang (menunggu …) ditulis oranye; keterangan biasa abu. */
const PERLU_PERHATIAN = /menunggu/;
// Alasan "kenapa berhenti di sini" (boleh >1) — TEKS di samping lencana tahap, bukan lencana kedua. "Tahan kredit" tetap
// lencana karena menghentikan pesanan (ikon + teks + warna, CR-T3).
export function SubStatusChips({ order, subs, testIdPrefix = "substatus", className = "" }) {
  const list = subs || getSubStatus(order);
  if (!list || !list.length) return null;
  return (
    <span className={`inline-flex ${className.includes("flex-nowrap") ? "" : "flex-wrap "}items-center gap-x-1.5 ${className}`}>
      {list.map((k) => (k === "tahan_kredit" ? (
        <StatusBadge key={k} tone="danger" icon="shield" label={subStatusLabel(k)} testId={`${testIdPrefix}-${k}`} />
      ) : (
        <span key={k} data-testid={`${testIdPrefix}-${k}`} className={`text-fs-12 ${PERLU_PERHATIAN.test(k) ? "text-kn-warning-text" : "text-kn-text-2"}`}>{subStatusLabel(k)}</span>
      )))}
    </span>
  );
}

// Timeline stage-based (induk linear) + chip sub-status pada stage aktif.
export function StageTimeline({ order }) {
  const curStage = getStage(order);
  const subs = getSubStatus(order);
  const isCancelled = curStage === "Cancelled";
  const curIdx = stageIndex(curStage);
  return (
    <div data-testid="order-stage-timeline" className="rounded-md border border-kn-divider bg-white p-3">
      <p className="mb-2 text-fs-12 font-bold text-kn-text-2">Tahap pesanan</p>
      <div className="space-y-1.5">
        {STAGE_FLOW.map((stage, idx) => {
          const Icon = STAGE_ICON[stage] || Circle;
          const isActive = !isCancelled && idx === curIdx;
          const isPassed = !isCancelled && idx < curIdx;
          return (
            <div key={stage} data-testid={`order-stage-step-${stage}`} className="flex items-center gap-2">
              <div className={`w-5 h-5 rounded-full flex items-center justify-center flex-shrink-0 ${
                isCancelled ? "bg-kn-neutral-soft text-kn-text-2" :
                isActive ? "bg-kn-action text-white font-bold" :
                isPassed ? "bg-kn-success-solid text-white" : "bg-kn-neutral-soft text-kn-text-2"
              }`}>
                {isPassed || isActive ? <Icon size={11} /> : <Circle size={7} />}
              </div>
              <div className="flex-1 min-w-0">
                <p className={`text-fs-13 ${
                  isCancelled ? "text-kn-text-2" :
                  isActive ? "font-bold text-kn-action" :
                  isPassed ? "text-kn-text" : "text-kn-text-2"
                }`}>
                  {STAGE_LABEL_LONG[stage] || stage}
                </p>
                {isActive && subs?.length > 0 && (
                  <div className="mt-0.5">
                    <SubStatusChips subs={subs} testIdPrefix="order-substatus" />
                  </div>
                )}
              </div>
              {isActive && (
                <span className="text-fs-12 font-bold text-kn-action">Sekarang</span>
              )}
            </div>
          );
        })}
        {isCancelled && (
          <div className="flex items-center gap-2 mt-2 pt-2 border-t border-kn-divider">
            <div className="w-5 h-5 rounded-full flex items-center justify-center flex-shrink-0 bg-kn-danger text-white">
              <X size={11} />
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <p className="text-fs-13 font-bold text-kn-danger-text">Pesanan Dibatalkan</p>
              <SubStatusChips subs={subs} testIdPrefix="order-substatus" />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
