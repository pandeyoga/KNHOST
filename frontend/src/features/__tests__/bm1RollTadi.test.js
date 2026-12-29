// BM-1 — komputer mengukur dulu, baru labelnya dipindai: server bertanya (409 `ROLL_TADI`), orangnya yang menjawab. Komputer, HP, dan antrean HP.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import http from "axios";
import ConfirmHost from "../../components/ConfirmHost";
import DaftarAntrean, { useAntrean } from "../mobile/antrean/DaftarAntrean";
import GrnCountPanel from "../wms/grn/GrnCountPanel";
import SuratJalanRinci from "../mobile/gudang/SuratJalanRinci";
import { syncQueue } from "../../utils/offlineQueue";

const mockPost = jest.fn(); const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: jest.fn(), patch: jest.fn() } }));
jest.mock("../../hooks/useDomainEnums", () => () => ({ options: () => [{ value: "A", label: "A" }] }));
jest.mock("../mobile/pindai/tanda", () => ({ tandaPindai: () => {} }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const JALUR = "/api/goods-receipts/g1/lines/1/scan-label";
const GRN = { id: "g1", number: "SJM/1", status: "counting", version: 3, entity_id: "ent_ksc", partner_type: "supplier", partner_name: "Pemasok Permisalan",
  lines: [{ line_no: 1, decision: "accept", target: { type: "po_task", product_name: "Katun Permisalan", unit: "yard", base_unit: "yard" }, counted: { rolls: 1, qty: 50 } }] };
const TANYA = { response: { status: 409, data: { detail: { code: "ROLL_TADI", message: "RL-1 (roll nomor 1), 50 yard, sudah diukur tanpa label. Ini roll yang tadi, atau roll lain?",
  roll: { id: "r1", roll_no: "RL-1", nomor: 1 }, options: [
    { key: "roll_tadi", label: "Roll yang tadi", description: "", isi: { roll_tadi: "r1", roll_lain: "" } },
    { key: "roll_lain", label: "Roll lain", description: "", isi: { roll_tadi: "", roll_lain: "r1" } }] } } } };
const TERCATAT = { data: { roll: { id: "r1", roll_no: "RL-1", length_initial: 50, unit: "yard" }, grn: { ...GRN, version: 4 } } };
let host; let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const isi = async (id, teks) => { await act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(q(id), teks); q(id).dispatchEvent(new Event("input", { bubbles: true })); }); };
const pasang = async (apa) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<><ConfirmHost />{apa}</>); }); await tunggu(); };
const Antrean = () => <DaftarAntrean q={useAntrean()} />;
const kiriman = () => mockPost.mock.calls.filter(([u]) => u === JALUR);

beforeEach(() => {
  localStorage.clear(); http.defaults.adapter = (c) => mockPost(c.url, JSON.parse(c.data), { headers: c.headers }); http.defaults.headers.common["X-Entity-Id"] = "ent_ksc";
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/rolls") ? [] : GRN, headers: {} }));
});
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; });

const JALUR_UKUR = "/api/goods-receipts/g1/lines/1/rolls";
const LAYAR = {
  komputer: { layar: <GrnCountPanel grn={GRN} onChange={() => {}} canCount />, pindai: async (kode) => { await isi("grn-count-scan-1", kode); await klik("grn-count-scan-btn-1"); },
    ukur: async () => { await isi("grn-count-length-1", "50"); await klik("grn-count-add-1"); } },
  hp: { layar: <SuratJalanRinci id="g1" user={{ permissions: { goods_receipt: ["view", "count"] } }} buka={() => {}} onTutup={() => {}} />,
    pindai: async (kode) => { await isi("hp-sj-pindai-isian", kode); await klik("hp-sj-pindai-kirim"); },
    ukur: async () => { await isi("hp-sj-panjang", "50"); await klik("hp-sj-tambah"); } },
};
const kasus = Object.keys(LAYAR).flatMap((l) => [[l, "roll_tadi"], [l, "roll_lain"]]);

test.each(kasus)("%s: tombol %s mengirim ulang label yang sama dengan jawabannya", async (l, pilihan) => {
  mockPost.mockRejectedValueOnce(TANYA).mockResolvedValue(TERCATAT);
  await pasang(LAYAR[l].layar); await LAYAR[l].pindai("ROLL#7#50YD");
  expect(document.body.textContent).toContain("RL-1 (roll nomor 1)");
  expect(document.querySelectorAll('[data-testid^="roll-tadi-choice-"]')).toHaveLength(2);
  expect(kiriman()).toHaveLength(1);
  await klik(`roll-tadi-choice-${pilihan}`);
  const [satu, dua] = kiriman();
  expect(dua[1]).toEqual({ raw: "ROLL#7#50YD", ...TANYA.response.data.detail.options.find((o) => o.key === pilihan).isi });
  expect(dua[2].headers["Idempotency-Key"]).not.toBe(satu[2].headers["Idempotency-Key"]);
  expect(q("roll-tadi")).toBeNull();
  if (l === "hp") expect(q("hp-sj-pindai-hasil").textContent).toContain(pilihan === "roll_tadi" ? "Label dilekatkan ke RL-1" : "RL-1 tercatat");
});

test.each(kasus)("%s: mengukur roll yang tadi dipindai, tombol %s mengirim ulang ukuran yang sama dengan jawabannya", async (l, pilihan) => {
  const tanya = { response: { status: 409, data: { detail: { ...TANYA.response.data.detail, title: "Ukuran ini cocok dengan roll yang sudah dicatat" } } } };
  mockPost.mockRejectedValueOnce(tanya).mockResolvedValue({ data: { ...TERCATAT.data, roll: { ...TERCATAT.data.roll, ...(pilihan === "roll_tadi" ? { ukur_dilekatkan: { by: "Sari" } } : {}) } } });
  await pasang(LAYAR[l].layar); await LAYAR[l].ukur();
  expect(q("roll-tadi").textContent).toContain("Ukuran ini cocok dengan roll yang sudah dicatat");
  await klik(`roll-tadi-choice-${pilihan}`);
  const [satu, dua] = mockPost.mock.calls.filter(([u]) => u === JALUR_UKUR);
  expect(dua[1]).toEqual({ ...satu[1], ...tanya.response.data.detail.options.find((o) => o.key === pilihan).isi });
  expect(dua[2].headers["Idempotency-Key"]).not.toBe(satu[2].headers["Idempotency-Key"]);
  if (l === "hp") expect(q("hp-sj-pindai-hasil").textContent).toContain(pilihan === "roll_tadi" ? "Hasil ukur dipakai untuk RL-1" : "RL-1 tercatat");
});

test.each(Object.keys(LAYAR))("%s: pertanyaannya ditutup → tidak ada yang tercatat, dan itu tertulis", async (l) => {
  mockPost.mockRejectedValueOnce(TANYA).mockResolvedValue(TERCATAT);
  await pasang(LAYAR[l].layar); await LAYAR[l].pindai("ROLL#7#50YD"); await klik("roll-tadi-cancel");
  expect(kiriman()).toHaveLength(1);
  expect(document.body.textContent).toContain("sudah diukur tanpa label");
});

const tanpaSinyal = async (apa) => {
  mockPost.mockRejectedValueOnce({ code: "ERR_NETWORK", message: "Network Error" }).mockRejectedValueOnce(TANYA).mockResolvedValue(TERCATAT);
  await pasang(apa); await LAYAR.hp.pindai("ROLL#7#50YD");
  expect(q("hp-sj-pindai-hasil").dataset.jenis).toBe("antre");
  expect(q("hp-sj-antre").textContent).toContain("1 roll"); expect(q("hp-sj-selesai-hitung").disabled).toBe(true);
};
const terkirim = async () => { await act(async () => { await syncQueue(); await syncQueue(); }); await tunggu(); };

test("HP tanpa sinyal: labelnya antre, pertanyaannya muncul saat terkirim dan tidak dijawab sendiri", async () => {
  await tanpaSinyal(LAYAR.hp.layar); await terkirim();
  expect(kiriman()).toHaveLength(2);                                    // tersangkut di pertanyaan, tidak dikirim lagi sendiri
  expect(q("roll-tadi").textContent).toContain("ROLL#7#50YD");
  await klik("roll-tadi-cancel"); await terkirim();
  expect(kiriman()).toHaveLength(2); expect(q("roll-tadi")).toBeNull();  // ditutup: tidak ditanyakan terus-menerus, tetapi tetap tertulis
  expect(q("hp-sj-pindai-hasil").textContent).toContain("belum dicatat");
  await klik("hp-sj-jawab"); await klik("roll-tadi-choice-roll_lain");
  expect(kiriman()[2][1]).toEqual({ raw: "ROLL#7#50YD", roll_tadi: "", roll_lain: "r1" });
  expect(kiriman()[2][2].headers["Idempotency-Key"]).not.toBe(kiriman()[1][2].headers["Idempotency-Key"]);
  expect(q("hp-sj-antre")).toBeNull();
});

test("Antrean HP di layar lain: dua tombol jawaban di kartunya, tanpa Kirim lagi", async () => {
  await tanpaSinyal(LAYAR.hp.layar);
  await act(async () => { root.unmount(); }); document.body.innerHTML = "";
  await pasang(<Antrean />); await terkirim();
  expect(q("roll-tadi")).toBeNull();
  const jawab = document.querySelector('[data-testid^="antrean-jawab-roll_tadi-"]');
  expect(jawab.textContent).toContain("Roll yang tadi"); expect(document.querySelector('[data-testid^="antrean-jawab-roll_lain-"]').textContent).toContain("Roll lain");
  expect(document.querySelector('[data-testid^="antrean-ulang-"]')).toBeNull();
  await act(async () => { jawab.click(); }); await tunggu();
  expect(kiriman()[2][1]).toEqual({ raw: "ROLL#7#50YD", roll_tadi: "r1", roll_lain: "" });
  expect(document.querySelector('[data-testid^="antrean-jawab-"]')).toBeNull();
});
