/** TransferCreateForm — isi jendela "Buat transfer" (gudang, barang per roll, catatan); tombol simpannya milik FormModal. */
import { X } from "lucide-react";
import { IconButton } from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import RollPicker, { dualLen } from "../../../components/RollPicker";
import TransferSoPicker from "./TransferSoPicker";
import ProductSelect from "../../../components/ProductSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";

export default function TransferCreateForm({
  formData, setFormData, newItem, setNewItem, products = [], onProductPicked, warehouses = [], onAddItem, onAddItems, onRemoveItem,
}) {
  const gudang = [{ value: "", label: "Pilih gudang" }, ...warehouses.map((wh) => ({ value: wh.id, label: `${wh.name} (${wh.code})` }))];
  const asal = formData.source_warehouse_id;
  return (
    <div data-testid="create-transfer-form" className="grid gap-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-fs-13 font-semibold">Gudang asal *</label>
          <KNSelect data-testid="source-warehouse-select" value={asal} className="field w-full" placeholder="Pilih gudang" options={gudang}
            onValueChange={(v) => setFormData({ ...formData, source_warehouse_id: v })} />
        </div>
        <div>
          <label className="mb-1 block text-fs-13 font-semibold">Gudang tujuan *</label>
          <KNSelect data-testid="dest-warehouse-select" value={formData.dest_warehouse_id} className="field w-full" placeholder="Pilih gudang" options={gudang}
            onValueChange={(v) => setFormData({ ...formData, dest_warehouse_id: v })} />
          {formData.dest_warehouse_id && formData.dest_warehouse_id === asal && (
            <p data-testid="transfer-same-warehouse" className="mt-1 text-fs-13 text-kn-danger-text">Gudang tujuan harus berbeda dari gudang asal.</p>
          )}
        </div>
      </div>

      <TransferSoPicker sourceWarehouseId={asal} soId={formData.sales_order_id || ""}
        onSoChange={(v) => setFormData({ ...formData, sales_order_id: v })} onAddRolls={onAddItems} />

      {/* Aturan gudang: tidak ada jumlah/satuan yang diketik. Petugas memilih roll di gudang asal; satuannya ikut barangnya. */}
      <div className="grid gap-3">
        <h4 className="font-bold">Barang *</h4>
        <ProductSelect triggerTestId="item-product-select" value={newItem.product_id} disabled={!asal}
          label={asal ? "Pilih barang" : "Pilih gudang asal dahulu"}
          onSelect={(p) => { onProductPicked?.(p); setNewItem({ ...newItem, product_id: p.id }); }} />
        {!asal && (
          <p data-testid="item-picker-need-source" className="text-fs-13 text-kn-text-2">Pilih gudang asal dahulu untuk melihat roll yang tersedia.</p>
        )}
        {asal && newItem.product_id && (
          <div data-testid="transfer-roll-picker">
            <RollPicker showDual
              key={`${newItem.product_id}-${asal}`}
              productId={newItem.product_id}
              warehouseId={asal}
              entityId="all"
              baseUnit={(products.find((p) => p.id === newItem.product_id) || {}).base_unit || "meter"}
              confirmLabel="Tambahkan roll terpilih"
              onConfirm={(lines, snapshot, totalQty, meta) => onAddItem({
                product_id: newItem.product_id,
                roll_ids: lines.map((l) => l.roll_id),
                rolls: snapshot,
                qty: totalQty,
                unit: meta?.unit || "meter",
              })}
            />
          </div>
        )}
        {formData.items.length > 0 && (
          <ResponsiveTable testId="transfer-form-items" rows={formData.items.map((item, i) => ({ ...item, i, product: products.find((p) => p.id === item.product_id) }))}
            rowKey="i" rowTestId={(it) => `item-row-${it.i}`}
            actions={(it) => <IconButton kecil icon={X} testId={`remove-item-${it.i}`} label="Hapus barang ini" onClick={() => onRemoveItem(it.i)} />}
            columns={[
              { key: "product", header: "Barang", mobile: "title", render: (it) => <span title={it.product?.sku}>{it.product?.name || it.product?.sku || "Barang"}</span> },
              { key: "rolls", header: "Roll", wrap: true, mobileWrap: true, render: (it) => <span data-testid={`item-rolls-${it.i}`}>{(it.rolls || []).length} roll: {(it.rolls || []).map((r) => r.roll_no).join(", ")}</span> },
              { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (it) => <span data-testid={`item-dual-${it.i}`}>{dualLen(it.qty, it.unit)}</span> },
            ]} />
        )}
      </div>

      <div>
        <label className="mb-1 block text-fs-13 font-semibold">Catatan, boleh kosong</label>
        <textarea data-testid="transfer-notes-input" value={formData.notes} rows="2" className="field w-full"
          onChange={(e) => setFormData({ ...formData, notes: e.target.value })} />
      </div>
    </div>
  );
}
