import { useState } from "react";
import { Layers } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime, formatQty } from "../../utils/formatters";
import { tanyaPenyetuju } from "../pos/PilihanLot";
import { isClosedSo } from "./soStatusView";

/**
 * G1-D (keputusan pemilik 7) — toko "wajib satu lot": sisa dari lot berbeda menunggu persetujuan TOKO. Tombol mencatat
 * nama orang toko yang setuju, lalu server langsung mencoba mencadangkan sisanya. Sama untuk komputer & HP.
 */
const daftarLot = (lots) => (lots || []).map((x) => (typeof x === "string" ? x : x?.lot)).filter(Boolean).join(", ");

export default function OrderLotApproval({ order, user, onChanged, testPrefix = "order-lot" }) {
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState(null);
  const tunggu = isClosedSo(order) ? [] : (order.backorders || []).filter((b) => Number(b.backorder_qty) > 0 && (b.lot_hold || (b.lot_wait && !b.versi_wait)));   // VP-3 — yang menunggu versi warna ada di OrderVersiWarna
  const riwayat = order.lot_approvals || [];
  if (!tunggu.length && !riwayat.length && !msg) return null;
  const bisa = can(user?.permissions, "order", "update");
  const barang = (pid) => (order.items || []).find((i) => i.product_id === pid) || {};
  const satuan = (pid) => barang(pid).base_unit || barang(pid).unit || "";

  const setuju = async (b) => {
    const lots = daftarLot(b.lot_hold?.lots);
    const nama = await tanyaPenyetuju(`${b.product_name}${lots ? `: lot ${lots}` : ""}. Sisa pesanan langsung dicadangkan dari lot berbeda.`);
    if (nama === null) return;
    setBusy(b.product_id); setMsg(null);
    try {
      const r = await axios.post(`${API}/sales-orders/${order.id}/lot-approval`, { product_id: b.product_id, approved_by: nama });
      const terisi = Number(r.data?.filled_qty || 0);
      setMsg({ ok: true, text: terisi > 0
        ? `Persetujuan dicatat. ${formatQty(terisi)} ${satuan(b.product_id)} dicadangkan dari lot lain.`
        : r.data?.busy ? "Persetujuan dicatat. Pesanan sedang diproses, sisanya dicadangkan otomatis."
          : "Persetujuan dicatat. Stoknya sedang tidak ada, sisanya dicadangkan begitu barang tersedia." });
      onChanged?.();
    } catch (e) { setMsg({ ok: false, text: apiErrorText(e, "Persetujuan belum tercatat.") }); } finally { setBusy(""); }
  };

  return (
    <section data-testid={`${testPrefix}-panel`} className="rounded-md border border-kn-divider bg-white p-2.5">
      <p className="flex items-center gap-1.5 text-fs-12 font-semibold text-kn-text"><Layers size={13} className="text-kn-warning-text" aria-hidden="true" /> Satu lot per kiriman</p>
      {tunggu.map((b) => (
        <div key={b.id || b.product_id} data-testid={`${testPrefix}-wait-${b.product_id}`} className="mt-1.5 rounded-md bg-kn-warning-soft px-2.5 py-2">
          <p className="text-fs-12 text-kn-warning-text">
            <b>{b.product_name}</b>: {b.lot_hold
              ? `${formatQty(b.lot_hold.qty)} ${satuan(b.product_id)} ada di lot lain${daftarLot(b.lot_hold.lots) ? ` (${daftarLot(b.lot_hold.lots)})` : ""}, menunggu persetujuan toko.`
              : `menunggu satu lot yang cukup untuk ${formatQty(b.backorder_qty)} ${satuan(b.product_id)}.`}
          </p>
          {!bisa && <p className="mt-1 text-fs-12 font-semibold text-kn-warning-text">Minta sales mencatat persetujuan toko.</p>}
          {bisa && (
            <button type="button" className="secondary-button mt-1.5 min-h-[44px] w-full justify-center sm:min-h-0 sm:w-auto" disabled={!!busy}
              data-testid={`${testPrefix}-approve-${b.product_id}`} onClick={() => setuju(b)}>
              {busy === b.product_id ? "Mencatat…" : "Toko setuju lot berbeda"}
            </button>
          )}
        </div>
      ))}
      {msg && <p role="status" data-testid={`${testPrefix}-message`} className={`mt-1.5 text-fs-12 ${msg.ok ? "text-kn-success-text" : "text-kn-danger-text"}`}>{msg.text}</p>}
      {riwayat.map((a) => (
        <p key={a.id} data-testid={`${testPrefix}-history-${a.id}`} className="mt-1.5 text-fs-12 text-kn-text-2">
          <b className="text-kn-text">{a.approved_by}</b> (toko) setuju lot berbeda untuk {barang(a.product_id).product_name || "barang ini"}{daftarLot(a.lots) ? `: ${daftarLot(a.lots)}` : ""}. Dicatat {a.by} · {formatDateTime(a.at)}{a.note ? ` · ${a.note}` : ""}
        </p>
      ))}
    </section>
  );
}
