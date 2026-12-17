// S6 · MENAGIH — pengingat, janji bayar, uang masuk dicatat Finance, Sales melihat lunas & capaiannya.
//
//   node docs/pelatihan/2026-12-17_sales/uji/S6_menagih.js
//
// Persiapan (API resmi, tidak dipotret): sales@ membuat SO 1 roll HANAMI 12986 COKSU A termin NET 14 untuk
// "Latihan C · Toko Tekstil Berkah" → salesadmin@ periksa & lepas → warehouse@ ambil → manager@ pengecualian muat akhir
// (roll latihan tanpa RFID) → warehouse@ kirim (Surat Jalan terbit, piutang lahir).
// Layar: sales@ di Keuangan › Piutang › Penagihan & Penerimaan (tandai diingatkan, catat janji bayar) · finance@ mencatat
// kwitansi · sales@ melihat SO Lunas, janji "Ditepati", dan kartu Beranda "Capaian & Insentif Saya".
// Hasil: uji/hasil/S6/hasil.json + tangkapan layar.
const path = require("path");
const { Run, rp } = require(path.join(__dirname, "lib.js"));
const L = require(path.join(__dirname, "lib_c.js"));
const { siapkan } = require(path.join(__dirname, "siapkan_c.js"));

const besokWib = () => new Date(Date.now() + 7 * 3600e3 + 24 * 3600e3).toISOString().slice(0, 10);
const tglId = (iso) => new Date(`${iso}T00:00:00+07:00`).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Jakarta" });

async function bukaPenagihan(r, grup = "keuangan") {
  await L.bukaMenu(r, "ar-aging", "collection-worklist", grup);
  await r.tid("collection-worklist").waitFor({ timeout: 20000 });
  await r.page.waitForFunction(() => !document.querySelector('[data-testid="collection-loading"]'), null, { timeout: 20000 });
  await r.idle(400);
}

(async () => {
  L.bersihkanHasil("S6");
  const r = await new Run("S6", "Menagih: pengingat, janji bayar, uang masuk, capaian").start();
  L.percepat(r);
  const ctx = {};
  const step = async (...a) => { if (!(await r.step(...a))) throw new Error(`langkah ${a[0]} gagal — alur dihentikan`); };
  try {
    await step(0, "Pelatih", "Persiapan (API): SO 1 roll termin NET 14 untuk 'Latihan C · Toko Tekstil Berkah' → periksa & lepas → ambil → kirim",
      "Surat Jalan terbit; SO Dikirim, belum dibayar; piutang jatuh tempo 14 hari lagi", async () => {
        const o = await siapkan();
        ctx.toko = { ...L.TOKO.tagih, id: o.toko.tagih.id };
        ctx.prod = o.produk;
        const so = await L.buatSoApi(ctx.toko, ctx.prod, 1, "NET14");
        const { so: kirim, sj } = await L.kirimSoApi(so.id);
        ctx.so = kirim;
        ctx.sisa = L.sisaSo(so.id);
        L.assert(ctx.sisa > 0, `sisa tagihan ${ctx.sisa}`);
        return `${kirim.number} · status ${kirim.status} · SJ ${sj.shipment_no || sj.number} · sisa ${rp(ctx.sisa)}`;
      });

    await step(1, "Sales", "Keuangan › Piutang › tab Penagihan & Penerimaan",
      "KPI Total Tagihan (AR) · Jatuh Tempo (Lewat Tempo) · Perlu Diingatkan; tabel 'Reminder Penagihan' memuat baris toko: Belum Lunas, Jatuh Tempo, '14h lagi'", async () => {
        await L.masuk(r, "sales");
        await bukaPenagihan(r);
        const row = r.tid(`collection-row-${ctx.so.id}`);
        await row.waitFor({ timeout: 20000 });
        const t = await L.isi(row);
        L.assert(t.includes(ctx.toko.nama) && t.includes(ctx.so.number), `baris: ${t}`);
        L.assert(t.includes(rp(ctx.sisa).replace("Rp ", "")), `nominal ${rp(ctx.sisa)} tidak tampil: ${t}`);
        const kpi = `${await L.isi(r.tid("collection-total"))} · ${await L.isi(r.tid("collection-overdue"))} · ${await L.isi(r.tid("collection-need-reminder"))}`;
        await L.potret(r, "sales-daftar-tagih", [row, r.tid("collection-need-reminder")]);
        return `${kpi} || ${t}`;
      });

    await step(2, "Sales", "Hubungi toko (WA/telepon), lalu klik ikon lonceng [Tandai sudah diingatkan] di baris itu",
      "Pesan hijau '<toko> ditandai sudah diingatkan.'; baris bertanda '· diingatkan' dan ikon centang hijau", async () => {
        await r.tid(`collection-mark-${ctx.so.id}`).click();
        const msg = await L.tungguTeksId(r, "collection-notice", /ditandai sudah diingatkan/, 20000);
        await r.tid(`collection-reminded-${ctx.so.id}`).waitFor({ timeout: 20000 });
        const t = await L.isi(r.tid(`collection-row-${ctx.so.id}`));
        L.assert(/diingatkan/.test(t), `baris: ${t}`);
        await r.page.evaluate(() => window.scrollTo(0, 0));
        await L.potret(r, "sales-sudah-diingatkan", [r.tid("collection-notice"), r.tid(`collection-row-${ctx.so.id}`)], { tanpaGulir: true });
        return `${msg} · ${t}`;
      });

    await step(3, "Sales", "Klik ikon telepon [Catat tindak lanjut] → *Catatan* → *Hasil* = Dijanjikan bayar → *Tanggal janji* (besok) → *Nominal janji* (terisi sisa tagihan)",
      "Jendela 'Tindak Lanjut Penagihan — <toko>' dengan isian Tanggal janji & Nominal janji (wajib)", async () => {
        await r.tid(`collection-followup-${ctx.so.id}`).click();
        await r.tid("worklist-followup-modal").waitFor();
        await r.tid("worklist-followup-note").fill("Pak Rudi janji transfer penuh besok pagi lewat BCA");
        await L.pilihTeks(r, "worklist-followup-outcome", /Dijanjikan bayar/);
        await r.tid("worklist-followup-promise-fields").waitFor();
        ctx.janji = besokWib();
        await L.pilihTanggal(r, "worklist-followup-promise-date", ctx.janji);
        const nom = await r.tid("worklist-followup-promise-amount").inputValue();
        L.assert(Math.abs(L.num(nom) - Math.round(ctx.sisa)) <= 1 || Math.abs(Number(nom) - ctx.sisa) < 0.01, `nominal janji ${nom} ≠ ${ctx.sisa}`);
        await L.potret(r, "sales-catat-janji-bayar", [r.tid("worklist-followup-promise-fields"), r.tid("worklist-followup-submit")]);
        return `${await L.isi(r.tid("worklist-followup-modal"))}`.slice(0, 400);
      });

    await step(4, "Sales", "Klik [Simpan]",
      "Pesan 'Tindak lanjut untuk <toko> dicatat.'; janji tersimpan bertanggal & bernominal, status Menunggu", async () => {
        await r.tid("worklist-followup-submit").click();
        const msg = await L.tungguTeksId(r, "collection-notice", /Tindak lanjut untuk .* dicatat/, 20000);
        const fu = L.mongo(`return db.collection_followups.find({order_id:"${ctx.so.id}",outcome:"promised"},{_id:0}).sort({created_at:-1}).limit(1).toArray()[0]`);
        L.assert(fu && fu.promise_date === ctx.janji && Number(fu.promise_amount) > 0, `janji: ${JSON.stringify(fu)}`);
        ctx.fu = fu;
        return `${msg} · janji ${rp(fu.promise_amount)} · ${fu.promise_date}`;
      });

    await step(5, "Finance", "Keuangan › Piutang › Penagihan & Penerimaan → baris SO → ikon dompet [Terima pembayaran] → alokasi = sisa, *No. referensi* mutasi bank",
      "Form 'Terima pembayaran': pelanggan, rekening penerima, alokasi ke SO = sisa tagihan, total diterima", async () => {
        await L.masuk(r, "finance");
        await bukaPenagihan(r);
        const row = r.tid(`collection-row-${ctx.so.id}`);
        await row.waitFor({ timeout: 20000 });
        await row.scrollIntoViewIfNeeded();
        await r.tid(`collection-pay-${ctx.so.id}`).click();
        await r.tid("ar-receipt-modal").waitFor();
        const alloc = r.tid(`ar-receipt-alloc-${ctx.so.id}`);
        await alloc.waitFor({ timeout: 20000 });
        await r.page.waitForFunction(() => !document.querySelector('[data-testid="ar-receipt-account-loading"]'), null, { timeout: 20000 });
        await r.idle(800);
        await alloc.fill(String(Math.round(ctx.sisa)));
        await r.tid("ar-receipt-reference").fill("TRF-LATIHAN-C-S6");
        await r.idle(900);
        const a = Number(await alloc.inputValue());
        L.assert(Math.abs(a - ctx.sisa) < 0.01, `alokasi ${a} ≠ ${ctx.sisa}`);
        const tot = await L.isi(r.tid("ar-receipt-total"));
        const rek = await L.isi(r.tid("ar-receipt-account-field")).catch(() => "");
        await L.potret(r, "finance-terima-pembayaran", [alloc, r.tid("ar-receipt-total"), r.tid("ar-receipt-submit")]);
        return `alokasi ${a} · total ${tot} · rekening ${rek}`;
      });

    await step(6, "Finance", "Klik [Simpan kwitansi] → periksa kalimat konfirmasi → [Ya, simpan]",
      "Pesan hijau 'Kwitansi KSC/AR-… (Rp …) dicatat …'; baris SO hilang dari daftar tagih; SO Lunas", async () => {
        await r.tid("ar-receipt-submit").click();
        await r.tid("ar-receipt-confirm").waitFor({ timeout: 15000 });
        const konf = await L.isi(r.tid("ar-receipt-confirm-message")).catch(() => "");
        await r.tid("ar-receipt-confirm-confirm").click();
        const msg = await L.tungguTeksId(r, "collection-notice", /Kwitansi .*AR-\d+/, 30000);
        await r.idle(800);
        L.assert(!(await r.tid(`collection-row-${ctx.so.id}`).count()), "baris SO masih tampil di daftar tagih");
        const so = L.soDoc(ctx.so.id);
        L.assert(so.payment_status === "paid" && L.sisaSo(ctx.so.id) <= 0.01, `SO ${so.payment_status} sisa ${L.sisaSo(ctx.so.id)}`);
        return `${konf} → ${msg} · status bayar ${so.payment_status}`;
      });

    await step(7, "Sales", "Penjualan › Pesanan → cari nomor SO",
      "Kartu SO berlencana 'Lunas'; tahap Dikirim", async () => {
        await L.masuk(r, "sales");
        await L.bukaMenu(r, "sales-orders", "", "penjualan");
        await r.tid("orders-search-input").fill(ctx.so.number);
        await r.idle(1200);
        const card = r.tid(`order-card-${ctx.so.id}`);
        await card.waitFor({ timeout: 20000 });
        const t = await L.isi(card);
        L.assert(/Lunas/.test(t), `kartu SO: ${t}`);
        await L.potret(r, "sales-so-lunas", [card]);
        return t;
      });

    await step(8, "Sales", "Penjualan › Pelanggan → cari toko → kartu pelanggan → bagian [Tindak lanjut]",
      "Janji 'Janji Rp … · <tanggal>' berlencana 'Ditepati' (uang masuk sebelum tanggal janji); juga catatan 'diingatkan'", async () => {
        await L.bukaMenu(r, "customers-crm", "", "penjualan");
        await r.tid("customer-search").fill(ctx.toko.nama);
        await r.idle(1000);
        await r.tid(`customer-row-${ctx.toko.id}`).click();
        const chip = r.tid("customer-360-tab-tindak_lanjut");
        await chip.waitFor({ timeout: 20000 });
        await chip.click();
        await r.idle(800);
        const pill = r.tid(`customer-360-promise-status-${ctx.fu.id}`);
        await pill.waitFor({ timeout: 20000 });
        const st = await L.isi(pill);
        L.assert(/Ditepati/.test(st), `status janji: ${st}`);
        const janji = await L.isi(r.tid(`customer-360-promise-${ctx.fu.id}`));
        await L.potret(r, "sales-janji-ditepati", [r.tid(`customer-360-promise-${ctx.fu.id}`), pill]);
        return `${janji} · ${st}`;
      });

    await step(9, "Sales", "Beranda → kartu 'Capaian & Insentif Saya' (bulan berjalan)",
      "Omzet bersih, uang masuk, % target, 'Komisi berjalan (hitungan otomatis)' bulan ini — termasuk SO yang baru dilunasi", async () => {
        await r.tid("nav-home").click().catch(async () => { await r.go("home"); });
        const card = r.tid("sales-home-my-incentive");
        await card.waitFor({ timeout: 25000 });
        await r.page.waitForFunction(() => !document.querySelector('[data-testid="sales-home-my-incentive-loading"]'), null, { timeout: 25000 });
        await r.idle(800);
        const t = await L.isi(card);
        L.assert(t.length > 40 && !/Memuat capaian/.test(t), `kartu: ${t}`);
        await L.potret(r, "sales-capaian-insentif", [card]);
        return t.slice(0, 500);
      });
  } catch (e) {
    r.note(String(e.message || e));
  } finally {
    r.note(`konteks: SO ${ctx.so ? ctx.so.number : "-"} · toko ${ctx.toko ? ctx.toko.nama : "-"}`);
    await r.finish();
  }
})();
