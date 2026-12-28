import { useEffect, useMemo, useRef, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { Plus, Trash2, FileStack } from "lucide-react";
import FormModal from "../../components/FormModal";
import { formatCurrency, formatDecimal, isMasked } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import useIntentKey from "../../hooks/useIntentKey";
import useUomConversions from "../../hooks/useUomConversions";
import ProductSelect from "../../components/ProductSelect";
import { useBarangDikenal } from "../../hooks/useKatalog";
import { GroupEntityNotice, isGroupEntityPartner, supplierOptionLabel }
  from "../../components/GroupEntityBadge";
import { adaHarga, cariHarga, cariPajak, dariTeksPpn, hargaBersih, PAJAK_KOSONG, PILIHAN_PPN, TANPA_PPN, teksPpn } from "../admin/po/hargaBeli";
import { tunjukIsian } from "../../hooks/useFocusDoc";
import { Angka, Bagian, DaftarNilai, Isian, Samping } from "./daftarBagian";

/** Buat kontrak pembelian: jumlah dan harga per barang + batas nilai (0 = dihitung server dari jumlah × harga). */
export default function BlanketPOCreateModal({ open, selectedEntity, onClose, onCreated, onError }) {
  const [supplierId, setSupplierId] = useState("");
  const [supplierName, setSupplierName] = useState("");
  const [supplierContact, setSupplierContact] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [validFrom, setValidFrom] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [valueCap, setValueCap] = useState("");
  const [notes, setNotes] = useState("");
  // PB-01 — syarat komersial kontrak → turun ke tiap call-off.
  const [paymentTermCode, setPaymentTermCode] = useState("");
  const [taxMode, setTaxMode] = useState("");
  const [pajak, setPajak] = useState(PAJAK_KOSONG);   // PPN pemasoknya selama belum dipilih orang
  const gantiKe = useRef(0);
  const [priceIncl, setPriceIncl] = useState("");   // "" ikut config | "yes" | "no"; satu kontrak satu dasar PPN
  const [ppnDipilih, setPpnDipilih] = useState(false);   // dipilih orang, bukan ikut sumber harga barang pertamanya
  const [paymentTerms, setPaymentTerms] = useState([]);
  const [rows, setRows] = useState([{ product_id: "", contract_qty: "", contract_price: "", unit: "" }]);
  const [products, ingatBarang] = useBarangDikenal(rows.map((r) => r.product_id));   // G5-D — barang dicari di server
  const [suppliers, setSuppliers] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [busy, setBusy] = useState(false);
  const niat = useIntentKey("kontrak-beli");
  const [memuat, setMemuat] = useState(true);   // pilihan dikunci selama daftarnya dimuat
  // Fase 3 · P5 (L-03) — galat validasi/simpan tampil DI pop-up (dulu ke bilah halaman di belakang lapisan).
  const [err, setErr] = useState("");

  useEffect(() => {
    if (!open) { reset(); return; }
    setMemuat(true);
    (async () => {
      try {
        const [s, w, t] = await Promise.all([
          axios.get(`${API}/suppliers`),
          axios.get(`${API}/warehouses`),
          axios.get(`${API}/payment-terms`).catch(() => ({ data: [] })),
        ]);
        setSuppliers(Array.isArray(s.data) ? s.data : []);
        setWarehouses(Array.isArray(w.data) ? w.data : []);
        setPaymentTerms(Array.isArray(t.data) ? t.data.filter((x) => x.active !== false) : []);
      } catch (e) { setErr("Daftar pemasok, gudang, dan barang tidak bisa dimuat."); onError?.("Daftar pemasok, gudang, dan barang tidak bisa dimuat."); }
      finally { setMemuat(false); }
    })();
  }, [open]); // eslint-disable-line

  function reset() {
    setSupplierId(""); setSupplierName(""); setSupplierContact(""); setWarehouseId("");
    setValidFrom(""); setValidUntil(""); setValueCap(""); setNotes("");
    setPaymentTermCode(""); setTaxMode(""); setPajak(PAJAK_KOSONG); setPriceIncl(""); setPpnDipilih(false);
    setRows([{ product_id: "", contract_qty: "", contract_price: "", unit: "" }]);
  }

  const activeSuppliers = useMemo(() => suppliers.filter((s) => s.status !== "inactive"), [suppliers]);
  const supplierOptions = useMemo(() => [
    { value: "", label: "Belum terdaftar, ketik namanya" },
    // FASE E-7 (E7.2) — badan usaha grup ditandai sejak di daftar pilihan.
    ...activeSuppliers.map((s) => ({
      value: s.id, label: supplierOptionLabel(s, `${s.code || ""} ${s.name}`.trim()),
    })),
  ], [activeSuppliers]);
  const selectedSupplier = useMemo(
    () => suppliers.find((s) => s.id === supplierId) || null, [suppliers, supplierId]);
  const supplierIsGroupEntity = isGroupEntityPartner(selectedSupplier);
  const warehouseOptions = useMemo(
    () => warehouses.map((w) => ({ value: w.id, label: `${w.name}${w.code ? ` (${w.code})` : ""}` })), [warehouses]);

  // Satuan dari MASTER (katalog UOM server) — bukan ketikan bebas, supaya konversi
  // & drawdown kontrak selalu punya faktor yang dikenal mesin satuan.
  const { unitOptions: uomUnitOptions } = useUomConversions();
  const uomCatalogUnits = uomUnitOptions();
  function unitOptionsFor(r) {
    const prod = products.find((p) => p.id === r.product_id);
    const baseUnit = prod?.base_unit || "meter";
    const opts = [{ value: baseUnit, label: `${baseUnit} (satuan dasar)` }];
    (uomCatalogUnits || []).forEach((u) => { if (u.value !== baseUnit) opts.push(u); });
    if (r.unit && !opts.some((o) => o.value === r.unit)) opts.push({ value: r.unit, label: r.unit });
    return opts;
  }

  function handleSupplier(v) {
    setSupplierId(v);
    // Harga dan dasar PPN pemasok lama dilepas; yang diketik orang tetap.
    const ppn = ppnDipilih || rows.some((r) => r.diketik) ? priceIncl : "";
    setPriceIncl(ppn); setTaxMode(""); setPajak(PAJAK_KOSONG);
    gantiKe.current += 1; const ke = gantiKe.current;   // jawaban untuk pemasok yang sudah diganti lagi tidak dipakai
    cariPajak({ pemasok: v, pt: selectedEntity }).then((p) => { if (ke === gantiKe.current) setPajak(p); });
    setRows((rs) => rs.map((r) => (r.diketik ? { ...r, asal: null } : { ...r, contract_price: "", asal: null })));
    if (v) {
      const s = suppliers.find((x) => x.id === v);
      setSupplierName(s?.name || "");
      setSupplierContact([s?.pic_name, s?.phone].filter(Boolean).join(" · "));
      isiSemua(rows, v, ppn);
    }
  }
  function pilihPpn(v) { setPriceIncl(v); setPpnDipilih(Boolean(v)); isiSemua(rows, supplierId, v); }
  /** Satu per satu: barang pertama yang punya harga menentukan dasar PPN-nya bila belum dipilih, yang berikutnya dihitung ke sana. */
  async function isiSemua(baris, pemasok, ppn) {
    for (const [i, r] of baris.entries()) if (r.product_id && !r.diketik && pemasok) ppn = await isiHarga(i, r, pemasok, ppn);
  }

  function setRow(i, patch, prod = null) {
    setRows((rs) => rs.map((r, idx) => {
      if (idx !== i) return r;
      const next = { ...r, ...patch };
      if (prod) next.unit = prod.base_unit || "meter";
      return next;
    }));
    // PP-07 — harganya dari kesepakatan atau harga pemasok itu, per satuan kontraknya; dulu terisi harga jual tanpa keterangan.
    const kini = { ...rows[i], ...patch, ...(prod ? { unit: prod.base_unit || "meter" } : {}) };
    if ((prod || patch.unit !== undefined) && kini.product_id && supplierId && !kini.diketik) isiHarga(i, kini);
  }
  /** Harga kontrak = harga pemasoknya sesudah diskon (kontrak tidak punya kolom diskon), beserta dasar PPN-nya. → dasar PPN yang dipakai. */
  async function isiHarga(i, baris, pemasok = supplierId, ppn = priceIncl) {
    try {
      const h = await cariHarga({ pemasok, barang: baris.product_id, jumlah: baris.contract_qty, satuan: baris.unit, pt: selectedEntity, termasukPpn: dariTeksPpn(ppn) });
      setRows((rs) => rs.map((r, k) => (k === i && r.product_id === baris.product_id && r.unit === baris.unit && !r.diketik ? { ...r, contract_price: hargaBersih(h), asal: h } : r)));
      if (ppn || !adaHarga(h.price)) return ppn;
      setPriceIncl(teksPpn(h.price_includes_ppn));
      return teksPpn(h.price_includes_ppn);
    } catch { return ppn; }
  }
  function addRow() { setRows((rs) => [...rs, { product_id: "", contract_qty: "", contract_price: "", unit: "" }]); }
  function delRow(i) { setRows((rs) => (rs.length === 1 ? rs : rs.filter((_, idx) => idx !== i))); }

  const computedTotal = useMemo(
    () => rows.reduce((sum, r) => sum + (Number(r.contract_qty) || 0) * (Number(r.contract_price) || 0), 0), [rows]);
  const effectiveCap = Number(valueCap) > 0 ? Number(valueCap) : computedTotal;

  async function submit() {
    const kurang = (pesan, testId) => { setErr(pesan); setTimeout(() => tunjukIsian(testId), 0); };
    if (!warehouseId) { kurang("Pilih gudang penerima.", "blanket-warehouse-select"); return; }
    if (!supplierId && !supplierName.trim()) { kurang("Pilih pemasok atau isi namanya.", "blanket-supplier-select"); return; }
    const isi = rows.map((r, i) => ({ ...r, i })).filter((r) => r.product_id);
    if (isi.length === 0) { kurang("Isi minimal satu barang beserta jumlahnya.", "blanket-item-product-0"); return; }
    const tanpaJumlah = isi.find((r) => !(Number(r.contract_qty) > 0));
    if (tanpaJumlah) { kurang("Isi jumlah kontrak tiap barangnya, atau hapus barisnya.", `blanket-item-qty-${tanpaJumlah.i}`); return; }
    const tanpaHarga = isi.find((r) => !adaHarga(r.contract_price));
    if (tanpaHarga) { kurang(tanpaHarga.asal?.note || "Isi harga sepakat tiap barangnya.", `blanket-item-price-${tanpaHarga.i}`); return; }
    const items = isi.map((r) => ({ product_id: r.product_id, contract_qty: Number(r.contract_qty), contract_price: isMasked(r.contract_price) ? 0 : Number(r.contract_price) || 0, unit: r.unit || "" }));
    if (validFrom && validUntil && validUntil < validFrom) {
      setErr("Tanggal berakhir tidak boleh sebelum tanggal mulai."); return;
    }
    setBusy(true); setErr("");
    try {
      const body = {
        supplier_id: supplierId, supplier_name: supplierName, supplier_contact: supplierContact,
        warehouse_id: warehouseId, items,
        contract_value_cap: Number(valueCap) || 0,
        valid_from: validFrom, valid_until: validUntil, notes,
        payment_term_code: paymentTermCode, tax_mode: taxMode,
        price_includes_ppn: priceIncl === "" ? null : priceIncl === "yes",
        entity_id: (selectedEntity && selectedEntity !== "all") ? selectedEntity : "",
      };
      const r = await niat.send(body, (kunci) => axios.post(`${API}/purchase-orders/blanket`, body, { headers: { "Idempotency-Key": kunci } }));
      onCreated?.(r.data);
    } catch (e) {
      setErr(e.response?.data?.detail || "Gagal membuat kontrak.");
    } finally { setBusy(false); }
  }

  if (!open) return null;

  const IKUT_PT = "Ikut pengaturan badan usaha";
  const teksTermin = (t) => [t.code, t.name, t.net_days && `${t.net_days} hari`, t.dp_percent && `uang muka ${formatDecimal(t.dp_percent)}%`].filter(Boolean).join(", ");
  const kolom = [
    { key: "produk", header: "Barang", mobile: "title", lebar: 300, render: (r, i) => <ProductSelect compact value={r.product_id} label="Pilih barang"
      triggerTestId={`blanket-item-product-${i}`} onSelect={(p) => { ingatBarang(p); setRow(i, { product_id: p.id }, p); }} /> },
    { key: "qty", header: "Jumlah kontrak", align: "right", render: (r, i) => <Angka testId={`blanket-item-qty-${i}`} label={`Jumlah kontrak baris ${i + 1}`} placeholder="0"
      value={r.contract_qty} onChange={(v) => setRow(i, { contract_qty: v })} /> },
    { key: "satuan", header: "Satuan", render: (r, i) => <KNSelect value={r.unit} onValueChange={(v) => setRow(i, { unit: v })} options={unitOptionsFor(r)} className="field"
      placeholder="Satuan" disabled={!r.product_id} data-testid={`blanket-item-unit-${i}`} /> },
    { key: "harga", header: "Harga per satuan", align: "right", render: (r, i) => <><MoneyInput value={r.contract_price} onChange={(v) => setRow(i, { contract_price: v, diketik: true })}
      className="field !w-32 text-right" placeholder="Belum ada" testId={`blanket-item-price-${i}`} />
      {!r.diketik && r.asal && <Samping testId={`blanket-item-price-source-${i}`} perlu={!adaHarga(r.asal.price)}>{adaHarga(r.asal.price)
        ? `${r.asal.source_label}${Number(r.asal.discount_percent) > 0 ? `, sesudah diskon ${formatDecimal(r.asal.discount_percent)}%` : ""}` : r.asal.note}</Samping>}</> },
  ];

  return (
    <FormModal open={open} onClose={onClose} title="Buat kontrak pembelian" icon={FileStack} size="lg"
      subtitle="Harga dan jumlah disepakati di depan, barangnya ditarik bertahap" testId="blanket-create-modal" onSubmit={submit} submitTestId="blanket-submit"
      cancelTestId="blanket-create-close" submitLabel={supplierIsGroupEntity ? "Pakai menu Antar PT" : busy ? "Menyimpan…" : "Buat kontrak"}
      submitDisabled={supplierIsGroupEntity} busy={busy} error={err}>
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Pemasok terdaftar"><KNSelect value={supplierId} onValueChange={handleSupplier} options={supplierOptions} className="field w-full"
            disabled={memuat} placeholder={memuat ? "Memuat…" : "Pilih, atau ketik namanya di samping"} data-testid="blanket-supplier-select" /></Isian>
          <Isian label={`Nama pemasok${supplierId ? "" : " *"}`}><input data-testid="blanket-supplier-name" value={supplierName} disabled={!!supplierId}
            onChange={(e) => setSupplierName(e.target.value)} className="field w-full" placeholder="Contoh: PT Sinar Tekstil" /></Isian>
          {/* FASE E-7 (E7.2) — kesepakatan harga dengan badan usaha grup = kontrak internal, bukan kontrak pembelian: penarikannya
              akan menjadi PO biasa dan margin antar-PT tidak pernah dihapus di laporan gabungan. */}
          {supplierIsGroupEntity && <div className="sm:col-span-2"><GroupEntityNotice partner={selectedSupplier} docLabel="Kontrak Pembelian" /></div>}
          <Isian label="Kontak pemasok"><input data-testid="blanket-supplier-contact" value={supplierContact} onChange={(e) => setSupplierContact(e.target.value)}
            className="field w-full" placeholder="Nama dan nomor telepon" /></Isian>
          <Isian label="Gudang penerima *"><KNSelect value={warehouseId} onValueChange={setWarehouseId} options={warehouseOptions} className="field w-full"
            disabled={memuat} placeholder={memuat ? "Memuat…" : "Pilih gudang"} data-testid="blanket-warehouse-select" /></Isian>
          <Isian label="Berlaku mulai"><KNDatePicker data-testid="blanket-valid-from" value={validFrom} onChange={setValidFrom} /></Isian>
          <Isian label="Berlaku sampai"><KNDatePicker data-testid="blanket-valid-until" value={validUntil} onChange={setValidUntil} /></Isian>
        </div>
        <Bagian judul="Barang kontrak" kanan={<Button kecil icon={Plus} testId="blanket-add-item" onClick={addRow}>Tambah barang</Button>}>
          <ResponsiveTable testId="blanket-form-items" rows={rows} rowKey={(_, i) => `r${i}`} columns={kolom} rowTestId={(_, i) => `blanket-item-row-${i}`} actionsHeader=""
            actions={(r) => rows.length > 1 && <IconButton kecil icon={Trash2} label="Hapus barang ini" onClick={() => delRow(rows.indexOf(r))} />} />
        </Bagian>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Batas nilai kontrak (0 = jumlah × harga)"><MoneyInput testId="blanket-value-cap" value={valueCap} onChange={(v) => setValueCap(v)} className="field w-full" placeholder="0" /></Isian>
          <DaftarNilai kolom={1} testId="blanket-summary" isi={[["Jumlah × harga", formatCurrency(computedTotal)], ["Batas nilai yang dipakai", formatCurrency(effectiveCap), "blanket-effective-cap"]]} />
        </div>
        <Bagian judul="Termin dan PPN (ikut ke setiap penarikan)" testId="blanket-terms-block">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Isian label="Termin pembayaran"><KNSelect value={paymentTermCode} onValueChange={setPaymentTermCode} className="field w-full" data-testid="blanket-payment-term"
              options={[{ value: "", label: `Ikut termin pemasok${selectedSupplier?.payment_term_code ? ` (${selectedSupplier.payment_term_code})` : ""}` },
                ...paymentTerms.map((t) => ({ value: t.code, label: teksTermin(t) }))]} /></Isian>
            <Isian label="PPN"><KNSelect value={taxMode || pajak.tax_mode} onValueChange={setTaxMode} className="field w-full" data-testid="blanket-tax-mode"
              options={[...(pajak.tax_mode ? [] : [{ value: "", label: IKUT_PT }]), { value: "ppn", label: "Kena PPN" }, TANPA_PPN]} />
              {pajak.note && (!taxMode || taxMode === pajak.tax_mode) && <span data-testid="blanket-tax-note" className="mt-1 block text-fs-12 text-kn-text-2">{pajak.note}</span>}</Isian>
            {(taxMode || pajak.tax_mode) !== "non_ppn" && <Isian label="Harga"><KNSelect value={priceIncl} onValueChange={pilihPpn} className="field w-full" data-testid="blanket-price-incl"
              options={[...(priceIncl ? [] : [{ value: "", label: IKUT_PT }]), ...PILIHAN_PPN]} /></Isian>}
          </div>
        </Bagian>
        <Isian label="Catatan"><textarea data-testid="blanket-notes" value={notes} onChange={(e) => setNotes(e.target.value)} className="field w-full" rows="2" /></Isian>
      </div>
    </FormModal>
  );
}
