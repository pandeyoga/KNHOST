import { useEffect, useMemo, useState } from "react";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import {
  ShieldCheck, RefreshCw, CheckCircle2, XCircle, PackageCheck,
  AlertTriangle, RotateCcw, Trash2,
} from "lucide-react";
import { formatQty } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import useDomainEnums from "../../hooks/useDomainEnums";
import RollInspectionModal from "./RollInspectionModal";
import { apiText, createQc4point } from "../inspections/inspectionsApi";
import QcPlanPanel from "./QcPlanPanel";
import useIntentKey from "../../hooks/useIntentKey";
import useListSearch from "@/hooks/useListSearch";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ReturnRemedyChoice, { remedyProblem } from "./ReturnRemedyChoice";   // FIX-6 (D2) — ganti barang / potong tagihan

/**
 * QC Inspection (Depth #3a) — antrian inspeksi QC barang masuk.
 * Barang yang diterima (GR) ditahan di KARANTINA; inspektur memutuskan:
 *   - Terima (accept) → stok available + auto-fulfill backorder
 *   - Tolak (reject)  → Barang Rusak (damaged) ATAU Retur ke Supplier (Nota Debit)
 */
const DISPOSITION_OPTIONS = [
  { value: "damaged", label: "Barang Rusak — simpan di gudang (rusak)" },
  { value: "return", label: "Retur ke Supplier — terbitkan Nota Debit" },
];

// Fase A · PS-09/R7 — opsi grade DIAMBIL dari registry (`/api/enums`).
// Nilai lama "A+" & "C" TIDAK sah lagi; enum resmi: A | A1 | A2 | B | BS (D-01).

/** FE-10 — satuan sumber tugas karantina (server); tidak pernah ditebak "m". */
export function unitOf(task) {
  return (task?.quarantine_unit || task?.unit || "").trim();
}

/** Total karantina per satuan: { yard: 120, kg: 35 }. Satuan campuran dirinci, tidak dijumlahkan lintas satuan. */
export function quarantineTotals(rows) {
  const out = {};
  for (const t of rows || []) {
    const parts = t?.quarantine_unit_mixed && t?.quarantine_by_unit ? t.quarantine_by_unit : { [unitOf(t)]: Number(t?.quarantine_qty) || 0 };
    for (const [u, q] of Object.entries(parts)) out[u] = Math.round(((out[u] || 0) + (Number(q) || 0)) * 100) / 100;
  }
  return out;
}

export function formatTotals(byUnit) {
  const parts = Object.entries(byUnit || {}).filter(([, q]) => Number(q) > 0)
    .map(([u, q]) => `${formatQty(q)}${u ? ` ${u}` : " (satuan tidak tercatat)"}`);
  return parts.length ? parts.join(" · ") : "0";
}

export default function QCInspection({ currentUser, selectedEntity, onOpenSpk }) {
  const { options: enumOptions, labelOf } = useDomainEnums();
  const gradeOptions = enumOptions("grade");
  const [rows, setRows] = useState([]);
  const srch = useListSearch(rows, null, { testId: "qc-queue", placeholder: "Cari SKU / produk / roll / GRN…" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const intentQc4 = useIntentKey("qc4");
  const [toast, setToast] = useState("");
  const [active, setActive] = useState(null);   // task being inspected
  const [roll4pTask, setRoll4pTask] = useState(null);  // task for 4-point roll inspection
  const [accept, setAccept] = useState("");
  const [reject, setReject] = useState("");
  const [disposition, setDisposition] = useState("damaged");
  const [remedy, setRemedy] = useState("");            // FIX-6 (D2) — replace | bill_cut
  const [remedyReason, setRemedyReason] = useState("");
  const [acceptGrade, setAcceptGrade] = useState("A");
  const [defects, setDefects] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [formErr, setFormErr] = useState("");
  const [coverage, setCoverage] = useState(null);  // PG01

  useEffect(() => { load(); }, []);   // eslint-disable-line

  async function load() {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/inbound/qc/queue`);
      setRows(Array.isArray(res.data) ? res.data : []);
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat antrian QC.");
    } finally { setLoading(false); }
  }

  function flash(msg) { setToast(msg); setTimeout(() => setToast(""), 4000); }

  function openInspect(task) {
    setActive(task);
    setAccept(String(task.quarantine_qty ?? task.quantity ?? 0));
    setReject("0");
    setDisposition("damaged");
    setRemedy("");
    setRemedyReason("");
    setAcceptGrade("A");
    setDefects("");
    setReason("");
    setFormErr("");
    setCoverage(null);
  }

  // FE-10 — total dipisah per SATUAN SUMBER (yard/kg); kg dan yard tidak pernah dijumlahkan.
  const totalByUnit = useMemo(() => quarantineTotals(rows), [rows]);

  const acceptNum = Number(accept) || 0;
  const rejectNum = Number(reject) || 0;
  const maxQty = active ? Number(active.quarantine_qty || 0) : 0;
  const activeUnit = active ? unitOf(active) : "";
  const activeMixed = !!active?.quarantine_unit_mixed;
  const allocated = Math.round((acceptNum + rejectNum) * 100) / 100;
  const overAllocated = allocated > maxQty + 0.05;
  const underAllocated = active && allocated < maxQty - 0.05;  // IX-15 — seluruh qty wajib diputuskan

  async function submitDecision() {
    if (!active) return;
    if (activeMixed) { setFormErr("Roll karantina tugas ini bersatuan campuran — putuskan per roll lewat 4-Point, jangan satu angka gabungan."); return; }
    if (acceptNum + rejectNum <= 0.01) { setFormErr("Tentukan qty diterima dan/atau ditolak."); return; }
    if (overAllocated) { setFormErr(`Total (${allocated}) melebihi qty karantina (${maxQty}).`); return; }
    if (underAllocated) { setFormErr(`Seluruh qty karantina (${maxQty}) wajib diputuskan — sisa ${Math.round((maxQty - allocated) * 100) / 100}.`); return; }
    if (rejectNum > 0.01 && disposition === "return" && !active.supplier_name) {
      setFormErr("Task ini tanpa supplier — gunakan disposisi 'Barang Rusak'.");
      return;
    }
    // FIX-3a (K-14) — menolak barang wajib ber-alasan ≥ 5 huruf (ditegakkan juga di server).
    if (rejectNum > 0.01 && (String(reason || "").match(/\p{L}/gu) || []).length < 5) {
      setFormErr("Alasan menolak barang wajib diisi (minimal 5 huruf) — dibaca supplier & menjadi dasar retur.");
      return;
    }
    // FIX-6 (keputusan pemilik 10 Nov, D2) — retur ke supplier wajib memilih ganti barang / potong tagihan + alasan.
    if (rejectNum > 0.01 && disposition === "return" && remedyProblem(remedy, remedyReason)) {
      setFormErr(remedyProblem(remedy, remedyReason));
      return;
    }
    setBusy(true); setFormErr("");
    try {
      const res = await axios.post(`${API}/inbound/tasks/${active.id}/qc-decision`, {
        accept_qty: acceptNum, reject_qty: rejectNum,
        reject_disposition: disposition, reason,
        ...(rejectNum > 0.01 && disposition === "return" ? { return_remedy: remedy, return_remedy_reason: remedyReason } : {}),
        accept_grade: acceptGrade,
        defects: defects.split(",").map((s) => s.trim()).filter(Boolean),
      });
      const r = res.data || {};
      let msg = `QC ${active.po_number || ""}: diterima ${formatQty(r.accepted_qty || 0)}`;
      if ((r.rejected_qty || 0) > 0) {
        msg += `, ditolak ${formatQty(r.rejected_qty)}`;
        if (r.purchase_return?.number) msg += ` → retur beli ${r.purchase_return.number}${r.purchase_return.remedy_label ? ` (${r.purchase_return.remedy_label})` : ""}`;
        else msg += ` (rusak)`;
      }
      flash(msg + ".");
      setActive(null);
      await load();
    } catch (e) {
      setFormErr(apiErrorText(e, "Keputusan QC gagal."));   // FIX-3a (FRM-16) — galat 422 terbaca, bukan objek mentah
    } finally { setBusy(false); }
  }

  return (
    <div data-testid="qc-inspection-view" className="grid gap-4">
      {/* Header + metrics */}
      <section className="section-card">
        <div className="section-head">
          <div className="flex items-center gap-2">
            <ShieldCheck size={18} className="text-[#0058CC]" />
            <h2>Inspeksi QC — Penerimaan</h2>
          </div>
          <button data-testid="qc-refresh" className="btn-secondary" onClick={load} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> Muat ulang
          </button>
        </div>
        <div className="section-body">
          <p className="text-[12.5px] text-[#6B6B73] mb-3">
            Barang yang baru diterima ditahan di <b>karantina</b> sampai lolos inspeksi QC.
            Terima untuk menjadikannya stok tersedia, atau tolak (barang rusak / retur ke supplier).
          </p>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <div className="metric-tile" data-testid="qc-metric-tasks">
              <p className="metric-label">Tugas Menunggu QC</p>
              <p className="metric-value tabular-nums">{rows.length}</p>
            </div>
            <div className="metric-tile" data-testid="qc-metric-quarantine">
              <p className="metric-label">Total di Karantina</p>
              <p className="metric-value tabular-nums" data-testid="qc-metric-quarantine-value">{formatTotals(totalByUnit)}</p>
            </div>
          </div>
        </div>
      </section>

      {toast && (
        <div className="notice-bar success" data-testid="qc-toast">
          <span><CheckCircle2 size={14} className="inline mr-1" />{toast}</span>
          <button onClick={() => setToast("")}>×</button>
        </div>
      )}

      {/* Queue */}
      <section className="section-card">
        <div className="section-head"><h3>Antrian Inspeksi</h3>
          <ExportMenu dataset="wms_tasks" label="antrean-qc" locationView testId="qc-export"
            filters={[["flow_type", "eq", "inbound"], ["status", "eq", "qc_pending"]]} search={srch.q} />
        </div>
        <div className="section-body">
          {srch.toolbar}
          {loading ? (
            <div data-testid="qc-loading" className="py-10 text-center text-[#9A9BA3] text-[13px]">
              <RefreshCw size={20} className="animate-spin mx-auto mb-2" /> Memuat antrian QC…
            </div>
          ) : error ? (
            <div data-testid="qc-error" className="notice-bar danger">
              <span><AlertTriangle size={14} className="inline mr-1" />{error}</span>
              <button onClick={load}>Coba lagi</button>
            </div>
          ) : srch.shown.length === 0 ? (
            <div data-testid="qc-empty" className="py-12 text-center">
              <PackageCheck size={32} className="mx-auto mb-2 text-[#34C759]" />
              <p className="text-[13.5px] font-semibold">Tidak ada barang menunggu QC</p>
              <p className="text-[12px] text-[#9A9BA3]">Semua penerimaan sudah diinspeksi.</p>
            </div>
          ) : (
            <div className="rounded-md border border-[#EFF0F2] overflow-hidden">
              <div className="grid grid-cols-[1.6fr_1fr_120px_120px] bg-[#FAFBFC] px-3 py-1.5 text-[10px] font-bold uppercase text-[#6B6B73]">
                <span>Produk</span><span>PO / Supplier</span>
                <span className="text-right">Karantina</span><span className="text-right">Aksi</span>
              </div>
              {srch.pageRows.map((t, i) => (
                <div key={t.id} data-testid={`qc-task-row-${i}`}
                     className="grid grid-cols-[1.6fr_1fr_120px_120px] items-center px-3 py-2.5 border-t border-[#F4F5F7]">
                  <div className="min-w-0">
                    <p className="text-[12.5px] font-semibold truncate">{t.product_name || t.sku || "Produk tanpa nama"}</p>
                    <p className="text-[10.5px] text-[#9A9BA3]">{t.sku} · {t.warehouse_name || "Gudang tanpa nama"}</p>
                  </div>
                  <div className="min-w-0">
                    <p className="text-[12px] font-semibold text-[#0058CC] truncate">{t.po_number || "—"}</p>
                    <p className="text-[10.5px] text-[#9A9BA3] truncate">{t.supplier_name || "Tanpa supplier"}</p>
                  </div>
                  <span className="text-[12.5px] tabular-nums text-right font-semibold text-[#8C4A00]">
                    {t.quarantine_unit_mixed ? formatTotals(t.quarantine_by_unit || {}) : `${formatQty(t.quarantine_qty)} ${unitOf(t)}`.trim()}
                  </span>
                  <div className="text-right flex flex-col items-end gap-1">
                    {t.inspection ? (
                      /* F-14 (keputusan owner Q-03a) — satu keputusan: SPK terbuka = tempat memutus karantina */
                      <>
                        <button data-testid={`qc-open-spk-btn-${i}`} className="btn-primary btn-sm"
                                onClick={() => onOpenSpk?.(t.inspection)}>
                          <ShieldCheck size={13} /> Putuskan di SPK
                        </button>
                        <span className="text-[10px] text-[#6B6B73]" data-testid={`qc-spk-number-${i}`}>{t.inspection.number}</span>
                      </>
                    ) : (
                      <>
                        <button data-testid={`qc-inspect-btn-${i}`} className="btn-primary btn-sm"
                                onClick={() => openInspect(t)}>
                          <ShieldCheck size={13} /> Inspeksi
                        </button>
                        {/* Trial 22 Okt (F3) — QC 4-point satu pintu: SPK QC 4-point (Lembar Inspect), bukan form roll terpisah. */}
                        <button data-testid={`qc-4point-btn-${i}`} className="btn-secondary btn-sm"
                                onClick={() => intentQc4.send({ task_id: t.id }, (kunci) => createQc4point({ task_id: t.id }, kunci)).then((d) => d && onOpenSpk?.(d)).catch((e) => setError(apiText(e, "Gagal membuat SPK QC 4-point.")))}>
                          <ShieldCheck size={12} /> SPK QC 4-point
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Inspect modal — Fase 4 · R3 (L-03): `.modal-card` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis,
          latar tidak membuang isian, galat di kaki pop-up). Testid `qc-inspect-modal`, `qc-active-qty`, `qc-*-input`,
          `qc-submit-decision` tetap. */}
      {active && (
        <FormModal open onClose={() => setActive(null)} size="md" icon={ShieldCheck} testId="qc-inspect-modal" busy={busy}
          error={formErr} title={`Inspeksi QC — ${active.product_name || ""}`.trim()}
          subtitle={(
            <>
              {active.po_number} · {active.supplier_name || "Tanpa supplier"} ·
              Karantina <b data-testid="qc-active-qty">{activeMixed ? formatTotals(active.quarantine_by_unit || {}) : `${formatQty(active.quarantine_qty)} ${activeUnit}`.trim()}</b>
            </>
          )}
          footer={(
            <div className="flex items-center justify-end gap-2">
              <button type="button" className="secondary-button" onClick={() => setActive(null)} disabled={busy}>Batal</button>
              <button type="button" data-testid="qc-submit-decision" className="primary-button"
                      onClick={submitDecision} disabled={busy || activeMixed || overAllocated || underAllocated || !coverage?.met}>
                {busy ? "Memproses…" : "Simpan Keputusan QC"}
              </button>
            </div>
          )}>
          {activeMixed && (
            <div className="notice-bar warning" data-testid="qc-unit-mixed"><span>Roll karantina bersatuan campuran — keputusan satu angka tidak bisa dipakai. Putuskan per roll lewat 4-Point.</span></div>
          )}
          {!activeMixed && activeUnit && activeUnit !== "yard" && (
            <p className="text-[11px] text-[#6B6B73]" data-testid="qc-unit-note">
              Qty keputusan dalam satuan stok tugas ini (<b>{activeUnit}</b>). Interval inspeksi 4-Point di mesin tetap dalam yard dan tidak dikonversi.
            </p>
          )}
          <div className="grid gap-3 mt-2">
            <QcPlanPanel taskId={active.id} onCoverage={setCoverage}
              onOpenRolls={() => { const t = active; setActive(null); setRoll4pTask({ ...t, _fromDecision: true }); }} />
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="grid gap-1.5">
                <label className="text-[11px] font-bold uppercase text-[#1E7B34] flex items-center gap-1">
                  <CheckCircle2 size={13} /> Diterima ({activeUnit || "satuan"})
                </label>
                <input data-testid="qc-accept-input" type="number" min="0" step="0.01"
                       className="form-input" value={accept}
                       onChange={(e) => setAccept(e.target.value)} />
              </div>
              <div className="grid gap-1.5">
                <label className="text-[11px] font-bold uppercase text-[#B3261E] flex items-center gap-1">
                  <XCircle size={13} /> Ditolak ({activeUnit || "satuan"})
                </label>
                <input data-testid="qc-reject-input" type="number" min="0" step="0.01"
                       className="form-input" value={reject}
                       onChange={(e) => setReject(e.target.value)} />
              </div>
            </div>

            <div className="flex items-center justify-between text-[11.5px] px-1">
              <span className="text-[#6B6B73]">Total dialokasikan</span>
              <span className={`tabular-nums font-semibold ${overAllocated ? "text-[#B3261E]" : "text-[#1C1C1E]"}`}>
                {formatQty(allocated)} / {formatQty(maxQty)} {activeUnit}
              </span>
            </div>

            {acceptNum > 0.01 && (
              <div className="grid gap-1.5 rounded-md bg-[#F0FCF3] border border-[#BBE9C8] p-2.5">
                <label className="text-[11px] font-bold uppercase text-[#1E7B34]">Grade Diterima (hasil inspeksi)</label>
                <KNSelect
                  data-testid="qc-accept-grade-select"
                  className="form-input"
                  value={acceptGrade}
                  onValueChange={setAcceptGrade}
                  options={gradeOptions}
                />
                <p className="text-[10.5px] text-[#1E7B34]">
                  Urutan mutu (D-01): A → A1 → A2 → B → BS. Grade terpilih:{" "}
                  <b data-testid="qc-accept-grade-label">{labelOf("grade", acceptGrade)}</b>
                </p>
                <label className="text-[11px] font-bold uppercase text-[#1E7B34] mt-1">Profil Cacat (opsional, pisah koma)</label>
                <input data-testid="qc-defects-input" className="form-input" placeholder="mis. belang, noda kuning"
                       value={defects} onChange={(e) => setDefects(e.target.value)} />
              </div>
            )}

            {rejectNum > 0.01 && (
              <div className="grid gap-1.5 rounded-md bg-[#FFF8EE] border border-[#FFE2B8] p-2.5">
                <label className="text-[11px] font-bold uppercase text-[#8C4A00]">Disposisi Barang Ditolak</label>
                <KNSelect
                  data-testid="qc-disposition-select"
                  className="form-input"
                  value={disposition}
                  onValueChange={setDisposition}
                  options={DISPOSITION_OPTIONS}
                />
                <p className="text-[10.5px] text-[#8C4A00] flex items-center gap-1">
                  {disposition === "return"
                    ? <><RotateCcw size={12} /> Membuat retur beli (Nota Debit) ke {active.supplier_name || "supplier"}.</>
                    : <><Trash2 size={12} /> Barang dicatat sebagai rusak & tetap di gudang.</>}
                </p>
                {disposition === "return" && (
                  <ReturnRemedyChoice testId="qc-return-remedy" value={remedy} reason={remedyReason}
                    onChange={setRemedy} onReason={setRemedyReason} />
                )}
              </div>
            )}

            <div className="grid gap-1.5">
              <label className="text-[11px] font-bold uppercase text-[#6B6B73]">Catatan / Alasan</label>
              <input data-testid="qc-reason-input" className="form-input" placeholder="mis. 5m luntur, sisanya OK"
                     value={reason} onChange={(e) => setReason(e.target.value)} />
            </div>

            <div className="flex gap-2 pt-1">
              <button type="button" data-testid="qc-accept-all" className="btn-secondary btn-sm flex-1"
                      onClick={() => { setAccept(String(maxQty)); setReject("0"); }}>
                Terima Semua
              </button>
              <button type="button" data-testid="qc-reject-all" className="btn-secondary btn-sm flex-1"
                      onClick={() => { setReject(String(maxQty)); setAccept("0"); }}>
                Tolak Semua
              </button>
            </div>
          </div>

        </FormModal>
      )}
      {/* 4-Point per-roll inspection modal (Fase 6.2) */}
      {roll4pTask && (
        <RollInspectionModal
          currentUser={currentUser}
          taskId={roll4pTask.id}
          taskLabel={`${roll4pTask.po_number || ""} · ${roll4pTask.product_name || roll4pTask.sku || ""}`}
          entityId={selectedEntity}
          onClose={() => { const t = roll4pTask; setRoll4pTask(null); load(); if (t._fromDecision) openInspect(t); }}
          onDone={() => flash("Grade roll diperbarui dari inspeksi 4-Point.")}
        />
      )}
    </div>
  );
}
