// PP-12 — KUERI BACA SAJA (mongosh): tagihan dan retur pembelian yang pemasoknya beda dengan pemasok PO-nya, untuk diperiksa pemilik.
// Tidak menulis apa pun. Asalnya: pemasok PO diganti sesudah tagihan atau returnya dicatat (sejak PP-12 tidak bisa lagi).
// Aturan membandingkannya sama dengan `backend/services/isi_tagihan.py:beda_pemasok`: id-nya; dokumen lama tanpa id dibandingkan namanya.
//
// Pakai:  mongosh "$MONGO_URL/$DB_NAME" --quiet scripts/tagihan_pemasok/cek_pemasok_tagihan_vps.js
//
// Keluaran per dokumen: nomor, status, nilai, sudah dibayar, kontrabonnya, PO-nya, pemasok di dokumen, pemasok di PO, dan kapan pemasok PO itu
// diganti. Yang masih draf atau menunggu tinggal dibatalkan atau ditolak lalu dicatat lagi dari PO-nya; yang sudah menjadi hutang (posted, paid)
// diputus pemilik satu per satu.
const kunciNama = (n) => String(n || "").toUpperCase().replace(/[^\p{L}\p{N}]+/gu, "");
const beda = (d, p) => (d.supplier_id && p.supplier_id ? d.supplier_id !== p.supplier_id : kunciNama(d.supplier_name) !== kunciNama(p.supplier_name));
const nilai = (d) => { for (const k of ["grand_total", "total_amount"]) if (d[k] !== undefined && d[k] !== null && d[k] !== "") return Number(d[k]); return 0; };
const diganti = (p) => (p.amendments || []).filter((a) => (a.changes || []).some((c) => c.field === "supplier"))
  .map((a) => String(a.amended_at || "").slice(0, 10)).join(", ");
const PO = { _id: 0, id: 1, po_number: 1, supplier_id: 1, supplier_name: 1, amendments: 1 };
const DOK = { _id: 0, id: 1, bill_number: 1, supplier_invoice_no: 1, number: 1, debit_note_number: 1, status: 1, entity_id: 1, supplier_id: 1, supplier_name: 1, po_id: 1, po_ids: 1,
  "items.po_id": 1, grand_total: 1, total_amount: 1, amount_paid: 1 };
const hasil = [];
const periksa = (jenis, d, poIds) => {
  db.purchase_orders.find({ id: { $in: poIds } }, PO).forEach((p) => {
    if (!beda(d, p)) return;
    const kb = jenis === "tagihan" ? db.contra_bons.find({ "bills.bill_id": d.id, status: { $ne: "cancelled" } }, { _id: 0, number: 1 }).toArray().map((x) => x.number).join(", ") : "";
    hasil.push({ jenis, nomor: d.bill_number || d.number || d.id, faktur: d.supplier_invoice_no || d.debit_note_number || "", status: d.status, pt: d.entity_id, nilai: nilai(d),
      dibayar: Number(d.amount_paid || 0), kontrabon: kb, po: p.po_number, pemasok_dokumen: d.supplier_name || d.supplier_id || "", pemasok_po: p.supplier_name || p.supplier_id || "",
      pemasok_po_diganti: diganti(p) });
  });
};
db.vendor_bills.find({ status: { $ne: "cancelled" }, $or: [{ po_id: { $nin: ["", null] } }, { "po_ids.0": { $exists: true } }] }, DOK).forEach((d) =>
  periksa("tagihan", d, [...new Set([d.po_id, ...(d.po_ids || []), ...(d.items || []).map((i) => i.po_id)].filter(Boolean))]));
db.purchase_returns.find({ status: { $nin: ["rejected", "cancelled"] }, reversed: { $ne: true }, po_id: { $nin: ["", null] } }, DOK).forEach((d) => periksa("retur", d, [d.po_id]));
printjson({ jumlah: hasil.length, sudah_menjadi_hutang: hasil.filter((h) => h.jenis === "tagihan" && ["posted", "paid"].includes(h.status)).length, baris: hasil });
print("Kueri baca saja: tidak ada yang ditulis.");
