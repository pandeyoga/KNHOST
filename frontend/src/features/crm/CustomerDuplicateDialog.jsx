import { useEffect, useState } from "react";
import { Copy } from "lucide-react";
import FormModal from "../../components/FormModal";
import { ALASAN_MIN_HURUF, alasanCukup, hitungHuruf } from "./customerReassign";

/** Kode galat server (409) yang membuka dialog ini — `customer_write_service.periksa_kembar`. */
export const KODE_KEMBAR = "KEMUNGKINAN_KEMBAR";
const SEBAB = { hp: "No. HP", npwp: "NPWP", nama_kota: "nama toko & kota" };

/** `{message, kembar}` bila galat axios = 409 KEMUNGKINAN_KEMBAR; selain itu null (tampil sebagai galat biasa). */
export function bacaKembar(e) {
  const d = e?.response?.data?.detail;
  if (e?.response?.status !== 409 || !d || d.code !== KODE_KEMBAR) return null;
  return { message: d.message || "", kembar: Array.isArray(d.kembar) ? d.kembar : [] };
}

/**
 * CustomerDuplicateDialog — PLG-T4: pop-up baku (`FormModal`) saat server menjawab 409 `KEMUNGKINAN_KEMBAR`.
 * Menampilkan pelanggan yang mungkin sama (nama, kota, "Terdaftar di {PT}, dipegang {sales}", sebab cocok — tanpa angka
 * uang) dan kotak alasan ≥ 5 huruf (dihitung sama dengan server). "Simpan dengan alasan" memanggil `onConfirm(alasan)`;
 * pemanggil menyimpan ulang dengan `alasan_kembar`. `KEMBAR_DITOLAK` TIDAK lewat sini (galat biasa di form).
 *
 * Props: `open` · `message` (kalimat server) · `kembar` (baris `cari_kembar`) · `entityId` (PT form: baris PT lain mendapat
 * petunjuk "minta Admin Sales memindahkan PT-nya", spec §6.4) · `busy` · `error` · `onCancel` · `onConfirm(alasan)`.
 */
export default function CustomerDuplicateDialog({ open, message, kembar = [], entityId = "", busy = false, error = "", onCancel, onConfirm }) {
  const [alasan, setAlasan] = useState("");
  useEffect(() => { if (open) setAlasan(""); }, [open]);
  const cukup = alasanCukup(alasan);
  const huruf = hitungHuruf(alasan);

  return (
    <FormModal open={open} onClose={onCancel} size="sm" icon={Copy} testId="customer-duplicate-dialog"
      title="Mungkin toko ini sudah terdaftar" busy={busy} error={error}
      onSubmit={() => cukup && onConfirm?.(alasan.trim())} submitDisabled={!cukup}
      submitLabel="Simpan dengan alasan" submitTestId="customer-duplicate-submit">
      <p className="text-fs-13 text-kn-text" data-testid="customer-duplicate-message">{message}</p>
      <ul className="mt-2.5 grid gap-1.5" data-testid="customer-duplicate-list">
        {kembar.map((k) => (
          <li key={k.id} data-testid={`customer-duplicate-row-${k.id}`}
            className="rounded-md border border-kn-divider bg-kn-neutral-soft px-2.5 py-2 text-fs-12 text-kn-text">
            <p><b>{k.name}</b>{k.code ? ` · ${k.code}` : ""} · {k.city || "kota belum diisi"}</p>
            <p data-testid={`customer-duplicate-owner-${k.id}`}>
              Terdaftar di {k.entity_name || "PT lain"}, dipegang {k.assigned_sales_name || "belum ada sales"}
            </p>
            {entityId && k.entity_id && k.entity_id !== entityId && (
              <p data-testid={`customer-duplicate-xpt-${k.id}`} className="font-semibold text-kn-warning-text">
                Toko ini sudah ada di {k.entity_name || "PT lain"}. Bila toko yang sama, minta Admin Sales memindahkan PT-nya — jangan buat catatan baru.
              </p>
            )}
            <p className="text-fs-12 text-kn-text-2">Sama: {(k.sebab || []).map((s) => SEBAB[s] || s).join(", ")}</p>
          </li>
        ))}
      </ul>
      <label className="mt-3 block text-fs-12 font-semibold text-kn-text" htmlFor="customer-duplicate-reason">
        Alasan menyimpan sebagai toko berbeda<span className="text-kn-danger-text"> *</span>
      </label>
      <textarea id="customer-duplicate-reason" data-testid="customer-duplicate-reason" rows={2} className="field mt-1 w-full"
        value={alasan} onChange={(e) => setAlasan(e.target.value)} placeholder="mis. cabang lain, beda pemilik" />
      <p className={`mt-0.5 text-fs-12 ${cukup ? "text-kn-success-text" : "text-kn-text-2"}`} data-testid="customer-duplicate-hint">
        {cukup ? "Alasan sudah memadai." : `Minimal ${ALASAN_MIN_HURUF} huruf (kini ${huruf}).`}
      </p>
    </FormModal>
  );
}
