// S1 · TOKO DULU, BARU PESAN — PT Sukacita, dijalankan LEWAT LAYAR oleh setiap peran.
//
//   Sales daftar toko baru (nama toko ≠ PIC) → kirim foto toko → Admin Sales memutus verifikasi → pemilih toko di POS
//   ("Milik Anda" · "Lepas" · "Dipegang: …") → Sales [Ajukan pegang] toko lepas → Admin Sales bawaan TIDAK melihat
//   antreannya (izin `sales_force.assign`) → Manajer memutus → toko bisa dipilih Sales.
//
//   node docs/pelatihan/2026-12-17_sales/uji/siapkan_a.js      (sekali; aman diulang)
//   node docs/pelatihan/2026-12-17_sales/uji/S1_toko.js
//
// Hasil: uji/hasil/S1/hasil.json + tangkapan layar.
const path = require("path");
const { Run, api, assert, sleep } = require("./lib");
const A = require("./lib_a");
const { KSC, TOKO, AWALAN, custByName, isi, potret, bukaMenu, tungguTeks, tungguToast, tungguTeksLayar, masuk } = A;

const BARU = { nama: `${AWALAN}Toko Michi`, pic: "Christine", pos: "11220", alamat: "Jl. Pinangsia Raya No. 17, Tambora" };
const FOTO = path.join(A.BAHAN, "foto_toko_michi.jpg");
const GEO = { latitude: -6.1352, longitude: 106.8133, accuracy: 12 };   // Glodok, Jakarta Barat

(async () => {
  A.bersihkanHasil("S1");
  const r = await new Run("S1", "Toko dulu, baru pesan — identitas toko, pemegang, verifikasi, ajukan pegang").start();
  const http4xx = A.rekam4xx(r);
  await r.ctx.grantPermissions(["geolocation"]);
  await r.ctx.setGeolocation(GEO);
  const ctx = {};
  const step = async (...a) => { if (!(await r.step(...a))) throw new Error(`langkah ${a[0]} gagal — alur dihentikan`); };
  try {
    // ── 0. PERSIAPAN (API, tidak dipotret) ─────────────────────────────────────────────────────────────────────────
    await step(0, "Pelatih", "Persiapan: toko lepas latihan benar-benar lepas, toko 'Toko Michi' jalan sebelumnya diarsipkan",
      "Toko Lepas Cempaka tanpa pemegang & tanpa permintaan pegang; nama Toko Michi bebas dipakai", async () => {
        const mgr = await api("manager");
        const adm = await api("admin");
        const s = await api("sales");
        ctx.lepas = custByName(TOKO.lepas.nama);
        assert(ctx.lepas, "toko lepas belum ada — jalankan siapkan_a.js");
        if (ctx.lepas.assigned_sales_id) {
          await mgr.post(`/customers/${ctx.lepas.id}/reassign`, { assigned_sales_id: "", reason: "Latihan A S1: dijadikan lepas lagi" }, KSC);
        }
        const lama = (await s.get("/customer-claims?mine=1&status=diajukan")).items || [];
        for (const k of lama.filter((x) => x.customer_id === ctx.lepas.id)) await s.post(`/customer-claims/${k.id}/cancel`, {});
        const dulu = custByName(BARU.nama);
        if (dulu) {
          const arsip = `${AWALAN}arsip ${new Date().toISOString().slice(5, 16).replace(/[-T:]/g, "")} Toko Michi`;
          await adm.patch(`/customers/${dulu.id}`, { data: { name: arsip, status: "inactive" } }, KSC);
          r.note(`toko jalan sebelumnya ${dulu.code} diarsipkan sebagai "${arsip}"`);
        }
        ctx.hp = "0813" + String(Date.now()).slice(-8);
        ctx.sales2 = custByName(`${"Latihan B"} · Toko Kain Cahaya`);
        return `lepas ${ctx.lepas.code} · HP toko baru ${ctx.hp}`;
      });

    // ── 1. SALES: daftar toko baru ─────────────────────────────────────────────────────────────────────────────────
    await step(1, "Sales", "Masuk sebagai Sales → Penjualan › Pelanggan → [Pelanggan Baru] → isi *Nama toko / brand* = nama orang (Christine), *Nama PIC toko* = Christine, HP, kode pos, alamat → [Buat Pelanggan]",
      "Ditolak di dalam pop-up: 'Nama toko tidak boleh sama dengan nama PIC — isi nama toko/brand, misalnya Toko Michi, PIC Christine.'", async () => {
        await masuk(r, "sales");
        await bukaMenu(r, "customers-crm", "", "penjualan");
        await r.tid("customer-list").waitFor();
        await r.tid("customer-create-button").click();
        await r.tid("customer-form-modal").waitFor();
        await r.tid("customer-name").fill("Christine");
        await r.tid("customer-loc-postal-quick").fill(BARU.pos);
        await tungguTeks(r, "customer-loc-postal-quick-msg", /Tambora|Jakarta/);
        await r.tid("customer-address").fill(BARU.alamat);
        await r.tid("customer-pic").fill(BARU.pic);
        await r.tid("customer-phone").fill(ctx.hp);
        await r.tid("customer-form-submit").click();
        const err = await tungguTeks(r, "customer-form-modal-error", /sama dengan nama PIC/, 15000);
        await potret(r, "nama-sama-pic", [r.tid("customer-form-modal-error"), r.tid("customer-name"), r.tid("customer-pic")]);
        return err;
      });

    await step(2, "Sales", "Betulkan *Nama toko / brand* = 'Latihan A · Toko Michi' (PIC tetap Christine) → [Buat Pelanggan] → klik baris toko baru",
      "Pesan 'Pelanggan Latihan A · Toko Michi dibuat.'; kartu toko: pemegang otomatis = sales pembuat (Ayu)", async () => {
        await r.tid("customer-name").fill(BARU.nama);
        await r.tid("customer-pic").click();   // keluar dari isian nama (namaUsaha onBlur)
        await r.tid("customer-form-submit").click();
        // Toko latihan lain berawalan sama bisa memicu "mungkin kembar" — dialog alasan bila muncul.
        const kembar = r.page.getByTestId(/customer-duplicate/).first();
        if (await kembar.isVisible({ timeout: 2500 }).catch(() => false)) {
          r.note("dialog 'mungkin kembar' muncul — diisi alasan");
          const t = await isi(kembar);
          r.note(`kembar: ${t.slice(0, 200)}`);
          await r.page.locator('[data-testid^="customer-duplicate"] textarea, [data-testid^="customer-duplicate"] input').first().fill("Toko baru latihan, bukan cabang toko lain");
          await r.page.locator('[data-testid^="customer-duplicate"] button.primary-button').last().click();
        }
        const msg = await tungguTeks(r, "customer-notice", /dibuat/, 20000);
        ctx.baru = custByName(BARU.nama);
        assert(ctx.baru, "toko baru tidak tersimpan");
        assert(ctx.baru.pic_name === BARU.pic, `PIC ${ctx.baru.pic_name}`);
        const salesId = A.userId("sales");
        assert(ctx.baru.assigned_sales_id === salesId, `pemegang ${ctx.baru.assigned_sales_id}`);
        await r.tid("customer-search").fill("Toko Michi");
        await r.idle(800);
        await r.tid(`customer-row-${ctx.baru.id}`).click();
        await r.tid("customer-360-name").waitFor({ timeout: 15000 });
        await r.idle(800);
        const kartu = await isi(r.page.locator('[data-testid="customer-360-panel"], [data-testid="customer-card-panel"]'));
        ctx.kartu = kartu;
        await potret(r, "toko-dibuat", [r.tid("customer-notice"), r.tid("customer-360-name"), r.tid("customer-360-sales-team")]);
        return `${msg} · ${ctx.baru.code} · ${kartu.slice(0, 220)}`;
      });

    await step(3, "Sales", "Di kartu toko: [Kirim foto toko] → [Ambil foto depan toko] (lokasi HP terbaca otomatis) → [Kirim]",
      "Pesan 'Foto Latihan A · Toko Michi terkirim, menunggu persetujuan Admin Sales.'; lencana 'Menunggu verifikasi'", async () => {
        await r.tid("customer-360-send-photo").click();
        await r.tid("verification-send").waitFor();
        await r.tid("verification-send-capture-file").setInputFiles(FOTO);
        const ak = await tungguTeks(r, "verification-send-capture-akurasi", /akurasi/, 15000);
        await potret(r, "kirim-foto", [r.tid("verification-send-capture-akurasi"), r.tid("verification-send-submit")]);
        await r.tid("verification-send-submit").click();
        const badge = await tungguTeks(r, "customer-360-verification", /Menunggu verifikasi/, 15000);
        const doc = custByName(BARU.nama);
        assert(doc.verification && doc.verification.status === "menunggu", `status verifikasi ${JSON.stringify(doc.verification || {}).slice(0, 120)}`);
        let notice = "";
        try { notice = await tungguTeksLayar(r, /terkirim, menunggu persetujuan/, 5000); } catch (_) { /* pesan bisa sudah hilang */ }
        await potret(r, "foto-terkirim", [r.tid("customer-360-verification")]);
        return `${ak} · ${notice || "(pesan)"} · lencana ${badge}`;
      });

    // ── 2. ADMIN SALES: putuskan verifikasi ───────────────────────────────────────────────────────────────────────
    await step(4, "Admin Sales", "Masuk sebagai Admin Sales → Meja Admin Sales › Antrean → kartu 'Verifikasi toko' → baris toko → [Putuskan] → lihat foto & lokasi → [Terverifikasi]",
      "Pesan 'Latihan A · Toko Michi terverifikasi.'; status toko Terverifikasi (pemutus ≠ pengirim foto)", async () => {
        await masuk(r, "salesadmin");
        await r.tid("sales-admin-desk").waitFor({ timeout: 20000 });
        await r.idle(1500);
        const kartu = r.tid("desk-queue-verifikasi_toko");
        await kartu.waitFor({ timeout: 20000 });
        const baris = kartu.locator(`[data-testid^="desk-row-"]`).filter({ hasText: "Toko Michi" }).first();
        await baris.waitFor({ timeout: 15000 });
        ctx.antreanAdmin = await r.page.evaluate(() => [...document.querySelectorAll('[data-testid^="desk-queue-"]')].map((e) => e.dataset.testid.replace("desk-queue-", "")));
        await baris.locator('[data-testid^="desk-action-"]').first().click();
        await r.tid("verification-decision").waitFor();
        await r.tid("verification-approve").waitFor();
        await r.idle(800);
        await potret(r, "admin-verifikasi", [r.tid("verification-by"), r.tid("verification-approve")]);
        await r.tid("verification-approve").click();
        const t = await tungguToast(r, /terverifikasi/, 15000);
        const doc = custByName(BARU.nama);
        assert(doc.verification.status === "terverifikasi", `status ${doc.verification.status}`);
        return `${t} · antrean meja Admin Sales: ${ctx.antreanAdmin.join(", ")}`;
      });

    // ── 3. SALES: pemilih toko di POS ─────────────────────────────────────────────────────────────────────────────
    await step(5, "Sales", "Masuk sebagai Sales → Penjualan › POS → kotak 'Mulai jualan' → ketik 'Latihan' di *Cari nama toko, kode, kota, atau HP*",
      "Tiap baris menyebut pemegang & belanja terakhir: 'Milik Anda · Belum pernah belanja' [Pilih]; 'Lepas' [Ajukan pegang]; 'Dipegang: Bima Saputra' terkunci", async () => {
        await masuk(r, "sales");
        await bukaMenu(r, "sales", "", "penjualan");
        await r.tid("pos-gate").waitFor();
        await r.tid("pos-gate-customer-search").fill("Latihan");
        await r.tid(`pos-gate-customer-row-${ctx.lepas.id}`).waitFor({ timeout: 15000 });
        await r.idle(800);
        const daftar = await isi(r.tid("pos-gate-customer-list"));
        assert(/Milik Anda/.test(daftar) && /Lepas/.test(daftar), `daftar: ${daftar.slice(0, 300)}`);
        const michi = await isi(r.tid(`pos-gate-customer-row-${ctx.baru.id}`));
        assert(/Terverifikasi/.test(michi), `baris Toko Michi: ${michi}`);
        const lain = r.page.locator('[data-testid^="pos-gate-customer-row-"]').filter({ hasText: "Dipegang:" }).first();
        ctx.adaLain = await lain.count();
        const sorotan = [r.tid(`pos-gate-customer-row-${ctx.baru.id}`), r.tid(`pos-gate-customer-row-${ctx.lepas.id}`)];
        if (ctx.adaLain) sorotan.push(lain);
        await potret(r, "pemilih-toko", sorotan);
        return daftar.slice(0, 600);
      });

    await step(6, "Sales", "Pada baris 'Latihan A · Toko Lepas Cempaka' klik [Ajukan pegang] → isi *Alasan ingin memegang toko ini* → [Kirim permintaan]",
      "Pesan 'Permintaan pegang Latihan A · Toko Lepas Cempaka dikirim. Tunggu keputusan Admin Sales/manajer.'; tombol baris berganti [Batalkan permintaan]", async () => {
        await r.tid(`pos-gate-customer-ajukan-${ctx.lepas.id}`).click();
        await r.tid("pos-gate-customer-claim").waitFor();
        await r.tid("pos-gate-customer-claim-reason").fill("Toko dekat wilayah kunjungan saya di Glodok");
        await potret(r, "ajukan-pegang", [r.tid("pos-gate-customer-claim-reason"), r.page.getByRole("button", { name: "Kirim permintaan" })]);
        await r.page.getByRole("button", { name: "Kirim permintaan" }).click();
        const info = await tungguTeks(r, "pos-gate-customer-info", /dikirim/, 15000);
        await r.tid(`pos-gate-customer-batalkan-${ctx.lepas.id}`).waitFor({ timeout: 15000 });
        ctx.klaim = require("./lib").mongo(`return db.customer_claim_requests.findOne({customer_id:"${ctx.lepas.id}",status:"diajukan"},{_id:0})`);
        assert(ctx.klaim, "permintaan pegang tidak tersimpan");
        await potret(r, "pegang-diajukan", [r.tid("pos-gate-customer-info"), r.tid(`pos-gate-customer-row-${ctx.lepas.id}`)]);
        // Bukti penjaga pesanan: toko lepas tidak bisa dipesankan (API, sama dengan tombol Buat Sales Order).
        try {
          const s = await api("sales");
          const p = A.produk();
          await s.post("/sales-orders", { customer_id: ctx.lepas.id, shipping_address_id: ((ctx.lepas.addresses || [])[0] || {}).id || "",
            items: [{ product_id: p.id, quantity: 10, unit: p.base_unit }], entity_id: KSC, payment_term_code: "NET30" }, KSC);
          r.note("PERINGATAN: SO toko lepas tidak ditolak");
        } catch (e) { ctx.tolakLepas = `${e.status} ${JSON.stringify(e.detail).slice(0, 220)}`; r.note(`SO toko lepas ditolak: ${ctx.tolakLepas}`); }
        return `${info} · ${ctx.klaim.id}`;
      });

    // ── 4. ADMIN SALES bawaan vs MANAJER: siapa memutus ──────────────────────────────────────────────────────────
    await step(7, "Admin Sales", "Masuk sebagai Admin Sales → Meja Admin Sales › Antrean: cari kartu 'Permintaan pegang toko lepas'; pada kartu 'Pelanggan tanpa sales aktif' coba [Tetapkan sales] untuk toko yang sama → [Tetapkan sales ↗]",
      "Kartu Permintaan pegang TIDAK tampil; [Tetapkan sales] hanya membuka kartu toko yang TIDAK punya tombol [Pindah Sales] (izin `sales_force.assign` tidak ada di Admin Sales bawaan; server menolak 403) — temuan", async () => {
        await masuk(r, "salesadmin");
        await r.tid("sales-admin-desk").waitFor({ timeout: 20000 });
        await r.idle(2000);
        const ada = await r.tid("desk-queue-permintaan_pegang").count();
        const s = await api("salesadmin");
        let apiCek = "";
        try { await s.get("/customer-claims?status=diajukan"); apiCek = "API daftar permintaan: boleh"; }
        catch (e) { apiCek = `API daftar permintaan: ${e.status}`; }
        r.note(`Admin Sales: kartu Permintaan pegang ${ada ? "TAMPIL" : "tidak tampil"}; ${apiCek}`);
        assert(!ada, "Admin Sales bawaan ternyata melihat kartu Permintaan pegang (izin berubah?)");
        // Kartu "Pelanggan tanpa sales aktif" menampilkan [Tetapkan sales] untuk toko lepas yang sama — dicoba.
        const kartu = r.tid("desk-queue-pelanggan_tanpa_sales");
        await kartu.waitFor({ timeout: 15000 });
        const baris = kartu.locator('[data-testid^="desk-row-"]').filter({ hasText: "Toko Lepas Cempaka" }).first();
        await baris.waitFor({ timeout: 15000 });
        await potret(r, "admin-tanpa-kartu-pegang", [baris]);
        await baris.getByRole("button", { name: "Tetapkan sales" }).click();
        await r.tid("desk-detail").waitFor({ timeout: 10000 });
        await r.idle(500);
        // Tanpa izin Pindahkan pelanggan, aksi baris hanya membuka rincian → [Tetapkan sales ↗] = loncat ke kartu toko.
        await r.tid("desk-detail-action").click();
        await r.tid("customer-360-name").waitFor({ timeout: 15000 });
        await r.idle(800);
        const tombol = await r.tid("customer-360-reassign").count();
        await potret(r, "admin-tetapkan-buntu", [r.tid("customer-360-name"), r.tid("customer-360-edit")]);
        assert(!tombol, "Admin Sales ternyata punya tombol Pindah Sales");
        const doc = custByName(TOKO.lepas.nama);
        assert(!doc.assigned_sales_id, "toko lepas ternyata sudah berpemegang");
        let apiPindah = "";
        try { await s.post(`/customers/${doc.id}/reassign`, { assigned_sales_id: A.userId("sales"), reason: "uji izin Admin Sales" }, KSC); apiPindah = "boleh"; }
        catch (e) { apiPindah = `${e.status} ${String(e.detail).slice(0, 160)}`; }
        r.note(`Admin Sales [Tetapkan sales] → kartu toko tanpa tombol Pindah Sales; API pindah: ${apiPindah}`);
        return `kartu permintaan_pegang tidak tampil · ${apiCek} · [Tetapkan sales] hanya membuka kartu toko (tanpa [Pindah Sales]) · API pindah ${apiPindah}`;
      });

    await step(8, "Manajer", "Masuk sebagai Manajer → Pusat Persetujuan → 'Menunggu di layar lain' → [Lihat semua] → baris 'Permintaan pegang toko lepas'",
      "Permintaan tampil ('Ayu Marketing · PERMINTAAN PEGANG TOKO LEPAS · Latihan A · Toko Lepas Cempaka') tetapi [Buka layarnya] mati: layar keputusannya (Meja Admin Sales) bukan menu Manajer — temuan", async () => {
        await masuk(r, "manager");
        await bukaMenu(r, "approval-inbox", "", "kerja");
        await r.idle(1500);
        const semua = r.page.getByText(/Lihat semua/).first();
        await semua.waitFor({ timeout: 15000 });
        await semua.click();
        await r.idle(1000);
        const teks = r.page.getByText("Latihan A · Toko Lepas Cempaka").last();
        await teks.waitFor({ timeout: 15000 });
        const info = await teks.evaluate((el) => {
          let row = el;
          while (row && !/Buka layarnya/.test(row.innerText || "")) row = row.parentElement;
          if (!row) return { ok: false };
          const btn = [...row.querySelectorAll("button, a")].find((b) => /Buka layarnya/.test(b.innerText || ""));
          row.style.outline = "3px solid #DC2626"; row.dataset.knSorot = "1";
          return { ok: true, row: row.innerText.replace(/\s+/g, " ").trim(), mati: !!(btn && (btn.disabled || btn.getAttribute("aria-disabled") === "true")) };
        });
        assert(info.ok, "baris permintaan pegang tidak ditemukan di Pusat Persetujuan");
        await r.shot("mgr-pusat-persetujuan");
        await A.lepasSorot(r);
        // Membuka Meja Admin Sales langsung (alamat ?view=sales-admin-desk) juga tidak diizinkan menu Manajer.
        await r.go("sales-admin-desk");
        await r.idle(1500);
        const meja = await r.tid("sales-admin-desk").isVisible().catch(() => false);
        r.note(`Manajer: [Buka layarnya] ${info.mati ? "mati" : "aktif"}; buka ?view=sales-admin-desk → ${meja ? "Meja Admin Sales tampil" : "kembali ke beranda (meja tidak tampil)"}`);
        assert(info.mati && !meja, "Manajer ternyata bisa membuka layar keputusan permintaan pegang");
        return `${info.row.slice(0, 200)} · Buka layarnya: mati · ?view=sales-admin-desk: meja tidak tampil`;
      });

    await step(9, "Manajer", "Jalan yang tersedia bagi Manajer: Penjualan › Pelanggan → cari 'Cempaka' → klik baris → [Pindah Sales] → *Sales tujuan* Ayu Marketing, *Alasan pindah* → [Tetapkan]",
      "Pesan 'Latihan A · Toko Lepas Cempaka ditetapkan ke Ayu Marketing.'; riwayat pemegang tercatat", async () => {
        await bukaMenu(r, "customers-crm", "", "penjualan");
        await r.tid("customer-list").waitFor();
        await r.tid("customer-search").fill("Cempaka");
        await r.idle(1000);
        await r.tid(`customer-row-${ctx.lepas.id}`).click();
        await r.tid("customer-360-reassign").waitFor({ timeout: 15000 });
        await r.idle(600);
        await r.tid("customer-360-reassign").click();
        await r.tid("assign-sales-dialog").waitFor();
        await A.pilihTeks(r, "assign-sales-select", /Ayu Marketing/);
        await r.tid("assign-sales-reason").fill("Permintaan pegang Ayu: wilayah Glodok sesuai");
        await potret(r, "mgr-pindah-sales", [r.tid("assign-sales-select"), r.tid("assign-sales-impact"), r.tid("assign-sales-reason")]);
        await r.tid("assign-sales-dialog-submit").click();
        const msg = await tungguTeks(r, "customer-360-notice", /ditetapkan ke/, 15000);
        const doc = custByName(TOKO.lepas.nama);
        assert(doc.assigned_sales_id === A.userId("sales"), `pemegang ${doc.assigned_sales_id}`);
        const klaim = A.mongo(`return db.customer_claim_requests.findOne({id:"${ctx.klaim.id}"},{_id:0,status:1})`);
        r.note(`sesudah Pindah Sales, permintaan pegang ${ctx.klaim.id} berstatus '${klaim.status}' (tidak ditutup otomatis)`);
        ctx.klaimSesudah = klaim.status;
        return `${msg} · permintaan pegang tetap '${klaim.status}'`;
      });

    await step(10, "Sales", "Masuk sebagai Sales → POS → cari 'Cempaka' → [Pilih] → Lokasi gudang Jakarta → [Buka katalog]",
      "Baris toko kini 'Milik Anda' dengan tombol [Pilih]; katalog terbuka dengan bilah pelanggan Latihan A · Toko Lepas Cempaka", async () => {
        await masuk(r, "sales");
        await bukaMenu(r, "sales", "", "penjualan");
        await r.tid("pos-gate").waitFor();
        const site = await isi(r.tid("pos-gate-site"));
        if (!/Jakarta/.test(site)) await A.pilihTeks(r, "pos-gate-site", /Jakarta/);
        await r.tid("pos-gate-customer-search").fill("Cempaka");
        const pick = r.tid(`pos-gate-customer-pick-${ctx.lepas.id}`);
        await pick.waitFor({ timeout: 15000 });
        const baris = await isi(r.tid(`pos-gate-customer-row-${ctx.lepas.id}`));
        assert(/Milik Anda/.test(baris), `baris: ${baris}`);
        await potret(r, "pegang-disetujui", [r.tid(`pos-gate-customer-row-${ctx.lepas.id}`)]);
        await pick.click();
        await r.tid("pos-gate-start").click();
        await r.tid("pos-customer-bar").waitFor({ timeout: 15000 });
        const bar = await isi(r.tid("pos-customer-bar"));
        assert(bar.includes("Toko Lepas Cempaka"), `bilah: ${bar}`);
        return `${baris} → ${bar.slice(0, 160)}`;
      });

    await step(11, "Pelatih", "Rapikan: permintaan pegang yang tertinggal (masih 'diajukan' sesudah Pindah Sales) dibatalkan pengajunya lewat API",
      "Tidak ada permintaan pegang terbuka untuk toko latihan", async () => {
        if (ctx.klaimSesudah !== "diajukan") return `status ${ctx.klaimSesudah} — tidak perlu`;
        const s = await api("sales");
        await s.post(`/customer-claims/${ctx.klaim.id}/cancel`, {});
        const k = A.mongo(`return db.customer_claim_requests.findOne({id:"${ctx.klaim.id}"},{_id:0,status:1})`);
        assert(k.status === "dibatalkan", `status ${k.status}`);
        return `permintaan ${ctx.klaim.id} → ${k.status}`;
      });
  } catch (e) {
    r.note("berhenti: " + (e && e.message ? e.message : e));
  }
  if (http4xx.length) r.note(`respons 4xx di layar: ${[...new Set(http4xx)].join(" · ")}`);
  await r.finish();
})();
