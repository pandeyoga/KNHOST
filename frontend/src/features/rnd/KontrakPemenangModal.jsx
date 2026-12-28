/**
 * KontrakPemenangModal (T-31) — kontrak harga pemenang yang barangnya tidak lahir bersamanya (handfeel, spesifikasi ditolak), atau yang gagal
 * dibuat. Pemasok dan harganya dari keputusannya; yang ditanya hanya masa berlakunya, wajib bila yang lama sudah lewat.
 */
import { useState } from "react";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";

export default function KontrakPemenangModal({ sample, busy, error, onClose, onConfirm }) {
  const dec = sample.decision || {}, semula = dec.contract_pending?.valid_to || "";
  const lewat = Boolean(semula) && semula < todayWib();
  const [sampai, setSampai] = useState(lewat ? "" : semula);
  return (
    <FormModal open onClose={onClose} size="sm" testId="sample-contract-modal" busy={busy} error={error} title="Buat kontrak harga"
      subtitle={[dec.supplier_name, dec.price != null && formatCurrency(dec.price)].filter(Boolean).join(", ")}
      onSubmit={() => onConfirm({ valid_to: sampai })} submitDisabled={lewat && !sampai} submitLabel="Buat kontrak" submitTestId="sample-contract-confirm">
      {lewat && <p className="notice-bar warning mb-3" data-testid="sample-contract-lewat"><span>Masa berlaku yang diisi saat memilih pemenang sudah lewat ({formatDate(semula)}).</span></p>}
      <span className="field-label">Berlaku sampai{lewat ? " *" : ""}</span>
      <KNDatePicker data-testid="sample-contract-valid-to" value={sampai} min={todayWib()} onChange={(v) => setSampai(v || "")} placeholder={lewat ? "Pilih tanggal baru" : "Kosong = tanpa batas"} />
      <p className="mt-2 text-fs-12 text-kn-text-2">Bila barangnya dibuat belakangan dari spesifikasi ini, kontraknya otomatis terhubung ke barang itu.</p>
    </FormModal>
  );
}
