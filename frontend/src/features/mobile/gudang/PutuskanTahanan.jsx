/** PutuskanTahanan — PP-06: di HP pun roll yang ditahan diputus satu per satu. Yang tidak ditandai tetap menunggu; yang gagal disebut dan bisa diulang. */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import EmptyState from "../../../components/EmptyState";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";

export const menunggu = (d) => (d?.lines || []).filter((l) => l.hold && l.md_quality_decision?.action !== "reject");

export default function PutuskanTahanan({ id, lepas, onClose }) {
  const [baris, setBaris] = useState(null);
  const [pilih, setPilih] = useState([]);
  const [alasan, setAlasan] = useState("");
  const [minimal, setMinimal] = useState(5);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const muat = useCallback(async () => {
    try {
      const [d, m] = await Promise.all([axios.get(`${API}/inspections/${id}`), axios.get(`${API}/inspections/meta`)]);
      const b = menunggu(d.data);
      setBaris(b); setMinimal(Number(m.data?.policy?.min_reason_length) || 5);
      setPilih((p) => (b.length === 1 ? [b[0].id] : p.filter((x) => b.some((l) => l.id === x))));
      return b;
    } catch (e) { setGalat(apiErrorText(e, "Daftar roll belum terbuka.")); return null; }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);
  const kirim = async () => {
    setSibuk(true); setGalat("");
    const gagal = []; let jadi = 0;
    for (const l of baris.filter((x) => pilih.includes(x.id))) {
      try { await axios.post(`${API}/inspections/${id}/lines/${l.id}/${lepas ? "release-hold" : "reject-hold"}`, { reason: alasan.trim() }); jadi += 1; }
      catch (e) { gagal.push(`${l.roll_no || l.sku || "Roll"}: ${apiErrorText(e, "belum tersimpan")}`); }
    }
    if (jadi) notifySuccess(lepas ? "Tahanan dilepas" : "Barang ditolak", `${jadi} roll`);
    const sisa = await muat();
    setSibuk(false);
    if (gagal.length) setGalat(gagal.join(" ")); else if (sisa) onClose();
  };
  const semua = Boolean(baris?.length) && pilih.length === baris.length;
  return (
    <FormModal open onClose={onClose} title={lepas ? "Lepas barang yang ditahan" : "Tolak barang yang ditahan"} testId="hp-putus-tahanan" busy={sibuk} error={galat} onSubmit={kirim}
      submitLabel={`${lepas ? "Lepas" : "Tolak"} ${pilih.length} roll`} submitTestId="hp-putus-tahanan-kirim" submitDisabled={!pilih.length || alasan.trim().length < minimal}>
      {baris === null && !galat && <EmptyState kind="loading" what="roll" compact testId="hp-putus-tahanan-memuat" />}
      {baris?.length === 0 && <EmptyState compact title="Tidak ada lagi roll yang menunggu keputusan di pemeriksaan ini." testId="hp-putus-tahanan-kosong" />}
      {baris?.length > 0 && (
        <div className="grid gap-3 kn-hp-info">
          <p>Tandai roll yang {lepas ? "boleh dilepas" : "ditolak"}. Yang tidak ditandai tetap ditahan.</p>
          {baris.length > 1 && <label className="flex min-h-touch items-center gap-3 px-3 font-semibold"><input type="checkbox" className="h-6 w-6 shrink-0" data-testid="hp-putus-tahanan-semua" checked={semua} onChange={() => setPilih(semua ? [] : baris.map((l) => l.id))} />Semua roll</label>}
          <ul className="divide-y divide-kn-divider rounded-md border border-kn-divider">
            {baris.map((l) => (
              <li key={l.id}><label className="flex min-h-touch items-center gap-3 px-3 py-2">
                <input type="checkbox" className="h-6 w-6 shrink-0" data-testid={`hp-putus-tahanan-${l.id}`} checked={pilih.includes(l.id)} onChange={() => setPilih((p) => (p.includes(l.id) ? p.filter((x) => x !== l.id) : [...p, l.id]))} />
                <span className="min-w-0"><b>{l.roll_no || l.sku}</b> <span className="text-kn-text-2">{l.article || l.product_name}</span>{l.hold_reason && <span className="block kn-hp-support">{l.hold_reason}</span>}</span></label></li>
            ))}
          </ul>
          <label className="grid gap-1"><span className="font-semibold">{lepas ? "Kenapa boleh dilepas?" : "Kenapa ditolak?"} (minimal {minimal} huruf)</span>
            <textarea className="field kn-input-touch" rows={3} data-testid="hp-putus-tahanan-alasan" value={alasan} onChange={(e) => setAlasan(e.target.value)} /></label>
        </div>
      )}
    </FormModal>
  );
}
