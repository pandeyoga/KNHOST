/** QC retur lewat SPK (permintaan pemilik 23 Okt) — layar retur hanya MENUGASKAN & MELIHAT SPK `return_customer`;
 *  pemeriksaan per roll diisi petugas QC di menu Kualitas › SPK Inspeksi dengan form 4-point yang sama dengan QC
 *  penerimaan. SPK lahir otomatis saat retur di-ACC (satu baris per roll yang disetujui); retur lama tanpa SPK bisa
 *  diterbitkan di sini. Hasil per roll (grade, poin, kondisi, qty aktual) menjadi hasil retur saat SPK ditutup. */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { Panel } from "../../components/DetailParts";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import { formatQty } from "../../utils/formatters";
import { isQc2 } from "./returns/qc2Labels";
import { apiText, assignInspection, getInspection, inspectionsMeta, INS_STATUS_LABEL } from "../inspections/inspectionsApi";

const COND = { ok: "Baik", minor: "Cacat ringan", damaged: "Rusak" };

export default function ReturnSpkPanel({ ret, currentUser, onOpenDocument, onChanged }) {
  const perms = currentUser?.permissions;
  const canView = can(perms, "inspection", "view");
  const canAssign = can(perms, "inspection", "assign");
  const canCreate = can(perms, "inspection", "create") || can(perms, "sales_return", "approve");
  const [spk, setSpk] = useState(null);
  const [officers, setOfficers] = useState([]);
  const [officer, setOfficer] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    if (!ret.inspection_id || !canView) { setSpk(null); return; }
    try { setSpk(await getInspection(ret.inspection_id)); } catch (e) { setErr(apiText(e, "SPK tidak bisa dimuat.")); }
  }, [ret.inspection_id, canView]);
  useEffect(() => { load(); }, [load, ret.updated_at]);
  useEffect(() => {
    if (!canAssign || !ret.inspection_id) return;
    inspectionsMeta(ret.entity_id || "").then((m) => setOfficers(m?.officers || [])).catch(() => setOfficers([]));
  }, [canAssign, ret.inspection_id, ret.entity_id]);

  // Baris per roll: hidup dari SPK (bila boleh dibaca), selesai dari hasil retur.
  const rows = useMemo(() => {
    const fromRet = (ret.items || []).flatMap((it) => Object.entries(it.inspection?.roll_results || {}).map(([rid, r]) => ({
      key: rid, roll: r.roll_no || (it.roll_nos || {})[rid] || rid, claim: (it.roll_qtys || {})[rid], unit: it.unit,
      actual: r.actual_qty, points: r.points, grade: r.grade, condition: r.condition, by: r.inspected_by })));
    if (!spk) return fromRet;
    return (spk.lines || []).map((ln) => ({
      key: ln.id, roll: ln.roll_no || ln.sku, claim: ln.quantity, unit: ln.unit, actual: ln.actual_qty,
      points: ln.points_snapshot, grade: ln.grade_after, condition: ln.condition, by: ln.qc_by || ln.inspected_by }));
  }, [spk, ret.items]);
  const done = rows.filter((r) => r.grade).length;
  const locs = ret.roll_locations || {};
  const claimed = (ret.items || []).flatMap((it) => it.roll_ids || []);
  // G6-C — alur dua tahap: QC hanya di Rancamalang, dan roll yang masih dibawa kurir/sales belum sampai di mana pun.
  const qc2 = isQc2(ret);
  const received = claimed.map((rid) => locs[rid] || {})
    .filter((l) => (qc2 ? ["received", "arrived"].includes(l.stage) && l.is_qc_area : l.stage && l.stage !== "in_transit")).length;

  if (!["approved", "inspecting", "inspected"].includes(ret.status) && !ret.inspection_id) return null;

  async function issue() {
    setBusy(true); setErr("");
    try { await axios.post(`${API}/sales-returns/${ret.id}/spk`); onChanged?.(); }
    catch (e) { setErr(apiText(e, "Gagal menerbitkan SPK QC.")); }
    finally { setBusy(false); }
  }
  async function assign() {
    if (!officer) { setErr("Pilih petugas QC dulu."); return; }
    setBusy(true); setErr("");
    try { await assignInspection(ret.inspection_id, officer); setOfficer(""); await load(); onChanged?.(); }
    catch (e) { setErr(apiText(e, "Gagal menugaskan petugas.")); }
    finally { setBusy(false); }
  }
  const openSpk = () => onOpenDocument?.({ view: "inspections", nav_id: "quality-hub", focus_type: "inspection",
    focus_id: ret.inspection_id, number: ret.inspection_number || spk?.number || "" });
  const status = spk?.status;

  const KOLOM = [
    { key: "roll", header: "Roll", mobile: "title", render: (r) => <b>{r.roll}</b> },
    { key: "klaim", header: "Jumlah diklaim", align: "right", render: (r) => (r.claim != null ? `${formatQty(r.claim)} ${r.unit || ""}` : "—") },
    { key: "aktual", header: "Jumlah sebenarnya", align: "right", mobile: "amount", render: (r) => (r.actual != null ? `${formatQty(r.actual)} ${r.unit || ""}` : "—") },
    { key: "poin", header: "Poin", align: "right", render: (r) => (r.points != null ? formatQty(r.points) : "—") },
    { key: "grade", header: "Grade", render: (r) => (r.grade ? <b>{r.grade}</b> : <span className="text-kn-text-2">belum</span>) },
    { key: "kondisi", header: "Kondisi", render: (r) => (r.condition ? COND[r.condition] || r.condition : "—") },
    { key: "petugas", header: "Petugas", render: (r) => r.by || "—" },
  ];

  return (
    <Panel icon={ClipboardCheck} title="QC retur per roll" testId="return-spk-panel"
      right={ret.inspection_id && onOpenDocument && canView && <Button kecil testId="return-spk-open" onClick={openSpk}>Buka SPK</Button>}>
      <div className="space-y-3 text-fs-13">
        <ErrorNotice message={err} testId="return-spk-error" />
        {!ret.inspection_id ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-kn-text-2">Belum ada SPK QC untuk retur ini.</p>
            {canCreate && <Button jenis="utama" testId="return-spk-issue" sibuk={busy} onClick={issue}>Terbitkan SPK QC</Button>}
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <b data-testid="return-spk-number">{ret.inspection_number || spk?.number}</b>
              {status && <StatusBadge domain="inspection" status={status} label={INS_STATUS_LABEL[status]} testId="return-spk-status" />}
              <span className="text-kn-text-2">Petugas: {spk?.assigned_name || (spk ? "belum ditugaskan" : "—")}</span>
              <span className="tabular-nums text-kn-text-2" data-testid="return-spk-progress">{done}/{rows.length || claimed.length} roll diperiksa</span>
            </div>
            {canAssign && ["draft", "assigned"].includes(status) && (
              <div className="flex flex-wrap items-center gap-2" data-testid="return-spk-assign">
                <div className="min-w-[240px] flex-1">
                  <KNSelect className="field" value={officer} onValueChange={setOfficer} placeholder="Pilih petugas QC" aria-label="Petugas QC"
                    data-testid="return-spk-officer" options={officers} />
                </div>
                <Button testId="return-spk-assign-btn" sibuk={busy} onClick={assign}>{status === "assigned" ? "Ganti petugas" : "Tugaskan"}</Button>
              </div>
            )}
            {claimed.length > 0 && ret.status !== "inspected" && (
              <p className="text-kn-text-2" data-testid="return-spk-gate">
                {qc2 ? "Roll tiba di Rancamalang" : "Roll diterima gudang"}: <b className="tabular-nums text-kn-text">{received}/{claimed.length}</b>. QC per roll bisa diisi
                begitu roll itu {qc2 ? "tiba" : "dipindai terima"}, dan SPK ditutup sesudah semua roll diperiksa.
              </p>
            )}
            {rows.length > 0 && <ResponsiveTable testId="return-spk-rows" columns={KOLOM} rows={rows} rowKey="key" what="roll" />}
          </>
        )}
      </div>
    </Panel>
  );
}
