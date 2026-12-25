import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import Button from "@/components/Button";
import ErrorNotice from "@/components/ErrorNotice";
import DecimalInput from "../../../components/DecimalInput";
import { formatCurrency } from "../../../utils/formatters";
import { customerOptionLabel } from "./priceApprovalText";

/**
 * Form ajukan / edit pengajuan harga khusus.
 * Named export (komponen). State diangkat ke parent (PriceApprovals.jsx).
 */
export function PriceApprovalForm({
  editId,
  form,
  setForm,
  formErr,
  busyId,
  toko,
  barang,
  onClose,
  onSubmit,
}) {
  // Kartu dan judulnya dari FormModal; tombolnya di sini karena ada dua aksi ("Simpan draf" dan "Ajukan").
  const selectedProduct = barang?.price != null ? barang : null;

  return (
    <section data-testid="price-approvals-form">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="field-label">Pelanggan *</span>
          <input data-testid="price-approvals-customer" className="field w-full" disabled value={customerOptionLabel(toko)} />
        </label>
        <label className="block">
          <span className="field-label">Barang *</span>
          <input data-testid="price-approvals-product" className="field w-full" disabled value={[barang?.name, barang?.sku && `(${barang.sku})`].filter(Boolean).join(" ")} />
        </label>
        <label className="block">
          <span className="field-label">Harga khusus per satuan *{selectedProduct ? ` (harga normal ${formatCurrency(selectedProduct.price)})` : ""}</span>
          <MoneyInput
            testId="price-approvals-price"
            className="field w-full tabular-nums"
            placeholder="Contoh: 150.000"
            value={form.requested_price}
            onChange={(v) => setForm({ ...form, requested_price: v })}
          />
        </label>
        <label className="block">
          <span className="field-label">Jumlah paling sedikit</span>
          <DecimalInput
            data-testid="price-approvals-minqty" min="0" className="field w-full tabular-nums"
            placeholder="0"
            value={form.min_quantity}
            onChange={(v) => setForm({ ...form, min_quantity: v })}
          />
        </label>
        <label className="block">
          <span className="field-label">Berlaku sampai (opsional)</span>
          <KNDatePicker
            data-testid="price-approvals-validuntil"
            value={form.valid_until}
            onChange={(v) => setForm({ ...form, valid_until: v })}
          />
        </label>
        <label className="block sm:col-span-2">
          <span className="field-label">Alasan</span>
          <textarea
            data-testid="price-approvals-reason"
            className="textarea w-full" rows={2}
            placeholder="Alasan harga ini diminta"
            value={form.reason}
            onChange={(e) => setForm({ ...form, reason: e.target.value })}
          />
        </label>
      </div>
      <ErrorNotice message={formErr} testId="price-approvals-form-error" />
      {/* Audit UI 24 Okt (002) — kaki standar modal: Batal kiri, aksi kanan; tombol utama biru (dulu ungu). */}
      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        <Button testId="price-approvals-cancel" disabled={busyId === "form"} onClick={onClose}>Batal</Button>
        <Button jenis={editId ? "utama" : "biasa"} testId="price-approvals-save" disabled={busyId === "form"} onClick={() => onSubmit(false)}>
          {editId ? "Simpan perubahan" : "Simpan draf"}
        </Button>
        {!editId && <Button jenis="utama" testId="price-approvals-save-submit" disabled={busyId === "form"} onClick={() => onSubmit(true)}>Ajukan</Button>}
      </div>
    </section>
  );
}
