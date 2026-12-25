/**
 * ProductionParts — komponen bersama modul Produksi (R6.4):
 * prodPerms (tombol dari izin), BOMTable (daftar resep), BOMFormModal (jendela ubah resep multi-komponen).
 */
import { useState } from "react";
import { Pencil, Plus, Star, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ProductSelect from "../../components/ProductSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "../../hooks/usePagedRows";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, isMasked } from "../../utils/formatters";
import { angkaKirim, PESAN_TERTUTUP } from "../../utils/isianTertutup";

// ── Tombol dari IZIN efektif (PR-T7) — pasangan = `require_permission` di `backend/routers/production.py` ──────────
// Dulu daftar nama peran tertulis: peran kustom (bahkan berdasar Gudang) tidak pernah mendapat tombol kerja.
export function prodPerms(perms) {
  const P = (action) => can(perms, "production", action);
  return {
    manageBom: P("manage_bom"),   // POST/PUT/DELETE /production/boms
    createWo: P("create"),        // POST /production/work-orders
    release: P("release"),        // POST /production/work-orders/{id}/release
    complete: P("complete"),      // POST /production/work-orders/{id}/complete
    cancel: P("cancel"),          // POST /production/work-orders/{id}/cancel
  };
}

const labelCls = "mb-1 block text-fs-13 font-semibold";

// ── Daftar BOM ── M27 (pemilik 16 Nov): identitas BOM = barang jadi + versi (dibuat sistem), bukan nama bebas.
export function BOMTable({ boms, perms, onEdit, onDelete, onPrimary, ...keadaan }) {
  const { pageRows, pager } = usePagedRows(boms, { testId: "bom-pager" });
  return (
    <ResponsiveTable testId="bom-table" rows={pageRows} rowKey="id" rowTestId={(b) => `bom-row-${b.id}`} what="BOM"
      empty="Belum ada BOM. Tambahkan resep produksi untuk mulai." {...keadaan} footer={pager}
      onRowClick={perms.manageBom ? onEdit : undefined}
      actions={perms.manageBom ? (b) => (
        <RowMenu label={`Aksi ${b.code || b.name}`} testId={`bom-menu-${b.id}`} items={[
          { key: "ubah", label: "Ubah", icon: Pencil, testId: `bom-edit-${b.id}`, onClick: () => onEdit(b) },
          onPrimary && b.status === "active" && !b.is_primary && { key: "utama", label: "Jadikan BOM utama", icon: Star, testId: `bom-primary-${b.id}`, onClick: () => onPrimary(b) },
          { key: "hapus", label: "Hapus BOM", icon: Trash2, bahaya: true, testId: `bom-delete-${b.id}`, onClick: () => onDelete(b) },
        ]} />) : undefined}
      columns={[
        { key: "code", header: "BOM", mobile: "subtitle", lebar: 260,
          render: (b) => <b data-testid={`bom-code-${b.id}`} title={b.code && b.name && b.name !== b.code ? b.name : undefined}>{b.code || b.name}</b> },
        { key: "output_name", header: "Barang jadi", mobile: "title", lebar: 240,
          render: (b) => <span title={b.output_sku}>{b.output_name || "Barang tidak dikenal"}</span> },
        { key: "utama", header: "Dipakai", render: (b) => (b.is_primary ? "Utama" : "Cadangan") },
        { key: "bahan", header: "Bahan", align: "right", render: (b) => (b.components || []).length },
        { key: "overhead_per_unit", header: "Biaya olah per unit", align: "right", render: (b) => formatCurrency(b.overhead_per_unit || 0) },
        { key: "status", header: "Status", mobile: "badge",
          render: (b) => <StatusBadge tone={b.status === "active" ? "success" : "neutral"} label={b.status === "active" ? "Aktif" : "Tidak aktif"} /> },
      ]} />
  );
}

// ── BOM form (create/edit) ───────────────────────────────────────────────────
export function BOMFormModal({ bom, onCancel, onSave }) {
  const [outputId, setOutputId] = useState(bom?.output_product_id || "");
  const [overhead, setOverhead] = useState(bom?.overhead_per_unit ?? 0);
  const [status, setStatus] = useState(bom?.status || "active");
  const [notes] = useState(bom?.notes || "");
  const [rows, setRows] = useState(
    (bom?.components || []).map((c) => ({ material_product_id: c.material_product_id, qty_per_unit: c.qty_per_unit }))
  );
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const addRow = () => setRows((r) => [...r, { material_product_id: "", qty_per_unit: 1 }]);
  const rmRow = (i) => setRows((r) => r.filter((_, idx) => idx !== i));
  const setRow = (i, patch) => setRows((r) => r.map((x, idx) => (idx === i ? { ...x, ...patch } : x)));

  const submit = async () => {
    setErr("");
    if (!outputId) return setErr("Pilih barang jadi.");
    const comps = rows.filter((r) => r.material_product_id);
    if (comps.length === 0) return setErr("Tambahkan paling sedikit satu bahan.");
    if (comps.some((r) => !(Number(r.qty_per_unit) > 0))) return setErr("Kebutuhan tiap bahan harus lebih dari 0.");
    if (comps.some((r) => r.material_product_id === outputId)) return setErr("Bahan tidak boleh sama dengan barang jadi.");
    const ids = comps.map((r) => r.material_product_id);
    if (new Set(ids).size !== ids.length) return setErr("Ada bahan yang ditulis dua kali.");
    const payload = {
      output_product_id: outputId, overhead_per_unit: angkaKirim(overhead),
      notes, components: comps.map((r) => ({ material_product_id: r.material_product_id, qty_per_unit: Number(r.qty_per_unit) })),
    };
    if (bom?.id) payload.status = status;
    setSaving(true);
    try {
      await onSave(payload, bom?.id);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal menyimpan BOM."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onCancel} title={bom?.id ? `Ubah ${bom.code || bom.name}` : "BOM baru"} testId="prod-modal" onSubmit={submit} busy={saving} error={err}
      submitLabel="Simpan BOM" submitTestId="bom-save" cancelTestId="bom-cancel">
      <div className="grid gap-4" data-testid="bom-form">
        {/* M27 — tidak ada isian nama: sistem memberi kode "BOM {SKU} v{n}" (versi baru per barang jadi). */}
        {!bom?.id && <p className="text-fs-13 text-kn-text-2" data-testid="bom-code-info">Kode BOM dibuat sistem dari barang jadi. BOM pertama sebuah barang langsung menjadi BOM utama.</p>}
        <div>
          <span className={labelCls}>Barang jadi</span>
          <ProductSelect triggerTestId="bom-output-select" value={outputId} onSelect={(p) => setOutputId(p.id)} label="Pilih barang jadi" />
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label>
            <span className={labelCls}>Biaya olah per unit, Rp (opsional)</span>
            <input data-testid="bom-overhead-input" type={isMasked(overhead) ? "text" : "number"} readOnly={isMasked(overhead)} title={isMasked(overhead) ? PESAN_TERTUTUP : undefined} min="0" className="field" value={overhead} onChange={(e) => setOverhead(e.target.value)} />
          </label>
          {bom?.id && (
            <div>
              <span className={labelCls}>Status</span>
              <KNSelect data-testid="bom-status-select" value={status} onValueChange={setStatus}
                options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Tidak aktif" }]} className="field" />
            </div>
          )}
        </div>
        <div>
          <div className="mb-1 flex items-center justify-between gap-2">
            <span className="text-fs-13 font-semibold">Bahan untuk 1 unit barang jadi</span>
            <Button kecil icon={Plus} testId="bom-add-component" onClick={addRow}>Tambah bahan</Button>
          </div>
          <div className="grid gap-2">
            {rows.length === 0 && <p className="text-fs-13 text-kn-text-2">Belum ada bahan.</p>}
            {rows.map((r, i) => (
              <div key={i} className="flex items-center gap-2" data-testid={`bom-component-row-${i}`}>
                <div className="min-w-0 flex-1">
                  <ProductSelect triggerTestId={`bom-component-select-${i}`} value={r.material_product_id}
                    onSelect={(p) => setRow(i, { material_product_id: p.id })} label="Pilih bahan" />
                </div>
                <input data-testid={`bom-component-qty-${i}`} type="number" min="0" step="0.01" aria-label="Kebutuhan per unit"
                  className="field !w-28 shrink-0" value={r.qty_per_unit} onChange={(e) => setRow(i, { qty_per_unit: e.target.value })} placeholder="Jumlah" />
                <IconButton icon={Trash2} label="Hapus bahan" bahaya testId={`bom-component-remove-${i}`} onClick={() => rmRow(i)} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </FormModal>
  );
}
