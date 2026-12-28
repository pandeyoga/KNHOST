/** PINDAH-1 — roll yang masih ditandai milik pindahan yang tidak ada atau sudah selesai (dulu tertinggal bila server mati saat pindahannya dibuat).
 *  Tidak tampil sama sekali bila tidak ada. Yang berwenang melepasnya dengan alasan; yang tercatat di jalan tidak dicentang sendiri: barangnya harus terlihat dulu. */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, PackageOpen } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";

const ALASAN_MIN = 5;

export default function RollTertahan({ onDilepas }) {
  const [data, setData] = useState({ items: [], boleh_lepas: false });
  const [buka, setBuka] = useState(false);
  const [pilih, setPilih] = useState(() => new Set());
  const [alasan, setAlasan] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const muat = useCallback(async () => {
    try { setData((await axios.get(`${API}/transfers/roll-tertahan`)).data || { items: [] }); }
    catch { setData({ items: [], boleh_lepas: false }); }   // pelengkap daftar transfer: galatnya tidak menutupi daftarnya
  }, []);
  useEffect(() => { muat(); }, [muat]);
  const baris = data.items || [];
  if (!baris.length) return null;
  const ganti = (id) => setPilih((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const tutup = () => { setBuka(false); setGalat(""); setAlasan(""); setPilih(new Set()); };
  const lepas = async () => {
    setSibuk(true); setGalat("");
    try {
      const { data: d } = await axios.post(`${API}/transfers/roll-tertahan/lepas`, { roll_ids: [...pilih], reason: alasan.trim() });
      notifySuccess("Roll dilepas", `${d.dilepas.length} roll tersedia lagi di gudangnya.`);
      tutup(); await muat(); onDilepas?.();
    } catch (e) { setGalat(apiErrorText(e, "Roll belum bisa dilepas.")); await muat(); }
    finally { setSibuk(false); }
  };
  return (
    <>
      <div className="notice-bar warning flex flex-wrap items-center gap-2" data-testid="roll-tertahan">
        <AlertTriangle size={16} aria-hidden="true" />
        <span className="min-w-0 flex-1">{baris.length} roll masih ditandai untuk pindahan yang tidak ada atau sudah selesai, jadi belum tentu bisa dipakai.</span>
        <Button kecil icon={PackageOpen} testId="roll-tertahan-buka" onClick={() => { setPilih(new Set(baris.filter((r) => !r.di_jalan).map((r) => r.id))); setBuka(true); }}>Lihat rollnya</Button>
      </div>
      <FormModal open={buka} onClose={tutup} size="lg" title="Roll yang tertahan" testId="roll-tertahan-form"
        subtitle="Pastikan barangnya memang masih di gudang yang disebut, baru lepaskan."
        onSubmit={data.boleh_lepas ? lepas : null} submitLabel={`Lepaskan ${pilih.size} roll`} submitTestId="roll-tertahan-lepas"
        submitDisabled={!pilih.size || alasan.trim().length < ALASAN_MIN} busy={sibuk} error={galat} cancelLabel="Tutup">
        <ul className="divide-y divide-kn-divider rounded-lg border border-kn-divider">
          {baris.map((r) => (
            <li key={r.id} data-testid={`roll-tertahan-${r.id}`}>
              <label className="flex min-h-touch items-start gap-3 px-3 py-2">
                <input type="checkbox" className="mt-1" checked={pilih.has(r.id)} disabled={!data.boleh_lepas} onChange={() => ganti(r.id)} aria-label={`Pilih ${r.roll_no}`} />
                <span className="min-w-0 flex-1 text-fs-13">
                  <b className="break-words">{r.roll_no}</b> · {r.product_name} · {formatQty(r.length_remaining)} {r.unit}
                  <span className="block text-fs-12 text-kn-muted">{r.warehouse_name}. {r.sebab[0].toUpperCase() + r.sebab.slice(1)}.
                    {r.di_jalan ? " Tercatat masih di jalan: centang hanya bila barangnya sudah terlihat di gudang ini." : !r.menahan ? " Rollnya tetap bisa dipakai, tandanya saja yang tertinggal." : ""}</span>
                </span>
              </label>
            </li>
          ))}
        </ul>
        {data.boleh_lepas
          ? <label className="mt-3 block"><span className="field-label">Alasan melepas (wajib)</span>
            <textarea className="field" rows={2} value={alasan} onChange={(e) => setAlasan(e.target.value)} placeholder="Contoh: barangnya masih di rak, pindahannya tidak pernah jadi" data-testid="roll-tertahan-alasan" /></label>
          : <p className="mt-3 text-fs-12 text-kn-muted">Yang boleh melepasnya: orang yang boleh membatalkan transfer.</p>}
      </FormModal>
    </>
  );
}
