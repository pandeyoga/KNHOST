// Persiapan data latihan agen A (S1 · S2 · S3 · S6) — lewat API resmi, aman dijalankan ulang.
//
//   node docs/pelatihan/2026-12-17_sales/uji/siapkan_a.js
//
// Membuat (bila belum ada) toko latihan PT Sukacita berawalan "Latihan A · " — nama toko ≠ nama PIC, pemegang = sales@
// (Ayu), alamat utama tervalidasi (kode pos) — dan:
//   • Toko Kain Sinar   : plafon KHUSUS Rp 5.000.000 (Finance mengajukan, Manajer menyetujui) → S2 lewat plafon.
//   • Butik Melati      : tanpa plafon khusus (ikut bawaan PT)                                  → S3 harga khusus.
//   • Toko Tagih Makmur : termin tempo 14 hari                                                  → S6 menagih.
//   • Toko Lepas Cempaka: TANPA pemegang (lepas)                                                → S1 ajukan pegang.
// Juga menulis foto depan toko contoh (`uji/bahan/foto_toko_michi.jpg`) untuk langkah "Kirim foto toko" S1.
// Pengaturan global TIDAK diubah. Ringkasan ditulis ke `uji/hasil/siapkan_a.json`.
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");
const { api, assert, rp } = require("./lib");
const { KSC, TOKO, BAHAN, custByName, userId, produk } = require("./lib_a");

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
    c = await adm.post("/customers", {
      name: t.nama, pic_name: t.pic, phone: t.hp, address: t.alamat, ...loc, segment: "Wholesale",
      assigned_sales_id: salesId, entity_id: KSC,
      payment_profile: { allowed_methods: ["tunai", "tempo"], default_method: "tempo", term_days: t.term, dp_percent: 0,
        installment_count: 0, installment_interval_days: 30 },
      alasan_kembar: "Toko latihan pelatihan Sales agen A" }, KSC);
    catatan.push("dibuat");
    c = custByName(t.nama);
  }
  if (t.lepas) {
    if (c.assigned_sales_id) {
      await mgr.post(`/customers/${c.id}/reassign`, { assigned_sales_id: "", reason: "Latihan A: toko dijadikan lepas untuk latihan ajukan pegang" }, KSC);
      catatan.push("dilepas");
    }
    // Permintaan pegang lama yang masih diajukan dibatalkan pengajunya (latihan mulai bersih).
    const s = await api("sales");
    const lama = (await s.get(`/customer-claims?mine=1&status=diajukan`)).items || [];
    for (const k of lama.filter((x) => x.customer_id === c.id)) { await s.post(`/customer-claims/${k.id}/cancel`, {}); catatan.push("permintaan lama dibatalkan"); }
  } else if (c.assigned_sales_id !== salesId) {
    await mgr.post(`/customers/${c.id}/reassign`, { assigned_sales_id: salesId, reason: "Latihan A: toko latihan dipegang Ayu (sales@)" }, KSC);
    catatan.push("dipindah ke sales@");
  }
  if (t.plafon) {
    const prof = await mgr.get(`/customers/${c.id}/credit-profile?entity_id=${KSC}`, KSC);
    const eff = prof.effective || {};
    if (!(Number(eff.credit_limit) === t.plafon && eff.limit_mode === "khusus")) {
      if (prof.pending_request) await mgr.post(`/credit-profile-requests/${prof.pending_request.id}/cancel`, { reason: "Diganti plafon latihan agen A" }, KSC);
      const fin = await api("finance");
      const rq = await fin.post(`/customers/${c.id}/credit-profile-requests`, { entity_id: KSC,
        changes: { limit_mode: "khusus", credit_limit: t.plafon }, reason: "Plafon latihan S2 (lewat plafon → izin kredit) — Latihan A" }, KSC);
      await mgr.post(`/credit-profile-requests/${rq.id}/decision`, { decision: "approve", note: "Plafon latihan agen A disetujui" }, KSC);
      catatan.push(`plafon khusus ${rp(t.plafon)}`);
    }
  }
  c = custByName(t.nama);
  return { id: c.id, kode: c.code, nama: c.name, pic: c.pic_name, pemegang: c.assigned_sales_id || "(lepas)",
    alamat: ((c.addresses || [])[0] || {}).address || "", catatan: catatan.join(", ") || "sudah ada" };
}

async function fotoToko() {
  fs.mkdirSync(BAHAN, { recursive: true });
  const f = path.join(BAHAN, "foto_toko_michi.jpg");
  if (fs.existsSync(f)) return f;
  const b = await chromium.launch({ args: ["--no-proxy-server"] });
  const p = await b.newPage({ viewport: { width: 800, height: 560 } });
  await p.setContent(`<html><body style="margin:0;font-family:Arial;background:#9fc5e8">
    <div style="position:absolute;top:60px;left:60px;right:60px;bottom:0;background:#f3e3c3;border:6px solid #7b5b3a">
      <div style="background:#b03a2e;color:#fff;font-size:44px;font-weight:bold;text-align:center;padding:18px">TOKO MICHI · KAIN &amp; TEKSTIL</div>
      <div style="display:flex;gap:30px;padding:30px">
        <div style="flex:1;height:250px;background:#5d4037;border:4px solid #3e2723"></div>
        <div style="flex:2;height:250px;background:repeating-linear-gradient(90deg,#1f4e79 0 40px,#c0392b 40px 80px,#f1c40f 80px 120px,#27ae60 120px 160px)"></div>
      </div></div></body></html>`);
  await p.screenshot({ path: f, type: "jpeg", quality: 80 });
  await b.close();
  return f;
}

(async () => {
  const adm = await api("admin");
  const mgr = await api("manager");
  const salesId = userId("sales");
  assert(salesId, "akun sales@ tidak ada");
  const out = { at: new Date().toISOString(), pt: KSC, sales: { email: "sales@kainnusantara.id", id: salesId }, toko: {} };
  for (const [k, t] of Object.entries(TOKO)) {
    out.toko[k] = await pastikanToko(adm, mgr, t, salesId);
    console.log(`✓ ${k}: ${out.toko[k].nama} (${out.toko[k].kode}) · PIC ${out.toko[k].pic} · pemegang ${out.toko[k].pemegang} · ${out.toko[k].catatan}`);
  }
  const p = produk();
  out.produk = { id: p.id, nama: p.name, sku: p.sku, harga: p.harga, satuan: p.base_unit, roll_bebas_jakarta: p.roll_bebas };
  console.log(`✓ produk ${p.name} ${rp(p.harga)}/${p.base_unit} · ${p.roll_bebas} roll bebas di Jakarta`);
  out.foto = await fotoToko();
  console.log(`✓ foto contoh ${out.foto}`);
  fs.mkdirSync(path.join(__dirname, "hasil"), { recursive: true });
  fs.writeFileSync(path.join(__dirname, "hasil", "siapkan_a.json"), JSON.stringify(out, null, 2));
})().catch((e) => { console.error("✗ persiapan gagal:", e.message || e); process.exitCode = 1; });
