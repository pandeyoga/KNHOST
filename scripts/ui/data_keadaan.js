/**
 * data_keadaan.js — siapkan basis data UJI untuk mengukur tampilan pada tiga keadaan (INV-UI-19): kosong, contoh, banyak.
 *
 *   docker exec -i kn-mongo mongosh --quiet --eval 'var DB="uji_pg4", MODE="kosong"' --file /dev/stdin < scripts/ui/data_keadaan.js
 *
 * MODE  "kosong"  hanya pengguna, PT, gudang, izin, dan pengaturan yang tersisa (server yang baru dipasang)
 *       "banyak"  tiap daftar menjadi 80 baris, tiap dokumen terbaru 60 baris barang, dan satu artikel 60 varian
 *       "contoh"  = data acuan apa adanya, tidak perlu skrip ini
 * Hanya mau berjalan pada basis data bernama `uji_*`. Sesudah selesai, buang basis datanya dan salin ulang dari data acuan.
 */
/* global DB, MODE, db, EJSON, print, quit */
if (typeof DB !== "string" || !/^uji_\w+$/.test(DB)) { print("DB harus basis data uji (nama berawalan uji_)."); quit(1); }
const d = db.getSiblingDB(DB);
const daftarKoleksi = d.getCollectionNames().filter((c) => !c.startsWith("system."));

if (MODE === "kosong") {
  const TETAP = new Set(("amendment_reasons approval_policies approval_rules bank_statement_formats business_entities complaint_reasons config_values design_categories "
    + "doc_number_formats document_templates expense_categories gl_account_mappings gl_accounts hr_pay_components hr_shifts incentive_components integration_settings "
    + "md_fabric_types md_grades migrations number_sequences payment_methods payment_terms pdf_templates permission_settings process_stages product_categories "
    + "product_lines sample_types system_settings uoms uom_conversion_rules users wa_auto_rules warehouse_sites warehouses sessions").split(" "));
  let n = 0;
  for (const c of daftarKoleksi) if (!TETAP.has(c)) n += d[c].deleteMany({}).deletedCount;
  print(`kosong: ${n} baris dihapus dari ${DB}`);
} else if (MODE === "banyak") {
  const salin = (o) => EJSON.parse(EJSON.stringify(o));
  // Bukan daftar (buku gerak, jejak, kunci) atau jumlahnya memang bukan milik daftar yang dilihat orang.
  const LEWATI = /^(inventory_(rolls|movements|lots|balances)|hr_attendance|hr_payslips|audit_logs|sys_|config_values|number_sequences|permission_settings|period_closings|tax_period_locks|migrations|turn_marks|idempotency|ai_|fact_|business_entities|integration_settings|system_settings|cash_count_urutan|uang_muka|gl_account|notifications|journal_entries|products|uoms|entity_prices|warehouse_sites|supplier_contracts|sessions)/;
  let jumlah = 0; const gagal = {};
  for (const c of daftarKoleksi) {
    const n = LEWATI.test(c) ? 0 : d[c].countDocuments();
    if (!n || n >= 80) continue;
    const unik = d[c].getIndexes().filter((i) => i.unique).flatMap((i) => Object.keys(i.key)).filter((k) => !k.includes(".") && k !== "_id" && !/entity_id|status|kind|type$/.test(k));
    const asal = d[c].find().toArray(), baru = [];
    for (let i = 0; asal.length + baru.length < 80; i += 1) {
      const o = salin(asal[i % asal.length]); delete o._id;
      if (typeof o.id === "string") o.id += `_b${i}`;
      for (const k of new Set([...unik, "number", "code", "sku", "name", "title", "kode", "nama", "plate_number", "username"])) if (k !== "id" && typeof o[k] === "string") o[k] += `-${i + 1}`;
      if (typeof o.email === "string") o.email = `b${i}.${o.email}`;
      baru.push(o);
    }
    try { d[c].insertMany(baru, { ordered: false }); jumlah += baru.length; } catch (e) { gagal[c] = String(e.message).slice(0, 80); }
  }
  // Dokumen terbaru tiap jenis: 60 baris barang.
  for (const c of ("sales_orders purchase_orders goods_receipts vendor_bills warehouse_transfers rfqs purchase_requisitions sales_returns shipments logistics_deliveries makloon_orders "
    + "contra_bons inspections special_orders mfg_work_orders interco_transactions repair_orders design_requests md_samples customers suppliers").split(" ")) {
    for (const o of d[c].find().sort({ created_at: -1 }).limit(4).toArray()) {
      const set = {};
      for (const [k, v] of Object.entries(o)) {
        if (!Array.isArray(v) || !v.length || v.length >= 60 || typeof v[0] !== "object" || !/items|lines|rolls|bills|contacts|addresses|rounds|variants/.test(k)) continue;
        set[k] = Array.from({ length: 60 }, (_, i) => { const x = salin(v[i % v.length]); if (i >= v.length && typeof x.id === "string") x.id += `_b${i}`; return x; });
      }
      if (Object.keys(set).length) d[c].updateOne({ _id: o._id }, { $set: set });
    }
  }
  // Satu artikel 60 varian.
  const [t] = d.products.aggregate([{ $match: { template_id: { $ne: null } } }, { $group: { _id: "$template_id", n: { $sum: 1 } } }, { $sort: { n: -1 } }, { $limit: 1 }]).toArray();
  if (t) {
    const v = d.products.find({ template_id: t._id }).toArray(), baru = [];
    for (let i = 0; v.length + baru.length < 60; i += 1) {
      const o = salin(v[i % v.length]); delete o._id; delete o.kode_lama;
      Object.assign(o, { id: `${o.id}_v${i}`, sku: `${o.sku}-V${i}`, variant_key: `${o.variant_key || ""}|v${i}`, name: `${o.name} ${i}`, color_name: `${o.color_name || "WARNA"} ${i}` });
      baru.push(o);
    }
    try { if (baru.length) d.products.insertMany(baru, { ordered: false }); } catch (e) { gagal.products = String(e.message).slice(0, 80); }
  }
  print(`banyak: ${jumlah} salinan di ${DB}${Object.keys(gagal).length ? `; tidak tersalin: ${JSON.stringify(gagal)}` : ""}`);
} else { print('MODE harus "kosong" atau "banyak".'); quit(1); }
