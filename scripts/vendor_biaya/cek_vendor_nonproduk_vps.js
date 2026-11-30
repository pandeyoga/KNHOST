// G5-B (F10; rancangan vendor biaya §6) — KUERI BACA SAJA (mongosh) pendamping `usulan_jenis_vendor.py` untuk VPS.
// Tidak menulis apa pun. Menjalankannya dan tindak lanjutnya (ubah jenis lewat `terapkan_jenis_vendor.py --apply`) adalah
// keputusan pemilik (titik henti H3). Pola `cek_kas4_vps.js` (Kas & Bank 4).
//
// Pakai:  mongosh "$MONGO_URL/$DB_NAME" --quiet scripts/vendor_biaya/cek_vendor_nonproduk_vps.js
//
// Keluaran per pemasok produk: tanda produk (PO, tagihan ber-PO), tanda biaya (tagihan kampanye, kata kunci nama),
// sisa hutang terbuka, uang muka pemasok terbuka (UMP dibayar), usulan kasar. Usulan final tetap dari skrip Python
// (penahan lengkap & buku pembantu uang muka per PT).
const KATA = ["atk", "alat tulis", "sewa", "listrik", "pln", "pdam", "kurir", "ekspedisi", "jne", "tiki", "iklan",
  "cetak", "percetakan", "jasa", "konsultan", "kebersihan", "keamanan", "internet", "telepon", "asuransi", "notaris"];
const hasil = [];
db.suppliers.find({ vendor_kind: { $ne: "non_produk" }, partner_kind: { $ne: "entity" } },
  { _id: 0, id: 1, code: 1, name: 1, goods_type: 1, entity_id: 1 }).forEach((s) => {
  const teks = `${s.name || ""} ${s.goods_type || ""}`.toLowerCase();
  const kata = KATA.filter((k) => teks.includes(k));
  const po = db.purchase_orders.countDocuments({ supplier_id: s.id });
  const tagPo = db.vendor_bills.countDocuments({ supplier_id: s.id, po_id: { $nin: ["", null] } });
  const kampanye = db.vendor_bills.countDocuments({ supplier_id: s.id, bill_type: "campaign_expense" });
  let sisa = 0;
  db.vendor_bills.find({ supplier_id: s.id, status: "posted" }, { grand_total: 1, amount_paid: 1 }).forEach((b) => {
    sisa += Math.max(0, (b.grand_total || 0) - (b.amount_paid || 0));
  });
  const ump = db.supplier_prepayments.countDocuments({ pihak_id: s.id, status: { $in: ["submitted", "approved", "paid"] } });
  const biaya = kata.length + kampanye;
  const produk = po + tagPo;
  const usulan = biaya && !produk ? "non_produk" : (biaya && produk ? "periksa" : "tetap_produk");
  if (usulan !== "tetap_produk") {
    hasil.push({ kode: s.code, nama: s.name, entity_id: s.entity_id, po, tagihan_po: tagPo, kampanye,
      kata: kata.join(","), sisa_hutang: Math.round(sisa), uang_muka_ump: ump, usulan });
  }
});
printjson({ jumlah: hasil.length, baris: hasil });
print("Kueri baca saja — tidak ada yang ditulis.");
