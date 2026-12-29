// BSK-T11 — Jual BS (Pesanan BS), Ajukan hapus, layar Penghapusan, aksi BS dari PO di penerimaan, tanda pelanggan.
// Angka harapan dihitung tangan di komentar. API ditiru; wewenang tombol dari izin (`can`), bukan nama peran.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import BarangBsView from "../inventory/bs/BarangBsView";
import BsJualModal from "../inventory/bs/BsJualModal";
import BsAjukanHapusModal from "../inventory/bs/BsAjukanHapusModal";
import BsPenghapusanView, { hapusCsvKolom } from "../inventory/bs/BsPenghapusanView";
import CustomerGradeRulesCard from "../sales_admin/CustomerGradeRulesCard";
import { ViewPresetProvider } from "../../context/ViewPresetContext";
import { ACTION_LABEL, KIND_LABEL, allowedActions } from "../wms/grn/grnApi";
import { RES_LABEL } from "../purchasing/GrnDocVariance";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockAskReason = jest.fn();
const mockAskConfirm = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), put: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../services/confirmService", () => ({
  __esModule: true,
  askReason: (...a) => mockAskReason(...a),
  askConfirm: (...a) => mockAskConfirm(...a),
  askChoice: jest.fn(async () => "page"),
}));
jest.mock("../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (v) => v,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} /> }));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      <option value="">—</option>
      {(p.options || []).filter((o) => o.value !== "").map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
const mockPelanggan = [{ id: "c1", name: "Toko C" }];
// G5-D — pelanggan dicari di server (`PelangganSelect`); di sini <select> polos dengan pelanggan uji.
jest.mock("../crm/picker/PelangganSelect", () => ({ __esModule: true, pelangganPerId: async () => [],
  default: (p) => (
    <select data-testid={p.testId} value={p.value || ""} disabled={!!p.disabled} onChange={(e) => p.onSelect(mockPelanggan.find((c) => c.id === e.target.value) || null)}>
      <option value="">-</option>{mockPelanggan.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
    </select>) }));
jest.mock("../../components/EntityScopeBanner", () => ({ __esModule: true, default: () => <div data-testid="stub-scope" /> }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const flush = async (n = 5) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
const klik = async (el, kali = 1) => { await act(async () => { for (let i = 0; i < kali; i += 1) el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); };
async function ketik(el, nilai) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : el.tagName === "SELECT" ? HTMLSelectElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
}

const KARUNG1 = { id: "k1", nomor: "KRG-00001", bentuk: "karung", product_id: "p_campur", produk: "BS Kiloan Campur", qty: 25.5, unit: "kg",
  owner_entity_id: "ent_ksc", pt: "PT KSC", keadaan: "tersedia" };
const KARUNG2 = { ...KARUNG1, id: "k2", nomor: "KRG-00002", qty: 10 };
const ROLL = { id: "r2", nomor: "R-0042", bentuk: "roll", product_id: "p_katun", produk: "Katun Combed", qty: 100, unit: "yard",
  owner_entity_id: "ent_ksc", pt: "PT KSC", keadaan: "tersedia" };
const TOKO = { id: "c1", name: "Toko Bima", pic_name: "Bima", phone: "62811", city: "Bandung", bisa_pilih: true, relasi: "milik", addresses: [{ id: "a1", label: "Utama", address: "Jl. A", city: "Bandung" }] };
const HARGA = { harga: {
  p_campur: { product_id: "p_campur", nama: "BS Kiloan Campur", satuan: "kg", harga: 4000, kosong: false },
  p_katun: { product_id: "p_katun", nama: "Katun Combed", satuan: "yard", harga: 12000, kosong: false },
} };
const amplop = (items) => ({ data: { items, total: items.length, page: 1, page_size: 50, has_more: false } });

const HAPUS_LIST = [
  { id: "h1", number: "HBS-0001", entity_id: "ent_ksc", pt: "PT KSC", status: "menunggu", alasan: "Tidak laku 1 tahun", jumlah_barang: 2,
    total_nilai: 250000, diajukan_oleh: { id: "u1", name: "Sari" }, diajukan_pada: "2026-12-10T03:00:00Z", diputus_oleh: {}, tanggal: "" },
  { id: "h2", number: "HBS-0002", entity_id: "ent_ksc", pt: "PT KSC", status: "disetujui", alasan: "Rusak", jumlah_barang: 1,
    total_nilai: 0, diajukan_oleh: { id: "u1", name: "Sari" }, diajukan_pada: "2026-12-09T03:00:00Z", diputus_oleh: { id: "u2", name: "Budi" }, tanggal: "2026-12-11" },
];
const HAPUS_RINCI = { ...HAPUS_LIST[0], items: [
  { roll_id: "k1", roll_no: "KRG-00001", bentuk: "karung", product_id: "p_campur", produk: "BS Kiloan Campur", qty: 25.5, unit: "kg", nilai: 100000 },
  { roll_id: "r2", roll_no: "R-0042", bentuk: "roll", product_id: "p_katun", produk: "Katun Combed", qty: 100, unit: "yard", nilai: 150000 }] };

function sediakan({ harga = HARGA, daftar = HAPUS_LIST } = {}) {
  mockGet.mockImplementation((url, cfg) => {
    if (url === "/api/customer-picker") return Promise.resolve({ data: { items: [TOKO], has_more: false } });
    if (url === "/api/bs/harga") return Promise.resolve({ data: harga });
    if (url === "/api/payment-methods") return Promise.resolve({ data: [{ code: "transfer", name: "Transfer bank", needs_account: "tidak", directions: ["masuk"] }] });
    if (url === "/api/bs/penghapusan") {
      const st = cfg?.params?.status;
      const rows = st ? daftar.filter((d) => d.status === st) : daftar;
      return Promise.resolve(amplop(rows));
    }
    if (url === "/api/bs/penghapusan/h1") return Promise.resolve({ data: HAPUS_RINCI });
    if (url === "/api/bs/penghapusan/h2") return Promise.resolve({ data: { ...HAPUS_LIST[1], items: [] } });
    if (url === "/api/bs/penghapusan/hx") return Promise.reject({ response: { status: 404, data: { detail: { code: "PENGHAPUSAN_TIDAK_DITEMUKAN", message: "Pengajuan hapus tidak ditemukan." } } } });
    if (url === "/api/bs/stok") return Promise.resolve(amplop([KARUNG1, ROLL]));
    if (url === "/api/customers") return Promise.resolve({ data: [{ id: "c1", name: "Toko Bima" }] });
    if (url === "/api/customers/c1/grade-rules") return Promise.resolve({ data: { rule: { min_grade: "", preferred_grades: [], accept_bs: false } } });
    if (url === "/api/enums") return Promise.resolve({ data: {} });
    return Promise.resolve({ data: {} });
  });
}
const kosongkan = async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; };
const posts = (url) => mockPost.mock.calls.filter((c) => c[0] === url);

beforeEach(() => { sediakan(); mockAskConfirm.mockResolvedValue(true); });
afterEach(async () => {
  await kosongkan();
  mockGet.mockReset(); mockPost.mockReset(); mockAskReason.mockReset(); mockAskConfirm.mockReset();
});

async function pilihToko() {
  await klik(q("bs-jual-toko-pick-c1"));
  await flush();
}

describe("BSK-T11 — Jual BS (Pesanan BS)", () => {
  test("U1 payload Pesanan BS: quality_class bs, karung take_qty 0, jumlah = Σ berat; konfirmasi menyebut total dan PT", async () => {
    mockPost.mockResolvedValue({ data: { id: "so1", number: "SO-1" } });
    const onDone = jest.fn();
    await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[KARUNG1, KARUNG2]} onDone={onDone} />);
    await pilihToko();
    // harga 4.000/kg × (25,5 + 10 = 35,5 kg) = 142.000
    expect(mockGet.mock.calls.some((c) => c[0] === "/api/bs/harga" && c[1].params.customer_id === "c1" && c[1].params.product_ids === "p_campur")).toBe(true);
    expect(teks(q("bs-jual-total"))).toContain("142.000");
    await klik(q("bs-jual-simpan"));
    expect(mockAskConfirm).toHaveBeenCalledTimes(1);
    const msg = mockAskConfirm.mock.calls[0][0].message;
    expect(msg).toBe("Buat Pesanan BS Rp 142.000 untuk Toko Bima di PT KSC?");
    const [url, body, cfg] = mockPost.mock.calls.find((c) => c[0] === "/api/sales-orders");
    expect(url).toBe("/api/sales-orders");
    expect(body.quality_class).toBe("bs");
    expect(body.customer_id).toBe("c1");
    expect(body.entity_id).toBe("ent_ksc");
    expect(body.shipping_address_id).toBe("a1");
    expect(body.items).toHaveLength(1);
    const it = body.items[0];
    expect(it).toMatchObject({ product_id: "p_campur", quantity: 35.5, unit: "kg", purchase_mode: "roll", rounding_choice: "exact_whole", target_quantity: 35.5 });
    expect(it.roll_lines).toEqual([{ roll_id: "k1", take_qty: 0 }, { roll_id: "k2", take_qty: 0 }]);
    expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
    expect(onDone).toHaveBeenCalledWith({ id: "so1", number: "SO-1" });
  });

  const IZIN_POTONG = { order: ["create", "exact_cut"] };
  test("U2 roll BS dengan order.exact_cut: utuh = exact_whole take_qty 0; yard sebagian = exact_cut take_qty yard", async () => {
    mockPost.mockResolvedValue({ data: { id: "so2", number: "SO-2" } });
    await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[ROLL]} perms={IZIN_POTONG} onDone={() => {}} />);
    await pilihToko();
    // utuh: 100 yard × 12.000 = 1.200.000; 40 yard × 12.000 = 480.000
    expect(teks(q("bs-jual-total"))).toContain("1.200.000");
    await klik(q("bs-jual-simpan"));
    const utuh = mockPost.mock.calls.find((c) => c[0] === "/api/sales-orders")[1].items[0];
    expect(utuh).toMatchObject({ quantity: 100, rounding_choice: "exact_whole", target_quantity: 100 });
    expect(utuh.roll_lines).toEqual([{ roll_id: "r2", take_qty: 0 }]);
    mockPost.mockClear();
    await ketik(q("bs-jual-yard-r2"), "40");
    expect(teks(q("bs-jual-total"))).toContain("dihitung");   // harga dihitung lagi untuk jumlah barunya (syarat minimum harga khusus)
    await act(async () => { await new Promise((r) => setTimeout(r, 350)); });
    expect(mockGet.mock.calls.filter((c) => c[0] === "/api/bs/harga").pop()[1].params).toMatchObject({ product_ids: "p_katun", jumlah: "40", satuan: "yard" });
    expect(teks(q("bs-jual-total"))).toContain("480.000");
    await klik(q("bs-jual-simpan"));
    const body = mockPost.mock.calls.find((c) => c[0] === "/api/sales-orders")[1];
    expect(body.items[0]).toMatchObject({ product_id: "p_katun", quantity: 40, unit: "yard", target_quantity: 40, rounding_choice: "exact_cut" });
    expect(body.items[0].roll_lines).toEqual([{ roll_id: "r2", take_qty: 40 }]);
  });

  test("U2b tanpa order.exact_cut: tanpa kolom yard, roll dijual utuh (exact_whole)", async () => {
    mockPost.mockResolvedValue({ data: { id: "so3", number: "SO-3" } });
    await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[ROLL]} perms={{ order: ["create"] }} onDone={() => {}} />);
    await pilihToko();
    expect(q("bs-jual-yard-r2")).toBeNull();
    await klik(q("bs-jual-simpan"));
    const it = mockPost.mock.calls.find((c) => c[0] === "/api/sales-orders")[1].items[0];
    expect(it).toMatchObject({ quantity: 100, rounding_choice: "exact_whole" });
    expect(it.roll_lines).toEqual([{ roll_id: "r2", take_qty: 0 }]);
  });

  test("U3 yard melebihi sisa roll ditolak tanpa mengirim", async () => {
    await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[ROLL]} perms={IZIN_POTONG} onDone={() => {}} />);
    await pilihToko();
    await ketik(q("bs-jual-yard-r2"), "150");
    await klik(q("bs-jual-simpan"));
    expect(posts("/api/sales-orders")).toHaveLength(0);
    expect(teks(q("bs-jual-modal"))).toContain("melebihi sisa roll");
  });

  test("U4 produk tanpa harga ditandai dan memblokir Simpan", async () => {
    sediakan({ harga: { harga: { p_campur: { product_id: "p_campur", nama: "BS Kiloan Campur", satuan: "kg", harga: 0, kosong: true } } } });
    await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[KARUNG1]} onDone={() => {}} />);
    await pilihToko();
    expect(teks(q("bs-jual-harga-kosong-p_campur"))).toContain("Harga belum ada");
    expect(q("bs-jual-simpan").disabled).toBe(true);
    await klik(q("bs-jual-simpan"));
    expect(mockAskConfirm).not.toHaveBeenCalled();
    expect(posts("/api/sales-orders")).toHaveLength(0);
  });

  test("U5 galat PELANGGAN_BELUM_TERIMA_BS tampil sebagai teksnya", async () => {
    const teksServer = "Pelanggan Toko Bima belum ditandai menerima BS. Tandai di aturan grade pelanggan lebih dulu.";
    mockPost.mockRejectedValue({ response: { status: 409, data: { detail: { code: "PELANGGAN_BELUM_TERIMA_BS", message: teksServer } } } });
    const onDone = jest.fn();
    await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[KARUNG1]} onDone={onDone} />);
    await pilihToko();
    await klik(q("bs-jual-simpan"));
    expect(teks(q("bs-jual-modal"))).toContain(teksServer);
    expect(onDone).not.toHaveBeenCalled();
  });

  test("G2-A: toko tanpa alamat, kirim terkunci sampai alamat diisi; ambil sendiri tidak butuh alamat", async () => {
    const asli = TOKO.addresses;
    TOKO.addresses = [];
    try {
      mockPost.mockResolvedValue({ data: { id: "so1", number: "SO-1" } });
      await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[KARUNG1]} onDone={() => {}} />);
      await pilihToko();
      expect(teks(q("bs-jual-kirim"))).toContain("belum punya alamat kirim");
      expect(q("bs-jual-simpan").disabled).toBe(true);
      await klik(q("bs-jual-cara-ambil"));
      expect(q("bs-jual-kirim")).toBeNull();
      await ketik(q("bs-jual-tgl"), "2099-01-02");
      expect(q("bs-jual-simpan").disabled).toBe(false);
      await klik(q("bs-jual-simpan"));
      const [, body] = posts("/api/sales-orders")[0];
      expect(body.fulfillment_method).toBe("ambil");
      expect(body.shipping_address_id).toBe("");
    } finally { TOKO.addresses = asli; }
  });

  test("U6 konfirmasi ditolak = tidak ada pesanan; barang dari dua PT diblokir", async () => {
    mockAskConfirm.mockResolvedValue(false);
    await mount(<BsJualModal open onClose={() => {}} entityId="ent_ksc" items={[KARUNG1]} onDone={() => {}} />);
    await pilihToko();
    await klik(q("bs-jual-simpan"));
    expect(mockAskConfirm).toHaveBeenCalledTimes(1);
    expect(posts("/api/sales-orders")).toHaveLength(0);
    await kosongkan();
    await mount(<BsJualModal open onClose={() => {}} entityId="all" items={[KARUNG1, { ...KARUNG2, owner_entity_id: "ent_lain", pt: "PT Lain" }]} onDone={() => {}} />);
    expect(teks(q("bs-jual-modal"))).toContain("lebih dari satu PT");
    expect(q("bs-jual-simpan").disabled).toBe(true);
  });
});

describe("BSK-T11 — Ajukan hapus", () => {
  test("H1 menolak tanpa alasan; dengan alasan mengirim roll_ids, alasan, entity_id, kunci", async () => {
    mockPost.mockResolvedValue({ data: { id: "h9", number: "HBS-0009", status: "menunggu" } });
    const onDone = jest.fn();
    await mount(<BsAjukanHapusModal open onClose={() => {}} entityId="ent_ksc" items={[KARUNG1, ROLL]} onDone={onDone} />);
    expect(teks(q("bs-hapus-daftar"))).toContain("KRG-00001");
    expect(teks(q("bs-hapus-daftar"))).toContain("R-0042");
    await klik(q("bs-hapus-simpan"));
    expect(posts("/api/bs/penghapusan")).toHaveLength(0);
    expect(teks(q("bs-hapus-modal"))).toContain("Isi alasan");
    await ketik(q("bs-hapus-alasan"), "Tidak laku lebih dari setahun");
    await klik(q("bs-hapus-simpan"));
    const body = posts("/api/bs/penghapusan")[0][1];
    expect(body.roll_ids).toEqual(["k1", "r2"]);
    expect(body.alasan).toBe("Tidak laku lebih dari setahun");
    expect(body.entity_id).toBe("ent_ksc");
    expect(typeof body.kunci).toBe("string");
    expect(body.kunci.length).toBeGreaterThan(3);
    expect(onDone).toHaveBeenCalled();
    expect(teks(q("bs-hapus-hasil"))).toContain("HBS-0009");
  });
});

const IZIN_SETUJU = { bs: ["view", "create", "approve"], costing: ["view"] };
const IZIN_LIHAT = { bs: ["view"] };

describe("BSK-T11 — layar Penghapusan", () => {
  test("P1 daftar HBS- dengan saringan status; kolom Total nilai hanya dengan costing.view; CSV berkolom persis", async () => {
    await mount(<BsPenghapusanView entityId="ent_ksc" perms={IZIN_SETUJU} />);
    expect(teks(q("bs-hapus-row-h1"))).toContain("HBS-0001");
    expect(teks(q("bs-hapus-table"))).toContain("Total nilai");
    expect(teks(q("bs-hapus-row-h1"))).toContain("250.000");
    expect(hapusCsvKolom(true).map((c) => c.header)).toEqual(
      ["Nomor", "Tanggal", "PT", "Barang (jumlah)", "Total nilai", "Status", "Diajukan oleh", "Diputus oleh", "Alasan"]);
    expect(hapusCsvKolom(false).map((c) => c.header)).not.toContain("Total nilai");
    await ketik(q("bs-hapus-status"), "menunggu"); await flush();
    expect(mockGet.mock.calls.some((c) => c[0] === "/api/bs/penghapusan" && c[1]?.params?.status === "menunggu")).toBe(true);
    await kosongkan();
    await mount(<BsPenghapusanView entityId="ent_ksc" perms={IZIN_LIHAT} />);
    expect(teks(q("bs-hapus-table"))).not.toContain("Total nilai");
    expect(teks(q("bs-hapus-row-h1"))).not.toContain("250.000");
  });

  test("P2 Setujui/Tolak hanya untuk bs.approve dan pengajuan menunggu", async () => {
    await mount(<BsPenghapusanView entityId="ent_ksc" perms={IZIN_LIHAT} />);
    await klik(q("bs-hapus-buka-h1"));
    expect(q("bs-hapus-detail")).not.toBeNull();
    expect(teks(q("bs-hapus-detail"))).toContain("KRG-00001");
    expect(q("bs-hapus-setujui")).toBeNull();
    expect(q("bs-hapus-tolak")).toBeNull();
    await kosongkan();
    await mount(<BsPenghapusanView entityId="ent_ksc" perms={IZIN_SETUJU} />);
    await klik(q("bs-hapus-buka-h2"));   // sudah disetujui → tanpa tombol putusan
    expect(q("bs-hapus-setujui")).toBeNull();
    await kosongkan();
    await mount(<BsPenghapusanView entityId="ent_ksc" perms={IZIN_SETUJU} />);
    await klik(q("bs-hapus-buka-h1"));
    expect(q("bs-hapus-setujui")).not.toBeNull();
    expect(q("bs-hapus-tolak")).not.toBeNull();
  });

  test("P3 Setujui mengirim setuju true setelah konfirmasi; Tolak meminta alasan dan mengirimnya", async () => {
    mockPost.mockResolvedValue({ data: { ...HAPUS_RINCI, status: "disetujui" } });
    await mount(<BsPenghapusanView entityId="ent_ksc" perms={IZIN_SETUJU} />);
    await klik(q("bs-hapus-buka-h1"));
    await klik(q("bs-hapus-setujui"));
    const k = mockAskConfirm.mock.calls[0][0];
    expect(k.message).toContain("250.000");
    expect(k.message).toContain("PT KSC");
    const [url, body] = mockPost.mock.calls[0];
    expect(url).toBe("/api/bs/penghapusan/h1/putuskan");
    expect(body).toEqual({ setuju: true, alasan: "" });
    // PP-06 — barang yang disisihkan disebut dulu untuk siapa, lalu dikirim sebagai sudah dilihat
    mockGet.mockImplementationOnce(() => Promise.resolve({ data: { ...HAPUS_RINCI, items: HAPUS_RINCI.items.map((it, i) => ({ ...it, disisihkan_untuk: i ? "" : "Toko Sinar" })) } }));
    await klik(q("bs-hapus-buka-h1"));
    await klik(q("bs-hapus-setujui"));
    expect(mockAskConfirm.mock.calls[1][0].message).toContain("disisihkan untuk Toko Sinar");
    expect(mockPost.mock.calls[1][1]).toEqual({ setuju: true, alasan: "", sisihan_dilihat: [HAPUS_RINCI.items[0].roll_id] });
    // Tolak: alasan diminta dulu; dibatalkan = tidak ada kiriman
    mockPost.mockClear();
    mockAskReason.mockResolvedValueOnce(null);
    await klik(q("bs-hapus-buka-h1"));
    await klik(q("bs-hapus-tolak"));
    expect(mockAskReason).toHaveBeenCalledTimes(1);
    expect(mockAskReason.mock.calls[0][0].reasonLabel).toBeTruthy();
    expect(mockPost).not.toHaveBeenCalled();
    mockAskReason.mockResolvedValueOnce("Barang masih laku");
    await klik(q("bs-hapus-tolak"));
    expect(mockPost.mock.calls[0][0]).toBe("/api/bs/penghapusan/h1/putuskan");
    expect(mockPost.mock.calls[0][1]).toEqual({ setuju: false, alasan: "Barang masih laku" });
  });

  test("P4 409 PENGHAPUSAN_SUDAH_DIPUTUS tampil sebagai teksnya dan daftar dimuat ulang", async () => {
    const teksServer = "Pengajuan ini sudah diputus oleh Budi. Muat ulang daftar.";
    mockPost.mockRejectedValue({ response: { status: 409, data: { detail: { code: "PENGHAPUSAN_SUDAH_DIPUTUS", message: teksServer } } } });
    await mount(<BsPenghapusanView entityId="ent_ksc" perms={IZIN_SETUJU} />);
    await klik(q("bs-hapus-buka-h1"));
    const sebelum = mockGet.mock.calls.filter((c) => c[0] === "/api/bs/penghapusan").length;
    await klik(q("bs-hapus-setujui"));
    expect(teks(q("bs-hapus-detail"))).toContain(teksServer);
    expect(mockGet.mock.calls.filter((c) => c[0] === "/api/bs/penghapusan").length).toBeGreaterThan(sebelum);
  });
});

describe("BSK-T11 — BarangBsView: chip Penghapusan, tautan dokumen, antrean", () => {
  const USER = { id: "u1", name: "Sari", role: "manager", permissions: { bs: ["view", "create", "approve"], order: ["create"], wms: ["view", "scan"], costing: ["view"] } };

  test("D1 chip Penghapusan; tombol Jual/Ajukan hapus ada sesuai izin", async () => {
    await mount(<BarangBsView currentUser={USER} selectedEntity="ent_ksc" />);
    expect(teks(q("bs-bagian"))).toBe("Stok BSPenghapusan");
    await klik(q("bs-pilih-r2"));
    expect(q("bs-jual")).not.toBeNull();
    expect(q("bs-ajukan-hapus")).not.toBeNull();
    await kosongkan();
    await mount(<BarangBsView currentUser={{ ...USER, permissions: { bs: ["view"], wms: ["view", "scan"] } }} selectedEntity="ent_ksc" />);
    await klik(q("bs-pilih-r2"));
    expect(q("bs-jual")).toBeNull();
    expect(q("bs-ajukan-hapus")).toBeNull();
    await klik(q("bs-bagian-penghapusan"));
    expect(q("bs-hapus-list")).not.toBeNull();
  });

  test("D2 tautan dokumen penghapusan membuka chip Penghapusan dan rincian dokumennya", async () => {
    const fd = { focus_type: "bs_penghapusan", focus_id: "h1", number: "HBS-0001", tab: "penghapusan", nonce: "n1" };
    await mount(<BarangBsView currentUser={USER} selectedEntity="ent_ksc" focusDoc={fd} onClearFocus={() => {}} />);
    expect(q("bs-hapus-list")).not.toBeNull();
    expect(mockGet.mock.calls.some((c) => c[0] === "/api/bs/penghapusan/h1")).toBe(true);
    expect(teks(q("bs-hapus-detail"))).toContain("HBS-0001");
  });

  test("D3 dokumen penghapusan yang tidak ada = pesan jelas, bukan layar kosong", async () => {
    const fd = { focus_type: "bs_penghapusan", focus_id: "hx", number: "HBS-9999", tab: "penghapusan", nonce: "n2" };
    await mount(<BarangBsView currentUser={USER} selectedEntity="ent_ksc" focusDoc={fd} onClearFocus={() => {}} />);
    expect(teks(q("bs-hapus-fokus-galat"))).toContain("tidak ditemukan");
  });

  test("D4 preset antrean {bagian: penghapusan, status: menunggu} membuka chip dan saringan status", async () => {
    const preset = { view: "stock-bs", nonce: 1, bagian: "penghapusan", status: "menunggu" };
    await mount(<ViewPresetProvider preset={preset}><BarangBsView currentUser={USER} selectedEntity="ent_ksc" /></ViewPresetProvider>);
    expect(q("bs-hapus-list")).not.toBeNull();
    expect(mockGet.mock.calls.some((c) => c[0] === "/api/bs/penghapusan" && c[1]?.params?.status === "menunggu")).toBe(true);
    expect(q("bs-hapus-status").value).toBe("menunggu");
  });
});

describe("BSK-T11 — penerimaan: aksi BS dari PO; tanda pelanggan", () => {
  test("G1 allowedActions bs_po = klaim supplier + terima sebagai BS; label dan jenis", () => {
    expect(allowedActions("bs_po", "supplier")).toEqual(["claim_supplier", "accept_bs"]);
    expect(ACTION_LABEL.accept_bs).toBe("Terima sebagai BS (butuh persetujuan)");
    expect(KIND_LABEL.bs_po).toBe("Roll BS dari pemasok");
    expect(RES_LABEL.accept_bs).toBe("Diterima sebagai BS");
    // aksi lama tidak berubah
    expect(allowedActions("short_vs_dn", "supplier")).toEqual(["accept_note", "claim_supplier"]);
  });

  test("G2 teks centang pelanggan menerima BS", async () => {
    await mount(<CustomerGradeRulesCard selectedEntity="ent_ksc" />);
    await ketik(q("grade-rule-customer"), "c1");
    await flush();
    expect(teks(q("grade-rule-accept-bs").parentElement)).toBe("Pelanggan menerima BS dan boleh membeli lewat Pesanan BS");
  });
});
