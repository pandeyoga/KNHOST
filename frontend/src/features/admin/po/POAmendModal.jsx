import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useMemo, useRef, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { Angka, Bagian, DaftarNilai, Isian } from "../../purchasing/daftarBagian";
import { formatCurrency, formatQty, isMasked } from "../../../utils/formatters";
import { angkaKirim } from "../../../utils/isianTertutup";
import { computeOrderPreview } from "../../../utils/pricing";
import { tunjukIsian } from "../../../hooks/useFocusDoc";
import { adaHarga, cariHarga, cariPajak, cariTanpaPpn, dariTeksPpn, kalimatDiskonLepas, kalimatHarga, ketikHarga, lepasHarga, pasangHarga, PILIHAN_PPN, TANPA_PPN } from "./hargaBeli";
import { gabungRevisi, isianRevisi, pakaiTerbaru } from "./gabungRevisi";
import SiteSelect from "../../../components/SiteSelect";
import KNSelect from "../../../components/KNSelect";
import { milikPesananKhusus, SEBAB } from "../../../components/PerkiraanSelesai";   // G6-A
import { supplierCodesLabel } from "../../../utils/productSearch";   // MD-08
import ProductSelect from "../../../components/ProductSelect";
import { useBarangDikenal } from "../../../hooks/useKatalog";
import { unitOptions } from "../../../utils/uom";
import axios, { API } from "../../../services/apiClient";                  // FASE U — satuan dari master
import useUomConversions from "../../../hooks/useUomConversions";  // FASE U — memuat katalog
import useAcuan from "../../../hooks/useAcuan";
import { useSaatBuka } from "../../../hooks/useSaatBuka";
import { parseDecimal } from "../../../utils/decimalInput";

/**
 * POAmendModal — Phase 7.2: form revisi / amandemen Purchase Order.
 *
 * Aturan owner (di-enforce backend, di-mirror di UI untuk UX):
 *  - 1.c: boleh ubah item/supplier/gudang/tanggal/catatan.
 *  - 2.a: SELALU re-approval dari awal (ditampilkan sebagai peringatan).
 *  - 3.b: saat partial receiving — qty tak boleh < diterima; item ber-penerimaan
 *         tak bisa dihapus; gudang tak bisa diganti bila sudah ada penerimaan.
 *  - 5.a: alasan WAJIB.
 *
 * Props: po, warehouses, suppliers, onSubmit(payload), onClose, submitting
 * P1-C (D1) — `usang` = penolakan server karena PO sudah direvisi orang lain sejak formulir dibuka; pemanggilnya lalu memberi `po`
 * terbaru, dan formulir menggabungnya tanpa menghilangkan ketikan (`gabungRevisi`).
 */
function unitOptionsFor(product, currentUnit) {
  // FASE U — satuan dari MASTER (`utils/uom.unitOptions` sudah menggabungkan master
  // satuan dengan satuan produk). `currentUnit` selalu ikut walau masternya kini
  // nonaktif: dropdown yang tidak memuat nilainya sendiri terlihat kosong dan
  // menggoda pengguna menyimpan ulang dengan satuan yang salah.
  const opts = unitOptions(product);
  if (currentUnit && !opts.some((o) => o.value === String(currentUnit).toLowerCase())) {
    opts.push({ value: currentUnit, label: currentUnit });
  }
  return opts;
}

/** Harga baris ini diambil dari catatan pemasoknya, bukan diketik orang (sama dengan `po_amendment_service.diketik_orang`). */
const milikPemasok = (it) => !it.diketik && Boolean(it.price_source) && !["manual", "manual_override"].includes(it.price_source);

const fq = (n) => Number(n || 0).toLocaleString("id-ID", { maximumFractionDigits: 2 });

export default function POAmendModal({
  po, warehouses = [], suppliers = [],
  onSubmit, onClose, submitting = false, error = "", alasan = null, usang = null,
}) {
  const hasReceipt = (po.items || []).some((it) => Number(it.received_qty || 0) > 0);
  const terkunci = po.pemasok_terkunci || "";   // PP-07 — sejak penerimaannya dibuka barangnya milik pemasok ini; kalimatnya dari server
  const activeSuppliers = suppliers.filter((s) => s.status !== "inactive");
  // FASE U — memuat katalog satuan supaya `unitOptionsFor` bisa menawarkan satuan
  // yang ditambah pemilik di master (mis. PANEL) saat baris PO diamandemen.
  useUomConversions();

  const [reason, setReason] = useState("");
  const [awal] = useState(() => isianRevisi(po));
  const [supplierId, setSupplierId] = useState(awal.supplierId);
  const [supplierName, setSupplierName] = useState(awal.supplierName);
  const [supplierContact, setSupplierContact] = useState(awal.supplierContact);
  const [siteId, setSiteId] = useState(awal.siteId);
  const [eta, setEta] = useState(awal.eta);
  const [sebab, setSebab] = useState("");
  const etaLama = String(po.perkiraan_selesai || po.expected_delivery_date || "").slice(0, 10);
  // Sales pesanan khusus membaca sebab umum ini; alasan revisi di atas (bisa memuat harga atau nama pemasok) tidak sampai ke sales.
  const perluSebab = milikPesananKhusus(po) && Boolean(eta && etaLama && eta > etaLama);
  const [notes, setNotes] = useState(awal.notes);
  const [orderDisc, setOrderDisc] = useState(awal.orderDisc);
  const [taxMode, setTaxMode] = useState(awal.taxMode);
  const [pajakNote, setPajakNote] = useState("");   // sebab PPN pemasok penggantinya
  const [items, setItems] = useState(awal.items);
  const [tanpaPpn, setTanpaPpn] = useState(null);   // PP-07 — harga PO ini sesudah PPN-nya dilepas, dihitung server
  const jadiTanpaPpn = taxMode === "non_ppn" && awal.taxMode !== "non_ppn" && awal.hargaPpn !== "no";
  useEffect(() => {
    if (!jadiTanpaPpn) return undefined;
    let hidup = true;
    cariTanpaPpn(po.id).then((x) => { if (hidup) setTanpaPpn(x); });
    return () => { hidup = false; };
  }, [jadiTanpaPpn, po.id, po.version]);
  /** Harga baris ini masih harga PO-nya dan PPN-nya dilepas: angka sebelum dan sesudahnya. Yang diketik atau dicari ulang tidak. */
  const dilepas = (it) => { const h = jadiTanpaPpn && !it.diketik && !it.asal && !it.hargaIkut ? tanpaPpn?.[it.product_id] : null; return h && h.after !== h.before && Number(it.price) === Number(h.before) ? h : null; };
  const hargaPakai = (it) => dilepas(it)?.after ?? it.price;
  const [termin, setTermin] = useState(awal.termin);
  const [hargaPpn, setHargaPpn] = useState(awal.hargaPpn);
  const acuan = useAcuan({ terms: ["/payment-terms", "Daftar termin bayar", (d) => (Array.isArray(d) ? d.filter((t) => t.active !== false) : [])] });
  const { terms } = acuan.isi;
  const BARU = { product_id: "", quantity: 0, unit: "", price: "", discount_percent: 0 };
  const [diminta, setDiminta] = useState({});   // permintaan yang belum dibeli, per barang yang ditambah atau dinaikkan
  const [newItem, setNewItem] = useState(BARU);
  const [localErr, setLocalErr] = useState("");
  const [bentrok, setBentrok] = useState(null);
  const dasar = useRef(po);
  const isian = { supplierId, supplierName, supplierContact, siteId, eta, notes, orderDisc, taxMode, termin, hargaPpn, items };
  const terapkan = (x) => {
    setSupplierId(x.supplierId); setSupplierName(x.supplierName); setSupplierContact(x.supplierContact); setSiteId(x.siteId); setEta(x.eta);
    setNotes(x.notes); setOrderDisc(x.orderDisc); setTaxMode(x.taxMode); setTermin(x.termin); setHargaPpn(x.hargaPpn); setItems(x.items);
  };
  // Sekali per versi PO: saat dibuka belum ada yang digabung, dan daftar yang segar sendiri tidak mengusik ketikan.
  useSaatBuka(`${po.id}|${po.version || 1}`, () => {
    if (dasar.current === po) return;
    const g = gabungRevisi(dasar.current, po, isian);
    dasar.current = po;
    terapkan(g.isian);
    setBentrok({ message: usang?.message || "PO ini baru saja berubah.", digabung: true, daftar: g.bentrok, isian: g.bentrok.map(({ field, label }) => ({ field, label })),
      terkini: Object.fromEntries(g.bentrok.map((b) => [b.field, b.nilai])) });
  });
  const pilihan = { bentrok, tetapSaya: () => setBentrok(null),
    pakaiTerbaru: () => { terapkan(pakaiTerbaru(po, isian, bentrok.daftar)); setBentrok(null); } };
  // G5-D — barang dicari di server; yang disimpan hanya barang pada baris PO ini.
  const [products, ingatBarang] = useBarangDikenal([newItem.product_id, ...items.map((it) => it.product_id)]);
  const barangBaru = products.find((p) => p.id === newItem.product_id);

  const clampPct = (v) => Math.min(Math.max(Number(v) || 0, 0), 100);

  // KN-D19 / KN-D21 — estimasi memakai cermin server yang sama dengan PO buat & keranjang:
  // sakelar `purchasing.allow_*_discount` dihormati; tax_mode non_ppn = tax_override server.
  const [effCfg, setEffCfg] = useState({ purchasing: {}, tax: {} });
  useEffect(() => {
    let alive = true;
    axios.get(`${API}/settings/effective`)
      .then((r) => { if (alive) setEffCfg({ purchasing: r.data?.purchasing || {}, tax: r.data?.tax || {} }); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);
  const est = useMemo(() => {
    // PP-12 — sakelar diskon di Pengaturan Pembelian mengatur diskon BARU: yang sudah disepakati di PO ini tetap dihitung, barang tambahan tanpa diskon.
    const { allow_item_discount: barang, allow_order_discount: pesanan } = effCfg.purchasing || {};
    const boleh = { allowItem: barang !== false, allowOrder: pesanan !== false };
    const tanpaDiskon = (it) => !boleh.allowItem && !(po.items || []).some((x) => x.product_id === it.product_id);
    const p = computeOrderPreview(
      items.map((it) => ({ price: Number(hargaPakai(it)) || 0, quantity: Number(it.quantity) || 0, discount_percent: tanpaDiskon(it) ? 0 : clampPct(it.discount_percent) })),
      orderDisc, { ...effCfg, purchasing: { ...effCfg.purchasing, allow_item_discount: true, allow_order_discount: true }, ...(hargaPpn ? { tax: { ...effCfg.tax, ppn_mode: hargaPpn === "yes" ? "included" : "excluded" } } : {}) }, { cfgSection: "purchasing", taxOverride: taxMode === "non_ppn" ? "non_ppn" : undefined });
    if (items.some((it) => isMasked(it.price))) return { gross: NaN, disc: 0, net: NaN, ppn: 0, grand: NaN, ...boleh };
    return { gross: p.gross, disc: p.discountTotal, net: p.net, ppn: p.ppn, grand: p.grand, ...boleh };
  }, [items, orderDisc, effCfg, taxMode, hargaPpn, tanpaPpn]); // eslint-disable-line

  const kurang = (pesan, testId) => { setLocalErr(pesan); setTimeout(() => tunjukIsian(testId), 0); };
  function updateItem(idx, patch) {
    const it = items[idx];
    if (patch.quantity > asal(it) && diminta[it.product_id] === undefined) {   // dinaikkan: disebut bila barangnya juga diminta di permintaan lain
      setDiminta((d) => ({ ...d, [it.product_id]: [] }));
      harga(it).then((h) => setDiminta((d) => ({ ...d, [it.product_id]: h.open_requests || [] }))).catch(() => {});
    }
    setItems((arr) => arr.map((x, i) => (i === idx ? { ...x, ...patch } : x)));
  }
  const dasarHarga = (pajak = taxMode, ppn = hargaPpn) => (pajak === "non_ppn" ? "no" : ppn);   // PO tanpa PPN: harganya tidak memuat PPN
  /** Harga dari pencari yang sama dengan server, di dasar PPN PO ini. */
  const harga = (it, pemasok = supplierId, ppn = dasarHarga()) => cariHarga({ pemasok, barang: it.product_id, jumlah: it.quantity, satuan: it.unit, pt: po.entity_id, termasukPpn: dariTeksPpn(ppn) });
  /** Isi ulang harga dan diskon baris yang harganya milik pemasok; yang diketik orang dan yang barangnya sudah diterima tetap. */
  async function isiUlang(baris, pemasok, ppn) {
    const per = Object.fromEntries(await Promise.all(baris.map((it) => harga(it, pemasok, ppn).then((h) => [it.product_id, h]).catch(() => [it.product_id, null]))));
    setItems((arr) => arr.map((it) => (per[it.product_id] && !it.diketik ? pasangHarga(it, per[it.product_id]) : it)));
  }
  function removeItem(idx) {
    const it = items[idx];
    if (Number(it.received_qty || 0) > 0) {
      setLocalErr(`${it.sku} sudah diterima ${fq(it.received_qty)}, jadi tidak bisa dihapus.`); return;
    }
    setItems((arr) => arr.filter((_, i) => i !== idx));
    setLocalErr("");
  }
  function addItem() {
    if (!newItem.product_id) { kurang("Pilih barangnya dulu.", "po-amend-new-product"); return; }
    if (!(Number(newItem.quantity) > 0)) { kurang("Isi jumlah barangnya.", "po-amend-new-qty"); return; }
    const ada = items.findIndex((it) => it.product_id === newItem.product_id);
    if (ada >= 0) { kurang("Barang ini sudah ada di daftar. Ubah jumlahnya di sana.", `po-amend-item-qty-${ada}`); return; }
    if (!adaHarga(newItem.price)) { kurang(newItem.asal?.note || "Harga dari pemasok ini belum ada. Isi harganya dulu.", "po-amend-new-price"); return; }
    const p = products.find((x) => x.id === newItem.product_id);
    setItems((arr) => [...arr, {
      product_id: newItem.product_id, sku: p?.sku || "", product_name: p?.name || "",
      quantity: Number(newItem.quantity), unit: newItem.unit || p?.base_unit || "meter",
      price: isMasked(newItem.price) ? newItem.price : Number(newItem.price), diketik: newItem.diketik, diskonDiketik: newItem.diskonDiketik, diskonLepas: newItem.diskonLepas, asal: newItem.asal,
      discount_percent: isMasked(newItem.discount_percent) ? newItem.discount_percent : clampPct(newItem.discount_percent), received_qty: 0,
    }]);
    setDiminta((d) => ({ ...d, [newItem.product_id]: newItem.asal?.open_requests || [] }));
    setNewItem(BARU);
    setLocalErr("");
  }

  const gantiKe = useRef(0);   // jawaban untuk pemasok yang sudah diganti lagi tidak dipakai
  async function handleSupplierSelect(v) {
    gantiKe.current += 1; const ke = gantiKe.current;
    const pajakBaru = v === supplierId ? null : v === (po.supplier_id || "") ? { tax_mode: awal.taxMode, note: "" } : hasReceipt ? null : cariPajak({ pemasok: v, pt: po.entity_id });
    if (v) {
      const s = suppliers.find((x) => x.id === v);
      setSupplierId(v); setSupplierName(s?.name || "");
      setSupplierContact(s ? [s.pic_name, s.phone].filter(Boolean).join(" · ") : supplierContact);
    } else { setSupplierId(""); }
    if (v !== (po.supplier_id || "")) { setTermin(""); }   // termin pemasok baru, kecuali dipilih lagi
    if (v === supplierId) return;
    // PP-07 — harga, diskon, dan PPN milik pemasok lama tidak menempel: baris yang harganya dari catatan pemasok dicari ulang, ketikan orang tetap.
    // Kembali ke pemasok semula = isi PO-nya semula.
    const semula = v && v === po.supplier_id ? Object.fromEntries(awal.items.map((it) => [it.product_id, it])) : {};
    const ganti = items.filter((it) => !Number(it.received_qty) && (milikPemasok(it) || it.asal) && !it.diketik);
    setItems((arr) => arr.map((it) => (!ganti.some((g) => g.product_id === it.product_id) ? it
      : semula[it.product_id] ? { ...it, price: semula[it.product_id].price, ...(it.diskonDiketik ? {} : { discount_percent: semula[it.product_id].discount_percent }), asal: null, hargaIkut: it.unit !== semula[it.product_id].unit }
        : { ...lepasHarga(it), hargaIkut: false })));
    const cari = ganti.filter((it) => !semula[it.product_id]);
    const barangBaruIni = newItem.product_id ? lepasHarga(newItem) : null;
    if (barangBaruIni) setNewItem(barangBaruIni);
    const p = await pajakBaru;   // pilihan "Tanpa PPN" juga milik pemasoknya
    if (ke !== gantiKe.current) return;
    if (p) { setTaxMode(p.tax_mode); setPajakNote(p.note); }
    const dasar = dasarHarga(p ? p.tax_mode : taxMode);
    if (v && cari.length) isiUlang(cari, v, dasar);
    if (barangBaruIni) isiHarga(barangBaruIni, false, v, dasar);
  }
  /** Pilihan PPN diganti: harga yang ditemukan sendiri dihitung ke dasar itu; ketikan orang tetap angkanya. Menjadi tanpa PPN: harga
   *  di PO yang tadinya termasuk PPN dilepas PPN-nya (`dilepas`). */
  function pilihPpn(v, pajak = taxMode) {
    if (pajak === taxMode) setHargaPpn(v); else { setTaxMode(pajak); setPajakNote(""); }
    v = dasarHarga(pajak, v);
    const cari = items.filter((it) => it.asal && !it.diketik);
    if (cari.length) isiUlang(cari, supplierId, v);
    if (newItem.product_id && !newItem.diketik) isiHarga(newItem, false, supplierId, v);
  }
  /** PP-07 — harga barang tambahan dari kontrak atau harga pemasoknya, per satuan yang dipilih; bukan harga jual. */
  async function isiHarga(item, timpa, pemasok = supplierId, ppn = dasarHarga()) {
    if (!item.product_id) return;
    try {
      const h = await harga(item, pemasok, ppn);
      setNewItem((cur) => (cur.product_id !== item.product_id || (cur.unit || "") !== (item.unit || "") ? cur : pasangHarga({ ...cur, ...(timpa ? { diketik: false } : {}) }, h)));
    } catch { /* harganya tetap bisa diketik */ }
  }
  function handleNewProductSelect(p) {
    ingatBarang(p);
    const item = { ...newItem, product_id: p?.id || "", unit: p?.base_unit || "", price: "", diketik: false, discount_percent: 0, diskonDiketik: false, asal: null };
    setNewItem(item); isiHarga(item, true);
  }

  function validateAndSubmit() {
    if (!reason.trim()) { kurang("Isi alasan revisinya dulu.", "po-amend-reason"); return; }
    if (perluSebab && !sebab) { kurang("Tanggalnya mundur. Pilih sebabnya supaya sales bisa menjelaskan ke pelanggan.", "po-amend-sebab"); return; }
    if (items.length === 0) { kurang("PO harus punya paling sedikit satu barang.", "po-amend-new-product"); return; }
    for (const [i, it] of items.entries()) {
      if (Number(it.quantity) < Number(it.received_qty || 0) - 0.001) {
        kurang(`Jumlah ${it.sku} (${fq(it.quantity)}) tidak boleh di bawah yang sudah diterima (${fq(it.received_qty)}).`, `po-amend-item-qty-${i}`); return;
      }
      if (!(Number(it.quantity) > 0)) { kurang(`Isi jumlah ${it.sku}, atau hapus barisnya.`, `po-amend-item-qty-${i}`); return; }
      if (!it.hargaIkut && !adaHarga(it.price)) { kurang(it.asal?.note || `Isi dulu harga ${it.sku}.`, `po-amend-item-price-${i}`); return; }
    }
    setLocalErr(""); setBentrok(null);
    onSubmit({
      reason: reason.trim(), expected_version: Number(po.version || 1),
      items: items.map((it) => ({
        product_id: it.product_id, quantity: Number(it.quantity), unit: it.unit,
        // Satuan diganti tanpa mengetik harga: server menghitung harga lamanya ke satuan baru.
        price: it.hargaIkut ? undefined : angkaKirim(it.price), ...(it.diketik ? { price_typed: true } : {}), discount_percent: isMasked(it.discount_percent) || (isMasked(it.price) && it.asal && !it.diskonDiketik) ? undefined : clampPct(it.discount_percent),
      })),
      supplier_id: supplierId || "",
      supplier_name: supplierId ? null : supplierName,
      supplier_contact: supplierContact,
      // P9 — ganti lokasi kirim (gudang penerimaan diturunkan server); kosong = tidak berubah.
      ship_to_site_id: siteId && siteId !== po.ship_to_site_id ? siteId : null,
      expected_delivery_date: eta,
      sebab_mundur: perluSebab ? sebab : "",
      notes,
      order_discount_percent: hasReceipt || (isMasked(po.order_discount_percent) && !orderDisc) ? undefined : clampPct(orderDisc),   // tidak tampil = tidak diubah
      tax_mode: taxMode,
      ...(termin !== (po.payment_term_code || "") ? { payment_term_code: termin } : {}),
      ...(taxMode !== "non_ppn" && hargaPpn !== awal.hargaPpn && hargaPpn ? { price_includes_ppn: hargaPpn === "yes" } : {}),
    });
  }

  // G1-H — PO yang masih menunggu persetujuan: pembandingnya jumlah yang terakhir berlaku, bukan perubahan yang belum disetujui.
  const menunggu = po.status === "waiting_approval";
  const berlaku = menunggu ? [...(po.amendments || [])].reverse().map((a) => a.snapshot_before).find((s) => s?.status_before && s.status_before !== "waiting_approval") : null;
  const asal = (it) => Number(berlaku?.items?.find((x) => x.sku === it.sku)?.quantity
    ?? (po.items || []).find((x) => x.product_id === it.product_id)?.quantity ?? it.quantity);
  const terima = (it) => Number(it.received_qty || 0);
  const alasanKunci = "Barangnya sudah diterima, jadi baris ini terkunci";
  const baris = items.map((it, i) => ({ ...it, i, kunci: terima(it) > 0, p: products.find((x) => x.id === it.product_id) }));
  const milik = [...(po.pr_ids || []), po.pr_id, po.source_pr_id];   // permintaan yang memang dipenuhi PO ini
  const sudahDiminta = [...(newItem.asal?.open_requests || []), ...items.flatMap((it) => diminta[it.product_id] || [])]
    .filter((t, k, semua) => !milik.includes(t.id) && semua.findIndex((x) => x.id === t.id && x.line_no === t.line_no) === k);
  const diskonMati = [!est.allowItem && "barang", !est.allowOrder && "pesanan"].filter(Boolean).join(" dan ");
  return (
    <FormModal open onClose={onClose} size="xl" testId="po-amend-modal" busy={submitting} error={localErr || error} usang={pilihan}
      title={`Revisi ${po.po_number}`} subtitle={`Menjadi revisi ke-${Number(po.version || 1)}`}
      footer={(
        <div className="kn-modal-actions">
          <Button testId="po-amend-cancel" disabled={submitting} onClick={onClose}>Batal</Button>
          <Button jenis="utama" testId="po-amend-submit" sibuk={submitting} disabled={!reason.trim()} onClick={validateAndSubmit}>Simpan revisi</Button>
        </div>
      )}>
      <div className="grid gap-5">
        <ErrorNotice message={acuan.galat} onRetry={acuan.muat} testId="po-amend-acuan-galat" />
        {/* Peringatan persetujuan ulang (2.a) */}
        <p className="notice-bar warning" data-testid="po-amend-reapproval-warning"><span>{menunggu
          ? `PO ini masih menunggu persetujuan dan tetap menunggu sesudah diubah${berlaku ? ", kecuali barang, jumlah, harga, dan pemasoknya dikembalikan seperti yang terakhir berlaku" : ""}.`
          : "Persetujuan dinilai ulang dari nilai barunya. Bila perlu disetujui, PO kembali menunggu persetujuan."}</span></p>
        {hasReceipt && (
          <p className="notice-bar info" data-testid="po-amend-receipt-note"><span>Sebagian barang sudah diterima. Lokasi kirim dan baris yang sudah diterima terkunci; jumlahnya hanya bisa diturunkan tepat sebanyak yang sudah datang.</span></p>
        )}
        <Isian label="Alasan revisi *"><textarea data-testid="po-amend-reason" value={reason} rows={2} onChange={(e) => setReason(e.target.value)} className="field" placeholder="Contoh: jumlah dan harga menurut konfirmasi pemasok" /></Isian>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Pemasok">
            <KNSelect data-testid="po-amend-supplier-select" value={supplierId || ""} onValueChange={handleSupplierSelect} disabled={Boolean(terkunci && po.supplier_id)} className="field" searchable
              options={[{ value: "", label: "Belum ada di daftar, isi namanya sendiri" }, ...activeSuppliers.map((s) => ({ value: s.id, label: `${s.code} · ${s.name}` }))]} />
            {terkunci && <span data-testid="po-amend-supplier-note" className="mt-1 block text-fs-12 text-kn-text-2">{terkunci}</span>}
          </Isian>
          {!supplierId && <Isian label="Nama pemasok"><input data-testid="po-amend-supplier-name" type="text" disabled={Boolean(terkunci)} value={supplierName} onChange={(e) => setSupplierName(e.target.value)} className="field" /></Isian>}
          <Isian label="Kontak pemasok"><input data-testid="po-amend-supplier-contact" type="text" value={supplierContact} onChange={(e) => setSupplierContact(e.target.value)} className="field" placeholder="Boleh kosong" /></Isian>
          <div>
            <SiteSelect testId="po-amend-site" value={siteId} onChange={setSiteId} disabled={hasReceipt} required={false} label="Lokasi kirim" />
            {!po.ship_to_site_id && po.warehouse_name && <p className="mt-0.5 text-fs-12 text-kn-text-2">Sekarang: {po.warehouse_name}</p>}
          </div>
          <Isian label="Perkiraan datang"><KNDatePicker data-testid="po-amend-eta" value={eta || ""} onChange={setEta} /></Isian>
          {perluSebab && (
            <Isian label="Sebab mundur, dibaca sales *">
              <KNSelect data-testid="po-amend-sebab" value={sebab} onValueChange={setSebab} className="field" placeholder="Pilih sebab"
                options={Object.entries(SEBAB.po).map(([value, label]) => ({ value, label }))} />
            </Isian>
          )}
          <Isian label="Catatan"><input data-testid="po-amend-notes" type="text" value={notes || ""} onChange={(e) => setNotes(e.target.value)} className="field" placeholder="Boleh kosong" /></Isian>
        </div>

        <Bagian judul="Barang">
          {baris.length === 0 ? <p data-testid="po-amend-items-empty" className="text-fs-14 text-kn-text-2">Belum ada barang. Tambahkan di bawah.</p> : (
            <ResponsiveTable testId="po-amend-items" what="barang" rows={baris} rowKey="product_id" rowTestId={(r) => `po-amend-item-${r.i}`} columns={[
              { key: "sku", header: "Barang", mobile: "title", lebar: 260, render: (r) => {
                const sisa = asal(r) - terima(r);
                return (
                  <>
                    <b>{r.sku}</b> {r.product_name}
                    {/* S2 (pelatihan 18 Nov) — G3 V3-PO-02: qty baris yang sudah diterima boleh diturunkan TEPAT ke qty diterima
                        (menutup sisa yang tidak dikirim, selalu persetujuan ulang). */}
                    {r.kunci && sisa > 0.001 && (
                      <span data-testid={`po-amend-item-close-${r.i}`} className="block whitespace-normal text-fs-12 text-kn-text-2">
                        {Number(r.quantity) > terima(r) + 0.001 ? <>Sisa {fq(sisa)} {r.unit} belum diterima.{" "}
                          <button type="button" data-testid={`po-amend-item-close-rest-${r.i}`} className="link-button" onClick={() => updateItem(r.i, { quantity: terima(r) })}>Tutup sisanya</button></>
                          : <>Sisa {fq(sisa)} {r.unit} ditutup, {fq(asal(r))} → {fq(terima(r))}.{" "}
                            <button type="button" data-testid={`po-amend-item-close-undo-${r.i}`} className="link-button" onClick={() => updateItem(r.i, { quantity: asal(r) })}>Urungkan</button></>}
                      </span>
                    )}
                  </>
                ); } },
              { key: "quantity", header: "Jumlah", align: "right", render: (r) => <Angka label={`Jumlah ${r.sku}`} testId={`po-amend-item-qty-${r.i}`} min={r.received_qty || 0} value={r.quantity} disabled={r.kunci}
                title={r.kunci ? alasanKunci : undefined} onChange={(v) => updateItem(r.i, { quantity: parseDecimal(v) || 0 })} /> },
              { key: "unit", header: "Satuan", render: (r) => <KNSelect data-testid={`po-amend-item-unit-${r.i}`} value={r.unit} disabled={r.kunci} onValueChange={(v) => updateItem(r.i, { unit: v, hargaIkut: v !== (po.items || []).find((x) => x.product_id === r.product_id)?.unit && !r.diketik && Boolean((po.items || []).find((x) => x.product_id === r.product_id)) })} className="field !h-7 !w-24 max-sm:!h-11" options={unitOptionsFor(r.p, r.unit)} /> },
              { key: "price", header: "Harga", align: "right", render: (r) => <><MoneyInput testId={`po-amend-item-price-${r.i}`} value={r.hargaIkut ? "" : hargaPakai(r)} disabled={r.kunci} title={r.kunci ? alasanKunci : undefined}
                onChange={(v) => updateItem(r.i, { ...ketikHarga(items[r.i], v), hargaIkut: false })} className="field !h-7 !w-28 text-right max-sm:!h-11" placeholder="Belum ada" />
                {r.hargaIkut && <span className="block whitespace-normal text-fs-12 text-kn-text-2" data-testid={`po-amend-item-price-note-${r.i}`}>dihitung ke {r.unit} saat disimpan</span>}
                {dilepas(r) && <span className="block whitespace-normal text-fs-12 text-kn-text-2" data-testid={`po-amend-item-ppn-note-${r.i}`}>semula {formatCurrency(dilepas(r).before)}</span>}</> },
              { key: "disc", header: "Diskon, %", align: "right", render: (r) => <Angka label={`Diskon ${r.sku}`} testId={`po-amend-item-disc-${r.i}`} min="0" max="100" value={r.discount_percent} disabled={r.kunci}
                title={r.kunci ? alasanKunci : undefined} onChange={(v) => updateItem(r.i, { discount_percent: parseDecimal(v) || 0, diskonDiketik: true })} /> },
              { key: "received", header: "Diterima", align: "right", render: (r) => <span data-testid={`po-amend-item-received-${r.i}`}>{r.kunci ? fq(r.received_qty) : "—"}</span> },
            ]} below={(r) => (kalimatDiskonLepas(r) ? <p className="text-fs-12 text-kn-warning-text" data-testid={`po-amend-item-diskon-lepas-${r.i}`}>{kalimatDiskonLepas(r)}</p> : r.asal && !r.diketik && kalimatHarga(r.asal)
              ? <p className={`text-fs-12 ${adaHarga(r.asal.price) ? "text-kn-text-2" : "text-kn-warning-text"}`} data-testid={`po-amend-item-price-source-${r.i}`}>{kalimatHarga(r.asal)}</p> : null)}
              actions={(r) => <Button kecil disabled={r.kunci} title={r.kunci ? alasanKunci : undefined} testId={`po-amend-item-remove-${r.i}`} onClick={() => removeItem(r.i)}>Hapus</Button>} />
          )}
          <div className="mt-3 grid grid-cols-2 items-end gap-3 sm:grid-cols-[minmax(0,1fr)_96px_110px_130px_80px_auto]">
            <Isian label="Tambah barang" className="col-span-2 sm:col-span-1"><ProductSelect compact triggerTestId="po-amend-new-product" value={newItem.product_id} label="Pilih barang" supplierId={supplierId} onSelect={handleNewProductSelect}
              valueName={barangBaru ? `${barangBaru.sku} - ${barangBaru.name}${supplierCodesLabel(barangBaru)}` : ""} /></Isian>
            <Isian label="Jumlah"><Angka penuh testId="po-amend-new-qty" value={newItem.quantity || ""} onChange={(v) => { const item = { ...newItem, quantity: parseDecimal(v) || 0 }; setNewItem(item); isiHarga(item, false); }} /></Isian>
            <Isian label="Satuan"><KNSelect data-testid="po-amend-new-unit" value={newItem.unit} onValueChange={(v) => { const item = { ...newItem, unit: v }; setNewItem(item); isiHarga(item, true); }} className="field"
              options={unitOptionsFor(barangBaru, newItem.unit)} /></Isian>
            <Isian label="Harga"><MoneyInput testId="po-amend-new-price" value={newItem.price || ""} placeholder="Belum ada" onChange={(v) => setNewItem(ketikHarga(newItem, v))} className="field text-right" /></Isian>
            <Isian label="Diskon, %"><Angka penuh testId="po-amend-new-disc" min="0" max="100" value={newItem.discount_percent || ""} onChange={(v) => setNewItem({ ...newItem, discount_percent: parseDecimal(v) || 0, diskonDiketik: true })} /></Isian>
            <Button testId="po-amend-add-item" onClick={addItem}>Tambahkan</Button>
          </div>
          {kalimatDiskonLepas(newItem) && <p data-testid="po-amend-diskon-lepas" className="mt-1 text-fs-12 text-kn-warning-text">{kalimatDiskonLepas(newItem)}</p>}
          {newItem.asal && kalimatHarga(newItem.asal) && <p data-testid="po-amend-price-hint" className={`mt-1 text-fs-12 ${adaHarga(newItem.asal.price) ? "text-kn-text-2" : "text-kn-warning-text"}`}>{kalimatHarga(newItem.asal)}</p>}
        </Bagian>

        {sudahDiminta.length > 0 && <p className="notice-bar warning" data-testid="po-amend-open-requests"><span>Sudah diminta dan belum dibeli: {
          sudahDiminta.map((t) => `${t.number} ${t.sku} ${formatQty(t.sisa)} ${t.unit}`).join("; ")}. Revisi ini tidak mengurangi permintaan itu.</span></p>}
        {alasan}
        {supplierId !== (po.supplier_id || "") && Number(orderDisc) > 0 && <p className="notice-bar warning" data-testid="po-amend-order-discount-note"><span>Diskon pesanan masih dari kesepakatan dengan {po.supplier_name}. Periksa lagi untuk pemasok barunya.</span></p>}
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
          <div className="grid content-start gap-3">
            <Isian label="Diskon pesanan, %"><Angka penuh testId="po-amend-order-discount" min="0" max="100" value={orderDisc} disabled={hasReceipt} onChange={(v) => setOrderDisc(parseDecimal(v) || 0)} />
              {hasReceipt && <span data-testid="po-amend-order-discount-locked" className="mt-1 block text-fs-12 text-kn-text-2">Sebagian barangnya sudah diterima, jadi diskonnya terkunci</span>}</Isian>
            <Isian label="PPN"><KNSelect data-testid="po-amend-tax-mode" value={taxMode || ""} onValueChange={(v) => pilihPpn(hargaPpn, v)} className="field" disabled={hasReceipt}
              options={[{ value: taxMode === "ppn" ? "ppn" : "", label: "Mengikuti pengaturan" }, TANPA_PPN]} />
              {(hasReceipt || pajakNote) && <span data-testid="po-amend-tax-note" className="mt-1 block text-fs-12 text-kn-text-2">{hasReceipt ? "Sebagian barangnya sudah diterima, jadi pilihan PPN-nya terkunci" : pajakNote}</span>}</Isian>
            {jadiTanpaPpn && items.some((it) => dilepas(it)) && <p className="text-fs-12 text-kn-text-2" data-testid="po-amend-ppn-lepas">Harga yang tadinya termasuk PPN dihitung ke harga tanpa PPN. Angka sebelumnya ada di bawah tiap harga.</p>}
            {taxMode !== "non_ppn" && <Isian label="Harga dari pemasok"><KNSelect data-testid="po-amend-price-incl" value={hargaPpn} onValueChange={pilihPpn} className="field" disabled={hasReceipt}
              options={[...(awal.hargaPpn ? [] : [{ value: "", label: "Mengikuti pengaturan" }]), ...PILIHAN_PPN]} /></Isian>}
            <Isian label="Termin bayar"><KNSelect data-testid="po-amend-payment-term" value={termin} onValueChange={setTermin} className="field"
              options={[{ value: "", label: "Ikut pemasoknya" }, ...terms.map((t) => ({ value: t.code, label: [t.code, t.name].filter(Boolean).join(", ") })),
                ...(termin && !terms.some((t) => t.code === termin) ? [{ value: termin, label: termin }] : [])]} /></Isian>
          </div>
          <Bagian judul="Perkiraan total" testId="po-amend-estimate">
            <DaftarNilai kolom={1} isi={[
              ["Subtotal", formatCurrency(est.gross), "po-amend-est-gross"], est.disc > 0 && ["Diskon", `− ${formatCurrency(est.disc)}`, "po-amend-est-disc"],
              ["Sebelum PPN", formatCurrency(est.net), "po-amend-est-net"], est.ppn > 0 && ["PPN", formatCurrency(est.ppn), "po-amend-est-ppn"], ["Total", formatCurrency(est.grand), "po-amend-est-grand"],
            ]} />
            {diskonMati && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="po-amend-discount-off">Diskon {diskonMati} yang baru dimatikan di Pengaturan Pembelian. Yang sudah disepakati di PO ini tetap berlaku.</p>}
          </Bagian>
        </div>
      </div>
    </FormModal>
  );
}
