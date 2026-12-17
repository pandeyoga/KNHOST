import { useState } from "react";
import { MessageCircle, Printer } from "lucide-react";
import axios, { API } from "../../../../services/apiClient";
import { apiErrorText } from "../../../../utils/apiError";
import { receiptText, waLink } from "./qc2Text";

const CETAK_CSS = "@media print { body * { visibility: hidden !important; } #m-rqc-slip, #m-rqc-slip * { visibility: visible !important; } #m-rqc-slip { position: absolute; left: 0; top: 0; width: 100%; } }";

/** Tanda terima untuk pelanggan: tampilan cetak (`window.print`) dan kirim WhatsApp; keduanya dicatat (`receipt-log`). */
export default function ReturnReceiptSlip({ retId, receipt, onDone }) {
  const [err, setErr] = useState("");
  const teks = receiptText(receipt);
  const catat = async (channel) => {
    try { await axios.post(`${API}/sales-returns/${retId}/qc2/receipt-log`, { channel }); setErr(""); }
    catch (e) { setErr(apiErrorText(e, "Tanda terima terkirim, tetapi catatannya gagal disimpan.")); }
  };
  const cetak = () => { window.print(); catat("cetak"); };
  const kirimWa = () => { window.open(waLink(receipt.customer_phone, teks), "_blank", "noopener"); catat("wa"); };   // buka dulu (pemblokir popup)
  return (
    <div className="space-y-2 p-3" data-testid="m-rqc-receipt">
      <style>{CETAK_CSS}</style>
      <div className="notice-bar success text-xs">Barang sudah dicatat diambil. Berikan tanda terima ini ke pelanggan.</div>
      <div id="m-rqc-slip" className="m-card space-y-1 p-4 text-[13px]" data-testid="m-rqc-slip">
        {teks.split("\n").map((l, i) => <p key={i} className={i === 0 ? "text-[15px] font-bold" : "border-t border-[#EFF0F2] pt-1"}>{l}</p>)}
      </div>
      {err && <div className="notice-bar danger text-xs" data-testid="m-rqc-slip-error">{err}</div>}
      <div className="flex gap-2">
        <button type="button" className="secondary-button flex flex-1 items-center justify-center gap-1.5 py-2.5" onClick={cetak} data-testid="m-rqc-slip-print"><Printer size={15} /> Cetak</button>
        <button type="button" className="primary-button flex flex-1 items-center justify-center gap-1.5 py-2.5" onClick={kirimWa} data-testid="m-rqc-slip-wa"><MessageCircle size={15} /> Kirim WA</button>
      </div>
      <button type="button" className="secondary-button w-full py-2.5" onClick={onDone} data-testid="m-rqc-slip-done">Selesai</button>
    </div>
  );
}
