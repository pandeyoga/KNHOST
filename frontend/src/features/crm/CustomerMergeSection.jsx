import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import { Kotak } from "../../components/Kotak";
import { apiErrorText } from "../../utils/apiError";
import { money } from "./crmUtils";
import PelangganSelect from "./picker/PelangganSelect";

// P18 MASTER-05 / COMM-01 — gabung pelanggan DUPLIKAT ke pelanggan ini (admin; izin customer.delete).
// PLG-T12 — pratinjau: titipan yang ikut pindah, bentrok (milik target dipakai), hambatan (`hambatan`, gabung ditolak).
export default function CustomerMergeSection({ customer, onDone, onError }) {
  const [src, setSrc] = useState("");
  const [preview, setPreview] = useState(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  async function pick(c) {
    const v = c?.id || "";
    setSrc(""); setPreview(null);
    if (!v) return;
    if (v === customer.id) { onError?.("Pelanggan ini adalah pelanggan tujuan. Pilih pelanggan duplikatnya."); return; }
    if (c.status === "merged") { onError?.(`${c.name} sudah digabung ke pelanggan lain.`); return; }
    setSrc(v);
    try {
      const r = await axios.get(`${API}/customers/${customer.id}/merge-preview`, { params: { source_id: v } });
      setPreview(r.data);
    } catch (e) { onError?.(apiErrorText(e, "Pratinjau gabung belum bisa dimuat.")); }
  }

  async function merge() {
    setBusy(true);
    try {
      const r = await axios.post(`${API}/customers/${customer.id}/merge`, { data: { source_id: src, reason } });
      onDone?.(`${r.data.total_moved} dokumen dipindahkan ke ${customer.name}. Pelanggan duplikat ditandai sudah digabung.`);
      setSrc(""); setPreview(null); setReason("");
    } catch (e) { onError?.(apiErrorText(e, "Pelanggan gagal digabung.")); }
    finally { setBusy(false); }
  }

  return (
    <Kotak testId="customer-merge-section" judul="Gabung pelanggan duplikat" className="mt-3" kelasIsi="space-y-3">
        <PelangganSelect testId="customer-merge-source" value={src} label="Pilih pelanggan duplikat" onSelect={pick} />
        {preview && (
          <div className="text-fs-13" data-testid="customer-merge-preview">
            <p><b>{preview.total}</b> dokumen akan dipindah{Object.keys(preview.references || {}).length > 0 ? `: ${Object.entries(preview.references).map(([k, v]) => `${k} ${v}`).join(", ")}` : ""}</p>
            {Object.keys(preview.titipan || {}).length > 0 && (
              <div className="mt-1" data-testid="customer-merge-titipan">
                Titipan pelanggan ikut pindah: {money(Object.values(preview.titipan).reduce((a, v) => a + Number(v || 0), 0))}
              </div>
            )}
            {(preview.bentrok || []).map((b) => (
              <div key={`${b.koleksi}:${b.kunci}`} className="mt-1 text-kn-warning-text" data-testid="customer-merge-bentrok">{b.pesan}</div>
            ))}
            {!preview.can_merge && (
              <div className="mt-1 text-kn-danger-text" data-testid="customer-merge-conflict">
                {(preview.hambatan?.length ? preview.hambatan : [`Harga khusus bentrok: ${(preview.price_conflicts || []).join(", ")}`])
                  .map((m) => <div key={m}>{m}</div>)}
              </div>
            )}
          </div>
        )}
        {preview?.can_merge && (
          <div className="flex max-w-xl flex-col items-start gap-2">
            <label className="block w-full"><span className="field-label">Alasan penggabungan (wajib)</span>
              <input className="field w-full" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="customer-merge-reason" /></label>
            <Button jenis="utama" sibuk={busy} disabled={reason.trim().length < 5} onClick={merge} testId="customer-merge-submit">Gabungkan</Button>
          </div>
        )}
    </Kotak>
  );
}
