/**
 * ProductionWO — perintah kerja (R6.4): WOTable (daftar), WOCreateModal (rencana bahan langsung dihitung), WODetailPanel
 * (bahan, roll jadi, rincian HPP). Nama status dan tombol langkahnya satu sumber: `WO_STATUS`, `woTombol`.
 */
import { useMemo, useState } from "react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import DecimalInput from "../../components/DecimalInput";
import usePagedRows from "../../hooks/usePagedRows";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatQty } from "../../utils/formatters";

const labelCls = "mb-1 block text-fs-13 font-semibold";

export const WO_STATUS = {
  draft: { label: "Draf", tone: "neutral" },
  released: { label: "Dirilis", tone: "info" },
  completed: { label: "Selesai", tone: "success" },
  cancelled: { label: "Dibatalkan", tone: "danger" },
};
export function WoStatus({ status }) {
  const s = WO_STATUS[status] || WO_STATUS.draft;
  return <StatusBadge tone={s.tone} label={s.label} testId={`wo-status-${status}`} />;
}

/** Tombol langkah satu perintah kerja, bernama apa yang dilakukannya. Kosong bila sudah selesai atau tidak ada izin. */
export function woTombol({ wo, perms, busy, onAction, awalan = "wo", besar = false }) {
  const id = (a) => (besar ? `${awalan}-${a}` : `${awalan}-${a}-${wo.id}`);
  const buka = wo.status === "draft" || wo.status === "released";
  const isi = [
    buka && perms.cancel && <Button key="cancel" kecil={!besar} jenis={besar ? "bahaya" : "teks"} disabled={busy} testId={id("cancel")} onClick={() => onAction("cancel")}>Batalkan</Button>,
    wo.status === "draft" && perms.release && <Button key="release" kecil={!besar} jenis={besar ? "utama" : "biasa"} disabled={busy} testId={id("release")} onClick={() => onAction("release")}>Rilis</Button>,
    wo.status === "released" && perms.complete && <Button key="complete" kecil={!besar} jenis={besar ? "utama" : "biasa"} disabled={busy} testId={id("complete")} onClick={() => onAction("complete")}>Selesaikan</Button>,
  ].filter(Boolean);
  return isi.length ? <span className="inline-flex items-center gap-2">{isi}</span> : null;
}

const Cukup = ({ ya }) => <StatusBadge tone={ya ? "success" : "danger"} label={ya ? "Cukup" : "Kurang"} />;

export function WOTable({ wos, perms, busyId, onDetail, onAction, activeKey, ...keadaan }) {
  const { pageRows, pager } = usePagedRows(wos, { testId: "production-wo-pager" });
  return (
    <ResponsiveTable testId="wo-table" rows={pageRows} rowKey="id" rowTestId={(w) => `wo-row-${w.id}`} what="perintah kerja"
      empty="Belum ada perintah kerja." {...keadaan} footer={pager} onRowClick={onDetail} activeKey={activeKey}
      actions={(w) => woTombol({ wo: w, perms, busy: busyId === w.id, onAction: (a) => onAction(w, a) })}
      columns={[
        { key: "wo_number", header: "Nomor", mobile: "subtitle", render: (w) => <b className="text-kn-action" data-testid={`wo-detail-${w.id}`}>{w.wo_number}</b> },
        { key: "output_name", header: "Barang jadi", mobile: "title", lebar: 260, render: (w) => <span title={w.bom_name}>{w.output_name || "Barang tidak dikenal"}</span> },
        { key: "planned_qty", header: "Jumlah", align: "right", mobile: "amount", render: (w) => (w.status === "completed" && Math.abs(Number(w.produced_qty || 0) - Number(w.planned_qty || 0)) > 0.004
          ? `${formatQty(w.produced_qty)} dari ${formatQty(w.planned_qty)} ${w.output_unit || ""}` : `${formatQty(w.planned_qty)} ${w.output_unit || ""}`) },
        { key: "warehouse_name", header: "Gudang", lebar: 190 },
        { key: "total_cost", header: "HPP", align: "right", priority: 1, render: (w) => (w.status === "completed" ? formatCurrency(w.total_cost) : <span className="text-kn-text-2">Belum ada</span>) },
        { key: "status", header: "Status", mobile: "badge", render: (w) => <WoStatus status={w.status} /> },
      ]} />
  );
}

// ── Jendela buat, dengan rencana bahan yang langsung dihitung ──
export function WOCreateModal({ boms, warehouses, balances, onCancel, onCreate }) {
  // M27 — BOM utama dulu & ditandai; label = kode sistem (produk + versi).
  const bomOptions = useMemo(() => [...boms].sort((a, b) => Number(!!b.is_primary) - Number(!!a.is_primary))
    .map((b) => ({ value: b.id, label: `${b.code || b.name}${b.is_primary ? " (utama)" : ""} → ${b.output_name || b.output_product_id}` })), [boms]);
  const whOptions = useMemo(() => (warehouses || []).filter((w) => w.active !== false).map((w) => ({ value: w.id, label: w.name || w.id })), [warehouses]);
  const [bomId, setBomId] = useState(boms[0]?.id || "");
  const [qty, setQty] = useState(1);
  const [warehouseId, setWarehouseId] = useState(whOptions[0]?.value || "");
  const [notes, setNotes] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const bom = useMemo(() => boms.find((b) => b.id === bomId), [boms, bomId]);

  const availOf = (pid) =>
    (balances || [])
      .filter((b) => b.product_id === pid && b.warehouse_id === warehouseId)
      .reduce((s, b) => s + Number(b.available_qty || 0), 0);

  const plan = useMemo(() => {
    if (!bom) return [];
    const q = Number(qty) || 0;
    return (bom.components || []).map((c) => {
      const required = +(c.qty_per_unit * q).toFixed(2);
      const available = +availOf(c.material_product_id).toFixed(2);
      return { ...c, required, available, sufficient: available + 0.005 >= required };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bom, qty, warehouseId, balances]);

  const allOk = plan.length > 0 && plan.every((p) => p.sufficient);

  const submit = async () => {
    setErr("");
    if (!bomId) return setErr("Pilih BOM.");
    if (!(Number(qty) > 0)) return setErr("Jumlah produksi harus lebih dari 0.");
    if (!warehouseId) return setErr("Pilih gudang produksi.");
    setSaving(true);
    try {
      await onCreate({ bom_id: bomId, planned_qty: Number(qty), warehouse_id: warehouseId, notes });
    } catch (e) {
      setErr(apiErrorText(e, "Gagal membuat perintah kerja."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onCancel} title="Perintah kerja baru" testId="prod-modal" onSubmit={submit} busy={saving} error={err}
      submitLabel="Buat perintah kerja" submitTestId="wo-save" cancelTestId="wo-cancel" submitDisabled={boms.length === 0}>
      <div className="grid gap-4" data-testid="wo-form">
        <div>
          <span className={labelCls}>BOM</span>
          <KNSelect data-testid="wo-bom-select" value={bomId} onValueChange={setBomId} options={bomOptions} searchable placeholder="Pilih BOM" className="field" />
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label>
            <span className={labelCls}>Jumlah jadi{bom?.output_unit ? ` (${bom.output_unit})` : ""}</span>
            <DecimalInput data-testid="wo-qty-input" min="0" className="field" value={qty} onChange={(v) => setQty(v)} />
          </label>
          <div>
            <span className={labelCls}>Gudang produksi</span>
            <KNSelect data-testid="wo-warehouse-select" value={warehouseId} onValueChange={setWarehouseId} options={whOptions} searchable placeholder="Pilih gudang" className="field" />
          </div>
        </div>
        <label>
          <span className={labelCls}>Catatan (opsional)</span>
          <input data-testid="wo-notes-input" className="field" value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        {bom && (
          <div data-testid="wo-plan-preview">
            <div className="mb-1 flex items-center gap-2">
              <span className="text-fs-13 font-semibold">Kebutuhan bahan</span>
              {plan.length > 0 && (allOk ? <StatusBadge tone="success" label="Bahan cukup" testId="wo-plan-ok" /> : <StatusBadge tone="danger" label="Bahan kurang" testId="wo-plan-short" />)}
            </div>
            <ResponsiveTable testId="wo-plan" rows={plan} rowKey="material_product_id" rowTestId={(p, i) => `wo-plan-row-${i}`} empty="BOM ini belum punya bahan." columns={[
              { key: "name", header: "Bahan", mobile: "title", render: (p) => p.name || "Bahan tidak dikenal" },
              { key: "required", header: "Butuh", align: "right", render: (p) => `${formatQty(p.required)} ${p.unit || ""}` },
              { key: "available", header: "Tersedia", align: "right", render: (p) => `${formatQty(p.available)} ${p.unit || ""}` },
              { key: "sufficient", header: "Cukup", mobile: "badge", render: (p) => <Cukup ya={p.sufficient} /> },
            ]} />
            <p className="mt-1 text-fs-13 text-kn-text-2">Tersedia dihitung dari gudang yang dipilih, dan diperiksa lagi saat produksi diselesaikan.</p>
          </div>
        )}
      </div>
    </FormModal>
  );
}

/** Isi jendela rincian: bahan (rencana atau yang terpakai) dan rincian HPP. Langkahnya di kaki jendela (`woTombol`). */
export function WODetailPanel({ wo }) {
  const selesai = wo.status === "completed";
  const biaya = [["Biaya bahan", wo.material_cost], ["Biaya olah", wo.overhead_cost], ["Total HPP", wo.total_cost, true], [`HPP per ${wo.output_unit || "unit"}`, wo.unit_cost, true]];
  return (
    <div className="grid gap-4" data-testid="wo-detail">
      <div>
        <h4 className="mb-1 text-fs-14 font-bold">{selesai ? "Bahan terpakai" : "Kebutuhan bahan"}</h4>
        <ResponsiveTable testId="wo-detail-bahan" rows={(selesai ? wo.consumed : wo.material_plan) || []} rowKey={(r, i) => i} rowTestId={(r, i) => `wo-detail-mat-${i}`}
          empty="Belum ada bahan." columns={[
            { key: "name", header: "Bahan", mobile: "title", render: (r) => r.name || "Bahan tidak dikenal" },
            { key: "qty", header: selesai ? "Terpakai" : "Butuh", align: "right", render: (r) => `${formatQty(selesai ? r.qty : r.required_qty)} ${r.unit || ""}` },
            ...(selesai ? [{ key: "value", header: "Nilai", align: "right", render: (r) => formatCurrency(r.value || 0) }] : [
              { key: "available_qty", header: "Tersedia", align: "right", render: (r) => `${formatQty(r.available_qty)} ${r.unit || ""}` },
              { key: "sufficient", header: "Cukup", mobile: "badge", render: (r) => <Cukup ya={r.sufficient} /> }]),
          ]} />
      </div>
      {selesai && (
        <div>
          <h4 className="mb-1 text-fs-14 font-bold">Biaya produksi</h4>
          <dl className="grid gap-1 text-fs-14">
            {biaya.map(([l, v, tebal]) => (
              <div key={l} className={`flex justify-between gap-4 ${tebal ? "font-bold" : ""}`}><dt>{l}</dt><dd className="tabular-nums">{formatCurrency(v || 0)}</dd></div>
            ))}
          </dl>
          <p className="mt-2 text-fs-13 text-kn-text-2">
            {formatQty(wo.produced_qty)} {wo.output_unit} masuk stok dalam {formatQty((wo.produced_roll_ids || []).length)} roll.
            {wo.je_id ? " Biaya olah ikut masuk nilai persediaan." : ""}
          </p>
        </div>
      )}
      {wo.notes && <p className="text-fs-14">{wo.notes}</p>}
    </div>
  );
}
