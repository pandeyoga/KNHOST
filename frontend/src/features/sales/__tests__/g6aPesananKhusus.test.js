// G6-A — pesanan khusus: satu form (warna bebas, foto per barang, draf otomatis), layar lacak, dan isian perkiraan divisi.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PerkiraanSelesai from "../../../components/PerkiraanSelesai";
import { bacaDraf } from "../../../hooks/useDrafOtomatis";
import CreateSpecialOrderForm, { susunPesanan } from "../CreateSpecialOrderForm";
import DaftarPesananKhusus from "../DaftarPesananKhusus";
import { PerkiraanTeks, RingkasLacak, TahapBarang } from "../LacakPesanan";
import { blankItem, itemProblems } from "../SpecialOrderItemsEditor";
import SpecialOrderChainPanel from "../SpecialOrderChainPanel";
import SpecialOrderFulfillmentPanel from "../SpecialOrderFulfillmentPanel";
import { SpecialOrderInfoPanels } from "../SpecialOrderInfoPanels";
import SpecialOrderItemsPanel, { fotoLain } from "../SpecialOrderItemsPanel";
import { pisahWarna, susunWarna } from "../WarnaDiminta";

const mockGet = jest.fn(), mockPost = jest.fn(), mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../rnd/rndApi", () => ({ listColors: () => Promise.resolve([]) }));
const mockBoleh = jest.fn(() => true);
jest.mock("../../../config/roles", () => ({ ...jest.requireActual("../../../config/roles"), canCurrent: (...a) => mockBoleh(...a) }));
jest.mock("../../crm/picker/TokoPicker", () => ({ __esModule: true, default: ({ value, onPick, testId }) => (
  <button type="button" data-testid={testId} onClick={() => onPick({ id: "c1", name: "Toko Uji", addresses: [] })}>{value?.name || "pilih"}</button>) }));
jest.mock("../../crm/alamat/PilihAlamatKirim", () => ({ __esModule: true, default: () => null }));
jest.mock("../../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (v) => v, default: ({ value, onChange, "data-testid": t }) => (
  <input data-testid={t} value={value || ""} onChange={(e) => onChange(e.target.value)} />) }));
jest.mock("../../../components/KNSelect", () => ({ __esModule: true, default: ({ value, options, onValueChange, "data-testid": t }) => (
  <select data-testid={t} value={value || ""} onChange={(e) => onValueChange(e.target.value)}>{(options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (id) => q(id)?.textContent.replace(/\s+/g, " ").trim();
let root;
const tenang = () => act(async () => { await new Promise((r) => setTimeout(r, 5)); });
async function pasang(el) {
  if (root) act(() => root.unmount());
  const host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await tenang();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tenang(); };
const isi = (id, v) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const pilih = (id, v) => act(async () => { const el = q(id); el.value = v; el.dispatchEvent(new Event("change", { bubbles: true })); });
const pilihFoto = (id, file) => act(async () => {
  const el = q(id);
  Object.defineProperty(el, "files", { value: [file], configurable: true });
  el.dispatchEvent(new Event("change", { bubbles: true }));
});

beforeEach(() => {
  localStorage.clear(); mockBoleh.mockImplementation(() => true);
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.includes("uom-conversions") ? { units: [{ code: "meter", label: "Meter", dimension: "length" }], units_master: [] } : [] }));
  mockPost.mockReset(); mockPatch.mockReset();
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

async function isiLengkap() {
  await klik("od-customer");
  await isi("od-item-desc-1", "Kawung navy");
  await klik("od-item-type-1-printing");
  await isi("od-item-qty-1", "120");
  await isi("od-delivery", "2099-01-31");
}

test("warna: kode Pantone dikenali dari satu kotak yang sama dengan nama, warna bebas tetap terkirim", () => {
  expect(pisahWarna("Navy 19-4052 tcx")).toEqual({ name: "Navy", pantone_code: "19-4052 TCX" });
  expect(pisahWarna("Biru tua")).toEqual({ name: "Biru tua", pantone_code: "" });
  expect(susunWarna([{ color_id: "", teks: "Bata", hex: "#AA4433" }, { color_id: "p1", teks: "KN-01", hex: "#000000" }, { color_id: "", teks: " ", hex: "" }]))
    .toEqual([{ name: "Bata", pantone_code: "", hex: "#AA4433" }, { color_id: "p1" }]);
});

test("labdip wajib punya acuan warna: nama saja belum cukup; warna, Pantone, atau foto cukup", () => {
  const b = (w) => ({ ...blankItem(), description: "Rayon", request_types: ["labdip"], quantity: "10", warna: [{ color_id: "", teks: "", hex: "", ...w }] });
  expect(itemProblems(b({ teks: "Merah bata" }), 0).join()).toMatch(/warna barang 1/);
  expect(itemProblems(b({ teks: "18-1444 TCX" }), 0)).toEqual([]);
  expect(itemProblems(b({ hex: "#AA4433" }), 0)).toEqual([]);
  expect(itemProblems(b({ teks: "Merah bata" }), 0, 1)).toEqual([]);
});

test("form: isian mengikuti jenis yang diminta, judul dan sumbernya disusun sendiri, foto menempel ke barangnya", async () => {
  mockPost.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/special-orders") ? { id: "o1", number: "SORD-1", items: [{ id: "soi1" }] } : {} }));
  const jadi = jest.fn();
  await pasang(<CreateSpecialOrderForm onCreated={jadi} onCancel={() => {}} />);
  expect(q("od-item-artwork-1")).toBeNull();              // motif hanya untuk printing
  await klik("od-item-type-1-handfeel");
  expect(q("od-item-color-1")).toBeNull();                // pegangan kain saja: tanpa warna
  await klik("od-item-type-1-handfeel");
  await isiLengkap();
  expect(q("od-item-artwork-1")).not.toBeNull();
  await pilihFoto("od-item-photo-1", new File(["x"], "kawung.jpg", { type: "image/jpeg" }));
  await klik("special-order-save");
  const [url, badan, opsi] = mockPost.mock.calls[0];
  expect(url).toBe("/api/special-orders");
  expect(badan).toMatchObject({ customer_id: "c1", title: "Kawung navy", detail_level: "reference", submit_for_approval: true, expected_delivery: "2099-01-31",
    items: [{ source_type: "customer_reference", request_types: ["printing"], quantity: 120, unit: "meter", color_targets: [] }] });
  expect(opsi.headers["Idempotency-Key"]).toBeTruthy();   // klik dua kali tidak membuat dua pesanan
  const [urlFoto, fd] = mockPost.mock.calls[1];
  expect(urlFoto).toBe("/api/special-orders/o1/references");
  expect(fd.get("item_id")).toBe("soi1");
  expect(jadi).toHaveBeenCalledWith(expect.objectContaining({ id: "o1" }), "");
});

test("form: foto yang gagal diunggah disebutkan, pesanannya tetap jadi", async () => {
  mockPost.mockImplementation((u) => (u.endsWith("/special-orders") ? Promise.resolve({ data: { id: "o1", items: [{ id: "soi1" }] } }) : Promise.reject(new Error("putus"))));
  const jadi = jest.fn();
  await pasang(<CreateSpecialOrderForm onCreated={jadi} onCancel={() => {}} />);
  await isiLengkap();
  await pilihFoto("od-item-photo-1", new File(["x"], "kawung.jpg", { type: "image/jpeg" }));
  await klik("special-order-save-draft");
  expect(mockPost.mock.calls[0][1].submit_for_approval).toBe(false);
  expect(jadi.mock.calls[0][1]).toContain("1 foto belum terunggah (kawung.jpg)");
});

test("draf: isian yang belum dikirim dilanjutkan saat form dibuka lagi, dan hilang sesudah tersimpan atau mulai baru", async () => {
  const kunci = () => Object.keys(localStorage).find((k) => k.startsWith("kn_draf_pesanan-khusus"));
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  expect(q("od-draft-notice")).toBeNull();
  act(() => root.unmount()); root = null;
  expect(kunci()).toBeUndefined();                        // form kosong tidak meninggalkan draf
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  await isiLengkap();
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  expect(teks("od-draft-notice")).toContain("Melanjutkan isian");
  expect(q("od-item-desc-1").value).toBe("Kawung navy");
  expect(teks("od-customer")).toBe("Toko Uji");
  mockPost.mockResolvedValue({ data: { id: "o1", items: [] } });
  await klik("special-order-save");
  act(() => root.unmount()); root = null;
  expect(kunci()).toBeUndefined();
  localStorage.setItem("kn_draf_x", JSON.stringify({ at: "2020-01-01T00:00:00Z", isi: { a: 1 } }));
  expect(bacaDraf("kn_draf_x")).toBeNull();               // draf lama dibuang
});

test("form: arahan untuk pembuat terlihat, catatan internal dibuka lewat tombolnya, keduanya terkirim terpisah", async () => {
  mockPost.mockResolvedValue({ data: { id: "o1", items: [] } });
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  await isiLengkap();
  expect(q("od-notes")).toBeNull();
  await isi("od-arahan", "sedikit lebih tua dari contohnya");
  await klik("od-notes-open");
  await isi("od-notes", "pelanggan minta diskon");
  await klik("special-order-save");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ arahan: "sedikit lebih tua dari contohnya", notes: "pelanggan minta diskon" });
});

test("draf lama: isi kotak Catatan yang dulu tetap menjadi catatan internal", async () => {
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  await isiLengkap();
  await klik("od-notes-open");
  await isi("od-notes", "rahasia");
  act(() => root.unmount()); root = null;
  const kunci = Object.keys(localStorage).find((k) => k.startsWith("kn_draf_pesanan-khusus"));
  const draf = JSON.parse(localStorage.getItem(kunci));
  delete draf.isi.arahan;                                   // bentuk draf sebelum ada kotak arahan
  localStorage.setItem(kunci, JSON.stringify(draf));
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  expect(q("od-notes").value).toBe("rahasia");
  expect(q("od-arahan").value).toBe("");
});

test("kain dasar: jenis, gramasi, dan lebarnya tampil dari induknya; yang kosong bisa diisi", async () => {
  const TPL = [{ id: "t1", name: "Rayon Spandek", fabric_type: "knit", gramasi: 230, lebar: 1.75 }, { id: "t2", name: "Belum lengkap", fabric_type: "", gramasi: 180, lebar: null }];
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.includes("product-templates") ? TPL : u.includes("uom-conversions") ? { units: [], units_master: [] } : [] }));
  mockPost.mockResolvedValue({ data: { id: "o1", items: [] } });
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  await isiLengkap();
  await pilih("od-item-template-1", "t1");
  expect(teks("od-item-template-info-1")).toBe("Knit (rajut) · 230 gsm · lebar 175 cm");
  expect(q("od-item-fabric-1") || q("od-item-gramasi-1") || q("od-item-lebar-1")).toBeNull();
  await pilih("od-item-template-1", "t2");
  expect(teks("od-item-template-info-1")).toBe("180 gsm");
  expect(q("od-item-gramasi-1")).toBeNull();
  await pilih("od-item-fabric-1", "knit");
  await isi("od-item-lebar-1", "160");
  await klik("special-order-save");
  expect(mockPost.mock.calls[0][1].items[0]).toMatchObject({ source_template_id: "t2", fabric_type: "knit", gramasi: null, lebar: 160 });
});

test("Pantone tanpa akhiran: akhirannya ditawarkan, tinggal ditekan", async () => {
  await pasang(<CreateSpecialOrderForm onCreated={() => {}} onCancel={() => {}} />);
  await isi("od-item-desc-1", "Rayon"); await klik("od-item-type-1-labdip"); await isi("od-item-qty-1", "10");
  await isi("od-item-color-1-teks", "Navy 19-4052");
  expect([...q("od-item-color-1-akhiran").querySelectorAll("button")].map((b) => b.textContent)).toEqual(["TCX", "TPG", "TPX", "TN"]);
  expect(teks("od-problems")).toContain("akhiran kode Pantone barang 1");
  await klik("od-item-color-1-akhiran-TPG");
  expect(q("od-item-color-1-teks").value).toBe("Navy 19-4052 TPG");
  expect(q("od-item-color-1-akhiran")).toBeNull();
  await isi("od-item-color-1-teks", "186");
  await klik("od-item-color-1-akhiran-C");
  expect(pisahWarna(q("od-item-color-1-teks").value)).toEqual({ name: "", pantone_code: "186 C" });
  await isi("od-item-color-1-teks", "Merah 2 tua");        // angka biasa bukan kode Pantone
  expect(q("od-item-color-1-akhiran")).toBeNull();
});

test("rincian: arahan dan catatan internal berjudul sendiri-sendiri", async () => {
  await pasang(<SpecialOrderInfoPanels order={{ id: "o1", status: "confirmed", items: [{ id: "i1" }], arahan: "lebih tua", notes: "diskon", reference_notes: "" }} />);
  expect(teks("od-arahan-text")).toBe("lebih tua");
  expect(teks("od-notes-text")).toBe("diskon");
  expect(document.body.textContent).toContain("Catatan internal");
});

test("pembelian: PO yang dikurangi tampil Sebagian dibeli dan sisanya bisa dibeli dari sini", async () => {
  const butir = { key: "i1", line_no: 1, description: "Kawung", quantity: 100, unit: "yard", quantity_base: 100, base_unit: "yard", status: "partial", sisa_beli: 40, route: "purchase",
    effective_route: "purchase", source_mode: "supplier", blockers: [], history_docs: [], active_docs: [{ id: "po1", type: "po" }], docs: [{ id: "po1", type: "po", number: "PO-1", quantity: 60, unit: "yard", status: "pending" }] };
  mockGet.mockResolvedValue({ data: { items: [butir], can: { realize: true, release: true } } });
  mockPost.mockResolvedValue({ data: { fulfillment: { items: [{ ...butir, status: "realized", sisa_beli: 0 }], can: { realize: true } } } });
  await pasang(<SpecialOrderFulfillmentPanel order={{ id: "o1", status: "in_production", pricing: { locked: true } }} />);
  expect(teks("od-ful-status-i1")).toBe("Sebagian dibeli");
  expect(teks("od-ful-realize-i1")).toBe("Beli sisa 40 yard");
  await klik("od-ful-realize-i1");
  expect(mockPost).toHaveBeenCalledWith("/api/special-orders/o1/fulfillment/i1/realize", {});
  expect(q("od-ful-realize-i1")).toBeNull();
});

test("daftar: pesanan berjalan yang belum pernah dihitung ditandai, bukan tampak tidak terlambat", async () => {
  await pasang(<PerkiraanTeks order={{ id: "o9", status: "in_production" }} />);
  expect(document.body.textContent).toBe("Belum dihitung");
  await pasang(<PerkiraanTeks order={{ id: "o9", status: "draft" }} />);
  expect(document.body.textContent).toBe("—");
});

test("susunPesanan: kain dasar dan motif ACC sekaligus, isian yang tidak tampil tidak ikut", () => {
  const f = { pelanggan: { id: "c1" }, dibutuhkan: "2099-01-31", alamat: "", arahan: " lebih tua ", catatan: " cepat ", items: [
    { ...blankItem(), description: "A", request_types: ["printing"], source_template_id: "t1", source_design_id: "d1", fabric_type: "woven", gramasi: "120", lebar: "90", quantity: "10,5", unit: "yard" },
    { ...blankItem(), description: "B", request_types: ["handfeel"], source_design_id: "d1", gramasi: "180", quantity: "5", warna: [{ color_id: "", teks: "Merah", hex: "" }] }] };
  const p = susunPesanan(f, false, [{ id: "t1", fabric_type: "knit", gramasi: 230, lebar: null }]);
  expect(p.title).toBe("A dan 1 barang lain");
  expect(p.items[0]).toMatchObject({ source_type: "approved_artwork", source_template_id: "t1", source_design_id: "d1", fabric_type: "", gramasi: null, lebar: 90, quantity: 10.5 });
  expect(p.items[1]).toMatchObject({ source_type: "customer_reference", source_design_id: "", color_targets: [], gramasi: 180 });
});

const TAHAP = [
  { tahap: "desain", nama: "Desain", pemegang: "Tim Desain", keadaan: "selesai", perkiraan: "2026-12-20", target: "2026-12-22", dokumen: { jenis: "design_request", id: "d1", nomor: "DSR-1" } },
  { tahap: "sample", nama: "Sample", pemegang: "Bagian R&D", keadaan: "berjalan", perkiraan: "2027-01-04", target: "2027-01-01", terlambat: true, sebab: "Pemasok mundur", dokumen: { jenis: "sample", id: "s1", nomor: "SMP-1" } },
  { tahap: "bahan", nama: "Bahan", pemegang: "Pembelian", keadaan: "menunggu", perkiraan: "2027-01-25", target: "2027-01-22", dokumen: {} }];
const LACAK = { tanggal: "2027-02-01", dibutuhkan: "2027-01-28", lewat_hari: 4, tahap: "sample", nama_tahap: "Sample", pemegang: "Bagian R&D", terlambat: true, barang: [{ id: "i1", tahap: TAHAP }] };

test("layar lacak: perkiraan, tahap dan pemegangnya, tanda merah beserta sebabnya", async () => {
  await pasang(<><RingkasLacak lacak={LACAK} status="confirmed" /><TahapBarang tahap={TAHAP} /></>);
  expect(q("od-lacak-tanggal").className).toContain("text-kn-danger-text");
  expect(teks("od-lacak-lewat")).toBe("Perkiraan lewat 4 hari");
  expect(teks("od-lacak-sekarang")).toBe("Sample");
  expect(q("od-tahap-desain").dataset.keadaan).toBe("selesai");
  expect(teks("od-tahap-sample")).toMatch(/Bagian R&D · SMP-1.*Pemasok mundur.*Terlambat 3 hari/);
  expect(q("od-tahap-bahan").dataset.terlambat).toBeUndefined();
});

test("rincian: foto dan tahap menempel di barangnya; foto tanpa barang tampil terpisah, tidak dobel", async () => {
  const od = { id: "od1", status: "confirmed", items: [{ id: "i1", line_no: 1, description: "Kawung", quantity: 120, unit: "meter", request_types: ["printing"], fabric_type: "woven", gramasi: 135 }],
    references: [{ id: "f1", filename: "a.jpg", content_type: "image/jpeg", item_id: "i1" }, { id: "f2", filename: "b.jpg", content_type: "image/jpeg" }] };
  await pasang(<SpecialOrderItemsPanel order={od} lacak={LACAK} />);
  expect(teks("special-order-item-1")).toContain("120 meter · motif");
  expect(teks("special-order-item-1")).toContain("Woven, 135 gsm");
  expect(q("special-order-item-1-tahap-sample")).not.toBeNull();
  expect(q("special-order-item-1-foto-gallery")).not.toBeNull();
  expect(fotoLain(od).map((f) => f.id)).toEqual(["f2"]);
});

test("rincian: dokumen tiap tahap terlipat begitu data lacak datang, dan bisa dibuka", async () => {
  const od = { id: "od1", status: "confirmed", design_request_id: "d1", chain: { phase: "design", phases: [["design", "Desain berjalan"], ["sample", "Sampling berjalan"]] } };
  await pasang(<SpecialOrderChainPanel order={od} />);
  expect(teks("od-chain")).toContain("Sampling berjalan");
  await act(async () => { root.render(<SpecialOrderChainPanel order={od} ringkas />); });   // data lacak datang belakangan
  expect(teks("od-chain")).not.toContain("Sampling berjalan");
  await klik("od-chain-toggle");
  expect(teks("od-chain")).toContain("Sampling berjalan");
});

test("daftar: perkiraan merah bila terlambat, kartu Terlambat menyaring lewat server", async () => {
  mockGet.mockResolvedValue({ data: { items: [{ id: "o1", number: "SORD-1", customer_name: "Toko", status: "confirmed", items: [{ description: "Kawung", quantity: 120, unit: "meter" }],
    perkiraan: { tanggal: "2027-02-01", terlambat: true } }], by_status: { confirmed: { count: 1 } }, terlambat: 1 } });
  const onTahap = jest.fn();
  await pasang(<DaftarPesananKhusus tahap="" onTahap={onTahap} onBuka={() => {}} />);
  expect(q("od-perkiraan-o1").className).toContain("text-kn-danger-text");
  expect(q("create-special-order-btn")).toBeNull();       // tanpa izin membuat
  await klik("special-order-stats-terlambat");
  expect(onTahap).toHaveBeenCalledWith("terlambat");
  await pasang(<DaftarPesananKhusus hp tahap="terlambat" onTahap={onTahap} onBuka={() => {}} />);
  expect(mockGet).toHaveBeenLastCalledWith("/api/special-orders", { params: { terlambat: true, page: 1, page_size: 20 } });
  expect(q("m-special-o1")).not.toBeNull();
});

test("perkiraan divisi: hanya untuk pesanan khusus dan yang berizin; mundur wajib memilih sebab umum, catatannya internal", async () => {
  const dok = { id: "s1", number: "SMP-1", status: "sent", special_order_id: "od1", target_date: "2099-01-01" };
  await pasang(<PerkiraanSelesai jenis="sample" dok={{ ...dok, special_order_id: "" }} />);
  expect(q("perkiraan-selesai")).toBeNull();
  mockBoleh.mockImplementation(() => false);
  await pasang(<PerkiraanSelesai jenis="sample" dok={dok} />);
  expect(q("perkiraan-selesai-ubah")).toBeNull();
  mockBoleh.mockImplementation((m, a) => m === "rnd" && a === "submit");
  mockPatch.mockResolvedValue({ data: { id: "s1", perkiraan_selesai: "2099-01-05", perkiraan_sebab: "pemasok_mundur" } });
  await pasang(<PerkiraanSelesai jenis="sample" dok={dok} />);
  await klik("perkiraan-selesai-ubah");
  await isi("perkiraan-selesai-isian", "2099-01-05");
  expect(q("perkiraan-selesai-form-submit").disabled).toBe(true);
  await isi("perkiraan-selesai-alasan", "minta naik harga");
  expect(q("perkiraan-selesai-form-submit").disabled).toBe(true);   // catatan saja belum cukup: sales membaca pilihannya
  await pilih("perkiraan-selesai-sebab", "pemasok_mundur");
  await klik("perkiraan-selesai-form-submit");
  expect(mockPatch).toHaveBeenCalledWith("/api/perkiraan-selesai/sample/s1", { tanggal: "2099-01-05", sebab: "pemasok_mundur", alasan: "minta naik harga" });
  expect(teks("perkiraan-selesai-tanggal")).toContain("2099");
});
