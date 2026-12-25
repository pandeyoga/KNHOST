/**
 * ReturnTimelinePanel — L08 LN-081 · pindai Terima / Kirim / Tiba dan keadaan tiap roll. Lokasi roll hanya berubah lewat pindai.
 * Kejadiannya tampil di satu linimasa (`components/ReturnTimeline`, tab Riwayat); di sini tidak diulang (G4-B).
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Route } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import { notifySuccess } from "../../utils/feedback";
import { apiErrorText } from "../../utils/apiError";
import { Panel } from "../../components/DetailParts";
import QtyDual from "../../components/QtyDual";
import ResponsiveTable from "../../components/ResponsiveTable";
import { docStatusLabel } from "../../utils/docStatus";
import { formatQty } from "../../utils/formatters";
import { isQc2 } from "./returns/qc2Labels";

const SCAN_STAGES = [
  { value: "received", label: "Terima di gudang" },
  { value: "dispatched", label: "Kirim ke gudang lain (dalam perjalanan)" },
  { value: "arrived", label: "Tiba di gudang tujuan" },
];
const OPEN = ["pending_approval", "approved", "inspecting", "inspected"];

function ScanForm({ ret, warehouses, onDone }) {
  const [stage, setStage] = useState("received");
  const [wh, setWh] = useState("");
  const [toWh, setToWh] = useState("");
  const [codes, setCodes] = useState("");
  const [carrier, setCarrier] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const opts = warehouses.filter((w) => w.usable_by_active !== false).map((w) => ({ value: w.id, label: w.name }));
  // Cek UI UAT v3 (S14) — roll sedang dalam perjalanan: gudang tujuan tinggal scan "Tiba"; tahap & gudang terisi otomatis.
  const transitTo = Object.values(ret?.roll_locations || {}).find((l) => l?.stage === "in_transit")?.to_warehouse_id || "";
  useEffect(() => { if (transitTo) { setStage("arrived"); setWh(transitTo); } }, [transitTo]);
  async function submit(e) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const list = codes.split(/[\s,;]+/).map((c) => c.trim()).filter(Boolean);
      const r = await axios.post(`${API}/sales-returns/${ret.id}/journey/scan`, {
        stage, codes: list, warehouse_id: wh, to_warehouse_id: stage === "dispatched" ? toWh : "", carrier,
      });
      notifySuccess(r.data.event.repair ? "Penerimaan stok diulang" : "Pindai tercatat",
        `${r.data.event.doc_no} · ${r.data.event.roll_ids.length} roll`);
      setCodes(""); onDone();
      // RQC-FIX T4 — penerimaan stok karantina yang gagal tidak lagi diam: pindai terima ulang di gudang yang sama
      if (r.data.stock_intake_error) {
        setErr(`Pindai tercatat, tetapi barang belum masuk stok karantina retur (${r.data.stock_intake_error}). `
          + "Pindai terima ulang roll ini di gudang yang sama untuk mengulang.");
      }
    } catch (e2) { setErr(apiErrorText(e2, "Pindai gagal.")); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="grid gap-3 rounded-md bg-kn-neutral-soft p-3" data-testid="journey-scan-form">
      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="journey-scan-error" />}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label><span className="field-label">Yang dipindai</span>
          <KNSelect data-testid="journey-scan-stage" className="field" value={stage} onValueChange={setStage} options={SCAN_STAGES} /></label>
        <label><span className="field-label">{stage === "dispatched" ? "Dikirim dari gudang" : "Gudang tempat memindai"}</span>
          <KNSelect data-testid="journey-scan-warehouse" className="field" value={wh} onValueChange={setWh} options={opts} placeholder="Pilih gudang" /></label>
        {stage === "dispatched" && (
          <label><span className="field-label">Gudang tujuan</span>
            <KNSelect data-testid="journey-scan-to-warehouse" className="field" value={toWh} onValueChange={setToWh} options={opts.filter((o) => o.value !== wh)} placeholder="Pilih tujuan" /></label>
        )}
      </div>
      <label><span className="field-label">Nomor roll atau tag (pisahkan dengan Enter atau koma)</span>
        <textarea data-testid="journey-scan-codes" className="textarea" rows={2} value={codes}
          onChange={(e) => setCodes(e.target.value)} placeholder="RL-10124&#10;RL-10125" /></label>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
        <label><span className="field-label">Ekspedisi atau sopir (opsional)</span>
          <input data-testid="journey-scan-carrier" className="field" value={carrier} onChange={(e) => setCarrier(e.target.value)} /></label>
        <Button jenis="utama" type="submit" testId="journey-scan-submit" sibuk={busy} disabled={!wh || !codes.trim() || (stage === "dispatched" && !toWh)}>Catat pindai</Button>
      </div>
    </form>
  );
}

/* B3 (keputusan pemilik 26 Okt) — grade PER ROLL dari hasil QC SPK; grade baris (terburuk) hanya cadangan untuk QC lama
   tanpa hasil per roll dan diberi tanda "grade baris" (G2-15). */
const KOLOM_ROLL = [
  { key: "roll", header: "Roll", mobile: "title", render: (r) => <span><b>{r.roll_no}</b><span className="block text-fs-12 font-normal text-kn-text-2">{r.product_name}</span></span> },
  { key: "klaim", header: "Diklaim", align: "right", mobile: "amount", render: (r) => `${formatQty(r.qty_claimed)} ${r.unit}` },
  { key: "lokasi", header: "Lokasi", render: (r) => (
    <span data-testid={`timeline-roll-location-${r.roll_id}`}>{r.location}{r.location_doc && <span className="block text-fs-12 text-kn-text-2">{r.location_doc}</span>}</span>
  ) },
  { key: "qc", header: "Hasil QC", align: "right", render: (r) => (r.qc_actual == null ? "—" : `${formatQty(r.qc_actual)} ${r.unit}`) },
  { key: "grade", header: "Grade QC", render: (r) => (
    <span data-testid={`timeline-roll-grade-${r.roll_id}`}>{r.qc_grade || "—"}
      {r.qc_grade && r.qc_grade_source === "line" && <span className="block text-fs-12 text-kn-text-2" title="QC lama tanpa hasil per roll: grade terburuk baris barang ini">grade baris</span>}
      {r.qc_grade_source === "roll" && r.qc_line_grade && r.qc_line_grade !== r.qc_grade && <span className="block text-fs-12 text-kn-text-2">baris: {r.qc_line_grade} (terburuk)</span>}
    </span>
  ) },
  { key: "stok", header: "Stok", wrap: true, render: (r) => (r.stock_roll_no ? [r.stock_roll_no, docStatusLabel(r.stock_status), r.stock_warehouse].filter(Boolean).join(", ") : "belum masuk stok") },
];

function UnitSummary({ summary }) {
  return (
    <div className="text-fs-13" data-testid="return-timeline-summary">
      {summary.per_unit.map((g) => (
        <p key={g.unit} data-testid={`timeline-unit-${g.unit}`}>
          <QtyDual rolls={g.rolls} measure={g.claimed} unit={g.unit} /> diklaim, {formatQty(g.accepted)} {g.unit} lolos QC, {formatQty(g.settled)} {g.unit} diselesaikan
        </p>
      ))}
      <p className="text-fs-12 text-kn-text-2">{summary.value_basis}</p>
    </div>
  );
}

export default function ReturnTimelinePanel({ ret, canEdit = false, onChanged }) {
  const [data, setData] = useState(null);
  const [warehouses, setWarehouses] = useState([]);
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    try { setData((await axios.get(`${API}/sales-returns/${ret.id}/timeline`)).data); }
    catch (e) { setErr(apiErrorText(e, "Perjalanan retur gagal dimuat.")); }
  }, [ret.id]);
  useEffect(() => { load(); }, [load, ret.updated_at]);
  useEffect(() => {
    axios.get(`${API}/warehouses`).then((r) => setWarehouses(Array.isArray(r.data) ? r.data : (r.data?.items || []))).catch(() => {});
  }, []);
  const canScan = canEdit && (isQc2(ret) || OPEN.includes(ret.status)) && (data?.rolls || []).length > 0;
  return (
    <Panel icon={Route} title="Perjalanan retur per roll" testId="return-timeline-panel">
      <div className="grid gap-3">
        {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="return-timeline-error" />}
        {!data && !err && <p className="text-fs-13 text-kn-text-2" data-testid="return-timeline-loading">Memuat perjalanan retur…</p>}
        {data && <UnitSummary summary={data.summary} />}
        {canScan && <ScanForm ret={ret} warehouses={warehouses} onDone={() => { load(); onChanged?.(); }} />}
        {data && <ResponsiveTable testId="return-timeline-rolls" columns={KOLOM_ROLL} rows={data.rolls || []} rowKey="roll_id" rowTestId={(r) => `timeline-roll-${r.roll_id}`}
          what="roll" empty="Retur ini tidak memakai roll terkirim (baris lama)." />}
      </div>
    </Panel>
  );
}
