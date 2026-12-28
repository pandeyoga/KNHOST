/**
 * PrCreateModal — form "Buat Permintaan Pembelian" sebagai POP-UP baku (fase 3 · P5, L-03).
 *
 * Dulu form ini menggantikan SELURUH halaman PR (halaman penuh dengan tombol ←): daftar PR hilang dari
 * pandangan selama mengisi, dan di HP tabel baris 7 kolom mendorong halaman bergulir ke samping. Kini FormModal
 * (layar penuh di HP, kepala & tombol Simpan tetap terlihat). Isian TIDAK berubah (keputusan pemilik: form HP =
 * form desktop). Diekstrak dari PurchaseRequisitions.jsx (batas 500 baris).
 */
import { useEffect, useMemo, useState } from "react";
import { ClipboardList, Plus, Trash2 } from "lucide-react";
import MoneyInput from "../../components/MoneyInput";
import KNDatePicker from "@/components/KNDatePicker";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatQty } from "../../utils/formatters";
import useIntentKey from "../../hooks/useIntentKey";
import { apiErrorText } from "../../utils/apiError";
import Button, { IconButton } from "../../components/Button";
import QtyDual from "../../components/QtyDual";   // FASE U — dua satuan
import { Angka, Isian } from "./daftarBagian";
import KNSelect from "../../components/KNSelect";
import SiteSelect from "../../components/SiteSelect";
import { supplierKeywords } from "../../utils/productSearch";   // MD-08
import { DualName } from "../../components/DualName";
import { GroupEntityNotice, isGroupEntityPartner, supplierOptionLabel }
  from "../../components/GroupEntityBadge";
import PemilikBarang, { usePemilikBarang } from "../../components/PemilikBarang";
import { FULFILLMENT_OPTIONS } from "./supplier-items/supplierItemsApi";
import ProductSelect from "../../components/ProductSelect";
import { AlasanLebih, useAlasanLebih } from "./AlasanLebih";
import { tunjukIsian } from "../../hooks/useFocusDoc";

export default function PrCreateModal({ open = true, warehouses, suppliers, selectedEntity, onCancel, onCreated }) {
  const [lines, setLines] = useState([]);
  const [siteId, setSiteId] = useState("");
  const pemilik = usePemilikBarang({ hanyaPenugasan: true });   // G3-A — akun gudang tidak memilih PT di bilah atas
  const [supplierId, setSupplierId] = useState("");
  const [reason, setReason] = useState("");
  const [routeReason, setRouteReason] = useState("");
  const lebih = useAlasanLebih();   // G1-H — barang pesanan khusus yang diminta melebihi kebutuhannya
  const [neededBy, setNeededBy] = useState("");
  const [submitNow, setSubmitNow] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [pickProduct, setPickProduct] = useState("");
  // G5-D — artikel dicari di server; sesudah dipilih, semua warna/varian artikel itu dimuat untuk langkah 2.
  const [pickArticle, setPickArticle] = useState(null);
  const [varian, setVarian] = useState([]);
  const [eligible, setEligible] = useState(null);
  const [showAllSup, setShowAllSup] = useState(false);
  const pilihArtikel = async (p) => {
    setPickArticle(p); setPickProduct(p.id); setVarian([p]); setErr("");
    if (!p.template_id) return;
    try {
      const r = await axios.get(`${API}/products`, { params: { induk: p.template_id, aktif: true, page: 1, page_size: 200 } });
      const rows = r.data?.items || [];
      if (rows.length) setVarian(rows.some((x) => x.id === p.id) ? rows : [p, ...rows]);
    } catch (e) { setErr(apiErrorText(e, "Warna lain dari artikel ini gagal dimuat. Pilih artikelnya lagi.")); }
  };
  const colorOptions = useMemo(() => colorOptionsOf(varian), [varian]);
  // Barang yang sudah diminta dan belum dibeli disebut begitu dipilih, supaya tidak diminta dua kali.
  const [sudah, setSudah] = useState({});
  const niat = useIntentKey("permintaan-beli");
  const lineKey = lines.map((l) => l.product_id).join(",");
  useEffect(() => {
    if (!lineKey) { setEligible(null); return; }
    axios.get(`${API}/purchase-requisitions/eligible-suppliers`, { params: { product_ids: lineKey } })
      .then((r) => { setEligible(r.data); setSudah(r.data?.open_requests || {});
        // Jumlah sekali pesan yang berlaku dihitung server (`services/titik_pesan.py`, sama dengan Saran Beli); yang sudah diketik tidak ditimpa.
        setLines((ls) => ls.map((l) => (l.quantity === null ? { ...l, quantity: Number(r.data?.order_qty?.[l.product_id]) || "" } : l))); })
      .catch(() => { setEligible(null); setLines((ls) => ls.map((l) => (l.quantity === null ? { ...l, quantity: "" } : l))); });
  }, [lineKey]);
  const supplierChoices = useMemo(() => {
    if (!eligible || showAllSup) return suppliers;
    const ok = new Set(eligible.common || []);
    return suppliers.filter((s) => ok.has(s.id));
  }, [suppliers, eligible, showAllSup]);
  const noEligible = !!eligible && !showAllSup && supplierChoices.length === 0;

  const total = useMemo(() => lines.reduce((s, l) => s + (Number(l.est_price) || 0) * (Number(l.quantity) || 0), 0), [lines]);
  // G2-D — barang tanpa harga (atau harganya disamarkan untuk akun ini) dihitung server dari daftar harga pemasok.
  const tanpaHarga = lines.some((l) => !(Number(l.est_price) > 0));
  // FASE E-7 (E7.2) — pemasok terpilih dipakai untuk lencana + mematikan tombol Simpan.
  const selectedSupplier = useMemo(
    () => suppliers.find((s) => s.id === supplierId) || null, [suppliers, supplierId]);
  const supplierIsGroupEntity = isGroupEntityPartner(selectedSupplier);

  function addLine() {
    const p = varian.find((x) => x.id === pickProduct);
    if (!p) return;
    if (lines.some((l) => l.product_id === p.id)) { setErr("Barang itu sudah ada di daftar."); return; }
    setLines([...lines, {
      product_id: p.id, sku: p.sku, product_name: p.name, supplier_alias: p.supplier_alias,
      kn_color: p.color_name || p.variant_attrs?.color || "",
      // PP-07 — jumlah bawaan sama dengan Saran Beli; harganya dikosongkan supaya dihitung dari pemasoknya (dulu terisi harga jual).
      quantity: null, unit: p.base_unit || "", est_price: "",
      fulfillment_mode: "purchase",
    }]);
    setPickProduct(""); setPickArticle(null); setVarian([]); setErr("");
  }
  function updLine(i, k, v) { setLines(lines.map((l, idx) => idx === i ? { ...l, [k]: v } : l)); }
  function rmLine(i) { setLines(lines.filter((_, idx) => idx !== i)); }

  async function submit() {
    if (lines.length === 0) { setErr("Tambahkan minimal satu barang."); return; }
    const kosong = lines.findIndex((l) => !(Number(l.quantity) > 0));
    if (kosong >= 0) { setErr(`Isi jumlah ${lines[kosong].sku || lines[kosong].product_name}, atau hapus barisnya.`); tunjukIsian(`pr-qty-${kosong}`); return; }
    if (!siteId) { setErr("Pilih lokasi kirim."); return; }
    if (pemilik.kurang) { setErr("Pilih dulu permintaan ini untuk PT mana."); return; }
    setBusy(true); setErr("");
    try {
      const payload = {
        items: lines.map((l) => ({
          product_id: l.product_id, quantity: Number(l.quantity), unit: l.unit,
          est_price: Number(l.est_price), fulfillment_mode: l.fulfillment_mode || "purchase",
          // FASE U — kosong dikirim sebagai `null` (BUKAN 0): "tidak menyebut jumlah
          // roll" berbeda arti dari "nol gulungan".
          qty_rolls: (l.qty_rolls === "" || l.qty_rolls === null || l.qty_rolls === undefined)
            ? null : Math.max(0, parseInt(l.qty_rolls, 10) || 0),
        })),
        ship_to_site_id: siteId,   // UAT 24 Okt (P9) — gudang penerimaan diturunkan server
        entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : pemilik.nilai,
        preferred_supplier_id: supplierId,
        reason, route_reason: routeReason, over_reason: lebih.kirim, needed_by_date: neededBy, source: "manual", submit_now: submitNow,
      };
      const res = await niat.send(payload, (kunci) => axios.post(`${API}/purchase-requisitions`, payload, { headers: { "Idempotency-Key": kunci } }));
      onCreated(res.data);
    } catch (e) {
      setErr(lebih.galat(e, "Permintaan belum tersimpan."));
    } finally { setBusy(false); }
  }

  const kelompok = isGroupEntityPartner(selectedSupplier);
  const satuan = [...new Set(lines.map((l) => l.unit))];
  const jumlahRoll = lines.some((l) => l.qty_rolls !== "" && l.qty_rolls != null) ? lines.reduce((n, l) => n + (parseInt(l.qty_rolls, 10) || 0), 0) : null;

  return (
    <FormModal open={open} onClose={onCancel} title="Buat permintaan pembelian" icon={ClipboardList} size="xl"
      testId="pr-create-modal" busy={busy} error={err} dirty={lines.length > 0 || undefined}
      footer={(
        <div className="kn-modal-actions">
          <Button onClick={onCancel} disabled={busy}>Batal</Button>
          <Button jenis="utama" testId="pr-submit" onClick={submit} sibuk={busy} disabled={supplierIsGroupEntity}
            title={supplierIsGroupEntity ? `${selectedSupplier?.name} masih satu grup. Pakai menu Antar Entitas.` : undefined}>
            {supplierIsGroupEntity ? "Pakai menu Antar PT" : submitNow ? "Simpan dan ajukan" : "Simpan draf"}
          </Button>
        </div>
      )}>
      <div data-testid="pr-create-form" className="grid gap-4">
        <PemilikBarang pemilik={pemilik} label="Untuk PT" testId="pr-pemilik" className="grid gap-1.5" />
        <div className="grid grid-cols-1 gap-3 md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_auto] md:items-end">
          <Isian label="Artikel"><ProductSelect triggerTestId="pr-article-select" label="Pilih artikel" params={{ aktif: true }} value={pickArticle?.id || ""} onSelect={pilihArtikel}
            valueName={pickArticle ? pickArticle.template_name || `${pickArticle.sku} · ${pickArticle.name}` : ""} /></Isian>
          <Isian label="Warna"><KNSelect data-testid="pr-product-select" className="field" value={pickProduct} onValueChange={setPickProduct} disabled={!pickArticle}
            placeholder={pickArticle ? "Pilih warna" : "Pilih artikel dulu"} options={colorOptions} /></Isian>
          <Button icon={Plus} testId="pr-add-line" onClick={addLine} disabled={!pickProduct}>Tambah barang</Button>
        </div>

        {lines.length > 0 && (
          <div className="border-y border-kn-divider">
            {lines.map((l, i) => (
              <div key={l.product_id} data-testid={`pr-line-${i}`} className="grid grid-cols-2 items-start gap-3 border-b border-kn-row py-3 last:border-b-0 md:grid-cols-[minmax(0,1.6fr)_150px_110px_90px_140px_36px]">
                <div className="col-span-2 min-w-0 md:col-span-1">
                  <DualName item={l} testId={`pr-line-dualname-${i}`} />
                  <p className="text-fs-12 text-kn-text-2">{l.sku}</p>
                  {sudah[l.product_id]?.length > 0 && <p className="text-fs-12 text-kn-warning-text" data-testid={`pr-line-sudah-${i}`}>Sudah diminta: {sudah[l.product_id].map((t) => `${t.number}, ${formatQty(t.sisa)} ${t.unit}`).join("; ")}. Belum dibeli.</p>}
                  {/* Angka yang diketik terbaca lagi di sini bersama satuannya. */}
                  <p className="mt-0.5 text-fs-12"><QtyDual rolls={l.qty_rolls === "" ? null : l.qty_rolls} measure={Number(l.quantity) || 0} unit={l.unit} testId={`pr-line-qty-${i}`} />, {formatCurrency((Number(l.est_price) || 0) * (Number(l.quantity) || 0))}</p>
                </div>
                <Isian label="Pemenuhan" className="max-md:col-span-2"><KNSelect data-testid={`pr-mode-${i}`} className="field" value={l.fulfillment_mode || "purchase"} onValueChange={(v) => updLine(i, "fulfillment_mode", v)} options={FULFILLMENT_OPTIONS} /></Isian>
                <Isian label={`Jumlah, ${l.unit}`}><Angka penuh label="Jumlah" testId={`pr-qty-${i}`} value={l.quantity} onChange={(v) => updLine(i, "quantity", v)} /></Isian>
                {/* FASE U — jumlah roll pada permintaan adalah rencana, jadi diketik; kosong = tidak disebut (bukan 0 roll). */}
                <Isian label="Roll"><Angka penuh min="0" label="Jumlah roll" placeholder="Boleh kosong" testId={`pr-rolls-${i}`} value={l.qty_rolls ?? ""} onChange={(v) => updLine(i, "qty_rolls", v)} /></Isian>
                <Isian label="Perkiraan harga"><MoneyInput testId={`pr-price-${i}`} className="field text-right" value={l.est_price} placeholder="Ikut pemasok" onChange={(v) => updLine(i, "est_price", v)} /></Isian>
                <div className="flex justify-end md:pt-5"><IconButton icon={Trash2} label={`Hapus ${l.product_name}`} testId={`pr-hapus-${i}`} onClick={() => rmLine(i)} /></div>
              </div>
            ))}
            <div className="flex items-center justify-between gap-3 border-t border-kn-divider py-2.5 text-fs-14">
              <span className="text-kn-text-2">Perkiraan total{satuan.length === 1 && lines.length > 1 && <>, <QtyDual rolls={jumlahRoll} measure={lines.reduce((n, l) => n + (Number(l.quantity) || 0), 0)} unit={satuan[0]} /></>}</span>
              <b data-testid="pr-form-total" className="text-fs-16 tabular-nums">{tanpaHarga && !total ? "Dihitung dari harga pemasok" : formatCurrency(total)}</b>
            </div>
          </div>
        )}
        {lines.some((l) => l.fulfillment_mode === "makloon") && (
          <p data-testid="pr-makloon-note" className="notice-bar info"><span>Barang yang diproses di makloon tidak masuk PO. Sesudah permintaan disetujui, buka rinciannya lalu tekan Buat order makloon.</span></p>
        )}

        <AlasanLebih lebih={lebih} testId="pr-over-reason" />
        <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2">
          <SiteSelect testId="pr-site" value={siteId} onChange={setSiteId} entityId={selectedEntity !== "all" ? selectedEntity : ""} />
          <div>
            <Isian label="Pemasok pilihan"><KNSelect data-testid="pr-supplier" className="field" value={supplierId} onValueChange={setSupplierId} placeholder="Boleh kosong"
              options={supplierChoices.map((s) => ({ value: s.id, label: supplierOptionLabel(s) }))} /></Isian>
            {eligible && !showAllSup && !noEligible && (
              <p data-testid="pr-supplier-filter-note" className="mt-1 text-fs-12 text-kn-text-2">Hanya pemasok yang punya kontrak atau tercatat di Barang Pemasok.{" "}
                <button type="button" className="link-button" onClick={() => setShowAllSup(true)} data-testid="pr-supplier-show-all">Tampilkan semua</button></p>
            )}
            {noEligible && (
              <p data-testid="pr-supplier-none" className="mt-1 text-fs-12 text-kn-warning-text">Belum ada pemasok yang tercatat untuk barang ini.{" "}
                <button type="button" className="link-button" onClick={() => setShowAllSup(true)} data-testid="pr-supplier-show-all">Tampilkan semua pemasok</button></p>
            )}
            {/* E7.2 — pemasok satu grup akan ditolak saat jadi PO, jadi dijelaskan sejak di sini. */}
            {kelompok && <GroupEntityNotice partner={selectedSupplier} docLabel="Permintaan pembelian biasa" />}
          </div>
          <Isian label="Dibutuhkan sebelum"><KNDatePicker data-testid="pr-needed-by" value={neededBy} onChange={setNeededBy} /></Isian>
          <Isian label="Alasan"><input data-testid="pr-reason" className="field" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Contoh: stok menipis" /></Isian>
          <div className="sm:col-span-2">
            <Isian label="Alasan memilih beli atau makloon"><input data-testid="pr-route-reason" className="field" value={routeReason} onChange={(e) => setRouteReason(e.target.value)} placeholder="Contoh: pemasok lebih cepat dari makloon" /></Isian>
            <p className="mt-1 text-fs-12 text-kn-text-2">Wajib bila barangnya bisa dibeli maupun diproses di makloon, atau biasanya lewat makloon.</p>
          </div>
        </div>

        <label className="flex min-h-touch items-center gap-2 text-fs-14">
          <input type="checkbox" className="h-4 w-4 accent-kn-action" data-testid="pr-submit-now" checked={submitNow} onChange={(e) => setSubmitNow(e.target.checked)} />
          Langsung ajukan persetujuan. Nilai kecil disetujui sendiri.
        </label>
      </div>
    </FormModal>
  );
}

/** Opsi warna (varian) dari artikel terpilih: warna KN + warna versi supplier. */
function colorOptionsOf(varian) {
  return varian.map((p) => {
    const kn = p.color_name || p.variant_attrs?.color || p.name;
    const sup = p.supplier_alias?.color;
    return { value: p.id, label: `${kn}${p.variant_attrs?.grade ? ` · grade ${p.variant_attrs.grade}` : ""}${sup ? `  —  pemasok: ${sup}` : ""}  (${p.sku})`,
      keywords: [p.sku, p.name, sup, ...supplierKeywords(p)].filter(Boolean) };
  });
}
