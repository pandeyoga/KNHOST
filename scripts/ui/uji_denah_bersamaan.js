#!/usr/bin/env node
/**
 * uji_denah_bersamaan.js — INV-RAK-01 di peramban: dua Admin membuka Lokasi Rak gudang yang sama terhadap server sungguhan (GUDANG-2).
 *
 *   ALAMAT=http://127.0.0.1:9330 SANDI=… GUDANG=<id gudang uji> node scripts/ui/uji_denah_bersamaan.js [--foto <folder>]
 *
 * Gudang uji: dua baris atau lebih, baris terakhir berisi minimal dua rak tanpa tingkat, dan beberapa roll belum punya rak. MENGUBAH susunan dan letak roll gudang itu:
 * hanya untuk database uji. Yang diperiksa: ubahan denah kedua orang utuh; Simpan kedua tidak menimpa ubahan orang lain, juga sesudah layar memuat ulang
 * diam-diam; jendela menaruh tidak tertutup oleh Esc di tengah jalan; dan hasilnya terlihat.
 */
const { chromium } = require("playwright");
const ALAMAT = process.env.ALAMAT || "http://127.0.0.1:3000", SANDI = process.env.SANDI, GUDANG = process.env.GUDANG;
const FOTO = process.argv.includes("--foto") ? process.argv[process.argv.indexOf("--foto") + 1] : "";
const AKUN = ["admin@kainnusantara.id", "wh.admin@kainnusantara.id"];
const T = (id) => `[data-testid="${id}"]`;
const tidur = (ms) => new Promise((r) => setTimeout(r, ms));
let salah = 0;
const cek = (nama, ok, rinci = "") => { if (!ok) salah += 1; console.log(`  [${ok ? "LULUS" : "GAGAL"}] ${nama}${ok ? "" : ` — ${rinci}`}`); };

(async () => {
  if (!SANDI || !GUDANG) throw new Error("isi SANDI dan GUDANG");
  const b = await chromium.launch();
  const masuk = async (email) => {
    const ctx = await b.newContext({ viewport: { width: 1366, height: 900 }, serviceWorkers: "block" });
    const r = await ctx.request.post(`${ALAMAT}/api/auth/login`, { data: { email, password: SANDI } });
    const { token, user } = await r.json();
    const kepala = { Authorization: `Bearer ${token}`, "X-Entity-Id": "all", "X-Lingkup-Kerja": "gudang" };
    await ctx.addInitScript(([t, u, g]) => { if (!localStorage.kn_token) { localStorage.kn_token = t; localStorage.kn_user = JSON.stringify(u); localStorage.kn_entity = "all"; if (u.entity_context) localStorage.kn_entity_ctx = JSON.stringify(u.entity_context); localStorage.kn_loc_scope = `wh:${g}`; } }, [token, user, GUDANG]);
    const p = await ctx.newPage();
    const susunan = async () => (await ctx.request.get(`${ALAMAT}/api/warehouses/${GUDANG}/locations`, { headers: kepala })).json();
    const buka = async () => { await p.goto(`${ALAMAT}/?view=wms-locations`, { waitUntil: "domcontentloaded" }); await p.locator(T("lp-denah")).waitFor({ timeout: 40000 }); await tidur(700); };
    return { p, ctx, kepala, susunan, buka };
  };
  const [A, B] = [await masuk(AKUN[0]), await masuk(AKUN[1])];
  await Promise.all([A.buka(), B.buka()]);
  const baris = (await A.susunan()).zones.filter((z) => z.racks.length > 1), [r1, r2] = [baris[0].racks[0], baris[baris.length - 1].racks[1]];
  const rak = async (id) => { const d = await A.susunan(); return d.zones.flatMap((z) => z.racks).find((r) => r.id === id); };
  const geser = async (p, id, tombol, n) => { await p.locator(T(`lp-rak-${id}`)).focus(); for (let i = 0; i < n; i += 1) await p.keyboard.press(tombol); };

  // 1 — dua orang mengatur denah
  await A.p.click(T("lp-atur")); await B.p.click(T("lp-atur"));
  await geser(B.p, r1.id, "ArrowRight", 20);        // ditolak bila terisi; yang penting berpindah
  await geser(B.p, r1.id, "ArrowUp", 1);
  await B.p.click(T("lp-atur-tanda")); await B.p.fill(T("lp-tanda-nama"), "Pintu B"); await B.p.click(T("lp-tanda-form-submit"));
  const mauB = await B.p.locator(T(`lp-rak-${r1.id}`)).evaluate((e) => e.style.gridColumn + e.style.gridRow);
  await B.p.click(T("lp-atur-simpan")); await B.p.locator(T("lp-atur-bilah")).waitFor({ state: "detached", timeout: 20000 });
  const sesudahB = await A.susunan(), posB = sesudahB.zones.flatMap((z) => z.racks).find((r) => r.id === r1.id).pos;
  await geser(A.p, r2.id, "ArrowDown", 4);
  await A.p.click(T("lp-atur-simpan")); await A.p.locator(T("lp-atur-bilah")).waitFor({ state: "detached", timeout: 20000 });
  const akhir = await A.susunan(), rakAkhir = Object.fromEntries(akhir.zones.flatMap((z) => z.racks).map((r) => [r.id, r.pos]));
  const semula = sesudahB.zones.flatMap((z) => z.racks).find((r) => r.id === r2.id).pos;
  cek("denah: letak orang pertama tidak terhapus oleh penyimpan kedua", JSON.stringify(rakAkhir[r1.id]) === JSON.stringify(posB), `${JSON.stringify(rakAkhir[r1.id])} seharusnya ${JSON.stringify(posB)} (${mauB})`);
  cek("denah: tanda orang pertama tidak terhapus", akhir.tanda.some((t) => t.nama === "Pintu B"), JSON.stringify(akhir.tanda));
  cek("denah: geseran orang kedua ikut tersimpan", rakAkhir[r2.id].y > semula.y, `${JSON.stringify(rakAkhir[r2.id])} dari ${JSON.stringify(semula)}`);
  if (FOTO) await A.p.screenshot({ path: `${FOTO}/denah_dua_admin_1366.png` });

  // 2 — dua orang mengubah rak yang sama, Simpan ditekan dua kali
  const ubah = async (o) => { await o.p.click(T(`lp-rak-${r2.id}`)); await o.p.click(T("lp-ubah-lemari")); await o.p.locator(T("lp-lemari")).waitFor(); };
  const tutupBuang = async (o) => { await o.p.keyboard.press("Escape"); await tidur(300); const y = o.p.locator(`${T("buang-isian")} .kn-modal-foot button`).last(); if (await y.count()) await y.click(); await tidur(300); };
  await A.buka(); await B.buka(); await ubah(A);
  await ubah(B); await B.p.fill(T("lp-lemari-batas-satu"), "44"); await B.p.click(T("lp-lemari-simpan")); await B.p.locator(T("lp-lemari")).waitFor({ state: "detached", timeout: 20000 });
  await A.p.fill(T("lp-lemari-nama"), "Nama dari A");
  for (const n of ["pertama", "kedua"]) {
    await A.p.click(T("lp-lemari-simpan")); await tidur(1200);
    const r = await rak(r2.id);
    cek(`ubah rak: Simpan ${n} tidak menimpa ubahan orang lain`, r.levels[0].bins[0].capacity_rolls === 44 && r.name !== "Nama dari A", `${r.name}, batas ${r.levels[0].bins[0].capacity_rolls}`);
  }
  cek("ubah rak: sebabnya tertulis di jendelanya", /diubah orang lain sejak jendela ini dibuka/.test(await A.p.locator(T("lp-lemari")).innerText()));
  if (FOTO) await A.p.screenshot({ path: `${FOTO}/ubah_rak_bentrok_1366.png` });
  await tutupBuang(A);

  // 3 — layar memuat ulang diam-diam karena ada yang menaruh roll
  await A.buka(); await ubah(A); await A.p.fill(T("lp-lemari-nama"), "Nama dari A");
  await ubah(B); await B.p.fill(T("lp-lemari-batas-satu"), "45"); await B.p.click(T("lp-lemari-simpan")); await B.p.locator(T("lp-lemari")).waitFor({ state: "detached", timeout: 20000 });
  const belum = (await (await B.ctx.request.get(`${ALAMAT}/api/inventory/rolls?page=1&page_size=1&scope=physical&bin_id=&warehouse_id=${GUDANG}`, { headers: B.kepala })).json()).items[0];
  await B.ctx.request.post(`${ALAMAT}/api/inventory/putaway`, { headers: B.kepala, data: { roll_id: belum.id, bin_id: r2.levels[0].bins[0].id } });
  await tidur(3500); await A.p.click(T("lp-lemari-simpan")); await tidur(1200);
  const r = await rak(r2.id);
  cek("ubah rak: sesudah layar memuat ulang sendiri, Simpan pertama tidak menimpa", r.levels[0].bins[0].capacity_rolls === 45 && r.name !== "Nama dari A", `${r.name}, batas ${r.levels[0].bins[0].capacity_rolls}`);
  await tutupBuang(A);

  // 4 — Esc di tengah menaruh banyak roll
  await A.buka(); await A.p.click(T("lp-pilih-belum")); await A.p.locator(T("lp-isi-semua")).waitFor(); await tidur(800); await A.p.click(T("lp-isi-semua")); await A.p.click(T("lp-isi-pindah"));
  await A.p.locator('[data-testid^="lp-suggestion-"]').first().waitFor({ timeout: 20000 }); await A.p.locator('[data-testid^="lp-suggestion-"]').first().click(); await tidur(700);
  let n = 0;
  await A.p.route("**/api/inventory/putaway", async (rute) => { n += 1; await tidur(500); return n === 2 ? rute.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "Roll ini sudah dikirim." }) }) : rute.continue(); });
  await A.p.click(T("lp-assign")); await tidur(700); await A.p.keyboard.press("Escape"); await A.p.mouse.click(8, 8); await tidur(200);
  cek("menaruh: Esc dan klik latar di tengah jalan tidak menutup jendela", await A.p.locator(T("lp-put")).count() === 1);
  if (FOTO) await A.p.screenshot({ path: `${FOTO}/taruh_berjalan_1366.png` });
  await A.p.locator(T("lp-put-galat")).waitFor({ timeout: 60000 });
  const isi = await A.p.locator(T("lp-put")).innerText(), sisa = Number((isi.match(/ditaruh, (\d+) belum\. Roll ini sudah dikirim/) || [])[1] || 0);
  cek("menaruh: hasilnya terlihat, dan yang ditawarkan hanya yang belum ditaruh", sisa > 0 && (sisa === 1 || isi.includes(`Taruh ${sisa} roll di rak`)), isi.replace(/\s+/g, " ").slice(0, 300));
  if (FOTO) await A.p.screenshot({ path: `${FOTO}/taruh_sebagian_1366.png` });
  console.log(salah ? `RINGKASAN: ${salah} gagal` : "RINGKASAN: semua lulus");
  await b.close(); process.exit(salah ? 1 : 0);
})().catch((e) => { console.error(String(e.message || e).split("\n").slice(0, 3).join(" | ")); process.exit(2); });
