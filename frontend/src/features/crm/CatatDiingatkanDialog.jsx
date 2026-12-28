/** Catat pelanggan sudah diingatkan soal tagihannya, dengan hasil pembicaraannya. Simpannya satu pintu: `markReminded`. */
import { useState } from "react";
import { BellRing } from "lucide-react";
import FormModal from "../../components/FormModal";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, isMasked } from "../../utils/formatters";
import { Blok, Pasangan } from "../desks/meja/bagianKerja";
import { markReminded } from "./collectionMark";

/** `tagihan` = { customer_id, order_id, number, nama, sisa, umur, keadaan }. */
export default function CatatDiingatkanDialog({ tagihan: t, onClose, onDone, onGagal, testId = "catat-diingatkan" }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const kirim = async () => {
    if (busy) return;
    setBusy(true); setErr("");
    try {
      await markReminded({ customer_id: t.customer_id, order_id: t.order_id, order_number: t.number, note });
      onDone?.(`${t.nama} dicatat sudah diingatkan.`);
    } catch (e) { setErr(apiErrorText(e, "Belum tersimpan. Coba lagi.")); onGagal?.(e); }
    finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="sm" icon={BellRing} title="Catat sudah diingatkan" subtitle={`${t.number} · ${t.nama}`} testId={testId}
      busy={busy} error={err} submitLabel="Catat sudah diingatkan" onSubmit={kirim}>
      <Blok judul="Tagihan">
        <Pasangan isi={[{ nama: "Pelanggan", nilai: <b>{t.nama}</b> }, { nama: "Pesanan", nilai: t.number },
          { nama: "Sisa tagihan", nilai: <b className="tabular-nums">{formatCurrency(isMasked(t.sisa) ? t.sisa : Number(t.sisa) || 0)}</b> }, { nama: "Jatuh tempo", nilai: t.keadaan }]} />
      </Blok>
      <Blok judul={<label htmlFor={`${testId}-hasil`}>Hasil pembicaraan</label>}>
        <textarea id={`${testId}-hasil`} data-testid={`${testId}-hasil`} className="textarea" rows={2} value={note} maxLength={400} onChange={(e) => setNote(e.target.value)}
          placeholder="Boleh kosong, misalnya: janji bayar hari Jumat" />
      </Blok>
    </FormModal>
  );
}
