/**
 * G1-B (keputusan pemilik 23 Des) — "Kirim ke antrean printer" untuk label QR: pilih dulu printer tujuannya (gudang mana
 * pun), lalu label masuk antrean printer itu. Dipakai daftar label roll, rincian lot, rincian PO, stok BS,
 * dan daftar cetak label.
 *
 * `rolls` = roll yang dilabeli, atau `ambilRolls()` untuk layar yang baru memuat rollnya saat tombol ditekan.
 */
import { useRef, useState } from "react";
import { ListOrdered } from "lucide-react";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import useIntentKey from "../../hooks/useIntentKey";
import { apiErrorText } from "../../utils/apiError";
import { queuedLabelText } from "../../utils/labelQueue";
import PilihPrinter, { usePrinterTujuan } from "./PilihPrinter";

/** Jendela pilih printer untuk label QR; dibuka sendiri oleh layar yang sudah punya tombolnya (stok BS, daftar cetak label). */
export function KirimLabelQrModal({ rolls, source, onClose, onSent }) {
  const tujuan = usePrinterTujuan({ warehouseId: rolls[0]?.warehouse_id || "", kind: "qr_label" });
  const [sibuk, setSibuk] = useState(false);
  const [err, setErr] = useState("");
  const niat = useIntentKey("label-qr");
  const jalan = useRef(false);   // tekan dobel = satu permintaan
  const kirim = async () => {
    if (jalan.current) return;
    jalan.current = true;
    setSibuk(true); setErr("");
    const isi = { roll_ids: rolls.map((r) => r.id), kind: "qr_label", source, printer_id: tujuan.printerId };
    try {
      const { data } = await niat.send(isi, (key) => axios.post(`${API}/rfid/print-jobs`, isi, { headers: { "Idempotency-Key": key } }));
      onSent(data);
    } catch (e) { setErr(apiErrorText(e, "Label belum bisa dikirim ke printer.")); setSibuk(false); } finally { jalan.current = false; }
  };
  return (
    <FormModal open onClose={onClose} title={`Kirim ${rolls.length} label QR ke printer`} icon={ListOrdered} testId="kirim-label-qr"
      onSubmit={kirim} submitLabel="Kirim ke printer" busy={sibuk} error={err} submitDisabled={!tujuan.siap} submitTestId="kirim-label-qr-kirim">
      <PilihPrinter tujuan={tujuan} testId="kirim-label-qr-printer" disabled={sibuk}
        kosong="Belum ada printer yang mencetak label QR. Label tetap masuk antrean; atau cetak dari browser." />
    </FormModal>
  );
}

export default function KirimLabelQrButton({ rolls = null, ambilRolls = null, source = "", label = "Kirim ke antrean printer", testId,
  infoTestId, className = "secondary-button", disabled = false, ikon = 11 }) {
  const [daftar, setDaftar] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const [info, setInfo] = useState("");
  const buka = async () => {
    setInfo("");
    if (rolls) { setDaftar(rolls); return; }
    setSibuk(true);
    try {
      const got = await ambilRolls();
      if (got.length) setDaftar(got); else setInfo("Belum ada roll yang bisa dilabeli.");
    } catch (e) { setInfo(apiErrorText(e, "Daftar roll belum bisa dimuat.")); } finally { setSibuk(false); }
  };
  return (
    <>
      <button type="button" className={className} disabled={disabled || sibuk} onClick={buka} data-testid={testId}
        title="Pilih printer tujuan, lalu label masuk antreannya">
        <span className="flex items-center gap-1"><ListOrdered size={ikon} aria-hidden="true" /> {sibuk ? "Memuat…" : label}</span>
      </button>
      {info && <span className="text-fs-12 text-kn-text-2" data-testid={infoTestId || `${testId}-info`}>{info}</span>}
      {daftar && <KirimLabelQrModal rolls={daftar} source={source} onClose={() => setDaftar(null)}
        onSent={(data) => { setDaftar(null); setInfo(queuedLabelText(data)); }} />}
    </>
  );
}
