import { useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import Button from "../../components/Button";
import TokoPicker from "../crm/picker/TokoPicker";
import KotaSelect, { daftarKota, kotaDariLokasi, kotaDikenal } from "../../components/KotaSelect";
import { useSites } from "../../components/SiteSelect";
import axios, { API } from "../../services/apiClient";
import { ambilPelanggan } from "../../hooks/useKatalog";

const KEY = "kn_pos_ctx";
/** Konteks jualan (kota + pelanggan) per sesi tab — bertahan saat muat ulang, hilang saat tab ditutup. Isi lama yang
 *  hanya memuat `site_id` tetap dibaca (kota lokasi itu, lewat `useKotaJual`). */
export const loadPosCtx = () => {
  try { return JSON.parse(sessionStorage.getItem(KEY) || "{}") || {}; } catch { return {}; }
};
/** FIX-2 (B3a keputusan #3) — kota jualan juga DISIMPAN DI SERVER (`PUT /stock/my-site`) karena angka stok LOKAL
 *  dihitung server dari kota itu; pelanggan tetap per sesi tab. Gagal simpan tidak menghalangi jualan. */
export const savePosCtx = (ctx) => {
  const prev = loadPosCtx();
  try { sessionStorage.setItem(KEY, JSON.stringify(ctx || {})); } catch { /* penyimpanan sesi tidak tersedia */ }
  const city = (ctx || {}).city || "";
  if (city && city !== prev.city) {
    Promise.resolve(axios.put?.(`${API}/stock/my-site`, { city })).catch(() => { /* tetap jalan */ });
  }
};

/**
 * UAT 24 Okt (P8, keputusan pemilik) — "Mulai jualan": pilih LOKASI + PELANGGAN dulu, baru katalog.
 * Dulu pelanggan opsional di atas katalog dan lokasi tidak ada sama sekali (stok = total global semua lokasi).
 * G1-D (keputusan pemilik Sales 8) — "Lokasi" = KOTA; tempat ambil (satu lokasi) baru ditanya saat ambil sendiri.
 * Bawaan = kota jualan terakhir di server (`pos_city`; data lama `pos_site_id`, FIX-2) → kota lokasi akun
 * (`location_site_ids[0]`); pelanggan = milik sales (+ walk-in PT) atau pelanggan baru.
 */
export default function PosStartGate({ user, customers = [], initialCity = "", initialCustomerId = "", entityId = "", onStart, onCreateCustomer, testPrefix = "pos-gate" }) {
  const sites = useSites();
  const kota = daftarKota(sites);
  const [pilih, setPilih] = useState("");
  // FIX-2 (keputusan #3) — bawaan: kota jualan tersimpan di server → kota lokasi akun → satu-satunya kota → kosong.
  const city = [pilih, initialCity, user?.pos_city, kotaDariLokasi(sites, user?.pos_site_id),
    kotaDariLokasi(sites, (user?.location_site_ids || [])[0]), kota.length === 1 ? kota[0].key : ""]
    .find((k) => kotaDikenal(kota, k)) || "";
  // PLB-T3 — pelanggan dipilih lewat pemilih server (pemegang + belanja terakhir); `customer` = baris pemilih.
  const [customer, setCustomer] = useState(() => customers.find((c) => c.id === initialCustomerId) || null);
  useEffect(() => {
    if (!initialCustomerId || customer?.id === initialCustomerId) return undefined;
    const ada = customers.find((c) => c.id === initialCustomerId);
    if (ada) { setCustomer(ada); return undefined; }
    let live = true;   // G5-D — dasbor tidak memuat semua toko: pelanggan awal diambil per id
    ambilPelanggan(initialCustomerId).then((c) => { if (live && c) setCustomer((cur) => cur || c); });
    return () => { live = false; };
  }, [initialCustomerId, customers]); // eslint-disable-line react-hooks/exhaustive-deps
  const walkIn = customers.find((c) => c.shared_walk_in);
  return (
    <section className="section-card mb-3" data-testid={`${testPrefix}`}>
      <div className="section-head flex-wrap">
        <h2>Mulai jualan</h2>
        <span className="text-fs-12 text-kn-text-2 max-sm:w-full">Harga, kredit, dan stok mengikuti lokasi dan pelanggan yang dipilih.</span>
      </div>
      <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2">
        <div>
          <KotaSelect value={city} onChange={setPilih} testId={`${testPrefix}-site`} />
          <p className="mt-1 text-fs-12 text-kn-text-2">Stok di kota ini tampil lebih dulu, kota lain ditandai perlu transfer.</p>
        </div>
        <div>
          <span className="field-label">Pelanggan</span>
          <TokoPicker entityId={entityId} value={customer} onPick={setCustomer} onClear={() => setCustomer(null)} testId={`${testPrefix}-customer`} />
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            {onCreateCustomer && (
              <Button icon={UserPlus} testId={`${testPrefix}-new-customer`} onClick={onCreateCustomer}>Pelanggan baru</Button>
            )}
            {walkIn && customer?.id !== walkIn.id && (
              <Button jenis="teks" testId={`${testPrefix}-walkin`} onClick={() => setCustomer(walkIn)}>Pakai pelanggan umum</Button>
            )}
          </div>
        </div>
      </div>
      <div className="flex items-center justify-end gap-2 border-t border-kn-divider px-4 py-3">
        <Button jenis="utama" testId={`${testPrefix}-start`} disabled={!city || !customer} onClick={() => onStart?.({ city, customer })}>Buka katalog</Button>
      </div>
    </section>
  );
}
