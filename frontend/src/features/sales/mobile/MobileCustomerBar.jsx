import { useEffect, useState } from "react";
import { ChevronDown, ShieldAlert, ShieldCheck, UserRound } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import CreditOverrideRequest from "../../pos/CreditOverrideRequest";
import DetailPopup from "../../../components/DetailPopup";
import MobileTokoPicker from "./MobileTokoPicker";

/**
 * Trial 22 Okt 2026 (E2/E3, permintaan pemilik) — HP Sales memilih PELANGGAN DULU, seperti POS desktop
 * (`pos-customer-select`). Dulu pelanggan baru dipilih di langkah 1 checkout: harga pelanggan/harga khusus dan status
 * kredit baru terlihat di akhir. Kini dipilih di atas katalog: katalog langsung memakai harga pelanggan, dan pelanggan
 * yang kreditnya lewat batas / diblokir langsung ditandai TIDAK BISA MEMBELI (kecuali izin kredit disetujui Manajer).
 */
export function useCreditStatus(customerId, amount = 0) {
  const [credit, setCredit] = useState(null);
  useEffect(() => {
    if (!customerId) { setCredit(null); return undefined; }
    let alive = true;
    const t = setTimeout(() => {
      axios.get(`${API}/customers/${customerId}/credit-status`, { params: { amount: Number(amount) || 0 } })
        .then((r) => { if (alive) setCredit(r.data); }).catch(() => { if (alive) setCredit(null); });
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [customerId, amount]);
  return credit;
}

// PLB-T4 — daftar pelanggan dicari di server (`TokoPicker`: pemegang, belanja terakhir, baris terkunci); `customers` lama
// tidak dipakai lagi (dulu disaring di klien dan dipotong 80). `entityId` = PT pesanan ("all"/kosong = semua PT pengguna).
export default function MobileCustomerBar({ selectedCustomer, onSelect, amount = 0, entityId = "" }) {
  const [open, setOpen] = useState(false);
  const credit = useCreditStatus(selectedCustomer?.id, amount);
  // CR-T3 — hasil akhir satu mesin gerbang kredit (izin kredit / bayar penuh dulu sudah dihitung server)
  const blocked = credit?.gate ? ["tahan", "tolak"].includes(credit.gate.result) : (!!credit?.blocked && !credit?.has_approved_override);
  const chip = !credit ? null : blocked
    ? { cls: "bg-kn-danger-soft text-kn-danger-text", text: "Kredit ditahan", Icon: ShieldAlert }
    : credit.has_approved_override ? { cls: "bg-kn-success-soft text-kn-success-text", text: "Izin kredit disetujui", Icon: ShieldCheck }
      : credit.level === "warning" ? { cls: "bg-kn-warning-soft text-kn-warning-text", text: "Kredit hampir habis", Icon: ShieldAlert }
        : { cls: "bg-kn-success-soft text-kn-success-text", text: "Kredit aman", Icon: ShieldCheck };
  return (
    <div data-testid="m-customer-bar" className="mt-2">
      <button type="button" data-testid="m-customer-pick" onClick={() => setOpen(true)}
        className="flex min-h-touch w-full items-center gap-2 rounded-lg border border-kn-divider-strong bg-kn-surface px-3 py-1.5 text-left">
        <UserRound size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span data-testid="m-customer-name" className="block truncate text-fs-14 font-semibold text-kn-text">
            {selectedCustomer ? `${selectedCustomer.name}${selectedCustomer.city ? ` · ${selectedCustomer.city}` : ""}` : "Pilih pelanggan"}
          </span>
        </span>
        {chip && (
          <span data-testid="m-customer-credit" className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-fs-12 font-bold ${chip.cls}`}>
            <chip.Icon size={11} /> {chip.text}
          </span>
        )}
        <ChevronDown size={15} className="shrink-0 text-kn-text-2" />
      </button>
      {blocked && (
        <div data-testid="m-customer-blocked" className="mt-2 rounded-lg bg-kn-danger-soft px-3 py-2 text-fs-14 text-kn-danger-text">
          <b>Pelanggan ini belum bisa membeli secara kredit.</b> {(credit.reasons || []).join(" ") || "Kreditnya melewati batas atau ditahan."}
          {" "}Pesanan baru bisa dibuat sesudah izin kredit disetujui, atau bila dibayar penuh sebelum dikirim.
          <div className="mt-1.5"><CreditOverrideRequest customer={selectedCustomer} amount={amount} /></div>
        </div>
      )}
      {open && (
        <DetailPopup open title="Pilih pelanggan" testId="m-customer-sheet" onClose={() => setOpen(false)}>
          <MobileTokoPicker entityId={entityId} testId="m-customer-picker" onPick={(row) => { onSelect?.(row); setOpen(false); }} />
        </DetailPopup>
      )}
    </div>
  );
}
