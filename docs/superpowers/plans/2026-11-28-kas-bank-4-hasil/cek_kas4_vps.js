// Hanya-baca. Dijalankan SEBELUM/ SESUDAH pembaruan Kas & Bank bagian 4 di VPS (batas uang muka karyawan per pemegang &
// tenggat LPJ — C7; akun uang muka pemasok 1-1410 + pindah saldo per PT — C8). Pembaruan sendiri tidak mengubah PD, uang
// muka, atau saldo; kueri ini menunjukkan siapa yang akan tertahan dan PT mana yang siap/tertahan pindah saldo.
const BERLAKU = {$in: ["", null]};
const TERBUKA = ["pending_atasan", "pending_pimpinan", "pending_finance", "approved", "disbursed"];
print("1) Akun 1-1410 milik PT sendiri (ada = PT itu sudah memakai 1-1410 untuk hal lain; pindah saldonya tertahan sampai diperiksa):");
db.gl_accounts.find({code: "1-1410", entity_id: {$nin: [null, ""]}}, {_id: 0, code: 1, entity_id: 1, name: 1})
  .forEach((a) => print("   " + JSON.stringify(a)));
print("   Baris jurnal yang sudah memakai 1-1410 sebelum pembaruan (jumlah per PT):");
db.journal_entries.aggregate([{$unwind: "$lines"}, {$match: {"lines.account_code": "1-1410"}},
  {$group: {_id: "$entity_id", baris: {$sum: 1}}}]).forEach((r) => print("   " + JSON.stringify(r)));
print("2) Pemetaan akun uang muka tersimpan (kosong = bawaan 1-1400 karyawan / 1-1410 pemasok):");
db.gl_account_mappings.find({key: {$in: ["kas_bank.uang_muka_karyawan", "hutang.uang_muka_pemasok"]}},
  {_id: 0, key: 1, entity_id: 1, account_code: 1}).forEach((m) => print("   " + JSON.stringify(m)));
print("3) Pembuat PD yang memegang > 1 PD terbuka (sesudah pembaruan: PD baru mereka tertahan sampai di bawah batas 1):");
db.cash_advances.aggregate([{$match: {status: {$in: TERBUKA}}},
  {$group: {_id: {pt: "$entity_id", pembuat: "$created_by"}, jumlah: {$sum: 1}, nomor: {$push: "$number"}}},
  {$match: {jumlah: {$gt: 1}}}]).forEach((r) => print("   " + JSON.stringify(r)));
print("4) PD sudah cair, per PT (jumlah & cair paling lama) — tenggat LPJ PD lama dihitung dari tanggal pembaruan + 7 hari:");
db.cash_advances.aggregate([{$match: {status: "disbursed"}},
  {$group: {_id: "$entity_id", jumlah: {$sum: 1}, nominal: {$sum: "$total_amount"}, cair_terlama: {$min: "$disbursement.disbursed_at"}}}])
  .forEach((r) => print("   " + JSON.stringify(r)));
print("5) Uang muka pemasok per PT (kas lebih bayar `ap_advance` tidak batal) dan saldo global per pemasok:");
db.cash_transactions.aggregate([{$match: {ref_type: "ap_advance", status: {$ne: "void"}}},
  {$group: {_id: "$entity_id", dokumen: {$sum: 1}, nominal: {$sum: "$amount"}}}]).forEach((r) => print("   " + JSON.stringify(r)));
db.suppliers.find({advance_balance: {$gt: 0}}, {_id: 0, id: 1, name: 1, entity_id: 1, advance_balance: 1})
  .forEach((s) => print("   pemasok " + JSON.stringify(s)));
print("6) Kontrabon belum dibayar yang memuat potongan uang muka pemasok (menahan pindah saldo PT itu):");
db.contra_bons.find({status: {$nin: ["paid", "cancelled"]}, "deductions.kind": "supplier_advance"},
  {_id: 0, number: 1, entity_id: 1, status: 1}).forEach((c) => print("   " + JSON.stringify(c)));
print("7) Isian tersimpan kontrol.admin_tetap_dua_orang (tanpa \"pindah_uang_muka_pemasok\" = bawaan baru tidak berlaku di lapisan itu) dan kas.pd_terbuka_maks / kas.lpj_tenggat_hari:");
db.config_values.find({key: {$in: ["kontrol.admin_tetap_dua_orang", "kas.pd_terbuka_maks", "kas.lpj_tenggat_hari",
  "kontrol.pindah_uang_muka_pemasok.min_orang"]}, effective_to: BERLAKU},
  {_id: 0, key: 1, scope_type: 1, scope_id: 1, value: 1}).forEach((s) => print("   " + JSON.stringify(s)));
