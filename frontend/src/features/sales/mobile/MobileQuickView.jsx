import { useEffect, useMemo, useState } from "react";
import { useEscapeClose } from "../../../utils/escapeLayers";
import { useZLapis } from "../../../utils/lapisan";
import JendelaPortal from "../../../components/JendelaPortal";
import { Minus, Plus, X } from "lucide-react";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { convFactor } from "../../../utils/uom";
import { pickPrice } from "../../../hooks/useEffectivePrices";
import { mergedLineTotal } from "../../../utils/variants";
import Button, { IconButton } from "../../../components/Button";
import FilterChips from "../../../components/FilterChips";
import VariantAxisPicker from "../../../components/VariantAxisPicker";
import { ProductGallery } from "../../../components/ProductGallery";
import RollPicker from "../../../components/RollPicker";
import RollReconcileSheet from "../../../components/RollReconcileSheet";
import { blocksOrder, lifecycleLabel, notOrderableReason } from "../../../utils/lifecycle";
import { sampleLimit, clampSampleQty, canSample } from "../../../utils/sampleOrder";
import SampleKindChooser from "../../../components/SampleKindChooser";
import StokSales, { bisaPesanDatang, useAngkaStok } from "../../../components/StokSales";
import { bagiPasokan } from "../../../utils/pasokan";
import SalesStockSummary from "../../../components/SalesStockSummary";
import DecimalInput from "../../../components/DecimalInput";
import PilihVersi, { useVersiWarna, versiKurang, versiTerpilih } from "../../../components/VersiWarna";   // VP-3

/** EPIC-VAR — bottom-sheet detail produk + pemilih varian (versi MOBILE).
 * SALES REVAMP V2: mode "Per yard" / "Beli per Roll". G5-B: stok = tiga angka PT penjual (StokSales), sama dengan komputer.
 * FASE F: varian yang belum dirilis ke produksi tidak bisa ditambahkan. */
export default function MobileQuickView({ group, specialMap = {}, onAdd, onClose, entityId = "",
  rndEnforcement = "block", allowRollPick = true, customerId = "", city = "", sampel = false }) {
  useEscapeClose(true, onClose);   // Esc / tombol Kembali HP menutup lembar ini, bukan aplikasinya
  const variants = useMemo(() => group?.variants || [], [group]);
  const z = useZLapis(variants.length > 0);
  const [selectedId, setSelectedId] = useState(null);
  const [versiId, setVersiId] = useState(0);    // VP-3 — versi pilihan orangnya; 0 = saran server
  const [qty, setQty] = useState(1);
  const [unit, setUnit] = useState("meter");
  const [mode, setMode] = useState("qty");
  const [showReconcile, setShowReconcile] = useState(false);
  const [kind, setKind] = useState("buy");   // "buy" | "sample" — sample = Pesanan Sample (SOS-) terpisah
  const [sampleKind, setSampleKind] = useState("standard");

  useEffect(() => {
    if (!group || variants.length === 0) return;
    const fa = variants.find((v) => Number(v.entity_available_qty || 0) > 0) || variants.find((v) => Number(v.available_qty || 0) > 0) || variants[0];
    setSelectedId(fa.id); setVersiId(0); setQty(1); setUnit(fa.base_unit || "meter"); setMode("qty");
    setShowReconcile(false); setKind("buy"); setSampleKind("standard");
    if (sampel && canSample(fa)) { setKind("sample"); setQty(sampleLimit(fa, "standard").max_qty); }   // P1-E (S-15) — dibuka dari "Buat sample"
  }, [group?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const warna = useMemo(() => variants.find((v) => v.id === selectedId) || null, [variants, selectedId]);
  const versi = useVersiWarna(warna, kind === "sample" ? 0 : (Number(qty) || 0) * (warna ? convFactor(warna, unit) ?? 1 : 1), { customerId, entityId, city });
  const selected = useMemo(() => versiTerpilih(warna, versi, versiId), [warna, versi?.baris?.chosen?.versi, versiId]); // eslint-disable-line react-hooks/exhaustive-deps
  const axisMode = variants.length > 1;
  useEffect(() => { if (selected) setUnit(selected.base_unit || "meter"); }, [selectedId]); // eslint-disable-line

  const stok = useAngkaStok(selected, { city, customerId, entityId });

  if (!group || !variants.length) return null;
  const special = selected ? pickPrice(specialMap[selected.id], qty, convFactor(selected, unit) ?? 1) : null;
  const isSpecial = !!(special && special.has_special);
  const baseUnit = selected?.base_unit || "";
  const factor = selected ? (convFactor(selected, unit) ?? 1) : 1;
  // F1b — harga dasar = harga EFEKTIF pelanggan, bukan harga umum produk.
  const effBase = special && special.price != null ? Number(special.price) : Number(selected?.price || 0);
  const unitPrice = Math.round(effBase * factor * 100) / 100;
  const baseUnitPrice = effBase;
  const avail = Number(selected?.available_qty || 0);
  const rollCount = Number(selected?.roll_count || 0);
  const lineTotal = special ? unitPrice * (Number(qty) || 0) : mergedLineTotal(selected, qty, unitPrice);
  const step = (d) => setQty((q) => (kind === "sample" && selected
    ? Math.max(0.5, Math.min(sampleLimit(selected, sampleKind).max_qty, Number(q || 0) + d * 0.5))
    : Math.max(1, Number(q || 1) + d)));
  const blocked = !selected || blocksOrder(selected, rndEnforcement);
  const chooseVariant = v => { setSelectedId(v?.id || null); setVersiId(0); setMode("qty"); setShowReconcile(false); if (kind === "sample" && v) setQty(sampleLimit(v, sampleKind).max_qty); };
  const sampleable = !!selected && canSample(selected);
  const limit = selected ? sampleLimit(selected, sampleKind) : null;
  const chooseSampleKind = (k) => { setSampleKind(k); if (selected) setQty(sampleLimit(selected, k).max_qty); };
  const isSample = kind === "sample";
  const dariDatang = !blocked && !isSample && bisaPesanDatang(stok, (Number(qty) || 0) * factor);   // G5-B — lihat ProductQuickView
  const pilihRoll = Number(stok.sales?.pilih_roll?.rolls) > 0;   // PP-17 — lihat ProductQuickView
  const adaDiPt = avail > 0 && (!stok.sales || stok.sales.tersedia.qty > 0);
  const qtyDasar = Math.round((Number(qty) || 0) * factor * 100) / 100;
  const masuk = (jumlah, satuan, ...isi) => onAdd(selected, jumlah, satuan, ...(versi ? [{ ...isi[0], versi_dipilih: true }] : isi));
  const pesanDatang = (jumlah) => { masuk(...(jumlah < qtyDasar ? [jumlah, baseUnit] : [qty, unit])); onClose(); };
  const adaSisa = dariDatang && bagiPasokan(stok.sales, qtyDasar).kurang > 0;
  const chooseKind = (k) => { setKind(k); setMode("qty"); if (k === "sample" && selected) { setQty(sampleLimit(selected, sampleKind).max_qty); setUnit(selected.base_unit || "meter"); } else setQty(1); };

  return (
    <JendelaPortal>
    <div className="m-sheet-wrap" style={{ zIndex: z }} data-testid="mobile-quickview">
      <div className="m-sheet-backdrop" onClick={onClose} />
      <div className="m-sheet">
        <div className="m-sheet-grip" />
        <div className="flex items-center justify-between px-4 pb-1">
          <div className="min-w-0">
            <p className="text-fs-12 text-kn-text-2">{group.category}{group.isMulti ? `, ${variants.length} varian` : ""}</p>
            <h3 className="m-section-title truncate">{group.name}</h3>
          </div>
          <IconButton icon={X} label="Tutup" testId="mobile-quickview-close" onClick={onClose} />
        </div>
        <div className="m-sheet-scroll px-4" data-testid="mobile-quickview-scroll">
          <ProductGallery product={selected} testId="mobile-quickview-gallery" compact />
          <div className="mt-2 flex items-end justify-between">
            <p data-testid="mobile-quickview-price" className="text-fs-20 font-bold tabular-nums">{selected ? formatCurrency(unitPrice) : "—"}{selected && <span className="text-fs-12 font-medium text-kn-text-2">/{unit}</span>}</p>
          </div>
          {selected && <StokSales key={selected.id} stok={stok} className="mt-2" testId="mobile-quickview-stok" qty={isSample || blocked ? 0 : qtyDasar} onPesanDatang={dariDatang ? pesanDatang : undefined} />}
          {selected && <div className="mt-2 empty:hidden"><SalesStockSummary productId={selected.id} entityId={entityId} hanyaBs /></div>}
          {isSpecial && <p className="mt-1 text-fs-13 text-kn-special-text">Harga khusus, harga normal {formatCurrency(special.normal_price)}</p>}
          {selected?.base_fabric_name && <p data-testid="mobile-quickview-base-fabric" className="mt-1 text-fs-13 text-kn-text-2">Kain dasar: {selected.base_fabric_name}</p>}

          {/* M0 — pemilih dua sumbu (Warna + Grade) di mobile */}
          {axisMode ? (
            <div className="mt-3">
              <VariantAxisPicker variants={variants} selectedId={selectedId} onSelect={chooseVariant} testIdPrefix="mobile-quickview" />
            </div>
          ) : null}
          <div className="mt-3 empty:hidden"><PilihVersi jawaban={versi} nomor={selected?.versi_pemasok} qty={isSample ? 0 : qtyDasar} testId="mobile-quickview-versi"
            onPilih={(n) => { setVersiId(n); setShowReconcile(false); }} /></div>

          {/* FASE F — belum boleh dijual: alasan + jalan keluar (mobile) */}
          {blocked && (
            <p data-testid="mobile-quickview-not-orderable" className="notice-bar warning mt-3">
              {selected ? `${lifecycleLabel(selected)}, belum boleh dijual. ${notOrderableReason(selected)}` : "Kombinasi tidak tersedia. Tidak ada SKU yang dipilih."}
            </p>
          )}

          {/* Beli biasa vs Pesanan Sample (cermin desktop ProductQuickView) */}
          {!blocked && (
            <div data-testid="mobile-quickview-kind" className="mt-3">
              <p className="field-label">Jenis pesanan</p>
              <FilterChips className="chips-isian" ariaLabel="Jenis pesanan" value={kind} onChange={chooseKind} options={[
                { key: "buy", label: "Pesanan biasa", testId: "mobile-quickview-kind-buy" },
                { key: "sample", label: "Pesanan sample", testId: "mobile-quickview-kind-sample", disabled: !sampleable },
              ]} />
              {isSample && selected && <SampleKindChooser product={selected} kind={sampleKind} onKind={chooseSampleKind} templateId={selected.template_id || ""}
                customerId={customerId} entityId={entityId} testIdPrefix="mobile-quickview" />}
              {isSample && limit && <p data-testid="mobile-quickview-sample-hint" className="mt-1.5 text-fs-13 text-kn-text-2">Pesanan sample dibuat terpisah dari pesanan biasa, paling banyak {formatQty(limit.max_qty)} {limit.base_unit} ({limit.label}). Gratis atau berbayar dipilih saat checkout.</p>}
            </div>
          )}

          {/* SALES REVAMP V2 — mode beli (disembunyikan bila roll_pick_sales OFF) */}
          {allowRollPick && !isSample && (
            <div data-testid="mobile-quickview-mode" className="mt-3">
              <p className="field-label">Cara beli</p>
              <FilterChips className="chips-isian" ariaLabel="Cara beli" value={mode} onChange={setMode} options={[
                { key: "qty", label: `Per ${baseUnit}`, testId: "mobile-quickview-mode-qty" },
                { key: "roll", label: "Per roll", testId: "mobile-quickview-mode-roll", disabled: (rollCount <= 0 && !pilihRoll) || blocked },
              ]} />
            </div>
          )}

          {mode === "qty" ? (
            <div className="mt-3">
              <label className="field-label" htmlFor="mobile-quickview-qty">Jumlah</label>
              <div className="flex items-center gap-2">
                <IconButton icon={Minus} label="Kurangi" testId="mobile-quickview-qty-minus" onClick={() => step(-1)} />
                <DecimalInput id="mobile-quickview-qty" data-testid="mobile-quickview-qty-input" min={isSample ? "0.1" : "1"} max={isSample ? limit?.max_qty : null}
                  className="field min-w-0 flex-1 text-center tabular-nums" value={qty} onChange={setQty}
                  rapikan={(v) => (isSample && selected ? (clampSampleQty(selected, v, sampleKind) || 0.5) : Math.max(1, Number(v) || 1))} />
                <IconButton icon={Plus} label="Tambah" testId="mobile-quickview-qty-plus" onClick={() => step(1)} />
                <span data-testid="mobile-quickview-unit-fixed" className="text-fs-14 text-kn-text-2">{baseUnit}</span>
              </div>
            </div>
          ) : selected && !blocked ? (
            <div className="mt-3">
              <RollPicker
                key={selected.id}
                productId={selected.id}
                city={city}
                customerId={customerId}
                entityId={entityId}
                unitPrice={baseUnitPrice}
                baseUnit={baseUnit}
                onConfirm={(rollLines, snapshot, totalQty) => {
                  if (blocked) return;
                  masuk(totalQty, baseUnit, { purchase_mode: "roll", roll_lines: rollLines, rolls_snapshot: snapshot, rounding_choice: "exact" });
                  onClose();
                }}
              />
            </div>
          ) : null}
        </div>
        {/* Tombol aksi di kaki lembar (di luar area gulir) — selalu terlihat di Safari iOS
            walau bilah alamat ada di bawah. */}
        {mode === "qty" && (
          <div className="m-sheet-foot" data-testid="mobile-quickview-footer">
            {isSample ? (
              <Button jenis="utama" className="w-full" testId="mobile-quickview-add-sample" disabled={avail <= 0 || blocked || !sampleable || !(qty > 0)}
                onClick={() => { if (blocked || avail <= 0 || !sampleable) return; masuk(clampSampleQty(selected, qty, sampleKind), baseUnit, { is_sample: true, sample_kind: sampleKind }); onClose(); }}>
                {avail <= 0 ? "Stok habis" : `Tambah sample (${formatQty(qty)} ${baseUnit})`}
              </Button>
            ) : avail <= 0 && !dariDatang && !blocked && pilihRoll && allowRollPick ? (
              <Button jenis="utama" className="w-full" testId="mobile-quickview-pilih-roll" onClick={() => setMode("roll")}>Pilih rollnya</Button>
            ) : (
              <Button jenis="utama" className="w-full" testId="mobile-quickview-add" disabled={(avail <= 0 && !dariDatang) || blocked}
                onClick={() => {
                  if (blocked || (avail <= 0 && !dariDatang)) return;
                  if (!versiKurang(versi, selected?.versi_pemasok, qtyDasar) && adaDiPt && rollCount > 0 && allowRollPick && !(selected?.merged_members?.length > 1)) { setShowReconcile(true); }
                  else { masuk(qty, unit); onClose(); }
                }}>
                {!selected ? "Kombinasi tidak tersedia" : blocked ? "Belum boleh dijual"
                  : avail > 0 ? `Tambah ${formatQty(qty)} ${unit}, ${formatCurrency(lineTotal)}` : !dariDatang ? "Stok habis"
                    : adaSisa ? `Pesan ${formatQty(qty)} ${unit}, sisanya Pending` : "Pesan dari yang akan datang"}
              </Button>
            )}
          </div>
        )}
      </div>

      {selected && !blocked && <RollReconcileSheet
        key={selected.id}
        open={showReconcile}
        productId={selected.id}
        entityId={entityId}
        targetQty={Math.round((Number(qty) || 0) * factor * 100) / 100}
        unitPrice={baseUnitPrice}
        baseUnit={baseUnit}
        customerId={customerId}
        city={city}
        onClose={() => setShowReconcile(false)}
        onConfirm={(rollLines, totalQty, snapshot, choice) => {
          if (blocked) return;
          setShowReconcile(false);
          // Cek UI UAT v3 (S7) — stok kurang: qty penuh (bukan hanya roll yang ada; 0 roll dulu = keranjang kosong).
          if (choice === "take_all") { masuk(qty, unit); onClose(); return; }
          masuk(totalQty, baseUnit, { purchase_mode: "roll", roll_lines: rollLines, rolls_snapshot: snapshot, rounding_choice: choice, target_quantity: Math.round((Number(qty) || 0) * factor * 100) / 100 });
          onClose();
        }}
      />}
    </div>
    </JendelaPortal>
  );
}
