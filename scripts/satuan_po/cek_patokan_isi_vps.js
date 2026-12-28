// PP-11 — KUERI BACA SAJA (mongosh), untuk diperiksa pemilik. Tidak menulis apa pun.
//
// PO lama yang isi satuannya TIDAK BISA DIKETAHUI: barisnya memakai satuan lain dari satuan dasar barangnya (mis. roll untuk barang yard), isi satuannya
// tidak tercatat di baris itu, tidak ditulis pembuatnya, dan belum pernah ada penerimaan yang mencatatnya. Baris seperti ini dibaca dengan isi yang
// tertulis di data barang hari ini, jadi JANGAN mengganti isi satuan barangnya sebelum PO-nya selesai; atau buka PO-nya, Ubah, lalu simpan supaya isi
// hari ini tercatat di barisnya. Aturannya sama dengan `backend/services/uom_service.py:berpatokan`.
//
// Pakai:  mongosh "$MONGO_URL/$DB_NAME" --quiet scripts/satuan_po/cek_patokan_isi_vps.js
const baku = (u) => { const x = String(u || "").trim().toLowerCase(); return { m: "meter", mtr: "meter", yd: "yard", yds: "yard", rol: "roll", rolls: "roll", bal: "ball", bale: "ball", kilogram: "kg" }[x] || x; };
const angka = (v) => Number(v || 0);
const BERAT = ["kg", "gram", "ton"], PANJANG = ["meter", "yard", "cm", "inci", "inch"];   // yard ke meter tetap di mana pun, bukan isi barangnya
const hasil = [];
db.purchase_orders.find({ status: { $nin: ["draft", "cancelled", "rejected", "closed"] } }, { _id: 0, id: 1, po_number: 1, status: 1, entity_id: 1, supplier_name: 1, created_at: 1, items: 1 }).forEach((po) => {
  (po.items || []).forEach((b) => {
    const barang = db.products.findOne({ id: b.product_id }, { _id: 0, base_unit: 1, uom_conversions: 1, name: 1 }) || {};
    const satuan = baku(b.unit), dasar = baku(barang.base_unit || b.base_unit);
    if (!satuan || !dasar || satuan === dasar || BERAT.includes(satuan) || (PANJANG.includes(satuan) && PANJANG.includes(dasar)) || angka(b.quantity_base) > 0) return;
    if (angka(b.unit_factor) > 0 && baku(b.unit_factor_to) === dasar) return;
    const terima = db.wms_tasks.find({ po_id: po.id, product_id: b.product_id }, { _id: 0, id: 1, unit: 1, received_qty: 1, uom_trail: 1 }).toArray();
    const tahu = terima.some((t) => { const j = t.uom_trail || {};
      return (baku(j.doc_uom) === satuan && baku(j.base_uom) === dasar && angka(j.factor) > 0)
        || (baku(t.unit) === satuan && angka(t.received_qty) > 0 && db.inventory_rolls.countDocuments({ grn_task_id: t.id, length_initial: { $gt: 0 } }) > 0); });
    if (tahu) return;
    const c = (barang.uom_conversions || []).find((x) => [baku(x.from_unit), baku(x.to_unit)].sort().join() === [satuan, dasar].sort().join()) || {};
    hasil.push({ po: po.po_number || po.id, status: po.status, pt: po.entity_id, pemasok: po.supplier_name || "", tanggal: String(po.created_at || "").slice(0, 10), barang: b.product_name || barang.name || b.product_id,
      jumlah: angka(b.quantity), satuan, satuan_dasar: dasar, sudah_diterima: angka(b.received_qty), isi_hari_ini: angka(c.factor) || null });
  });
});
printjson({ baris_tanpa_patokan: hasil.length, po: new Set(hasil.map((x) => x.po)).size, daftar: hasil });
