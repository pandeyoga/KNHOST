import { useState } from "react";
import { UserCog } from "lucide-react";
import FormModal from "../../components/FormModal";
import { useEntityScope } from "../../context/EntityScopeContext";
import { apiErrorText } from "../../utils/apiError";
import { entityShortById } from "../../utils/entityLabel";
import SalesTujuanFields from "../crm/SalesTujuanFields";
import {
  CONTOH_ALASAN, TEKS_ALASAN_WAJIB, TEKS_GAGAL_PINDAH, TEKS_PILIH_SALES, alasanCukup, reassignCustomer, teksDampakPt, teksDampakSales,
} from "../crm/customerReassign";

/**
 * AssignSalesDialog — tetapkan sales penanggung jawab pelanggan DI MEJA (Meja gelombang 2, Task 8).
 * customer: { id, name, assigned_sales_id?, entity_id? }. Pemanggil hanya memasangnya bila pengguna memegang
 * `sales_force.assign` (izin server `POST /customers/{id}/reassign`). Pilih tujuan lewat `SalesTujuanFields` (`GET /sales-users`, ikut PT pelanggan; toko lama tanpa PT → semua sales).
 * Sakelar "Pindah ke PT lain" (PLB-T7): PT tujuan wajib dipilih (selain PT asal), daftar sales dimuat ulang untuk PT itu,
 * `to_entity_id` ikut dikirim, dan teks dampak KP-5 tampil. Teks dampak pindah sales selalu tampil.
 * Pilihan sales wajib; alasan wajib ≥ 5 huruf (PLG-T2, sama dengan server & kartu pelanggan): tombol "Tetapkan" mati
 * dengan petunjuk `TEKS_ALASAN_WAJIB` sampai alasannya cukup. Galat tampil di dalam pop-up (`<testId>-error`);
 * sukses → `onDone(pesan)`.
 */
export default function AssignSalesDialog({ customer, onClose, onDone, testId = "assign-sales-dialog" }) {
  const { entities } = useEntityScope();
  const [pindahPt, setPindahPt] = useState(false);
  const [tujuan, setTujuan] = useState({ entityId: "", salesId: "", salesName: "" });
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const alasanOk = alasanCukup(reason);
  const ptAsal = entityShortById(entities, customer?.entity_id, "PT asal");
  const ptTujuan = entityShortById(entities, tujuan.entityId, "PT tujuan");
  const ubahSakelar = (nyala) => { setPindahPt(nyala); setTujuan({ entityId: "", salesId: "", salesName: "" }); setErr(""); };
  const kirim = async () => {
    if (busy) return;
    if (!alasanOk) { setErr(TEKS_ALASAN_WAJIB); return; }
    if (!tujuan.salesId) { setErr(TEKS_PILIH_SALES); return; }
    setBusy(true); setErr("");
    try {
      await reassignCustomer(customer.id, { assigned_sales_id: tujuan.salesId, reason: reason.trim(),
        to_entity_id: pindahPt ? tujuan.entityId : "" });
      onDone?.(`${customer.name || "Pelanggan"} ditetapkan ke ${tujuan.salesName || "sales baru"}.`);
    } catch (e) { setErr(apiErrorText(e, TEKS_GAGAL_PINDAH)); }
    finally { setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} size="sm" icon={UserCog} title="Tetapkan sales"
      subtitle={customer?.name || ""} testId={testId} busy={busy} error={err}
      submitLabel={busy ? "Menyimpan…" : "Tetapkan"} submitDisabled={!alasanOk || (pindahPt && !tujuan.entityId)} onSubmit={kirim}>
      <div className="space-y-3">
        <label className="flex cursor-pointer items-center gap-2 text-fs-13">
          <input type="checkbox" role="switch" data-testid="assign-sales-pindah-pt" checked={pindahPt}
            onChange={(e) => ubahSakelar(e.target.checked)} />
          Pindah ke PT lain
        </label>
        <SalesTujuanFields asalEntityId={customer?.entity_id || ""} pilihPt={pindahPt} ptWajib={pindahPt}
          value={tujuan} onChange={setTujuan} excludeSalesId={customer?.assigned_sales_id || ""}
          testId="assign-tujuan" salesTestId="assign-sales-select" onError={setErr} />
        <p data-testid="assign-sales-impact" className="rounded-md bg-kn-surface-2 px-3 py-2 text-fs-12 text-kn-text-2">
          {teksDampakSales(customer?.assigned_sales_name)}
          {pindahPt && tujuan.entityId ? ` ${teksDampakPt(ptTujuan, ptAsal)}` : ""}
        </p>
        <div>
          <label className="mb-1 block text-fs-12 font-medium text-kn-text-2" htmlFor={`${testId}-alasan`}>Alasan pindah</label>
          <input id={`${testId}-alasan`} data-testid="assign-sales-reason" value={reason} onChange={(e) => setReason(e.target.value)}
            className="field" placeholder={CONTOH_ALASAN} />
          {!alasanOk && <p data-testid="assign-sales-reason-hint" className="mt-1 text-fs-12 text-kn-text-2">{TEKS_ALASAN_WAJIB}</p>}
        </div>
      </div>
    </FormModal>
  );
}
