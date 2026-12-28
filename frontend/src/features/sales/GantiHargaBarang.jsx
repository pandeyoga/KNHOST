/**
 * GantiHargaBarang (PP-08, keputusan pemilik A13) — jalan pintas ke Harga per PT dari kartu barang.
 *
 * Harga barang yang SUDAH ADA hanya diganti lewat satu pintu (`SetPriceModal`, `POST /pricelist`): satu PT atau semua PT sekaligus. Kartu SKU,
 * Data SKU, dan "Isi harga" di rincian varian membuka jendela yang sama; tidak ada kotak harga lain yang menulis harga umumnya diam-diam.
 */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { can } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { apiErrorText } from "../../utils/apiError";
import { entityShortById } from "../../utils/entityLabel";
import { notifySuccess } from "../../utils/feedback";
import usePriceEntity from "./usePriceEntity";
import { SetPriceModal } from "./PricelistModals";

/** Baris `SetPriceModal` dari harga tiap PT. */
export const barisHarga = (d, entityId) => {
  const pt = (d.pt || []).find((x) => x.entity_id === entityId);
  return { product_id: d.product_id, sku: d.sku, product_name: d.product_name, base_unit: d.base_unit, global_price: d.global_price,
    entity_price: pt?.source === "entity" ? pt.price : null };
};

export default function GantiHargaBarang({ productId, permissions, onSaved, teks = "Ganti harga", jenis = "biasa", testId = "ganti-harga" }) {
  const { selectedEntity, entities } = useEntityScope();
  const entityId = usePriceEntity(selectedEntity, entities) || (entities || [])[0]?.id || "";
  const [row, setRow] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  if (!can(permissions, "pricelist", "manage")) return null;
  const buka = async () => {
    setSibuk(true); setGalat("");
    try { setRow(barisHarga((await axios.get(`${API}/pricelist/tiap-pt`, { params: { product_id: productId } })).data || {}, entityId)); }
    catch (e) { setGalat(apiErrorText(e, "Harga barang belum bisa dibuka.")); } finally { setSibuk(false); }
  };
  const nama = entityShortById(entities, entityId, "PT");
  return <>
    {jenis === "tautan" ? <button type="button" className="link-button -my-0.5" data-testid={testId} disabled={sibuk} onClick={buka}>{teks}</button>
      : <Button kecil sibuk={sibuk} testId={testId} onClick={buka}>{teks}</Button>}
    <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
    {row && <SetPriceModal row={row} entityId={entityId} entityName={nama} onClose={() => setRow(null)}
      onSaved={(semua) => { setRow(null); notifySuccess(`Harga ${row.product_name} tersimpan untuk ${semua ? "semua PT" : nama}.`); onSaved?.(); }} />}
  </>;
}
