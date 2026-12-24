// G6-C — ajukan retur satu kali isi (komputer dan HP): satu permintaan simpan, alasan & foto sekali, cari lewat nomor roll,
// alamat jemput, antrean HP, dan semua pintu lama menuju form ini.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AjukanRetur from "../retur/AjukanRetur";
import SalesReturns from "../SalesReturns";
import { MobileReturns } from "../mobile/MobileSalesNative";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockOffline = jest.fn();
const mockAntrean = { hasil: [], kabar: null };
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
}));
jest.mock("../../../utils/offlineQueue", () => ({ offlinePost: (...a) => mockOffline(...a), subscribe: (fn) => { mockAntrean.kabar = fn; return () => {}; }, results: () => mockAntrean.hasil }));
jest.mock("../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange(e.target.value)}>
    <option value="" />{(p.options || []).filter((o) => o.value).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>));
jest.mock("../../../components/KNDatePicker", () => (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} />);
jest.mock("../../wms/grn/grnApi", () => ({ shrinkImage: async (file) => ({ file, width: 10, height: 10 }) }));
jest.mock("../ReturnDetail", () => ({ ret }) => <div data-testid="rincian">{ret.number}</div>);
jest.mock("../CreateSpecialOrderForm", () => () => null);
jest.mock("../mobile/MobileSalesFlows", () => ({ MobileReturnActions: () => null, MobileSpecialOrderDetail: () => null, OdStatus: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = () => {};

const ALAMAT = { id: "ad1", label: "Toko", address: "Jl. Braga 1", city: "Bandung", recipient_name: "Ani", phone: "0812", is_primary: true };
const roll = (id, no, p, sisa = 100, kirim = 100) => ({ roll_id: id, roll_no: no, product_id: p, product_name: `Kain ${p}`, sku: p, color: "Navy", lot: "L1",
  unit: "yard", shipped_qty: kirim, remaining: sisa, shipment_no: "SJ-1" });
const FORM = {
  order: { id: "o1", number: "KSC/SO-1", customer_id: "c1", customer_name: "Toko Ani", entity_id: "ent_ksc" },
  customer: { id: "c1", name: "Toko Ani", pic_name: "Ani", phone: "0812", city: "Bandung", addresses: [ALAMAT] }, address_id: "ad1",
  rolls: [roll("r1", "R-1", "p1"), roll("r2", "R-2", "p1", 80, 80), roll("r3", "R-3", "p2", 50.5, 50.5)],
  reasons: [{ value: "warna_beda", label: "Warna beda", ongkir_ditanggung: "kn" }, { value: "salah_pesan", label: "Salah pesan", ongkir_ditanggung: "pelanggan" },
    { value: "lain", label: "Lain-lain (tulis di catatan)", ongkir_ditanggung: "kn", butuh_catatan: true }],
  wishes: [{ value: "ganti_barang", label: "Ganti barang" }, { value: "nota_kredit", label: "Nota kredit" }],
  methods: [{ value: "dijemput", label: "Dijemput", date: "2026-12-25" }, { value: "dikirim_toko", label: "Dikirim toko", date: "2026-12-24" }, { value: "diantar_sales", label: "Diantar sales", date: "2026-12-24" }],
  photo_min: 1, photo_max: 10, window: { within: true, blocked: false, deadline: "2026-12-31", days: 7 },
};
const PESANAN = { id: "o1", number: "KSC/SO-1", customer_name: "Toko Ani", created_at: "2026-12-20T03:00:00Z", returnable_qty: 230.5 };
const RETUR = { id: "ret1", number: "KSC/RTN-1", status: "pending_approval", items: [], order_number: "KSC/SO-1" };
let jawab; let roots = [];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 12) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const tunggu = async (ms) => { await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); await flush(); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
const isi = async (id, teks) => {
  const el = q(id); const setel = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
  await act(async () => { setel.call(el, teks); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); }); await flush();
};
const foto = async (id = "retur-foto-pilih") => {
  const el = q(id); const f = new File(["abc"], "cacat.jpg", { type: "image/jpeg" });
  Object.defineProperty(el, "files", { value: [f], configurable: true });
  await act(async () => { el.dispatchEvent(new Event("change", { bubbles: true })); }); await tunggu(30);
};
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await flush();
}
const galat = (status, detail) => Object.assign(new Error("x"), { response: { status, data: { detail } } });
const lengkapi = async () => {
  await klik("retur-roll-r1"); await isi("retur-alasan", "warna_beda"); await foto();
  await klik("retur-minta-nota_kredit"); await klik("retur-cara-dikirim_toko");
};

beforeEach(() => {
  jawab = {
    "/api/sales-returns-form/pesanan/o1": FORM,
    "/api/sales-returns/eligible-orders": { items: [PESANAN], total: 1, page: 1, has_more: false },
  };
  mockGet.mockReset().mockImplementation(async (url) => {
    const j = jawab[url];
    if (j instanceof Error) throw j;
    return { data: typeof j === "function" ? await j() : (j ?? {}) };
  });
  mockPost.mockReset().mockResolvedValue({ data: RETUR, headers: {} });
  mockOffline.mockReset().mockResolvedValue({ queued: false, data: RETUR });
  sessionStorage.clear(); localStorage.clear(); mockAntrean.hasil = [];
});
afterEach(async () => { await act(async () => roots.forEach((r) => r.unmount())); roots = []; document.body.innerHTML = ""; });

test("komputer: pilih pesanan lalu isi → SATU kali simpan berisi semuanya, bentuk yang dibaca server", async () => {
  const selesai = jest.fn();
  await mount(<AjukanRetur onClose={() => {}} onSaved={selesai} />);
  await tunggu(350);
  await klik("retur-pesanan-o1");
  expect(q("retur-simpan").disabled).toBe(true);
  expect(q("retur-kurang").textContent).toContain("barang");
  await lengkapi();
  expect(q("retur-kurang")).toBeNull();
  await isi("retur-roll-r1-jumlah", "40,5");
  expect(q("retur-roll-r1-potong")).not.toBeNull();
  await klik("retur-roll-r1-label");
  await klik("retur-simpan");
  expect(mockPost).toHaveBeenCalledTimes(1);
  const [url, badan, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/sales-returns-form");
  expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
  expect(badan).toEqual({
    order_id: "o1", wish: "nota_kredit", notes: "",
    items: [{ roll_id: "r1", quantity: 40.5, unit: "yard", reason: "warna_beda", scan_method: "pilih", label_missing: true }],
    return_plan: { cara: "dikirim_toko", address_id: "", date: "2026-12-24" },
    photos: [{ name: "cacat.jpg", type: "image/jpeg", data: "YWJj" }],
  });
  expect(selesai).toHaveBeenCalledWith({ queued: false, doc: RETUR, order: FORM.order });
  // Yang diputuskan QC/Admin dan yang diturunkan sistem tidak ditanyakan.
  ["return-type-select", "submit-now-check", "retur-kondisi", "return-cond-replacement_proof"].forEach((t) => expect(q(t)).toBeNull());
});

test("alasan satu untuk semua barang; dimatikan → satu per barang", async () => {
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  expect(q("retur-cari")).toBeNull();                 // dari pesanan → tidak ditanya pesanannya lagi
  await klik("retur-roll-r1");
  expect(q("retur-alasan-sama")).toBeNull();          // satu barang: tidak ada yang perlu disamakan
  await klik("retur-semua-p2");
  await isi("retur-alasan", "warna_beda");
  await klik("retur-alasan-sama");
  await isi("retur-alasan-p2", "salah_pesan");
  await foto(); await klik("retur-minta-ganti_barang"); await klik("retur-cara-diantar_sales"); await klik("retur-simpan");
  expect(mockPost.mock.calls[0][1].items.map((x) => [x.roll_id, x.quantity, x.reason])).toEqual([["r1", 100, "warna_beda"], ["r3", 50.5, "salah_pesan"]]);
});

test("alasan lain-lain menahan kirim sampai catatannya ditulis", async () => {
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  await lengkapi();
  expect(q("retur-simpan").disabled).toBe(false);
  await isi("retur-alasan", "lain");
  expect(q("retur-simpan").disabled).toBe(true);
  expect(q("retur-kurang").textContent).toContain("catatan");
  await isi("retur-catatan", "Toko salah hitung kebutuhan");
  await klik("retur-simpan");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ notes: "Toko salah hitung kebutuhan", items: [{ reason: "lain" }] });
});

test("jumlah di luar sisa menahan kirim dan menyebut rollnya", async () => {
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  await lengkapi();
  await isi("retur-roll-r1-jumlah", "120");
  expect(q("retur-simpan").disabled).toBe(true);
  expect(q("retur-kurang").textContent).toContain("jumlah roll R-1");
});

test("dijemput: alamat toko terpilih sendiri; toko tanpa alamat lengkap menahan kirim", async () => {
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  await lengkapi(); await klik("retur-cara-dijemput");
  expect(q("retur-alamat").textContent).toContain("Jl. Braga 1");
  expect(q("retur-tanggal").value).toBe("2026-12-25");
  await klik("retur-simpan");
  expect(mockPost.mock.calls[0][1].return_plan).toEqual({ cara: "dijemput", address_id: "ad1", date: "2026-12-25" });

  jawab["/api/sales-returns-form/pesanan/o2"] = { ...FORM, order: { ...FORM.order, id: "o2" }, address_id: "", customer: { ...FORM.customer, addresses: [] } };
  await mount(<AjukanRetur orderAwal={{ ...PESANAN, id: "o2" }} onClose={() => {}} onSaved={() => {}} />);
  const akhir = [...document.querySelectorAll('[data-testid="retur-cara-dijemput"]')].pop();
  await act(async () => akhir.click()); await flush();
  expect([...document.querySelectorAll('[data-testid="retur-kurang"]')].pop().textContent).toContain("alamat penjemputan");
});

test("mencari dengan nomor roll membuka pesanannya dan langsung mencentang roll itu", async () => {
  jawab["/api/sales-returns/eligible-orders"] = { items: [], total: 0, page: 1, has_more: false };
  jawab["/api/sales-returns-form/roll"] = { roll_id: "r2", roll_no: "R-2", order_id: "o1", order_number: "KSC/SO-1" };
  await mount(<AjukanRetur onClose={() => {}} onSaved={() => {}} />);
  await isi("retur-cari", "R-2"); await tunggu(350);
  expect(mockGet).toHaveBeenCalledWith("/api/sales-returns-form/roll", { params: { code: "R-2" } });
  await klik("retur-hasil-roll");
  expect(q("retur-roll-r2").checked).toBe(true);
  expect(q("retur-roll-r1").checked).toBe(false);
});

test("pesanan dicari dan dihalaman-kan server, tidak bergantung pada daftar yang dibawa peramban", async () => {
  jawab["/api/sales-returns/eligible-orders"] = { items: [PESANAN], total: 12, page: 1, has_more: true };
  await mount(<AjukanRetur onClose={() => {}} onSaved={() => {}} />);
  await isi("retur-cari", "Toko Ani"); await tunggu(350);
  const cari = () => mockGet.mock.calls.filter(([u]) => u === "/api/sales-returns/eligible-orders").map(([, c]) => c.params);
  expect(cari()).toEqual([{ q: "Toko Ani", page: 1, page_size: 10 }]);
  jawab["/api/sales-returns/eligible-orders"] = { items: [{ ...PESANAN, id: "o9", number: "KSC/SO-9" }], total: 12, page: 2, has_more: false };
  await klik("retur-cari-lagi");
  expect(cari()[1]).toEqual({ q: "Toko Ani", page: 2, page_size: 10 });
  expect(q("retur-pesanan-o1")).not.toBeNull(); expect(q("retur-pesanan-o9")).not.toBeNull();
});

test("roll yang sudah diretur: kalimat server tampil, bukan daftar kosong", async () => {
  jawab["/api/sales-returns/eligible-orders"] = { items: [], total: 0, page: 1, has_more: false };
  jawab["/api/sales-returns-form/roll"] = galat(409, { code: "ROLL_SUDAH_DIKLAIM", message: "Roll R-9 sudah ada di retur KSC/RTN-7." });
  await mount(<AjukanRetur onClose={() => {}} onSaved={() => {}} />);
  await isi("retur-cari", "R-9"); await tunggu(350);
  expect(q("retur-cari-kosong").textContent).toContain("Roll R-9 sudah ada di retur KSC/RTN-7.");
});

test("isi pesanan yang datang terlambat tidak menimpa pesanan yang terakhir dipilih", async () => {
  let lepas; const lambat = new Promise((r) => { lepas = r; });
  jawab["/api/sales-returns/eligible-orders"] = { items: [PESANAN, { ...PESANAN, id: "o2", number: "KSC/SO-2" }], total: 2, page: 1, has_more: false };
  jawab["/api/sales-returns-form/pesanan/o1"] = () => lambat;
  jawab["/api/sales-returns-form/pesanan/o2"] = { ...FORM, order: { ...FORM.order, id: "o2", number: "KSC/SO-2" } };
  await mount(<AjukanRetur onClose={() => {}} onSaved={() => {}} />);
  await tunggu(350);
  await klik("retur-pesanan-o1"); await klik("retur-ganti-pesanan"); await tunggu(350); await klik("retur-pesanan-o2");
  await act(async () => { lepas(FORM); }); await flush();
  expect(q("retur-pesanan-terpilih").textContent).toContain("KSC/SO-2");
});

test("galat server tampil di form dan isian tetap ada", async () => {
  mockPost.mockRejectedValueOnce(galat(409, { code: "ROLL_SUDAH_DIKLAIM", message: "Roll R-1 sudah ada di retur KSC/RTN-7." }));
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  await lengkapi(); await klik("retur-simpan");
  expect(q("retur-form-error").textContent).toContain("Roll R-1 sudah ada di retur KSC/RTN-7.");
  expect(q("retur-roll-r1").checked).toBe(true);
});

test("HP: dikirim lewat antrean dengan nama barisnya; sinyal putus dan memori penuh dijelaskan", async () => {
  const selesai = jest.fn();
  mockOffline.mockResolvedValueOnce({ queued: true, key: "k1" });
  await mount(<AjukanRetur hp orderAwal={PESANAN} onClose={() => {}} onSaved={selesai} />);
  await lengkapi(); await klik("retur-simpan");
  expect(mockPost).not.toHaveBeenCalled();
  const [url, badan, opsi] = mockOffline.mock.calls[0];
  expect(url).toBe("/api/sales-returns-form"); expect(badan.items).toHaveLength(1);
  expect(opsi).toEqual({ label: "Retur KSC/SO-1", baris: ["Kain p1, roll R-1"] });
  expect(selesai).toHaveBeenCalledWith({ queued: true, doc: null, order: FORM.order });

  mockOffline.mockRejectedValueOnce(Object.assign(new Error("penuh"), { name: "QuotaExceededError" }));
  await klik("retur-simpan");
  expect(q("retur-form-error").textContent).toMatch(/HP.*penuh/);
});

test("HP: retur dari antrean terkirim → daftar dimuat lagi", async () => {
  jawab["/api/sales-returns"] = { items: [RETUR] };
  const kali = () => mockGet.mock.calls.filter(([u]) => u === "/api/sales-returns").length;
  await mount(<MobileReturns user={SALES} />);
  expect(kali()).toBe(1);
  await act(async () => mockAntrean.kabar()); expect(kali()).toBe(1);   // baru masuk antrean, belum ada yang terkirim
  mockAntrean.hasil = [{ label: "Retur KSC/SO-1", ok: true, at: "2026-12-24T09:00:00Z" }];
  await act(async () => mockAntrean.kabar()); await flush();
  expect(kali()).toBe(2);
});

test("lewat batas retur: diberi tahu, tidak ditahan", async () => {
  jawab["/api/sales-returns-form/pesanan/o1"] = { ...FORM, window: { within: false, blocked: true, deadline: "2026-12-01", days: 7 } };
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  expect(q("retur-batas").textContent).toMatch(/lewat.*penyetuju menulis alasannya saat menyetujui/);
  await lengkapi();
  expect(q("retur-simpan").disabled).toBe(false);
});

test("barang lama tanpa nomor roll: satu baris berisi jumlah, dikirim dengan produknya", async () => {
  jawab["/api/sales-returns-form/pesanan/o1"] = { ...FORM, unnumbered: [{ product_id: "p9", product_name: "Kain lama", sku: "KL", color: "Putih", unit: "yard", remaining: 60 }] };
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  await klik("retur-roll-produk:p9");
  expect(q("retur-produk-p9").textContent).toContain("Tanpa nomor roll");
  await isi("retur-roll-produk:p9-jumlah", "75");
  expect(q("retur-kurang").textContent).toContain("jumlah Kain lama");
  await isi("retur-roll-produk:p9-jumlah", "25");
  expect(q("retur-roll-produk:p9-potong")).toBeNull();          // tidak ada roll yang "dipotong"
  await isi("retur-alasan", "warna_beda"); await foto(); await klik("retur-minta-nota_kredit"); await klik("retur-cara-dikirim_toko"); await klik("retur-simpan");
  const [x] = mockPost.mock.calls[0][1].items;
  expect(x).toMatchObject({ product_id: "p9", quantity: 25, unit: "yard", reason: "warna_beda" });
  expect(x).not.toHaveProperty("roll_id");
});

test("satu roll diberi alasan sendiri lewat tautan; isiannya tidak tampil dari awal", async () => {
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  await lengkapi();
  expect(q("retur-roll-r1-alasan-lain")).toBeNull();            // satu roll: alasannya yang di bawah
  await klik("retur-roll-r2");
  expect(q("retur-roll-r2-alasan")).toBeNull();
  await klik("retur-roll-r2-alasan-lain"); await isi("retur-roll-r2-alasan", "lain");
  expect(q("retur-kurang").textContent).toContain("catatan");
  await klik("retur-roll-r2-alasan-samakan"); expect(q("retur-kurang")).toBeNull();
  await klik("retur-roll-r2-alasan-lain"); await isi("retur-roll-r2-alasan", "salah_pesan"); await klik("retur-simpan");
  expect(mockPost.mock.calls[0][1].items.map((x) => [x.roll_id, x.reason])).toEqual([["r1", "warna_beda"], ["r2", "salah_pesan"]]);
});

test("roll yang sudah punya retur: diberi tahu nomornya, tetap boleh lanjut", async () => {
  jawab["/api/sales-returns-form/pesanan/o1"] = { ...FORM, rolls: [{ ...roll("r1", "R-1", "p1", 60, 100), returns: [{ number: "KSC/RTN-7", quantity: 40 }] }] };
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  await lengkapi();
  expect(q("retur-roll-r1-sudah").textContent).toContain("Sudah ada retur KSC/RTN-7 (40 yard) untuk roll ini.");
  expect(q("retur-roll-r1-sudah").textContent).not.toContain("sama");
  await isi("retur-roll-r1-jumlah", "40");
  expect(q("retur-roll-r1-sudah").textContent).toContain("Jumlahnya sama");
  expect(q("retur-simpan").disabled).toBe(false);
});

test("kebijakan yang tidak menerima permintaan apa pun dijelaskan, bukan pilihan kosong", async () => {
  jawab["/api/sales-returns-form/pesanan/o1"] = { ...FORM, wishes: [] };
  await mount(<AjukanRetur orderAwal={PESANAN} onClose={() => {}} onSaved={() => {}} />);
  expect(q("retur-minta-kosong").textContent).toContain("Kebijakan Retur");
});

const SALES = { id: "s1", role: "sales", name: "Sari", permissions: { sales_return: ["view", "create"] } };
test("pintu lama: tombol Ajukan retur (komputer dan HP), dan Ajukan retur di kartu pesanan → form ini", async () => {
  jawab["/api/sales-returns"] = { items: [RETUR], total: 1, page: 1, page_size: 20 };
  jawab["/api/sales-returns/status-counts"] = { all: 1 };
  await mount(<SalesReturns currentUser={SALES} />);
  await klik("create-return-btn");
  expect(q("retur-form")).not.toBeNull();
  await act(async () => roots.forEach((r) => r.unmount())); roots = []; document.body.innerHTML = "";

  await mount(<MobileReturns user={SALES} />);
  await klik("m-return-new");
  expect(q("retur-form")).not.toBeNull();
  await act(async () => roots.forEach((r) => r.unmount())); roots = []; document.body.innerHTML = "";

  await mount(<MobileReturns user={SALES} initialOrder={PESANAN} />);
  expect(q("retur-pesanan-terpilih").textContent).toContain("KSC/SO-1");
  await lengkapi(); await klik("retur-simpan");
  expect(q("m-return-detail").textContent).toContain("KSC/RTN-1");   // langsung ke rincian (tombol Ambil barang ada di sana)
});
