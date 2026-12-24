import { useMemo, useState } from "react";
import { Search, ShoppingCart, PackageX, MapPin } from "lucide-react";
import { MobileProductCard } from "../../pos/mobile/MobileProductCard";
import { DeretanEtalase, PosRecommended } from "../../pos/PosHighlightStrips";
import { groupByTemplate } from "../../../utils/variants";
import { useKatalog, useSaringanKatalog } from "../../../hooks/useKatalog";
import { idHargaKatalog } from "../../pos/hargaKartu";
import MobileQuickView from "./MobileQuickView";
import { formatCurrency } from "../../../utils/formatters";
import { useEffectivePrices, pickPrice } from "../../../hooks/useEffectivePrices";
import MobileCustomerBar from "./MobileCustomerBar";
import Button from "../../../components/Button";
import TombolEkatalog from "../ekatalog/TombolEkatalog";   // G8-A

export default function MobileCatalog({ data, loading, onAdd, onInspect, entityId, cart, onOpenCart,
  selectedCustomer = null, allowRollPick = true, onSelectCustomer, city = "", cityName = "", onChangeContext, onShareCatalog, cariAwal = "" }) {
  const [search, setSearch] = useState(cariAwal);
  const pt = entityId && entityId !== "all" ? entityId : (selectedCustomer?.entity_id || "");   // "Semua PT" = PT pelanggan (G5-B)
  const [cat, setCat] = useState("all");
  const [activeGroup, setActiveGroup] = useState(null);

  // G5-D — cari & saring di server, kartu dimuat per halaman (dulu semua barang disaring di HP). UAT 24 Okt (P8): `city`
  // membawa stok kota pilihan; P1.3 & M11: barang eksklusif pelanggan lain, SKU tergantikan, dan BS kiloan tidak tampil.
  const katalog = useKatalog({ pageSize: 20, segar: data, params: { q: search.trim(), jual: true,
    category: cat === "all" ? "" : cat, customer_id: selectedCustomer?.id || "", city,
    entity_id: pt } });
  const opsi = useSaringanKatalog({ customerId: selectedCustomer?.id || "" });
  const categories = ["all", ...opsi.categories];
  const siteStock = katalog.siteStock;
  const groups = useMemo(() => groupByTemplate(katalog.items), [katalog.items]);
  const memuat = loading || (katalog.loading && !katalog.items.length);

  // F1b — harga efektif pelanggan (harga khusus → pelanggan → PT → umum) dalam SATU panggilan.
  const cartIds = (cart || []).map((i) => i.product.id).join(",");   // barang keranjang ikut ditanya harganya
  const catalogIds = useMemo(() => idHargaKatalog(groups, groups.length, cartIds.split(","), Infinity), [groups, cartIds]);
  const { priceMap } = useEffectivePrices({
    customerId: selectedCustomer?.id || "", entityId: pt,
    productIds: catalogIds, delay: 450,
  });

  const cartCount = (cart || []).reduce((s, it) => s + Number(it.quantity || 0), 0);
  const cartSubtotal = (cart || []).reduce((s, it) => {
    const e = pickPrice(priceMap[it.product?.id], it.quantity);
    const unit = e && e.price != null ? Number(e.price) : Number(it.product?.price || 0);
    return s + unit * Number(it.quantity || 0);
  }, 0);

  const handleOpen = (group) => { setActiveGroup(group); onInspect && onInspect(group.base); };

  return (
    <div data-testid="mobile-catalog">
      {/* Sticky search + categories */}
      <div className="sticky top-0 z-10 border-b border-[#EFF0F2] bg-white px-3 py-2.5">
        <div className="flex items-center gap-2 rounded-xl bg-[#F2F3F5] px-3 py-2">
          <Search size={15} className="text-[#8E8E93]" />
          <input data-testid="mobile-catalog-search" value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder="Cari produk, SKU, warna…"
            className="w-full bg-transparent text-[13px] text-[#1C1C1E] outline-none placeholder:text-[#8E8E93]" />
        </div>
        {city && (
          <div className="mt-2 flex items-center justify-between gap-2 text-[11.5px]" data-testid="mobile-site-bar">
            <span className="inline-flex items-center gap-1 font-semibold text-[#0058CC]"><MapPin size={12} /> {cityName || "Lokasi"}</span>
            {onChangeContext && <button type="button" className="font-semibold text-[#0058CC] underline" data-testid="mobile-context-change" onClick={onChangeContext}>Ganti lokasi / pelanggan</button>}
          </div>
        )}
        {onSelectCustomer && (
          <MobileCustomerBar selectedCustomer={selectedCustomer} entityId={entityId}
            onSelect={onSelectCustomer} amount={cartSubtotal} />
        )}
        {onShareCatalog && <div className="mt-2 flex"><TombolEkatalog onOpen={onShareCatalog} /></div>}
        <div className="no-scrollbar mt-2 flex gap-2 overflow-x-auto">
          {categories.map((c) => (
            <button key={c} data-testid={`mobile-cat-${c}`} onClick={() => setCat(c)}
              className={`whitespace-nowrap rounded-full border px-3 py-1.5 text-[12px] font-semibold transition ${cat === c ? "border-[#0058CC] bg-[#0058CC] text-white" : "border-[#E5E5EA] bg-white text-[#3A3A3C]"}`}>
              {c === "all" ? "Semua" : c}
            </button>
          ))}
        </div>
      </div>

      <div className="px-3 pt-3" style={{ paddingBottom: cartCount > 0 ? "104px" : "16px" }}>
        {!loading && <PosRecommended entityId={pt} customer={selectedCustomer} onAdd={onAdd} />}
        {!loading && <DeretanEtalase entityId={pt} customerId={selectedCustomer?.id || ""} onAdd={onAdd} />}
        {memuat ? (
          <div className="grid grid-cols-2 gap-2.5">
            {Array.from({ length: 6 }).map((_, i) => <div key={i} className="h-56 animate-pulse rounded-xl bg-[#ECEDF0]" />)}
          </div>
        ) : katalog.error ? (
          <div role="alert" data-testid="mobile-catalog-error" className="py-12 text-center text-[13px] text-kn-danger-text">
            <p>{katalog.error}</p>
            <button type="button" className="secondary-button mt-2 min-h-[44px]" onClick={katalog.muatUlang}>Coba lagi</button>
          </div>
        ) : groups.length === 0 ? (
          <div data-testid="mobile-catalog-empty" className="flex flex-col items-center gap-2 py-16 text-center m-muted">
            <PackageX size={32} className="text-[#C7C7CC]" />
            <p className="text-[13px] font-medium">Tidak ada produk cocok.</p>
            <p className="text-[11.5px]">Coba kata kunci atau kategori lain.</p>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2.5">
            {groups.map((g) => (
              <MobileProductCard specialMap={priceMap} key={g.key} group={g} onOpen={handleOpen}
                rndEnforcement={data?.rnd_policy?.lifecycle_enforcement || "block"} siteStock={siteStock} siteName={cityName} city={city} />
            ))}
          </div>
        )}
        {!memuat && katalog.hasMore && (
          <div className="mt-3 text-center">
            <p className="text-fs-12 tabular-nums text-kn-text-2">Menampilkan {groups.length.toLocaleString("id-ID")} dari {katalog.total.toLocaleString("id-ID")} produk</p>
            <Button className="mt-2 w-full" sibuk={katalog.loading} onClick={katalog.muatLagi} testId="mobile-catalog-load-more">Muat lebih banyak</Button>
          </div>
        )}
      </div>

      {cartCount > 0 && (
        <div className="m-fab-bar">
          <button data-testid="mobile-catalog-cart-bar" onClick={onOpenCart}
            className="m-press flex w-full items-center justify-between rounded-xl bg-[#1C1C1E] px-4 py-3 text-white shadow-lg">
            <span className="flex items-center gap-2 text-[13px] font-semibold">
              <ShoppingCart size={17} /> Lihat Keranjang ({cartCount})
            </span>
            <span className="text-[14px] font-bold tabular-nums">{formatCurrency(cartSubtotal)}</span>
          </button>
        </div>
      )}

      {activeGroup && (
        <MobileQuickView specialMap={priceMap} group={activeGroup} entityId={pt} onAdd={onAdd} customerId={selectedCustomer?.id || ""} city={city}
          rndEnforcement={data?.rnd_policy?.lifecycle_enforcement || "block"}
          allowRollPick={allowRollPick}
          onClose={() => setActiveGroup(null)} />
      )}
    </div>
  );
}
