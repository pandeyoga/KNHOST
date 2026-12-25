import { useState } from "react";
import { UserPlus } from "lucide-react";
import FormModal from "../../components/FormModal";
import LocationFields, { locationIncomplete } from "../../components/LocationFields";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { useSaatBuka } from "../../hooks/useSaatBuka";
import { alasanCukup } from "./customerReassign";
import { bacaKembar } from "./CustomerDuplicateDialog";

/**
 * LeadConvertDialog — PLG-T5: konversi prospek → pelanggan lewat pintu tulis pelanggan. SATU dialog untuk komputer & HP
 * (G1-C; dulu HP mengirim data kosong sehingga selalu ditolak). Meminta nama toko (bawaan perusahaan prospek; tanpa
 * cadangan "Pelanggan Baru"), PIC, nomor HP, dan kota; alamat jalan boleh menyusul (keputusan S2). Server menjawab 409
 * `KEMUNGKINAN_KEMBAR` → daftar toko mirip + kolom alasan (≥ 5 huruf) di dialog yang sama, lalu kirim ulang dengan
 * `alasan_kembar`.
 *
 * Props: `lead` (null = tertutup) · `onClose()` · `onDone(customerId, namaToko)` · `touch` = isian ukuran jari (HP).
 */
const KOSONG = { name: "", pic_name: "", phone: "", address: "", alasan: "" };
const LOKASI = ["country", "country_code", "province", "province_code", "city", "city_code"];

export default function LeadConvertDialog({ lead, onClose, onDone, touch = false }) {
  const kelas = `field mt-1 w-full${touch ? " field-touch" : ""}`;
  const [f, setF] = useState(KOSONG);
  const [loc, setLoc] = useState({});
  const [kembar, setKembar] = useState(null);     // { message, kembar } bila server minta alasan
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useSaatBuka(lead?.id, () => {
    setF({ ...KOSONG, name: lead.company || "", pic_name: lead.name || "", phone: lead.phone || "", address: lead.address || "" });
    setLoc(Object.fromEntries(LOKASI.filter((k) => lead[k]).map((k) => [k, lead[k]])));
    setKembar(null); setError("");
  });
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));
  const siap = f.name.trim().length >= 2 && f.pic_name.trim() && f.phone.trim() && !locationIncomplete(loc, { sampaiKota: true })
    && (!kembar || alasanCukup(f.alasan));

  const kirim = async () => {
    setBusy(true); setError("");
    try {
      const r = await axios.post(`${API}/crm/leads/${lead.id}/convert`, {
        name: f.name.trim(), pic_name: f.pic_name.trim(), phone: f.phone.trim(), address: f.address.trim(),
        ...Object.fromEntries(LOKASI.filter((k) => loc[k]).map((k) => [k, loc[k]])),
        ...(kembar ? { alasan_kembar: f.alasan.trim() } : {}),
      });
      onDone?.(r.data.customer_id, f.name.trim());
    } catch (e) {
      const k = bacaKembar(e);
      if (k) setKembar(k); else setError(apiErrorText(e, "Gagal menjadikan pelanggan."));
    } finally { setBusy(false); }
  };

  return (
    <FormModal open={!!lead} onClose={onClose} size="sm" icon={UserPlus} testId="lead-convert-dialog"
      title={`Jadikan "${lead?.name || ""}" pelanggan`} busy={busy} error={error}
      onSubmit={() => siap && kirim()} submitDisabled={!siap} submitLabel="Jadikan pelanggan" submitTestId="lead-convert-confirm">
      <p className="text-fs-12 text-kn-text-2">Pelanggan = satu toko. Isi nama toko/brand, bukan nama orangnya.</p>
      <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-name">Nama toko / brand *</label>
      <input id="lead-convert-name" data-testid="lead-convert-name" className={kelas} value={f.name} onChange={set("name")} />
      <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-pic">Nama PIC (orang yang dihubungi) *</label>
      <input id="lead-convert-pic" data-testid="lead-convert-pic" className={kelas} value={f.pic_name} onChange={set("pic_name")} />
      <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-phone">Nomor HP / WhatsApp *</label>
      <input id="lead-convert-phone" data-testid="lead-convert-phone" className={kelas} inputMode="tel" value={f.phone} onChange={set("phone")} />
      <div className="mt-2">
        <LocationFields testId="lead-convert-loc" sampaiKota compact touch={touch} value={loc} onChange={(patch) => setLoc((p) => ({ ...p, ...patch }))} />
      </div>
      <label className="mt-2 block text-fs-12 font-semibold" htmlFor="lead-convert-address">Alamat jalan (boleh menyusul)</label>
      <textarea id="lead-convert-address" data-testid="lead-convert-address" rows={2} className={kelas} value={f.address} onChange={set("address")} />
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
          <textarea id="lead-convert-alasan" data-testid="lead-convert-alasan" rows={2} className={kelas}
            value={f.alasan} onChange={set("alasan")} placeholder="mis. cabang lain, beda pemilik" />
        </div>
      )}
    </FormModal>
  );
}
