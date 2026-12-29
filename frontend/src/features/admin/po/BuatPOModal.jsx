/**
 * BuatPOModal — jendela Buat PO, satu untuk semua pintu (PP-07, A19): PO yang diketik, dari permintaan (dipilih barisnya atau digabung), dan draf
 * Tanya KN. Isinya sudah terisi dari asalnya; orangnya memeriksa lalu menyimpan.
 *
 * `prs` = permintaan yang dipenuhi (`pilih` = nomor baris per permintaan) · `awal` = isi lain · `kirim(isi)` = pengganti simpan (kartu Tanya KN menyetujui
 * kartunya sendiri) · `galatAwal` = penolakan yang membuka form ini lagi · `onSaved(po, hasil)`.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { parseDecimal } from "../../../utils/decimalInput";
import useAcuan from "../../../hooks/useAcuan";
import useIntentKey from "../../../hooks/useIntentKey";
import { useBarangDikenal } from "../../../hooks/useKatalog";
import { tunjukIsian } from "../../../hooks/useFocusDoc";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import { AlasanPO, useAlasanPO } from "../../purchasing/AlasanLebih";
import { AlasanPemasok } from "../../purchasing/PemasokPesananKhusus";
import POCreateForm from "./POCreateForm";
import { adaHarga, cariHarga, cariPajak, dasarPpn, PAJAK_KOSONG, pasangHarga } from "./hargaBeli";
import { dariPermintaan, formKosong, gabungPermintaan, kirimanPO } from "./isiPO";

const BARIS_KOSONG = { product_id: "", quantity: 0, unit: "", price: "", discount_percent: 0, expected_grade: "", qty_rolls: "", unit_factor: "" };

export default function BuatPOModal({ user, selectedEntity = "", prs = null, pilih = null, awal = null, stage = "", kirim = null, judul = "", tombol = "Simpan PO", buyerSlot = null,
  pemasokTetap = false, pemasokAwal = null, galatAwal = null, onClose, onSaved }) {
  const pt = prs?.[0]?.entity_id || selectedEntity;
  const [formData, setFormData] = useState(() => (prs ? { ...dariPermintaan(prs, pilih || {}), ...(pemasokAwal ? { supplier_id: pemasokAwal.id, supplier_name: pemasokAwal.name } : {}) } : { ...formKosong(), created_by: user?.name || "", ...(awal || {}) }));
  const [asalPr, setAsalPr] = useState(prs || []);
  const [newItem, setNewItem] = useState(BARIS_KOSONG);
  const acuan = useAcuan({ suppliers: ["/suppliers", "Daftar pemasok"], terms: ["/payment-terms", "Daftar termin bayar", (d) => (Array.isArray(d) ? d.filter((t) => t.active !== false) : [])] });
  const { suppliers, terms } = acuan.isi;
  const [error, setError] = useState("");
  const [menyimpan, setMenyimpan] = useState(false);
  const [alasanPemasok, setAlasanPemasok] = useState("");
  const alasan = useAlasanPO();   // melebihi permintaan atau kebutuhan pesanan khusus, dan pemasok yang bukan pemenang sample
  const niat = useIntentKey("po");   // tekan lagi sesudah jaringan putus = PO yang sama
  const [products, ingatBarang] = useBarangDikenal([newItem.product_id, ...(formData.items || []).map((i) => i.product_id)]);

  // Dibuka lagi karena server meminta alasan: isian alasannya langsung tampil.
  useEffect(() => { if (galatAwal) setError(alasan.galat(galatAwal, "PO belum tersimpan.")); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  // PPN yang belum dipilih orang mengikuti status pajak pemasoknya (server memakai aturan yang sama saat menyimpan).
  const [pajak, setPajak] = useState(PAJAK_KOSONG);
  useEffect(() => {
    let hidup = true;
    setPajak(PAJAK_KOSONG);
    cariPajak({ pemasok: formData.supplier_id, pt }).then((p) => { if (hidup) setPajak(p); });
    return () => { hidup = false; };
  }, [formData.supplier_id, pt]);
  const pajakForm = formData.tax_mode || pajak.tax_mode;

  // Harga baris yang belum diketik orang dicari dari pemasoknya, beserta diskon dan dasar PPN-nya: saat form dibuka, pemasok, satuan, jumlah,
  // atau pilihan PPN-nya diganti. Satu PO satu dasar PPN, jadi harga yang dasarnya lain diminta lagi di dasar form ini.
  const pilihPpn = pajakForm === "non_ppn" ? false : formData.ppnDipilih ? formData.price_includes_ppn : null;
  const kunciHarga = JSON.stringify([formData.supplier_id, pilihPpn, (formData.items || []).filter((i) => !i.diketik).map((i) => [i.product_id, i.unit, parseDecimal(i.quantity) || 0])]);
  const selainJumlah = JSON.stringify([formData.supplier_id, pilihPpn, (formData.items || []).filter((i) => !i.diketik).map((i) => [i.product_id, i.unit])]);
  const terakhir = useRef(""), formKini = useRef(formData);
  formKini.current = formData;
  useEffect(() => {
    const cari = (formData.items || []).filter((i) => !i.diketik);
    if (!formData.supplier_id || !cari.length) return undefined;
    let hidup = true;
    const ambil = (baris, termasukPpn) => Promise.all(baris.map((i) => cariHarga({ pemasok: formData.supplier_id, barang: i.product_id, jumlah: parseDecimal(i.quantity), satuan: i.unit, pt, perkiraan: i.perkiraan, termasukPpn })
      .then((h) => [i.product_id, h]).catch(() => [i.product_id, null])));
    const jalan = async () => {
      const per = Object.fromEntries(await ambil(cari, pilihPpn));
      const ppn = dasarPpn({ ...formKini.current, tax_mode: pajakForm }, Object.values(per));
      const beda = cari.filter((i) => adaHarga(per[i.product_id]?.price) && typeof ppn === "boolean" && per[i.product_id].price_includes_ppn !== ppn);
      if (hidup && beda.length) Object.assign(per, Object.fromEntries(await ambil(beda, ppn)));
      if (!hidup) return;
      setFormData((f) => ({ ...f, price_includes_ppn: ppn, items: f.items.map((i) => pasangHarga(i, per[i.product_id] || undefined)) }));
    };
    // Jumlah yang sedang diketik ditunggu selesai dulu: harganya bisa bertingkat menurut jumlah.
    const t = terakhir.current === selainJumlah ? setTimeout(jalan, 300) : (jalan(), 0);
    terakhir.current = selainJumlah;
    return () => { hidup = false; clearTimeout(t); };
  }, [kunciHarga]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Grade baris yang belum disebut mengikuti barangnya, sama dengan bawaan form.
  useEffect(() => {
    if (!products.length) return;
    setFormData((f) => (f.items.some((i) => !i.expected_grade && products.some((p) => p.id === i.product_id && (p.default_grade || p.grade)))
      ? { ...f, items: f.items.map((i) => { const p = products.find((x) => x.id === i.product_id); return i.expected_grade ? i : { ...i, expected_grade: p?.default_grade || p?.grade || "" }; }) } : f));
  }, [products]);

  /** Yang belum lengkap: disebut, dan isiannya digulirkan ke pandangan. */
  const kurang = (pesan, testId) => { setError(pesan); setTimeout(() => tunjukIsian(testId), 0); };

  const tambah = () => {
    if (!newItem.product_id) { kurang("Pilih barangnya dulu.", "item-product-select"); return; }
    if (!(parseDecimal(newItem.quantity) > 0)) { kurang("Isi jumlah barangnya.", "item-qty-input"); return; }
    if (formData.items.some((i) => i.product_id === newItem.product_id)) { kurang("Barang itu sudah ada di daftar. Ubah jumlahnya di barisnya.", `po-item-qty-input-${formData.items.findIndex((i) => i.product_id === newItem.product_id)}`); return; }
    if (!newItem.expected_grade) { kurang("Pilih grade yang dipesan.", "item-expected-grade-select"); return; }   // Fase A · D-19 — server juga menolak
    if (!adaHarga(newItem.price)) { kurang(newItem.asal?.note || "Harga dari pemasok ini belum ada. Isi harganya dulu.", "item-price-input"); return; }
    setError("");
    const p = products.find((x) => x.id === newItem.product_id);
    setFormData({ ...formData, ...(formData.price_includes_ppn === null && typeof newItem.asal?.price_includes_ppn === "boolean" ? { price_includes_ppn: newItem.diketik ? newItem.asal.ppn_default ?? null : newItem.asal.price_includes_ppn } : {}),
      items: [...formData.items, { ...newItem, unit: newItem.unit || p?.base_unit || "", sku: p?.sku, name: p?.name, discount_percent: Number(newItem.discount_percent) || 0,
        // FASE U — kosong berarti "tidak menyebut jumlah roll" (null), BUKAN 0 roll.
        qty_rolls: newItem.qty_rolls === "" || newItem.qty_rolls == null ? null : Math.max(0, parseInt(newItem.qty_rolls, 10) || 0),
        unit_factor: newItem.unit_factor ? parseDecimal(newItem.unit_factor) : null, unit_factor_to: newItem.unit_factor ? (p?.base_unit || "yard") : "" }] });
    setNewItem(BARIS_KOSONG);
  };

  /** "Penuhi permintaan itu": barang permintaannya ditambahkan ke isi form, supaya PO-nya mengurangi permintaan yang sama. */
  const penuhi = async (terbuka) => {
    const nomor = [...new Set(terbuka.map((t) => t.id))];
    try {
      const dok = (await Promise.all(nomor.map((id) => axios.get(`${API}/purchase-requisitions/${id}`)))).map((r) => r.data);
      const isi = dariPermintaan(dok, Object.fromEntries(nomor.map((id) => [id, terbuka.filter((t) => t.id === id).map((t) => t.line_no)])));
      setAsalPr([...asalPr, ...dok]); setError("");
      // Barang yang sedang diisi dan memang diminta: jumlah dan harga ketikannya ikut ke barisnya.
      const ikut = isi.items.some((i) => i.product_id === newItem.product_id) && parseDecimal(newItem.quantity) > 0;
      const p = products.find((x) => x.id === newItem.product_id);
      if (isi.items.some((i) => i.product_id === newItem.product_id)) setNewItem(BARIS_KOSONG);
      setFormData((f) => gabungPermintaan(ikut ? { ...f, items: [...f.items, { ...newItem, unit: newItem.unit || p?.base_unit || "", sku: p?.sku, name: p?.name, qty_rolls: parseInt(newItem.qty_rolls, 10) || null,
        unit_factor: newItem.unit_factor ? parseDecimal(newItem.unit_factor) : null, unit_factor_to: newItem.unit_factor ? (p?.base_unit || "yard") : "" }] } : f, isi));
    } catch { setError("Permintaannya belum bisa dibuka. Coba lagi."); }
  };

  const simpan = async () => {
    if (!formData.supplier_id && !formData.supplier_name) { kurang("Pilih pemasoknya dulu.", "supplier-master-select"); return; }
    if (!formData.ship_to_site_id) { kurang("Pilih lokasi kirimnya dulu.", "po-ship-to-site"); return; }   // P9 — gudang penerimaan diturunkan server
    if (!formData.items.length) { kurang("Tambahkan paling sedikit satu barang.", "item-product-select"); return; }
    const nama = (i) => i.name || i.sku || "barangnya";
    const cek = (syarat) => formData.items.findIndex((i) => !syarat(i));
    const tanpaJumlah = cek((i) => parseDecimal(i.quantity) > 0), tanpaHarga = cek((i) => adaHarga(i.price));
    if (tanpaJumlah >= 0) { kurang(`Isi jumlah ${nama(formData.items[tanpaJumlah])}, atau hapus barisnya.`, `po-item-qty-input-${tanpaJumlah}`); return; }
    if (tanpaHarga >= 0) { kurang(formData.items[tanpaHarga].asal?.note || `Isi dulu harga ${nama(formData.items[tanpaHarga])}.`, `po-item-price-${tanpaHarga}`); return; }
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

  const terbuka = useMemo(() => [...(newItem.asal?.open_requests || []), ...formData.items.flatMap((i) => i.asal?.open_requests || [])]
    .filter((t, k, semua) => semua.findIndex((x) => x.id === t.id && x.line_no === t.line_no) === k   // yang sudah dipenuhi PO ini tidak disebut lagi
      && !formData.items.some((i) => (i.pr || []).some((p) => p.pr_id === t.id && p.line_no === t.line_no))), [formData, newItem]);
  const nomorPr = (formData.permintaan || []).map((p) => p.number).join(", ");
  return (
    <FormModal open onClose={onClose} title={judul || (nomorPr ? `Buat PO dari ${nomorPr}` : "Buat pesanan pembelian")} size="xl" testId="po-create-modal">
      <ErrorNotice message={acuan.galat} onRetry={acuan.muat} testId="po-acuan-galat" />
      <POCreateForm
        formData={formData} setFormData={setFormData} newItem={newItem} setNewItem={setNewItem} products={products} onProductPicked={ingatBarang} stage={stage}
        suppliers={suppliers} terms={terms} pt={pt} pajak={pajak} terbuka={terbuka} onPenuhi={penuhi} pemasokTetap={pemasokTetap} tombol={tombol}
        submitting={menyimpan} error={error} onSubmit={simpan} onCancel={onClose} onAddItem={tambah}
        onRemoveItem={(k) => setFormData({ ...formData, items: formData.items.filter((_, i) => i !== k) })} buyerSlot={typeof buyerSlot === "function" ? buyerSlot(formData) : buyerSlot}
        alasan={<>
          {asalPr.length > 0 && <AlasanPemasok prs={asalPr} value={alasanPemasok} onChange={setAlasanPemasok} testId="po-supplier-reason-pr" />}
          <AlasanPO alasan={alasan} testId="po" />
        </>} />
    </FormModal>
  );
}
