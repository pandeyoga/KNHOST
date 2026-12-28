import { Info } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { blocksOrder, lifecycleLabel } from "../../../utils/lifecycle";
import { onImageError, productImage } from "../../../utils/productImage";
import { labelVersi, semuaVersi, variantLabel } from "../../../utils/variants";
import TitikWarna, { DeretWarna } from "../../../components/TitikWarna";
import { displaySku, maskedSkuTitle } from "../skuDisplay";
import { hargaKartu } from "../hargaKartu";
import { datangKartu } from "../datangKartu";
import StockFigures, { figuresForGroup } from "../../../components/StockFigures";
import StatusBadge from "../../../components/StatusBadge";

/** EPIC-VAR — Kartu produk MOBILE (group-aware, kompak). Klik membuka MobileQuickView. */
export function MobileProductCard({ group, onOpen, specialMap = {}, rndEnforcement = "block", siteStock = null, siteName = "", city = "" }) {
  const rep = group.base;
  // FIX-2 (B1 UI-06 "kartu HP sales angka besar salah konteks", B3a STK-10/STK-13) — dua angka {LOKAL, GLOBAL}:
  // angka pertama = lokasi jualan × PT penjual, kedua = semua PT; ambang stok rendah dari server (dulu ≤ 40 di sini).
  const fig = figuresForGroup(group, { siteStock, siteName, entityName: group.stockEntityName });
  const availState = fig.badge.key === "habis" ? "habis" : "ready";
  const availLabel = fig.badge.text;
  const anySpecial = group.variants.some((v) => specialMap[v.id]?.has_special);
  const makloonQty = semuaVersi(group.variants).reduce((s, v) => s + Number(v.makloon_reserved_qty || 0), 0);
  const datangBebas = datangKartu(group);   // G5-B (S11) — belum terikat pesanan
  const blockedVariants = group.variants.filter((v) => blocksOrder(v, rndEnforcement));
  const allBlocked = blockedVariants.length > 0 && blockedVariants.length === group.variants.length;
  const { effMin, effMax, kosong } = hargaKartu(group, specialMap);
  const priceText = group.isMulti && effMin !== effMax
    ? `${formatCurrency(effMin)}+`
    : formatCurrency(effMin);

  return (
    <article data-testid={`mobile-product-${rep.id}`} className="flex flex-col overflow-hidden rounded-xl border border-kn-divider bg-kn-surface">
      <button data-testid={`mobile-product-image-${rep.id}`} className="relative block w-full text-left" onClick={() => onOpen(group)}>
        <img src={productImage(rep)} onError={onImageError} alt={group.name} className="h-28 w-full object-cover" />
        {/* Audit UI 24 Okt (HP Katalog) — lencana grade hanya bila ada nilainya (dulu kotak hitam kosong bagi sales). */}
        {rep.grade && !String(rep.grade).includes("•") && (
          <span className="absolute right-1.5 top-1.5 rounded-md bg-black/85 px-1.5 py-0.5 text-fs-12 font-bold text-white">{rep.grade}</span>
        )}
        {group.isMulti
          ? <span className="absolute left-1.5 top-1.5 rounded-md bg-kn-action px-1.5 py-0.5 text-fs-12 font-semibold text-white"> {group.variants.length} varian</span>
          : <StatusBadge tone={fig.badge.tone} label={availLabel} className="absolute left-1.5 top-1.5" />}
        {anySpecial && <span className="absolute left-1.5 bottom-1.5 rounded-md bg-kn-surface px-1.5 py-0.5 text-fs-12 font-semibold text-kn-special-text">Harga khusus</span>}
        {allBlocked && (
          <span data-testid={`mobile-product-lifecycle-${rep.id}`}
            className="absolute inset-x-1.5 top-1/2 -translate-y-1/2 rounded-md bg-kn-warning-soft px-1.5 py-1 text-center text-fs-12 font-semibold text-kn-warning-text">
            {lifecycleLabel(rep)} · belum boleh dijual
          </span>
        )}
      </button>
      <div className="flex flex-1 flex-col p-2.5">
        <p data-testid={`mobile-product-sku-${rep.id}`} className="truncate text-fs-12 text-kn-text-2" title={group.isMulti ? undefined : maskedSkuTitle(rep.sku)}>{group.isMulti ? rep.category : displaySku(rep.sku)}</p>
        <h3 data-testid={`mobile-product-name-${rep.id}`} className="mt-0.5 line-clamp-2 text-fs-14 font-semibold leading-tight">{group.name}</h3>
        <p className="mt-1 flex min-w-0 items-center gap-1 text-fs-12 text-kn-text-2">
          {group.isMulti ? <DeretWarna barang={group.variants} maks={5} testId={`mobile-product-warna-${rep.id}`} />
            : <><TitikWarna barang={rep} testId={`mobile-product-warna-${rep.id}`} /><span className="truncate">{rep.color}</span></>}
        </p>
        <p data-testid={`mobile-product-price-${rep.id}`} className="mt-1.5 text-fs-16 font-bold tabular-nums">{kosong ? <span className="text-fs-12 text-kn-warning-text">{kosong}</span> : <>{priceText}<span className="text-fs-12 font-normal text-kn-text-2">/{rep.base_unit || "meter"}</span></>}</p>
        {/* UAT 24 Okt (P8) + FIX-2 — dua angka (roll lalu panjang), ketuk → rincian. Dulu tiga baris 10 px. */}
        <StockFigures size="lg" className="mt-1" testId={`mobile-product-stock-figures-${rep.id}`} unit={fig.unit}
          local={fig.local} global={fig.global} localLabel={fig.localLabel} globalLabel="Total grup (semua PT)"
          productIds={semuaVersi(group.variants).map((v) => v.id)} city={city}
          productLabels={Object.fromEntries(semuaVersi(group.variants).map((v) => [v.id, [variantLabel(v), labelVersi(v)].filter(Boolean).join(", ")]))} />
        {datangBebas > 0 && <p data-testid={`mobile-product-incoming-restock-${rep.id}`} className="mt-1 text-fs-12 text-kn-action">Akan datang, masih bebas: {formatQty(datangBebas)} {rep.base_unit || "meter"}</p>}
        {makloonQty > 0 && (
          <p data-testid={`mobile-product-makloon-reserved-${rep.id}`} className="text-fs-12 text-kn-warning-text">
            Dicadangkan makloon: {formatQty(makloonQty)}
          </p>
        )}
        <div className="mt-2 flex gap-1.5">
          {/* FASE F — jangan jadi jalan buntu: kartu terkunci tetap bisa diklik agar
              MobileQuickView menampilkan alasan + langkah (Spesifikasi → Sample → Rilis). */}
          <Button testId={`mobile-add-${rep.id}`} className="min-w-0 flex-1" jenis={allBlocked ? "biasa" : "utama"}
            data-orderable={allBlocked ? "false" : "true"}
            aria-disabled={allBlocked ? "true" : undefined}
            disabled={!allBlocked && availState === "habis" && !datangBebas} onClick={() => onOpen(group)}>
            {allBlocked ? "Belum boleh dijual" : availState === "habis" ? (datangBebas ? "Pesan" : "Habis") : (group.isMulti ? "Pilih" : "Tambah")}
          </Button>
          <IconButton icon={Info} label="Rincian" testId={`mobile-detail-${rep.id}`} onClick={() => onOpen(group)} />
        </div>
      </div>
    </article>
  );
}
