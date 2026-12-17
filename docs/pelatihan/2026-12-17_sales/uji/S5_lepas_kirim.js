// S5 · PERIKSA & LEPAS KE GUDANG → KIRIM PER MUATAN → DITERIMA.
//
//   node docs/pelatihan/2026-12-17_sales/uji/S5_lepas_kirim.js
//
// Akun: sales2@ (Bima Saputra) membuat SO 2 roll untuk "Latihan B · Toko Tekstil Mawar" (termin NET 30) · salesadmin@
// memeriksa & melepas · warehouse@ mengambil & mengirim dua muatan (dua Surat Jalan) · manager@ memberi pengecualian
// Pemeriksaan Muat Akhir (roll latihan belum bertag RFID) · sales2@ memantau Perjalanan Pesanan · salesadmin@ menandai
// diterima. Buku dicek: jurnal hanya lahir di Surat Jalan. Hasil: uji/hasil/S5/hasil.json + tangkapan layar +
// konteks.json (SO dipakai retur S7).
const fs = require("fs");
const path = require("path");
const { Run, assert, rp, num, mongo } = require(path.join(__dirname, "lib.js"));
const L = require(path.join(__dirname, "lib_b.js"));
const { siapkan } = require(path.join(__dirname, "siapkan_b.js"));

function jurnalSo(soId) {
  return mongo(`const sids=db.shipments.find({order_id:"${soId}"},{_id:0,id:1}).toArray().map(x=>x.id);
    return db.journal_entries.find({status:{$ne:"void"},$or:[{source_id:"${soId}"},{source_id:{$in:sids}}]},
      {_id:0,number:1,source_type:1,source_id:1,lines:1}).sort({created_at:1}).toArray()`);
}
const teksJe = (je) => `${je.number} ${je.lines.map((l) => `${l.account_code} ${Number(l.debit) ? "D" : "K"} ${rp(Number(l.debit) || Number(l.credit))}`).join(" · ")}`;

(async () => {
  L.bersihkanHasil("S5");
  const r = await new Run("S5", "Periksa & lepas ke gudang → kirim per muatan → diterima").start();
  const ctx = {};
  const step = async (...a) => { if (!(await r.step(...a))) throw new Error(`langkah ${a[0]} gagal — alur dihentikan`); };
  try {
    await step(0, "Pelatih", "Persiapan (API): toko kredit latihan milik sales2@ + produk ber-stok",
      "Toko 'Latihan B · Toko Tekstil Mawar' (NET 30); produk punya ≥ 2 roll bebas di Jakarta", async () => {
        Object.assign(ctx, await siapkan());
        return `${ctx.mawar.code} ${ctx.mawar.name} · ${ctx.produk.name}`;
      });

    await step(1, "Sales", "Penjualan › POS: toko Latihan B · Toko Tekstil Mawar → 2 roll → Checkout (termin NET 30) → [Buat Sales Order]",
      "Pemberitahuan 'KSC/SO-… dibuat (Dipesan · Siap disahkan)'; SO masuk antrean Admin Sales", async () => {
        await L.masuk(r, "sales2");
        await L.mulaiPos(r, ctx.mawar);
        const t = await L.tambahRoll(r, ctx.produk, 2);
        await r.tid("floating-cart-button").click();
        await r.tid("checkout-step-1").waitFor();
        await r.tid("checkout-next").click();
        await r.tid("checkout-step-2").waitFor();
        await r.idle(800);
        const termin = await L.isiLayar(r.tid("payment-term-select"));
        assert(/NET 30/i.test(termin), `termin: ${termin}`);
        await r.tid("checkout-next").click();
        await r.tid("checkout-step-3").waitFor();
        await r.tid("credit-gate-box").waitFor({ timeout: 20000 });
        await r.idle(800);
        await r.tid("checkout-submit").click();
        if (await r.tid("mixed-lot-modal").isVisible({ timeout: 3000 }).catch(() => false)) await r.tid("mixed-lot-confirm").click();
        const msg = await L.tungguTeksId(r, "system-notice-text", /KSC\/SO-\d+ dibuat/, 30000);
        const so = L.soByNumber(msg.match(/KSC\/SO-\d+/)[0]);
        assert(so && so.status === "reserved", `SO ${so && so.status}`);
        ctx.so = so;
        ctx.rolls = so.allocations.flatMap((a) => a.rolls || []);
        assert(ctx.rolls.length === 2, `roll dicadangkan ${ctx.rolls.length}`);
        await L.potret(r, "sales-so-dibuat", [r.tid("system-notice-text")]);
        return `${msg} · ${termin} · roll ${ctx.rolls.map((x) => `${x.roll_no} (${x.length ?? x.qty ?? ""})`).join(", ")} · subtotal ${rp(t.subtotal)}`;
      });

    await step(2, "Admin Sales", "Meja Admin Sales › tab Antrean → kartu 'Perlu diperiksa & dilepas ke gudang': cari nomor SO → [Periksa & lepas]",
      "Jendela 'Periksa & lepas ke gudang · KSC/SO-…': Data Pesanan (kiri) + Daftar Periksa (kanan) semuanya hijau", async () => {
        await L.masuk(r, "salesadmin");
        await r.tid("sales-admin-desk").waitFor({ timeout: 20000 });
        const q = r.tid("desk-queue-perlu_verifikasi");
        await q.waitFor({ timeout: 20000 });
        const cari = r.tid("desk-search-perlu_verifikasi");
        if (await cari.isVisible().catch(() => false)) { await cari.fill(ctx.so.number); await r.idle(500); }
        const row = q.locator(`[data-testid$="-row-${ctx.so.id}"]`).first();
        await row.waitFor({ timeout: 20000 });
        const aksi = q.locator(`[data-testid$="-action-${ctx.so.id}"]`).first();
        await L.potret(r, "admin-antrean-periksa", [row, aksi]);
        await aksi.click();
        await r.tid("verify-dialog").waitFor();
        await r.tid("verify-checklist").waitFor({ timeout: 20000 }).catch(() => {});
        await r.idle(600);
        const cl = await L.isiLayar(r.tid("verify-dialog"));
        assert(/Alamat & penerima lengkap/.test(cl) && /Syarat pembayaran dipilih/.test(cl), `daftar periksa: ${cl.slice(0, 200)}`);
        return cl.slice(0, 400);
      });

    await step(3, "Admin Sales", "Isi *Catatan pemeriksaan* → klik [Periksa & lepas ke gudang]",
      "Notifikasi 'KSC/SO-… diperiksa & dilepas ke gudang — tugas ambil sudah lahir.'; SO Terkonfirmasi. Buku: belum ada jurnal", async () => {
        await r.tid("verify-note").fill("Alamat & termin dicek, pelanggan minta kirim dua kali");
        await r.tid("verify-submit").click();
        const msg = await L.tungguToast(r, /dilepas ke gudang/, 20000);
        await L.sleep(200);
        await L.potret(r, "admin-dilepas", [L.toastLoc(r, /dilepas ke gudang/)]);
        const so = L.soDoc(ctx.so.id);
        assert(so.status === "confirmed", `status ${so.status}`);
        ctx.task = L.tugasGudang(ctx.so.id);
        assert(ctx.task, "tugas ambil gudang tidak lahir");
        assert(jurnalSo(ctx.so.id).length === 0, "lepas ke gudang membuat jurnal");
        return `${msg} · status ${so.status} · tugas ${ctx.task.id} ${ctx.task.quantity}`;
      });

    await step(4, "Gudang", "Gudang & Logistik › Operasi Gudang › tab Barang Keluar → cari nomor SO → tugasnya → ketik nomor roll 1 → Enter → [Kirim Pengambilan]; ulangi untuk roll 2",
      "Notifikasi 'Pengambilan tercatat · Terkumpul … dari …'; tugas berstatus Pengemasan (siap kirim)", async () => {
        await L.masuk(r, "warehouse");
        await L.bukaTugasGudang(r, ctx.so, ctx.task);
        for (const x of ctx.rolls) await L.ambilRoll(r, ctx.task, x.roll_no);
        const tk = L.tugasGudang(ctx.so.id);
        assert(tk.status === "packing", `tugas ${tk.status} ${tk.picked_qty}/${tk.quantity}`);
        await L.potret(r, "gudang-terambil", [r.tid("outbound-task-panel")]);
        return `tugas ${tk.status} ${tk.picked_qty}/${tk.quantity}`;
      });

    await step(5, "Gudang", "Coba kirim: isi jumlah = panjang roll 1 → [Kirim Sebagian] → [Kirim Sekarang]",
      "Ditolak: roll belum bertag RFID aktif — jalankan Final Loading Check dengan pengecualian berizin", async () => {
        const len1 = Number(ctx.rolls[0].length ?? ctx.rolls[0].qty);
        ctx.len1 = len1;
        await r.tid("dispatch-qty-input").fill(String(len1));
        await r.tid(`dispatch-partial-${ctx.task.id}`).click();
        await r.tid("outbound-dispatch-confirm").waitFor();
        await r.tid("outbound-dispatch-confirm-confirm").click();
        const err = await L.tungguTeksId(r, "outbound-scan-error", /RFID|Loading Check/i, 20000);
        assert(!mongo(`return db.shipments.countDocuments({order_id:"${ctx.so.id}"})`), "surat jalan terbit tanpa loading check");
        await L.potret(r, "gudang-kirim-ditolak-rfid", [r.tid("outbound-scan-error"), r.tid("loading-check-panel")]);
        return err;
      });

    await step(6, "Manajer", "Manajer membuka tugas yang sama → Pemeriksaan Muat Akhir: isi alasan → [Override]",
      "Kotak 'OVERRIDE oleh …' tercatat (pengecualian berizin, beralasan)", async () => {
        await L.masuk(r, "manager");
        await L.bukaTugasGudang(r, ctx.so, ctx.task);
        const t = await L.overrideMuat(r, "Roll latihan belum bertag RFID, muatan dicek manual oleh supervisor");
        return t;
      });

    await step(7, "Gudang", "Gudang lagi → tugas SO → isi jumlah = panjang roll 1 → [Kirim Sebagian] → [Kirim Sekarang] (muatan pertama)",
      "Notifikasi 'Barang terkirim · No. Surat Jalan KSC/SJ-…'; panel 'Terkirim Sebagian'; SO Dikirim sebagian. Buku: jurnal pendapatan & HPP untuk muatan ini", async () => {
        await L.masuk(r, "warehouse");
        await L.bukaTugasGudang(r, ctx.so, ctx.task);
        const t = await L.kirim(r, ctx.task, ctx.len1);
        const sj = mongo(`return db.shipments.find({order_id:"${ctx.so.id}"},{_id:0,id:1,shipment_no:1,status:1}).sort({created_at:1}).toArray()`);
        assert(sj.length === 1, `SJ ${sj.length}`);
        ctx.sj1 = sj[0];
        const so = L.soDoc(ctx.so.id);
        assert(so.status === "partially_shipped", `status ${so.status}`);
        const je = jurnalSo(ctx.so.id);
        assert(je.some((j) => j.source_type === "shipment_revenue") && je.some((j) => j.source_type === "shipment_cogs"), `jurnal ${je.map((j) => j.source_type)}`);
        ctx.je1 = je.map(teksJe).join(" | ");
        await L.potret(r, "gudang-muatan-1", [L.toastLoc(r, /Barang terkirim/), r.tid("outbound-task-panel")]);
        return `${t} · status SO ${so.status} · ${ctx.je1}`;
      });

    await step(8, "Gudang", "Muatan kedua: [Kirim Semua] → [Kirim Sekarang]",
      "Surat Jalan kedua KSC/SJ-…; panel 'Terkirim Penuh!' dengan daftar Surat Jalan per muatan; SO Dikirim", async () => {
        const t = await L.kirim(r, ctx.task, null);
        const sj = mongo(`return db.shipments.find({order_id:"${ctx.so.id}"},{_id:0,id:1,shipment_no:1,status:1}).sort({created_at:1}).toArray()`);
        assert(sj.length === 2, `SJ ${sj.length}`);
        ctx.sj = sj;
        const so = L.soDoc(ctx.so.id);
        assert(so.status === "shipped", `status ${so.status}`);
        await r.tid(`outbound-sj-${ctx.task.id}`).waitFor({ timeout: 15000 }).catch(() => {});
        await r.idle(800);
        const panel = await L.isiLayar(r.tid("outbound-task-panel"));
        const je = jurnalSo(ctx.so.id);
        ctx.je = je.map(teksJe);
        await L.potret(r, "gudang-muatan-2", [r.tid(`outbound-sj-${ctx.task.id}`)]);
        return `${t} · ${sj.map((x) => x.shipment_no).join(" + ")} · status ${so.status} · jurnal ${je.length} · panel: ${panel.slice(0, 200)}`;
      });

    await step(9, "Sales", "Sales: Penjualan › Pesanan → cari nomor SO → klik barisnya → tab 'Perjalanan Pesanan'",
      "Perjalanan pesanan: tahap Dikirim, dua Surat Jalan, progres gudang — tanpa membuka layar gudang; Sales tidak punya tombol Tandai Diterima", async () => {
        await L.masuk(r, "sales2");
        await L.bukaSo(r, ctx.so, { penuh: false });
        await r.tid("order-pane-journey").click();
        await r.tid("order-journey-panel").waitFor({ timeout: 20000 });
        await r.tid("journey-current").waitFor({ timeout: 20000 });
        await r.idle(1200);
        const cur = await L.isiLayar(r.tid("journey-current"));
        const isi = await L.isiLayar(r.tid("order-journey-panel"));
        assert(ctx.sj.every((x) => isi.includes(x.shipment_no)) || /Dikirim/.test(cur), `perjalanan: ${isi.slice(0, 300)}`);
        await L.potret(r, "sales-perjalanan", [r.tid("journey-current")]);
        // Sales tidak punya izin "Serahkan / kirim" (order.deliver): tombol Tandai Diterima tidak ada.
        await r.tid("order-pane-detail").click();
        await r.idle(500);
        await r.tid("so-open-full-detail").click();
        await r.tid("so-detail-popup").waitFor({ timeout: 15000 });
        await r.idle(1000);
        const tombol = await r.tid(`mark-delivered-button-${ctx.so.id}`).count();
        assert(tombol === 0, "Sales melihat tombol Tandai Diterima");
        return `${cur} · SJ di panel: ${ctx.sj.filter((x) => isi.includes(x.shipment_no)).map((x) => x.shipment_no).join(", ") || "-"} · tombol Tandai Diterima untuk Sales: tidak ada · ${isi.slice(0, 260)}`;
      });

    await step(10, "Admin Sales", "Pelanggan konfirmasi barang sampai → Admin Sales: Penjualan › Pesanan → SO → [Lihat detail & aksi] → [Tandai Diterima (Selesai)]",
      "Pemberitahuan 'Order KSC/SO-… ditandai DITERIMA (Selesai).'; SO Selesai. Buku: tidak ada jurnal baru", async () => {
        await L.masuk(r, "salesadmin");
        await L.bukaSo(r, ctx.so);
        const b = r.tid(`mark-delivered-button-${ctx.so.id}`);
        await b.waitFor({ timeout: 20000 });
        const nJe = jurnalSo(ctx.so.id).length;
        await b.click();
        const msg = await L.tungguTeksId(r, "system-notice-text", /DITERIMA/, 20000);
        await r.idle(800);
        const so = L.soDoc(ctx.so.id);
        assert(so.status === "done", `status ${so.status}`);
        assert(jurnalSo(ctx.so.id).length === nJe, "tandai diterima membuat jurnal");
        await L.potret(r, "admin-diterima", [r.tid("system-notice-text")]);
        return `${msg} · status ${so.status} · jurnal tetap ${nJe}`;
      });
  } catch (e) {
    r.note("berhenti: " + (e && e.message ? e.message : e));
  }
  if (ctx.so) r.note(`SO ${ctx.so.number} (${ctx.so.id}) · SJ ${(ctx.sj || []).map((x) => x.shipment_no).join(", ")} · jurnal: ${(ctx.je || []).join(" | ")}`);
  fs.writeFileSync(path.join(r.dir, "konteks.json"), JSON.stringify({ so: ctx.so && { id: ctx.so.id, number: ctx.so.number },
    rolls: ctx.rolls, sj: ctx.sj || [], jurnal: ctx.je || [] }, null, 2));
  await r.finish();
})();
