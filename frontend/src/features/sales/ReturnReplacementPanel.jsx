import { useCallback, useEffect, useState } from "react";
import { Repeat } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import DecimalInput from "../../components/DecimalInput";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { isQc2 } from "./returns/qc2Labels";

// 23 Okt — formatter baku (dulu toLocaleString tanpa batas desimal → "Rp 20.998,967").
const rp = (v) => formatCurrency(v);

// LN-090 — pesanan pengganti nyata: qty dari QC (yard), harga transaksi asal, saldo retur → selisih.
export default function ReturnReplacementPanel({ ret, onChanged, onNavigate }) {
  const [pv, setPv] = useState(null);
  const [qty, setQty] = useState({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => axios.get(`${API}/sales-returns/${ret.id}/replacement`).then((r) => {
    setPv(r.data);
    setQty(Object.fromEntries(r.data.obligation.map((o) => [o.product_id, o.qty_yard ?? ""])));
  }).catch(() => setPv(null)), [ret.id]);
  // A3 retur (pelatihan 18 Nov) — penyelesaian PER ROLL "Tukar Barang" tidak mengubah tipe retur (tetap "retur"), tetapi
  // server menandai `exchange_pending` dan menerima pesanan pengganti (`return_replacement_service.create`, jalur per roll).
  // Dulu panel hanya tampil untuk tipe "penggantian" → Admin Sales tidak punya tombol [Buat pesanan pengganti] walau
  // antrean Meja Admin Sales "Retur tukar — buat pesanan pengganti" menunjuk retur ini.
  const perRoll = Object.keys(ret.roll_outcomes || {}).length > 0;
  // G6-C — yang diputus Finance per roll, bukan yang diminta toko: "Ganti barang" yang diputus Refund tidak punya pengganti.
  const isExchange = !!ret.exchange_pending || !!ret.replacement_order_id
    || (ret.return_type === "penggantian" && !isQc2(ret) && !perRoll);
  useEffect(() => { if (isExchange) load(); }, [load, isExchange, ret.updated_at]);
  if (!isExchange || !pv) return null;
  const s = pv.summary || {};
  const create = async () => {
    setErr(""); setBusy(true);
    try {
      const items = Object.entries(qty).filter(([, v]) => Number(v) > 0).map(([product_id, v]) => ({ product_id, qty_yard: Number(v) }));
      await axios.post(`${API}/sales-returns/${ret.id}/replacement-order`, { items });
      load(); onChanged?.();
    } catch (e) { setErr(apiErrorText(e, "Pesanan pengganti gagal dibuat.")); } finally { setBusy(false); }
  };
  const canCreate = (perRoll ? !!ret.exchange_pending : (!pv.order_id && ret.status === "credit_settled"))
    && canCurrent("order", "create");
  const KOLOM = [
    { key: "produk", header: "Barang", mobile: "title", wrap: true, render: (o) => o.product_name },
    { key: "grade", header: "Grade wajib", render: (o) => <span data-testid={`replacement-grade-${o.product_id}`}>{o.sold_grade || "—"}</span> },
    { key: "qc", header: "Jumlah QC", align: "right", render: (o) => `${formatQty(o.qty_base)} ${o.unit_base}` },
    { key: "wajib", header: "Kewajiban (yard)", align: "right", mobileWrap: true, render: (o) => (o.qty_yard == null
      ? <span className="whitespace-normal text-kn-warning-text" title={o.conversion_error} data-testid={`replacement-conv-missing-${o.product_id}`}>Faktor yard ke {o.unit_base} belum diatur di master produk</span>
      : formatQty(o.qty_yard)) },
    { key: "harga", header: "Harga asal", align: "right", render: (o) => `${rp(o.unit_price_base)}/${o.unit_base}` },
    { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (o) => rp(o.value) },
    { key: "ganti", header: "Pengganti (yard)", align: "right", mobileWrap: true, render: (o) => (canCreate && !o.conversion_error
      ? <DecimalInput data-testid={`replacement-qty-${o.product_id}`} aria-label={`Pengganti ${o.product_name} (yard)`} className="field w-28 text-right" value={qty[o.product_id] ?? ""}
          onChange={(v) => setQty({ ...qty, [o.product_id]: v })} /> : "—") },
  ];
  return (
    <Kotak testId="return-replacement-panel" ikon={Repeat} judul="Pesanan pengganti" kelasIsi="space-y-3 text-fs-13">
      <p className="text-kn-text-2">Kewajiban dihitung dari jumlah hasil QC (yard) dengan harga pesanan asal.</p>
      <ResponsiveTable testId="replacement-obligation-table" columns={KOLOM} rows={pv.obligation} rowKey="product_id" rowTestId={(o) => `replacement-row-${o.product_id}`} what="barang" />
      {pv.order_id && (
        <div className="space-y-0.5 rounded-md bg-kn-neutral-soft p-2.5" data-testid="replacement-summary">
          <p>Pesanan pengganti <button type="button" className="kn-tautan" data-testid="replacement-order-link" onClick={() => onNavigate?.("orders")}>{pv.order_number}</button></p>
          <p>Nilai {rp(s.replacement_total)}, saldo retur dipakai {rp(s.credit_applied)}, <b data-testid="replacement-to-bill">ditagih {rp(s.to_bill)}</b>, sisa saldo pelanggan {rp(s.remaining_credit)}</p>
          {s.credit_error && <p className="text-kn-warning-text">Saldo belum terpakai otomatis: {s.credit_error}</p>}
          <p className="text-kn-text-2">{s.rule}</p>
        </div>
      )}
      {!canCreate && !pv.order_id && <p className="text-kn-warning-text" data-testid="replacement-hint">{perRoll
        ? "Selesaikan roll sebagai Tukar Barang setelah QC; nilainya menjadi saldo untuk pesanan pengganti."
        : "Selesaikan retur sebagai Saldo pelanggan setelah QC; nilainya dipakai untuk pesanan pengganti."}</p>}
      <ErrorNotice message={err} testId="replacement-error" />
      {canCreate && <Button jenis="utama" testId="replacement-create" sibuk={busy} onClick={create}>Buat pesanan pengganti</Button>}
    </Kotak>
  );
}
