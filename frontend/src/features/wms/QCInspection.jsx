import { useEffect, useMemo, useState } from "react";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import {
  ShieldCheck, CheckCircle2, XCircle,
  RotateCcw, Trash2,
} from "lucide-react";
import { formatQty } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import useDomainEnums from "../../hooks/useDomainEnums";
import RollInspectionModal from "./RollInspectionModal";
import { apiText, createQc4point } from "../inspections/inspectionsApi";
import QcPlanPanel from "./QcPlanPanel";
import usePagedRows from "@/hooks/usePagedRows";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ReturnRemedyChoice, { remedyProblem } from "./ReturnRemedyChoice";   // FIX-6 (D2) — ganti barang / potong tagihan

/**
 * QC Inspection (Depth #3a) — antrian inspeksi QC barang masuk.
 * Barang yang diterima (GR) ditahan di KARANTINA; inspektur memutuskan:
 *   - Terima (accept) → stok available + auto-fulfill backorder
 *   - Tolak (reject)  → Barang Rusak (damaged) ATAU Retur ke Supplier (Nota Debit)
 */
const DISPOSITION_OPTIONS = [
  { value: "damaged", label: "Simpan di gudang sebagai barang rusak" },
  { value: "return", label: "Kembalikan ke pemasok (nota debit dibuat)" },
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
  const [cari, setCari] = useState("");
  const [lihat, setLihat] = useState("");   // "" = yang masih ada barang ditahan; "kosong" = tugas tanpa barang ditahan
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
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
    if (activeMixed) { setFormErr("Satuan rollnya campuran, jadi putuskan per roll lewat pemeriksaan 4 titik."); return; }
    if (acceptNum + rejectNum <= 0.01) { setFormErr("Isi jumlah yang diterima atau ditolak."); return; }
    if (overAllocated) { setFormErr(`Jumlah yang dibagi (${formatQty(allocated)}) melebihi barang yang ditahan (${formatQty(maxQty)}).`); return; }
    if (underAllocated) { setFormErr(`Semua barang yang ditahan (${formatQty(maxQty)}) harus diputuskan. Masih sisa ${formatQty(Math.round((maxQty - allocated) * 100) / 100)}.`); return; }
    if (rejectNum > 0.01 && disposition === "return" && !active.supplier_name) {
      setFormErr("Barang ini tanpa pemasok, jadi hanya bisa disimpan sebagai barang rusak.");
      return;
    }
    // FIX-3a (K-14) — menolak barang wajib ber-alasan ≥ 5 huruf (ditegakkan juga di server).
    if (rejectNum > 0.01 && (String(reason || "").match(/\p{L}/gu) || []).length < 5) {
      setFormErr("Alasan menolak barang wajib diisi (minimal 5 huruf) karena dibaca pemasok dan menjadi dasar retur.");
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

  const tertahan = (t) => Number(t.quarantine_qty) > 0 || Boolean(t.quarantine_unit_mixed) || Boolean(t.inspection);
  const LIHAT = [{ key: "", label: "Belum diputuskan", cocok: tertahan }, { key: "kosong", label: "Tidak ada barang ditahan", cocok: (t) => !tertahan(t) }];
  const cocok = rows.filter(LIHAT.find((l) => l.key === lihat).cocok)
    .filter((t) => !cari.trim() || [t.product_name, t.sku, t.po_number, t.supplier_name, t.warehouse_name, t.gr_number, t.inspection?.number, ...(t.roll_nos || [])].some((v) => String(v || "").toLowerCase().includes(cari.trim().toLowerCase())));
  const { pageRows, pager } = usePagedRows(cocok, { pageSize: 25, testId: "qc-queue-pager" });
  const buatSpk = (t) => createQc4point({ task_id: t.id }).then((d) => { if (d) { setActive(null); onOpenSpk?.(d); } })
    .catch((e) => (active ? setFormErr : setError)(apiText(e, "SPK periksa 4 titik belum bisa dibuat.")));
  // F-14 (keputusan owner Q-03a) — satu keputusan: bila SPK-nya sudah ada, karantina diputuskan di SPK itu.
  const buka = (t) => (t.inspection ? onOpenSpk?.(t.inspection) : openInspect(t));

  return (
    <div data-testid="qc-inspection-view" className="view-container">
      <PageHeader title="Antrean QC Kedatangan" help="Barang yang baru datang ditahan sampai diperiksa. Terima untuk menjadikannya stok, atau tolak: disimpan sebagai barang rusak atau dikembalikan ke pemasok." />
      <OkNotice message={toast} onDismiss={() => setToast("")} testId="qc-toast" />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="qc-error" />
      <ListToolbar testId="qc-queue-toolbar" count={<><span data-testid="qc-metric-tasks">{cocok.length}</span> barang{Object.keys(totalByUnit).length > 0 && <>, ditahan <span data-testid="qc-metric-quarantine-value">{formatTotals(totalByUnit)}</span></>}</>}
        actions={<ExportMenu dataset="wms_tasks" label="antrean-qc" locationView testId="qc-export" filters={[["flow_type", "eq", "inbound"], ["status", "eq", "qc_pending"]]} search={cari} />}>
        <SearchInput testId="qc-queue-search" placeholder="Cari barang, PO, atau pemasok" value={cari} onChange={setCari} />
        <FilterSelect testId="qc-queue-lihat" ariaLabel="Keadaan" value={lihat} onChange={(v) => setLihat(v || "")} options={LIHAT.map(({ key, label, cocok: c }) => ({ key, label, count: rows.filter(c).length }))} />
      </ListToolbar>
      <ResponsiveTable testId="qc-queue" what="barang" rows={pageRows} rowKey="id" loading={loading} onRowClick={buka} rowTestId={(t) => `qc-task-row-${pageRows.indexOf(t)}`}
        filtered={Boolean(cari || lihat)} onReset={() => { setCari(""); setLihat(""); }} empty="Tidak ada barang yang menunggu diperiksa. Barang masuk ke sini begitu diterima gudang."
        columns={[
          { key: "product_name", header: "Barang", mobile: "title", lebar: 280, render: (t) => <span className="font-semibold" title={t.sku}>{t.product_name || t.sku || "Belum bernama"}</span> },
          { key: "po_number", header: "Dokumen", priority: 1, render: (t) => t.po_number || "—" },
          { key: "supplier_name", header: "Pemasok", mobile: "subtitle", lebar: 210, render: (t) => t.supplier_name || "Tanpa pemasok" },
          { key: "warehouse_name", header: "Gudang", priority: 2, lebar: 170, render: (t) => t.warehouse_name || "—" },
          { key: "qty", header: "Ditahan", align: "right", mobile: "amount", render: (t) => (t.quarantine_unit_mixed ? formatTotals(t.quarantine_by_unit || {}) : `${formatQty(t.quarantine_qty)} ${unitOf(t)}`.trim()) },
          { key: "spk", header: "SPK", priority: 3, render: (t) => (t.inspection ? <span data-testid={`qc-spk-number-${pageRows.indexOf(t)}`}>{t.inspection.number}</span> : "Belum ada") },
        ]}
        actions={(t) => (t.inspection
          ? <Button kecil testId={`qc-open-spk-btn-${pageRows.indexOf(t)}`} onClick={(e) => { e.stopPropagation(); buka(t); }}>Putuskan di SPK</Button>
          : <Button kecil testId={`qc-inspect-btn-${pageRows.indexOf(t)}`} onClick={(e) => { e.stopPropagation(); buka(t); }}>Periksa</Button>)}
        footer={cocok.length > 25 ? pager : null} />

      {/* Inspect modal — Fase 4 · R3 (L-03): `.modal-card` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis,
          latar tidak membuang isian, galat di kaki pop-up). Testid `qc-inspect-modal`, `qc-active-qty`, `qc-*-input`,
          `qc-submit-decision` tetap. */}
      {active && (
        <FormModal open onClose={() => setActive(null)} size="md" icon={ShieldCheck} testId="qc-inspect-modal" busy={busy}
          error={formErr} title={`Periksa ${active.product_name || ""}`.trim()}
          subtitle={(
            <>
              {active.po_number} · {active.supplier_name || "Tanpa pemasok"} ·
              ditahan <b data-testid="qc-active-qty">{activeMixed ? formatTotals(active.quarantine_by_unit || {}) : `${formatQty(active.quarantine_qty)} ${activeUnit}`.trim()}</b>
            </>
          )}
          footer={(
            <div className="kn-modal-actions">
              {/* Trial 22 Okt (F3) — QC 4 titik satu pintu: SPK (Lembar Inspect), bukan form roll terpisah. */}
              <Button jenis="teks" testId="qc-4point-btn" onClick={() => buatSpk(active)} disabled={busy}>Buat SPK 4 titik</Button>
              <Button onClick={() => setActive(null)} disabled={busy}>Batal</Button>
              <Button jenis="utama" testId="qc-submit-decision" onClick={submitDecision} disabled={busy || activeMixed || overAllocated || underAllocated || !coverage?.met}>{busy ? "Menyimpan…" : "Simpan keputusan"}</Button>
            </div>
          )}>
          {activeMixed && (
            <div className="notice-bar warning" data-testid="qc-unit-mixed"><span>Roll karantina bersatuan campuran — keputusan satu angka tidak bisa dipakai. Putuskan per roll lewat 4-Point.</span></div>
          )}
          {!activeMixed && activeUnit && activeUnit !== "yard" && (
            <p className="text-fs-12 text-kn-text-2" data-testid="qc-unit-note">
              Qty keputusan dalam satuan stok tugas ini (<b>{activeUnit}</b>). Interval inspeksi 4-Point di mesin tetap dalam yard dan tidak dikonversi.
            </p>
          )}
          <div className="grid gap-3 mt-2">
            <QcPlanPanel taskId={active.id} onCoverage={setCoverage}
              onOpenRolls={() => { const t = active; setActive(null); setRoll4pTask({ ...t, _fromDecision: true }); }} />
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="grid gap-1.5">
                <label className="text-fs-12 font-bold text-kn-success-text flex items-center gap-1">
                  <CheckCircle2 size={13} /> Diterima ({activeUnit || "satuan"})
                </label>
                <input data-testid="qc-accept-input" type="number" min="0" step="0.01"
                       className="form-input" value={accept}
                       onChange={(e) => setAccept(e.target.value)} />
              </div>
              <div className="grid gap-1.5">
                <label className="text-fs-12 font-bold text-kn-danger-text flex items-center gap-1">
                  <XCircle size={13} /> Ditolak ({activeUnit || "satuan"})
                </label>
                <input data-testid="qc-reject-input" type="number" min="0" step="0.01"
                       className="form-input" value={reject}
                       onChange={(e) => setReject(e.target.value)} />
              </div>
            </div>

            <div className="flex items-center justify-between text-fs-12 px-1">
              <span className="text-kn-text-2">Sudah dibagi</span>
              <span className={`tabular-nums font-semibold ${overAllocated ? "text-kn-danger-text" : "text-kn-text"}`}>
                {formatQty(allocated)} / {formatQty(maxQty)} {activeUnit}
              </span>
            </div>

            {acceptNum > 0.01 && (
              <div className="grid gap-1.5 rounded-md bg-kn-success-soft p-2.5">
                <label className="text-fs-12 font-bold text-kn-success-text">Grade hasil pemeriksaan</label>
                <KNSelect
                  data-testid="qc-accept-grade-select"
                  className="form-input"
                  value={acceptGrade}
                  onValueChange={setAcceptGrade}
                  options={gradeOptions}
                />
                <p className="text-fs-12 text-kn-success-text">
                  Urutan mutu (D-01): A → A1 → A2 → B → BS. Grade terpilih:{" "}
                  <b data-testid="qc-accept-grade-label">{labelOf("grade", acceptGrade)}</b>
                </p>
                <label className="text-fs-12 font-bold text-kn-success-text mt-1">Cacat yang terlihat (boleh kosong, pisahkan dengan koma)</label>
                <input data-testid="qc-defects-input" className="form-input" placeholder="Contoh: belang, noda kuning"
                       value={defects} onChange={(e) => setDefects(e.target.value)} />
              </div>
            )}

            {rejectNum > 0.01 && (
              <div className="grid gap-1.5 rounded-md bg-kn-warning-soft p-2.5">
                <label className="text-fs-12 font-bold text-kn-warning-text">Barang yang ditolak</label>
                <KNSelect
                  data-testid="qc-disposition-select"
                  className="form-input"
                  value={disposition}
                  onValueChange={setDisposition}
                  options={DISPOSITION_OPTIONS}
                />
                <p className="text-fs-12 text-kn-warning-text flex items-center gap-1">
                  {disposition === "return"
                    ? <><RotateCcw size={12} /> Membuat retur beli (Nota Debit) ke {active.supplier_name || "pemasok"}.</>
                    : <><Trash2 size={12} /> Barang dicatat sebagai rusak & tetap di gudang.</>}
                </p>
                {disposition === "return" && (
                  <ReturnRemedyChoice testId="qc-return-remedy" value={remedy} reason={remedyReason}
                    onChange={setRemedy} onReason={setRemedyReason} />
                )}
              </div>
            )}

            <div className="grid gap-1.5">
              <label className="text-fs-12 font-bold text-kn-text-2">Catatan atau alasan menolak</label>
              <input data-testid="qc-reason-input" className="form-input" placeholder="Contoh: 5 yard luntur, sisanya baik"
                     value={reason} onChange={(e) => setReason(e.target.value)} />
            </div>

            <div className="flex gap-2 pt-1">
              <button type="button" data-testid="qc-accept-all" className="btn-secondary btn-sm flex-1"
                      onClick={() => { setAccept(String(maxQty)); setReject("0"); }}>
                Terima semua
              </button>
              <button type="button" data-testid="qc-reject-all" className="btn-secondary btn-sm flex-1"
                      onClick={() => { setReject(String(maxQty)); setAccept("0"); }}>
                Tolak semua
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
