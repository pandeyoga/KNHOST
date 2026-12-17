// S4 · BAYAR DULU (CBD / DP) — instruksi bayar → Lapor bayar → Finance terima → pesanan lepas ke gudang sendiri.
//
//   node docs/pelatihan/2026-12-17_sales/uji/S4_bayar_dulu.js
//
// Akun: sales2@ (Bima Saputra, sales) · salesadmin@ (Admin Sales) · finance@ (Finance). Toko latihan "Latihan B · Toko
// Kain Cahaya" (profil kredit: termin CBD/DP50, bawaan CBD) disiapkan `siapkan_b.js`. Setiap jalan membuat SO baru.
// Hasil: uji/hasil/S4/hasil.json + tangkapan layar.
const fs = require("fs");
const path = require("path");
const { Run, assert, rp, num, mongo } = require(path.join(__dirname, "lib.js"));
const L = require(path.join(__dirname, "lib_b.js"));
const { siapkan } = require(path.join(__dirname, "siapkan_b.js"));

const rupiahLayar = (n) => rp(n).replace("Rp ", "");

/** Bukti transfer contoh (PNG) untuk diunggah di Lapor bayar. */
async function buatBukti(r, so) {
  const f = path.join(r.dir, "bukti-transfer-contoh.png");
  const pg = await r.ctx.newPage();
  await pg.setViewportSize({ width: 420, height: 260 });
  await pg.setContent(`<div style="font-family:Arial;padding:18px;border:2px solid #0060AF;height:210px">
    <div style="color:#0060AF;font-weight:bold;font-size:18px">m-BCA · Transfer Berhasil</div>
    <p style="font-size:13px">Ke: BCA 7415595554 · PT Sukacita<br>Dari: TOKO KAIN CAHAYA<br>Nominal: <b>${rp(so.grand_total)}</b><br>
    Berita: ${so.number}<br>Ref: LATIHB-${so.number.replace(/\D/g, "")}</p><p style="font-size:11px;color:#777">Contoh bukti untuk pelatihan</p></div>`);
  await pg.screenshot({ path: f });
  await pg.close();
  return f;
}

(async () => {
  L.bersihkanHasil("S4");
  const r = await new Run("S4", "Bayar dulu (CBD/DP): instruksi bayar → Lapor bayar → Finance terima").start();
  const ctx = {};
  // Hanya saat menyusun uji: KN_LANJUT_SO=<id SO> KN_LANJUT_DARI=<n> → lewati langkah 1…n-1 (SO & laporan dibaca dari DB).
  const LANJUT = process.env.KN_LANJUT_SO || "";
  const DARI = Number(process.env.KN_LANJUT_DARI || 4);
  const step = async (...a) => {
    if (LANJUT && a[0] >= 1 && a[0] < DARI) {
      if (a[0] === 1) {
        ctx.so = L.soDoc(LANJUT);
        ctx.rep = mongo(`return db.payment_reports.find({order_id:"${LANJUT}"},{_id:0}).sort({created_at:-1}).limit(1).toArray()[0]`);
        r.note(`LANJUT ${ctx.so.number} dari langkah ${DARI}`);
      }
      return;
    }
    if (!(await r.step(...a))) throw new Error(`langkah ${a[0]} gagal — alur dihentikan`);
  };
  let rek = null;   // rekening penerimaan yang sementara ditandai tampil di dokumen pelanggan
  try {
    await step(0, "Pelatih", "Persiapan (API): toko latihan bayar-dulu milik sales2@ + produk ber-stok",
      "Toko 'Latihan B · Toko Kain Cahaya' termin CBD/DP50 (bawaan CBD); produk punya roll bebas di Jakarta", async () => {
        Object.assign(ctx, await siapkan());
        const mgr = await L.api("manager");
        const prof = await mgr.get(`/customers/${ctx.cahaya.id}/credit-profile?entity_id=${L.KSC}`, L.KSC);
        assert(prof.effective.default_term_code === "CBD", `termin bawaan ${prof.effective.default_term_code}`);
        return `${ctx.cahaya.code} ${ctx.cahaya.name} · termin ${prof.effective.allowed_term_codes.join("/")} · ${ctx.produk.name} ${rp(ctx.produk.harga)}/${ctx.produk.base_unit}`;
      });

    await step(1, "Sales", "Penjualan › POS: Lokasi Jakarta, cari toko → [Pilih] → [Buka katalog]; produk → [Beli per Roll] 1 roll → keranjang → Checkout: [Lanjut] → termin terisi CBD, *Cara bayar* Transfer bank → [Lanjut] (Review)",
      "Review: Termin 'CBD — Bayar Sebelum Kirim' dan kotak merah 'Termin CBD … wajib dibayar 100% (Rp …) sebelum kirim'", async () => {
        await L.masuk(r, "sales2");
        await L.mulaiPos(r, ctx.cahaya);
        const t = await L.tambahRoll(r, ctx.produk, 1);
        await r.tid("floating-cart-button").click();
        await r.tid("checkout-step-1").waitFor();
        await r.tid("checkout-next").click();
        await r.tid("checkout-step-2").waitFor();
        await r.idle(800);
        const termin = await L.isiLayar(r.tid("payment-term-select"));
        assert(/CBD/.test(termin), `termin checkout: ${termin}`);
        await L.pilihTeks(r, "payment-method-select", /^Transfer bank/);
        await L.tungguTeksId(r, "checkout-payment-destination", /BCA/, 20000);
        await r.tid("checkout-next").click();
        await r.tid("checkout-step-3").waitFor();
        await r.tid("credit-gate-box").waitFor({ timeout: 20000 });
        await r.idle(800);
        const pb = await L.tungguTeksId(r, "checkout-pay-before-dispatch", /wajib dibayar 100%/, 15000);
        ctx.grand = num(await r.text("cart-grand-total"));
        await L.potret(r, "checkout-review-cbd", [r.tid("checkout-pay-before-dispatch"), r.tid("cart-grand-total")]);
        return `1 roll · subtotal ${rp(t.subtotal)} · ${termin} · ${pb}`;
      });

    await step(2, "Sales", "Klik [Buat Sales Order]",
      "Pemberitahuan 'KSC/SO-… dibuat …'; SO berstatus Dipesan (stok dicadangkan, belum ada jurnal)", async () => {
        await r.tid("checkout-submit").click();
        if (await r.tid("mixed-lot-modal").isVisible({ timeout: 3000 }).catch(() => false)) await r.tid("mixed-lot-confirm").click();
        const msg = await L.tungguTeksId(r, "system-notice-text", /KSC\/SO-\d+ dibuat/, 30000);
        const so = L.soByNumber(msg.match(/KSC\/SO-\d+/)[0]);
        assert(so && so.payment_term_code === "CBD", `SO ${so && so.number} termin ${so && so.payment_term_code}`);
        assert(so.status === "reserved", `status ${so.status}`);
        ctx.so = so;
        await L.potret(r, "so-dibuat", [r.tid("system-notice-text")]);
        const je = mongo(`return db.journal_entries.countDocuments({source_id:"${so.id}"})`);
        assert(je === 0, `SO baru sudah berjurnal ${je}`);
        return `${msg} · status ${so.status} · grand ${rp(so.grand_total)}`;
      });

    await step(3, "Admin Sales", "Meja Admin Sales › Antrean 'Perlu diperiksa & dilepas ke gudang' → cari nomor SO → [Periksa & lepas] → [Periksa & lepas ke gudang]",
      "Notifikasi '… menunggu pembayaran dicek Finance; dilepas ke gudang otomatis sesudah bayar diterima.' — SO tidak dilepas, tertahan bayar", async () => {
        await L.masuk(r, "salesadmin");
        await r.tid("sales-admin-desk").waitFor({ timeout: 20000 });
        const q = r.tid("desk-queue-perlu_verifikasi");
        await q.waitFor({ timeout: 20000 });
        const cari = r.tid("desk-search-perlu_verifikasi");
        if (await cari.isVisible().catch(() => false)) { await cari.fill(ctx.so.number); await r.idle(500); }
        const row = q.locator(`[data-testid$="-row-${ctx.so.id}"]`).first();
        await row.waitFor({ timeout: 20000 });
        const aksi = q.locator(`[data-testid$="-action-${ctx.so.id}"]`).first();
        await aksi.click();
        await r.tid("verify-dialog").waitFor();
        await r.tid("verify-checklist").waitFor({ timeout: 20000 }).catch(() => {});
        await r.idle(600);
        await L.potret(r, "admin-periksa-dialog", [r.tid("verify-submit")]);
        await r.tid("verify-submit").click();
        const msg = await L.tungguToast(r, /menunggu pembayaran dicek Finance/, 20000);
        await L.sleep(200);
        await L.potret(r, "admin-menunggu-bayar", [L.toastLoc(r, /menunggu pembayaran/)]);
        const so = L.soDoc(ctx.so.id);
        assert(so.status === "approved" && so.pay_hold && [].concat(so.sub_status || []).includes("menunggu_bayar"), `SO ${so.status} ${so.sub_status} pay_hold=${!!so.pay_hold}`);
        const tugas = mongo(`return db.wms_tasks.countDocuments({order_id:"${ctx.so.id}",flow_type:"outbound"})`);
        assert(tugas === 0, "tugas gudang sudah lahir padahal belum dibayar");
        ctx.so = so;
        return `${msg} · status ${so.status}/${so.sub_status} · batas bayar ${so.pay_hold.due_at.slice(0, 10)} · wajib ${rp(so.pay_hold.required)}`;
      });

    await step(4, "Sales", "Penjualan › Pesanan → cari nomor SO → klik barisnya → [Lihat detail & aksi]",
      "Status 'Disetujui · Menunggu bayar'; panel 'Bayar sebelum gudang': 'Tertahan — belum dibayar sesuai termin', wajib/sudah/kurang, 'Batas bayar … · sisa 3 hari', tombol [Lapor bayar]", async () => {
        // Data acuan: rekening belum "Tampil di dokumen pelanggan" → kode bayar tidak tampil. Ditandai sementara, lalu
        // dikembalikan sesudah tangkapan layar langkah 5 (lihat temuan_b.md).
        rek = await L.setelRekening({ holder_name: "PT Sukacita", show_on_documents: true }, "Latihan B: instruksi bayar tampil (sementara)");
        r.note(`Rekening ${rek.id} sementara: ${JSON.stringify(rek.lama)} → ${JSON.stringify(rek.kini)}`);
        assert(rek.kini.show_on_documents, "rekening belum tampil di dokumen");
        await L.masuk(r, "sales2");
        await r.ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: L.BASE }).catch(() => {});
        await L.bukaSo(r, ctx.so);
        await r.tid("so-detail-popup").waitFor({ timeout: 20000 });
        const gate = await L.tungguTeksId(r, "so-gate-title", /Bayar sebelum gudang/, 20000);
        const ringkas = await L.isiLayar(r.tid("so-gate-summary"));
        const batas = await L.isiLayar(r.tid("so-gate-batas"));
        assert(/Tertahan/.test(ringkas), `panel: ${ringkas}`);
        await r.tid("so-gate-lapor-open").waitFor();
        await L.potret(r, "sales-bayar-sebelum-gudang", [r.tid("so-gate")]);
        return `${gate} · ${ringkas} · ${batas}`;
      });

    await step(5, "Sales", "Gulir ke kartu 'Instruksi Pembayaran' → [Salin instruksi bayar] → tempel di WA pelanggan",
      "Cara bayar Transfer bank · Rekening tujuan BCA 7415595554 · 'Pembayaran sebelum kirim Rp …' · Kode bayar KN-…; pesan 'Instruksi bayar disalin.'", async () => {
        const ins = r.tid("order-payment-instruction");
        await ins.waitFor({ timeout: 20000 });
        await r.page.locator('[data-testid^="order-pay-code-"]').first().waitFor({ timeout: 20000 });
        const insTxt = await L.isiLayar(ins);
        await r.tid("copy-payment-instruction").click();
        const flash = await L.tungguTeksId(r, "copy-payment-instruction-flash", /disalin/i, 10000);
        await L.potret(r, "sales-instruksi-bayar", [ins]);
        ctx.kode = (insTxt.match(/Kode bayar:\s*(\S+)/) || [])[1] || "";
        const pulih = await L.setelRekening(rek.lama, "Latihan B: kembalikan rekening seperti data acuan");
        r.note(`Rekening dikembalikan: ${JSON.stringify(pulih.kini)}`);
        assert(JSON.stringify(pulih.kini) === JSON.stringify(rek.lama), "rekening belum kembali seperti semula");
        rek = null;
        return `${insTxt.slice(0, 260)} · ${flash}`;
      });

    await step(6, "Sales", "Pelanggan sudah transfer → klik [Lapor bayar] → isi *Nominal ditransfer*, *Tanggal transfer*, *Cara bayar*, *Rekening tujuan*, *No. referensi*, unggah *Bukti bayar* → [Kirim ke Finance]",
      "Pemberitahuan 'Laporan bayar dikirim ke Finance'; baris laporan berstatus menunggu — Sales TIDAK melihat tombol Terima", async () => {
        const bukti = await buatBukti(r, ctx.so);
        if (!(await r.tid("so-gate-lapor-open").isVisible().catch(() => false))) { await L.masuk(r, "sales2"); await L.bukaSo(r, ctx.so); }
        await r.tid("so-gate-lapor-open").click();
        await r.tid("lapor-bayar-modal").waitFor();
        await r.idle(800);
        const v = await r.tid("lapor-bayar-amount").inputValue();
        const nominal = /^\d+(\.\d+)?$/.test(v.trim()) ? Number(v) : num(v);
        assert(Math.abs(nominal - ctx.so.grand_total) <= 1, `nominal bawaan ${nominal} ≠ ${ctx.so.grand_total}`);
        ctx.nominalLayar = v;
        if (!(await L.isiLayar(r.tid("lapor-bayar-method"))).match(/Transfer/i)) await L.pilihTeks(r, "lapor-bayar-method", /Transfer/i);
        await L.tungguTeksId(r, "lapor-bayar-account", /BCA/, 15000);
        await r.tid("lapor-bayar-reference").fill(`LATIHB-${ctx.so.number.replace(/\D/g, "")}`);
        await r.tid("lapor-bayar-note").fill("Pelanggan kirim bukti lewat WA");
        await r.tid("lapor-bayar-file").setInputFiles(bukti);
        await r.tid("lapor-bayar-file-name").waitFor();
        await L.potret(r, "sales-lapor-bayar-form", [r.tid("lapor-bayar-submit")]);
        await r.tid("lapor-bayar-submit").click();
        const msg = await L.tungguToast(r, /Laporan bayar dikirim ke Finance/, 30000);
        await r.tid("pay-report-list").waitFor({ timeout: 20000 });
        const rep = mongo(`return db.payment_reports.find({order_id:"${ctx.so.id}"},{_id:0}).sort({created_at:-1}).limit(1).toArray()[0]`);
        assert(rep && rep.status === "menunggu" && (rep.attachments || []).length > 0, `laporan ${rep && rep.status}`);
        ctx.rep = rep;
        const baris = r.tid(`pay-report-${rep.id}`);
        await baris.waitFor();
        const status = await L.isiLayar(r.tid(`pay-report-${rep.id}-status`));
        const terimaTampil = await r.tid(`pay-report-${rep.id}-terima`).count();
        assert(terimaTampil === 0, "Sales melihat tombol Terima");
        await L.potret(r, "sales-laporan-terkirim", [baris, L.toastLoc(r, /Laporan bayar/)]);
        return `${msg} · ${rep.number} ${rp(rep.amount)} · status layar '${status}' · tombol Terima untuk Sales: tidak ada`;
      });

    await step(7, "Finance", "Keuangan › Beranda Keuangan › tab Meja Keuangan → kartu 'Uang masuk perlu dicatat': baris KSC/LB-… 'Menunggu dicek' → [Putuskan] → periksa bukti → [Terima] → [Ya, terbitkan kwitansi]",
      "Pemberitahuan 'Kwitansi KSC/AR-… terbit · Pesanan dilepas ke gudang.' Buku: Bank (D) / Uang Muka Pelanggan 2-1400 (K)", async () => {
        await L.masuk(r, "finance");
        await L.bukaMenu(r, "finance-tower", "finance-desk", "keuangan");
        await r.tid("finance-desk").waitFor({ timeout: 20000 });
        const q = r.tid("fin-desk-queue-uang_masuk");
        await q.waitFor({ timeout: 30000 });
        const cari = r.tid("fin-desk-search-uang_masuk");
        if (await cari.isVisible().catch(() => false)) { await cari.fill(ctx.rep.number); await r.idle(500); }
        const row = r.tid(`fin-desk-uang_masuk-row-${ctx.rep.id}`);
        await row.waitFor({ timeout: 20000 });
        const aksi = r.tid(`fin-desk-uang_masuk-action-${ctx.rep.id}`);
        await L.potret(r, "fin-antrean-lapor-bayar", [row]);
        await aksi.click();
        const terima = r.tid(`pay-report-${ctx.rep.id}-terima`);
        await terima.waitFor({ timeout: 20000 });
        await r.idle(800);
        await L.potret(r, "fin-putuskan-laporan", [terima]);
        await terima.click();
        await r.tid("pay-report-confirm").waitFor();
        const konf = await L.isiLayar(r.tid("pay-report-confirm"));
        await r.tid("pay-report-confirm-confirm").click();
        const msg = await L.tungguToast(r, /Kwitansi .* terbit/, 30000);
        await L.sleep(200);
        await L.potret(r, "fin-kwitansi-terbit", [L.toastLoc(r, /Kwitansi/)]);
        const rep = mongo(`return db.payment_reports.findOne({id:"${ctx.rep.id}"},{_id:0,status:1,receipt_id:1,receipt_number:1})`);
        assert(rep.status === "diterima" && rep.receipt_id, `laporan ${rep.status}`);
        const je = mongo(`const rc=db.ar_receipts.findOne({id:"${rep.receipt_id}"},{_id:0,journal_entry_id:1,cash_txn_id:1})||{};
          return db.journal_entries.find({status:{$ne:"void"},$or:[{id:rc.journal_entry_id||"-"},{source_id:{$in:["${rep.receipt_id}",rc.cash_txn_id||"-"]}}]},{_id:0,number:1,lines:1}).toArray()`);
        const baris = je.flatMap((j) => j.lines.map((l) => `${l.account_code} ${Number(l.debit) ? "D" : "K"} ${rp(Number(l.debit) || Number(l.credit))}`));
        assert(baris.some((b) => /^2-1400 K/.test(b)), `jurnal kwitansi: ${baris.join(" · ")}`);
        ctx.receipt = rep.receipt_number; ctx.jurnal = `${je.map((j) => j.number).join(",")}: ${baris.join(" · ")}`;
        return `${konf.slice(0, 200)} → ${msg} · jurnal ${ctx.jurnal}`;
      });

    await step(8, "Sales", "Kembali ke Penjualan › Pesanan → SO yang sama → tab 'Perjalanan Pesanan'",
      "Tahan bayar terbuka: SO 'Terkonfirmasi' (dilepas ke gudang), tugas ambil gudang lahir; kwitansi tercatat di pesanan", async () => {
        const so = L.soDoc(ctx.so.id);
        assert(so.status === "confirmed" && !so.pay_hold, `SO ${so.status} pay_hold=${JSON.stringify(so.pay_hold)}`);
        const tugas = mongo(`return db.wms_tasks.countDocuments({order_id:"${ctx.so.id}",flow_type:"outbound"})`);
        assert(tugas > 0, "tugas ambil gudang belum lahir");
        await L.masuk(r, "sales2");
        await L.bukaSo(r, ctx.so, { penuh: false });
        await r.tid("order-pane-journey").click();
        await r.idle(1500);
        const pane = await L.isiLayar(r.tid("order-side-pane"));
        await L.potret(r, "sales-perjalanan-lepas", [r.tid("order-side-pane")]);
        return `status ${so.status}/${so.sub_status || "-"} · tugas gudang ${tugas} · panel: ${pane.slice(0, 300)}`;
      });
  } catch (e) {
    r.note("berhenti: " + (e && e.message ? e.message : e));
  }
  if (rek) {   // langkah gagal di tengah: rekening tetap dikembalikan
    try { const p = await L.setelRekening(rek.lama, "Latihan B: kembalikan rekening seperti data acuan"); r.note(`Rekening dikembalikan (akhir): ${JSON.stringify(p.kini)}`); }
    catch (e) { r.note(`GAGAL mengembalikan rekening: ${e.message}`); }
  }
  if (ctx.so) r.note(`SO ${ctx.so.number} · ${ctx.so.id} · kode bayar ${ctx.kode || "-"} · laporan ${ctx.rep ? ctx.rep.number : "-"} · kwitansi ${ctx.receipt || "-"} · jurnal ${ctx.jurnal || "-"}`);
  fs.writeFileSync(path.join(r.dir, "konteks.json"), JSON.stringify({ so: ctx.so && { id: ctx.so.id, number: ctx.so.number },
    laporan: ctx.rep && { id: ctx.rep.id, number: ctx.rep.number }, kwitansi: ctx.receipt || "", jurnal: ctx.jurnal || "" }, null, 2));
  await r.finish();
})();
