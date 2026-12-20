/**
 * RollJourneyPopup — JEJAK BARANG / INFO ROLL (ADAPTASI P3, spec 2026-12-20 §6.4): satu sumber dengan layar Info roll
 * C5 (`backend/services/roll_timeline_service.roll_info`).
 *
 * GET /inventory/rolls/{id}/journey-timeline → `{ roll, documents, events, can_correct, can_reprint }`:
 *  · kartu roll — nomor, kain, qty besar, status, grade, lot, gudang/rak, pemilik, tag, tanda label perlu cetak ulang;
 *  · tab **Riwayat** — linimasa `events` (mutasi berlabel katalog + nomor dokumen, status, QC, cetak, pindai, cek muat);
 *  · tab **Dokumen** — dokumen terkait tanpa duplikat (SO, surat jalan, TRF, antar-PT, retur, BMM/BKM, induk/anak …);
 *  · tempat tombol **Ubah data** & **Cetak ulang label** (diisi P4 / Task 6).
 *
 * Fase 4 · R3 (L-03) — DetailModal (framed; kepala & × sendiri, Esc berlapis, layar penuh di HP).
 * Testid `roll-journey-popup`, `roll-journey-close`, `roll-journey-head`, `roll-journey-events` tetap.
 */
import { useCallback, useEffect, useState } from "react";
import { X, Route } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import DetailModal from "../../components/DetailModal";
import PageTabs from "../../components/PageTabs";
import StatusBadge from "../../components/StatusBadge";
import EmptyState from "../../components/EmptyState";
import { formatDateTime } from "../../utils/formatters";   // FIX-8 (G-OUT-01) — waktu WIB
import { formatQty } from "./inventory/inventoryConstants";

/** Warna titik linimasa per jenis kejadian (token `kn-*`). */
const KIND_DOT = {
  acquired: "bg-kn-action", movement: "bg-kn-neutral", correction: "bg-kn-warning-text", status: "bg-kn-action",
  cut: "bg-kn-warning-text",
  tag: "bg-kn-special-text", print: "bg-kn-special-text", verify: "bg-kn-special-text", putaway: "bg-kn-success-solid",
  gate: "bg-kn-danger", scan: "bg-kn-action", loading: "bg-kn-special-text", qc: "bg-kn-success-solid",
  hold: "bg-kn-warning-text",
};
/** Ranah kosakata status (`utils/statusVocab`) per jenis dokumen; tanpa ranah → peta status dokumen umum. */
const DOC_DOMAIN = {
  transfer: "transfer", putaway_order: "putaway", registration: "registration", cycle_count: "cycle_count",
  print_job: "print_job", delivery_note: "delivery", parent_roll: "roll", child_roll: "roll",
};

/** Qty bertanda: +/− untuk masuk/keluar, tanpa tanda untuk 0 (bukan "−0"). */
const signed = (q, unit) => `${q > 0 ? "+" : q < 0 ? "−" : ""}${formatQty(Math.abs(q))} ${unit || ""}`.trim();
const route = (e) => (e.from && e.to ? `${e.from} → ${e.to}` : e.from || e.to || "");

function RollCard({ roll }) {
  return (
    <div className="mb-3 rounded-lg bg-kn-neutral-soft p-3" data-testid="roll-journey-head">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-fs-16 font-bold" data-testid="roll-journey-roll-no">{roll.roll_no}</p>
          <p className="text-fs-13 text-kn-text-2">{roll.product_name || "Kain tanpa nama"}{roll.sku ? ` · ${roll.sku}` : ""}</p>
        </div>
        <div className="text-right">
          <p className="text-fs-20 font-bold tabular-nums" data-testid="roll-journey-qty">{formatQty(roll.length_remaining)}</p>
          <p className="text-fs-12 text-kn-text-2">{roll.unit}</p>
        </div>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <StatusBadge status={roll.status} domain="roll" label={roll.status_label} testId="roll-journey-status" />
        {roll.label_outdated && (
          <StatusBadge tone="warning" icon="alert" label="Label perlu dicetak ulang" testId="roll-journey-label-outdated" />
        )}
        {roll.hold?.held && (
          <StatusBadge tone="warning" icon="pause" testId="roll-journey-hold"
            label={`Ditahan${roll.hold.reason ? `: ${roll.hold.reason}` : ""}${roll.hold.by ? ` (${roll.hold.by})` : ""}`} />
        )}
        {roll.routing === "cross_dock" && <StatusBadge tone="info" label="Cross-dock" />}
      </div>
      <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-0.5 text-fs-12">
        <dt className="text-kn-text-2">Grade</dt><dd>{roll.grade || "—"}</dd>
        <dt className="text-kn-text-2">Lot</dt><dd data-testid="roll-journey-lot">{roll.lot || "—"}{roll.dye_lot && roll.dye_lot !== roll.lot ? ` · ${roll.dye_lot}` : ""}</dd>
        <dt className="text-kn-text-2">Gudang</dt><dd>{roll.warehouse_name || "—"}{roll.bin_code ? ` · rak ${roll.bin_code}` : ""}</dd>
        <dt className="text-kn-text-2">Pemilik</dt><dd>{roll.owner_name || "—"}</dd>
        {roll.parent_roll_no && <><dt className="text-kn-text-2">Potongan dari</dt><dd>{roll.parent_roll_no}</dd></>}
        <dt className="text-kn-text-2">Tag RFID</dt><dd>{roll.epc_tail ? `…${roll.epc_tail}` : "belum ada"}</dd>
        <dt className="text-kn-text-2">Tahap</dt><dd>{roll.journey_stage_label || "—"}</dd>
        <dt className="text-kn-text-2">Terakhir dipindai</dt>
        <dd data-testid="roll-journey-last-scan">{roll.last_scan
          ? [formatDateTime(roll.last_scan.at), roll.last_scan.by, roll.last_scan.warehouse_name,
            roll.last_scan.bin_id ? `rak ${roll.last_scan.bin_id}` : ""].filter(Boolean).join(" · ")
          : "belum pernah"}</dd>
      </dl>
    </div>
  );
}

function Events({ events, unit }) {
  if (!events.length) return <EmptyState kind="empty" what="riwayat" compact testId="roll-journey-events-empty" />;
  return (
    <ol className="relative ml-2 border-l border-kn-divider" data-testid="roll-journey-events">
      {events.map((e, i) => (
        <li key={i} className="relative pb-3 pl-4" data-testid={`roll-journey-ev-${i}`} data-kind={e.kind}>
          <span className={`absolute -left-[5px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white ${KIND_DOT[e.kind] || "bg-kn-neutral"}`} />
          <div className="flex items-baseline justify-between gap-2">
            <p className="text-fs-13 font-semibold leading-snug">{e.title}</p>
            {e.qty_delta !== null && e.qty_delta !== undefined && (
              <span className={`shrink-0 text-fs-13 font-semibold tabular-nums ${e.qty_delta < 0 ? "text-kn-danger-text" : e.qty_delta > 0 ? "text-kn-success-text" : "text-kn-text-2"}`}
                data-testid={`roll-journey-ev-${i}-qty`}>{signed(e.qty_delta, unit)}</span>
            )}
          </div>
          {(e.doc_number || route(e) || e.actor) && (
            <p className="text-fs-12 text-kn-text-2">{[e.doc_number, route(e), e.actor].filter(Boolean).join(" · ")}</p>
          )}
          {e.note && <p className="text-fs-12 text-kn-text-2">{e.note}</p>}
          <p className="text-fs-12 text-kn-text-2">{formatDateTime(e.at)}</p>
        </li>
      ))}
    </ol>
  );
}

function Documents({ documents }) {
  if (!documents.length) return <EmptyState kind="empty" what="dokumen terkait" compact testId="roll-journey-docs-empty" />;
  return (
    <ul data-testid="roll-journey-docs">
      {documents.map((d) => (
        <li key={`${d.type}:${d.id}`} data-testid={`roll-journey-doc-${d.type}`}
          className="flex items-center justify-between gap-2 border-b border-kn-divider py-2 last:border-b-0">
          <div className="min-w-0">
            <p className="text-fs-13 font-semibold">{d.number}</p>
            <p className="text-fs-12 text-kn-text-2">{d.label}</p>
          </div>
          {/* label status dari server (`status_label`, sama dengan C5); nada & ikon dari kosakata layar */}
          {d.status && <StatusBadge status={d.status} domain={DOC_DOMAIN[d.type]} label={d.status_label || undefined} />}
        </li>
      ))}
    </ul>
  );
}

export const RollJourneyPopup = ({ rollId, onClose }) => {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("riwayat");

  const load = useCallback(() => {
    setError(null);
    return axios.get(`${API}/inventory/rolls/${rollId}/journey-timeline`)
      .then((r) => setData(r.data))
      .catch((e) => setError(e));
  }, [rollId]);
  useEffect(() => { load(); }, [load]);

  return (
    <DetailModal onClose={onClose} size="md" framed showClose={false} label="Jejak Barang" testId="roll-journey-popup">
      <div>
        <div className="mb-2 flex items-center justify-between">
          <p className="flex items-center gap-1.5 text-fs-14 font-bold"><Route size={15} className="text-kn-action" /> Jejak Barang</p>
          <button type="button" aria-label="Tutup" data-testid="roll-journey-close" className="icon-button" onClick={onClose}><X size={15} /></button>
        </div>
        {error && <EmptyState kind="error" what="info roll" error={error} onRetry={load} compact testId="roll-journey-error" />}
        {!data && !error && <EmptyState kind="loading" what="info roll" compact testId="roll-journey-loading" />}
        {data && (
          <>
            <RollCard roll={data.roll} />
            {/* ── TEMPAT TOMBOL (ADAPTASI P4 / Task 6): "Ubah data" (tampil bila `data.can_correct`) dan "Cetak ulang
                label" (bila `data.can_reprint`) dipasang DI SINI; sesudah berhasil panggil `load()` untuk memuat ulang.
                Sengaja kosong sampai fiturnya ada — tidak ada tombol mati. ── */}
            <div className="mb-2 flex flex-wrap gap-2 empty:hidden" data-testid="roll-journey-actions" />
            <PageTabs testId="roll-journey-tabs" ariaLabel="Info roll" value={tab} onChange={setTab} tabs={[
              { key: "riwayat", label: "Riwayat", count: data.events.length },
              { key: "dokumen", label: "Dokumen", count: data.documents.length },
            ]} />
            <div className="pt-2">
              {tab === "riwayat" ? <Events events={data.events} unit={data.roll.unit} /> : <Documents documents={data.documents} />}
            </div>
          </>
        )}
      </div>
    </DetailModal>
  );
};

export default RollJourneyPopup;
