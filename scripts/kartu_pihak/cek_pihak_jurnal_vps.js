// G6-D (kartu pihak Bagian 4, E8) — KUERI BACA SAJA (mongosh) pendamping `backend/scripts/isi_pihak_jurnal.py --cek` untuk
// VPS. Tidak menulis apa pun: hanya menghitung. Menjalankan skrip pengisi (`--apply`) adalah keputusan pemilik (titik henti
// H3; keputusan M11 + M46: sesudah hasil cek dilihat, sesudah cadangan K2, dengan izin tertulis).
//
// Pakai:  mongosh "$MONGO_URL/$DB_NAME" --quiet scripts/kartu_pihak/cek_pihak_jurnal_vps.js
//
// Keluaran per PT: jurnal tidak-void (bukan penutup) yang punya baris di akun pihak BAWAAN tanpa bidang pihak (jurnal
// lama), dan jurnal baru yang barisnya `party_status: "belum"` (pihak tak ditemukan pintu posting). Akun = kode bawaan
// registri (piutang 1-1200, denda 1-1270, titipan 2-1400, saldo kredit 2-1450, hutang 2-1100, hutang biaya 2-1120, uang
// muka pemasok 1-1410, uang muka vendor biaya 1-1420); PT yang memetakan akun lain dihitung lengkap oleh skrip Python.
const AKUN = ["1-1200", "1-1270", "2-1400", "2-1450", "2-1100", "2-1120", "1-1410", "1-1420"];
const hasil = [];
db.business_entities.find({}, { _id: 0, id: 1, short_name: 1 }).forEach((e) => {
  const dasar = { entity_id: e.id, status: { $ne: "void" }, source_type: { $ne: "closing" } };
  const lama = db.journal_entries.countDocuments({
    ...dasar, lines: { $elemMatch: { account_code: { $in: AKUN }, party_status: { $exists: false } } } });
  const belum = db.journal_entries.countDocuments({ ...dasar, "lines.party_status": "belum" });
  const berpihak = db.journal_entries.countDocuments({ ...dasar, "lines.party_status": "ada" });
  const perJenis = db.journal_entries.aggregate([
    { $match: { ...dasar, lines: { $elemMatch: { account_code: { $in: AKUN }, party_status: { $exists: false } } } } },
    { $group: { _id: "$source_type", n: { $sum: 1 } } }, { $sort: { n: -1 } }, { $limit: 12 }]).toArray()
    .map((g) => `${g._id || "tanpa sumber"}=${g.n}`).join(", ");
  hasil.push({ pt: e.short_name || e.id, jurnal_lama_tanpa_pihak: lama, jurnal_baru_belum: belum,
    jurnal_berpihak: berpihak, jenis_teratas: perJenis });
});
printjson(hasil);
print(`Sudah pernah diisi skrip: ${db.journal_party_backfills.countDocuments({ dibatalkan_pada: "" })} jurnal.`);
