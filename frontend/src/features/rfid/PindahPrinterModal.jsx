/**
 * G1-B (keputusan pemilik 23 Des) — pindahkan label yang masih menunggu ke printer lain (printer mati, kertas habis, atau
 * salah pilih). Label yang sedang dicetak tidak bisa dipindah; server menolaknya dengan alasan, dan satu label tidak
 * pernah keluar di dua printer.
 */
import { useRef, useState } from "react";
import { ArrowRightLeft } from "lucide-react";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import useIntentKey from "../../hooks/useIntentKey";
import { apiErrorText } from "../../utils/apiError";
import PilihPrinter, { usePrinterTujuan } from "./PilihPrinter";

export default function PindahPrinterModal({ job, onClose, onDone }) {
  const tujuan = usePrinterTujuan({ warehouseId: job.warehouse_id || "", kind: job.kind === "qr_label" ? "qr_label" : "rfid_tag",
    kecuali: job.target_device_id || "" });
  const [sibuk, setSibuk] = useState(false);
  const [err, setErr] = useState("");
  const niat = useIntentKey("pindah-printer");
  const jalan = useRef(false);   // tekan dobel = satu permintaan
  const kirim = async () => {
    if (jalan.current) return;
    jalan.current = true;
    setSibuk(true); setErr("");
    const isi = { printer_id: tujuan.printerId };
    try {
      await niat.send({ job: job.id, ...isi }, (key) => axios.post(`${API}/rfid/print-jobs/${job.id}/pindah-printer`, isi,
        { headers: { "Idempotency-Key": key } }));
      onDone?.();
    } catch (e) { setErr(apiErrorText(e, "Label belum bisa dipindah.")); setSibuk(false); } finally { jalan.current = false; }
  };
  return (
    <FormModal open onClose={onClose} title={`Pindah printer — ${job.job_number || "antrean"}`} icon={ArrowRightLeft} testId="pindah-printer"
      subtitle={job.target_device_name ? `Sekarang menunggu di ${job.target_device_name}` : "Sekarang menunggu printer di gudang roll"}
      onSubmit={kirim} submitLabel="Pindahkan" submitDisabled={!tujuan.printerId} busy={sibuk} error={err} submitTestId="pindah-printer-kirim">
      <PilihPrinter tujuan={tujuan} testId="pindah-printer-pilih" label="Pindah ke printer" disabled={sibuk}
        kosong="Tidak ada printer lain yang bisa mencetak label ini." />
    </FormModal>
  );
}
