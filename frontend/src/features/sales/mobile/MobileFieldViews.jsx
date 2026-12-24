import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import SpecialPriceRequestForm from "../../pricing/SpecialPriceRequestForm";
import ErrorNotice from "../../../components/ErrorNotice";
import { formatQty } from "../../../utils/formatters";
import KunjunganView from "../../kunjungan/KunjunganView";

/** §3-A Tahap 1 — tiga layar lapangan: Minta Harga Khusus · Kunjungan · Status Stok. */
export function MobileSpecialPrice({ selectedEntity }) {
  const [custs, setCusts] = useState([]); const [prods, setProds] = useState([]);
  const [cid, setCid] = useState(""); const [pid, setPid] = useState("");
  useEffect(() => {
    // UAT 24 Okt (P14) — pemilih pelanggan untuk pesanan: sales hanya pelanggannya sendiri (+ walk-in PT); pelanggan
    // tanpa sales masuk antrean "Pelanggan tanpa sales" di Meja Admin Sales.
    axios.get(`${API}/customers`, { params: { for_order: true, with_credit: false } }).then((r) => setCusts(Array.isArray(r.data) ? r.data : r.data.items || [])).catch(() => {});
    axios.get(`${API}/products`).then((r) => setProds(Array.isArray(r.data) ? r.data : r.data.items || [])).catch(() => {});
  }, []);
  // Audit UI 24 Okt (HP Minta Harga Khusus) — dulu hanya 2 dropdown tanpa label/penjelasan dan tombol kirim baru
  // muncul setelah keduanya dipilih. Kini: penjelasan singkat, label bertanda *, dropdown satu gaya (keduanya
  // bisa dicari), dan form harga + bukti + tombol "Ajukan" selalu terlihat.
  return (
    <div className="p-3 space-y-3" data-testid="m-special-price">
      <div className="m-card p-3 space-y-3">
        <p className="text-[12px] leading-snug text-[#6B6B73]" data-testid="m-sp-intro">Ajukan harga nego untuk satu pelanggan &amp; produk, lalu lampirkan bukti chat/penawaran. Diputus Manajer; statusnya ada di <b>Harga Khusus Saya</b>.</p>
        <label className="grid gap-1">
          <span className="field-label">Pelanggan *</span>
          <KNSelect data-testid="m-sp-customer" className="field" searchable aria-label="Pelanggan" placeholder="Pilih pelanggan" value={cid} onValueChange={setCid} options={custs.map((c) => ({ value: c.id, label: c.name }))} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Produk *</span>
          <KNSelect data-testid="m-sp-product" className="field" searchable aria-label="Produk" placeholder="Pilih produk" value={pid} onValueChange={setPid} options={prods.map((p) => ({ value: p.id, label: `${p.name}${p.variant_label ? ` · ${p.variant_label}` : ""}` }))} />
        </label>
        <SpecialPriceRequestForm compact product={prods.find((p) => p.id === pid)} customer={custs.find((c) => c.id === cid)} entityId={selectedEntity || ""} />
      </div>
    </div>
  );
}

/** Kunjungan (G6-D): komponen yang sama dengan layar komputer; rencana, masuk/keluar, tindak lanjut, dan riwayat. */
export function MobileVisits({ user, selectedEntity }) {
  return <KunjunganView hp currentUser={user} selectedEntity={selectedEntity} />;
}

export function MobileStock() {
  const [rows, setRows] = useState(null); const [q, setQ] = useState(""); const [err, setErr] = useState(null);
  const load = () => { setErr(null); axios.get(`${API}/inventory/balances`).then((r) => setRows(Array.isArray(r.data) ? r.data : r.data.items || [])).catch((e) => { setErr(e); setRows([]); }); };
  useEffect(() => { load(); }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <div className="p-3"><ErrorNotice message={err} onRetry={load} testId="m-stock-error" /></div>;   // dulu "Tidak ada stok yang cocok"
  if (rows === null) return <div className="p-6 text-center text-sm">Memuat…</div>;
  const f = rows.filter((r) => !q || `${r.product_name || ""} ${r.sku || ""}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="p-3 space-y-2" data-testid="m-stock">
      <input className="w-full rounded-lg border p-3" placeholder="Cari produk / SKU" value={q} onChange={(e) => setQ(e.target.value)} data-testid="m-stock-search" />
      {!f.length && <div className="p-6 text-center text-sm text-[#6E6E73]" data-testid="m-stock-empty">Tidak ada stok yang cocok.</div>}
      {f.slice(0, 80).map((r, i) => (
        <div key={r.id || i} className="m-card p-3 flex justify-between gap-2 text-sm" data-testid={`m-stock-row-${i}`}>
          <div className="min-w-0"><b>{r.product_name || r.product_id}</b><div className="text-xs text-[#6E6E73]">{r.warehouse_name || r.warehouse_id}</div></div>
          {/* Audit UI HP (md Status Stok) — angka dengan satuan (yard/kg bercampur) & format Indonesia (dulu "2499.56"). */}
          <div className="shrink-0 text-right tabular-nums"><div className="whitespace-nowrap"><b>{formatQty(r.available ?? r.available_qty ?? r.quantity)}</b> {r.base_unit || r.unit || ""} tersedia</div><div className="text-xs text-[#6E6E73] whitespace-nowrap">{formatQty(r.reserved ?? r.reserved_qty ?? 0)} {r.base_unit || r.unit || ""} dipesan</div></div>
        </div>
      ))}
    </div>
  );
}
