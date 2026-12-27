// G5-A — Dasbor Penjualan: kartu bisa diklik, saringan sampai ke semua bagian, pembanding, daftar pembentuk angka, HP,
// dan nominal yang disembunyikan tidak pernah tampil sebagai "Rp 0".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DasborPenjualan, { lupakanSaringan } from "../DasborPenjualan";
import { IsiTooltip } from "../GrafikPenjualan";
import Perubahan from "../Perubahan";
import { SARINGAN_AWAL, galatTanggal, jumlahSaringan, kueri, pilihanBanding, ubahSaringan } from "../penjualanApi";
import { AppNavProvider } from "../../../../context/AppNavContext";

const mockGet = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), isCancel: () => false, defaults: { headers: { common: {} } } }, API: "/api",
}));
jest.mock("recharts", () => {
  const Pass = ({ children }) => <div>{children}</div>;
  const Nil = () => null;
  const ComposedChart = ({ children, onClick }) => (
    <div><button type="button" data-testid="titik-0" onClick={() => onClick({ activeTooltipIndex: 0 })}>titik</button>{children}</div>);
  const Line = ({ dataKey, strokeDasharray }) => <i data-testid={`garis-${dataKey}`} data-putus={strokeDasharray || ""} />;
  return { ResponsiveContainer: Pass, ComposedChart, Line, Area: Line, ReferenceLine: Nil, XAxis: Nil, YAxis: Nil, CartesianGrid: Nil, Tooltip: Nil };
});
let mockHp = false;
jest.mock("../../../../hooks/useIsMobile", () => ({ __esModule: true, default: () => mockHp }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
global.ResizeObserver = global.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };

const uang = (label, nilai, banding, pct) => ({ label, satuan: "rupiah", nilai, banding, selisih: nilai - banding, pct });
const hitung = (label, angka, dulu, pct) => ({ label, satuan: "jumlah", angka, angka_banding: dulu, angka_naik_pct: pct });
const RINGKASAN = {
  periode: { dari: "2026-12-01", sampai: "2026-12-23", hari: 23, teks: "1 Des 2026 – 23 Des 2026" },
  pembanding: { dari: "2026-11-01", sampai: "2026-11-23", hari: 23, teks: "1 Nov 2026 – 23 Nov 2026" },
  kartu: {
    pesanan: uang("Pesanan", 12000000, 10000000, 20), terkirim: uang("Terkirim", 8000000, 0, null),
    jumlah_pesanan: hitung("Jumlah pesanan", 6, 5, 20), rata_rata: uang("Rata-rata per pesanan", 2000000, 2000000, 0),
    pelanggan_aktif: hitung("Pelanggan aktif", 4, 5, -20),
    barang_terlaris: { kunci: "p1", nama: "Katun Navy", kode: "KTN-NV", qty: 120, satuan_qty: "yard", nilai: 7000000 },
  },
  tidak_dihitung: [{ kunci: "batal", label: "Pesanan batal", jumlah: 2, nilai: 500000 }],
  isi_terkirim: [], sample_terkirim: 0, nominal_tampil: true, data: { siap: true, per: "2026-12-23T03:00:00+00:00" },
  cakupan: { milik_sendiri: false, tim: false, teks: "Semua pesanan pada PT yang dipilih." }, pt: [{ id: "ent_a", nama: "PT A" }],
  bisa_unduh: true, definisi: { pesanan: "Nilai pesanan tanpa PPN.", terkirim: "Nilai barang yang sudah dikirim." },
};
const TREN = {
  ukuran: "pesanan", satuan: "rupiah", label: "Pesanan", butir: "hari", butir_diminta: "", butir_bisa: ["hari", "minggu", "bulan"],
  periode: RINGKASAN.periode, pembanding: RINGKASAN.pembanding,
  titik: [
    { i: 0, dari: "2026-12-01", sampai: "2026-12-01", label: "1 Des", label_panjang: "Selasa, 1 Des 2026", nilai: 5000000, banding: 4000000, label_banding: "Minggu, 1 Nov 2026" },
    { i: 1, dari: "2026-12-02", sampai: "2026-12-02", label: "2 Des", label_panjang: "Rabu, 2 Des 2026", nilai: null, banding: 6000000, label_banding: "Senin, 2 Nov 2026" },
  ],
};
const RINCIAN = {
  belah: "pelanggan", judul: "Pelanggan", items: [{ kunci: "c1", nama: "Toko Asia", kode: "C1", ket: "Bandung", jumlah_pesanan: 3, pesanan: 9000000,
    terkirim: 5000000, porsi_pct: 75, banding: 6000000, pct: 50 }],
  total: 1, page: 1, page_size: 20, has_more: false, jumlah: { baris: 1, pesanan: 9000000, terkirim: 5000000 }, sort: "-pesanan",
};
const DOKUMEN = {
  ukuran: "pesanan", sebab: "", total: 1, page: 1, page_size: 20, has_more: false, jumlah_nilai: 12000000,
  items: [{ id: "so1", so_id: "so1", nomor: "SO-0001", tanggal: "2026-12-03", pelanggan: "Toko Asia", status: "confirmed", status_label: "Diproses", nilai: 12000000 }],
};
const IZIN = { sales_dashboard: ["view", "export"], order: ["view"] };

const alamat = () => mockGet.mock.calls.map(([u]) => u);
const terakhir = (potongan) => alamat().filter((u) => u.includes(potongan)).pop() || "";
let mounted = [];
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
async function tunggu(ms = 0) { await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); }
async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await tunggu(); await tunggu();
  mounted.push({ host, root });
  return host;
}
async function klik(el) { await act(async () => { el.click(); }); await tunggu(); }
function jawab(ubah = {}) {
  mockGet.mockImplementation((url) => {
    const peta = { "/penjualan/ringkasan": RINGKASAN, "/penjualan/tren": TREN, "/penjualan/rincian": RINCIAN, "/penjualan/dokumen": DOKUMEN,
      "/penjualan/opsi": { items: [{ value: "Bandung", label: "Bandung", ket: "" }] },
      "/sales-orders/stats/summary": { by_status: { waiting_approval: { count: 4 }, reserved: { count: 2 }, done: { count: 9 } }, pending_count: 4,
        pending_basis: "tanpa pesanan sample", expiring_soon_count: 0, expiring_soon_hours: 24 },
      "/sales/order-dashboard": { action_needed: [{ order_id: "so9", number: "SO-0009", customer_name: "Toko B", reason: "Belum lunas", amount: 100000 }], action_total: 1 }, ...ubah };
    const k = Object.keys(peta).find((x) => url.includes(x));
    const v = peta[k];
    return v instanceof Error ? Promise.reject(v) : Promise.resolve({ data: typeof v === "function" ? v(url) : v });
  });
}
const layar = (props = {}, nav = {}) => (
  <AppNavProvider role="admin" onNavigateTo={nav.go || (() => {})} onOpenDocument={() => {}}>
    <DasborPenjualan user={{ id: "u1", role: "admin", permissions: IZIN }} {...props} />
  </AppNavProvider>);
beforeEach(() => { mockHp = false; lupakanSaringan(); jawab(); });
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  mockGet.mockReset();
});

test("L1 enam kartu bernama jelas; kartu uang membuka daftar pembentuknya, kartu pelanggan/barang membelah rincian", async () => {
  await pasang(layar());
  const k = (n) => q(`penjualan-kartu-${n}`);
  expect(k("pesanan").textContent).toContain("Pesanan");
  expect(k("pesanan").textContent).toMatch(/12\.000\.000/);
  expect(k("pesanan").textContent).toMatch(/naik 20%/);
  expect(k("terkirim").textContent).toContain("sebelumnya kosong");      // 0 → 8 jt tidak ditulis "naik 100%"
  expect(k("pelanggan_aktif").textContent).toMatch(/turun 20%/);
  expect(k("barang_terlaris").textContent).toContain("Katun Navy");
  for (const n of ["pesanan", "terkirim", "jumlah_pesanan", "rata_rata", "pelanggan_aktif", "barang_terlaris"]) expect(k(n).tagName).toBe("BUTTON");

  await klik(k("terkirim"));
  expect(q("penjualan-dokumen")).not.toBeNull();
  expect(terakhir("/penjualan/dokumen")).toContain("ukuran=terkirim");
  await klik(q("penjualan-dokumen-close"));
  await klik(k("barang_terlaris"));
  expect(terakhir("/penjualan/rincian")).toContain("belah=barang");
});

test("L2 grafik: garis pembanding putus-putus, klik titik membuka pesanan tanggal itu, tabel padanan tersedia", async () => {
  await pasang(layar());
  expect(q("garis-dulu").getAttribute("data-putus")).not.toBe("");
  expect(q("garis-kini").getAttribute("data-putus")).toBe("");
  expect(q("penjualan-grafik-isi-keterangan").textContent).toMatch(/Pesanan 1 Des 2026.*Pembanding 1 Nov 2026/);
  await klik(q("titik-0"));
  expect(terakhir("/penjualan/dokumen")).toMatch(/periode=bebas&dari=2026-12-01&sampai=2026-12-01/);
  await klik(q("penjualan-dokumen-close"));
  await klik(q("penjualan-grafik-tabel"));
  const t = q("penjualan-tren").textContent;
  expect(t).toContain("Selasa, 1 Des 2026"); expect(t).toMatch(/5\.000\.000/); expect(t).toMatch(/4\.000\.000/);
  expect(t).toContain("–");                                              // hari yang belum terjadi bukan "Rp 0"
});

test("L3 klik baris rincian → pesanannya, lalu 'Lihat dasbor hanya …' menyaring SEMUA bagian; saringan bisa dilepas", async () => {
  await pasang(layar());
  await klik([...document.querySelectorAll('[data-testid^="penjualan-rincian-tabel"]')].map((e) => e.querySelector("tbody tr")).find(Boolean));
  expect(terakhir("/penjualan/dokumen")).toContain("pelanggan=c1");
  await klik(q("penjualan-dokumen-saring"));
  for (const bagian of ["ringkasan", "tren", "rincian"]) expect(terakhir(`/penjualan/${bagian}`)).toContain("pelanggan=c1");
  expect(q("penjualan-saringan-aktif").textContent).toContain("Pelanggan: Toko Asia");
  await klik(q("penjualan-lepas-pelanggan-c1"));
  expect(terakhir("/penjualan/ringkasan")).not.toContain("pelanggan=c1");
});

test("L4 yang tidak dihitung ditulis dan bisa dibuka; arti angka dan jam data ada di layar", async () => {
  await pasang(layar());
  expect(q("penjualan-tidak-dihitung").textContent).toContain("2 pesanan batal");
  await klik(q("penjualan-sebab-batal"));
  expect(terakhir("/penjualan/dokumen")).toContain("sebab=batal");
  expect(q("penjualan-arti").textContent).toContain("Nilai pesanan tanpa PPN.");
});

test("L5 nominal disembunyikan: tidak ada rupiah, tidak ada 'Rp 0', grafik memakai jumlah pesanan", async () => {
  const tutup = (c) => ({ label: c.label, satuan: "rupiah" });
  jawab({
    "/penjualan/ringkasan": { ...RINGKASAN, nominal_tampil: false, tidak_dihitung: [{ kunci: "batal", label: "Pesanan batal", jumlah: 2 }],
      kartu: { ...RINGKASAN.kartu, pesanan: tutup(RINGKASAN.kartu.pesanan), terkirim: tutup(RINGKASAN.kartu.terkirim), rata_rata: tutup(RINGKASAN.kartu.rata_rata),
        barang_terlaris: { kunci: "p1", nama: "Katun Navy", kode: "", qty: 120, satuan_qty: "yard", jumlah_pesanan: 3 } } },
    "/penjualan/tren": { ...TREN, ukuran: "jumlah_pesanan", satuan: "jumlah", label: "Jumlah pesanan", titik: TREN.titik.map(({ nilai, banding, ...t }) => ({ ...t, angka: 1, angka_banding: 2 })) },
    "/penjualan/rincian": { ...RINCIAN, items: [{ kunci: "c1", nama: "Toko Asia", kode: "C1", ket: "Bandung", jumlah_pesanan: 3 }], jumlah: { baris: 1 } },
  });
  const host = await pasang(layar());
  expect(q("penjualan-kartu-pesanan").textContent).toContain("Rp ••••");
  expect(host.textContent).not.toMatch(/Rp\s?[0-9]/);
  expect(terakhir("/penjualan/tren")).toContain("ukuran=jumlah_pesanan");
  expect(terakhir("/penjualan/rincian")).toContain("sort=-jumlah_pesanan");
});

test("L6 HP: layar yang sama; pesanan dibuka lewat aplikasi HP; bagian sales melihat 'Perlu tindakan'", async () => {
  mockHp = true;
  jawab({ "/penjualan/ringkasan": { ...RINGKASAN, cakupan: { milik_sendiri: true, tim: false, teks: "Hanya bagian penjualan Anda." } } });
  const buka = jest.fn();
  await pasang(<DasborPenjualan user={{ id: "s1", role: "sales", permissions: IZIN }} onOpenOrder={buka} />);
  expect(q("penjualan-periode-teks").textContent).toContain("Hanya bagian penjualan Anda.");
  expect([...q("penjualan-belah").querySelectorAll("option")].map((o) => o.value)).not.toContain("sales");
  await klik(q("penjualan-perlu-so9"));
  expect(buka).toHaveBeenCalledWith("so9");
});

test("L7 gagal memuat → pesan + coba lagi (bukan angka nol)", async () => {
  jawab({ "/penjualan/ringkasan": Object.assign(new Error("x"), { response: { data: { detail: "Pembanding bulan lalu hanya untuk satu bulan." } } }) });
  const host = await pasang(layar());
  expect(host.textContent).toContain("Pembanding bulan lalu hanya untuk satu bulan.");
  expect(q("penjualan-kartu")).toBeNull();
});

test("L8 unduh mengikuti saringan aktif; tanpa izin unduh tombolnya tidak ada", async () => {
  global.URL.createObjectURL = jest.fn(() => "blob:x"); global.URL.revokeObjectURL = jest.fn();
  jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  await pasang(layar());
  await klik(q("penjualan-unduh-button"));
  await klik(q("penjualan-unduh-pdf"));
  expect(terakhir("/penjualan/unduh")).toMatch(/periode=bulan_ini&banding=sebelumnya&format=pdf&belah=pelanggan/);
  await klik(q("penjualan-rincian-halaman-export-button"));            // satu daftar saja: rincian yang sedang tampil
  expect(terakhir("/penjualan/unduh")).toMatch(/format=xlsx&hanya=rincian&belah=pelanggan&sort=-pesanan/);
  await klik(q("penjualan-kartu-pesanan"));
  await klik(q("penjualan-dokumen-halaman-export-button"));
  expect(terakhir("/penjualan/unduh")).toMatch(/hanya=dokumen&ukuran=pesanan/);
  jawab({ "/penjualan/ringkasan": { ...RINGKASAN, bisa_unduh: false } });
  lupakanSaringan();
  await act(async () => { mounted[0].root.unmount(); }); mounted[0].host.remove(); mounted = [];
  await pasang(layar());
  expect(q("penjualan-unduh")).toBeNull();
  expect(q("penjualan-rincian-halaman-export")).toBeNull();
});

test("L9 pembanding 'bulan lalu' hanya untuk periode paling panjang satu bulan; tanggal bebas dijaga", () => {
  const kunci = (s) => pilihanBanding(s).map((b) => b.key);
  expect(kunci(SARINGAN_AWAL)).toContain("bulan_lalu");
  expect(kunci({ ...SARINGAN_AWAL, periode: "tahun_ini" })).not.toContain("bulan_lalu");
  expect(kunci({ ...SARINGAN_AWAL, periode: "bebas", dari: "2026-01-01", sampai: "2026-03-01" })).not.toContain("bulan_lalu");
  expect(ubahSaringan({ ...SARINGAN_AWAL, banding: "bulan_lalu" }, { periode: "tahun_ini" }).banding).toBe("sebelumnya");
  expect(galatTanggal({ ...SARINGAN_AWAL, periode: "bebas", dari: "2026-02-02", sampai: "2026-02-01" })).toMatch(/lebih awal/);
  const s = { ...SARINGAN_AWAL, kota: [{ value: "Bandung", label: "Bandung" }, { value: "__kosong__", label: "Tanpa kota" }], pt: "ent_a" };
  expect(kueri(s)).toBe("periode=bulan_ini&banding=sebelumnya&entity_id=ent_a&kota=Bandung&kota=__kosong__");
  expect(jumlahSaringan(s)).toBe(2);
});

test("L10 tooltip menulis kedua tanggal beserta nilainya; arah naik/turun tertulis, bukan hanya warna", async () => {
  const titik = { ...TREN.titik[0], kini: 5000000, dulu: 4000000 };
  const host = await pasang(<><IsiTooltip t={titik} d={TREN} /><Perubahan pct={-12.5} /></>);
  expect(host.textContent).toContain("Selasa, 1 Des 2026");
  expect(host.textContent).toContain("Minggu, 1 Nov 2026");
  expect(host.textContent).toMatch(/naik 25%/);
  expect(host.textContent).toMatch(/turun 12,5%/);
});

test("L11 keadaan pesanan: 'Menunggu persetujuan' = status itu saja (bukan + Dipesan); klik tahap membuka daftar Pesanan", async () => {
  const go = jest.fn();
  await pasang(layar({}, { go }));
  expect(q("penjualan-perlu-persetujuan").textContent).toMatch(/Menunggu persetujuan\s*4/);
  expect(q("penjualan-keadaan").textContent).toMatch(/tanpa pesanan sample/);
  await klik(q("penjualan-tahap-done"));
  expect(go).toHaveBeenCalledWith("orders", expect.objectContaining({ preset: { stage: "done" } }));
});

test("L12 judul jendela titik grafik mengikuti angkanya: Terkirim tidak lagi berjudul Pesanan", async () => {
  jawab({ "/penjualan/tren": (u) => ({ ...TREN, ukuran: u.includes("ukuran=terkirim") ? "terkirim" : "pesanan" }) });
  await pasang(layar());
  await klik(q("titik-0"));
  expect(q("penjualan-dokumen").textContent).toContain("Pesanan Selasa, 1 Des 2026");
  await klik(q("penjualan-dokumen-close"));
  await klik(q("penjualan-ukuran"));
  await klik(q("penjualan-ukuran-option-terkirim"));
  await klik(q("titik-0"));
  expect(terakhir("/penjualan/dokumen")).toContain("ukuran=terkirim");
  expect(q("penjualan-dokumen").textContent).toContain("Terkirim Selasa, 1 Des 2026");
  expect(q("penjualan-dokumen").textContent).not.toContain("Pesanan Selasa");
  await klik(q("penjualan-dokumen-tab-pesanan"));   // pindah tab di dalam jendela: judulnya ikut
  expect(q("penjualan-dokumen").textContent).toContain("Pesanan Selasa, 1 Des 2026");
  await klik(q("penjualan-dokumen-close"));
  await klik(q("penjualan-kartu-pesanan"));
  expect(q("penjualan-dokumen").textContent).toContain("Pembentuk angka Pesanan");
  await klik(q("penjualan-dokumen-tab-terkirim"));
  expect(q("penjualan-dokumen").textContent).toContain("Pembentuk angka Terkirim");
});

test("L13 angka tertinggal: tanda di atas kartu, dan layar memuat ulang sendiri sampai tersusul", async () => {
  const jam = [];
  const pasangJam = jest.spyOn(window, "setInterval").mockImplementation((f, ms) => { jam.push({ f, ms }); return jam.length; });
  const lepasJam = jest.spyOn(window, "clearInterval").mockImplementation((id) => { if (jam[id - 1]) jam[id - 1].f = null; });
  const detik30 = async () => { await act(async () => { jam.filter((j) => j.ms === 30000).forEach((j) => j.f?.()); }); await tunggu(); };
  try {
    let macet = true;
    jawab({ "/penjualan/ringkasan": () => ({ ...RINGKASAN, data: { ...RINGKASAN.data, disusul: macet } }) });
    await pasang(layar());
    expect(q("penjualan-tanda-data").textContent).toMatch(/Angka sedang disusul/);
    expect(q("penjualan-tanda-data").getAttribute("role")).toBe("status");
    macet = false;
    const n = alamat().filter((u) => u.includes("/penjualan/rincian")).length;
    await detik30();
    expect(alamat().filter((u) => u.includes("/penjualan/rincian")).length).toBeGreaterThan(n);   // semua bagian, bukan kartu saja
    expect(q("penjualan-tanda-data")).toBeNull();
    const m = alamat().length;
    await detik30();
    expect(alamat().length).toBe(m);                                    // sudah tersusul → tidak memuat terus-menerus
  } finally { pasangJam.mockRestore(); lepasJam.mockRestore(); }
});

test("L14 angka baru disiapkan: tanda yang sama, tanpa menyuruh memuat ulang", async () => {
  jawab({ "/penjualan/ringkasan": { ...RINGKASAN, data: { siap: false, disusul: false, per: "" } } });
  await pasang(layar());
  expect(q("penjualan-tanda-data").textContent).toMatch(/Angka sedang disiapkan dan bisa belum lengkap/);
});
