import { Plus, Repeat, Lock } from "lucide-react";
import Button from "../../components/Button";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { blocksOrder, lifecycleLabel } from "../../utils/lifecycle";
import { onImageError, productImage } from "../../utils/productImage";
import { displaySku, maskedSkuTitle } from "./skuDisplay";
import { hargaKartu } from "./hargaKartu";
import { datangKartu } from "./datangKartu";
import StockFigures, { figuresForGroup } from "../../components/StockFigures";
import { labelVersi, semuaVersi, variantLabel } from "../../utils/variants";
import TitikWarna, { DeretWarna } from "../../components/TitikWarna";
import StatusBadge from "../../components/StatusBadge";

/**
 * EPIC-VAR — kartu produk POS (group-aware & ringkas).
 * Kartu menampilkan grup produk (1+ varian). Klik gambar / "Tambah"("Pilih Varian")
 * / "Detail" semuanya membuka ProductQuickView (popup) — qty, satuan, varian, dan
 * detail stok dipindahkan ke popup.
 *
 * FASE F — varian yang masih di alur R&D (lifecycle ≠ produksi) ditandai jelas
 * "Belum boleh dijual" supaya sales tidak menabrak penolakan di ujung checkout.
 */
export function PosProductCard({ group, specialMap = {}, onOpen, reorder, rndEnforcement = "block", siteStock = null, siteName = "", city = "" }) {
  const rep = group.base;
  const makloonQty = semuaVersi(group.variants).reduce((s, v) => s + Number(v.makloon_reserved_qty || 0), 0);
  // G5-B (S11) — hanya bagian yang belum terikat pesanan; yang terikat ada di rincian stok.
  const datangBebas = datangKartu(group);
  // FIX-2 (B1 UI-06/UI-40, B3a STK-10/STK-13) — dua angka {LOKAL, GLOBAL} dari satu layanan; ambang "stok rendah"
  // dari server (dulu ≤ 40 diketik di sini, server < 100). Tombol jual mati hanya bila GLOBAL habis.
  const fig = figuresForGroup(group, { siteStock, siteName, entityName: group.stockEntityName });
  const availState = fig.badge.key === "habis" ? "habis" : "ready";
  const availLabel = fig.badge.text;
  const anySpecial = group.variants.some((v) => specialMap[v.id]?.has_special);
  // F1b — kartu juga menandai harga LANGGANAN pelanggan (bukan cuma harga khusus),
  // supaya sales tahu kenapa angka di kartu berbeda dari daftar harga umum.
  const anyCustomer = !anySpecial
    && group.variants.some((v) => specialMap[v.id]?.source === "customer");
  const isExclusive = group.variants.some((v) => v.exclusivity === "sales_tertentu");
  const customerExclusive = group.variants.find((v) => v.exclusive_customer_id);
  const blockedVariants = group.variants.filter((v) => blocksOrder(v, rndEnforcement));
  const allBlocked = blockedVariants.length > 0 && blockedVariants.length === group.variants.length;
  // F1b — kartu WAJIB menampilkan harga yang benar-benar akan dipakai. Dulu kartu
  // memasang lencana "Harga pelanggan" tetapi angkanya tetap harga UMUM, jadi layar
  // menjanjikan satu harga dan pesanan menyimpan harga lain.
  const { hasEff, effMin, effMax, kosong } = hargaKartu(group, specialMap);
  const listChanged = hasEff && group.priceMax !== 0 && (effMin !== group.priceMin || effMax !== group.priceMax);
  const priceText = group.isMulti && effMin !== effMax
    ? `${formatCurrency(effMin)} – ${formatCurrency(effMax)}`
    : formatCurrency(effMin);
  const listText = group.isMulti && group.priceMin !== group.priceMax
    ? `${formatCurrency(group.priceMin)} – ${formatCurrency(group.priceMax)}`
    : formatCurrency(group.priceMin);
  const open = (expand = false) => onOpen(group, expand);

  return (
    <article data-testid={`product-card-${rep.id}`} className="product-card flex flex-col">
      <button data-testid={`product-image-button-${rep.id}`} className="relative block w-full text-left" onClick={() => open(true)}>
        <img data-testid={`product-image-${rep.id}`} src={productImage(rep)} onError={onImageError} alt={group.name} className="product-image" loading="lazy" decoding="async" />
        {rep.grade && <span data-testid={`product-grade-${rep.id}`} className="absolute right-2 top-2 rounded-md bg-black/85 px-1.5 py-0.5 text-fs-12 font-semibold text-white">{rep.grade}</span>}
        {group.isMulti && (
          <span data-testid={`product-variant-count-${rep.id}`} className="absolute left-2 top-2 inline-flex items-center gap-1 rounded-full bg-kn-action px-2 py-0.5 text-fs-12 font-semibold text-white">{group.variants.length} varian</span>
        )}
        {anySpecial && (
          <span data-testid={`product-special-badge-${rep.id}`} className="absolute left-2 bottom-2 rounded-full bg-kn-special-text px-2 py-0.5 text-fs-12 font-semibold text-white">Harga khusus</span>
        )}
        {anyCustomer && (
          <span data-testid={`product-customer-price-badge-${rep.id}`} className="absolute left-2 bottom-2 rounded-full bg-kn-action px-2 py-0.5 text-fs-12 font-semibold text-white">Harga pelanggan</span>
        )}
        {allBlocked && (
          <span data-testid={`product-lifecycle-badge-${rep.id}`}
            className="absolute inset-x-2 top-1/2 -translate-y-1/2 rounded-md bg-kn-warning-text px-2 py-1 text-center text-fs-12 font-semibold text-white">
            {lifecycleLabel(rep)}, belum boleh dijual
          </span>
        )}
        {reorder && (
          <span className="absolute right-2 bottom-2 inline-flex items-center gap-1 rounded-full bg-black/80 px-2 py-0.5 text-fs-12 font-semibold text-white"><Repeat size={10} /> {reorder.reorder_count}×</span>
        )}
      </button>
      <div className="flex flex-1 flex-col p-3">
        <p data-testid={`product-sku-${rep.id}`} className="text-fs-12 font-semibold text-kn-action" title={group.isMulti ? undefined : maskedSkuTitle(rep.sku)}>{group.isMulti ? rep.category : displaySku(rep.sku)}</p>
        {isExclusive && (
          <span data-testid={`product-exclusive-badge-${rep.id}`}
            className="mt-1 inline-flex w-fit items-center gap-1 rounded-full bg-kn-special-text px-2 py-0.5 text-fs-12 font-semibold text-white">
            <Lock size={10} /> Eksklusif, PO sendiri
          </span>
        )}
        {customerExclusive && (
          <span data-testid={`product-customer-exclusive-badge-${rep.id}`} title="SKU hasil pesanan khusus, hanya boleh dijual ke pelanggan ini"
            className="mt-1 inline-flex w-fit items-center gap-1 rounded-full bg-kn-warning-text px-2 py-0.5 text-fs-12 font-semibold text-white">
            <Lock size={10} /> Eksklusif: {customerExclusive.exclusive_customer_name || "pelanggan OD"}
          </span>
        )}
        <h3 data-testid={`product-name-${rep.id}`} className="mt-0.5 text-fs-14 font-semibold leading-tight line-clamp-2">{group.name}</h3>
        <p className="mt-0.5 flex min-w-0 items-center gap-1.5 text-fs-12 text-kn-text-2">
          {group.isMulti ? <DeretWarna barang={group.variants} testId={`product-warna-${rep.id}`} /> : <TitikWarna barang={rep} testId={`product-warna-${rep.id}`} />}
          <span className="truncate">{group.isMulti ? `${group.variants.length} pilihan ${rep.grade ? "warna/grade" : "warna"}` : [rep.category, rep.color].filter(Boolean).join(", ")}</span>
        </p>

        <div className="mt-2 flex items-center justify-between gap-2">
          <p data-testid={`product-price-${rep.id}`} className="text-fs-14 font-semibold tabular-nums text-kn-text">
            {/* G1-I (X1-18) — 0 = belum ada harga (harga tersamar = bukan angka, tetap "Rp ••••"). */}
            {kosong ? <span className="text-fs-12 text-kn-warning-text">{kosong}</span>
              : <>{priceText}<span className="text-fs-12 font-medium text-kn-text-2">/{rep.base_unit || "meter"}</span></>}
            {listChanged && (
              <span data-testid={`product-list-price-${rep.id}`} className="ml-1 block text-fs-12 font-normal text-kn-text-2 line-through">{listText}</span>
            )}
          </p>
          <StatusBadge tone={fig.badge.tone} label={availLabel} testId={`product-stock-badge-${rep.id}`} />
        </div>
        {/* UAT 24 Okt (P8) + FIX-2 — dua angka: LOKAL (lokasi jualan × PT penjual) lalu GLOBAL (semua PT); klik → rincian
            per lokasi/PT/status/akan datang/ATP. Dulu tiga baris (Di {site} · PT · Grup) dengan rumus berbeda. */}
        <StockFigures className="mt-1.5" testId={`product-stock-figures-${rep.id}`} unit={fig.unit}
          local={fig.local} global={fig.global} localLabel={fig.localLabel} globalLabel="Total grup (semua PT)"
          productIds={semuaVersi(group.variants).map((v) => v.id)} city={city}
          productLabels={Object.fromEntries(semuaVersi(group.variants).map((v) => [v.id, [variantLabel(v), labelVersi(v)].filter(Boolean).join(", ")]))} />
        {datangBebas > 0 && (
          <p data-testid={`product-incoming-restock-${rep.id}`} title="Barang yang sedang datang dan belum terikat pesanan"
            className="mt-1 text-fs-12 text-kn-action">Akan datang, masih bebas: {formatQty(datangBebas)} {rep.base_unit || "meter"}</p>
        )}
        {makloonQty > 0 && (
          <p data-testid={`product-makloon-reserved-${rep.id}`} className="mt-1 text-fs-12 text-kn-warning-text"
             title="Bahan ini sudah dicadangkan untuk order makloon dan tidak bisa dijanjikan ke pelanggan">
            Dicadangkan makloon: {formatQty(makloonQty)} {rep.base_unit || "meter"}
          </p>
        )}

        <div className="mt-2">
          {allBlocked ? (
            <>
              <p data-testid={`product-not-orderable-${rep.id}`}
                className="mb-1.5 rounded-md bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text">
                Belum boleh dijual ({lifecycleLabel(rep)}). Selesaikan spesifikasi, sample, lalu rilis ke produksi di menu R&D dan Desain.
              </p>
              {/* Tombol TIDAK dimatikan: pengguna harus bisa tahu ALASAN & LANGKAHNYA
                  (jalan buntu tanpa penjelasan = UX buruk). Klik → popup berisi
                  alasan lengkap + jalan keluar; keranjang tetap tidak bisa diisi. */}
              <Button className="w-full" testId={`add-to-cart-button-${rep.id}`} aria-disabled="true" data-orderable="false"
                title="Produk ini belum boleh dijual. Klik untuk melihat alasan dan langkah berikutnya" onClick={() => open(true)}>
                Belum boleh dijual, lihat alasan
              </Button>
            </>
          ) : (
            <Button jenis="utama" icon={Plus} className="w-full" testId={`add-to-cart-button-${rep.id}`} data-orderable="true" disabled={availState === "habis" && !datangBebas} onClick={() => open(true)}>
              {availState === "habis" && datangBebas > 0 ? "Pesan dari yang akan datang" : group.isMulti ? "Pilih varian" : "Lihat dan tambah"}
            </Button>
          )}
        </div>
      </div>
    </article>
  );
}
