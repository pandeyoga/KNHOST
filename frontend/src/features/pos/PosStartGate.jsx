import { useEffect, useState } from "react";
import { MapPin, Store, UserPlus, Users } from "lucide-react";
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
      <div className="section-head">
        <div className="flex items-center gap-2"><Store size={15} className="text-[#0058CC]" /><h2>Mulai jualan</h2></div>
        <span className="text-[11px] text-[#6B6B73]">Pilih lokasi & pelanggan — harga, kredit, dan stok mengikuti pilihan ini.</span>
      </div>
      <div className="grid gap-3 p-4 sm:grid-cols-2">
        <div>
          <KotaSelect value={city} onChange={setPilih} testId={`${testPrefix}-site`} />
          <p className="mt-1 flex items-center gap-1 text-[11px] text-[#6B6B73]"><MapPin size={11} /> Semua stok di kota ini ditonjolkan; kota lain tetap terlihat sebagai "perlu transfer".</p>
        </div>
        <div>
          <span className="field-label">Pelanggan *</span>
          <TokoPicker entityId={entityId} value={customer} onPick={setCustomer} onClear={() => setCustomer(null)} testId={`${testPrefix}-customer`} />
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            {onCreateCustomer && (
              <button type="button" className="secondary-button !py-1 text-[12px]" data-testid={`${testPrefix}-new-customer`} onClick={onCreateCustomer}>
                <UserPlus size={13} /> Pelanggan baru
              </button>
            )}
            {walkIn && customer?.id !== walkIn.id && (
              <button type="button" className="link-button text-[12px]" data-testid={`${testPrefix}-walkin`} onClick={() => setCustomer(walkIn)}>
                <Users size={12} /> Pakai pelanggan umum (walk-in)
              </button>
            )}
          </div>
        </div>
      </div>
      <div className="flex items-center justify-end gap-2 border-t border-[#EFF0F2] px-4 py-3">
        <button type="button" className="primary-button" data-testid={`${testPrefix}-start`} disabled={!city || !customer}
          onClick={() => onStart?.({ city, customer })}>
          Buka katalog
        </button>
      </div>
    </section>
  );
}
