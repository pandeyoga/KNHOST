/** G1-H — membeli lebih dari kebutuhan pesanan khusus atau dari sisa permintaannya boleh, tetapi beralasan. Server yang menghitungnya; isian
    ini baru muncul sesudah server memintanya (kode LEBIH_KEBUTUHAN, LEBIH_PERMINTAAN), lalu alasannya ikut terkirim pada percobaan berikutnya. G7-T3 — PO yang
    diketik memakai cara yang sama untuk pemasok yang bukan pemenang sample (kode BUKAN_PEMENANG): `useAlasanPO`. */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import { tunjukIsian } from "../../hooks/useFocusDoc";
import { Isian } from "./daftarBagian";

const ISIAN = {
  LEBIH_KEBUTUHAN: { label: "Alasan membeli lebih *", contoh: "Contoh: cadangan untuk potongan yang cacat",
    galat: "Pembeliannya melebihi kebutuhan pesanan khusus. Isi alasan membeli lebih, lalu coba lagi." },
  BUKAN_PEMENANG: { label: "Alasan memilih pemasok ini *", contoh: "Contoh: pemenangnya kehabisan benang",
    galat: "Pemasoknya bukan pemenang sample pesanan khusus. Isi alasan memilih pemasok ini, lalu coba lagi." },
  LEBIH_PERMINTAAN: { label: "Alasan membeli lebih *", contoh: "Contoh: dijual per bal utuh",
    galat: "Pembeliannya melebihi sisa permintaannya. Isi alasan membeli lebih, lalu coba lagi." },
  ALASAN_JALUR: { label: "Alasan membeli jadi *", contoh: "Contoh: makloonnya sedang penuh",
    galat: "Barang ini biasanya dibuat di makloon. Isi alasan membeli jadi, lalu coba lagi." },
};

const LEBIH = ["LEBIH_KEBUTUHAN", "LEBIH_PERMINTAAN"];   // dua sebab, satu alasan: `over_reason`

/** `kirim` = alasan untuk `over_reason`; `galat(e, bawaan)` = kalimat galat, sekaligus membuka isiannya bila itu yang diminta. */
export function useAlasanLebih(kode = LEBIH) {
  const daftar = [].concat(kode);
  const [diminta, setDiminta] = useState(daftar[0]);
  const [pesan, setPesan] = useState("");
  const [alasan, setAlasan] = useState("");
  const [ke, setKe] = useState(0);
  const galat = (e, bawaan) => {
    const d = e?.response?.data?.detail;
    if (!daftar.includes(d?.code)) return apiErrorText(e, bawaan);
    setDiminta(d.code); setPesan(d.message); setKe((n) => n + 1);   // diminta lagi = ditunjukkan lagi
    return ISIAN[d.code].galat;
  };
  const kosongkan = () => { setPesan(""); setAlasan(""); };
  return { ke, kode: diminta, menangani: (k) => daftar.includes(k), pesan, alasan, setAlasan, galat, kosongkan, kirim: alasan.trim() };
}

/** PO yang diketik atau ditarik dari kontrak: alasan-alasannya, siap disebar ke isian yang dikirim. */
export function useAlasanPO() {
  const lebih = useAlasanLebih();
  const pemasok = useAlasanLebih("BUKAN_PEMENANG");
  const semua = [lebih, pemasok];
  return {
    lebih, pemasok, kirim: { over_reason: lebih.kirim, supplier_reason: pemasok.kirim },
    galat: (e, bawaan) => (semua.find((a) => a.menangani(e?.response?.data?.detail?.code)) || lebih).galat(e, bawaan),
    kosongkan: () => semua.forEach((a) => a.kosongkan()),
  };
}

export function AlasanLebih({ lebih, testId, className = "" }) {
  // Isian yang diminta langsung terlihat dan bisa diketik, juga di HP yang kaki jendelanya menutupi bagian bawah.
  useEffect(() => { if (lebih.pesan) tunjukIsian(`${testId}-isi`); }, [lebih.pesan, lebih.ke, testId]);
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
  return <><AlasanLebih lebih={alasan.pemasok} testId={`${testId}-supplier-reason`} /><AlasanLebih lebih={alasan.lebih} testId={`${testId}-over-reason`} /></>;
}
