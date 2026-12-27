/**
 * BuatPOModal — jendela Buat PO, satu untuk semua pintu (PP-07, A19): PO yang diketik, dari permintaan (dipilih barisnya atau digabung), dan draf
 * Tanya KN. Isinya sudah terisi dari asalnya; orangnya memeriksa lalu menyimpan.
 *
 * `prs` = permintaan yang dipenuhi (`pilih` = nomor baris per permintaan) · `awal` = isi lain · `kirim(isi)` = pengganti simpan (kartu Tanya KN menyetujui
 * kartunya sendiri) · `galatAwal` = penolakan yang membuka form ini lagi · `onSaved(po, hasil)`.
 */
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { parseDecimal } from "../../../utils/decimalInput";
import useIntentKey from "../../../hooks/useIntentKey";
import { useBarangDikenal } from "../../../hooks/useKatalog";
import FormModal from "../../../components/FormModal";
import { AlasanPO, useAlasanPO } from "../../purchasing/AlasanLebih";
import { AlasanPemasok } from "../../purchasing/PemasokPesananKhusus";
import POCreateForm from "./POCreateForm";
import { adaHarga, cariHarga } from "./hargaBeli";
import { dariPermintaan, formKosong, kirimanPO } from "./isiPO";

const BARIS_KOSONG = { product_id: "", quantity: 0, unit: "", price: "", discount_percent: 0, expected_grade: "", qty_rolls: "", unit_factor: "" };

export default function BuatPOModal({ user, selectedEntity = "", prs = null, pilih = null, awal = null, stage = "", kirim = null, judul = "", tombol = "Simpan PO", buyerSlot = null,
  pemasokTetap = false, pemasokAwal = null, galatAwal = null, onClose, onSaved }) {
  const pt = prs?.[0]?.entity_id || selectedEntity;
  const [formData, setFormData] = useState(() => (prs ? { ...dariPermintaan(prs, pilih || {}), ...(pemasokAwal ? { supplier_id: pemasokAwal.id, supplier_name: pemasokAwal.name } : {}) } : { ...formKosong(), created_by: user?.name || "", ...(awal || {}) }));
  const [asalPr, setAsalPr] = useState(prs || []);
  const [newItem, setNewItem] = useState(BARIS_KOSONG);
  const [suppliers, setSuppliers] = useState([]);
  const [terms, setTerms] = useState([]);
  const [error, setError] = useState("");
  const [menyimpan, setMenyimpan] = useState(false);
  const [alasanPemasok, setAlasanPemasok] = useState("");
  const alasan = useAlasanPO();   // barang pesanan khusus, dan barang yang sudah diminta lewat permintaan lain
  const niat = useIntentKey("po");   // tekan lagi sesudah jaringan putus = PO yang sama
  const [products, ingatBarang] = useBarangDikenal([newItem.product_id, ...(formData.items || []).map((i) => i.product_id)]);

  useEffect(() => {
    axios.get(`${API}/suppliers`).then((r) => setSuppliers(Array.isArray(r.data) ? r.data : [])).catch(() => setSuppliers([]));
    axios.get(`${API}/payment-terms`).then((r) => setTerms(Array.isArray(r.data) ? r.data.filter((t) => t.active !== false) : [])).catch(() => setTerms([]));
  }, []);

  // Dibuka lagi karena server meminta alasan: isian alasannya langsung tampil.
  useEffect(() => { if (galatAwal) setError(alasan.galat(galatAwal, "PO belum tersimpan.")); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  // Harga baris yang belum diketik orang dicari dari pemasoknya: saat form dibuka, pemasoknya diganti, atau satuannya diganti.
  const kunciHarga = JSON.stringify([formData.supplier_id, (formData.items || []).filter((i) => !i.diketik).map((i) => [i.product_id, i.unit])]);
  useEffect(() => {
    const cari = (formData.items || []).filter((i) => !i.diketik);
    if (!formData.supplier_id || !cari.length) return undefined;
    let hidup = true;
    Promise.all(cari.map((i) => cariHarga({ pemasok: formData.supplier_id, barang: i.product_id, jumlah: parseDecimal(i.quantity), satuan: i.unit, pt, perkiraan: i.perkiraan })
      .then((h) => [i.product_id, h]).catch(() => [i.product_id, null]))).then((hasil) => {
      if (!hidup) return;
      const per = Object.fromEntries(hasil);
      setFormData((f) => {
        const ikutPpn = [...new Set(hasil.map(([, h]) => h?.price_includes_ppn).filter((x) => x === true || x === false))];
        return { ...f, ...(f.price_includes_ppn === null && ikutPpn.length === 1 ? { price_includes_ppn: ikutPpn[0] } : {}),
          items: f.items.map((i) => { const h = per[i.product_id];
            return i.diketik || h?.source === undefined ? i : { ...i, price: h.price || "", discount_percent: h.discount_percent || i.discount_percent || 0, asal: h, expected_grade: i.expected_grade || h.expected_grade || "" }; }) };
      });
    });
    return () => { hidup = false; };
  }, [kunciHarga]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Grade baris yang belum disebut mengikuti barangnya, sama dengan bawaan form.
  useEffect(() => {
    if (!products.length) return;
    setFormData((f) => (f.items.some((i) => !i.expected_grade && products.some((p) => p.id === i.product_id && (p.default_grade || p.grade)))
      ? { ...f, items: f.items.map((i) => { const p = products.find((x) => x.id === i.product_id); return i.expected_grade ? i : { ...i, expected_grade: p?.default_grade || p?.grade || "" }; }) } : f));
  }, [products]);

  const tambah = () => {
    if (!newItem.product_id || !(parseDecimal(newItem.quantity) > 0)) { setError("Pilih barangnya dan isi jumlahnya."); return; }
    if (formData.items.some((i) => i.product_id === newItem.product_id)) { setError("Barang itu sudah ada di daftar. Ubah jumlahnya di barisnya."); return; }
    if (!newItem.expected_grade) { setError("Pilih grade yang dipesan."); return; }   // Fase A · D-19 — server juga menolak
    if (!adaHarga(newItem.price)) { setError(newItem.asal?.note || "Harga dari pemasok ini belum ada. Isi harganya dulu."); return; }
    setError("");
    const p = products.find((x) => x.id === newItem.product_id);
    setFormData({ ...formData, ...(formData.price_includes_ppn === null && typeof newItem.asal?.price_includes_ppn === "boolean" ? { price_includes_ppn: newItem.asal.price_includes_ppn } : {}),
      items: [...formData.items, { ...newItem, unit: newItem.unit || p?.base_unit || "", sku: p?.sku, name: p?.name, discount_percent: Number(newItem.discount_percent) || 0,
        // FASE U — kosong berarti "tidak menyebut jumlah roll" (null), BUKAN 0 roll.
        qty_rolls: newItem.qty_rolls === "" || newItem.qty_rolls == null ? null : Math.max(0, parseInt(newItem.qty_rolls, 10) || 0),
        unit_factor: newItem.unit_factor ? parseDecimal(newItem.unit_factor) : null, unit_factor_to: newItem.unit_factor ? (p?.base_unit || "yard") : "" }] });
    setNewItem(BARIS_KOSONG);
  };

  /** "Penuhi permintaan itu": isi form diganti barang permintaannya, supaya PO-nya mengurangi permintaan yang sama. */
  const penuhi = async (terbuka) => {
    const nomor = [...new Set(terbuka.map((t) => t.id))];
    try {
      const dok = (await Promise.all(nomor.map((id) => axios.get(`${API}/purchase-requisitions/${id}`)))).map((r) => r.data);
      const isi = dariPermintaan(dok, Object.fromEntries(nomor.map((id) => [id, terbuka.filter((t) => t.id === id).map((t) => t.line_no)])));
      setAsalPr(dok); setNewItem(BARIS_KOSONG); setError(""); alasan.kosongkan();
      setFormData({ ...isi, supplier_id: formData.supplier_id || isi.supplier_id, supplier_name: formData.supplier_name || isi.supplier_name,
        ship_to_site_id: formData.ship_to_site_id || isi.ship_to_site_id, expected_delivery_date: formData.expected_delivery_date || isi.expected_delivery_date, notes: formData.notes });
    } catch { setError("Permintaannya belum bisa dibuka. Coba lagi."); }
  };

  const simpan = async () => {
    if (!formData.supplier_id && !formData.supplier_name) { setError("Pilih pemasoknya dulu."); return; }
    if (!formData.ship_to_site_id) { setError("Pilih lokasi kirimnya dulu."); return; }   // P9 — gudang penerimaan diturunkan server
    if (!formData.items.length) { setError("Tambahkan paling sedikit satu barang."); return; }
    const kurang = formData.items.find((i) => !adaHarga(i.price));
    if (kurang) { setError(kurang.asal?.note || `Isi dulu harga ${kurang.name || kurang.sku}.`); return; }
    const isi = { ...kirimanPO(formData), ...alasan.kirim, ...(asalPr.length ? { supplier_reason: alasanPemasok.trim() || alasan.kirim.supplier_reason } : {}) };
    setError(""); setMenyimpan(true);
    try {
      if (kirim) { await kirim(isi); return; }
      const alamat = isi.pr_refs ? `${API}/purchase-requisitions/realize-many` : `${API}/purchase-orders`;
      const { data } = await niat.send(isi, (kunci) => axios.post(alamat, isi, { headers: { "Idempotency-Key": kunci } }));
      alasan.kosongkan();
      onSaved?.(data?.po || data, data);
    } catch (e) { setError(alasan.galat(e, "PO belum tersimpan. Coba lagi.")); } finally { setMenyimpan(false); }
  };

  const terbuka = useMemo(() => (formData.permintaan?.length ? [] : [...(newItem.asal?.open_requests || []), ...formData.items.flatMap((i) => i.asal?.open_requests || [])]
    .filter((t, k, semua) => semua.findIndex((x) => x.id === t.id && x.line_no === t.line_no) === k)), [formData, newItem]);
  const nomorPr = (formData.permintaan || []).map((p) => p.number).join(", ");
  return (
    <FormModal open onClose={onClose} title={judul || (nomorPr ? `Buat PO dari ${nomorPr}` : "Buat pesanan pembelian")} size="xl" testId="po-create-modal">
      <POCreateForm
        formData={formData} setFormData={setFormData} newItem={newItem} setNewItem={setNewItem} products={products} onProductPicked={ingatBarang} stage={stage}
        suppliers={suppliers} terms={terms} pt={pt} terbuka={terbuka} onPenuhi={penuhi} pemasokTetap={pemasokTetap} tombol={tombol}
        submitting={menyimpan} error={error} onSubmit={simpan} onCancel={onClose} onAddItem={tambah}
        onRemoveItem={(k) => setFormData({ ...formData, items: formData.items.filter((_, i) => i !== k) })} buyerSlot={typeof buyerSlot === "function" ? buyerSlot(formData) : buyerSlot}
        alasan={<>
          {asalPr.length > 0 && <AlasanPemasok prs={asalPr} value={alasanPemasok} onChange={setAlasanPemasok} testId="po-supplier-reason-pr" />}
          <AlasanPO alasan={alasan} testId="po" />
        </>} />
    </FormModal>
  );
}
