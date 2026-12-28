// PP-08, PP-10 — KUERI BACA SAJA (mongosh), dijalankan pemilik SEBELUM versi ini dipasang. Tidak menulis apa pun.
//
// 1. HARGA YANG BERUBAH (`harga`): barang yang sesudah dipasang memakai harga lain, karena dua harga sama-sama masih berlaku pada hari yang sama. Dulu yang
//    menang jam mulainya, sesudahnya yang ditetapkan paling akhir (`services/harga_masa.py:peringkat`). Yang tidak dimaksud: nonaktifkan yang salah.
// 2. TERMIN YANG BERUBAH (`termin`): toko yang pesanan berikutnya memakai termin lain dari yang dulu terpilih sendiri. Dulu: termin bawaan PT, atau termin
//    yang diizinkan bila bawaan PT tidak diizinkan. Sesudahnya, berurutan: termin bawaan di bagian Kredit toko, cara bayar di kartu toko, bawaan PT, lalu
//    termin pertama yang diizinkan. Hitungannya sama dengan `services/cara_bayar_toko.py:bawaan`. Pesanan yang sudah ada tidak berubah.
// 3. TOKO TUNAI (`tunai`): toko yang pesanannya kini bertermin tunai, padahal PT-nya tidak menahan barang sebelum dibayar (`finance.tahan_kirim_tunai`
//    mati). Barangnya tetap jalan ke gudang sebelum bayar; nyalakan pengaturan itu bila harus lunas dulu.
// 4. KARTU YANG PERLU DILIHAT (`kartu`): cara bayarnya kosong atau tidak cocok dengan termin mana pun; memakai bawaan PT.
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
const angka = (v) => { const n = Number(v || 0); return Number.isFinite(n) ? n : 0; };
const UMUM = ["", "all", null, undefined];
const setelan = {};   // {PT atau "global": {kunci: nilai}}; nilai PT menang atas nilai umum
db.system_settings.find({ finance: { $exists: true } }).forEach((s) => { setelan[s.scope] = { ...(s.finance || {}) }; });
db.config_values.find({ key: { $in: ["finance.default_payment_term_code", "finance.tahan_kirim_tunai"] } }).sort({ effective_from: 1, created_at: 1 }).forEach((v) => {
  if ((v.effective_from || "") > kini || (v.effective_to && v.effective_to <= kini)) return;
  const di = v.scope_type === "entity" ? v.scope_id : "global"; if (["entity", "global"].includes(v.scope_type)) (setelan[di] ||= {})[v.key.split(".")[1]] = v.value;
});
const nilai = (k, pt, bawaan) => { for (const x of [setelan[pt]?.[k], setelan.global?.[k]]) if (x !== undefined && x !== null && x !== "") return x; return bawaan; };
const urutTermin = (x, y) => (angka(x.sort) - angka(y.sort));
const terminPt = {};
const terminDi = (pt) => (terminPt[pt] ||= (() => {
  const per = {};
  db.payment_terms.find({ active: { $ne: false } }, { _id: 0 }).forEach((t) => {
    if (!t.code || !(UMUM.includes(t.entity_id) || t.entity_id === pt)) return;
    if (!per[t.code] || (UMUM.includes(per[t.code].entity_id) && !UMUM.includes(t.entity_id))) per[t.code] = t;   // baris PT menutupi baris umum
  });
  return Object.values(per).sort(urutTermin);
})());
const TUNAI = ["tunai", "kontan", "cash"], JENIS = { tunai: "cash", kontan: "cash", cash: "cash", tempo: "credit", dp: "dp", bertahap: "installment", cicilan: "installment" };
const dariKartu = (p, termin) => {
  if (!p || !Object.keys(p).length) return null;
  const boleh = (p.allowed_methods || []).filter(Boolean).map((x) => String(x).trim().toLowerCase()), dft = String(p.default_method || "").trim().toLowerCase();
  let cara = dft && (!boleh.length || boleh.includes(dft)) ? dft : (boleh[0] || dft);
  const hari = Math.trunc(angka(p.term_days)), dp = angka(p.dp_percent), kali = Math.trunc(angka(p.installment_count));
  if (cara === "tempo" && hari <= 0) cara = "tunai";
  const jenis = termin.filter((t) => JENIS[cara] && String(t.type || "").toLowerCase() === JENIS[cara]);
  if (TUNAI.includes(cara)) return [...jenis].sort((x, y) => angka(x.dp_percent) - angka(y.dp_percent))[0] || null;
  if (cara === "tempo") return jenis.find((t) => Math.trunc(angka(t.net_days)) === hari) || null;
  if (cara === "dp") return jenis.filter((t) => Math.abs(angka(t.dp_percent) - dp) < 0.005).sort((x, y) => Math.abs(angka(x.net_days) - hari) - Math.abs(angka(y.net_days) - hari))[0] || null;
  return JENIS[cara] ? jenis.find((t) => Math.trunc(angka(t.installment_count)) === kali) || null : null;
};
const semua = [];
db.customers.find({}, { _id: 0, id: 1, name: 1, code: 1, entity_id: 1, status: 1, payment_profile: 1 }).sort({ id: 1 }).forEach((c) => {
  const pt = c.entity_id || "", termin = terminDi(pt), ada = new Set(termin.map((t) => t.code)), kredit = db.customer_credit_profiles.findOne({ customer_id: c.id, entity_id: pt }) || {};
  const izin = (kredit.allowed_term_codes || []).filter((k) => ada.has(k)), bawaanPt = String(nilai("default_payment_term_code", pt, "NET30")), kartu = dariKartu(c.payment_profile, termin);
  const boleh = (k) => !izin.length || izin.includes(k);
  const [sumber, nanti] = [["kredit", kredit.default_term_code || ""], ["kartu_toko", kartu?.code || ""], ["pt", bawaanPt], ...izin.map((k) => ["izin_kredit", k])]
    .find(([dari, k]) => k && (ada.has(k) || dari === "pt") && boleh(k)) || ["pt", bawaanPt];
  const dulu = boleh(bawaanPt) ? bawaanPt : izin.includes(kredit.default_term_code) ? kredit.default_term_code : izin[0];
  const p = c.payment_profile || {};
  semua.push({ id: c.id, toko: c.name, kode: c.code || c.id, pt, aktif: c.status !== "inactive", kartu: [p.default_method, angka(p.term_days) ? `${p.term_days} hari` : "", angka(p.dp_percent) ? `${p.dp_percent}%` : ""].filter(Boolean).join(" ") || "kosong",
    termin_dulu: dulu, termin_nanti: nanti, sumber, tunai: String(termin.find((t) => t.code === nanti)?.type || "") === "cash" && angka(termin.find((t) => t.code === nanti)?.dp_percent) === 0, tak_cocok: !kartu });
});
const lihat = (rows) => rows.filter((x) => x.aktif).map(({ id, aktif, tunai, tak_cocok, ...x }) => x);
const termin = lihat(semua.filter((x) => x.termin_dulu !== x.termin_nanti)), tunai = lihat(semua.filter((x) => x.tunai && !nilai("tahan_kirim_tunai", x.pt, false))), kartu = lihat(semua.filter((x) => x.tak_cocok));
if (typeof SEMUA_TOKO !== "undefined") print(JSON.stringify(Object.fromEntries(semua.map((x) => [x.id, [x.termin_nanti, x.sumber]]))));   // dipakai uji: semua toko, bukan hanya yang berubah
else printjson({ harga_berubah: harga.length, harga, termin_berubah: termin.length, termin, tunai_tidak_ditahan: tunai.length, tunai, kartu_perlu_dilihat: kartu.length, kartu });
