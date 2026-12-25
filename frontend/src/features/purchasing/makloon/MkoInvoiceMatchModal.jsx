// MP-T4b (K-78) — PT bersakelar "jasa jadi hutang saat faktur": hasil makloon yang diterima mencatat jasa ke GR/IR
// (belum hutang). Saat faktur mitra datang, bagian Pembelian mencocokkannya di sini; PPN dari faktur. Server menerbitkan
// Dr GR/IR + PPN Masukan / Cr Hutang.
// G6-B (MK-2; keputusan O9-2 b) — nilai jasa faktur boleh berbeda dari nilai yang diterima: dalam toleransi PT dicocokkan
// langsung (selisihnya menambah/mengurangi nilai kain hasil), di atasnya diajukan dengan alasan dan diputus pemegang izin
// menyetujui tagihan pemasok. Tagihan per kiriman (kiriman sebagian) dikirim dengan `bill_id`-nya.
import { useState } from "react";
import { FileCheck2 } from "lucide-react";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import { API } from "../../../services/apiClient";
import { formatCurrency } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import MoneyInput from "../../../components/MoneyInput";
import { parseDecimal } from "../../../utils/decimalInput";

// P1-A — `url` + `untuk` (nama nilainya) diisi pemanggil lain, mis. ongkos perbaikan di mitra; bawaannya langkah SPK `mkoId`.
export default function MkoInvoiceMatchModal({ mkoId, bill, onClose, onDone, url = "", untuk = "" }) {
  const expected = Number(bill.net_amount || 0);
  const [no, setNo] = useState("");
  const [date, setDate] = useState("");
  const [net, setNet] = useState(String(expected));
  const [ppn, setPpn] = useState("0");
  const [alasan, setAlasan] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("faktur-makloon");
  const nilai = parseDecimal(net) || 0;
  const selisih = Math.round((nilai - expected) * 100) / 100;
  const beda = Math.abs(selisih) > 1;
  const total = nilai + (parseDecimal(ppn) || 0);
  const submit = async () => {
    setErr("");
    if (!no.trim()) { setErr("Isi nomor faktur mitra."); return; }
    setBusy(true);
    const body = {
      supplier_invoice_no: no.trim(), invoice_date: date, net_amount: nilai, ppn_amount: parseDecimal(ppn) || 0,
      bill_id: bill.id || "", alasan: beda ? alasan.trim() : "",
    };
    try {
      const r = await intent.send(body, (k) => moneyPost(url || `${API}/makloon-orders/${mkoId}/steps/${bill.step_seq}/service-invoice`, body, k));
      onDone?.(r?.data || {});
    } catch (e) {
      const d = e.response?.data?.detail;
      setErr(typeof d === "string" ? d : "Faktur gagal dicocokkan.");
    } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="md" icon={FileCheck2} testId="mko-invoice-modal" busy={busy} error={err}
      title={`Cocokkan faktur — ${bill.bill_number}`}
      subtitle={`${untuk || `Nilai jasa yang diterima langkah ${bill.step_seq} (sesudah potongan klaim)`}: ${formatCurrency(expected)}. Hutang ke ${bill.supplier_name || "mitra"} lahir saat faktur dicocokkan.`}
      onSubmit={submit} submitLabel={beda ? "Cocokkan dengan selisih" : "Cocokkan"} submitTestId="mko-invoice-confirm">
      <div className="grid gap-3">
        <label className="text-fs-12 font-semibold">No. faktur mitra *
          <input className="field mt-1" data-testid="mko-invoice-no" value={no} onChange={(e) => setNo(e.target.value)} placeholder="mis. INV/2026/11/045" />
        </label>
        <label className="text-fs-12 font-semibold">Tanggal faktur
          <KNDatePicker className="mt-1" data-testid="mko-invoice-date" value={date} onChange={(v) => setDate(v || "")} />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-fs-12 font-semibold">Nilai jasa di faktur (tanpa PPN) *
            <MoneyInput className="field mt-1" testId="mko-invoice-net" value={net} onChange={setNet} />
          </label>
          <label className="text-fs-12 font-semibold">PPN di faktur
            <MoneyInput className="field mt-1" testId="mko-invoice-ppn" value={ppn} onChange={setPpn} />
          </label>
        </div>
        {beda && (
          <div className="rounded-lg bg-kn-warning-soft p-2.5 text-fs-12 text-kn-warning-text" data-testid="mko-invoice-selisih">
            <p className="font-semibold">
              Selisih {selisih > 0 ? "+" : "−"}{formatCurrency(Math.abs(selisih))} dari nilai yang diterima.
            </p>
            <p className="mt-0.5 text-kn-text-2">
              Dalam toleransi PT, faktur langsung dicocokkan dan selisihnya {selisih > 0 ? "menambah" : "mengurangi"} nilai
              kain hasil yang masih ada. Di atas toleransi, faktur diajukan dan harus disetujui pemegang izin menyetujui
              tagihan pemasok.
            </p>
            <label className="mt-2 block font-semibold">Alasan selisih (wajib bila di atas toleransi)
              <input className="field mt-1" data-testid="mko-invoice-alasan" value={alasan} onChange={(e) => setAlasan(e.target.value)}
                placeholder="mis. harga obat celup naik sesuai kesepakatan" />
            </label>
          </div>
        )}
        <p className="text-fs-12 text-kn-text-2">Total hutang: <span className="font-semibold tabular-nums">{formatCurrency(total)}</span></p>
      </div>
    </FormModal>
  );
}
