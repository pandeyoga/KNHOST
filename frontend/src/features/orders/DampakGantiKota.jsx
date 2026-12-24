import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";

/**
 * G1-D — pesanan dikirim yang diubah jadi ambil sendiri: roll di kota lain akan dilepas. Dampaknya (kalimat dari server)
 * tampil SEBELUM disimpan. `isi` = kepala + baris yang akan disimpan; null = tidak perlu ditanyakan.
 * Dihitung ulang setiap isian berubah, ditunda sebentar selama orang mengetik.
 */
export default function DampakGantiKota({ orderId, isi }) {
  const [hasil, setHasil] = useState({ baris: [], galat: "", muat: false });
  const kunci = isi ? JSON.stringify(isi) : "";

  useEffect(() => {
    if (!kunci) { setHasil({ baris: [], galat: "", muat: false }); return undefined; }
    let batal = false;
    setHasil((h) => ({ ...h, galat: "", muat: true }));
    const jeda = setTimeout(() => {
      axios.post(`${API}/sales-orders/${orderId}/override-preview`, JSON.parse(kunci))
        .then((r) => { if (!batal) setHasil({ baris: r.data?.city_impact || [], galat: "", muat: false }); })
        .catch((e) => { if (!batal) setHasil({ baris: [], galat: apiErrorText(e, "Roll di kota lain belum bisa diperiksa."), muat: false }); });
    }, 350);
    return () => { batal = true; clearTimeout(jeda); };
  }, [orderId, kunci]);

  if (!kunci) return null;
  if (hasil.muat) return <p className="text-fs-12 text-kn-text-2" data-testid="override-city-loading">Memeriksa roll di kota lain…</p>;
  if (hasil.galat) return <div className="notice-bar danger" data-testid="override-city-error"><span>{hasil.galat}</span></div>;
  if (!hasil.baris.length) return null;
  return (
    <div className={`notice-bar ${hasil.baris.some((b) => b.blocked) ? "danger" : "warning"}`} role="status" data-testid="override-city-impact">
      <div className="space-y-1">{hasil.baris.map((b) => <p key={b.product_id}>{b.message}</p>)}</div>
    </div>
  );
}
