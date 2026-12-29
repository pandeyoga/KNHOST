import KNDatePicker from "@/components/KNDatePicker";
import Button from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { Bagian, DaftarNilai, Isian } from "../../purchasing/daftarBagian";
import { useEffect, useState } from "react";
import { formatCurrency, formatDecimal, formatQty, isMasked, NOMINAL_MASK_RP, todayWib } from "../../../utils/formatters";
import axios, { API } from "../../../services/apiClient";
import { computeOrderPreview } from "../../../utils/pricing";
import KNSelect from "../../../components/KNSelect";
import SiteSelect from "../../../components/SiteSelect";
import { supplierCodesLabel } from "../../../utils/productSearch";   // MD-08
import DecimalInput from "../../../components/DecimalInput";
import UomConvertHint from "../../../components/UomConvertHint";
import useUomConversions from "../../../hooks/useUomConversions";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { parseDecimal } from "../../../utils/decimalInput";
import { adaHarga, cariHarga, kalimatDiskonLepas, kalimatHarga, ketikHarga, lepasHarga, PAJAK_KOSONG, pasangHarga, TANPA_PPN } from "./hargaBeli";
import POBudgetPanel from "./POBudgetPanel";
import ProductColorChip from "../../../components/ProductColorChip";
import ProductSelect from "../../../components/ProductSelect";
import { rollsText } from "../../../components/QtyDual";
import GroupEntityBadge, { GroupEntityNotice, isGroupEntityPartner }
  from "../../../components/GroupEntityBadge";

/** Keterangan di bawah baris: permintaan asalnya, jumlah rollnya, dan dari mana harganya. Tidak ditaruh di samping isian supaya tidak bertumpuk. */
function CatatanBaris({ r }) {
  const harga = r.diketik ? "" : kalimatHarga(r.asal);
  const ragu = !adaHarga(r.asal?.price) || r.asal?.source === "pr_estimate";
  const bagian = [
    r.pr?.length > 0 && <span key="pr" data-testid={`po-item-pr-${r.i}`} className={r.satuanBeda ? "text-kn-warning-text" : ""}>
      {r.satuanBeda ? "Satuannya beda antar permintaan. Buat PO-nya sendiri-sendiri." : r.pr.map((x) => `${x.number} sisa ${formatQty(x.sisa)} ${r.unit}`).join(", ")}</span>,
    r.dulu && <span key="dulu" data-testid={`po-item-dulu-${r.i}`} className="text-kn-warning-text">Jumlah dan satuannya mengikuti permintaan, tadinya {r.dulu}</span>,
    r.pr?.length > 0 && parseDecimal(r.quantity) > r.sisa + 0.0005 && <span key="lebih" data-testid={`po-item-lebih-${r.i}`} className="text-kn-warning-text">
      Lebih {formatQty(Math.round((parseDecimal(r.quantity) - r.sisa) * 1000) / 1000)} {r.unit} dari permintaannya. Boleh, dengan alasan</span>,
    rollsText(r.qty_rolls) && <span key="roll" data-testid={`po-item-qty-${r.i}`}>{rollsText(r.qty_rolls)}</span>,
    r.inspection_requested && <span key="periksa" data-testid={`po-item-inspection-${r.i}`}>Minta diperiksa dulu</span>,
    kalimatDiskonLepas(r) && <span key="diskon" data-testid={`po-item-diskon-lepas-${r.i}`} className="text-kn-warning-text">{kalimatDiskonLepas(r)}</span>,
    harga && <span key="harga" data-testid={`po-item-price-source-${r.i}`} className={ragu ? "text-kn-warning-text" : ""}>{harga}</span>,
  ].filter(Boolean);
  return bagian.length ? <p className="flex flex-wrap gap-x-4 gap-y-1 text-fs-12 text-kn-text-2">{bagian}</p> : null;
}

/**
 * POCreateForm — isi jendela "Buat pesanan pembelian" (kerangka dan simpannya `BuatPOModal`), dipakai semua pintu PO (PP-07).
 * Harga dicari server menurut pemasok, barang, jumlah, dan SATUAN yang sedang dipilih; yang belum diketahui dibiarkan kosong.
 * Baris dari permintaan (`it.pr`) memakai satuan permintaannya; membeli melebihi sisanya boleh dengan alasan. Barang lain boleh ikut di PO yang sama.
 */
export default function POCreateForm({
  formData, setFormData,
  newItem, setNewItem,
  products, onProductPicked, stage = "", suppliers = [], terms = [], pt = "", pajak = PAJAK_KOSONG,
  terbuka = [], onPenuhi, pemasokTetap = false, tombol = "Simpan PO",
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
  const dariPr = (formData.permintaan || []).length > 0;
  const asal = newItem.asal || null;   // harga yang ditemukan untuk barang yang sedang diisi, per satuan yang dipilih
  // P0-1 — config pajak efektif (PPN Masukan) untuk estimasi breakdown live.
  const [taxCfg, setTaxCfg] = useState({ ppn_rate: 12, ppn_mode: "excluded", is_pkp: true, dpp_nilai_lain: false });
  const pajakForm = formData.tax_mode || pajak.tax_mode;   // belum dipilih orang = ikut pemasoknya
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
      { purchasing: purchasingCfg, tax: { ...taxCfg, ...(typeof formData.price_includes_ppn === "boolean" ? { ppn_mode: formData.price_includes_ppn ? "included" : "excluded" } : {}) } },
      { cfgSection: "purchasing", taxOverride: pajakForm === "non_ppn" ? "non_ppn" : undefined },
    );
    const noTax = !p.isPkp || p.ppnRate <= 0;
    return { gross: p.gross, itemDisc: p.itemsDisc, oda: p.orderDisc, discTotal: p.discountTotal, net: p.net,
             dpp: p.dpp, ppn: p.ppn, grand: p.grand, rate: noTax ? 0 : p.ppnRate, mode: p.mode, noTax,
             dppNilaiLain: p.dppNilaiLain, allowItem: p.allowItem, allowOrder: p.allowOrder };
  })();

  function handleSupplierSelect(v) {
    // Harga, diskon, dan PPN pemasok lama dilepas; yang diketik orang tetap.
    const lepas = { tax_mode: "", items: formData.items.map(lepasHarga), ...(formData.ppnDipilih || formData.items.some((i) => i.diketik) ? {} : { price_includes_ppn: null }) };
    if (v) {
      const s = suppliers.find((x) => x.id === v);
      setFormData({
        ...formData, ...lepas, supplier_id: v,
        supplier_name: s?.name || "",
        supplier_contact: s ? [s.pic_name, s.phone].filter(Boolean).join(" · ") : formData.supplier_contact,
      });
    } else {
      setFormData({ ...formData, ...lepas, supplier_id: "", supplier_name: "" });
    }
    if (newItem.product_id) { const item = lepasHarga(newItem); setNewItem(item); resolveItemPrice(item, v); }
  }

  /** Dasar PPN untuk harga barang yang sedang diisi: pilihan orang, atau yang sudah dipakai barang lain di PO ini; null = dasar sumbernya. */
  const dasarBaru = (f = formData) => ((f.tax_mode || pajak.tax_mode) === "non_ppn" ? false : f.ppnDipilih || f.items.length ? f.price_includes_ppn : null);
  /** Harga barang yang sedang diisi, per satuan yang dipilih, beserta diskonnya. Yang diketik orang tidak ditimpa kecuali satuannya diganti:
      angkanya milik satuan lama. */
  async function resolveItemPrice(item, pemasok = formData.supplier_id, timpa = false, termasukPpn = dasarBaru()) {
    if (!item.product_id) return;
    try {
      const h = await cariHarga({ pemasok, barang: item.product_id, jumlah: num(item.quantity), satuan: item.unit, pt, termasukPpn });
      setNewItem((cur) => (cur.product_id !== item.product_id || (cur.unit || "") !== (item.unit || "") ? cur
        : { ...pasangHarga({ ...cur, ...(timpa ? { diketik: false } : {}) }, h), unit: cur.unit || h.unit }));
    } catch { /* isian harga tetap bisa diketik */ }
  }

  function handleItemProductSelect(prod) {
    const v = prod?.id || "";
    onProductPicked?.(prod);
    // Default grade dari master produk (bisa diganti) — dulu kosong tanpa label,
    // pengguna baru tahu wajib saat "Tambah Item" ditolak.
    const item = { ...newItem, product_id: v, unit: prod?.base_unit || "", price: "", diketik: false, discount_percent: 0, diskonDiketik: false, asal: null, expected_grade: prod?.default_grade || prod?.grade || "" };
    setNewItem(item);
    resolveItemPrice(item);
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

  function handleItemQtyChange(v) {   // jumlah hanya memilih tingkat harganya; satuan dan harga yang diketik tidak berubah
    setNewItem({ ...newItem, quantity: v });
    resolveItemPrice({ ...newItem, quantity: v });
  }
  function handleItemUnitChange(v) {
    setNewItem({ ...newItem, unit: v });
    resolveItemPrice({ ...newItem, unit: v }, formData.supplier_id, true);
  }
  /** Pilihan PPN: harga yang ditemukan sendiri dihitung ulang ke dasar itu; harga ketikan tetap angkanya. */
  function pilihPpn(isi) {
    const f = { ...formData, ...isi };
    setFormData(f);
    if (newItem.product_id && !newItem.diketik) resolveItemPrice(newItem, f.supplier_id, false, dasarBaru(f));
  }
  const ubahBaris = (k, isi) => setFormData({ ...formData, items: formData.items.map((it, i) => (i === k ? { ...it, ...isi } : it)) });
  const lewat = formData.expected_delivery_date && formData.expected_delivery_date < todayWib();
  const satuan = newItem.unit || selBaseUnit;
  const tersamar = formData.items.some((i) => isMasked(i.price));   // harga tidak tampil untuk akun ini: totalnya juga
  const uang = (n) => (tersamar ? NOMINAL_MASK_RP : formatCurrency(n));
  const ringkas = [
    ["Subtotal", uang(pricing.gross), "summary-subtotal"],
    pricing.itemDisc > 0 && ["Diskon barang", `− ${uang(pricing.itemDisc)}`, "summary-item-discount"],
    pricing.oda > 0 && ["Diskon pesanan", `− ${uang(pricing.oda)}`, "summary-order-discount"],
    ["DPP", uang(pricing.dpp), "summary-dpp"],
    [`PPN${pricing.rate > 0 ? ` ${formatDecimal(pricing.rate)}%` : ""}`, pricing.noTax ? "—" : uang(pricing.ppn), "summary-ppn"],
    ["Total", uang(pricing.grand), "summary-grand-total"],
  ].filter(Boolean);
  return (
    <div data-testid="create-po-form" className="grid gap-5">
      {buyerSlot}
      {/* E7.2 — jelaskan LEBIH DULU bila lawan transaksinya badan usaha grup, supaya tombol tidak "diam-diam gagal". */}
      {supplierIsGroupEntity && <GroupEntityNotice partner={selectedSupplier} />}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Isian label="Pemasok">
          <KNSelect data-testid="supplier-master-select" value={formData.supplier_id || ""} onValueChange={handleSupplierSelect} disabled={pemasokTetap} className="field" placeholder="Pilih pemasok" searchable
            options={[...(dariPr || pemasokTetap ? [] : [{ value: "", label: "Belum ada di daftar, isi namanya sendiri" }]), ...activeSuppliers.map((s) => ({
              value: s.id,
              // E7.2 — badan usaha grup ditandai SEJAK di daftar pilihan.
              label: `${s.code} · ${s.name}${isGroupEntityPartner(s) ? ", PT di dalam grup" : ""}` }))]} />
          {selectedSupplier && isGroupEntityPartner(selectedSupplier) && <span className="mt-1 block"><GroupEntityBadge partner={selectedSupplier} /></span>}
        </Isian>
        {!formData.supplier_id && !dariPr && (
          <Isian label="Nama pemasok"><input data-testid="supplier-name-input" type="text" value={formData.supplier_name} className="field"
            onChange={(e) => setFormData({ ...formData, supplier_name: e.target.value })} /></Isian>
        )}
        <Isian label="Kontak pemasok"><input data-testid="supplier-contact-input" type="text" value={formData.supplier_contact} className="field" placeholder="Boleh kosong"
          onChange={(e) => setFormData({ ...formData, supplier_contact: e.target.value })} /></Isian>
        {/* UAT 24 Okt (P9) — PO dikirim ke LOKASI; barang masuk lewat gudang penerimaan lokasi itu. */}
        <SiteSelect testId="po-ship-to-site" entityId={pt && pt !== "all" ? pt : ""} value={formData.ship_to_site_id} onChange={(v) => setFormData({ ...formData, ship_to_site_id: v, warehouse_id: "" })} />
        <Isian label="Perkiraan datang"><KNDatePicker data-testid="delivery-date-input" value={formData.expected_delivery_date} onChange={(v) => setFormData({ ...formData, expected_delivery_date: v })} />
          {!formData.expected_delivery_date && <span data-testid="po-date-auto" className="mt-1 block text-fs-12 text-kn-text-2">Kosong = dihitung dari lama kirim pemasoknya</span>}
          {lewat && <span data-testid="po-date-past" className="mt-1 block text-fs-12 text-kn-warning-text">Tanggal ini sudah lewat. Isi tanggal datang yang baru.</span>}</Isian>
        <Isian label="Termin bayar"><KNSelect data-testid="po-payment-term" className="field" value={formData.payment_term_code || ""} onValueChange={(v) => setFormData({ ...formData, payment_term_code: v })}
          options={[{ value: "", label: "Ikut kontrak atau pemasoknya" }, ...terms.map((t) => ({ value: t.code, label: [t.code, t.name].filter(Boolean).join(", ") }))]} /></Isian>
        <Isian label="Alasan membeli jadi"><input data-testid="po-route-reason-input" value={formData.route_reason || ""} className="field" placeholder="Wajib bila barangnya juga bisa dibuat di makloon"
          onChange={(e) => setFormData({ ...formData, route_reason: e.target.value })} /></Isian>
        <Isian label="Catatan" className="sm:col-span-2"><textarea data-testid="po-notes-input" value={formData.notes} className="field" rows={2} placeholder="Boleh kosong"
          onChange={(e) => setFormData({ ...formData, notes: e.target.value })} /></Isian>
      </div>

      <Bagian judul="Barang">
        {terbuka.length > 0 && (
          <div className="notice-bar warning mb-3" data-testid="po-open-requests">
            <span className="min-w-0">Sudah diminta dan belum dibeli: {terbuka.map((t) => `${t.number} ${t.sku} ${formatQty(t.sisa)} ${t.unit}`).join("; ")}.</span>
            {onPenuhi && <Button kecil testId="po-fulfil-requests" onClick={() => onPenuhi(terbuka)}>Penuhi permintaan itu</Button>}
          </div>
        )}
        <div className="grid grid-cols-2 items-end gap-3 sm:grid-cols-6">
          <Isian label="Pilih barang" className="col-span-2 sm:col-span-4">
            <ProductSelect compact triggerTestId="item-product-select" value={newItem.product_id} label="Pilih barang" stage={stage} supplierId={formData.supplier_id} onSelect={handleItemProductSelect}
              valueName={selProduct ? `${selProduct.sku} - ${selProduct.name}${supplierCodesLabel(selProduct)}` : ""} />
          </Isian>
          <Isian label="Grade" className="col-span-2">
            <KNSelect data-testid="item-expected-grade-select" value={newItem.expected_grade || ""} onValueChange={(v) => setNewItem({ ...newItem, expected_grade: v })} className="field" placeholder="Pilih grade" options={gradeOptions} />
          </Isian>
          <Isian label="Jumlah"><DecimalInput data-testid="item-qty-input" min={0} value={newItem.quantity} onChange={handleItemQtyChange} /></Isian>
          <Isian label="Satuan"><KNSelect data-testid="item-unit-select" value={satuan} onValueChange={handleItemUnitChange} className="field" options={unitOptions} /></Isian>
          {/* FASE U — DUA SATUAN: jumlah roll boleh kosong = "tidak menyebut jumlah roll" (tampil "—", bukan 0). */}
          <Isian label="Jumlah roll"><input data-testid="item-qty-rolls-input" type="number" min="0" placeholder="Boleh kosong" value={newItem.qty_rolls ?? ""} className="field text-right"
            onChange={(e) => setNewItem({ ...newItem, qty_rolls: e.target.value })} /></Isian>
          <Isian label={`Harga per ${satuan}`}><DecimalInput data-testid="item-price-input" min={0} value={newItem.price} placeholder="Belum ada" onChange={(v) => setNewItem(ketikHarga(newItem, v))} /></Isian>
          <Isian label="Diskon, %"><DecimalInput data-testid="item-discount-input" min="0" max="100" disabled={!pricing.allowItem} className="field text-right"
            title={pricing.allowItem ? undefined : "Diskon barang dimatikan di Pengaturan Pembelian"} value={pricing.allowItem ? newItem.discount_percent : 0}
            onChange={(v) => setNewItem({ ...newItem, discount_percent: parseDecimal(v) || 0, diskonDiketik: true })} /></Isian>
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
        {asal && kalimatHarga(asal) && <p data-testid="po-price-hint" data-sumber={asal.source} className={`mt-1 text-fs-12 ${adaHarga(asal.price) ? "text-kn-text-2" : "text-kn-warning-text"}`}>{kalimatHarga(asal)}</p>}
        {kalimatDiskonLepas(newItem) && <p data-testid="po-diskon-lepas" className="mt-1 text-fs-12 text-kn-warning-text">{kalimatDiskonLepas(newItem)}</p>}
        {asal?.below_moq && <p data-testid="po-moq-warning" className="mt-1 text-fs-12 text-kn-warning-text">Jumlahnya di bawah pesanan paling sedikit, {formatQty(asal.moq)} {asal.moq_unit}.</p>}
        {asal?.price > 0 && num(newItem.price) > asal.price && (
          <p data-testid="po-price-warning" className="mt-1 text-fs-12 text-kn-warning-text">Harga di atas yang tercatat ({formatCurrency(asal.price)}). PO mungkin perlu disetujui dulu.</p>
        )}
        {formData.items.length > 0 && (
          <div className="mt-3">
            <ResponsiveTable testId="po-items" what="barang" rows={formData.items.map((it, i) => ({ ...it, i, p: products.find((pr) => pr.id === it.product_id) || it }))} rowKey="i" rowTestId={(r) => `po-item-row-${r.i}`} columns={[
              { key: "p", header: "Barang", mobile: "title", lebar: 240, render: (r) => <>{r.p?.sku} — {r.p?.name}<ProductColorChip product={r.p} supplierId={formData.supplier_id} compact className="ml-1" /></> },
              { key: "qty", header: "Jumlah", align: "right", mobile: "subtitle", mobileWrap: true, lebar: 140, render: (r) => (
                <DecimalInput data-testid={`po-item-qty-input-${r.i}`} aria-label={`Jumlah ${r.p?.name || r.p?.sku || ""}`} min={0} suffix={r.unit} value={r.quantity} onChange={(v) => ubahBaris(r.i, { quantity: v })} />) },
              { key: "price", header: "Harga per satuan", align: "right", mobileWrap: true, lebar: 150, render: (r) => (
                <DecimalInput data-testid={`po-item-price-${r.i}`} aria-label={`Harga ${r.p?.name || r.p?.sku || ""}`} min={0} placeholder="Belum ada" value={r.price} onChange={(v) => ubahBaris(r.i, ketikHarga(formData.items[r.i], v))} />) },
              { key: "disc", header: "Diskon, %", align: "right", lebar: 90, render: (r) => (
                <DecimalInput data-testid={`po-item-disc-${r.i}`} aria-label={`Diskon ${r.p?.name || r.p?.sku || ""}`} min="0" max="100" placeholder="0" disabled={!pricing.allowItem} value={pricing.allowItem ? r.discount_percent || "" : 0}
                  onChange={(v) => ubahBaris(r.i, { discount_percent: parseDecimal(v) || 0, diskonDiketik: true })} />) },
              { key: "grade", header: "Grade", lebar: 150, render: (r) => (
                <KNSelect data-testid={`po-item-grade-${r.i}`} className="field" value={r.expected_grade || ""} placeholder="Pilih" options={gradeOptions} onValueChange={(v) => ubahBaris(r.i, { expected_grade: v })} />) },
              { key: "total", header: "Subtotal", align: "right", lebar: 130, render: (r) => {
                if (isMasked(r.price)) return <b data-testid={`po-item-linetotal-${r.i}`}>{r.price}</b>;
                const sub = round2(num(r.price) * num(r.quantity));   // KN-D19
                return <b data-testid={`po-item-linetotal-${r.i}`}>{formatCurrency(round2(sub - (pricing.allowItem ? sub * clampPct(r.discount_percent) / 100 : 0)))}</b>; } },
            ]} below={(r) => <CatatanBaris r={r} />}
              actions={(r) => <Button kecil testId={`remove-item-${r.i}`} onClick={() => onRemoveItem(r.i)}>Hapus</Button>} />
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
              <Isian label="PPN"><KNSelect data-testid="po-tax-mode-select" value={pajakForm} onValueChange={(v) => pilihPpn({ tax_mode: v })} className="field"
                options={[{ value: pajak.tax_mode || formData.tax_mode === "ppn" ? "ppn" : "", label: taxCfg.is_pkp ? `PPN ${formatDecimal(taxCfg.ppn_rate)}%, mengikuti pengaturan` : "Tanpa PPN (bukan PKP)" }, TANPA_PPN]} />
                {taxCfg.is_pkp && pajak.note && (!formData.tax_mode || formData.tax_mode === pajak.tax_mode) && <span data-testid="po-tax-note" className="mt-1 block text-fs-12 text-kn-text-2">{pajak.note}</span>}</Isian>
              {!pricing.noTax && <Isian label="Harga dari pemasok"><KNSelect data-testid="po-price-incl" className="field" value={formData.price_includes_ppn === true ? "yes" : formData.price_includes_ppn === false ? "no" : ""}
                onValueChange={(v) => pilihPpn({ price_includes_ppn: v === "yes", ppnDipilih: true })}
                options={[...(typeof formData.price_includes_ppn === "boolean" ? [] : [{ value: "", label: "Ikut pengaturan" }]), { value: "no", label: "Belum termasuk PPN" }, { value: "yes", label: "Sudah termasuk PPN" }]} /></Isian>}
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
          {supplierIsGroupEntity ? "Pakai menu Antar PT" : tombol}
        </Button>
      </div>
      </div>
    </div>
  );
}
