import { useCallback, useEffect, useState } from "react";
import { Wand2 } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import MoneyInput from "../../components/MoneyInput";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import DecimalInput from "../../components/DecimalInput";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import useIntentKey from "../../hooks/useIntentKey";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { internalPriceBulk, internalPriceMissing } from "./internalPriceApi";
import { parseMoney } from "../../utils/parseMoney";

const num = (v) => parseMoney(v) || 0;
const KOLOM_UNDUH = [{ key: "sku", header: "Kode" }, { key: "product_name", header: "Barang" }, { key: "seller_stock", header: "Stok penjual", type: "num" },
  { key: "unit", header: "Satuan" }, { key: "sell_price", header: "Harga jual penjual", type: "money" }];

/** Isi massal harga internal satu arah PT: daftar barang tanpa harga → isi harga → simpan sekaligus. */
export default function InternalPriceBulkPanel({ seller, buyer, cariAwal = "", canSet, onSaved, saringan }) {
  const [onlyStock, setOnlyStock] = useState(true);
  const [data, setData] = useState(null);
  const [prices, setPrices] = useState({});
  const [pct, setPct] = useState(70);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [gagal, setGagal] = useState("");
  const intent = useIntentKey("icp-massal");   // PK-12 — satu niat simpan massal = satu Idempotency-Key

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await internalPriceMissing({ seller_entity_id: seller, buyer_entity_id: buyer, only_stock: onlyStock }));
      setPrices({}); setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat barang tanpa harga internal.")); }
    finally { setLoading(false); }
  }, [seller, buyer, onlyStock]);
  useEffect(() => { load(); }, [load]);

  const d = useDaftarLokal(data?.rows, ["sku", "product_name"]);
  const { setQ } = d;
  useEffect(() => { if (cariAwal) setQ(cariAwal); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const filled = Object.entries(prices).filter(([, v]) => num(v) > 0);

  const fillPct = () => setPrices((cur) => {
    const next = { ...cur };
    d.shown.forEach((r) => { if (r.sell_price > 0 && !num(next[r.product_id])) next[r.product_id] = String(Math.round(r.sell_price * pct / 100)); });
    return next;
  });

  async function save() {
    setBusy(true); setGagal("");
    try {
      const body = { seller_entity_id: seller, buyer_entity_id: buyer,
        items: filled.map(([product_id, v]) => ({ product_id, unit_price: num(v) })) };
      const res = await intent.send(body, (k) => internalPriceBulk(body, k));
      notifySuccess(`${res.count} harga internal tersimpan.`);
      await load(); onSaved?.();
    } catch (e) { setGagal(apiErrorText(e, "Gagal menyimpan harga internal.")); }
    finally { setBusy(false); }
  }

  return (
    <div data-testid="ic-bulk-panel" className="space-y-3">
      <ErrorNotice message={gagal} onDismiss={() => setGagal("")} testId="ic-bulk-error" />
      {/* G4-08 — "sudah ada harga" dihitung pada himpunan barang yang sama (belum + sudah = barang yang diperiksa). */}
      <ListToolbar testId="ic-bulk-bilah" count={<span data-testid="ic-bulk-count">{data ? `${data.total} belum ada harga, ${data.priced} sudah` : ""}</span>}
        actions={canSet && <Button jenis="utama" testId="ic-bulk-save" sibuk={busy} disabled={!filled.length} onClick={save}>{`Simpan ${filled.length} harga`}</Button>}>
        {saringan}
        <SearchInput value={d.q} onChange={setQ} placeholder="Cari kode atau nama barang" testId="ic-bulk-search" />
        <FilterSelect value={onlyStock ? "stok" : ""} onChange={(v) => setOnlyStock(v === "stok")} ariaLabel="Barang" testId="ic-bulk-only-stock"
          options={[{ key: "stok", label: "Barang ber-stok di penjual" }, { key: "", label: "Semua barang aktif" }]} />
      {canSet && (
        <div className="flex basis-full flex-wrap items-center gap-2 text-fs-13">
          <label htmlFor="ic-bulk-pct-input">Isi yang kosong dengan</label>
          <DecimalInput id="ic-bulk-pct-input" data-testid="ic-bulk-pct" min={1} max={500} className="field !w-[84px] text-right"
            value={pct} onChange={(v) => setPct(num(v))} />
          <span>% dari harga jual</span>
          <Button icon={Wand2} testId="ic-bulk-fill-pct" onClick={fillPct} disabled={!d.shown.length || pct <= 0}>Isi harga</Button>
        </div>
      )}
      </ListToolbar>
      <ResponsiveTable testId="ic-bulk" rows={d.pageRows} rowKey="product_id" rowTestId={(r) => `ic-bulk-row-${r.product_id}`} what="barang tanpa harga"
        loading={loading} error={error} onRetry={load} filtered={Boolean(d.q)} onReset={() => setQ("")}
        empty={data?.candidates === 0 ? (onlyStock ? "Tidak ada barang ber-stok di PT penjual." : "Tidak ada barang aktif.") : "Semua barang di arah ini sudah punya harga internal."}
        columns={[
          { key: "product_name", header: "Barang", wrap: true, mobile: "title", render: (r) => <b>{r.product_name}</b> },
          { key: "sku", header: "Kode", mobile: "subtitle" },
          { key: "seller_stock", header: "Stok penjual", align: "right", render: (r) => `${formatQty(r.seller_stock)} ${r.unit}` },
          { key: "sell_price", header: "Harga jual penjual", align: "right", render: (r) => (r.sell_price > 0 ? formatCurrency(r.sell_price) : "Belum ada harga") },
          { key: "harga", header: "Harga internal", align: "right", lebar: 190, render: (r) => (canSet
            ? <MoneyInput testId={`ic-bulk-price-${r.product_id}`} showPreview={false} value={prices[r.product_id] || ""} aria-label={`Harga internal ${r.product_name}`}
              onChange={(v) => setPrices((cur) => ({ ...cur, [r.product_id]: v }))} /> : "Belum ada harga") },
        ]}
        footer={<PaginationBar {...d.pager} label="barang" testId="ic-bulk-pager"
          exportConfig={{ columns: KOLOM_UNDUH, rows: d.pageRows, fetchAll: async () => d.shown, filename: "barang-tanpa-harga-internal" }} />} />
    </div>
  );
}
