// BM-1 — "Ada berapa roll di lantai?" saat Selesai hitung: komputer, HP, dan Terima per PO yang terkirim dari antrean HP.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import http from "axios";
import ConfirmHost from "../../components/ConfirmHost";
import DaftarAntrean, { useAntrean } from "../mobile/antrean/DaftarAntrean";
import GrnCountPanel from "../wms/grn/GrnCountPanel";
import SuratJalanRinci from "../mobile/gudang/SuratJalanRinci";
import { aksiTerima, selesaiDihitung } from "../../services/hitungLantai";
import { offlinePost, syncQueue } from "../../utils/offlineQueue";

const mockPost = jest.fn(); const mockGet = jest.fn(); const mockDelete = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: (...a) => mockDelete(...a), patch: jest.fn() } }));
jest.mock("../../hooks/useDomainEnums", () => () => ({ options: () => [{ value: "A", label: "A" }] }));
jest.mock("../mobile/pindai/tanda", () => ({ tandaPindai: () => {} }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const GRN = { id: "g1", number: "SJM/1", status: "counting", version: 3, entity_id: "ent_ksc", partner_type: "supplier", partner_name: "Pemasok Permisalan",
  lines: [{ line_no: 1, decision: "accept", target: { type: "po_task", product_name: "Katun Permisalan", unit: "yard", base_unit: "yard" }, counted: { rolls: 3, qty: 168 } }] };
const LAMA = " Bila isian atau tombol jawabannya tidak muncul, aplikasi ini masih versi lama: tutup, lalu buka lagi.";
const tolak = ({ tanya, ...lain }) => ({ response: { status: 409, data: { detail: { tanya, message: tanya + LAMA, ...lain } } } });
const HITUNG = () => tolak({ code: "HITUNG_LANTAI", tanya: "Hitung roll yang ada di lantai untuk kedatangan ini." });
const BEDA = () => tolak({ code: "LANTAI_BEDA", tanya: "Di lantai 2 roll, yang tercatat 3. Lebih 1 roll.", options: [
  { key: "satukan:r5:r9", label: "Satukan, pakai ukuran hasil ukur", satukan: { label: "r5", ukur: "r9", baris: 1 } },
  { key: "r9", label: "Batalkan RL-9, diukur 58 yard", danger: true }, { key: "r5", label: "Batalkan RL-5, dari label 60 yard", danger: true }, { key: "hitung", label: "Hitung lagi" }] });
let host; let root;
const tunggu = async () => { for (let i = 0; i < 10; i += 1) await act(async () => { await Promise.resolve(); }); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (el) => { const x = typeof el === "string" ? q(el) : el; if (!x) throw new Error(`tidak ada ${el}`); await act(async () => { x.click(); }); await tunggu(); };
const isiAngka = async (teks) => { await act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(q("hitung-lantai-reason"), teks); q("hitung-lantai-reason").dispatchEvent(new Event("input", { bubbles: true })); });
await klik("hitung-lantai-confirm"); };
const pasang = async (apa) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<><ConfirmHost />{apa}</>); }); await tunggu(); };
const Antrean = () => <DaftarAntrean q={useAntrean()} />;

beforeEach(() => {
  localStorage.clear(); http.defaults.adapter = (c) => mockPost(c.url, JSON.parse(c.data), { headers: c.headers }); http.defaults.headers.common["X-Entity-Id"] = "ent_ksc";
  mockGet.mockReset(); mockPost.mockReset(); mockDelete.mockReset();
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/rolls") ? [] : GRN, headers: {} }));
});
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; });

const LAYAR = {
  komputer: { layar: <GrnCountPanel grn={GRN} onChange={() => {}} canCount />, selesai: () => klik("grn-finish-count") },
  hp: { layar: <SuratJalanRinci id="g1" user={{ permissions: { goods_receipt: ["view", "count"] } }} buka={() => {}} onTutup={() => {}} />,
    selesai: async () => { await klik("hp-sj-selesai-hitung"); await klik("confirm-modal-confirm"); } },
};

test.each(Object.keys(LAYAR))("%s: ditanya, angkanya beda, satu roll dibatalkan, lalu selesai", async (l) => {
  mockPost.mockRejectedValueOnce(HITUNG()).mockRejectedValueOnce(BEDA()).mockResolvedValue({ data: { ...GRN, status: "reconcile", version: 6 } });
  mockDelete.mockResolvedValue({ data: { ...GRN, version: 5 } });
  await pasang(LAYAR[l].layar); await LAYAR[l].selesai();
  expect(q("hitung-lantai").textContent).toContain("Ada berapa roll di lantai?"); expect(q("hitung-lantai-reason").inputMode).toBe("numeric");
  await isiAngka("dua"); expect(q("hitung-lantai").textContent).toContain("Isi dengan angka saja");
  await isiAngka("2");
  expect(q("lantai-beda").textContent).toContain("yang tercatat 3"); expect(document.querySelectorAll('[data-testid^="lantai-beda-choice-"]')).toHaveLength(4);
  await klik("lantai-beda-choice-r9");
  expect(mockDelete.mock.calls[0][0]).toBe("/api/goods-receipts/g1/rolls/r9");
  expect(mockPost.mock.calls.map((c) => c[1])).toEqual([{ expected_version: 3 }, { expected_version: 3, roll_di_lantai: 2 }, { expected_version: 5, roll_di_lantai: 2 }]);
  expect(q("lantai-beda")).toBeNull();
});

test.each(Object.keys(LAYAR))("%s: ditutup tanpa dijawab = belum selesai, dan sebabnya tertulis; Hitung lagi menanyakan angkanya lagi", async (l) => {
  mockPost.mockRejectedValueOnce(HITUNG()).mockRejectedValueOnce(BEDA()).mockRejectedValue(BEDA());
  await pasang(LAYAR[l].layar); await LAYAR[l].selesai(); await isiAngka("2");
  await klik("lantai-beda-choice-hitung"); expect(q("hitung-lantai")).not.toBeNull(); await isiAngka("4");
  await klik("lantai-beda-cancel");
  expect(mockPost).toHaveBeenCalledTimes(3); expect(mockPost.mock.calls[2][1].roll_di_lantai).toBe(4); expect(mockDelete).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain("yang tercatat 3"); expect(document.body.textContent).not.toContain("versi lama");
});

test.each(Object.keys(LAYAR))("%s: Satukan memakai jalan Roll yang tadi, lalu Selesai hitung dikirim lagi dengan versi terbaru", async (l) => {
  mockPost.mockRejectedValueOnce(HITUNG()).mockRejectedValueOnce(BEDA()).mockResolvedValueOnce({ data: { roll: { id: "r5" }, grn: { ...GRN, version: 7 } } }).mockResolvedValue({ data: { ...GRN, status: "reconcile", version: 8 } });
  await pasang(LAYAR[l].layar); await LAYAR[l].selesai(); await isiAngka("2");
  expect(document.querySelector('[data-testid^="lantai-beda-choice-"]').textContent).toContain("Satukan, pakai ukuran hasil ukur");      // urutan pertama
  await klik("lantai-beda-choice-satukan:r5:r9");
  expect(mockPost.mock.calls[2].slice(0, 2)).toEqual(["/api/goods-receipts/g1/lines/1/rolls", { roll_tadi: "r5", satukan_dari: "r9" }]);
  expect(mockPost.mock.calls[3][1]).toEqual({ expected_version: 7, roll_di_lantai: 2 }); expect(mockDelete).not.toHaveBeenCalled();
});

test("Terima per PO dari antrean HP: dijawab dari kartunya, tidak dijawab sendiri", async () => {
  mockPost.mockRejectedValueOnce({ code: "ERR_NETWORK", message: "Network Error" }).mockRejectedValueOnce(HITUNG()).mockRejectedValueOnce(BEDA()).mockResolvedValue({ data: { status: "completed" } });
  mockDelete.mockResolvedValue({ data: {} });
  await pasang(<Antrean />);
  const r = await selesaiDihitung((isi) => offlinePost("/api/inbound/tasks/t1/complete", { rolls: [], ...isi }, { label: "Selesai terima Katun" }), aksiTerima);
  expect(r.queued).toBe(true);
  await act(async () => { await syncQueue(); await syncQueue(); }); await tunggu();
  expect(mockPost).toHaveBeenCalledTimes(2); expect(q("hitung-lantai")).toBeNull(); expect(document.body.textContent).toContain("Perlu dijawab");
  const jawab = () => document.querySelector('[data-testid^="antrean-lantai-"]');
  await klik(jawab()); await isiAngka("1"); expect(mockPost.mock.calls[2][1]).toEqual({ rolls: [], roll_di_lantai: 1 });
  expect(document.body.textContent).not.toContain("versi lama");
  await klik(jawab()); await klik("lantai-beda-choice-satukan:r5:r9");
  expect(mockPost.mock.calls[3].slice(0, 2)).toEqual(["/api/inbound/rolls/r5/confirm-measure", { satukan_dari: "r9" }]);
  expect(mockPost.mock.calls[4][1]).toEqual({ rolls: [], roll_di_lantai: 1 }); expect(jawab()).toBeNull();
});
