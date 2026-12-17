// S2 · BUAT PESANAN DI POS & GERBANG KREDIT — PT Sukacita, dijalankan LEWAT LAYAR oleh setiap peran.
//
//   Sales: POS "Mulai jualan" (lokasi gudang + toko) → katalog → Beli per Roll → keranjang → Checkout → kotak Kredit
//   "Kredit Tertahan" (eksposur melewati plafon khusus Rp 5.000.000) → [Ajukan izin kredit] → Manajer menyetujui di
//   Keuangan › Piutang › Kredit & Plafon → Sales [Periksa ulang kredit] → [Buat Sales Order] → SO "Dipesan".
//
//   node docs/pelatihan/2026-12-17_sales/uji/siapkan_a.js      (sekali; aman diulang)
//   node docs/pelatihan/2026-12-17_sales/uji/S2_pos_kredit.js
//
// Hasil: uji/hasil/S2/hasil.json + tangkapan layar.
const { Run, api, assert, sleep } = require("./lib");
const A = require("./lib_a");
const { KSC, TOKO, custByName, isi, potret, bukaMenu, tungguTeks, masuk, jendelaLain, mongo, rp, num } = A;

const TOKO_S2 = TOKO.kredit;

(async () => {
  A.bersihkanHasil("S2");
  const r = await new Run("S2", "Buat pesanan di POS & gerbang kredit").start();
  const http4xx = A.rekam4xx(r);
  const ctx = {};
  const step = async (...a) => { if (!(await r.step(...a))) throw new Error(`langkah ${a[0]} gagal — alur dihentikan`); };
  try {
    // ── 0. PERSIAPAN (API, tidak dipotret) ─────────────────────────────────────────────────────────────────────────
    await step(0, "Pelatih", "Persiapan: toko 'Latihan A · Toko Kain Sinar' dipegang Ayu, plafon khusus Rp 5.000.000; pesanan S2 jalan sebelumnya dibatalkan (eksposur kembali 0)",
      "Plafon khusus berlaku; tidak ada SO terbuka / izin kredit sisa untuk toko ini", async () => {
        const c = custByName(TOKO_S2.nama);
        assert(c, "toko belum ada — jalankan siapkan_a.js");
        assert(c.assigned_sales_id === A.userId("sales"), "toko tidak dipegang sales@");
        ctx.cust = c;
        const s = await api("sales");
        const lama = mongo(`return db.sales_orders.find({customer_id:"${c.id}",status:{$in:["reserved","waiting_approval","approved","draft"]}},{_id:0,id:1,number:1}).toArray()`);
        for (const o of lama) {
          await s.post(`/sales-orders/${o.id}/cancel`, { reason: "Latihan A S2: pesanan latihan jalan sebelumnya dibatalkan" }, KSC);
          r.note(`SO latihan lama ${o.number} dibatalkan`);
        }
        const sisaIzin = mongo(`return db.credit_overrides.countDocuments({customer_id:"${c.id}",status:"approved",remaining_amount:{$gt:0}})`);
        assert(!sisaIzin, `masih ada ${sisaIzin} izin kredit bersisa untuk toko ini — kasus lewat plafon tidak akan muncul`);
        const mgr = await api("manager");
        const st = await mgr.get(`/customers/${c.id}/credit-status?entity_id=${KSC}&amount=0&term_code=NET30`, KSC);
        ctx.plafon = Number(st.gate.limit.credit_limit);
        ctx.eksposurAwal = Number(st.gate.exposure.total || 0);
        assert(ctx.plafon === TOKO_S2.plafon, `plafon ${ctx.plafon}`);
        ctx.prod = A.produk();
        return `${c.code} · plafon ${rp(ctx.plafon)} · eksposur awal ${rp(ctx.eksposurAwal)} · ${ctx.prod.name} ${rp(ctx.prod.harga)}/${ctx.prod.base_unit}`;
      });

    // ── 1. SALES: POS ──────────────────────────────────────────────────────────────────────────────────────────────
    await step(1, "Sales", "Masuk sebagai Sales → Penjualan › POS → kotak 'Mulai jualan': *Lokasi gudang* Jakarta, *Pelanggan* ketik 'Toko Kain Sinar' → [Pilih] → [Buka katalog]",
      "Katalog terbuka; bilah pelanggan menyebut toko + 'Plafon Rp 5.000.000 · terpakai Rp 0 · sisa Rp 5.000.000'", async () => {
        await masuk(r, "sales");
        await bukaMenu(r, "sales", "", "penjualan");
        await r.tid("pos-gate").waitFor();
        await A.pilihTeks(r, "pos-gate-site", /Jakarta/);
        await r.tid("pos-gate-customer-search").fill("Toko Kain Sinar");
        const pick = r.tid(`pos-gate-customer-pick-${ctx.cust.id}`);
        await pick.waitFor({ timeout: 15000 });
        await pick.click();
        await r.idle(400);
        await potret(r, "mulai-jualan", [r.tid("pos-gate-site"), r.tid("pos-gate-customer"), r.tid("pos-gate-start")]);
        await r.tid("pos-gate-start").click();
        await r.tid("pos-customer-bar").waitFor({ timeout: 15000 });
        await r.idle(1000);
        const chip = await isi(r.tid("pos-credit-chip"));
        assert(chip.includes("5.000.000"), `chip plafon: ${chip}`);
        ctx.chip = chip;
        return chip;
      });

    await step(2, "Sales", `Cari 'DENIM TENCEL TAUPE' → klik gambar produk → [Beli per Roll] → centang 2 roll teratas (FEFO) → [Tambah ke Keranjang]`,
      "Pemilih roll: '2 roll' dan subtotal = panjang × Rp 25.000; tombol Keranjang melayang berisi barang", async () => {
        const t = await A.tambahRoll(r, ctx.prod, 2, "pilih-roll");
        ctx.subtotal = t.subtotal;
        await r.tid("floating-cart-button").waitFor({ timeout: 10000 });
        return `2 roll · subtotal ${rp(t.subtotal)}`;
      });

    await step(3, "Sales", "Klik [Keranjang] → Checkout langkah 1 (pelanggan & alamat) [Lanjut] → langkah 2 termin 'NET 30' [Lanjut] → langkah 3 Tinjau: baca kotak Kredit",
      "Kotak Kredit 'Kredit Tertahan': eksposur (piutang terkirim + pesanan belum dikirim + pesanan ini) melewati plafon Rp 5.000.000; 'Pesanan belum bisa dibuat: kredit tertahan.'; tombol bawah 'Kredit Tertahan' mati", async () => {
        await A.checkoutLangkah2(r, TOKO_S2.nama);
        const termin = await isi(r.tid("payment-term-select"));
        ctx.termin = termin;
        await A.keLangkah3(r);
        const hasil = await r.text("credit-gate-box-result");
        assert(/Tertahan/i.test(hasil), `hasil kredit: ${hasil}`);
        const why = await r.text("credit-gate-box-reasons");
        assert(/plafon/.test(why), `alasan: ${why}`);
        assert(await r.tid("checkout-submit").isDisabled(), "tombol Buat Sales Order tidak mati");
        ctx.grand = num(await r.text("cart-grand-total"));
        const box = await isi(r.tid("credit-gate-box"));
        const tombol = await isi(r.tid("checkout-submit"));
        await potret(r, "kredit-tertahan", [r.tid("credit-gate-box"), r.tid("checkout-submit")]);
        return `termin ${termin} · grand ${rp(ctx.grand)} · ${box.slice(0, 400)} · tombol '${tombol}'`;
      });

    await step(4, "Sales", "Klik [Ajukan izin kredit (Rp …)] → *Alasan* 'Riwayat bayar baik', *Catatan* → [Ajukan izin]",
      "Pesan hijau 'Izin kredit Rp … diajukan — menunggu keputusan …'; isi keranjang tetap di layar", async () => {
        await r.tid("credit-override-open").click();
        await r.tid("credit-override-modal").waitFor();
        await r.idle(500);
        const nominal = num(await r.tid("credit-override-amount").inputValue().catch(() => "0"));
        await A.pilihTeks(r, "credit-override-reason-code", /Riwayat bayar baik/);
        await r.tid("credit-override-note").fill("Pesanan musim ramai; toko selalu bayar tepat waktu");
        await potret(r, "ajukan-izin", [r.tid("credit-override-reason-code"), r.tid("credit-override-note"), r.tid("credit-override-submit")]);
        await r.tid("credit-override-submit").click();
        const msg = await tungguTeks(r, "credit-override-msg", /diajukan/, 20000);
        ctx.izin = mongo(`return db.credit_overrides.find({customer_id:"${ctx.cust.id}",status:"pending"},{_id:0}).sort({created_at:-1}).limit(1).toArray()[0]||null`);
        assert(ctx.izin, "izin kredit tidak tersimpan");
        assert(Math.abs(Number(ctx.izin.amount) - ctx.grand) <= 1, `nominal izin ${ctx.izin.amount} ≠ ${ctx.grand}`);
        return `${msg} · nominal di form ${rp(nominal)} · lingkup ${ctx.izin.scope || "-"}`;
      });

    // ── 2. MANAJER: putuskan izin kredit ──────────────────────────────────────────────────────────────────────────
    await step(5, "Manajer", "(jendela Manajer) Keuangan › Piutang › tab Kredit & Plafon → cari toko → baris 'Izin Kredit Rp …' → [Setujui] → isi catatan → [Setujui]",
      "Pesan 'Izin kredit Latihan A · Toko Kain Sinar … disetujui.'; baris keluar dari antrean", async () =>
        jendelaLain(r, "manager", async () => {
          await bukaMenu(r, "ar-aging", "credit-overrides", "keuangan");
          await r.tid("credit-desk-search").fill("Toko Kain Sinar");
          const row = r.tid(`credit-desk-row-${ctx.izin.id}`);
          await row.waitFor({ timeout: 45000 });
          const t = await isi(row);
          assert(/Izin Kredit/i.test(t), `baris izin: ${t}`);
          await r.tid(`credit-desk-approve-${ctx.izin.id}`).click();
          await r.tid("credit-desk-decision").waitFor();
          await r.tid("credit-desk-decision-reason").fill("Disetujui: riwayat bayar baik, nilai dalam wewenang manajer");
          await potret(r, "mgr-izin-kredit", [r.tid("credit-desk-decision-reason"), r.tid("credit-desk-decision-confirm")]);
          await r.tid("credit-desk-decision-confirm").click();
          const n = await tungguTeks(r, "credit-desk-notice", /disetujui/, 20000);
          const iz = mongo(`return db.credit_overrides.findOne({id:"${ctx.izin.id}"},{_id:0,status:1,decided_by:1,decided_by_name:1})`);
          assert(iz.status === "approved", `status izin ${iz.status}`);
          return `${t.slice(0, 160)} → ${n}`;
        }));

    // ── 3. SALES: periksa ulang & buat SO ─────────────────────────────────────────────────────────────────────────
    await step(6, "Sales", "Kembali ke layar Sales (keranjang masih terbuka) → [Periksa ulang kredit]",
      "Kotak Kredit 'Kredit Aman' + 'Izin kredit disetujui dipakai pesanan ini (sisa Rp …)'; tombol bawah kembali [Buat Sales Order]", async () => {
        await r.tid("credit-gate-box-recheck").click();
        const hasil = await tungguTeks(r, "credit-gate-box-result", /Aman/i, 20000);
        const lift = await r.text("credit-gate-box-override");
        assert(/Izin kredit disetujui dipakai/.test(lift), `izin: ${lift}`);
        assert(!(await r.tid("checkout-submit").isDisabled()), "tombol Buat Sales Order masih mati");
        await potret(r, "izin-dipakai", [r.tid("credit-gate-box"), r.tid("checkout-submit")]);
        ctx.lift = `${hasil} · ${lift}`;
        return ctx.lift;
      });

    await step(7, "Sales", "Klik [Buat Sales Order] → di Penjualan › Pesanan ketik nomor SO di kotak cari",
      "Pesan 'KSC/SO-… dibuat (Dipesan · Siap disahkan) · PPN … Grand total Rp …'; layar pindah ke Penjualan › Pesanan (dicari nomor SO): tahap 'Dipesan · Siap disahkan', 'Belum bayar'; SO memakai izin kredit, roll dicadangkan, tanpa jurnal", async () => {
        await r.tid("checkout-submit").click();
        if (await r.tid("mixed-lot-modal").isVisible({ timeout: 3000 }).catch(() => false)) {
          r.note("konfirmasi lot campur muncul — dikonfirmasi");
          await r.tid("mixed-lot-confirm").click();
        }
        const msg = await tungguTeks(r, "system-notice-text", /SO-\d+ dibuat/, 30000);
        const no = msg.match(/[A-Z]+\/SO-\d+/)[0];
        const so = A.soByNumber(no);
        assert(so && so.customer_id === ctx.cust.id, `SO ${no} tidak ada`);
        assert(so.status === "reserved", `status SO ${so.status}`);
        assert(so.credit_override_id === ctx.izin.id, `SO tidak memakai izin ${ctx.izin.id}: ${so.credit_override_id}`);
        const je = mongo(`return db.journal_entries.countDocuments({source_id:"${so.id}",status:{$ne:"void"}})`);
        assert(je === 0, `SO baru sudah punya ${je} jurnal`);
        ctx.so = so;
        // Daftar Pesanan sales@ juga memuat pesanan toko latihan lain — saring ke nomor SO ini sebelum dipotret.
        await r.tid("orders-search-input").fill(no);
        await r.idle(1200);
        const card = r.tid(`order-card-${so.id}`);
        await card.waitFor({ timeout: 20000 });
        const kartu = await isi(card);
        assert(/Dipesan/i.test(kartu), `kartu SO: ${kartu}`);
        await potret(r, "so-dibuat", [r.tid("system-notice-text"), card]);
        r.note(`SO ${no}: ${so.items[0].quantity} ${so.items[0].unit} × ${rp(so.items[0].price)} · DPP ${rp(so.net_subtotal)} · PPN ${rp(so.ppn_amount)} · total ${rp(so.grand_total)} · izin ${ctx.izin.id}`);
        return `${msg} · kartu: ${kartu.slice(0, 200)}`;
      });

  } catch (e) {
    r.note("berhenti: " + (e && e.message ? e.message : e));
  }
  if (http4xx.length) r.note(`respons 4xx di layar: ${[...new Set(http4xx)].join(" · ")}`);
  await r.finish();
})();
