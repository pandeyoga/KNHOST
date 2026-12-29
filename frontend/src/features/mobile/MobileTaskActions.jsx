import { useState, useRef, useEffect } from "react";
import { Loader2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { printSampleLabel, printInboundRollLabels, reprintRollLabel } from "../../utils/rollLabels";
import useReceivingMode from "../../hooks/useReceivingMode";
import useReceivingUom from "../../hooks/useReceivingUom";
import useDomainEnums from "../../hooks/useDomainEnums";
import { batalkanTerima, selesaiDihitung } from "../../services/hitungLantai";
import { offlinePost } from "../../utils/offlineQueue";
import { belumPasti } from "../../utils/intentKeys";
import { parseDecimal } from "../../utils/decimalInput";
import KNSelect from "../../components/KNSelect";
import BinSelect from "../../components/BinSelect";
import ReceiveUomPanel from "../wms/inbound/ReceiveUomPanel";
import GRCatchWeightModal from "../wms/inbound/GRCatchWeightModal";
import InspectionRequestToggle from "../wms/inbound/InspectionRequestToggle";
import { CetakUlangButton } from "../rfid/CetakUlangDialog";
import { formatQty } from "../../utils/formatters";

export { printSampleLabel, printInboundRollLabels, reprintRollLabel };

const errText = (e, fb) => { const d = e.response?.data?.detail; return (d && (d.message || (typeof d === "string" ? d : JSON.stringify(d)))) || fb; };

/** G1-B — cetak ulang label roll satu penerimaan: dialog yang sama dengan komputer (centang roll, printer, alasan). */
export function ReprintRollButton({ task }) {
  const sudahAda = task?.roll_id || Number(task?.received_qty) > 0 || !RECEIVABLE.includes(task?.status);
  if (!task || !sudahAda) return null;
  return <CetakUlangButton source={`grn:${task.id}`} judulDokumen={task.product_name || ""} testId={`mw-reprint-${task.id}`}
    className="secondary-button btn-touch w-full" ikon={18} label="Cetak ulang label roll" />;
}

/** Aksi tugas gudang di mobile (Tahap 2): satu tombol besar per langkah, hasil = ikon + teks. */

// FIX-3a (B3b FRM-02, keputusan pemilik "form HP LENGKAP sama dengan desktop"; B2a FLW-IN-04) — Terima di HP kini
// memakai isian yang SAMA dengan desktop: satuan & qty surat jalan supplier (pratinjau konversi server), batch, lot,
// dye lot, grade (master), Roll ID, bin (terikat struktur gudang). Selesai memakai form rincian roll desktop
// (GRCatchWeightModal: panjang/berat/dye lot/grade PER ROLL + lot supplier + no. SJ) — dulu HP hanya qty →
// satu roll data untuk banyak roll fisik. Tombol Terima/Selesai hanya tampil di status yang memang diizinkan server.
const RECEIVABLE = ["waiting_goods", "pending", "receiving", "in_progress", "qc_check"];
const EMPTY_RECEIVE = { doc_uom: "", doc_qty: "", batch: "", lot: "", dye_lot: "", grade: "A", roll_id: "", bin_id: "" };

export function InboundActions({ task, onDone, onCompleted }) {
  const { isGrn } = useReceivingMode();
  const uom = useReceivingUom(task.id);
  const { options: enumOptions } = useDomainEnums();
  // GRN Fase 0.5 — kotak qty KOSONG: petugas wajib menghitung, bukan menekan Terima dengan qty PO penuh.
  const [f, setF] = useState(EMPTY_RECEIVE);
  const [more, setMore] = useState(false);
  const [msg, setMsg] = useState(null); const [busy, setBusy] = useState(false);
  const [gr, setGr] = useState(null);   // {rolls, product, lotSettings} saat form Selesai terbuka
  const [lotFields, setLotFields] = useState({ supplier_lot: "", lot_number: "", shade_ref: "", supplier_dn: "" });
  // KN-E49 — satu niat "Terima" = satu Idempotency-Key; isian dikosongkan setelah terkirim/antre (tak bisa dobel).
  const intent = useRef(null);
  const set = (k, v) => { setF((p) => ({ ...p, [k]: v })); intent.current = null; };
  useEffect(() => {
    const def = uom.options?.default_uom || uom.options?.task_uom;
    if (def) setF((p) => (p.doc_uom ? p : { ...p, doc_uom: def }));
  }, [uom.options]);
  useEffect(() => { uom.runPreview(f.doc_uom, parseDecimal(f.doc_qty)); }, [f.doc_uom, f.doc_qty]);
  const run = async (fn, ok) => { setBusy(true); setMsg(null); try { const r = await fn(); setMsg(r?.queued ? { ok: true, text: "Offline — tersimpan di HP, akan dikirim saat sinyal kembali (tanpa dobel)." } : { ok: true, text: ok }); if (!r?.queued) onDone?.(); } catch (e) { setMsg({ ok: false, text: errText(e, "Gagal.") }); } finally { setBusy(false); } };
  const qtyOk = parseDecimal(f.doc_qty) > 0;
  const receive = () => {
    intent.current = intent.current || `rcv-${task.id}-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    return run(async () => {
      const body = { product_id: task.product_id, doc_uom: f.doc_uom || uom.options?.task_uom || "", doc_qty: f.doc_qty,
        batch: f.batch, lot: f.lot, dye_lot: f.dye_lot, grade: f.grade, roll_id: f.roll_id, bin_id: f.bin_id };
      const r = await offlinePost(`${API}/inbound/tasks/${task.id}/scan-receive`, body, { label: `Terima ${task.product_name || task.sku || "tugas"} ${formatQty(f.doc_qty)} ${body.doc_uom}`, idempotencyKey: intent.current })
        // ditolak pasti → percobaan berikutnya niat baru (kunci lama hanya memutar ulang penolakannya)
        .catch((e) => { if (!belumPasti(e)) intent.current = null; throw e; });
      setF((p) => ({ ...EMPTY_RECEIVE, doc_uom: p.doc_uom })); intent.current = null;
      uom.reload?.();
      return r;
    }, "Diterima. Lanjut Selesai bila semua sudah dihitung.");
  };
  const openComplete = async () => {
    setMsg(null);
    const recv = Number(task.received_qty) || 0;
    const plan = Number(task.expected_rolls) || 0;
    let product = {};
    let lotSettings = null;
    try { product = (await axios.get(`${API}/products/${task.product_id}`)).data || {}; } catch (_) { /* opsional */ }
    try { lotSettings = (await axios.get(`${API}/lots/settings`)).data; } catch (_) { lotSettings = { enforcement_mode: "warn" }; }
    const n = plan > 1 ? plan : 1;
    const per = Math.round((recv / n) * 100) / 100;
    const isKg = (task.unit || "").toLowerCase() === "kg";
    const rolls = Array.from({ length: n }, (_, i) => {
      const len = i === n - 1 ? Math.round((recv - per * (n - 1)) * 100) / 100 : per;
      return { length: isKg ? 0 : len, weight: isKg ? len : 0, dye_lot: task.dye_lot || "", grade: "A" };
    });
    setGr({ rolls, product, lotSettings });
  };
  const complete = async () => {
    setBusy(true); setMsg(null);
    try {
      const rolls = (gr?.rolls || []).map((r) => ({ length: Number(r.length) || 0, weight: Number(r.weight) || 0,
        dye_lot: r.dye_lot || "", grade: r.grade || "A" }));
      const r = await selesaiDihitung((isi) => offlinePost(`${API}/inbound/tasks/${task.id}/complete`, { rolls, ...lotFields, ...isi }, { label: `Selesai barang masuk ${task.product_name || task.sku || "tugas"}` }), batalkanTerima);
      if (r.queued) { setGr(null); setMsg({ ok: true, text: "Offline — penyelesaian tersimpan di HP; label roll bisa dicetak setelah sinkron." }); return; }
      setGr(null);
      // Hasil + tombol cetak label diangkat ke induk (bertahan setelah kartu hilang dari daftar).
      onCompleted?.({ task, rolls: r.data.created_rolls || [], warnings: r.data.placement_warnings || [] });
    } catch (e) { setMsg({ ok: false, text: errText(e, "Gagal.") }); } finally { setBusy(false); }
  };
  if (isGrn(task.entity_id) && !task.legacy_in_flight) {
    return (
      <a data-testid={`mw-inbound-grn-${task.id}`} href="?view=goods-receipts" className="mt-2 block min-h-touch rounded-lg border border-kn-divider bg-kn-success-soft p-3 text-fs-14 font-semibold text-kn-success-text">
        Penerimaan memakai Kedatangan Barang — buka layar Kedatangan untuk foto surat jalan & hitung fisik.
      </a>
    );
  }
  if (!RECEIVABLE.includes(task.status)) {
    return (
      <div className="mt-2 space-y-2" data-testid={`mw-inbound-actions-${task.id}`}>
        <div className="notice-bar text-fs-14" data-testid={`mw-inbound-locked-${task.id}`}>
          {task.status === "escalated" ? "Menunggu keputusan manajer atas eskalasi — belum bisa menerima barang."
            : "Barang tugas ini sudah masuk stok/karantina (keputusan QC di layar QC) — tidak ada aksi terima di sini."}
        </div>
        <InspectionRequestToggle task={task} onTaskUpdated={() => onDone?.()} touch />
        <ReprintRollButton task={task} />
      </div>
    );
  }
  const canComplete = task.status === "qc_check" || ((Number(task.received_qty) || 0) >= (Number(task.expected_qty) || 0) && (Number(task.received_qty) || 0) > 0);
  return (
    <div className="mt-2 space-y-2" data-testid={`mw-inbound-actions-${task.id}`}>
      {task.status !== "qc_check" && (
        <div className="space-y-2">
          <ReceiveUomPanel uom={uom} docUom={f.doc_uom} docQty={f.doc_qty}
            onUomChange={(v) => set("doc_uom", v)} onQtyChange={(v) => set("doc_qty", v)} disabled={busy} />
          <button type="button" className="ghost-button btn-touch w-full justify-start text-kn-action" onClick={() => setMore((x) => !x)} data-testid={`mw-receive-more-${task.id}`}>
            {more ? "Sembunyikan" : "Batch, lot, dye lot, grade, Roll ID, bin"}
          </button>
          {more && (
            <div className="grid grid-cols-2 gap-2">
              <input className="kn-input-touch" placeholder="Batch" value={f.batch} onChange={(e) => set("batch", e.target.value)} data-testid={`mw-batch-${task.id}`} />
              <input className="kn-input-touch" placeholder="Lot" value={f.lot} onChange={(e) => set("lot", e.target.value)} data-testid={`mw-lot-in-${task.id}`} />
              <input className="kn-input-touch" placeholder="Dye lot" value={f.dye_lot} onChange={(e) => set("dye_lot", e.target.value)} data-testid={`mw-dye-in-${task.id}`} />
              <KNSelect className="kn-input-touch text-left" value={f.grade} onValueChange={(v) => set("grade", v)} options={enumOptions("grade")} data-testid={`mw-grade-${task.id}`} />
              <input className="kn-input-touch" placeholder="Roll ID" value={f.roll_id} onChange={(e) => set("roll_id", e.target.value)} data-testid={`mw-rollid-${task.id}`} />
              <BinSelect className="kn-input-touch text-left" warehouseId={task.warehouse_id} value={f.bin_id} onChange={(v) => set("bin_id", v)} data-testid={`mw-bin-${task.id}`} />
            </div>
          )}
          <button className="primary-button btn-touch btn-primary-cta w-full" disabled={busy || !qtyOk} onClick={receive} data-testid={`mw-receive-btn-${task.id}`}>Terima</button>
        </div>
      )}
      {canComplete && (
        <button className="secondary-button btn-touch w-full" disabled={busy} onClick={openComplete} data-testid={`mw-complete-btn-${task.id}`}>{busy ? <Loader2 size={14} className="animate-spin inline" /> : null} Selesai (rincian roll → masuk stok)</button>
      )}
      {gr && (
        <GRCatchWeightModal task={task} product={gr.product} rolls={gr.rolls} setRolls={(rs) => setGr((g) => ({ ...g, rolls: rs }))}
          onSubmit={complete} onClose={() => setGr(null)} submitting={busy} error={msg && !msg.ok ? msg.text : ""}
          lotFields={lotFields} setLotFields={setLotFields} lotSettings={gr.lotSettings}
          tolPct={uom.options?.line_qty_tolerance_pct ?? 2} sjMode={uom.options?.supplier_dn_mode || "warn"}
          sjKnown={uom.options?.supplier_dn_known || []} />
      )}
      <InspectionRequestToggle task={task} onTaskUpdated={() => onDone?.()} touch />
      <ReprintRollButton task={task} />
      {msg && <div className={`notice-bar ${msg.ok ? "success" : "danger"}`} data-testid={`mw-action-msg-${task.id}`}>{msg.text}</div>}
    </div>
  );
}
