import { useState } from "react";
import axios, { API } from "../../../../services/apiClient";
import { apiErrorText } from "../../../../utils/apiError";
import MobileReturnPickup from "./MobileReturnPickup";

/** Layar hasil pemeriksaan awal: barang dibawa sekarang (ambil), tetap di toko, atau dicatat diterima di gudang. */
export default function PrecheckResult({ returns, place, warehouseId, onDone }) {
  const [pick, setPick] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState({});   // id retur → {ok, text}
  if (pick) return <MobileReturnPickup ret={pick} mode="pickup" onBack={() => setPick(null)} onDone={() => setPick(null)} />;
  const terima = async (r) => {
    setBusy(true);
    try {
      await axios.post(`${API}/sales-returns/${r.id}/journey/scan`, { stage: "received", codes: r.roll_nos, warehouse_id: warehouseId });
      setMsg((m) => ({ ...m, [r.id]: { ok: true, text: "Sudah dicatat diterima di gudang ini." } }));
    } catch (e) { setMsg((m) => ({ ...m, [r.id]: { ok: false, text: apiErrorText(e, "Gagal mencatat penerimaan.") } })); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-2 p-3" data-testid="m-rqc-result">
      <div className="notice-bar success text-xs">Pemeriksaan awal terkirim. Retur menunggu diputuskan.</div>
      {returns.map((r) => (
        <div key={r.id} className="m-card space-y-2 p-3" data-testid={`m-rqc-result-${r.id}`}>
          <p className="text-[14px] font-bold">{r.number}</p>
          <p className="text-[11.5px] m-muted">Pesanan {r.order_number} · roll {(r.roll_nos || []).join(", ")}</p>
          {msg[r.id] && <div className={`notice-bar ${msg[r.id].ok ? "success" : "danger"} text-xs`} data-testid={`m-rqc-result-msg-${r.id}`}>{msg[r.id].text}</div>}
          {place === "gudang"
            ? !msg[r.id]?.ok && <button type="button" className="primary-button w-full py-2.5" disabled={busy} onClick={() => terima(r)} data-testid={`m-rqc-received-${r.id}`}>Catat diterima di gudang ini</button>
            : <button type="button" className="primary-button w-full py-2.5" onClick={() => setPick(r)} data-testid={`m-rqc-bring-${r.id}`}>Bawa barang sekarang</button>}
        </div>
      ))}
      <button type="button" className="secondary-button w-full py-2.5" onClick={onDone} data-testid="m-rqc-stay">{place === "gudang" ? "Selesai" : "Barang tetap di toko"}</button>
    </div>
  );
}
