/** G1-H — membeli lebih dari kebutuhan pesanan khusus boleh, tetapi beralasan. Server yang menghitungnya; isian ini baru muncul
    sesudah server memintanya (kode LEBIH_KEBUTUHAN), lalu alasannya ikut terkirim pada percobaan berikutnya. */
import { useState } from "react";
import { AlertTriangle } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import { Isian } from "./daftarBagian";

/** `kirim` = alasan untuk `over_reason`; `galat(e, bawaan)` = kalimat galat, sekaligus membuka isiannya bila itu yang diminta. */
export function useAlasanLebih() {
  const [pesan, setPesan] = useState("");
  const [alasan, setAlasan] = useState("");
  const galat = (e, bawaan) => {
    const d = e?.response?.data?.detail;
    if (d?.code !== "LEBIH_KEBUTUHAN") return apiErrorText(e, bawaan);
    setPesan(d.message);
    return "Pembeliannya melebihi kebutuhan pesanan khusus. Isi alasan membeli lebih, lalu coba lagi.";
  };
  const kosongkan = () => { setPesan(""); setAlasan(""); };
  return { pesan, alasan, setAlasan, galat, kosongkan, kirim: alasan.trim() };
}

export function AlasanLebih({ lebih, testId, className = "" }) {
  if (!lebih.pesan) return null;
  return (
    <div className={`grid gap-2 ${className}`} data-testid={testId}>
      <p className="notice-bar warning"><AlertTriangle size={14} aria-hidden="true" /><span>{lebih.pesan}</span></p>
      <Isian label="Alasan membeli lebih *">
        <input className="field w-full" value={lebih.alasan} onChange={(e) => lebih.setAlasan(e.target.value)} data-testid={`${testId}-isi`}
          placeholder="Contoh: cadangan untuk potongan yang cacat" />
      </Isian>
    </div>
  );
}
