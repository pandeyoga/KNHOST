// S3 · HARGA KHUSUS UNTUK SATU PESANAN — ajukan di checkout → Manajer putus di Pusat Persetujuan → bila ditolak, sales memilih.
//
//   node docs/pelatihan/2026-12-17_sales/uji/S3_harga_khusus.js
//
// Akun: sales@ (Ayu) membuat SO 1 roll HANAMI 12986 COKSU A untuk "Latihan C · Toko Kain Permata" dan meminta harga khusus
// di checkout · manager@ (Dewi) menyetujui di Pusat Persetujuan (pengaju ≠ pemutus) · SO kedua (disiapkan lewat API resmi
// akun sales@) ditolak manajer → sales memilih [Lanjut harga normal]. Hasil: uji/hasil/S3/hasil.json + tangkapan layar.
const path = require("path");
const { Run, rp } = require(path.join(__dirname, "lib.js"));
const L = require(path.join(__dirname, "lib_c.js"));
const { siapkan } = require(path.join(__dirname, "siapkan_c.js"));

const HARGA_MINTA = 18500;
const ALASAN = "Order rutin 1 roll; toko sebelah menawar Rp 18.500/yard";
const HARGA_TOLAK = 16000;
const ALASAN_TOLAK = "Pelanggan minta Rp 16.000/yard karena pesaing banting harga";
const CATATAN_TOLAK = "Di bawah batas harga PT — tawarkan Rp 18.500 atau lanjut harga normal";

const entriHk = (so) => (so.pending_approvals || []).filter((p) => p.type === "special_price").slice(-1)[0];

/** Manajer: Pusat Persetujuan → cari nomor SO → [Tinjau & Putuskan] → jendela keputusan. */
async function tinjau(r, so, entry) {
  await r.tid("nav-approval-inbox").click();
  await r.tid("approval-inbox-view").waitFor({ timeout: 20000 });
  await r.idle(800);
  await r.tid("approval-inbox-search").fill(so.number);
  await r.idle(600);
  const item = r.tid(`approval-inbox-item-${entry.id}`);
  await item.waitFor({ timeout: 20000 });
  const teks = await L.isi(item);
  await r.tid(`approval-inbox-review-${entry.id}`).click();
  await r.tid("decision-special-price").waitFor({ timeout: 20000 });
  await r.idle(600);
  return teks;
}

(async () => {
  L.bersihkanHasil("S3");
  const r = await new Run("S3", "Harga khusus untuk satu pesanan").start();
  L.percepat(r);
  const ctx = {};
  const step = async (...a) => { if (!(await r.step(...a))) throw new Error(`langkah ${a[0]} gagal — alur dihentikan`); };
  try {
    await step(0, "Pelatih", "Persiapan (API): toko latihan 'Latihan C · Toko Kain Permata' milik sales@ + produk ber-stok",
      "Toko ada, dipegang sales@, termin tempo 30 hari; produk punya roll bebas di Jakarta", async () => {
        const o = await siapkan();
        ctx.toko = { ...L.TOKO.harga, id: o.toko.harga.id };
        ctx.prod = o.produk;
        const batal = await L.batalkanSoLama(ctx.toko.id, "Latihan C: SO latihan S3 jalan sebelumnya, booking dilepas");
        return `${batal.length ? `SO lama dibatalkan: ${batal.join(", ")} · ` : ""}${o.toko.harga.kode} ${ctx.toko.nama} · ${ctx.prod.name} ${rp(ctx.prod.harga)}/${ctx.prod.base_unit}`;
      });

    await step(1, "Sales", "POS: toko → 1 roll → keranjang → Checkout → [Lanjut] → kartu barang [Minta Harga Khusus] → isi *Harga diminta* dan *Alasan (wajib)*",
      "Jendela 'Minta harga khusus untuk pesanan ini': harga normal, persen & selisih, kalimat 'Berlaku hanya untuk pesanan ini'", async () => {
        await L.masuk(r, "sales");
        await L.mulaiPos(r, ctx.toko);
        const t = await L.tambahRoll(r, ctx.prod, 1);
        await r.tid("floating-cart-button").click();
        await r.tid("checkout-step-1").waitFor();
        await r.tid("checkout-next").click();
        await r.tid("checkout-step-2").waitFor();
        await r.idle(600);
        const btn = r.tid(`request-special-price-${ctx.prod.id}`);
        await btn.waitFor({ timeout: 15000 });
        await btn.click();
        const modal = r.tid("order-price-request-modal");
        await modal.waitFor();
        await r.tid("order-price-request-price").fill(String(HARGA_MINTA));
        await r.tid("order-price-request-reason").fill(ALASAN);
        const pct = await L.tungguTeksId(r, "order-price-request-pct", /dari harga normal/);
        const isiModal = await L.isi(modal);
        L.assert(/Berlaku hanya untuk pesanan ini/.test(isiModal), `kalimat aturan: ${isiModal.slice(0, 200)}`);
        await L.potret(r, "sales-minta-harga-khusus", [r.tid("order-price-request-pct"), r.tid("order-price-request-save")]);
        ctx.subtotal = t.subtotal;
        return `${pct} · ${isiModal.slice(0, 260)}`;
      });

    await step(2, "Sales", "Klik [Simpan] → [Lanjut] ke Tinjau → [Buat Sales Order]",
      "Pemberitahuan 'KSC/SO-… dibuat (…) (harga normal) — harga khusus diminta untuk pesanan ini; belum masuk gudang sampai Manajer memutuskan.'", async () => {
        await r.tid("order-price-request-save").click();
        const notice = await L.tungguTeksId(r, `cart-item-sp-notice-${ctx.prod.id}`, /./);
        await r.tid("checkout-next").click();
        await r.tid("checkout-step-3").waitFor();
        await r.tid("credit-gate-box").waitFor({ timeout: 20000 });
        await r.idle(800);
        await r.tid("checkout-submit").click();
        if (await r.tid("mixed-lot-modal").isVisible({ timeout: 3000 }).catch(() => false)) await r.tid("mixed-lot-confirm").click();
        const msg = await L.tungguTeksId(r, "system-notice-text", /KSC\/SO-\d+ dibuat/, 30000);
        L.assert(/harga khusus diminta untuk pesanan ini/.test(msg), `pemberitahuan: ${msg}`);
        const so = L.soByNumber(msg.match(/KSC\/SO-\d+/)[0]);
        const e = entriHk(so);
        L.assert(e && e.status === "pending", `entri harga khusus: ${JSON.stringify(e)}`);
        L.assert(so.status === "reserved" && (so.sub_status || []).includes("menunggu_approval_harga"),
          `status SO ${so.status} · sub ${so.sub_status}`);
        L.assert(Number(so.items[0].price) === Number(ctx.prod.harga), `harga baris ${so.items[0].price} (harus normal)`);
        ctx.so = so; ctx.entry = e;
        await L.potret(r, "sales-so-dibuat-menunggu-harga", [r.tid("system-notice-text"), r.tid(`order-card-${so.id}`)], { tanpaGulir: true });
        return `${notice} → ${msg} · status ${so.status} (${(so.sub_status || []).join(",")}) · harga baris ${rp(so.items[0].price)}`;
      });

    await step(3, "Sales", "Penjualan › Pesanan → cari nomor SO → [Lihat detail & aksi] → kartu Persetujuan",
      "Entri 'Persetujuan Harga Khusus' berlencana MENUNGGU (harga normal dicoret → harga diminta); Sales tidak punya tombol Setujui/Tolak", async () => {
        await L.bukaSo(r, ctx.so);
        const ent = r.tid(`so-appr-entry-${ctx.entry.id}`);
        await ent.waitFor({ timeout: 20000 });
        const t = await L.isi(ent);
        L.assert(/Persetujuan Harga Khusus/.test(t) && /Menunggu/i.test(t), `entri: ${t}`);
        L.assert(!(await r.tid(`so-appr-approve-${ctx.entry.id}`).count()), "tombol Setujui tampil untuk Sales");
        // Kontrol di server: Sales memutus sendiri → ditolak (izin order.approve tidak ada).
        let tolak = "";
        try { await (await L.api("sales")).post(`/sales-orders/${ctx.so.id}/approvals/${ctx.entry.id}/decide`, { decision: "approve", notes: "" }, L.KSC); }
        catch (e) { tolak = `${e.status}`; }
        L.assert(tolak === "403", `Sales memutus sendiri tidak ditolak 403 (${tolak || "lolos"})`);
        const sub = await L.isi(r.tid("order-detail-panel")).catch(() => "");
        await L.potret(r, "sales-detail-menunggu", [ent]);
        return `${t} · API putus oleh sales@ → ${tolak} · ${(sub.match(/Menunggu[^·]{0,40}/) || [""])[0]}`;
      });

    await step(4, "Manajer", "Pusat Persetujuan → cari nomor SO → [Tinjau & Putuskan]",
      "Jendela keputusan: harga normal → diminta (persen), selisih total, batas booking stok, alasan pengajuan, tombol Setujui / Tolak", async () => {
        await L.masuk(r, "manager");
        const baris = await tinjau(r, ctx.so, ctx.entry);
        const box = await L.isi(r.tid("decision-special-price"));
        L.assert(/harga normal/.test(box) && /diminta/.test(box), `kotak harga: ${box}`);
        await L.potret(r, "manajer-tinjau-harga-khusus", [r.tid("decision-special-price"), r.tid("decision-modal-approve")]);
        return `${baris} · ${box}`;
      });

    await step(5, "Manajer", "Klik [Setujui]",
      "Notifikasi 'KSC/SO-… disetujui.'; harga baris SO berubah ke harga disetujui; SO naik ke Disetujui", async () => {
        await r.tid("decision-modal-approve").click();
        const t = await L.tungguToast(r, /disetujui/, 20000);
        const so = L.soDoc(ctx.so.id);
        const e = (so.pending_approvals || []).find((p) => p.id === ctx.entry.id);
        L.assert(e && e.status === "approved", `entri ${e && e.status}`);
        L.assert(Number(so.items[0].price) === HARGA_MINTA, `harga baris ${so.items[0].price}`);
        ctx.soOk = so;
        return `${t} · entri ${e.status} oleh ${e.decided_by} · status SO ${so.status} · harga ${rp(so.items[0].price)} · grand total ${rp(so.grand_total)}`;
      });

    await step(6, "Sales", "Buka lagi detail SO (Penjualan › Pesanan)",
      "Entri 'Persetujuan Harga Khusus' DISETUJUI (diputuskan Manajer); baris barang memakai harga khusus; grand total turun", async () => {
        await L.masuk(r, "sales");
        await L.bukaSo(r, ctx.so);
        const ent = r.tid(`so-appr-entry-${ctx.entry.id}`);
        await ent.waitFor({ timeout: 20000 });
        const t = await L.isi(ent);
        L.assert(/Disetujui/i.test(t), `entri: ${t}`);
        const gt = await L.isi(r.tid("order-grand-total"));
        const src = r.tid(`order-item-price-source-${ctx.prod.id}`);
        const badge = (await src.count()) ? await L.isi(src) : "";
        await L.potret(r, "sales-detail-disetujui", [ent, r.tid("order-grand-total")]);
        return `${t} · grand total ${gt}${badge ? ` · sumber harga '${badge}'` : ""}`;
      });

    await step(7, "Pelatih", "Persiapan (API, akun sales@): SO kedua 1 roll dengan permintaan harga khusus yang terlalu rendah",
      "SO kedua berstatus menunggu ACC harga khusus", async () => {
        const so = await L.buatSoApi(ctx.toko, ctx.prod, 1, "NET30", { price: HARGA_TOLAK, reason: ALASAN_TOLAK });
        ctx.so2 = L.soDoc(so.id);
        ctx.entry2 = entriHk(ctx.so2);
        L.assert(ctx.entry2 && ctx.entry2.status === "pending", "entri harga khusus SO kedua tidak menunggu");
        return `${ctx.so2.number} · ${ctx.so2.status} · minta ${rp(HARGA_TOLAK)}`;
      });

    await step(8, "Manajer", "Pusat Persetujuan → SO kedua → [Tinjau & Putuskan] → isi alasan penolakan → [Tolak]",
      "Notifikasi 'KSC/SO-… ditolak.'; entri berstatus Ditolak dengan catatan pemutus", async () => {
        await L.masuk(r, "manager");
        await tinjau(r, ctx.so2, ctx.entry2);
        await r.tid("decision-modal-notes").fill(CATATAN_TOLAK);
        await r.tid("decision-modal-reject").click();
        const t = await L.tungguToast(r, /ditolak/, 20000);
        const e = (L.soDoc(ctx.so2.id).pending_approvals || []).find((p) => p.id === ctx.entry2.id);
        L.assert(e && e.status === "rejected", `entri ${e && e.status}`);
        return `${t} · catatan '${e.decision_notes}'`;
      });

    await step(9, "Sales", "Buka detail SO kedua → kartu Persetujuan",
      "Entri DITOLAK + 'Catatan pemutus'; tiga pilihan: [Ajukan harga lain] · [Lanjut harga normal (Rp …)] · [Batalkan pesanan]", async () => {
        await L.masuk(r, "sales");
        await L.bukaSo(r, ctx.so2);
        const box = r.tid(`so-appr-rejected-actions-${ctx.entry2.id}`);
        await box.waitFor({ timeout: 20000 });
        const t = await L.isi(r.tid(`so-appr-entry-${ctx.entry2.id}`));
        L.assert(/Ditolak/i.test(t) && /Catatan pemutus/.test(t), `entri: ${t}`);
        const b = await L.isi(box);
        L.assert(/Ajukan harga lain/.test(b) && /Lanjut harga normal/.test(b) && /Batalkan pesanan/.test(b), `pilihan: ${b}`);
        await L.potret(r, "sales-ditolak-tiga-pilihan", [box, r.tid(`so-appr-decision-notes-${ctx.entry2.id}`)]);
        return `${t} · ${b}`;
      });

    await step(10, "Sales", "Klik [Lanjut harga normal (Rp …)]",
      "Pesan 'Lanjut dengan harga normal — pesanan lanjut (dilepas ke gudang otomatis bila sudah diperiksa Admin Sales).'; SO Disetujui dengan harga normal", async () => {
        await r.tid(`so-appr-keep-normal-${ctx.entry2.id}`).click();
        const msg = await L.tungguTeksId(r, "so-appr-msg", /Lanjut dengan harga normal/, 20000);
        await r.idle(800);
        const so = L.soDoc(ctx.so2.id);
        L.assert(Number(so.items[0].price) === Number(ctx.prod.harga), `harga baris ${so.items[0].price}`);
        L.assert(so.status !== "cancelled" && !(so.sub_status || []).includes("menunggu_approval_harga"), `status SO ${so.status} · sub ${so.sub_status}`);
        await L.potret(r, "sales-lanjut-harga-normal", [r.tid("so-appr-msg")]);
        return `${msg} · status ${so.status} (${(so.sub_status || []).join(",") || "-"}) · harga ${rp(so.items[0].price)}`;
      });
  } catch (e) {
    r.note(String(e.message || e));
  } finally {
    r.note(`konteks: SO setuju ${ctx.so ? ctx.so.number : "-"} · SO tolak ${ctx.so2 ? ctx.so2.number : "-"}`);
    await r.finish();
  }
})();
