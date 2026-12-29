// RQC-T13 — layar web: tab Kiriman ke Rancamalang, nasib barang (isian SPK + panel detail), tab Klaim pemasok.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { HUB_TABS, hubTabsForRole } from "../../config/navigationConfig";
import ReturnManifestsTab from "../sales/returns/ReturnManifestsTab";
import ReturnManifestModal from "../sales/returns/ReturnManifestModal";
import Qc2FatePanel from "../sales/returns/Qc2FatePanel";
import Qc2FateFields, { qc2Problem, useQc2Spk } from "../inspections/Qc2FateFields";
import ReturnClaimsTab from "../sales/returns/ReturnClaimsTab";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPut = jest.fn();
const mockDelete = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: (...a) => mockPut(...a), delete: (...a) => mockDelete(...a),
    patch: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
  API: "/api", setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} onChange={(e) => props.onValueChange(e.target.value)}>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
const mockAskConfirm = jest.fn();
const mockAskReason = jest.fn();
jest.mock("../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: (...a) => mockAskConfirm(...a), askReason: (...a) => mockAskReason(...a),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 5; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
const isi = async (el, v) => act(async () => {
  const proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype
    : el.tagName === "SELECT" ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
const klik = async (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const tunggu = async () => { for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  [mockGet, mockPost, mockPut, mockDelete, mockAskConfirm, mockAskReason].forEach((m) => m.mockReset());
});

const GUDANG = { permissions: { wms: ["scan"] } };
const SALES = { permissions: { sales_return: ["view", "update"] } };
const FIN = { permissions: { sales_return: ["view", "update", "post", "post_logistics"], purchase_return: ["create"] } };
const galat = (status, code, message) => Object.assign(new Error("x"), { response: { status, data: { detail: { code, message } } } });

test("tab hub Retur: Kiriman & Klaim jadi tab hub (bukan PageTabs), menurut peran, hub <= 6 tab", () => {
  const views = (role) => hubTabsForRole("returns-hub", role).map((t) => t.view);
  expect(views("warehouse")).toEqual(expect.arrayContaining(["returns", "return-manifests"]));
  expect(views("warehouse")).not.toContain("return-claims");
  expect(views("finance")).toContain("return-claims");
  expect(views("sales")).toEqual(expect.arrayContaining(["return-manifests", "return-claims"]));
  expect(views("qc")).not.toContain("return-manifests");
  const tampak = HUB_TABS["returns-hub"].filter((t) => !t.hidden);
  // U06 (28 Des) — + Klaim Selisih Makloon, yang melebur ke tab Klaim Pemasok & Mitra bagi peran yang boleh membuka keduanya.
  expect(tampak.map((t) => t.view)).toEqual(["returns", "return-manifests", "return-claims", "makloon-claims", "interco-returns", "purchase-returns"]);
  expect(views("admin")).toEqual(["returns", "return-manifests", "return-claims", "interco-returns", "purchase-returns"]);
  expect(views("warehouse")).toContain("makloon-claims");
  expect(tampak.length).toBeLessThanOrEqual(6);
});

function Probe({ doc, line }) { return <span data-testid="probe">{String(useQc2Spk(doc, true, line))}</span>; }
const SPK = { kind: "return_customer", ref_doc_type: "sales_return", ref_doc_id: "sr1" };

test("deteksi SPK qc2: hanya 409 BUKAN_ALUR_QC2 = retur lama; 403/5xx tetap menampilkan isian; 200 = qc2", async () => {
  mockGet.mockRejectedValueOnce(galat(409, "BUKAN_ALUR_QC2", "Retur SRET-1 bukan alur pemeriksaan dua tahap."));
  await mount(<Probe doc={SPK} />);
  expect(teks(q("probe"))).toBe("false");
  mockGet.mockRejectedValueOnce(galat(403, "", "Izin ditolak"));
  document.body.innerHTML = "";
  await mount(<Probe doc={SPK} />);
  expect(teks(q("probe"))).toBe("true");
  mockGet.mockRejectedValueOnce(galat(503, "", "Server sibuk"));
  document.body.innerHTML = "";
  await mount(<Probe doc={SPK} />);
  expect(teks(q("probe"))).toBe("true");
  mockGet.mockResolvedValueOnce({ data: { items: [] } });
  document.body.innerHTML = "";
  await mount(<Probe doc={SPK} />);
  expect(teks(q("probe"))).toBe("true");
  document.body.innerHTML = "";
  await mount(<Probe doc={{ kind: "inbound" }} />);                 // bukan SPK retur pelanggan
  expect(teks(q("probe"))).toBe("false");
});

const KIRIMAN = { id: "k1", number: "KRT-00001", entity_id: "e1", status: "dispatched", mode: "third_party", mode_label: "Ekspedisi pihak ketiga",
  carrier: "JNE", tracking_no: "RESI1", origin: { kind: "toko", customer_name: "" }, destination_warehouse_id: "w9", destination_warehouse_name: "Gedung Retur Rancamalang",
  rolls: [{ roll_id: "R1", roll_no: "RL-1", return_id: "sr1", return_number: "SRET-1", customer_name: "Toko Sari", arrived_at: "" }], cost: {}, dispatched_at: "2026-12-17T01:00:00" };
const DRAF = { ...KIRIMAN, status: "draft", rolls: [] };

function ruteKiriman(doc) {
  mockGet.mockImplementation((u) => {
    if (u === "/api/sales-returns-manifests") return Promise.resolve({ data: { items: [doc], total: 1, page: 1, page_size: 20, has_more: false } });
    if (u === "/api/sales-returns-manifests/k1") return Promise.resolve({ data: doc });
    if (u === "/api/entities") return Promise.resolve({ data: [{ id: "e1", legal_name: "PT Kain Suka Cita" }] });
    if (u === "/api/sales-returns/sr1/logistics") return Promise.resolve({ data: { pay_accounts: [{ code: "1-1120", name: "Bank BCA" }] } });
    return Promise.resolve({ data: [] });
  });
}

test("daftar kiriman: baris KRT- tampil; kolom Biaya hanya bagi post_logistics", async () => {
  ruteKiriman(KIRIMAN);
  await mount(<ReturnManifestsTab currentUser={SALES} />);
  expect(teks(q("krt-row-k1"))).toContain("KRT-00001");
  expect(teks(q("krt-row-k1"))).toContain("Berangkat");
  expect(teks(q("krt-table"))).not.toContain("Biaya");
  await mount(<ReturnManifestsTab currentUser={FIN} />);
  expect(teks(document.body.querySelectorAll('[data-testid="krt-table"]')[1])).toContain("Biaya");
});

test("modal kiriman draf: pindai roll -> baris roll; 409 ROLL_SUDAH_DI_KIRIMAN tampil pesan server; tanpa post_logistics tak ada Biaya", async () => {
  ruteKiriman(DRAF);
  mockPost.mockRejectedValueOnce(galat(409, "ROLL_SUDAH_DI_KIRIMAN", "Roll RL-9 sudah masuk kiriman KRT-00002."));
  await mount(<ReturnManifestModal open manifestId="k1" currentUser={SALES} onClose={() => {}} onChanged={() => {}} />);
  expect(q("krt-scan-add")).not.toBeNull();
  await isi(q("krt-scan-input"), "Roll RL-9");
  await klik(q("krt-scan-go"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-returns-manifests/k1/rolls", { codes: ["RL-9"] });
  expect(teks(q("krt-error"))).toBe("Roll RL-9 sudah masuk kiriman KRT-00002.");
  mockPost.mockResolvedValueOnce({ data: { ...DRAF, rolls: KIRIMAN.rolls } });
  await isi(q("krt-scan-input"), "RL-1");
  await klik(q("krt-scan-go"));
  expect(teks(q("krt-roll-RL-1"))).toContain("SRET-1");
  expect(q("krt-error")).toBeNull();
  expect(q("krt-cost-box")).toBeNull();
});

test("modal kiriman berangkat: terima di Rancamalang lewat pindai; biaya (post_logistics) minta konfirmasi dengan nominal & PT", async () => {
  ruteKiriman(KIRIMAN);
  mockPost.mockResolvedValue({ data: { ...KIRIMAN, status: "arrived", rolls: [{ ...KIRIMAN.rolls[0], arrived_at: "2026-12-18T02:00:00" }] } });
  await mount(<ReturnManifestModal open manifestId="k1" currentUser={FIN} onClose={() => {}} onChanged={() => {}} />);
  await isi(q("krt-scan-input"), "RL-1");
  await klik(q("krt-scan-go"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-returns-manifests/k1/receive", { codes: ["RL-1"], warehouse_id: "w9" });
  expect(teks(q("krt-status"))).toBe("Tiba");
  expect(q("krt-cost-box")).not.toBeNull();
  mockAskConfirm.mockResolvedValue(true);
  mockPut.mockResolvedValue({ data: { ...KIRIMAN, cost: { amount: 250000, vat_amount: 0, rev: 1 } } });
  await isi(q("krt-cost-amount"), "250000");
  await klik(q("krt-cost-save"));
  expect(mockAskConfirm.mock.calls[0][0].title).toBe("Catat biaya kiriman KRT-00001 Rp 250.000 untuk PT Kain Suka Cita?");
  expect(mockPut).toHaveBeenCalledTimes(1);
  expect(mockPut.mock.calls[0][0]).toBe("/api/sales-returns-manifests/k1/cost");
  expect(mockPut.mock.calls[0][1]).toEqual({ amount: 250000, vat_amount: 0, pay_account_code: "", pay_account_id: "" });
  expect(mockPut.mock.calls[0][2].headers["Idempotency-Key"]).toMatch(/^krt-biaya-/);
});

test("Qc2FateFields: potong tanpa rentang -> pesan; pelanggan tanpa temuan -> pesan; lengkap -> kosong", async () => {
  let nilai = { fate: "potong", cause: "pemasok" };
  const ui = () => <Qc2FateFields value={nilai} actualQty={50} onChange={(v) => { nilai = v; }} />;
  await mount(ui());
  expect(teks(q("qc2-fate-error"))).toBe("Usulan Potong bagian cacat butuh rentang cacat dari–sampai (yard).");
  expect(qc2Problem({ fate: "potong", cut_from: "10", cut_to: "60", cut_treatment: "bs", cause: "pemasok" }, 50))
    .toBe("Rentang cacat harus 0 ≤ dari < sampai ≤ panjang aktual (50).");
  expect(qc2Problem({ fate: "stok", cause: "pelanggan", finding: "abc" }, 50))
    .toBe("Penyebab Kesalahan pelanggan wajib disertai catatan temuan (minimal 5 huruf). Dicatat di kartu pelanggan.");
  expect(qc2Problem({ fate: "stok", cause: "pelanggan", finding: "Dipotong pelanggan" }, 50)).toBe("");
  expect(qc2Problem({ fate: "potong", cut_from: "10", cut_to: "20", cut_treatment: "dispose", cause: "makloon" }, 50)).toBe("");
  expect(qc2Problem({ fate: "", cause: "" }, 50)).toBe("Pilih usulan nasib barang: Masuk stok, Potong bagian cacat, atau Dibuang.");
});

const RET = { id: "sr1", number: "SRET-1", flow: "qc2", status: "credit_settled", goods_stage: "qc_done" };
const FATES = { goods_stage: "qc_done", items: [
  { roll_id: "R1", roll_no: "RL-1", location: { stage: "arrived", is_qc_area: true, warehouse_name: "Rancamalang" },
    qc: { grade_after: "A", actual_qty: 98 }, proposal: { fate: "stok", cause: "tidak_cacat" }, fate_status: "", fate: null, blocked: "" },
  { roll_id: "R2", roll_no: "RL-2", location: { stage: "in_transit" }, qc: null, proposal: null, fate_status: "", fate: null, blocked: "UANG_PELANGGAN_BELUM_DIPROSES" },
  { roll_id: "R3", roll_no: "RL-3", location: { stage: "arrived", is_qc_area: true }, qc: { grade_after: "B", actual_qty: 40 },
    proposal: { fate: "buang", cause: "pemasok" }, fate_status: "failed", fate: { fate: "buang", status: "failed" }, blocked: "" },
  { roll_id: "R4", roll_no: "RL-4", location: { stage: "lost" }, qc: null, proposal: null, fate_status: "", fate: null, blocked: "UANG_PELANGGAN_BELUM_DIPROSES" },
] };

test("Qc2FatePanel: Terapkan nasib hanya dengan treat_cutloss (konfirmasi menyebut nasib & roll); Tandai hilang minta alasan", async () => {
  mockGet.mockResolvedValue({ data: FATES });
  mockPost.mockResolvedValue({ data: {} });
  await mount(<Qc2FatePanel ret={RET} currentUser={{ permissions: { sales_return: ["view"] } }} />);
  expect(q("qc2-fate-row-RL-1")).not.toBeNull();
  expect(q("qc2-fate-apply-RL-1")).toBeNull();
  expect(q("qc2-fate-lost-RL-2")).toBeNull();
  document.body.innerHTML = "";
  await mount(<Qc2FatePanel ret={RET} currentUser={{ permissions: { sales_return: ["view", "treat_cutloss", "post"] } }} />);
  expect(q("qc2-fate-apply-RL-2")).toBeNull();                    // belum ada hasil QC / uang
  expect(q("qc2-fate-lost-RL-1")).toBeNull();                     // sudah tiba di Rancamalang
  expect(teks(q("qc2-fate-status-RL-2"))).toBe("Belum tiba di gudang KN");   // uang selesai: bukan "menunggu Finance"
  expect(teks(q("qc2-fate-status-RL-4"))).toBe("Hilang di perjalanan");
  expect(q("qc2-fate-lost-RL-4")).toBeNull();                     // sudah hilang: tidak ditandai dua kali
  expect(teks(q("qc2-fate-status-RL-3"))).toContain("Belum tuntas");
  expect(q("qc2-fate-apply-RL-3")).not.toBeNull();                // nasib `failed` bisa dilanjutkan
  mockAskConfirm.mockResolvedValue(true);
  await klik(q("qc2-fate-apply-RL-1"));
  expect(mockAskConfirm.mock.calls[0][0].title).toBe('Terapkan nasib "Masuk stok" untuk roll RL-1?');
  expect(mockPost.mock.calls[0][0]).toBe("/api/sales-returns/sr1/qc2/rolls/R1/fate");
  mockAskReason.mockResolvedValue("Hilang di ekspedisi");
  await klik(q("qc2-fate-lost-RL-2"));
  expect(mockAskReason.mock.calls[0][0]).toEqual(expect.objectContaining({ reasonMinLength: 5 }));
  expect(mockPost.mock.calls[1][0]).toBe("/api/sales-returns/sr1/qc2/rolls/R2/lost");
  expect(mockPost.mock.calls[1][1]).toEqual({ reason: "Hilang di ekspedisi" });
  await tunggu();
  expect(teks(q("qc2-fate-panel-note"))).toBe("Roll RL-2 ditandai hilang.");
});

test("P2-C: roll hilang yang ketemu bisa dibatalkan; yang nilainya terbuka lagi bisa ditandai hilang lagi", async () => {
  const [, , , hilang] = FATES.items;
  mockGet.mockResolvedValue({ data: { items: [{ ...hilang, transit: "lost" }, { ...hilang, roll_id: "R5", roll_no: "RL-5", transit: "open" }] } });
  mockPost.mockResolvedValue({ data: {} });
  await mount(<Qc2FatePanel ret={RET} currentUser={{ permissions: { sales_return: ["view"] } }} />);
  expect(q("qc2-fate-found-RL-4")).toBeNull();
  document.body.innerHTML = "";
  await mount(<Qc2FatePanel ret={RET} currentUser={{ permissions: { sales_return: ["view", "post"] } }} />);
  expect(q("qc2-fate-lost-RL-4")).toBeNull();
  expect(q("qc2-fate-lost-RL-5")).not.toBeNull();
  mockAskReason.mockResolvedValue("Ketemu di ekspedisi");
  await klik(q("qc2-fate-found-RL-4"));
  expect(mockPost.mock.calls[0][0]).toBe("/api/sales-returns/sr1/qc2/rolls/R4/found");
  expect(mockPost.mock.calls[0][1]).toEqual({ reason: "Ketemu di ekspedisi" });
  await tunggu();
  expect(teks(q("qc2-fate-panel-note"))).toBe("Roll RL-4 tidak lagi hilang. Pindai terima di gudang.");
});

test("Qc2FatePanel: retur lama tidak menggambar apa pun", async () => {
  await mount(<Qc2FatePanel ret={{ id: "sr9", status: "approved" }} currentUser={FIN} />);
  expect(q("qc2-fate-panel")).toBeNull();
  expect(mockGet).not.toHaveBeenCalled();
});

const KLAIM = { id: "kl1", number: "KRP-00001", return_id: "sr1", return_number: "SRET-1", party_type: "pemasok", party_id: "p1", party_name: "Pemasok Uji",
  status: "draf", total: 3300000, ongkir_amount: 0, lines: [{ roll_id: "R1", roll_no: "RL-1", qty: 100, unit: "yard", unit_price: 33000, amount: 3300000, basis: "harga_po" }] };
const KLAIM_MAKLOON = { ...KLAIM, id: "kl2", number: "KRP-00002", party_type: "makloon", party_id: "", party_name: "Mitra Uji", status: "diperiksa" };

test("tab Klaim: draf KRP-00001 total Rp 3.300.000; periksa dulu baru Teruskan; makloon hanya diteruskan manual", async () => {
  mockGet.mockImplementation((u) => {
    if (u === "/api/sales-returns-claims") return Promise.resolve({ data: { items: [KLAIM, KLAIM_MAKLOON], total: 2, page: 1, page_size: 20, has_more: false } });
    if (u === "/api/sales-returns-claims/kl1") return Promise.resolve({ data: KLAIM });
    if (u === "/api/sales-returns-claims/kl2") return Promise.resolve({ data: KLAIM_MAKLOON });
    return Promise.resolve({ data: [] });
  });
  await mount(<ReturnClaimsTab currentUser={FIN} />);
  expect(teks(q("krp-row-kl1"))).toContain("KRP-00001");
  expect(teks(q("krp-total-KRP-00001"))).toContain("3.300.000");
  await klik(q("krp-row-kl1"));
  expect(teks(q("krp-status"))).toBe("Draf");
  expect(q("krp-forward-go").disabled).toBe(true);                // draf: belum diperiksa
  mockPost.mockResolvedValueOnce({ data: { ...KLAIM, status: "diperiksa" } });
  await klik(q("krp-check"));
  expect(mockPost.mock.calls[0][0]).toBe("/api/sales-returns-claims/kl1/check");
  expect(mockPost.mock.calls[0][1].lines).toEqual([{ roll_id: "R1", unit_price: 33000 }]);
  await tunggu();
  expect(teks(q("krp-status"))).toBe("Diperiksa");
  expect([...q("krp-mode").options].map((o) => o.textContent)).toEqual(["Buat retur beli", "Tandai diteruskan manual"]);
  expect(q("krp-forward-go").disabled).toBe(false);               // retur beli tidak butuh rujukan
  document.body.innerHTML = "";
  await mount(<ReturnClaimsTab currentUser={FIN} />);
  await klik(q("krp-row-kl2"));
  expect([...q("krp-mode").options].map((o) => o.textContent)).toEqual(["Tandai diteruskan manual"]);
  expect(q("krp-forward-go").disabled).toBe(true);                // rujukan < 3 huruf
  await isi(q("krp-reference"), "SRT-1");
  expect(q("krp-forward-go").disabled).toBe(false);
  mockAskConfirm.mockResolvedValue(true);
  mockPost.mockResolvedValue({ data: { ...KLAIM_MAKLOON, status: "diteruskan" } });
  await klik(q("krp-forward-go"));
  expect(mockPost).toHaveBeenLastCalledWith("/api/sales-returns-claims/kl2/forward", { mode: "manual", reference: "SRT-1", warehouse_id: "" }, expect.anything());
});
