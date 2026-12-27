/** G1-H — membeli lebih dari kebutuhan pesanan khusus boleh, tetapi beralasan. Server yang menghitungnya; isian ini baru muncul
    sesudah server memintanya (kode LEBIH_KEBUTUHAN), lalu alasannya ikut terkirim pada percobaan berikutnya. G7-T3 — PO yang
    diketik memakai cara yang sama untuk pemasok yang bukan pemenang sample (kode BUKAN_PEMENANG): `useAlasanPO`. */
import { useState } from "react";
import { AlertTriangle } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import { Isian } from "./daftarBagian";

const ISIAN = {
  LEBIH_KEBUTUHAN: { label: "Alasan membeli lebih *", contoh: "Contoh: cadangan untuk potongan yang cacat",
    galat: "Pembeliannya melebihi kebutuhan pesanan khusus. Isi alasan membeli lebih, lalu coba lagi." },
  BUKAN_PEMENANG: { label: "Alasan memilih pemasok ini *", contoh: "Contoh: pemenangnya kehabisan benang",
    galat: "Pemasoknya bukan pemenang sample pesanan khusus. Isi alasan memilih pemasok ini, lalu coba lagi." },
  PERMINTAAN_TERBUKA: { label: "Alasan PO ini terpisah *", contoh: "Contoh: tambahan untuk stok pameran",
    galat: "Barangnya sudah diminta dan belum dibeli. Penuhi permintaannya, atau isi alasan mengapa PO ini terpisah, lalu coba lagi." },
  ALASAN_JALUR: { label: "Alasan membeli jadi *", contoh: "Contoh: makloonnya sedang penuh",
    galat: "Barang ini biasanya dibuat di makloon. Isi alasan membeli jadi, lalu coba lagi." },
};

/** `kirim` = alasan untuk `over_reason`; `galat(e, bawaan)` = kalimat galat, sekaligus membuka isiannya bila itu yang diminta. */
export function useAlasanLebih(kode = "LEBIH_KEBUTUHAN") {
  const [pesan, setPesan] = useState("");
  const [alasan, setAlasan] = useState("");
  const galat = (e, bawaan) => {
    const d = e?.response?.data?.detail;
    if (d?.code !== kode) return apiErrorText(e, bawaan);
    setPesan(d.message);
    return ISIAN[kode].galat;
  };
  const kosongkan = () => { setPesan(""); setAlasan(""); };
  return { kode, pesan, alasan, setAlasan, galat, kosongkan, kirim: alasan.trim() };
}

/** PO yang diketik atau ditarik dari kontrak: alasan-alasannya, siap disebar ke isian yang dikirim. PP-07 — juga barang yang sudah diminta lewat
    permintaan yang belum dibeli. */
export function useAlasanPO() {
  const lebih = useAlasanLebih();
  const pemasok = useAlasanLebih("BUKAN_PEMENANG");
  const terpisah = useAlasanLebih("PERMINTAAN_TERBUKA");
  const semua = [lebih, pemasok, terpisah];
  return {
    lebih, pemasok, terpisah,
    kirim: { over_reason: lebih.kirim, supplier_reason: pemasok.kirim, ...(terpisah.kirim ? { separate_reason: terpisah.kirim } : {}) },
    galat: (e, bawaan) => (semua.find((a) => a.kode === e?.response?.data?.detail?.code) || lebih).galat(e, bawaan),
    kosongkan: () => semua.forEach((a) => a.kosongkan()),
  };
}

export function AlasanLebih({ lebih, testId, className = "" }) {
  if (!lebih.pesan) return null;
  return (
    <div className={`grid gap-2 ${className}`} data-testid={testId}>
      <p className="notice-bar warning"><AlertTriangle size={14} aria-hidden="true" /><span>{lebih.pesan}</span></p>
      <Isian label={ISIAN[lebih.kode].label}>
        <input className="field w-full" value={lebih.alasan} onChange={(e) => lebih.setAlasan(e.target.value)} data-testid={`${testId}-isi`}
          placeholder={ISIAN[lebih.kode].contoh} />
      </Isian>
    </div>
  );
}

export function AlasanPO({ alasan, testId }) {
  return <><AlasanLebih lebih={alasan.pemasok} testId={`${testId}-supplier-reason`} /><AlasanLebih lebih={alasan.lebih} testId={`${testId}-over-reason`} />
    <AlasanLebih lebih={alasan.terpisah} testId={`${testId}-separate-reason`} /></>;
}
