// Persiapan data latihan agen C (S3 harga khusus · S6 menagih) — lewat API resmi, aman dijalankan ulang.
//
//   node docs/pelatihan/2026-12-17_sales/uji/siapkan_c.js
//
// Membuat (bila belum ada) toko latihan PT Sukacita berawalan "Latihan C · " — nama toko ≠ nama PIC, pemegang = sales@
// (Ayu), alamat utama tervalidasi (kode pos), termin tempo:
//   • Toko Kain Permata   (PIC Ibu Lestari Handayani) : tempo 30 hari → S3 harga khusus.
//   • Toko Tekstil Berkah (PIC Pak Rudi Hartono)      : tempo 14 hari → S6 menagih (SO terkirim disiapkan skrip S6).
// Produk latihan: HANAMI 12986 COKSU A (≥ 4 roll bebas grade A di gudang Jakarta). Pengaturan global TIDAK diubah.
// Ringkasan ditulis ke `uji/hasil/siapkan_c.json`.
const fs = require("fs");
const path = require("path");
const { api, assert, rp } = require("./lib");
const { KSC, TOKO, custByName, userId, produk } = require("./lib_c");

async function lokasi(adm, kodePos) {
  const h = (await adm.get(`/wilayah/postal-code/${kodePos}`))[0];
  assert(h, `kode pos ${kodePos} tidak dikenal`);
  return { country: "Indonesia", country_code: "ID", province: h.province, province_code: h.province_code, city: h.city,
    city_code: h.city_code, district: h.district, district_code: h.district_code, postal_code: kodePos };
}

async function pastikanToko(adm, mgr, t, salesId) {
  let c = custByName(t.nama);
  const catatan = [];
  if (!c) {
    const loc = await lokasi(adm, t.pos);
    await adm.post("/customers", {
      name: t.nama, pic_name: t.pic, phone: t.hp, address: t.alamat, ...loc, segment: "Wholesale",
      assigned_sales_id: salesId, entity_id: KSC,
      payment_profile: { allowed_methods: ["tunai", "tempo"], default_method: "tempo", term_days: t.term, dp_percent: 0,
        installment_count: 0, installment_interval_days: 30 },
      alasan_kembar: "Toko latihan pelatihan Sales agen C" }, KSC);
    catatan.push("dibuat");
    c = custByName(t.nama);
  }
  if (c.assigned_sales_id !== salesId) {
    await mgr.post(`/customers/${c.id}/reassign`, { assigned_sales_id: salesId, reason: "Latihan C: toko latihan dipegang Ayu (sales@)" }, KSC);
    catatan.push("dipindah ke sales@");
    c = custByName(t.nama);
  }
  return { id: c.id, kode: c.code, nama: c.name, pic: c.pic_name, pemegang: c.assigned_sales_id,
    alamat: ((c.addresses || [])[0] || {}).address || "", catatan: catatan.join(", ") || "sudah ada" };
}

async function siapkan() {
  const adm = await api("admin");
  const mgr = await api("manager");
  const salesId = userId("sales");
  assert(salesId, "akun sales@ tidak ada");
  const out = { at: new Date().toISOString(), pt: KSC, sales: { email: "sales@kainnusantara.id", id: salesId }, toko: {} };
  for (const [k, t] of Object.entries(TOKO)) out.toko[k] = await pastikanToko(adm, mgr, t, salesId);
  const p = produk();
  out.produk = { id: p.id, name: p.name, sku: p.sku, harga: p.harga, base_unit: p.base_unit, roll_bebas_jakarta: p.roll_bebas };
  fs.mkdirSync(path.join(__dirname, "hasil"), { recursive: true });
  fs.writeFileSync(path.join(__dirname, "hasil", "siapkan_c.json"), JSON.stringify(out, null, 2));
  return out;
}

module.exports = { siapkan };

if (require.main === module) {
  siapkan().then((o) => {
    for (const [k, t] of Object.entries(o.toko)) console.log(`✓ ${k}: ${t.nama} (${t.kode}) · PIC ${t.pic} · pemegang ${t.pemegang} · ${t.catatan}`);
    console.log(`✓ produk ${o.produk.name} ${rp(o.produk.harga)}/${o.produk.base_unit} · ${o.produk.roll_bebas_jakarta} roll bebas di Jakarta`);
  }).catch((e) => { console.error("✗ persiapan gagal:", e.message || e); process.exitCode = 1; });
}
