import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../services/apiClient";

const KOSONG = { termin: null, pilihan: [], ppn: null, uang_muka_wajib: 0 };
export const HURUF_ALASAN_PPN = 10;   // sama dengan server (`cara_bayar_toko.MIN_ALASAN_PPN`)
export const jumlahHuruf = (t) => (String(t || "").match(/\p{L}/gu) || []).length;

/**
 * PP-10 — termin dan PPN pesanan menurut TOKONYA (`GET /customers/{id}/syarat-pesanan`), satu sumber untuk semua layar pembuat pesanan: checkout
 * komputer dan HP, Jual BS, dan Pesanan Khusus. Berganti toko = kembali ke bawaan toko itu.
 *
 *   const s = useSyaratPesanan({ customerId, entityId, khusus });
 *   awal = { kode, ppn, alasan }: pilihan yang sudah tersimpan, untuk layar ubah
 *   s.kode / s.setKode     termin yang dipakai · s.terpilih = barisnya · s.pilihan · s.bawaan
 *   s.tanpaPpn             pesanan ini tanpa PPN · s.kirim() = isian server · s.kurang = yang belum lengkap ("" = lengkap)
 *   s.muatUlang()          kartu tokonya diubah selagi layar terbuka (409 SYARAT_BERUBAH): baca lagi, pilihan orangnya tetap
 * `kirim()` membawa `syarat_dilihat`, termin dan PPN yang tampil: berubah di antaranya → server bertanya dulu.
 */
export default function useSyaratPesanan({ customerId = "", entityId = "", khusus = false, aktif = true, awal = null }) {
  const kunci = aktif && customerId ? `${customerId}|${entityId}|${khusus}` : "";
  const [data, setData] = useState({ kunci: "", ...KOSONG });
  const [kode, setKode] = useState("");
  const [ppnSendiri, setPpnSendiri] = useState(null);   // null = ikut toko · true = tanpa PPN · false = pakai PPN
  const [alasan, setAlasan] = useState("");
  const [ulang, setUlang] = useState(0);
  useEffect(() => { setKode(awal?.kode || ""); setPpnSendiri(awal?.ppn ?? null); setAlasan(awal?.alasan || ""); }, [kunci]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!kunci) return undefined;
    let hidup = true;
    axios.get(`${API}/customers/${customerId}/syarat-pesanan`, { params: { entity_id: entityId && entityId !== "all" ? entityId : "", khusus } })
      .then((r) => { if (hidup) setData({ kunci, ...KOSONG, ...r.data }); }).catch(() => { if (hidup) setData({ kunci, ...KOSONG }); });
    return () => { hidup = false; };
  }, [kunci, ulang]); // eslint-disable-line react-hooks/exhaustive-deps
  const d = data.kunci === kunci ? data : { ...KOSONG, kunci: "" };
  const dipakai = kode || d.termin?.code || "";
  const toko = d.ppn || {};
  const bolehPpn = !!toko.pkp && !!toko.boleh_ubah;
  const tanpaPpn = !!toko.pkp && (ppnSendiri === null ? !!toko.tanpa_ppn : ppnSendiri);
  const alasanKurang = ppnSendiri === true && !toko.tanpa_ppn && jumlahHuruf(alasan) < HURUF_ALASAN_PPN;
  const kirim = useCallback(() => ({
    payment_term_code: kode,   // kosong = bawaan tokonya, diputus server
    tax_override: ppnSendiri === null || ppnSendiri === !!toko.tanpa_ppn ? "" : ppnSendiri ? "non_ppn" : "ppn",
    tax_override_reason: ppnSendiri && !toko.tanpa_ppn ? alasan.trim() : "",
    ...(d.termin ? { syarat_dilihat: { payment_term_code: dipakai, tanpa_ppn: tanpaPpn } } : {}),
  }), [kode, ppnSendiri, alasan, toko.tanpa_ppn, d.termin, dipakai, tanpaPpn]);
  return { memuat: !!kunci && !d.kunci, bawaan: d.termin, pilihan: d.pilihan, uangMuka: d.uang_muka_wajib, kode: dipakai, setKode, dipilih: !!kode && kode !== d.termin?.code,
    terpilih: d.pilihan.find((t) => t.code === dipakai) || null, ppnToko: toko, ppnSendiri, bolehPpn, tanpaPpn, setTanpaPpn: setPpnSendiri, alasan, setAlasan, alasanKurang,
    perluAlasan: ppnSendiri === true && !toko.tanpa_ppn, kurang: alasanKurang ? "Isi alasan tanpa PPN" : "", kirim,
    muatUlang: useCallback(() => setUlang((n) => n + 1), []) };
}
