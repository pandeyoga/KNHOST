// PP-08, PP-10 — KUERI BACA SAJA (mongosh), dijalankan pemilik SEBELUM versi ini dipasang. Tidak menulis apa pun.
//
// 1. HARGA YANG BERUBAH (`harga`): barang yang sesudah dipasang memakai harga lain, karena dua harga sama-sama masih berlaku pada hari yang sama. Dulu yang
//    menang jam mulainya, sesudahnya yang ditetapkan paling akhir (`services/harga_masa.py:peringkat`). Yang tidak dimaksud: nonaktifkan yang salah.
// 2. TERMIN YANG BERUBAH (`termin`): toko yang kartunya menulis cara bayar lain dari termin bawaan PT-nya. Dulu pesanannya memakai termin bawaan PT, sesudahnya
//    memakai kartunya. Pesanan yang sudah ada tidak berubah. `belum_ada_termin` = kartunya tidak cocok dengan termin mana pun; tetap memakai bawaan PT.
//
// Pakai:  mongosh "$MONGO_URL/$DB_NAME" --quiet scripts/harga_jual/cek_harga_termin_vps.js
const kini = new Date().toISOString();
const wib = (s) => (/T(00:00:00|23:59:59)\+00:00$/.test(s) ? s.slice(0, 10) : s ? new Date(new Date(s).getTime() + 7 * 3600e3).toISOString().slice(0, 10) : "");
const jalan = (r) => (!r.valid_from || wib(r.valid_from) <= wib(kini)) && (!r.valid_until || (/T23:59:59\+00:00$/.test(r.valid_until) ? r.valid_until.slice(0, 10) >= wib(kini) : r.valid_until > kini));
const lebih = (a, b) => { for (let i = 0; i < a.length; i += 1) if (a[i] !== b[i]) return a[i] > b[i]; return false; };
const pilih = (rs, urut) => rs.reduce((m, r) => (!m || lebih(urut(r), urut(m)) ? r : m), null);
const harga = [];
["entity_prices", "customer_prices"].forEach((k) => {
  const per = {};
  db[k].find({ status: "active" }, { _id: 0 }).forEach((r) => { if (r.is_listed !== false && jalan(r)) (per[`${r.entity_id}|${r.customer_id || ""}|${r.product_id}`] ||= []).push(r); });
  Object.values(per).filter((rs) => rs.length > 1).forEach((rs) => {
    const dulu = pilih(rs, (r) => [r.valid_from || "", r.created_at || "", r.id || ""]);
    const nanti = pilih(rs, (r) => [wib(r.valid_from || ""), r.approved_at || r.created_at || "", r.id || ""]);
    if (dulu.sell_price !== nanti.sell_price) harga.push({ daftar: k === "entity_prices" ? "Harga per PT" : "Harga per Pelanggan", pt: dulu.entity_id, toko: dulu.customer_name || dulu.customer_id || "",
      kode: dulu.sku || dulu.product_id, barang: dulu.product_name || "", sekarang: dulu.sell_price, sesudah_dipasang: nanti.sell_price, ditetapkan: String(nanti.approved_at || nanti.created_at || "").slice(0, 10), oleh: nanti.created_by || "" });
  });
});
const termin = db.payment_terms.find({ active: { $ne: false } }, { _id: 0, code: 1, type: 1, net_days: 1, dp_percent: 1, installment_count: 1, entity_id: 1 }).toArray();
const bawaanPt = {};
db.system_settings.find({ "finance.default_payment_term_code": { $nin: [null, ""] } }).forEach((s) => { bawaanPt[s.scope] = s.finance.default_payment_term_code; });
const ubah = [];
db.customers.find({ status: { $ne: "inactive" }, "payment_profile.default_method": { $nin: [null, ""] } }, { _id: 0, id: 1, name: 1, code: 1, entity_id: 1, payment_profile: 1 }).forEach((c) => {
  const p = c.payment_profile, cara = String(p.default_method).toLowerCase(), milik = termin.filter((t) => ["", "all", c.entity_id].includes(t.entity_id || ""));
  const cocok = milik.filter((t) => (["tunai", "cash"].includes(cara) ? t.type === "cash" : cara === "tempo" ? t.type === "credit" && Number(t.net_days || 0) === Number(p.term_days || 0)
    : cara === "dp" ? t.type === "dp" && Number(t.dp_percent || 0) === Number(p.dp_percent || 0) : t.type === "installment" && Number(t.installment_count || 0) === Number(p.installment_count || 0)));
  const kini1 = bawaanPt[c.entity_id] || bawaanPt.global || "NET30", nanti = cocok[0]?.code || "";
  if (nanti !== kini1) ubah.push({ toko: c.name, kode: c.code || c.id, pt: c.entity_id, kartu: [cara, cara === "tempo" ? `${p.term_days} hari` : "", cara === "dp" ? `${p.dp_percent}%` : ""].filter(Boolean).join(" "),
    termin_dulu: kini1, termin_nanti: nanti || kini1, belum_ada_termin: !nanti });
});
printjson({ harga_berubah: harga.length, harga, termin_berubah: ubah.filter((x) => !x.belum_ada_termin).length, belum_ada_termin: ubah.filter((x) => x.belum_ada_termin).length, termin: ubah });
