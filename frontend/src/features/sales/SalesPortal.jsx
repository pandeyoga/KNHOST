import { useEffect, useMemo, useState } from "react";
import { ShoppingCart, Scissors, ShoppingBag, MapPin } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import ListToolbar from "../../components/ListToolbar";
import SearchInput from "../../components/SearchInput";
import { isSampleCart } from "../../utils/sampleOrder";
import { convFactor } from "../../utils/uom";
import { formatCurrency } from "../../utils/formatters";
import { groupByTemplate } from "../../utils/variants";
import { entityFullById } from "../../utils/entityLabel";
import { alamatUtama } from "../../utils/alamatPelanggan";
import TokoPicker from "../crm/picker/TokoPicker";
import { FacetRail, DEFAULT_FACETS } from "../pos/FacetRail";
import { PosProductCard } from "../pos/PosProductCard";
import { ReorderStrip } from "../pos/ReorderStrip";
import { DeretanEtalase, PosRecommended } from "../pos/PosHighlightStrips";
import CheckoutDrawer from "../pos/CheckoutDrawer";
import CreateCustomerModal from "../pos/CreateCustomerModal";
import PosStartGate, { loadPosCtx, savePosCtx } from "../pos/PosStartGate";
import { idHargaKatalog } from "../pos/hargaKartu";
import { useKotaJual } from "../../components/KotaSelect";
import { LOCATION_SCOPE_KEY } from "../../components/LocationScopeBar";
import { useCreditStatus } from "./mobile/MobileCustomerBar";
import TombolEkatalog from "./ekatalog/TombolEkatalog";   // G8-A
import ProductQuickView from "../../components/ProductQuickView";
import SupersedeHint from "../../components/SupersedeHint";   // PREP-A
import { ambilPelanggan, saringanKatalog, useKatalog, useSaringanKatalog } from "../../hooks/useKatalog";
import { useEffectivePrices, pickPrice } from "../../hooks/useEffectivePrices";
import { categoryOf } from "../../config/roles";

/** M6 (pemilik 16 Nov) — plafon kredit pelanggan terpilih di bilah POS: plafon · terpakai · sisa (mesin gerbang kredit
 *  yang sama dengan checkout; "terpakai" = eksposur: piutang + pesanan belum dikirim + giro − titipan). */
function PosCreditChip({ customerId }) {
  const credit = useCreditStatus(customerId, 0);
  const g = credit?.gate || {};
  const c = credit?.credit || {};
  if (!customerId || !credit) return null;
  // Gerbang kredit bisa dimatikan per PT (tidak diperiksa saat pesanan) — angka plafon tetap informasi bagi kasir.
  const limit = Number(g.limit?.credit_limit ?? c.credit_limit ?? 0);
  const used = Number(g.exposure?.total ?? c.ar_outstanding ?? 0);
  const available = Number(g.limit?.available ?? c.available_credit ?? Math.max(limit - used, 0));
  const over = limit > 0 && used > limit;
  return (
    <span data-testid="pos-credit-chip"
      className={`inline-flex flex-wrap items-center gap-x-1.5 rounded-md border px-2 py-1 text-fs-12 ${over ? "border-kn-danger-text text-kn-danger-text" : "border-kn-divider text-kn-text"}`}>
      <span className="text-kn-text-2">Plafon</span>
      <b className="tabular-nums" data-testid="pos-credit-limit">{limit > 0 ? formatCurrency(limit) : "Tanpa batas"}</b>
      <span className="text-kn-text-2">terpakai</span>
      <b className="tabular-nums" data-testid="pos-credit-used">{formatCurrency(used)}</b>
      {limit > 0 && <><span className="text-kn-text-2">sisa</span>
        <b className="tabular-nums" data-testid="pos-credit-available">{formatCurrency(available)}</b></>}
    </span>
  );
}

const PAGE_SIZE = 12;
const formatAngka = (n) => Number(n || 0).toLocaleString("id-ID");

/** Area yang dipilih di bilah "Lokasi" atas (`site:<id>`), "" bila lokasi kerja / semua / gudang. */
function headerSiteId() {
  try {
    const v = localStorage.getItem(LOCATION_SCOPE_KEY) || "";
    return v.startsWith("site:") ? v.slice(5) : "";
  } catch { return ""; }
}

export function SalesPortal({
  data, onAdd, cart, setCart,
  selectedCustomer, setSelectedCustomer, selectedAddress, setSelectedAddress,
  onCreateCustomer, onSubmitOrder, search, setSearch, onShowDetail,
  loading = false, settings = {}, paymentTerms = [], selectedEntity = "all", entities = [], user = null,
}) {
  const [facets, setFacets] = useState(DEFAULT_FACETS);
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  // UAT 24 Okt (P8, keputusan pemilik) — "Mulai jualan": LOKASI (kota) + PELANGGAN wajib dipilih sebelum katalog.
  // M7 (pemilik 16 Nov) — bila bilah atas memilih AREA ("Lokasi: Rancamalang"), POS ikut kota area itu (stok "Hanya yang ada
  // di {kota}" dihitung per kota). Bilah atas mengganti kunci layar, jadi nilai awal ini cukup.
  const [awalKota] = useState(() => { const h = headerSiteId(); return h ? { site_id: h } : loadPosCtx(); });
  const { city, setCity, cityName } = useKotaJual(awalKota);   // G1-D — "Lokasi" = kota
  const [gateForce, setGateForce] = useState(false);
  const [newCustOpen, setNewCustOpen] = useState(false);
  const [onlySite, setOnlySite] = useState(false);
  const [quickView, setQuickView] = useState({ open: false, group: null, expand: false });
  // FASE F — kebijakan penegakan lifecycle (dari `/api/rnd/meta`, dimuat di useAppActions).
  const rndEnforcement = data.rnd_policy?.lifecycle_enforcement || "block";
  // Nama entitas untuk panel Filter. WAJIB lewat `entityFullById`: `/api/entities`
  // tidak punya field `name`, jadi `?.name` dulu membuat panel menampilkan id
  // teknis `ent_ksc` ke sales.
  const entityName = entityFullById(entities.length ? entities : (data.entities || []),
                                    selectedEntity);

  // "Semua PT" = PT pelanggan: kartu, sorotan, rekomendasi, dan pesan ulang memakai PT yang sama (G5-B).
  const catalogEntityId = selectedEntity && selectedEntity !== "all"
    ? selectedEntity : (selectedCustomer?.entity_id || "");

  // G5-D — cari, saring, urut, dan pengelompokan per induk dikerjakan server; yang diterima hanya kartu yang tampil.
  // Aturan lama tetap: SKU "digantikan oleh" (PREP-A) dan BS kiloan (GRG-BSK-FIX M11) tidak ditawarkan (`jual`), barang
  // eksklusif pelanggan lain tidak tampil (`customer_id`), "stok rendah" mengikuti batas di pengaturan.
  const katalog = useKatalog({ pageSize: PAGE_SIZE, segar: data, aktif: Boolean(city && selectedCustomer), params: {
    q: search.trim(), jual: true, customer_id: selectedCustomer?.id || "", city, hanya_kota: onlySite,
    entity_id: catalogEntityId, ...saringanKatalog(facets) } });
  const opsiSaringan = useSaringanKatalog({ customerId: selectedCustomer?.id || "", aktif: Boolean(selectedCustomer) });
  const siteStock = katalog.siteStock;
  // Grup SKU → kartu (per template_id). Produk tanpa template = grup tunggal.
  const groups = useMemo(() => groupByTemplate(katalog.items), [katalog.items]);
  // S-3 — hasil cari langsung terlihat: deretan anjuran hilang saat ada kata cari atau saringan (urutan bukan saringan).
  const sedangMencari = Boolean(search.trim()) || onlySite || Object.keys(DEFAULT_FACETS).some((k) => k !== "sort" && String(facets[k]) !== String(DEFAULT_FACETS[k]));
  const memuat = loading || (katalog.loading && !katalog.items.length);

  // F1b — harga EFEKTIF per pelanggan dalam SATU panggilan (harga khusus → pelanggan →
  // PT → umum). Dulu: satu panggilan `/price-approvals/effective` per produk (≤40
  // permintaan) dan harga dasar tetap harga umum, sehingga angka di kartu bisa berbeda
  // dari angka yang tersimpan di pesanan.
  // G1-I (X1-18) — yang diminta: kartu yang sedang TAMPIL + isi keranjang.
  const catalogIds = useMemo(() => idHargaKatalog(groups, groups.length, cart.map((i) => i.product?.id), Infinity), [groups, cart]);
  const { priceMap: specialMap } = useEffectivePrices({
    customerId: selectedCustomer?.id || "",
    entityId: catalogEntityId,
    productIds: catalogIds,
    delay: 450,
  });

  const openQuickView = (group, expand = false) => setQuickView({ open: true, group, expand });
  const closeQuickView = () => setQuickView((q) => ({ ...q, open: false }));

  const cartCount = cart.length;
  const sampleMode = isSampleCart(cart);
  const cartSubtotal = cart.reduce((s, item) => {
    if (item.is_sample) {
      const sp = Number(item.sample_price) > 0 ? Number(item.sample_price) : (Number(item.sample_unit_price) > 0 ? Number(item.sample_unit_price) : (item.product.price || 0));
      return s + sp * (item.quantity || 0);
    }
    const factor = convFactor(item.product, item.unit || item.product.base_unit) ?? 1;
    // Harga dasar = harga EFEKTIF pelanggan (bukan lagi harga umum produk).
    const entry = pickPrice(specialMap[item.product.id], item.quantity);
    const basePrice = entry ? Number(entry.price) : (item.product.price || 0);
    const unit = entry?.has_special
      ? Number(entry.price)
      : Math.round(basePrice * factor * 100) / 100;
    return s + unit * (item.quantity || 0);
  }, 0);

  // Pilihan pelanggan untuk bilah atas (sekalian set alamat utama supaya checkout
  // tidak membuka dengan alamat kosong).
  // PLB-T3 — `row` = baris pemilih server (sudah membawa alamat/tim/pajak); tanpa `row` dicari di daftar dasbor.
  const pickCustomer = (id, row = null) => {
    const c = row || (data.customers || []).find((x) => x.id === id) || null;
    setSelectedCustomer(c);
    if (typeof setSelectedAddress === "function") {
      setSelectedAddress(alamatUtama(c)?.id || "");
    }
  };

  useEffect(() => {   // G5-D — pelanggan sesi ini diambil per id (dasbor tidak lagi memuat semua toko)
    const id = loadPosCtx().customer_id;
    if (selectedCustomer || !id) return undefined;
    let live = true;
    ambilPelanggan(id).then((c) => { if (live && c) pickCustomer(c.id, c); });
    return () => { live = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const gateOpen = gateForce || !city || !selectedCustomer;
  const startSelling = ({ city: kota, customer }) => {
    setCity(kota);
    pickCustomer(customer.id, customer);
    savePosCtx({ city: kota, customer_id: customer.id });
    setGateForce(false);
  };
  // SO membawa kota pemenuhan (alokasi roll: kota itu dulu, lalu urutan kota cadangan).
  const submitWithCity = (extra = {}) => onSubmitOrder({ ...extra, fulfillment_city: city });

  const customerPriceCount = Object.values(specialMap)
    .filter((v) => v?.source === "customer").length;
  const specialPriceCount = Object.values(specialMap)
    .filter((v) => v?.source === "special_approval").length;

  if (gateOpen) {
    return (
      <div data-testid="sales-portal-view">
        <PosStartGate user={user} customers={data.customers || []} initialCity={city} entityId={selectedEntity}
          initialCustomerId={selectedCustomer?.id || loadPosCtx().customer_id || ""}
          onStart={startSelling} onCreateCustomer={onCreateCustomer ? () => setNewCustOpen(true) : null} />
        <CreateCustomerModal open={newCustOpen} onClose={() => setNewCustOpen(false)} user={user} selectedEntity={selectedEntity}
          onCreated={async (customer) => { await onCreateCustomer(customer); setNewCustOpen(false); }} />
      </div>
    );
  }

  return (
    <div data-testid="sales-portal-view">
      {/* F1b — Pilih pelanggan DULU, sebelum menjelajah katalog.
          Dulu pemilih pelanggan hanya ada di dalam Checkout (dan Checkout hanya bisa
          dibuka setelah keranjang berisi), sehingga kasir tidak mungkin melihat harga
          langganan saat memilih barang. Bawaan tanpa pelanggan = harga PT/umum. */}
      <div className="mb-3 space-y-2" data-testid="pos-customer-bar">
        <div className="flex flex-wrap items-center gap-2">
          <div className="w-full sm:w-[280px]">
            <TokoPicker compact testId="pos-customer-select" entityId={selectedEntity} value={selectedCustomer}
              onPick={(row) => { pickCustomer(row.id, row); savePosCtx({ city, customer_id: row.id }); }} />
          </div>
          <PosCreditChip customerId={selectedCustomer?.id} />
          <span data-testid="pos-site-chip" className="inline-flex items-center gap-1 text-fs-14 font-semibold"><MapPin size={16} aria-hidden="true" /> {cityName || "Lokasi"}</span>
          <Button testId="pos-context-change" onClick={() => setGateForce(true)}>Ganti lokasi atau pelanggan</Button>
          <TombolEkatalog customer={selectedCustomer} />
          <label className="inline-flex min-h-11 items-center gap-2 text-fs-14" data-testid="pos-only-site-label">
            <input type="checkbox" className="h-5 w-5" checked={onlySite} onChange={(e) => setOnlySite(e.target.checked)} data-testid="pos-only-site" /> Hanya yang ada di {cityName || "lokasi ini"}
          </label>
        </div>
        <p data-testid="pos-customer-hint" className="text-fs-12 text-kn-text-2">
          {!selectedCustomer ? "Belum memilih pelanggan, harga yang tampil adalah harga PT atau umum."
            : customerPriceCount > 0 ? `${customerPriceCount} barang yang tampil memakai harga langganan ${selectedCustomer.name}${specialPriceCount > 0 ? `, ${specialPriceCount} harga khusus disetujui` : ""}.`
              : `Barang yang tampil belum punya harga langganan ${selectedCustomer.name}, memakai harga PT atau umum.`}
        </p>
      </div>

      {/* REVISI SAMPEL — penanda jenis keranjang: sales langsung tahu ini penjualan SAMPEL atau BIASA. */}
      {cartCount > 0 && (
        <div data-testid="pos-cart-kind-banner" className={`notice-bar mb-3 flex flex-wrap items-center gap-2 ${sampleMode ? "warning" : ""}`}>
          {sampleMode ? <Scissors size={16} aria-hidden="true" /> : <ShoppingBag size={16} aria-hidden="true" />}
          <span className="mr-auto">
            {cart.some((i) => i.is_sample) && !sampleMode ? "Keranjang campur sample dan ecer, pisahkan dulu di checkout sebelum membuat pesanan."
              : sampleMode ? "Keranjang pesanan sample, hanya bahan sample, paling banyak 5 yard woven atau 2 kg knitting per bahan."
                : "Keranjang pesanan biasa, per roll atau yard."}
          </span>
          <Button kecil jenis="teks" testId="pos-cart-kind-clear" onClick={() => setCart([])}>Kosongkan untuk ganti jenis</Button>
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
        <FacetRail opts={opsiSaringan} facets={facets} setFacets={setFacets} selectedEntity={selectedEntity} entityName={entityName} loading={loading} />

        <section className="min-w-0">
          {/* Judul layar ada di bilah atas; di sini langsung kotak cari dan jumlahnya. */}
          <h2 className="sr-only" data-testid="sales-portal-title">Katalog kain</h2>
          <ListToolbar testId="pos-katalog-bilah" count={<span data-testid="sales-portal-subtitle">{formatAngka(katalog.total)} barang, {formatAngka(katalog.totalVarian)} varian</span>}>
            <SearchInput testId="product-search-input" value={search} onChange={setSearch} placeholder="Cari SKU, motif, atau warna" />
          </ListToolbar>
          <SupersedeHint query={search} testId="pos-supersede-hint" onPick={(t) => setSearch(t.sku)} />

          {!sedangMencari && <ReorderStrip customer={selectedCustomer} onAdd={onAdd} entityId={catalogEntityId} />}

          {!sedangMencari && <PosRecommended entityId={catalogEntityId} customer={selectedCustomer} onAdd={onAdd} />}

          {!sedangMencari && <DeretanEtalase entityId={catalogEntityId} customerId={selectedCustomer?.id || ""} onAdd={onAdd} />}

          <div data-testid="product-grid" className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {memuat && <div className="col-span-full"><EmptyState kind="loading" what="katalog" testId="products-loading" /></div>}
            {!memuat && katalog.error && <div className="col-span-full"><ErrorNotice message={katalog.error} onRetry={katalog.muatUlang} testId="products-error" /></div>}
            {!memuat && !katalog.error && groups.length === 0 && (
              <div className="col-span-full"><EmptyState kind="filtered" what="barang" testId="products-empty" onReset={() => { setSearch(""); setFacets(DEFAULT_FACETS); setOnlySite(false); }} /></div>
            )}
            {!memuat && groups.map((group) => (
              <PosProductCard key={group.key} group={group} specialMap={specialMap} onOpen={openQuickView}
                rndEnforcement={rndEnforcement} siteStock={siteStock} siteName={cityName} city={city} />
            ))}
          </div>

          {!memuat && groups.length > 0 && (
            <div data-testid="catalog-pagination" className="mt-4 flex flex-col items-center gap-2 pb-2">
              <p className="text-fs-14 text-kn-text-2 tabular-nums">Menampilkan {formatAngka(groups.length)} dari {formatAngka(katalog.total)} barang</p>
              {katalog.hasMore && (
                <Button testId="catalog-load-more" onClick={katalog.muatLagi} sibuk={katalog.loading}>Muat lebih banyak, {formatAngka(katalog.total - groups.length)} lagi</Button>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Persistent cart button (badge: item + subtotal).
          Audit UI 24 Okt (143) — diletakkan DI ATAS tombol Bantuan (dulu menimpanya), dan halaman diberi ruang bawah
          supaya tombol "Lihat Detail & Tambah" kartu terakhir tidak tertutup. */}
      {cartCount > 0 && <div aria-hidden="true" className="h-28" />}
      {cartCount > 0 && (
        <button data-testid="floating-cart-button" onClick={() => setCheckoutOpen(true)}
          className={`fixed bottom-20 right-4 md:bottom-24 md:right-6 z-[90] flex items-center gap-3 rounded-full px-5 py-3 text-white shadow-xl transition ${sampleMode ? "bg-kn-warning-text hover:opacity-90" : "bg-kn-action hover:opacity-90"}`}>
          <span className="relative">
            {sampleMode ? <Scissors size={20} /> : <ShoppingCart size={20} />}
            <span data-testid="cart-badge-count" className={`absolute -right-2 -top-2 flex h-5 min-w-[20px] items-center justify-center rounded-full bg-white px-1 text-fs-12 font-bold ${sampleMode ? "text-kn-warning-text" : "text-kn-action"}`}>{cartCount}</span>
          </span>
          <span className="text-left">
            <span data-testid="cart-badge-kind" className="block text-fs-12 font-medium text-white">{sampleMode ? "Keranjang Sample" : "Keranjang"}</span>
            <span data-testid="cart-badge-subtotal" className="block text-fs-14 font-bold tabular-nums">{formatCurrency(cartSubtotal)}</span>
          </span>
        </button>
      )}

      <ProductQuickView
        open={quickView.open}
        group={quickView.group}
        specialMap={specialMap}
        onAdd={onAdd}
        onClose={closeQuickView}
        entityId={selectedEntity && selectedEntity !== "all" ? selectedEntity : (selectedCustomer?.entity_id || "")}
        rndEnforcement={rndEnforcement}
        cartKind={cart.length === 0 ? "" : (sampleMode ? "sample" : "regular")}
        customerId={selectedCustomer?.id || ""}
        city={city}
        // PR-T7 (#19) / G2-C1 Fase 0 (S6) — = kategori kerja `sales` server (`sales_orders.py`, `category_of`; sifat peran
        // yang diatur Admin), bukan nama peran. Izin tersendiri menunggu audit 06 S1 (Fase 2).
        allowRollPick={!(categoryOf(user?.role) === "sales" && settings?.allocation?.roll_pick_sales === false)}
      />

      <CheckoutDrawer
        open={checkoutOpen} onClose={() => setCheckoutOpen(false)}
        cart={cart} setCart={setCart} customers={data.customers || []}
        selectedCustomer={selectedCustomer} setSelectedCustomer={setSelectedCustomer}
        selectedAddress={selectedAddress} setSelectedAddress={setSelectedAddress}
        onCreateCustomer={onCreateCustomer} onSubmitOrder={submitWithCity} city={city}
        settings={settings} paymentTerms={paymentTerms} selectedEntity={selectedEntity} onShowDetail={onShowDetail} user={user}
      />
    </div>
  );
}
