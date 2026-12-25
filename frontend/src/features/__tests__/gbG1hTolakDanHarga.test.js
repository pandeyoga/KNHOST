// G1-H (tinjauan 7) — PO yang ditolak menyebut langkah berikutnya, barang tanpa harga pokok punya jalan mengisinya, dan order
// makloon di atas batas menunggu persetujuan sebelum bisa dikirim bahan atau diterima hasilnya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockApi = { get: jest.fn(), post: jest.fn() };
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockApi.get(...a), post: (...a) => mockApi.post(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askConfirm: async () => true, askReason: async () => "Terlalu mahal" }));
jest.mock("../documents/DocumentActionsBar", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/ProductSelect", () => ({ __esModule: true, default: () => null }));
jest.mock("../purchasing/makloon/MakloonStepEditor", () => ({ __esModule: true, default: () => null, effectiveFlow: () => "moves" }));
jest.mock("../purchasing/makloon/MkoDaftarKirimSlot", () => ({ __esModule: true, default: () => <span data-testid="daftar-kirim" /> }));

import { setAccessContext } from "../../config/roles";
import POPenolakan, { akibatTolak } from "../admin/po/POPenolakan";
import { alasanSetuju, lebihKontrak } from "../admin/po/poUtils";
import MyApprovalDecisionModal from "../approvals/MyApprovalDecisionModal";
import HargaPokok, { IsiHppPerkiraan } from "../catalog/HargaPokok";
import MakloonOrderDetailPanel from "../purchasing/MakloonOrderDetailPanel";
import MakloonWizard from "../purchasing/makloon/MakloonWizard";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let roots = [];
const tunggu = async () => { for (let i = 0; i < 12; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await tunggu();
}
const klik = async (id) => { await act(async () => { q(id).click(); }); await tunggu(); };
const ketik = async (id, isi) => {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, isi);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
const BOLEH = { product: ["update"], nominal: ["harga_pokok"] };
const masuk = (perms, role = "manager") => setAccessContext({ role, permissions: perms });

beforeEach(() => { mockApi.get.mockReset(); mockApi.post.mockReset(); mockApi.get.mockResolvedValue({ data: [] }); masuk({}); });
afterEach(async () => { for (const r of roots) await act(async () => r.unmount()); roots = []; document.body.innerHTML = ""; });

describe("PO yang ditolak", () => {
  const datang = { items: [{ received_qty: 600 }] };

  test("perubahan ditolak: alasan dan penolaknya disebut, PO berjalan dengan isi yang disetujui", async () => {
    await mount(<POPenolakan po={{ status: "partial", perubahan_ditolak: { by: "Dewi", at: "2026-12-20T03:00:00Z", reason: "Jangan ditutup" } }} />);
    expect(q("po-perubahan-ditolak").textContent).toMatch(/oleh Dewi.*Alasan: Jangan ditutup\..*isi yang terakhir disetujui/);
  });

  test("ditolak padahal barang sudah datang: langkah berikutnya menurut izinnya", async () => {
    const buka = jest.fn();
    await mount(<POPenolakan po={{ ...datang, status: "closed_short", approval_status: "rejected", rejection_reason: "Pemasok salah" }} onOpenDocument={buka}
      perms={{ vendor_bill: ["create"] }} />);
    expect(q("po-ditolak-ditutup").textContent).toMatch(/ditagih atau diretur.*sisanya tidak diterima lagi/);
    expect(q("po-ditolak-retur")).toBeNull();
    await klik("po-ditolak-tagih");
    expect(buka.mock.calls[0][0].view).toBe("vendor-bills");
  });

  test("PO lama yang berhenti di Ditolak: yang berwenang diberi tahu tombolnya, yang lain siapa yang diminta", async () => {
    const po = { ...datang, status: "rejected", rejection_reason: "Jangan ditutup" };
    await mount(<><POPenolakan po={po} perms={{ purchase_order: ["update"] }} /></>);
    expect(q("po-ditolak-ada-barang").textContent).toContain("Tekan \"Lanjutkan PO ini\"");
    await act(async () => roots.pop().unmount());
    await mount(<POPenolakan po={po} perms={{}} />);
    expect(q("po-ditolak-ada-barang").textContent).toContain("Minta bagian Pembelian");
  });

  test("akibatnya dibaca sebelum menolak, dan alasan persetujuan bukan kode", () => {
    expect(akibatTolak({ isi_berlaku: {}, ...datang }).teks).toBe("PO kembali ke isi yang terakhir disetujui.");
    expect(akibatTolak(datang).teks).toMatch(/ditagih atau diretur/);
    expect(akibatTolak({ items: [] }).teks).toBe("");
    const po = { approval_reason: "amount_threshold+blanket_overcall", call_off_note: "over-call: K-1 (minta 120, sisa 100)" };
    expect(alasanSetuju(po)).toBe("Nilainya di atas batas persetujuan, melewati sisa kontraknya");
    expect(lebihKontrak(po)).toBe("K-1 (minta 120, sisa 100)");
    expect(alasanSetuju({ approval_reason: "kode_lain" })).toBe("");
  });
});

describe("harga pokok kosong", () => {
  const info = { hpp: 0, hpp_perkiraan: 0, boleh_isi: true, satuan: "yard", keterangan: "Belum ada harga apa pun." };
  const bahan = { product_id: "p1", template_id: "t1", sku: "G-1", name: "Greige Polos", pengisi: "Keuangan atau Manajer" };

  test("kotak HPP hanya untuk yang boleh melihat harga pokok; yang nyata tidak bisa diketik", async () => {
    await mount(<HargaPokok productId="p1" onChange={() => {}} />);
    expect(mockApi.get).not.toHaveBeenCalled();
    masuk(BOLEH);
    mockApi.get.mockResolvedValue({ data: info });
    await mount(<HargaPokok productId="p1" onChange={() => {}} />);
    expect(q("hpp-nyata").textContent).toBe("Belum ada");
    expect(q("hpp-perkiraan")).not.toBeNull();
    expect(q("hpp-kotak").textContent).toContain("perkiraan");
  });

  test("harga pokok nyata sudah ada: perkiraan tidak bisa diisi", async () => {
    masuk(BOLEH);
    mockApi.get.mockResolvedValue({ data: { ...info, hpp: 12000, boleh_isi: false, keterangan: "Sudah punya harga pokok nyata." } });
    await mount(<HargaPokok productId="p1" onChange={() => {}} />);
    expect(q("hpp-nyata").textContent).toMatch(/12\.000/);
    expect(q("hpp-perkiraan")).toBeNull();
  });

  test("yang tidak berwenang membaca siapa yang bisa mengisi; yang berwenang dibawa ke formulirnya", async () => {
    await mount(<IsiHppPerkiraan bahan={bahan} />);
    expect(q("isi-hpp")).toBeNull();
    expect(q("isi-hpp-pengisi").textContent).toBe("Yang bisa mengisinya: Keuangan atau Manajer.");
    masuk(BOLEH);
    const dengar = jest.fn();
    window.addEventListener("kn-open-catalog", dengar);
    await mount(<IsiHppPerkiraan bahan={bahan} />);
    await klik("isi-hpp");
    window.removeEventListener("kn-open-catalog", dengar);
    expect(dengar.mock.calls[0][0].detail).toEqual({ templateId: "t1", productId: "p1", ubah: true });
  });

  test("Wizard makloon menyebut nama barang dan siapa yang mengisi, bukan kode atau JSON", async () => {
    const pesan = "Greige Polos (G-1) belum punya harga pokok, jadi nilai order belum bisa dihitung.";
    mockApi.get.mockImplementation((url) => Promise.resolve({ data: url.includes("/warehouses") ? [{ id: "wh1", name: "Gudang", code: "G1" }] : url.includes("/enums/") ? { values: [] } : [] }));
    mockApi.post.mockImplementation((url) => (url.endsWith("/makloon-orders") ? Promise.reject({ response: { status: 400, data: { detail: { code: "HPP_KOSONG", message: pesan, bahan: [bahan] } } } })
      : Promise.resolve({ data: {} })));
    await mount(<MakloonWizard selectedEntity="ent_ksc" onClose={() => {}} prefill={{ payload: { mode: "process_only", material_product_id: "p1", material_name: "Greige Polos",
      material_unit: "yard", material_qty: 100, from_warehouse_id: "wh1", steps: [{ stage_code: "celup", process_type: "celup", recipe_id: "r1", makloon_id: "m1", output_product_id: "j1", output_name: "Jadi", output_unit: "yard" }] } }} />);
    await klik("wizard-next"); await klik("wizard-next"); await klik("wizard-save");
    expect(document.body.textContent).toContain(pesan);
    expect(document.body.textContent).not.toMatch(/HPP_KOSONG|\{"/);
    expect(q("wizard-isi-hpp-pengisi").textContent).toContain("Keuangan atau Manajer");
  });
});

describe("order makloon menunggu persetujuan", () => {
  const order = (approval) => ({ id: "o1", mko_number: "MKO-1", status: "draft", entity_id: "ent_ksc", mode: "process_only", material_qty: 100, material_unit: "yard",
    approval_status: approval ? "pending" : "", approval, steps: [{ seq: 1, status: "pending", process_type: "celup", makloon_id: "m1", makloon_name: "Mitra A", material_flow: "moves" }], timeline: [] });
  const minta = { kind: "order_baru", seq: 0, amount: 72000000, from_amount: 0, note: "Order baru dari Wizard, tanpa permintaan pembelian", by: "Rina", can_approve: true, can_reject: true, waiting_for: "Manajer", message: "" };
  const buka = async (o, perms = { makloon_order: ["issue", "receive"] }) => {
    mockApi.get.mockImplementation((url) => Promise.resolve({ data: /makloon-orders\/o1$/.test(url) ? o : url.includes("shipments") ? { items: [] } : [] }));
    await mount(<MakloonOrderDetailPanel mkoId="o1" currentUser={{ role: "manager", permissions: perms }} onBack={() => {}} onChanged={() => {}} />);
  };

  test("menyebut nilai, sebab, dan yang ditunggu; bahan belum bisa dikirim", async () => {
    await buka(order(minta));
    expect(q("mko-persetujuan").textContent).toMatch(/Menunggu persetujuan Manajer\..*tanpa permintaan pembelian.*72\.000\.000/);
    expect(q("issue-step-1")).toBeNull();
    expect(q("daftar-kirim")).toBeNull();
    mockApi.post.mockResolvedValue({ data: { ...order(null), pesan: "" } });
    await klik("mko-setujui");
    expect(mockApi.post).toHaveBeenCalledWith("/api/makloon-orders/o1/approve", {});
    expect(q("mko-kabar").textContent).toBe("MKO-1 disetujui.");
  });

  test("yang tidak berwenang tidak melihat tombol putusan", async () => {
    await buka(order({ ...minta, can_approve: false, can_reject: false, message: "Anda yang mengajukan." }));
    expect(q("mko-setujui")).toBeNull();
    expect(q("mko-persetujuan").textContent).toContain("Anda yang mengajukan.");
  });

  test("tidak menunggu: bahan bisa dikirim", async () => {
    await buka(order(null));
    expect(q("issue-step-1")).not.toBeNull();
  });

  test("salah ketik jumlah bahan bisa diulang di langkahnya", async () => {
    await buka(order({ ...minta, kind: "jumlah_bahan", seq: 1 }));
    expect(q("issue-step-1")).not.toBeNull();
  });

  test("Persetujuan Saya memutus order di pintunya sendiri, bukan di pintu PR", async () => {
    const kabar = jest.fn();
    mockApi.post.mockResolvedValue({ data: { id: "o1", mko_number: "MKO-1", approval_status: "rejected", pesan: "MKO-1 ditolak dan dibatalkan." } });
    await mount(<MyApprovalDecisionModal onDone={kabar} onClose={() => {}} modal={{ action: "reject", item: { id: "o1", stage: "purchase_request", doc_type: "makloon_order",
      doc_label: "Order Makloon", number: "MKO-1", title: "Jadi", amount: 72000000, requester: "Rina" } }} />);
    expect(document.body.textContent).toContain("Tolak Order Makloon · MKO-1");
    await ketik("my-approvals-reason", "Terlalu mahal");
    await klik("my-approvals-modal-submit");
    expect(mockApi.post).toHaveBeenCalledWith("/api/makloon-orders/o1/reject", { notes: "Terlalu mahal" });
    expect(kabar).toHaveBeenCalledWith("MKO-1 ditolak dan dibatalkan.");
  });
});
