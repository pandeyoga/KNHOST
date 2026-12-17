// Persiapan data latihan agen B (alur S4 · S5 · S7) — lewat API resmi, aman dijalankan ulang.
//
//   node docs/pelatihan/2026-12-17_sales/uji/siapkan_b.js
//
// Yang disiapkan (PT Sukacita `ent_ksc`, pemegang = sales2@ Bima Saputra):
//   · "Latihan B · Toko Kain Cahaya"   (PIC Ibu Ratna Dewi)   — toko BAYAR DULU: profil kredit "termin yang diizinkan"
//     CBD & DP50, termin bawaan CBD (Finance mengajukan, Manajer menyetujui). Dipakai S4 dan pembatalan S7.
//   · "Latihan B · Toko Tekstil Mawar" (PIC Pak Hadi Susanto) — toko kredit biasa (termin bawaan PT NET 30, plafon ikut
//     PT). Dipakai S5 (kirim per muatan) dan retur S7.
//   · Produk latihan: DENIM TENCEL TAUPE A — roll bebas grade A di gudang Jakarta · Gudang Sukacita.
// Toko yang sudah ada dipakai apa adanya; profil kredit hanya diajukan bila belum sesuai.
const path = require("path");
const { api, mongo, assert, rp } = require(path.join(__dirname, "lib.js"));

const KSC = "ent_ksc";
const PRODUK = ["DENIM TENCEL TAUPE A", "RAYON MILANO 3876 CAPPUCCINO A", "DOBBY 630561 DARK PEACH A"];
const TOKO = {
  cahaya: { name: "Latihan B · Toko Kain Cahaya", pic_name: "Ibu Ratna Dewi", phone: "081277001101",
    address: "Jl. Cibadak No. 21, Bandung", termin: { allowed_term_codes: ["CBD", "DP50"], default_term_code: "CBD" } },
  mawar: { name: "Latihan B · Toko Tekstil Mawar", pic_name: "Pak Hadi Susanto", phone: "081277001102",
    address: "Jl. Pasar Baru No. 8, Bandung", termin: null },
};
const LOKASI = { country: "Indonesia", country_code: "ID", province: "Jawa Barat", province_code: "32",
  city: "Kota Bandung", city_code: "32.73" };

function sales2() {
  const u = mongo(`return db.users.findOne({email:"sales2@kainnusantara.id"},{_id:0,id:1,name:1})`);
  assert(u && u.id, "akun sales2@ tidak ada");
  return u;
}

async function pastikanToko(kunci, pemegang) {
  const t = TOKO[kunci];
  const admin = await api("admin");
  let c = mongo(`return db.customers.findOne({name:${JSON.stringify(t.name)},entity_id:"${KSC}"},{_id:0,id:1,name:1,code:1,assigned_sales_id:1})`);
  if (!c) {
    const body = { name: t.name, pic_name: t.pic_name, phone: t.phone, address: t.address, ...LOKASI,
      entity_id: KSC, assigned_sales_id: pemegang.id, segment: "Retail",
      alasan_kembar: "Toko latihan pelatihan Sales (agen B)" };
    const out = await admin.post("/customers", body, KSC);
    c = { id: out.id, name: out.name, code: out.code, assigned_sales_id: out.assigned_sales_id };
    console.log(`  + toko dibuat ${c.code} ${c.name}`);
  }
  assert(c.assigned_sales_id === pemegang.id, `${t.name} dipegang ${c.assigned_sales_id}, bukan sales2@`);
  if (t.termin) {
    const mgr = await api("manager");
    const fin = await api("finance");
    const prof = await mgr.get(`/customers/${c.id}/credit-profile?entity_id=${KSC}`, KSC);
    const ef = prof.effective || {};
    const sama = JSON.stringify((ef.allowed_term_codes || []).slice().sort()) === JSON.stringify(t.termin.allowed_term_codes.slice().sort())
      && ef.default_term_code === t.termin.default_term_code;
    if (!sama) {
      if (prof.pending_request) await mgr.post(`/credit-profile-requests/${prof.pending_request.id}/cancel`, { reason: "Diganti profil latihan agen B" }, KSC);
      const rq = await fin.post(`/customers/${c.id}/credit-profile-requests`, { entity_id: KSC, changes: t.termin,
        reason: "Latihan B: toko bayar dulu (CBD / DP 50%)" }, KSC);
      await mgr.post(`/credit-profile-requests/${rq.id}/decision`, { decision: "approve", note: "Profil latihan agen B disetujui" }, KSC);
      console.log(`  + profil kredit ${t.name}: termin ${t.termin.allowed_term_codes.join("/")} (bawaan ${t.termin.default_term_code})`);
    }
  }
  return c;
}

function pilihProduk() {
  for (const nama of PRODUK) {
    const p = mongo(`const p=db.products.findOne({name:${JSON.stringify(nama)}},{_id:0,id:1,name:1,sku:1,base_unit:1});
      if(!p) return null;
      const ep=db.entity_prices.findOne({entity_id:"${KSC}",product_id:p.id},{_id:0});
      const n=db.inventory_rolls.countDocuments({product_id:p.id,owner_entity_id:"${KSC}",warehouse_id:"wh_jakarta",
        status:"available",grade:"A",reserved_ref:null});
      return ep && n>=6 ? {...p, harga:(ep.price||ep.sell_price||0), roll_bebas:n} : null`);
    if (p) return p;
  }
  throw new Error("Tidak ada produk latihan dengan ≥ 6 roll bebas di Jakarta");
}

async function siapkan() {
  const pemegang = sales2();
  const cahaya = await pastikanToko("cahaya", pemegang);
  const mawar = await pastikanToko("mawar", pemegang);
  const produk = pilihProduk();
  return { pemegang, cahaya, mawar, produk, KSC };
}

module.exports = { siapkan, TOKO };

if (require.main === module) {
  siapkan().then((c) => {
    console.log(`Toko: ${c.cahaya.code} ${c.cahaya.name} · ${c.mawar.code} ${c.mawar.name} (pemegang ${c.pemegang.name})`);
    console.log(`Produk: ${c.produk.name} (${c.produk.sku}) ${rp(c.produk.harga)}/${c.produk.base_unit} · ${c.produk.roll_bebas} roll bebas di Jakarta`);
  }).catch((e) => { console.error("GAGAL:", e.message); process.exitCode = 1; });
}
