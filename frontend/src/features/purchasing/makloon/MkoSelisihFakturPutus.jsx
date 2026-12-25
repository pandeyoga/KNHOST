// G6-B (MK-2; keputusan O9-2 "… di atasnya perlu persetujuan") — faktur jasa makloon yang nilainya berselisih di atas
// toleransi PT menunggu persetujuan di tagihannya (`invoice_variance_request`). Pemegang izin menyetujui tagihan pemasok
// (`vendor_bill.approve`) memutus: setujui (konfirmasi menyebut nominal & PT) atau tolak (alasan wajib). Kontrol dua orang
// "Tagihan pemasok" dinilai server (pengaju ≠ penyetuju bila PT mewajibkan).
import { useState } from "react";
import { Scale } from "lucide-react";
import { API } from "../../../services/apiClient";
import { formatCurrency, formatDateTime } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";
import { entityShortFromCtx } from "../../../utils/entityLabel";
import useIntentKey from "../../../hooks/useIntentKey";

export default function MkoSelisihFakturPutus({ mkoId, bill, entityId, canDecide, onDone, url = "" }) {
  const rq = bill.invoice_variance_request || {};
  const [mode, setMode] = useState("");   // "" | "setuju" | "tolak"
  const [catatan, setCatatan] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("putus-selisih-faktur");
  if (rq.status !== "menunggu") return null;
  const selisih = Number(rq.amount || 0);
  const tanda = selisih > 0 ? "+" : "−";
  const kirim = async (aksi) => {
    setBusy(true); setErr("");
    // Putaran perbaikan 1 (T3-I1) — keputusan terikat pada pengajuan yang tampil: id + nominal selisihnya.
    const body = { bill_id: bill.id, catatan: catatan.trim(), request_id: rq.id || "", nominal: selisih };
    try {
      await intent.send({ aksi, ...body }, (k) => moneyPost(`${url || `${API}/makloon-orders/${mkoId}/steps/${bill.step_seq}/service-invoice`}/${aksi}`, body, k));
      setMode(""); setCatatan("");
      onDone?.();
    } catch (e) {
      const d = e.response?.data?.detail;
      setErr(typeof d === "string" ? d : (d?.message || "Keputusan gagal disimpan."));
    } finally { setBusy(false); }
  };
  return (
    <div className="mt-1.5 rounded-lg bg-kn-warning-soft p-2 text-fs-12 text-kn-warning-text" data-testid={`mko-selisih-${bill.id}`}>
      <p className="flex items-center gap-1 font-semibold"><Scale size={12} /> Menunggu persetujuan selisih faktur</p>
      <p className="mt-0.5 tabular-nums">
        Faktur {rq.supplier_invoice_no}: {formatCurrency(rq.net_amount || 0)} · selisih {tanda}{formatCurrency(Math.abs(selisih))}
        {rq.pct != null ? ` (${Math.abs(Number(rq.pct)).toLocaleString("id-ID", { maximumFractionDigits: 2 })} %)` : ""}
        {" "}· toleransi PT {Number(rq.tolerance_pct || 0).toLocaleString("id-ID")} %
      </p>
      <p className="mt-0.5 text-kn-text-2">Diajukan {rq.requested_by} · {formatDateTime(rq.requested_at)} · alasan: {rq.alasan}</p>
      {canDecide && mode === "" && (
        <div className="mt-1.5 flex flex-wrap gap-2">
          <button type="button" className="primary-button btn-sm" data-testid={`mko-selisih-setujui-${bill.id}`} onClick={() => setMode("setuju")}>Setujui selisih</button>
          <button type="button" className="secondary-button btn-sm" data-testid={`mko-selisih-tolak-${bill.id}`} onClick={() => setMode("tolak")}>Tolak</button>
        </div>
      )}
      {mode === "setuju" && (
        <div className="mt-1.5" data-testid={`mko-selisih-konfirmasi-${bill.id}`}>
          <p className="font-semibold">
            Setujui selisih {tanda}{formatCurrency(Math.abs(selisih))} untuk tagihan {bill.bill_number} ({entityShortFromCtx(entityId)})?
            Hutang ke mitra menjadi {formatCurrency(Number(rq.net_amount || 0) + Number(rq.ppn_amount || 0))} dan nilai kain hasil ikut berubah.
          </p>
          <input className="field mt-1" data-testid={`mko-selisih-catatan-${bill.id}`} value={catatan} onChange={(e) => setCatatan(e.target.value)} placeholder="Catatan (opsional)" />
          <div className="mt-1.5 flex gap-2">
            <button type="button" className="primary-button btn-sm" disabled={busy} data-testid={`mko-selisih-ya-${bill.id}`} onClick={() => kirim("approve")}>{busy ? "Menyimpan…" : "Ya, setujui"}</button>
            <button type="button" className="secondary-button btn-sm" disabled={busy} onClick={() => { setMode(""); setErr(""); }}>Batal</button>
          </div>
        </div>
      )}
      {mode === "tolak" && (
        <div className="mt-1.5" data-testid={`mko-selisih-form-tolak-${bill.id}`}>
          <input className="field" data-testid={`mko-selisih-alasan-tolak-${bill.id}`} value={catatan} onChange={(e) => setCatatan(e.target.value)} placeholder="Alasan penolakan (wajib, min. 5 huruf)" />
          <div className="mt-1.5 flex gap-2">
            <button type="button" className="secondary-button btn-sm" disabled={busy || catatan.trim().length < 5} data-testid={`mko-selisih-kirim-tolak-${bill.id}`} onClick={() => kirim("reject")}>{busy ? "Menyimpan…" : "Tolak selisih"}</button>
            <button type="button" className="secondary-button btn-sm" disabled={busy} onClick={() => { setMode(""); setErr(""); }}>Batal</button>
          </div>
        </div>
      )}
      {err && <p className="mt-1 text-kn-danger-text" data-testid={`mko-selisih-error-${bill.id}`}>{err}</p>}
    </div>
  );
}
