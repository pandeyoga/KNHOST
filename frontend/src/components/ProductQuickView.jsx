import { useEffect, useMemo, useState } from "react";
import { Minus, Plus, Printer } from "lucide-react";
import { formatCurrency, formatQty } from "../utils/formatters";
import { mergedLineTotal } from "../utils/variants";
import ProductColorTriad from "./ProductColorTriad";
import VariantAxisPicker from "./VariantAxisPicker";
import { ProductGallery } from "./ProductGallery";
import LabelPrinterModal from "./LabelPrinterModal";
import RollPicker from "./RollPicker";
import RollReconcileSheet from "./RollReconcileSheet";
import Button, { IconButton } from "./Button";
import FilterChips from "./FilterChips";
import FormModal from "./FormModal";
import StatusBadge from "./StatusBadge";
import { blocksOrder, lifecycleLabel, notOrderableReason } from "../utils/lifecycle";
import { pickPrice, sourceMeta } from "../hooks/useEffectivePrices";
import { sampleLimit, clampSampleQty, canSample } from "../utils/sampleOrder";
import SampleKindChooser from "./SampleKindChooser";
import SalesStockSummary from "./SalesStockSummary";
import StokSales, { bisaPesanDatang, useAngkaStok } from "./StokSales";
import { bagiPasokan } from "../utils/pasokan";
import DecimalInput from "./DecimalInput";
import PilihVersi, { useVersiWarna, versiKurang, versiTerpilih } from "./VersiWarna";   // VP-3

/**
 * ProductQuickView — popup (desktop) detail produk + pemilih varian.
 * SALES REVAMP V2:
 *  - Mode "Per Yard" (qty) ATAU "Beli per Roll" (pilih roll spesifik, FEFO + paginasi).
 *  - G5-B: stok = tiga angka PT penjual (Tersedia, Dipesan, Akan datang bebas) dengan rincian per kota (StokSales).
 * Satuan FIXED ke base_unit (F2 UoM SSOT).
 *
 * FASE F — varian yang belum dirilis ke produksi tidak bisa ditambahkan; alasannya
 * ditulis di layar beserta jalan keluarnya (bukan sekadar tombol mati).
 */
export default function ProductQuickView({ open, group, specialMap = {}, onAdd, onClose,
  entityId = "", rndEnforcement = "block", allowRollPick = true, cartKind = "", customerId = "", city = "" }) {
  const variants = useMemo(() => group?.variants || [], [group]);
  const [selectedId, setSelectedId] = useState(null);
  const [versiId, setVersiId] = useState(0);    // VP-3 — versi pilihan orangnya; 0 = saran server
  const [qty, setQty] = useState(1);
  const [mode, setMode] = useState("qty");      // "qty" | "roll"
  // REVISI SAMPEL — jenis pesanan dipilih SETELAH bahan, SEBELUM qty: "regular" (PO biasa) | "sample".
  // Keranjang hanya boleh satu jenis; kalau sudah berisi, jenisnya mengikuti keranjang.
  const [orderKind, setOrderKind] = useState(cartKind || "regular");
  const kindLocked = !!cartKind;
  const [showLabel, setShowLabel] = useState(false);
  const [showReconcile, setShowReconcile] = useState(false);   // C2 — genapkan roll
  const [sampleKind, setSampleKind] = useState("standard");   // L06 — standar | hanger (catalogue = pesanan sendiri)

  // Pilih varian default saat popup dibuka.
  useEffect(() => {
    if (!open || variants.length === 0) return;
    const firstAvail = variants.find((v) => Number(v.entity_available_qty || 0) > 0)
      || variants.find((v) => Number(v.available_qty || 0) > 0) || variants[0];
    setSelectedId(firstAvail.id); setVersiId(0);
    setQty(1);
    setMode("qty");
    setOrderKind(cartKind || "regular"); setSampleKind("standard");
    setShowReconcile(false); setShowLabel(false);
  }, [open, group?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const warna = useMemo(
    () => variants.find((v) => v.id === selectedId) || null,
    [variants, selectedId]
  );
  const versi = useVersiWarna(open ? warna : null, orderKind === "sample" ? 0 : qty, { customerId, entityId, city });
  const selected = useMemo(() => versiTerpilih(warna, versi, versiId), [warna, versi?.baris?.chosen?.versi, versiId]); // eslint-disable-line react-hooks/exhaustive-deps

  const axisMode = variants.length > 1;
  const stok = useAngkaStok(open ? selected : null, { city, customerId, entityId });

  if (!open || !group || !variants.length) return null;

  const special = selected ? pickPrice(specialMap[selected.id], qty) : null;
  const baseUnit = selected?.base_unit || "";
  // F1b — harga yang ditampilkan = harga EFEKTIF pelanggan (khusus → pelanggan → PT → umum).
  const unitPrice = special && special.price != null
    ? Number(special.price) : Number(selected?.price || 0);
  const priceSrc = special ? sourceMeta(special.source) : null;
  const avail = Number(selected?.available_qty || 0);
  const rollCount = Number(selected?.roll_count || 0);
  // F3 — deskripsi ikut varian terpilih; fallback ke deskripsi grup (rep).
  const description = selected ? (selected.description || group.description || "").trim() : "";
  // FIX-2 (B3a STK-10) — status stok dari server (ambang K-04 `stock_availability.LOW_STOCK_QTY`), dulu ≤ 40 di sini.
  const srvState = selected?.stock_figures?.global?.state;
  const availState = srvState ? ({ habis: "habis", rendah: "low", ada: "ready", pilih_roll: "pilih" }[srvState] || "ready")
    : (avail <= 0 ? "habis" : "ready");
  // Grup masih punya stok tetapi PT penjual tidak: jangan tulis "Tersedia" di atas angka 0.
  const pilihRoll = Number(stok.sales?.pilih_roll?.rolls) > 0;   // PP-17 — ada kain di bawah grade kodenya milik PT penjual
  const diPtLain = availState !== "habis" && availState !== "pilih" && stok.sales && stok.sales.tersedia.qty <= 0 && !pilihRoll;
  const availTone = diPtLain ? "warning" : { habis: "danger", low: "warning", ready: "success", pilih: "warning" }[availState];
  const availLabel = diPtLain ? "Ada di PT lain" : { habis: "Habis", low: "Stok rendah", ready: "Tersedia", pilih: "Pilih rollnya" }[availState];
  const lineTotal = special ? unitPrice * (Number(qty) || 0) : mergedLineTotal(selected, qty, unitPrice);
  const isSampleKind = orderKind === "sample";
  const sampleable = canSample(selected);
  const limit = selected ? sampleLimit(selected, sampleKind) : null;
  const chooseSampleKind = (k) => { setSampleKind(k); if (selected) setQty(sampleLimit(selected, k).max_qty); };
  const step = (d) => setQty((q) => {
    const next = Number(q || 1) + d;
    if (isSampleKind) return Math.max(0.5, Math.min(limit?.max_qty || 5, next));
    return Math.max(1, next);
  });
  const pickKind = (k) => {
    if (kindLocked) return;
    setOrderKind(k);
    if (k === "sample") { setMode("qty"); setQty(selected ? sampleLimit(selected, sampleKind).max_qty : 5); }
    else setQty(1);
  };
  // FASE F — varian terpilih belum sah dijual?
  const blocked = !selected || blocksOrder(selected, rndEnforcement);
  // G5-B (S11) — stok kurang tetapi ada kedatangan yang belum terikat: tombolnya memesan paling banyak sejumlah yang bebas.
  // Mengetik lebih tetap boleh (Pending); pembagiannya tertulis lebih dulu. Sample dipotong dari roll yang ada, tidak lewat sini.
  const dariDatang = !blocked && !isSampleKind && bisaPesanDatang(stok, qty);
  // Genapkan roll hanya masuk akal bila PT penjual sendiri punya stok; stok PT lain dipenuhi lewat pesanan (Pending/antar-PT).
  const adaDiPt = avail > 0 && (!stok.sales || stok.sales.tersedia.qty > 0);
  const masuk = (jumlah, ...isi) => onAdd(selected, jumlah, baseUnit, ...(versi ? [{ ...isi[0], versi_dipilih: true }] : isi));
  const pesanDatang = (jumlah) => { masuk(jumlah); onClose(); };
  const adaSisa = dariDatang && bagiPasokan(stok.sales, qty).kurang > 0;
  const chooseVariant = v => { setSelectedId(v?.id || null); setVersiId(0); setMode("qty"); setShowReconcile(false); setShowLabel(false); };

  const tambah = () => {
    if (blocked || (avail <= 0 && !dariDatang)) return;
    // VP-3 — versinya tidak cukup sendirian: jangan disuruh menggenapkan roll atau Pending dulu, versi lain masih ditawarkan di checkout
    if (!versiKurang(versi, selected?.versi_pemasok, qty) && adaDiPt && rollCount > 0 && allowRollPick && !(selected?.merged_members?.length > 1)) { setShowReconcile(true); }
    else { masuk(qty); onClose(); }
  };
  const tambahSample = () => {
    if (blocked || avail <= 0 || !sampleable) return;
    masuk(clampSampleQty(selected, qty, sampleKind), { is_sample: true, sample_kind: sampleKind }); onClose();
  };

  return (
    <FormModal open onClose={onClose} testId="product-quickview" dirty={false}
      title={group.name} subtitle={`${group.category || ""}${group.isMulti ? `, ${variants.length} varian` : ""}`}
      footer={mode !== "qty" ? null : (
        /* Kaki hanya untuk mode jumlah: mode roll punya tombol konfirmasi sendiri. */
        <div className="kn-modal-actions items-center">
          <span className="mr-auto text-fs-13 text-kn-text-2">Subtotal {formatQty(qty)} {baseUnit}
            <b data-testid="quickview-line-total" className="block text-fs-16 tabular-nums text-kn-text">{selected ? formatCurrency(lineTotal) : "—"}</b></span>
          <Button icon={Printer} testId="quickview-print-button" disabled={!selected} onClick={() => setShowLabel(true)}>Cetak label</Button>
          {isSampleKind ? (
            <Button jenis="utama" testId="quickview-sample-button" disabled={avail <= 0 || blocked || !sampleable || !(qty > 0)} onClick={tambahSample}>
              {!sampleable ? "Benang tidak bisa disampel" : avail <= 0 ? "Stok habis" : `Tambah sample (${formatQty(qty)} ${baseUnit})`}
            </Button>
          ) : (
            avail <= 0 && !dariDatang && !blocked && pilihRoll && allowRollPick ? (
              <Button jenis="utama" testId="quickview-pilih-roll" onClick={() => setMode("roll")}>Pilih rollnya</Button>
            ) : <Button jenis="utama" testId="quickview-add-button" disabled={(avail <= 0 && !dariDatang) || blocked} onClick={tambah}>
              {!selected ? "Kombinasi tidak tersedia" : blocked ? "Belum boleh dijual" : avail > 0 ? "Tambah ke keranjang" : !dariDatang ? "Stok habis" : adaSisa ? `Pesan ${formatQty(qty)} ${baseUnit}, sisanya Pending` : "Pesan dari yang akan datang"}
            </Button>
          )}
        </div>
      )}>
        <div className="space-y-4 text-fs-13">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-[180px_1fr]">
            <ProductGallery product={selected} testId="quickview-gallery" compact />
            <div className="grid content-start gap-2">
              {selected && <span><StatusBadge testId="quickview-stock-status" tone={availTone} label={availLabel} /></span>}
              {/* F1b — harga EFEKTIF pelanggan; kalau berbeda dari harga umum, baris di bawah menjelaskan asalnya. */}
              <p data-testid="quickview-base-price" className="text-fs-20 font-semibold tabular-nums text-kn-text">
                {selected ? formatCurrency(unitPrice) : "–"}{selected && <span className="text-fs-13 font-normal text-kn-text-2"> per {baseUnit}</span>}
              </p>
              {priceSrc && ["special_approval", "customer"].includes(special.source) && (
                <p data-testid="quickview-special" className={priceSrc.kelas}>
                  {priceSrc.label}{Number(special.normal_price) > unitPrice ? `, harga normal ${formatCurrency(special.normal_price)}` : ""}
                </p>
              )}
              {special?.special_blocked_by_min && (
                <p data-testid="quickview-min-qty" className="text-kn-warning-text">
                  Harga khusus {formatCurrency(special.special_price)} berlaku dari {formatQty(special.min_quantity)} {baseUnit}
                </p>
              )}
              <p className="text-kn-text-2">
                <span data-testid="quickview-sku" className="text-kn-text">{selected?.sku || "—"}</span>
                {selected && [selected.color, selected.motif, selected.grade && `Grade ${selected.grade}`].filter(Boolean).map((x) => `, ${x}`).join("")}
                {selected?.base_fabric_name && <span data-testid="quickview-base-fabric" className="block">Kain dasar: {selected.base_fabric_name}</span>}
              </p>
              {selected?.id && <SalesStockSummary productId={selected.id} entityId={entityId} hanyaBs />}
            </div>
          </div>
          {selected && <StokSales key={selected.id} stok={stok} testId="quickview-stok" qty={isSampleKind || blocked ? 0 : qty} onPesanDatang={dariDatang ? pesanDatang : undefined} />}

          {/* Pemilih varian — M0: dua sumbu terpisah (Warna + Grade) */}
          {axisMode ? (
            <VariantAxisPicker variants={variants} selectedId={selectedId} onSelect={chooseVariant} testIdPrefix="quickview" />
          ) : null}
          <PilihVersi jawaban={versi} nomor={selected?.versi_pemasok} qty={isSampleKind ? 0 : qty} testId="quickview-versi"
            onPilih={(n) => { setVersiId(n); setShowReconcile(false); }} />

          {selected?.id && <ProductColorTriad product={selected} compact />}

          {/* FASE F — barang hasil R&D yang belum dirilis: alasan + jalan keluar */}
          {blocked && (
            <p data-testid="quickview-not-orderable" className="notice-bar warning">
              {selected ? `${lifecycleLabel(selected)}, belum boleh dijual. ${notOrderableReason(selected)}` : "Kombinasi tidak tersedia. Tidak ada SKU yang dipilih."}
            </p>
          )}

          {/* F3 — Deskripsi produk (ikut varian terpilih) */}
          {description && <p data-testid="quickview-description" className="whitespace-pre-line text-kn-text-2">{description}</p>}

          {/* REVISI SAMPEL — LANGKAH WAJIB setelah pilih bahan: pesanan biasa atau sample.
              Sample dibatasi: woven maks 5 yard · knitting maks 2 kg (default = maksimum). */}
          {selected && !blocked && (
            <div data-testid="quickview-kind-toggle">
              <p className="field-label">Jenis pesanan{kindLocked ? " (mengikuti keranjang)" : ""}</p>
              <FilterChips className="chips-isian" ariaLabel="Jenis pesanan" value={orderKind} onChange={pickKind} options={[
                { key: "regular", label: "Pesanan biasa", testId: "quickview-kind-regular", disabled: kindLocked && orderKind !== "regular" },
                { key: "sample", label: "Pesanan sample", testId: "quickview-kind-sample", disabled: kindLocked && orderKind !== "sample", hidden: !sampleable },
              ]} />
              {!sampleable && (
                <p data-testid="quickview-sample-unavailable" className="mt-1.5 text-fs-12 text-kn-text-2">Benang tidak bisa dipesan sebagai sample. Sample hanya untuk kain yang dipotong dari roll.</p>
              )}
              {isSampleKind && limit && (
                <>
                <SampleKindChooser product={selected} kind={sampleKind} onKind={chooseSampleKind} templateId={selected?.template_id || ""}
                  customerId={customerId} entityId={entityId} testIdPrefix="quickview" />
                <p data-testid="quickview-sample-limit" className="mt-1.5 text-fs-12 text-kn-text-2">Sample {sampleKind === "hanger" ? "hanger" : "standar"} kain {limit.label}: paling banyak {formatQty(limit.max_qty)} {limit.unit} per bahan, dipotong gudang dari roll. Gratis atau berbayar dipilih saat checkout.</p>
                </>
              )}
            </div>
          )}

          {/* SALES REVAMP V2 — Pilih cara beli: per yard ATAU per roll.
              KONFIG allocation.roll_pick_sales OFF → sales tidak melihat pilihan roll;
              roll dipilih otomatis (FEFO) dan bisa DIGANTI Admin Sales di detail pesanan. */}
          {allowRollPick && !isSampleKind && (
            <div data-testid="quickview-mode-toggle">
              <p className="field-label">Cara beli</p>
              <FilterChips className="chips-isian" ariaLabel="Cara beli" value={mode} onChange={setMode} options={[
                { key: "qty", label: `Per ${baseUnit}`, testId: "quickview-mode-qty" },
                { key: "roll", label: "Per roll", testId: "quickview-mode-roll", disabled: (rollCount <= 0 && !pilihRoll) || blocked },
              ]} />
            </div>
          )}

          {mode === "qty" ? (
            /* Satuan mengikuti satuan dasar barang (F2 UoM SSOT) */
            <div>
              <label className="field-label" htmlFor="quickview-qty">{isSampleKind ? `Panjang sample (paling banyak ${formatQty(limit?.max_qty)} ${limit?.unit})` : "Jumlah"}</label>
              <div className="flex items-center gap-2">
                <IconButton icon={Minus} label="Kurangi" testId="quickview-qty-minus" onClick={() => step(-1)} />
                <DecimalInput id="quickview-qty" data-testid="quickview-qty-input" min={isSampleKind ? "0.1" : "1"} max={isSampleKind ? limit?.max_qty : null}
                  className="field w-28 text-center tabular-nums" value={qty}
                  rapikan={(v) => (isSampleKind ? clampSampleQty(selected, v, sampleKind) || 0.5 : Math.max(1, Number(v) || 1))} onChange={setQty} />
                <IconButton icon={Plus} label="Tambah" testId="quickview-qty-plus" onClick={() => step(1)} />
                <span data-testid="quickview-unit-fixed" className="text-kn-text-2">{baseUnit}</span>
              </div>
            </div>
          ) : selected && !blocked ? (
            <RollPicker
              key={selected.id}
              productId={selected.id}
              city={city}
              customerId={customerId}
              entityId={entityId}
              unitPrice={unitPrice}
              baseUnit={baseUnit}
              onConfirm={(rollLines, snapshot, totalQty) => {
                if (blocked) return;
                masuk(totalQty, { purchase_mode: "roll", roll_lines: rollLines, rolls_snapshot: snapshot, rounding_choice: "exact" });
                onClose();
              }}
            />
          ) : null}
        </div>

        {showLabel && selected && <LabelPrinterModal product={selected} warehouse={null} onClose={() => setShowLabel(false)} />}

        {selected && !blocked && <RollReconcileSheet
          key={selected.id}
          open={showReconcile}
          productId={selected.id}
          entityId={entityId}
          targetQty={qty}
          unitPrice={unitPrice}
          baseUnit={baseUnit}
          customerId={customerId}
          city={city}
          onClose={() => setShowReconcile(false)}
          onConfirm={(rollLines, totalQty, snapshot, choice) => {
            if (blocked) return;
            setShowReconcile(false);
            // Cek UI UAT v3 (S7) — stok PT sendiri kurang: dulu baris berisi roll yang ada saja (0 roll → keranjang kosong).
            // Kini qty penuh; stok yang ada dialokasikan server, kekurangannya backorder (diaktifkan di checkout langkah 2).
            if (choice === "take_all") { masuk(qty); onClose(); return; }
            masuk(totalQty, { purchase_mode: "roll", roll_lines: rollLines, rolls_snapshot: snapshot, rounding_choice: choice, target_quantity: Number(qty) });
            onClose();
          }}
        />}
    </FormModal>
  );
}
