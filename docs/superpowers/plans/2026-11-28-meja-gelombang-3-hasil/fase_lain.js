// Fase sales, gudang, md, desainer, sample, cutting, banding (lihat kepala tangkap_mg3.js).
const L = require("./lib_mg3.js");
const { sesi, view, log, tid, sleep, shot, tutupDialog, periksaDialog, teks, bukaBaris, api, galatBaru } = L;
const KSC = "ent_ksc", CST = "ent_cea280ffee62";
const dump = async (p, pre) => log(`  antrean di layar: ${(await p.locator(`[data-testid^="${pre}-queue-"]`).evaluateAll((e) => e.map((x) => x.dataset.testid.replace(/.*-queue-/, "")))).join(", ")}`);

exports.sales = async (browser, langkah) => {
  log("\n=== FASE sales ===");
  const { p } = await sesi(browser, "sales@kainnusantara.id");
  await view(p, "my-desk");
  await dump(p, "my-desk");
  const A = { akun: "sales@", layar: "Meja Saya (sales)", p: "my-desk" };
  await langkah(p, { ...A, nama: "08_sales_so_menunggu_popup", q: "so_menunggu", pola: /SO-00006/, apa: "pop-up SO miliknya; kaki hanya Jejak/Buka layar penuh, tanpa tombol aksi" });
  await langkah(p, { ...A, nama: "09_sales_so_konfirmasi_popup", q: "so_konfirmasi", pola: /SO-00005/, apa: "pop-up SO siap konfirmasi, tanpa tombol aksi kaki" });
  await p.context().close();
};

exports.gudang = async (browser, langkah) => {
  log("\n=== FASE gudang ===");
  const { p } = await sesi(browser, "whadmin@kainnusantara.id");
  await view(p, "warehouse-admin-desk", KSC);
  await dump(p, "wh-desk");
  const A = { akun: "whadmin@", layar: "Meja Gudang", p: "wh-desk" };
  await langkah(p, { ...A, nama: "10_gudang_transfer_pratinjau", q: "persetujuan_gudang", pola: /TRF-00001/, apa: "pratinjau transfer (hanya-baca) dengan tombol Setujui" });
  await langkah(p, { ...A, nama: "11_gudang_transfer_konfirmasi_setujui", q: "persetujuan_gudang", pola: /TRF-00001/, tombol: "wh-desk-detail-action", apa: "konfirmasi setujui transfer (tidak dikonfirmasi)" });
  await langkah(p, { ...A, nama: "12_gudang_opname_pratinjau", q: "persetujuan_gudang", pola: /Opname rak A/, apa: "pratinjau opname berselisih" });
  await langkah(p, { ...A, nama: "13_gudang_opname_keputusan", q: "persetujuan_gudang", pola: /Opname rak A/, tombol: "wh-desk-detail-action", apa: "dialog keputusan opname" });
  await langkah(p, { ...A, nama: "14_gudang_sj_buat_pengiriman", q: "sj_belum_diangkut", pola: /SJ-00002/, tombol: "wh-desk-detail-action", apa: "DeliveryCreateModal dengan SJ-00002 terpilih" });
  await langkah(p, { ...A, nama: "15_gudang_logistik_rincian", q: "logistik", pola: /LG-00001/, tombol: "wh-desk-detail-action", apa: "DeliveryDetailModal pengiriman gagal" });
  await p.context().close();
  const s2 = await sesi(browser, "whadmin@kainnusantara.id");
  await view(s2.p, "warehouse-admin-desk", CST);
  await dump(s2.p, "wh-desk");
  await langkah(s2.p, { ...A, nama: "16_gudang_spk_pratinjau", q: "spk", pola: /INS-00002/, apa: "pratinjau SPK inspeksi (CST)" });
  await langkah(s2.p, { ...A, nama: "17_gudang_spk_panel", q: "spk", pola: /INS-00002/, tombol: "wh-desk-detail-action", apa: "InspectionDetailPanel di pop-up (Tugaskan)" });
  await s2.c.close();
};

exports.md = async (browser, langkah) => {
  log("\n=== FASE md ===");
  const { p } = await sesi(browser, "md@kainnusantara.id");
  await view(p, "md-desk", KSC);
  await dump(p, "md-desk");
  const A = { akun: "md@", layar: "Meja MD", p: "md-desk" };
  await langkah(p, { ...A, nama: "18_md_desain_pratinjau", q: "desain", pola: /DSR-00001/, apa: "pratinjau permintaan desain" });
  await langkah(p, { ...A, nama: "19_md_desain_panel", q: "desain", pola: /DSR-00001/, tombol: "md-desk-detail-action", apa: "panel desain di pop-up" });
  await langkah(p, { ...A, nama: "20_md_sample_pratinjau", q: "sample", pola: /SMP-00001/, apa: "pratinjau sample R&D" });
  await langkah(p, { ...A, nama: "21_md_sample_panel", q: "sample", pola: /SMP-00001/, tombol: "md-desk-detail-action", apa: "SampleDetailPanel di pop-up" });
  await langkah(p, { ...A, nama: "22_md_pr_pratinjau_md", q: "pr", pola: /PR-00002/, apa: "pratinjau PR sebagai MD (tanpa hak setujui: tombol Buka)" });
  await p.context().close();
  const m = await sesi(browser, "admin@kainnusantara.id");
  await view(m.p, "md-desk", KSC);
  log("  catatan: manager@ membuka ?view=md-desk dan jatuh ke Dasbor Manajer (Meja MD tidak ada di menunya); keputusan PR di Meja MD dipotret dengan admin@ (pemegang purchase_requisition.approve).");
  await langkah(m.p, { ...A, akun: "admin@", nama: "23_md_pr_dialog_setujui", q: "pr", pola: /PR-00002/, tombol: "md-desk-detail-action", apa: "dialog setujui PR (admin di Meja MD)" });
  await m.c.close();
  const k = await sesi(browser, "md@kainnusantara.id");
  await view(k.p, "md-desk", CST);
  await dump(k.p, "md-desk");
  await langkah(k.p, { ...A, nama: "24_md_makloon_pratinjau", q: "makloon_jalan", pola: /MKO/, apa: "pratinjau SPK makloon berjalan (CST)" });
  await k.c.close();
};

exports.desainer = async (browser, langkah) => {
  log("\n=== FASE desainer ===");
  const { p } = await sesi(browser, "designer@kainnusantara.id");
  await view(p, "my-desk", KSC);
  await dump(p, "my-desk");
  const A = { akun: "designer@", layar: "Meja Saya (desainer)", p: "my-desk" };
  await langkah(p, { ...A, nama: "25_desainer_desain_saya_panel", q: "desain_saya", pola: /DSR-00002/, tombol: "my-desk-detail-action", apa: "panel desain di tempat (milik saya)" });
  await langkah(p, { ...A, nama: "26_desainer_desain_bebas_panel", q: "desain_bebas", pola: /DSR-00003/, tombol: "my-desk-detail-action", apa: "panel desain di tempat (belum ditugaskan)" });
  await p.context().close();
};

exports.sample = async (browser, langkah) => {
  log("\n=== FASE sample ===");
  const { p } = await sesi(browser, "sampleadmin@kainnusantara.id");
  await view(p, "sample-admin-desk", KSC);
  await dump(p, "sample-desk");
  const A = { akun: "sampleadmin@", layar: "Meja Sample", p: "sample-desk" };
  await langkah(p, { ...A, nama: "27_sample_pratinjau", q: "bayar_sampel", pola: /SOS-00002/, apa: "pratinjau pesanan sample berbayar" });
  await langkah(p, { ...A, nama: "28_sample_batalkan_dialog_alasan", q: "bayar_sampel", pola: /SOS-00002/, tombol: "sample-desk-detail-action-0", apa: "dialog alasan pembatalan (TIDAK dikonfirmasi)" });
  await p.context().close();
};

exports.cutting = async (browser, langkah) => {
  log("\n=== FASE cutting ===");
  const { p } = await sesi(browser, "sampleadmin@kainnusantara.id");
  await view(p, "sample-orders", KSC);
  await tid(p, "sample-tab-desk").click(); await sleep(4000);
  await dump(p, "cutting");
  const A = { akun: "sampleadmin@", layar: "Pesanan Sample › Meja Cutting", p: "cutting" };
  await langkah(p, { ...A, nama: "29_cutting_to_receive_pratinjau", q: "to_receive", pola: /SOS-00003/, apa: "pratinjau pesanan sample dari baris to_receive" });
  await langkah(p, { ...A, nama: "30_cutting_ready_pratinjau", q: "ready", pola: /SOS-00004/, apa: "pratinjau pesanan sample dari baris ready" });
  await p.context().close();
};

exports.banding = async (browser, langkah) => {
  log("\n=== FASE banding ===");
  const { p } = await sesi(browser, "whadmin@kainnusantara.id");
  await view(p, "logistics", KSC);
  const g0 = p._galat.length;
  const kartu = p.locator("text=KSC/LG-00001").first();
  if (await kartu.count()) { await kartu.click(); await sleep(3500); await shot(p, "31_banding_logistik_rincian_layar_asal"); await periksaDialog(p, "31"); }
  else log("  TIDAK BISA DIPOTRET: KSC/LG-00001 tidak tampak di layar Logistik. Isi: " + (await teks(p.locator("main"))).slice(0, 400));
  await galatBaru(p, "31", g0); await p.context().close();
  const m = await sesi(browser, "md@kainnusantara.id");
  await view(m.p, "rnd-samples", KSC);
  const g1 = m.p._galat.length;
  await m.p.getByRole("tab", { name: /Uji Ulang/ }).first().click().catch(() => m.p.locator("text=Uji Ulang").first().click().catch(() => {})); await sleep(3500);
  let k2 = m.p.locator("text=KSC/SMP-00001").first();
  if (!(await k2.count())) { await m.p.getByRole("tab", { name: /Daftar/ }).first().click().catch(() => {}); await sleep(3000); k2 = m.p.locator("text=KSC/SMP-00001").first(); }
  if (await k2.count()) { await k2.click(); await sleep(3500); await shot(m.p, "32_banding_sample_panel_layar_asal"); await periksaDialog(m.p, "32"); }
  else log("  TIDAK BISA DIPOTRET: KSC/SMP-00001 tidak tampak di R&D. Isi: " + (await teks(m.p.locator("main"))).slice(0, 400));
  await galatBaru(m.p, "32", g1); await m.c.close();
};

exports.inbox = async (browser) => {
  log("\n=== FASE inbox (MENGUBAH data peraga: menyetujui satu SO lewat Pusat Persetujuan) ===");
  const { p } = await sesi(browser, "manager@kainnusantara.id");
  await view(p, "approval-inbox", KSC);
  await tid(p, "approval-inbox-tab-sales_order").click(); await sleep(2500);
  const tombol = p.locator('[data-testid^="approval-inbox-review-"]');
  log(`  Pesanan Penjualan: ${await tombol.count()} baris di daftar`);
  if ((await tombol.count()) < 2) { log("  TIDAK BISA DIPOTRET: kurang dari dua SO menunggu di Pusat Persetujuan"); return; }
  const g0 = p._galat.length;
  await tombol.first().click(); await sleep(3500);
  const j1 = await teks(p.locator('[data-testid="decision-modal-title"]'));
  log(`  [33] keputusan pertama terbuka: ${j1}; antrean "${await teks(p.locator('[data-testid="decision-queue-pos"]'))}"`);
  await shot(p, "33_inbox_keputusan_pertama"); await periksaDialog(p, "33");
  await tid(p, "decision-modal-notes").fill("Disetujui — tangkapan layar Meja gelombang 3");
  await tid(p, "decision-modal-approve").click(); await sleep(4000);
  const dlg = p.locator('[data-testid="decision-modal"]');
  if (!(await dlg.count())) { log("  TEMUAN: sesudah keputusan pertama, dialog tidak lanjut ke item berikutnya"); await shot(p, "34_inbox_sesudah_putus_tanpa_dialog"); return; }
  const j2 = await teks(p.locator('[data-testid="decision-modal-title"]'));
  const aktif = await tid(p, "decision-modal-approve").isEnabled();
  const aktifTolak = await tid(p, "decision-modal-reject").isEnabled();
  const cat = await tid(p, "decision-modal-notes").inputValue();
  log(`  [34] keputusan kedua terbuka: ${j2}; antrean "${await teks(p.locator('[data-testid="decision-queue-pos"]'))}"; tombol Setujui aktif=${aktif}, Tolak aktif=${aktifTolak}; catatan="${cat}" (kosong=${cat === ""}); kesalahan="${await teks(p.locator('[data-testid="decision-modal-error"]'))}"`);
  await shot(p, "34_inbox_keputusan_kedua_bersih"); await periksaDialog(p, "34");
  await galatBaru(p, "inbox", g0);
  await tutupDialog(p); await p.context().close();
};
