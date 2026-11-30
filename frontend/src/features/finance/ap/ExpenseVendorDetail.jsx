/**
 * ExpenseVendorDetail (G4-C VB-1) — rincian satu pemasok non-produk: profil, rekening, dan ringkasan hutang biaya per PT
 * (bila server mengirimnya — izin lihat tagihan biaya). Tanpa PO, GRN, retur, scorecard, dan tanpa rekening koran
 * sendiri: kartu pemasok gabungan menyusul (konflik 1, paket kartu bagian 2).
 * Aksi: Ubah (`vendor_biaya.update`), Nonaktifkan (`vendor_biaya.delete`) / Aktifkan kembali (`vendor_biaya.update`).
 */
import { Building2, Pencil, Power } from "lucide-react";
import { can } from "../../../config/roles";
import { formatCurrency } from "../../../utils/formatters";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { entityShortById } from "../../../utils/entityLabel";
import EmptyState from "../../../components/EmptyState";
import { bankSummary } from "../../purchasing/SupplierBankFields";

function Fakta({ label, children, testId }) {
  return (
    <div className="min-w-0">
      <dt className="text-fs-11 font-semibold uppercase text-kn-text-2">{label}</dt>
      <dd className="truncate text-fs-13" data-testid={testId}>{children || "—"}</dd>
    </div>
  );
}

export default function ExpenseVendorDetail({ vendor, loading, error, onRetry, currentUser, onEdit, onToggle, extra = null }) {
  const perms = currentUser?.permissions;
  const { entities } = useEntityScope();
  if (!vendor) {
    return <EmptyState kind={error ? "error" : "loading"} what="pemasok" error={error || null} onRetry={onRetry}
      testId="expense-vendor-detail-state" />;
  }
  const aktif = vendor.status !== "inactive";
  const perPt = Array.isArray(vendor.per_pt) ? vendor.per_pt : null;
  return (
    <div className="grid gap-3 p-4" data-testid="expense-vendor-detail">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-fs-12 text-kn-text-2">{vendor.code} · pemasok non-produk</p>
          <h3 className="text-fs-16 font-bold" data-testid="expense-vendor-detail-name">{vendor.name}</h3>
          <p className="mt-0.5 flex items-center gap-1 text-fs-12 text-kn-text-2"><Building2 size={12} aria-hidden="true" />
            Dipakai semua PT; tagihannya per PT.</p>
        </div>
        <div className="flex gap-2">
          {extra}
          {can(perms, "vendor_biaya", "update") && (
            <button type="button" className="secondary-button btn-sm" data-testid="expense-vendor-edit" onClick={onEdit}>
              <Pencil size={13} aria-hidden="true" /> Ubah</button>
          )}
          {(aktif ? can(perms, "vendor_biaya", "delete") : can(perms, "vendor_biaya", "update")) && (
            <button type="button" className="secondary-button btn-sm" data-testid="expense-vendor-toggle" onClick={onToggle}>
              <Power size={13} aria-hidden="true" /> {aktif ? "Nonaktifkan" : "Aktifkan kembali"}</button>
          )}
        </div>
      </div>
      <dl className="grid gap-2 sm:grid-cols-3">
        <Fakta label="Jenis jasa" testId="expense-vendor-detail-jenis">{vendor.goods_type}</Fakta>
        <Fakta label="Akun beban bawaan" testId="expense-vendor-detail-akun">{vendor.default_expense_account_code}</Fakta>
        <Fakta label="Termin">{vendor.payment_term_code}</Fakta>
        <Fakta label="NPWP">{vendor.npwp}</Fakta>
        <Fakta label="Kontak">{[vendor.pic_name, vendor.phone].filter(Boolean).join(" · ")}</Fakta>
        <Fakta label="Status">{aktif ? "Aktif" : "Nonaktif"}</Fakta>
        <Fakta label="Rekening">{bankSummary ? bankSummary(vendor.bank) : ""}</Fakta>
        <Fakta label="Kota">{vendor.city}</Fakta>
        <Fakta label="Catatan">{vendor.notes}</Fakta>
      </dl>
      {perPt && (
        <div className="table-wrap">
          <table className="data-table" data-testid="expense-vendor-per-pt">
            <thead><tr><th>PT</th><th className="text-right">Tagihan terbuka</th><th className="text-right">Sisa hutang biaya</th></tr></thead>
            <tbody>
              {perPt.length ? perPt.map((r) => (
                <tr key={r.entity_id}><td>{entityShortById(entities, r.entity_id, "PT tanpa nama")}</td>
                  <td className="text-right tabular-nums">{r.bill_count}</td>
                  <td className="text-right font-semibold tabular-nums">{formatCurrency(r.outstanding)}</td></tr>
              )) : <tr><td colSpan={3} className="text-kn-text-2">Belum ada tagihan biaya yang belum lunas.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
