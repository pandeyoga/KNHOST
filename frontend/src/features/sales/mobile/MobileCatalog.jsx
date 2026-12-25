import { useMemo, useState } from "react";
import { ShoppingCart, MapPin } from "lucide-react";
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
import EmptyState from "../../../components/EmptyState";
import FilterSelect from "../../../components/FilterSelect";
import SearchInput from "../../../components/SearchInput";
import TombolEkatalog from "../ekatalog/TombolEkatalog";   // G8-A

export default function MobileCatalog({ data, loading, onAdd, onInspect, entityId, cart, onOpenCart,
  selectedCustomer = null, allowRollPick = true, onSelectCustomer, city = "", cityName = "", onChangeContext, onShareCatalog, cariAwal = "", sampel = false, onAkhiriSampel }) {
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
  const sedangMencari = Boolean(search.trim()) || cat !== "all";   // S-3 — hasil cari langsung di bawah kotak cari
  const memuat = loading || (katalog.loading && !katalog.items.length);

  // F1b — harga efektif pelanggan (harga khusus → pelanggan → PT → umum) dalam SATU panggilan.
  const cartIds = (cart || []).map((i) => i.product.id).join(",");   // barang keranjang ikut ditanya harganya
  const catalogIds = useMemo(() => idHargaKatalog(groups, groups.length, cartIds.split(","), Infinity), [groups, cartIds]);
  const { priceMap } = useEffectivePrices({
    customerId: selectedCustomer?.id || "", entityId: pt,
    productIds: catalogIds, delay: 450,
  });

  const cartCount = (cart || []).length;   // jumlah barang; yard dan kg tidak bisa dijumlahkan
  const cartSubtotal = (cart || []).reduce((s, it) => {
    const e = pickPrice(priceMap[it.product?.id], it.quantity);
    const unit = e && e.price != null ? Number(e.price) : Number(it.product?.price || 0);
    return s + unit * Number(it.quantity || 0);
  }, 0);

  // P1-E (S-15) — katalog yang dibuka dari "Buat sample": tombol Tambah di kartu pun memasukkan sample, bukan barang ecer.
  const tambah = sampel ? (p) => onAdd(p, 0, p.base_unit, { is_sample: true }) : onAdd;
  const handleOpen = (group) => { setActiveGroup(group); onInspect && onInspect(group.base); };

  return (
    <div data-testid="mobile-catalog">
      {/* Sticky search + categories */}
      <div className="sticky top-0 z-10 border-b border-kn-divider bg-white px-3 py-2.5">
        <SearchInput testId="mobile-catalog-search" value={search} onChange={setSearch} placeholder="Cari nama kain, kode, atau warna" />
        {city && (
          <div className="mt-1 flex items-center justify-between gap-2 text-fs-14" data-testid="mobile-site-bar">
            <span className="inline-flex items-center gap-1"><MapPin size={16} className="text-kn-text-2" aria-hidden="true" /> {cityName || "Lokasi"}</span>
            {onChangeContext && <Button jenis="teks" testId="mobile-context-change" onClick={onChangeContext}>Ganti lokasi</Button>}
          </div>
        )}
        {onSelectCustomer && (
          <MobileCustomerBar selectedCustomer={selectedCustomer} entityId={entityId}
            onSelect={onSelectCustomer} amount={cartSubtotal} />
        )}
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <FilterSelect testId="mobile-cat" ariaLabel="Kategori kain" value={cat} onChange={setCat} options={categories.map((c) => ({ key: c, label: c === "all" ? "Semua kategori" : c }))} />
          {onShareCatalog && <TombolEkatalog onOpen={onShareCatalog} />}
        </div>
      </div>

      {sampel && (
        <div className="notice-bar info mx-3 mt-3 !mb-0 items-center" data-testid="mobile-catalog-sampel">
          <span className="min-w-0 flex-1"><b>Membuat pesanan sample.</b> Barang yang ditambahkan menjadi sample.</span>
          <Button jenis="teks" testId="mobile-catalog-sampel-batal" onClick={onAkhiriSampel}>Batal</Button>
        </div>
      )}
      <div className="px-3 pt-3" style={{ paddingBottom: cartCount > 0 ? "104px" : "16px" }}>
        {!loading && !sedangMencari && <PosRecommended entityId={pt} customer={selectedCustomer} onAdd={tambah} />}
        {!loading && !sedangMencari && <DeretanEtalase entityId={pt} customerId={selectedCustomer?.id || ""} onAdd={tambah} />}
        {memuat ? (
          <div className="grid grid-cols-2 gap-2.5">
            {Array.from({ length: 6 }).map((_, i) => <div key={i} className="h-56 animate-pulse rounded-xl bg-kn-neutral-soft" />)}
          </div>
        ) : katalog.error ? (
          <EmptyState kind="error" text={katalog.error} onRetry={katalog.muatUlang} testId="mobile-catalog-error" />
        ) : groups.length === 0 ? (
          <EmptyState kind={sedangMencari ? "filtered" : "empty"} what="kain" onReset={() => { setSearch(""); setCat("all"); }} testId="mobile-catalog-empty" />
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
            <p className="text-fs-14 tabular-nums text-kn-text-2">Menampilkan {groups.length.toLocaleString("id-ID")} dari {katalog.total.toLocaleString("id-ID")} kain</p>
            <Button className="mt-2 w-full" sibuk={katalog.loading} onClick={katalog.muatLagi} testId="mobile-catalog-load-more">Muat lebih banyak</Button>
          </div>
        )}
      </div>

      {cartCount > 0 && (
        <div className="m-fab-bar">
          <button data-testid="mobile-catalog-cart-bar" onClick={onOpenCart}
            className="m-press flex min-h-touch w-full items-center justify-between rounded-xl bg-kn-action px-4 text-white shadow-lg">
            <span className="flex items-center gap-2 text-fs-14 font-semibold">
              <ShoppingCart size={17} /> Lihat keranjang ({cartCount} barang)
            </span>
            <span className="text-fs-14 font-bold tabular-nums">{formatCurrency(cartSubtotal)}</span>
          </button>
        </div>
      )}

      {activeGroup && (
        <MobileQuickView specialMap={priceMap} group={activeGroup} entityId={pt} onAdd={onAdd} customerId={selectedCustomer?.id || ""} city={city}
          rndEnforcement={data?.rnd_policy?.lifecycle_enforcement || "block"}
          allowRollPick={allowRollPick} sampel={sampel}
          onClose={() => setActiveGroup(null)} />
      )}
    </div>
  );
}
