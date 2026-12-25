// G3-C putaran 2 — layar komputer dan HP mengisi roll yang sama: lembar pemeriksaan tidak menghilangkan cacat yang dicatat dari HP,
// ikut mengirim tanda hasil yang sudah terlihat, dan menunjukkan hasil petugas lain sebelum menimpanya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import InspectSheetGrid, { cacatLembar } from "../InspectSheetGrid";
import InspectLineModal from "../InspectLineModal";

const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: async () => ({ data: [{ code: "A", name: "A", active: true }] }), post: (...a) => mockPost(...a) } }));
jest.mock("../../../components/AttachmentThumb", () => ({ AttachmentThumb: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const cacat = [{ point_value: 2, count: 3 }, { point_value: 4, count: 1, code: "KO", interval: 2, at_yard: 32.5, note: "sobek" }];
const line = { id: "l1", roll_id: "r1", roll_no: "RL-1", quantity: 50, unit: "yard", defects: cacat, qc_at: "T1", grade_after: "A", grade_rule: { grade_source: "user" } };
const doc = { id: "s1", number: "INS-1", kind: "qc_4point", status: "in_progress", lines: [line] };
const meta = { policy: { inspection_points: { interval_yard: 15 } }, defect_points: [], defect_codes: [{ code: "KO", label: "Kotor" }] };
const bentrok = () => Object.assign(new Error("409"), { response: { status: 409, data: { detail: { code: "BARIS_BERUBAH", message: "x", tercatat: { at: "T2", by: "Budi", grade: "BS", points: 36, decision: "tolak" } } } } });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const isi = async (el, v) => { await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await act(async () => { await Promise.resolve(); }); };
let root;
const pasang = async (el) => { const host = document.body.appendChild(document.createElement("div")); root = createRoot(host); await act(async () => { root.render(el); }); };
beforeEach(() => { mockPost.mockReset(); Element.prototype.scrollIntoView = () => {}; });
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; });

test("isi kotak lembar → cacat: letak persis dan keterangan dari HP dibawa, cacat tanpa letak tetap ada", () => {
  expect(cacatLembar({ cells: { 2: "KO4", 0: "CG1" }, asal: cacat })).toEqual([
    { code: "CG", point_value: 1, interval: 0, count: 1, note: "" }, { code: "KO", point_value: 4, interval: 2, count: 1, note: "sobek", at_yard: 32.5 }, { point_value: 2, count: 3, code: "", note: "" }]);
});

test("lembar pemeriksaan: poin termasuk cacat tanpa letak; hasil petugas lain ditunjukkan dulu, simpan kedua memakai hasil sendiri", async () => {
  await pasang(<InspectSheetGrid doc={doc} meta={meta} editable onSaved={() => {}} />);
  expect(q("ins-sheet-points-l1").textContent).toBe("103 tanpa letak");
  await isi(q("ins-sheet-cell-l1-0"), "CG1");
  mockPost.mockRejectedValueOnce(bentrok()); await klik("ins-sheet-save");
  expect(mockPost.mock.calls[0][1]).toMatchObject({ seen: ["T1"] }); expect(mockPost.mock.calls[0][1].defects.reduce((n, d) => n + d.point_value * d.count, 0)).toBe(11);
  ["RL-1", "Budi", "grade BS", "36 poin", "tidak lolos", "Simpan lembar"].forEach((k) => expect(q("ins-sheet-error").textContent).toContain(k));
  mockPost.mockResolvedValueOnce({ data: { ...doc, lines: [{ ...line, qc_at: "T3" }] } }); await klik("ins-sheet-save");
  expect(mockPost.mock.calls[1][1].seen).toEqual(["T1", "T2"]);
});

test("isian per roll: hasil petugas lain ditunjukkan dulu, letak persis cacat ikut dikirim", async () => {
  await pasang(<InspectLineModal open onClose={() => {}} doc={doc} line={line} meta={meta} part="qc" onSaved={() => {}} />);
  mockPost.mockRejectedValueOnce(bentrok());
  const simpan = [...document.querySelectorAll("button")].find((b) => /^Simpan/.test(b.textContent.trim()));
  await act(async () => { simpan.click(); }); await act(async () => { await Promise.resolve(); });
  expect(mockPost.mock.calls[0][1]).toMatchObject({ seen: ["T1"] }); expect(mockPost.mock.calls[0][1].defects).toEqual(expect.arrayContaining([expect.objectContaining({ code: "KO", at_yard: 32.5 })]));
  expect(document.body.textContent).toContain("Budi sudah memeriksa roll ini sesudah Anda membukanya: grade BS, 36 poin, tidak lolos.");
});
