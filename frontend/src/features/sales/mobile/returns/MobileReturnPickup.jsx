import { useState } from "react";
import { ArrowLeft, X } from "lucide-react";
import axios, { API } from "../../../../services/apiClient";
import { apiErrorText } from "../../../../utils/apiError";
import QrCameraScan from "./QrCameraScan";
import ReturnReceiptSlip from "./ReturnReceiptSlip";
import { HOLDERS } from "./qc2Text";

/** Ambil barang dari pelanggan (`mode="pickup"` → tanda terima) atau kembalikan ke pelanggan (`mode="return"`).
 *  `ret` = {id, number, roll_nos?}; `roll_nos` (bila diketahui) jadi tombol "Semua roll retur". */
export default function MobileReturnPickup({ ret, mode = "pickup", onBack, onDone }) {
  const pickup = mode === "pickup";
  const [holder, setHolder] = useState("sales");
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [codes, setCodes] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [receipt, setReceipt] = useState(null);
  const [okMsg, setOkMsg] = useState("");
  const tambah = (c) => setCodes((cs) => (cs.includes(c) ? cs : [...cs, c]));
  const perluNama = pickup && holder !== "sales";
  const siap = codes.length > 0 && !busy && (!perluNama || name.trim()) && (pickup || note.trim().length >= 5);

  const kirim = async () => {
    setBusy(true); setErr("");
    try {
      if (pickup) {
        await axios.post(`${API}/sales-returns/${ret.id}/qc2/pickup`, { codes, holder_type: holder, holder_name: perluNama ? name.trim() : "", note });
        setReceipt((await axios.get(`${API}/sales-returns/${ret.id}/qc2/receipt`)).data);
      } else {
        await axios.post(`${API}/sales-returns/${ret.id}/qc2/return-to-customer`, { codes, note: note.trim() });
        setOkMsg("Barang sudah dicatat dikembalikan ke pelanggan.");
      }
    } catch (e) { setErr(apiErrorText(e, pickup ? "Gagal mencatat barang diambil." : "Gagal mencatat pengembalian.")); } finally { setBusy(false); }
  };

  if (receipt) return <ReturnReceiptSlip retId={ret.id} receipt={receipt} onDone={onDone} />;
  if (okMsg) return (
    <div className="space-y-2 p-3" data-testid="m-rqc-returned">
      <div className="notice-bar success text-xs">{okMsg}</div>
      <button type="button" className="primary-button w-full py-2.5" onClick={onDone} data-testid="m-rqc-returned-done">Selesai</button>
    </div>
  );
  return (
    <div className="space-y-2 p-3" data-testid="m-rqc-pickup">
      <button type="button" className="m-subpage-back" onClick={onBack} data-testid="m-rqc-pickup-back"><ArrowLeft size={17} /> Kembali</button>
      <div className="m-card space-y-2 p-3">
        <p className="text-[14px] font-bold">{pickup ? "Ambil barang" : "Kembalikan ke pelanggan"} · {ret.number}</p>
        {pickup && (
          <>
            <p className="text-[12px] font-semibold m-muted">Siapa yang membawa barang?</p>
            <div className="flex gap-2" role="radiogroup" aria-label="Pemegang barang">
              {HOLDERS.map(([v, l]) => (
                <button key={v} type="button" role="radio" aria-checked={holder === v} onClick={() => setHolder(v)} data-testid={`m-rqc-holder-${v}`}
                  className={`${holder === v ? "primary-button" : "secondary-button"} flex-1 py-2 text-[12px]`}>{l}</button>
              ))}
            </div>
            {perluNama && <input className="form-input w-full" placeholder={holder === "armada" ? "Nama sopir armada" : "Nama ekspedisi"} value={name} onChange={(e) => setName(e.target.value)} data-testid="m-rqc-holder-name" />}
          </>
        )}
        <textarea className="form-input w-full" rows={2} placeholder={pickup ? "Catatan (boleh kosong)" : "Alasan dikembalikan (minimal 5 huruf)"} value={note} onChange={(e) => setNote(e.target.value)} data-testid="m-rqc-pickup-note" />
      </div>
      <div className="m-card space-y-2 p-3">
        <p className="text-[13px] font-bold">Pindai roll</p>
        <QrCameraScan onCode={tambah} testId="m-rqc-pickup-scan" />
        {(ret.roll_nos || []).length > 0 && <button type="button" className="secondary-button w-full py-2 text-[12px]" onClick={() => ret.roll_nos.forEach(tambah)} data-testid="m-rqc-pickup-all">Semua roll retur</button>}
        {codes.map((c) => (
          <div key={c} className="flex items-center justify-between rounded border border-[#E5E5EA] px-2 py-1 text-[12.5px]" data-testid={`m-rqc-code-${c}`}>
            <span>{c}</span>
            <button type="button" aria-label="Buang" className="text-[#A8221A]" onClick={() => setCodes((cs) => cs.filter((x) => x !== c))}><X size={14} /></button>
          </div>
        ))}
      </div>
      {err && <div className="notice-bar danger text-xs" data-testid="m-rqc-pickup-error">{err}</div>}
      <button type="button" className="primary-button w-full py-3" disabled={!siap} onClick={kirim} data-testid="m-rqc-pickup-go">{busy ? "Mengirim…" : pickup ? "Catat diambil" : "Catat dikembalikan"}</button>
    </div>
  );
}
