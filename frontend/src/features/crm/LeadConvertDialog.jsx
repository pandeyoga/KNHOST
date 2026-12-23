import { useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { alasanCukup } from "./customerReassign";
import { bacaKembar } from "./CustomerDuplicateDialog";

/**
 * LeadConvertDialog — PLG-T5: konversi lead → pelanggan lewat pintu tulis pelanggan. Meminta nama toko (bawaan perusahaan
 * lead; tanpa cadangan "Pelanggan Baru"), alamat, dan kota. Server menjawab 409 `KEMUNGKINAN_KEMBAR` → daftar toko mirip +
 * kolom alasan (≥ 5 huruf) di dialog yang sama, lalu kirim ulang dengan `alasan_kembar`.
 *
 * Props: `lead` (null = tertutup) · `onClose()` · `onDone(customerId)`.
 */
export default function LeadConvertDialog({ lead, onClose, onDone }) {
  const [f, setF] = useState({ name: "", address: "", city: "", alasan: "" });
  const [kembar, setKembar] = useState(null);     // { message, kembar } bila server minta alasan
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (lead) { setF({ name: lead.company || "", address: lead.address || "", city: lead.city || "", alasan: "" }); setKembar(null); setError(""); }
  }, [lead]);
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));
  const siap = f.name.trim().length >= 2 && f.address.trim().length >= 3 && (!kembar || alasanCukup(f.alasan));

  const kirim = async () => {
    setBusy(true); setError("");
    try {
      const r = await axios.post(`${API}/crm/leads/${lead.id}/convert`, {
        name: f.name.trim(), address: f.address.trim(), city: f.city.trim(), ...(kembar ? { alasan_kembar: f.alasan.trim() } : {}),
      });
      onDone?.(r.data.customer_id);
    } catch (e) {
      const k = bacaKembar(e);
      if (k) setKembar(k); else setError(apiErrorText(e, "Gagal konversi lead."));
    } finally { setBusy(false); }
  };

  return (
    <FormModal open={!!lead} onClose={onClose} size="sm" icon={UserPlus} testId="lead-convert-dialog"
      title={`Konversi lead "${lead?.name || ""}" menjadi pelanggan`} busy={busy} error={error}
      onSubmit={() => siap && kirim()} submitDisabled={!siap} submitLabel="Konversi Sekarang" submitTestId="lead-convert-confirm">
      <p className="text-fs-12 text-kn-text-2">Pelanggan = satu toko. Isi nama toko/brand, bukan nama orangnya.</p>
      <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-name">Nama toko / brand *</label>
      <input id="lead-convert-name" data-testid="lead-convert-name" className="field mt-1 w-full" value={f.name} onChange={set("name")} />
      <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-address">Alamat toko *</label>
      <textarea id="lead-convert-address" data-testid="lead-convert-address" rows={2} className="field mt-1 w-full" value={f.address} onChange={set("address")} />
      <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-city">Kota</label>
      <input id="lead-convert-city" data-testid="lead-convert-city" className="field mt-1 w-full" value={f.city} onChange={set("city")} />
      {kembar && (
        <div className="mt-3" data-testid="lead-convert-kembar">
          <p className="text-fs-13 text-kn-text">{kembar.message}</p>
          <ul className="mt-1.5 grid gap-1">
            {kembar.kembar.map((k) => (
              <li key={k.id} className="rounded-md border border-kn-divider bg-kn-neutral-soft px-2.5 py-1.5 text-fs-12">
                <b>{k.name}</b>{k.code ? ` · ${k.code}` : ""} · {k.city || "kota belum diisi"} — {k.entity_name || "PT lain"}, dipegang {k.assigned_sales_name || "belum ada sales"}
              </li>
            ))}
          </ul>
          <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-alasan">Alasan sebagai toko berbeda *</label>
          <textarea id="lead-convert-alasan" data-testid="lead-convert-alasan" rows={2} className="field mt-1 w-full"
            value={f.alasan} onChange={set("alasan")} placeholder="mis. cabang lain, beda pemilik" />
        </div>
      )}
    </FormModal>
  );
}
