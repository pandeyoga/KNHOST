import KNDatePicker from "@/components/KNDatePicker";
import Button from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { Bagian, DaftarNilai, Isian, Samping } from "../../purchasing/daftarBagian";
import { useEffect, useState } from "react";
import { formatCurrency, formatDecimal } from "../../../utils/formatters";
import axios, { API } from "../../../services/apiClient";
import { computeOrderPreview } from "../../../utils/pricing";
import KNSelect from "../../../components/KNSelect";
import SiteSelect from "../../../components/SiteSelect";
import { supplierCodesLabel } from "../../../utils/productSearch";   // MD-08
import DecimalInput from "../../../components/DecimalInput";
import QtyDual from "../../../components/QtyDual";
import UomConvertHint from "../../../components/UomConvertHint";
import useUomConversions from "../../../hooks/useUomConversions";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { parseDecimal } from "../../../utils/decimalInput";
import POBudgetPanel from "./POBudgetPanel";
import ProductColorChip from "../../../components/ProductColorChip";
import ProductSelect from "../../../components/ProductSelect";
import GroupEntityBadge, { GroupEntityNotice, isGroupEntityPartner }
  from "../../../components/GroupEntityBadge";

/**
 * POCreateForm — isi jendela "Buat pesanan pembelian" (kerangkanya `FormModal` milik PurchaseOrderManagement).
 * Props: formData, setFormData, newItem, setNewItem,
 *        products, warehouses, onSubmit, onCancel, onAddItem, onRemoveItem
 * Depth #3 — auto-isi harga & unit dari price-list supplier saat produk dipilih.
 */
export default function POCreateForm({
  formData, setFormData,
  newItem, setNewItem,
  products, onProductPicked, stage = "", warehouses, suppliers = [],
  onSubmit, onCancel,
  onAddItem, onRemoveItem,
  submitting = false,
  error = "", alasan = null,
  buyerSlot = null,
}) {
  // Tombol simpan TETAP milik komponen ini: label & keadaan matinya bergantung pada `supplierIsGroupEntity` (E7.2),
  // jadi memindahkannya ke kaki FormModal akan menghapus pagar "pemasok itu badan usaha grup".
  const activeSuppliers = suppliers.filter((s) => s.status !== "inactive");
  // FASE E-7 (E7.2) — pemasok yang dipilih; dipakai untuk mengenali badan usaha grup
  // (lencana + pita penjelas + tombol Buat PO dimatikan sebelum ditolak server).
  const selectedSupplier = suppliers.find((s) => s.id === formData.supplier_id) || null;
  const supplierIsGroupEntity = isGroupEntityPartner(selectedSupplier);
  // Fase A · PS-09/D-19 — opsi grade dari registry; TIDAK ada nilai default.
  const { options: enumOptions } = useDomainEnums();
  const gradeOptions = enumOptions("grade");
  const [priceHint, setPriceHint] = useState("");
  const [priceRef, setPriceRef] = useState(0);   // harga acuan (untuk warning deviasi)
  const [priceSource, setPriceSource] = useState("");  // FASE F-2 — sumber harga (contract/last/master)
  const [priceBelowMoq, setPriceBelowMoq] = useState(false);  // FASE F-2 — di bawah MOQ kontrak
  // P0-1 — config pajak efektif (PPN Masukan) untuk estimasi breakdown live.
  const [taxCfg, setTaxCfg] = useState({ ppn_rate: 12, ppn_mode: "excluded", is_pkp: true, dpp_nilai_lain: false });
  const [purchasingCfg, setPurchasingCfg] = useState({});   // KN-D19 — sakelar diskon pembelian

  useEffect(() => {
    let alive = true;
    axios.get(`${API}/settings/effective`)
      .then((res) => {
        const t = res.data?.tax || {};
        if (alive) setPurchasingCfg(res.data?.purchasing || {});
        if (alive) setTaxCfg({
          ppn_rate: Number(t.ppn_rate ?? 12),
          dpp_nilai_lain: !!t.dpp_nilai_lain,
          ppn_mode: t.ppn_mode || "excluded",
          is_pkp: t.is_pkp !== false,
        });
      })
      .catch(() => { /* default 11% excluded */ });
    return () => { alive = false; };
  }, []);

  // PS-15/R5 — nilai input boleh berupa teks berkoma ("10,5"); num() menormalkan
  // untuk semua hitungan tampilan (backend memakai parse_decimal yang setara).
  const num = (v) => { const n = parseDecimal(v); return Number.isNaN(n) ? 0 : n; };
  const round2 = (n) => Math.round((num(n) + Number.EPSILON) * 100) / 100;
  const clampPct = (v) => Math.min(Math.max(num(v), 0), 100);

  // P0-1 / KN-D19 / KN-D21 — estimasi harga PO memakai SATU cermin server (`computeOrderPreview`,
  // bagian `purchasing`): sakelar diskon `purchasing.allow_item_discount/allow_order_discount`
  // dihormati (dulu layar tetap memotong padahal server mengabaikannya → total tersimpan
  // lebih tinggi dari yang disetujui di layar), dan tax_mode non_ppn = tax_override server.
  const pricing = (() => {
    const p = computeOrderPreview(
      formData.items.map((it) => ({ price: num(it.price), quantity: num(it.quantity), discount_percent: clampPct(it.discount_percent) })),
      formData.order_discount_percent,
      { purchasing: purchasingCfg, tax: taxCfg },
      { cfgSection: "purchasing", taxOverride: formData.tax_mode === "non_ppn" ? "non_ppn" : undefined },
    );
    const noTax = !p.isPkp || p.ppnRate <= 0;
    return { gross: p.gross, itemDisc: p.itemsDisc, oda: p.orderDisc, discTotal: p.discountTotal, net: p.net,
             dpp: p.dpp, ppn: p.ppn, grand: p.grand, rate: noTax ? 0 : p.ppnRate, mode: p.mode, noTax,
             dppNilaiLain: p.dppNilaiLain, allowItem: p.allowItem, allowOrder: p.allowOrder };
  })();

  function handleSupplierSelect(v) {
    if (v) {
      const s = suppliers.find((x) => x.id === v);
      setFormData({
        ...formData, supplier_id: v,
        supplier_name: s?.name || "",
        supplier_contact: s ? [s.pic_name, s.phone].filter(Boolean).join(" · ") : formData.supplier_contact,
      });
    } else {
      setFormData({ ...formData, supplier_id: "", supplier_name: "" });
    }
    setPriceHint(""); setPriceRef(0);
  }

  // Depth #3 — resolusi harga supplier untuk auto-isi item (per produk & qty).
  async function resolveItemPrice(productId, qty, baseUnit) {
    if (!productId) { setPriceHint(""); setPriceRef(0); setPriceSource(""); setPriceBelowMoq(false); return; }
    try {
      // FASE F-2 — resolver terpadu (kontrak pembelian → harga terakhir → master).
      const res = await axios.get(`${API}/purchase-orders/resolve-sourcing`, {
        params: { supplier_id: formData.supplier_id || "", product_id: productId, qty: qty || 0, unit: baseUnit || "" },
      });
      const r = res.data || {};
      setPriceSource(r.source || "");
      setPriceRef(["contract", "price_list", "supplier_item"].includes(r.source) ? Number(r.price) || 0 : 0);
      if (r.price > 0) {
        setNewItem((cur) => ({ ...cur, price: r.price, unit: r.unit || cur.unit || baseUnit }));
        const map = {
          contract: `Harga kontrak ${r.contract_number}: ${formatCurrency(r.price)} / ${r.unit}`,
          supplier_item: `Harga beli terakhir${r.supplier_sku ? ` (${r.supplier_sku})` : ""}: ${formatCurrency(r.price)} / ${r.unit}`,
          price_list: `Harga dari daftar harga pemasok: ${formatCurrency(r.price)} / ${r.unit}`,
          product_master: `Harga acuan di data barang: ${formatCurrency(r.price)} / ${r.unit}`,
        };
        let hint = map[r.source] || `Harga acuan: ${formatCurrency(r.price)} / ${r.unit}`;
        setPriceHint(hint);
        setPriceBelowMoq(!!r.below_moq);
      } else {
        setPriceHint(""); setPriceSource(""); setPriceBelowMoq(false);
      }
    } catch { /* diam: auto-isi opsional */ }
  }

  function handleItemProductSelect(prod) {
    const v = prod?.id || "";
    onProductPicked?.(prod);
    const baseUnit = prod?.base_unit || newItem.unit || "meter";
    // Default grade dari master produk (bisa diganti) — dulu kosong tanpa label,
    // pengguna baru tahu wajib saat "Tambah Item" ditolak.
    const defGrade = newItem.expected_grade || prod?.default_grade || prod?.grade || "";
    setNewItem({ ...newItem, product_id: v, unit: baseUnit, expected_grade: defGrade });
    if (!v) { setPriceHint(""); return; }
    resolveItemPrice(v, newItem.quantity, baseUnit);
  }

  const { unitOptions: uomUnitOptions, perDocFactorUnits } = useUomConversions();
  const uomCatalogUnits = uomUnitOptions();
  const selProduct = products.find((p) => p.id === newItem.product_id);
  const selBaseUnit = selProduct?.base_unit || "meter";
  // FASE B (D-06/D-07) — opsi satuan dari KATALOG server (bukan daftar hardcode) dan
  // konversi/pratinjau dihitung server (lihat <UomConvertHint/>), bukan rumus di FE.
  const unitOptions = (() => {
    const opts = [{ value: selBaseUnit, label: `${selBaseUnit} (satuan dasar)` }];
    (uomCatalogUnits || []).forEach((u) => {
      if (u.value !== selBaseUnit) opts.push(u);
    });
    if (newItem.unit && !opts.some((o) => o.value === newItem.unit)) {
      opts.push({ value: newItem.unit, label: newItem.unit });
    }
    return opts;
  })();

  function handleItemQtyChange(e) {
    const raw = e.target.value;
    const qty = num(raw);
    setNewItem({ ...newItem, quantity: raw });
    if (newItem.product_id) {
      const prod = products.find((p) => p.id === newItem.product_id);
      resolveItemPrice(newItem.product_id, qty, prod?.base_unit || newItem.unit || "meter");
    }
  }
  const satuan = newItem.unit || selBaseUnit;
  const ringkas = [
    ["Subtotal", formatCurrency(pricing.gross), "summary-subtotal"],
    pricing.itemDisc > 0 && ["Diskon barang", `− ${formatCurrency(pricing.itemDisc)}`, "summary-item-discount"],
    pricing.oda > 0 && ["Diskon pesanan", `− ${formatCurrency(pricing.oda)}`, "summary-order-discount"],
    ["DPP", formatCurrency(pricing.dpp), "summary-dpp"],
    [`PPN${pricing.rate > 0 ? ` ${formatDecimal(pricing.rate)}%` : ""}`, pricing.noTax ? "—" : formatCurrency(pricing.ppn), "summary-ppn"],
    ["Total", formatCurrency(pricing.grand), "summary-grand-total"],
  ].filter(Boolean);
  return (
    <div data-testid="create-po-form" className="grid gap-5">
      {buyerSlot}
      {/* E7.2 — jelaskan LEBIH DULU bila lawan transaksinya badan usaha grup, supaya tombol tidak "diam-diam gagal". */}
      {supplierIsGroupEntity && <GroupEntityNotice partner={selectedSupplier} />}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Isian label="Pemasok">
          <KNSelect data-testid="supplier-master-select" value={formData.supplier_id || ""} onValueChange={handleSupplierSelect} className="field" placeholder="Pilih pemasok" searchable
            options={[{ value: "", label: "Belum ada di daftar, isi namanya sendiri" }, ...activeSuppliers.map((s) => ({
              value: s.id,
              // E7.2 — badan usaha grup ditandai SEJAK di daftar pilihan.
              label: `${s.code} · ${s.name}${isGroupEntityPartner(s) ? ", PT di dalam grup" : ""}` }))]} />
          {selectedSupplier && isGroupEntityPartner(selectedSupplier) && <span className="mt-1 block"><GroupEntityBadge partner={selectedSupplier} /></span>}
        </Isian>
        {!formData.supplier_id && (
          <Isian label="Nama pemasok"><input data-testid="supplier-name-input" type="text" value={formData.supplier_name} className="field"
            onChange={(e) => setFormData({ ...formData, supplier_name: e.target.value })} /></Isian>
        )}
        <Isian label="Kontak pemasok"><input data-testid="supplier-contact-input" type="text" value={formData.supplier_contact} className="field" placeholder="Boleh kosong"
          onChange={(e) => setFormData({ ...formData, supplier_contact: e.target.value })} /></Isian>
        {/* UAT 24 Okt (P9) — PO dikirim ke LOKASI; barang masuk lewat gudang penerimaan lokasi itu. */}
        <SiteSelect testId="po-ship-to-site" value={formData.ship_to_site_id} onChange={(v) => setFormData({ ...formData, ship_to_site_id: v, warehouse_id: "" })} />
        <Isian label="Perkiraan datang"><KNDatePicker data-testid="delivery-date-input" value={formData.expected_delivery_date} onChange={(v) => setFormData({ ...formData, expected_delivery_date: v })} /></Isian>
        <Isian label="Alasan membeli jadi"><input data-testid="po-route-reason-input" value={formData.route_reason || ""} className="field" placeholder="Wajib bila barangnya juga bisa dibuat di makloon"
          onChange={(e) => setFormData({ ...formData, route_reason: e.target.value })} /></Isian>
        <Isian label="Catatan" className="sm:col-span-2"><textarea data-testid="po-notes-input" value={formData.notes} className="field" rows={2} placeholder="Boleh kosong"
          onChange={(e) => setFormData({ ...formData, notes: e.target.value })} /></Isian>
      </div>

      <Bagian judul="Barang">
        <div className="grid grid-cols-2 items-end gap-3 sm:grid-cols-6">
          <Isian label="Pilih barang" className="col-span-2 sm:col-span-4">
            <ProductSelect compact triggerTestId="item-product-select" value={newItem.product_id} label="Pilih barang" stage={stage} supplierId={formData.supplier_id} onSelect={handleItemProductSelect}
              valueName={selProduct ? `${selProduct.sku} - ${selProduct.name}${supplierCodesLabel(selProduct)}` : ""} />
          </Isian>
          <Isian label="Grade" className="col-span-2">
            <KNSelect data-testid="item-expected-grade-select" value={newItem.expected_grade || ""} onValueChange={(v) => setNewItem({ ...newItem, expected_grade: v })} className="field" placeholder="Pilih grade" options={gradeOptions} />
          </Isian>
          <Isian label="Jumlah"><DecimalInput data-testid="item-qty-input" min={0} value={newItem.quantity} onChange={(v) => handleItemQtyChange({ target: { value: v } })} /></Isian>
          <Isian label="Satuan"><KNSelect data-testid="item-unit-select" value={satuan} onValueChange={(v) => setNewItem({ ...newItem, unit: v })} className="field" options={unitOptions} /></Isian>
          {/* FASE U — DUA SATUAN: jumlah roll boleh kosong = "tidak menyebut jumlah roll" (tampil "—", bukan 0). */}
          <Isian label="Jumlah roll"><input data-testid="item-qty-rolls-input" type="number" min="0" placeholder="Boleh kosong" value={newItem.qty_rolls ?? ""} className="field text-right"
            onChange={(e) => setNewItem({ ...newItem, qty_rolls: e.target.value })} /></Isian>
          <Isian label={`Harga per ${satuan}`}><DecimalInput data-testid="item-price-input" min={0} value={newItem.price} onChange={(v) => setNewItem({ ...newItem, price: v })} /></Isian>
          <Isian label="Diskon, %"><DecimalInput data-testid="item-discount-input" min="0" max="100" disabled={!pricing.allowItem} className="field text-right"
            title={pricing.allowItem ? undefined : "Diskon barang dimatikan di Pengaturan Pembelian"} value={pricing.allowItem ? newItem.discount_percent : 0}
            onChange={(v) => setNewItem({ ...newItem, discount_percent: parseDecimal(v) || 0 })} /></Isian>
          <Button testId="add-item-button" onClick={onAddItem}>Tambahkan</Button>
        </div>
        {/* Panjang 1 PANEL berbeda per pesanan → isinya ditulis di baris dokumen; hanya muncul untuk satuan yang masternya "faktor per dokumen". */}
        {perDocFactorUnits.includes(String(satuan).toLowerCase()) && (
          <Isian label={`Isi 1 ${satuan} di pesanan ini, dalam ${selBaseUnit}`} className="mt-3 sm:w-64"><DecimalInput data-testid="item-unit-factor-input" placeholder="Contoh: 1,6" min={0}
            value={newItem.unit_factor} onChange={(v) => setNewItem({ ...newItem, unit_factor: v })} /></Isian>
        )}
        {/* FIX-6 (keputusan pemilik 10 Nov) — roll baris ini otomatis dirutekan ke gedung inspeksi sesudah diterima. */}
        <label className="mt-2 flex min-h-touch items-center gap-2 text-fs-14 sm:min-h-0" data-testid="item-inspection-requested-label">
          <input type="checkbox" className="h-4 w-4 accent-kn-action" data-testid="item-inspection-requested" checked={!!newItem.inspection_requested}
            onChange={(e) => setNewItem({ ...newItem, inspection_requested: e.target.checked })} />
          Minta diperiksa dulu di gedung inspeksi sesudah datang
        </label>
        <UomConvertHint testId="po-uom-hint" productId={newItem.product_id} baseUnit={selBaseUnit} qty={newItem.quantity} unit={satuan} suffix={num(newItem.price) > 0 ? ` · harga per ${satuan}` : ""} />
        {priceHint && <p data-testid="po-price-hint" data-sumber={priceSource} className="mt-1 text-fs-12 text-kn-text-2">{priceHint}</p>}
        {priceBelowMoq && <p data-testid="po-moq-warning" className="mt-1 text-fs-12 text-kn-warning-text">Jumlahnya di bawah pesanan paling sedikit di kontrak.</p>}
        {priceRef > 0 && num(newItem.price) > priceRef && (
          <p data-testid="po-price-warning" className="mt-1 text-fs-12 text-kn-warning-text">Harga di atas daftar harga ({formatCurrency(priceRef)}). PO mungkin perlu disetujui dulu.</p>
        )}
        {formData.items.length > 0 && (
          <div className="mt-3">
            <ResponsiveTable testId="po-items" what="barang" rows={formData.items.map((it, i) => ({ ...it, i, p: products.find((pr) => pr.id === it.product_id) }))} rowKey="i" rowTestId={(r) => `po-item-row-${r.i}`} columns={[
              { key: "p", header: "Barang", mobile: "title", lebar: 280, render: (r) => <>{r.p?.sku} — {r.p?.name}<ProductColorChip product={r.p} supplierId={formData.supplier_id} compact className="ml-1" />
                {r.inspection_requested && <Samping testId={`po-item-inspection-${r.i}`}>minta diperiksa</Samping>}</> },
              { key: "qty", header: "Jumlah", align: "right", mobile: "subtitle", render: (r) => <QtyDual rolls={r.qty_rolls} measure={r.quantity} unit={r.unit} factor={r.unit_factor} factorTo={r.unit_factor_to} testId={`po-item-qty-${r.i}`} /> },
              { key: "price", header: "Harga", align: "right", render: (r) => formatCurrency(r.price) },
              { key: "disc", header: "Diskon", align: "right", render: (r) => <span data-testid={`po-item-disc-${r.i}`}>{clampPct(r.discount_percent) > 0 ? `${clampPct(r.discount_percent)}%` : "—"}</span> },
              { key: "grade", header: "Grade", render: (r) => <span data-testid={`po-item-grade-${r.i}`}>{r.expected_grade || "—"}</span> },
              { key: "total", header: "Subtotal", align: "right", render: (r) => {
                const sub = round2(num(r.price) * num(r.quantity));   // KN-D19
                return <b data-testid={`po-item-linetotal-${r.i}`}>{formatCurrency(round2(sub - (pricing.allowItem ? sub * clampPct(r.discount_percent) / 100 : 0)))}</b>; } },
            ]} actions={(r) => <Button kecil testId={`remove-item-${r.i}`} onClick={() => onRemoveItem(r.i)}>Hapus</Button>} />
          </div>
        )}
      </Bagian>

      {formData.items.length > 0 && (
        <>
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            <div className="grid content-start gap-3">
              <Isian label="Diskon pesanan, %"><DecimalInput data-testid="order-discount-input" min="0" max="100" placeholder="0" disabled={!pricing.allowOrder} className="field text-right"
                title={pricing.allowOrder ? undefined : "Diskon pesanan dimatikan di Pengaturan Pembelian"} value={pricing.allowOrder ? formData.order_discount_percent : 0}
                onChange={(v) => setFormData({ ...formData, order_discount_percent: parseDecimal(v) || 0 })} /></Isian>
              <Isian label="PPN"><KNSelect data-testid="po-tax-mode-select" value={formData.tax_mode || ""} onValueChange={(v) => setFormData({ ...formData, tax_mode: v })} className="field"
                options={[{ value: "", label: taxCfg.is_pkp ? `PPN ${formatDecimal(taxCfg.ppn_rate)}%, mengikuti pengaturan` : "Tanpa PPN (bukan PKP)" }, { value: "non_ppn", label: "Tanpa PPN (pemasok bukan PKP)" }]} /></Isian>
            </div>
            <Bagian judul="Perkiraan total" testId="po-pricing-summary"><DaftarNilai kolom={1} isi={ringkas} /></Bagian>
          </div>
          {/* R6.3 — tag anggaran + pratinjau sisa anggaran */}
          <POBudgetPanel formData={formData} setFormData={setFormData} dppAmount={pricing.dpp} entityId={formData.entity_id || ""} />
        </>
      )}

      {alasan}
      {/* Galat tampil DI DALAM jendela (INV-UI-03 C): bilah galat layar induk tertutup lapisan ini. */}
      <div className="kn-modal-foot sticky -bottom-4 z-10 -mx-[18px] -mb-4">
      {error && <p data-testid="po-form-error" role="alert" className="kn-modal-error">{error}</p>}
      <div className="kn-modal-actions">
        <Button testId="cancel-form-button" disabled={submitting} onClick={onCancel}>Batal</Button>
        {/* E7.2 — tombol DIMATIKAN, bukan dibiarkan gagal di server; pita di atas memberi satu klik ke jalan yang benar. */}
        <Button jenis="utama" testId="submit-po-button" sibuk={submitting} disabled={supplierIsGroupEntity} onClick={onSubmit}
          title={supplierIsGroupEntity ? `${selectedSupplier?.name} adalah badan usaha di dalam grup. Catat pembeliannya lewat menu Antar Entitas.` : undefined}>
          {supplierIsGroupEntity ? "Pakai menu Antar PT" : "Simpan PO"}
        </Button>
      </div>
      </div>
    </div>
  );
}
