// Meja gelombang 3 (Tugas 7 langkah 4) — tangkapan untuk pemilik: pratinjau + aksi di tempat pada Meja Saya, Meja Gudang,
// Meja MD, Meja Desainer, Meja Sample, tab Cutting, dan Pusat Persetujuan. Lingkungan uji lokal, data acuan (BUKAN data
// nyata). Prasyarat: backend :8001 + frontend :3000 menyala pada pohon akhir cabang, DB `test_database` = data acuan
// (`bash scripts/dev_restore_demo.sh`). Sandi semua akun seed `demo12345`. Pengaturan global TIDAK diubah.
//
// Akun (semua PT Sukacita `ent_ksc` kecuali disebut): manager@ (Dewi Manager — Meja Saya manajer, Pusat Persetujuan) ·
// sales@ (Ayu Marketing) · whadmin@ (Hana Safitri, Admin Gudang, ditugaskan di KSC/Kanda/CST) · md@ (Rina Merchandiser) ·
// designer@ (Intan Maharani) · sampleadmin@ (Yoga Admin Sample) · admin@ (Budi Santoso, pembuat PO besar).
// ID dokumen TIDAK ditulis mati: dicari dari nomor/nama lewat API atau dari teks baris di layar.
//
// Fase (`node tangkap_mg3.js <fase…>`, tanpa argumen = semua berurutan; `data` membuat data peraga lewat API):
//   (data peraga dibuat lebih dulu oleh skrip kecil di data_peraga/ — urutan: t2, d1, d2, d3, d4, d5, d6, d7, d8, d9, d10, d11, d12, d13; semuanya lewat API akun peran berwenang. Tidak dijalankan ulang oleh skrip ini.)
//   manajer    Meja Saya manajer: so_acc (kredit / harga khusus), po_acc, harga_khusus, retur_acc.
//   sales      Meja Saya sales: baris SO miliknya (pop-up tanpa tombol aksi kaki).
//   gudang     Meja Gudang: transfer, opname, SJ → DeliveryCreateModal, logistik → DeliveryDetailModal, SPK → panel.
//   md         Meja MD: desain, sample R&D, PR (setujui), SPK makloon.
//   desainer   Meja Saya desainer: desain_saya / desain_bebas → panel desain.
//   sample     Meja Sample: pratinjau + Batalkan → dialog alasan (tidak dikonfirmasi).
//   cutting    Pesanan Sample › tab Cutting: to_receive / ready.
//   banding    Pembanding huruf: DeliveryDetailModal dari Logistik, SampleDetailPanel dari R&D.
//   inbox      Pusat Persetujuan: dua keputusan beruntun (MENGUBAH data peraga — jalankan paling akhir).
const { chromium } = require("playwright");
const L = require("./lib_mg3.js");
const { api, det, sesi, view, shot, teks, baris, bukaBaris, periksaDialog, tutupDialog, galatBaru, tid, sleep, log, em } = L;
const KSC = "ent_ksc", CST = "ent_cea280ffee62";
const FASE = process.argv.slice(2);
const jalan = (f) => !FASE.length || FASE.includes(f);
const DATAF = L.DIR + "/mg3_data.json";
const fs = require("fs");
const muat = () => (fs.existsSync(DATAF) ? JSON.parse(fs.readFileSync(DATAF, "utf8")) : {});
const simpan = (patch) => fs.writeFileSync(DATAF, JSON.stringify({ ...muat(), ...patch }, null, 2));

/** Satu langkah potret: buka baris → (opsional) klik tombol → potret → periksa → tutup. Mencatat bila tak bisa. */
async function langkah(p, o) { try { return await langkah0(p, o); } catch (e) { log(`  TIDAK BISA DIPOTRET [${o.nama}]: ${String(e.message).split("\n")[0]}`); await tutupDialog(p).catch(() => {}); return false; } }
async function langkah0(p, { nama, akun, layar, p: pre, q, pola, tombol, apa, sesudahBuka }) {
  log(`\n[${nama}] akun ${akun} · ${layar} · antrean ${q} · baris "${pola}"`);
  const g0 = p._galat.length;
  const r = await bukaBaris(p, pre, q, pola);
  if (!r) { log(`  TIDAK BISA DIPOTRET: baris "${pola}" tidak ada di antrean ${q}`); return false; }
  if (!tombol) {
    await shot(p, nama); log(`  tampak: ${apa}`); await periksaDialog(p, nama);
    await galatBaru(p, nama, g0); await tutupDialog(p); return true;
  }
  const t = p.locator(`[data-testid="${tombol}"]`).first();
  if (!(await t.count())) { log(`  TIDAK BISA DIPOTRET: tombol ${tombol} tidak ada di pop-up. Isi: ${await teks(p.locator('[role="dialog"]').last())}`); await tutupDialog(p); return false; }
  await t.click(); await sleep(3000);
  if (sesudahBuka) await sesudahBuka(p);
  await shot(p, nama); log(`  tampak: ${apa}`); await periksaDialog(p, nama);
  await galatBaru(p, nama, g0); await tutupDialog(p); return true;
}
module.exports = { langkah };

(async () => {
  const browser = await chromium.launch();
  try {
    if (jalan("manajer")) await require("./fase_manajer.js")(browser, langkah);
    const F = require("./fase_lain.js");
    for (const f of ["sales", "gudang", "md", "desainer", "sample", "cutting", "banding", "inbox"]) if (jalan(f)) await F[f](browser, langkah);
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
