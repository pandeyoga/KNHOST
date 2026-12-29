/**
 * PasokanPesanan (gelombang besar G5-B) — bagian Pending satu pesanan: berapa yang sudah terikat ke barang yang akan
 * datang (dokumen mana, kapan) dan berapa yang belum ada pasokannya. Angkanya dari `pasokan` di `GET /sales-orders/{id}`
 * (`pasokan_bebas.pasokan_pesanan`), jadi ikut berubah bila kedatangannya batal. Komputer dan HP memakai komponen ini.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { teksKapan } from "../../components/StokSales";
import { formatQty } from "../../utils/formatters";

export default function PasokanPesanan({ order, testId = "order-pasokan" }) {
  const [keadaan, setKeadaan] = useState({ pasokan: null, galat: "" });
  const [ulang, setUlang] = useState(0);
  const kunci = JSON.stringify((order?.backorders || []).map((b) => [b.product_id, b.backorder_qty]));
  const perlu = Boolean(order?.id && order?.has_backorder);
  useEffect(() => {
    if (!perlu) return undefined;
    let hidup = true;
    axios.get(`${API}/sales-orders/${order.id}`)
      .then((r) => { if (hidup) setKeadaan({ pasokan: r.data?.pasokan || [], galat: "" }); })
      .catch((e) => { if (hidup) setKeadaan({ pasokan: null, galat: e?.response?.data?.detail || "Asal barang Pending tidak bisa dimuat." }); });
    return () => { hidup = false; };
  }, [perlu, order?.id, order?.status, kunci, ulang]);
  if (!perlu) return null;
  // PP-28 — rollnya baru dilepas orang: stoknya bisa jadi masih ada, jadi tidak disebut "perlu dibeli" sebelum dipesan ulang
  const dilepas = (pid) => (order.backorders || []).some((b) => b.product_id === pid && b.stok_sejak && b.status !== "fulfilled");
  if (keadaan.galat) return <ErrorNotice message={keadaan.galat} onRetry={() => setUlang((n) => n + 1)} testId={`${testId}-galat`} />;
  if (!keadaan.pasokan) return <div data-testid={`${testId}-memuat`} className="h-10 animate-pulse rounded bg-kn-neutral-soft" />;
  return (
    <div data-testid={testId} className="space-y-1">
      {keadaan.pasokan.map((p) => (
        <div key={p.product_id} data-testid={`${testId}-${p.product_id}`} className="rounded bg-white px-2 py-1.5 text-fs-12 text-kn-text">
          <p className="flex items-baseline justify-between gap-2">
            <span className="min-w-0 truncate font-semibold">{p.product_name || p.sku}</span>
            <span className="shrink-0 font-bold tabular-nums text-kn-warning-text">{formatQty(p.kurang)} {p.unit} menunggu</span>
          </p>
          {p.kedatangan.map((k, i) => (
            <p key={`${k.doc_id}-${i}`} className="tabular-nums text-kn-text-2">{formatQty(k.qty)} {p.unit} dari {k.number || k.label}, {teksKapan(k)}</p>
          ))}
          {p.ditahan_lot > 0 && (
            <p className="tabular-nums text-kn-text-2">{formatQty(p.ditahan_lot)} {p.unit} ditahan dari lot lain, menunggu persetujuan toko</p>
          )}
          {p.belum_ada_pasokan > 0 && (
            <p data-testid={`${testId}-kosong-${p.product_id}`} className={`tabular-nums ${dilepas(p.product_id) ? "text-kn-text-2" : "text-kn-danger-text"}`}>
              {formatQty(p.belum_ada_pasokan)} {p.unit} {dilepas(p.product_id) ? "belum ditahan lagi sejak rollnya dilepas"
                : "belum ada pasokannya (perlu dibeli, atau dipindah dari PT atau kota lain)"}
            </p>
          )}
        </div>
      ))}
    </div>
  );
}
