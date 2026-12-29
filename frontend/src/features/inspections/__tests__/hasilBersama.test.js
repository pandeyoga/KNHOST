// G3-C putaran 2 — layar komputer dan HP mengisi roll yang sama: lembar pemeriksaan tidak menghilangkan cacat yang dicatat dari HP,
// ikut mengirim tanda hasil yang sudah terlihat, dan menunjukkan hasil petugas lain sebelum menimpanya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import InspectSheetGrid, { cacatLembar } from "../InspectSheetGrid";
import InspectLineModal from "../InspectLineModal";
import { barisBanding, ISIAN } from "../isianHasil";

const mockPost = jest.fn();
const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a) } }));
jest.mock("../../../components/AttachmentThumb", () => ({ AttachmentThumb: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const cacat = [{ point_value: 2, count: 3 }, { point_value: 4, count: 1, code: "KO", interval: 2, at_yard: 32.5, note: "sobek" }];
const line = { id: "l1", roll_id: "r1", roll_no: "RL-1", quantity: 50, unit: "yard", defects: cacat, qc_at: "T1", grade_after: "A", grade_rule: { grade_source: "user" } };
const doc = { id: "s1", number: "INS-1", kind: "qc_4point", status: "in_progress", lines: [line] };
const meta = { policy: { inspection_points: { interval_yard: 15 } }, defect_points: [], defect_codes: [{ code: "KO", label: "Kotor" }], pelepas_tahanan: { qc_4point: ["Manajer QC"] } };
const bentrok = () => Object.assign(new Error("409"), { response: { status: 409, data: { detail: { code: "BARIS_BERUBAH", message: "x", tercatat: { part: "qc", at: "T2", by: "Budi", grade: "BS", points: 36, decision: "tolak", ditahan: true, remark: "sobek", gsm_actual: 180, photos: [{ id: "att_b", ref: "b1" }] } } } } });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const isi = async (el, v) => { await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await act(async () => { await Promise.resolve(); }); };
let root;
const pasang = async (el) => { const host = document.body.appendChild(document.createElement("div")); root = createRoot(host); await act(async () => { root.render(el); }); };
beforeEach(() => { mockPost.mockReset(); mockGet.mockReset(); mockGet.mockImplementation(async () => ({ data: [{ code: "A", name: "A", active: true }] })); Element.prototype.scrollIntoView = () => {}; });
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; });

test("isi kotak lembar → cacat: letak persis dan keterangan dari HP dibawa, cacat tanpa letak tetap ada", () => {
  expect(cacatLembar({ cells: { 2: "KO4", 0: "CG1" }, asal: cacat })).toEqual([
    { code: "CG", point_value: 1, interval: 0, count: 1, note: "" }, { code: "KO", point_value: 4, interval: 2, count: 1, note: "sobek", at_yard: 32.5 }, { point_value: 2, count: 3, code: "", note: "" }]);
});

const jeda = async (ms) => { await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); };
const SEMUA_QC = [...ISIAN.qc.map((x) => x.key), "part", "photos", "seen"].sort();

test("lembar: cacat yang belum berletak disebut jumlah dan poinnya, letak persis dari HP tampil, gramasi dan foto yang ikut disebut", async () => {
  await pasang(<InspectSheetGrid doc={{ ...doc, lines: [{ ...line, gsm_actual: 180, qc_photos: [{ id: "a1", ref: "f1" }] }] }} meta={meta} editable onSaved={() => {}} />);
  expect(q("ins-sheet-points-l1").textContent).toBe("103 cacat, 6 poin belum berletak");
  expect(q("ins-sheet-letak-l1-2").textContent).toBe("yard 32,5"); expect(q("ins-sheet-ikut-l1").textContent).toBe("gramasi 180 g/m², 1 foto");
});

test("cetakan lembar: jumlah poin cocok dengan kotaknya karena yang belum berletak disebut; letak persis dan arti kode ikut", async () => {
  let isiCetak = ""; const asli = window.open;
  window.open = () => ({ document: { write: (h) => { isiCetak += h; }, close() {} }, focus() {}, print() {} });
  await pasang(<InspectSheetGrid doc={doc} meta={meta} editable onSaved={() => {}} />); await klik("ins-sheet-print"); window.open = asli;
  ["3 cacat, 6 poin belum berletak", "yard 32,5", "KO Kotor"].forEach((k) => expect(isiCetak).toContain(k));
});

test("lembar: satu simpan = semua isian; hasil petugas lain dibandingkan dulu dan tombol simpannya terkunci sampai dipilih", async () => {
  await pasang(<InspectSheetGrid doc={{ ...doc, lines: [{ ...line, decision: "tolak", gsm_actual: 180, width_actual: 151, qc_photos: [{ id: "a1", ref: "f1" }] }] }} meta={meta} editable onSaved={() => {}} />);
  await isi(q("ins-sheet-cell-l1-0"), "CG1"); await act(async () => { q("ins-sheet-reject-l1").click(); });
  mockPost.mockRejectedValueOnce(bentrok()); await klik("ins-sheet-save");
  const [, satu] = mockPost.mock.calls[0];
  expect(Object.keys(satu).sort()).toEqual(SEMUA_QC);
  expect(satu).toMatchObject({ seen: ["T1"], decision: "terima", gsm_actual: 180, width_actual: 151, photos: [{ id: "f1" }], remark: "", repair_note: "" });
  expect(satu.defects.reduce((n, d) => n + d.point_value * d.count, 0)).toBe(11);
  ["RL-1", "Budi", "BS", "36 poin", "Tidak lolos", "sobek", "Yang bisa melepas: Manajer QC"].forEach((k) => expect(q("hp-dua-hasil").textContent).toContain(k));
  expect(q("ins-sheet-save").disabled).toBe(true); expect(q("ins-sheet-pakai-saya").disabled).toBe(true);   // baru muncul: belum bisa tertekan tak sengaja
  await jeda(650); mockPost.mockResolvedValueOnce({ data: { ...doc, lines: [{ ...line, qc_at: "T3" }] } }); await klik("ins-sheet-pakai-saya");
  expect(mockPost.mock.calls[1][1]).toEqual({ ...satu, seen: ["T1", "T2"] }); expect(q("hp-dua-hasil")).toBeNull();
});

test("isian satu roll: hasil lolos menggantikan yang gagal seutuhnya; putusan dan fotonya terlihat dan bisa diubah", async () => {
  const gagal = { ...line, decision: "tolak", hold: true, qc_remark: "sobek panjang", yard_split: { A: 40, B: 10 }, qc_photos: [{ id: "a1", ref: "f1" }] };
  await pasang(<InspectLineModal open onClose={() => {}} doc={doc} line={gagal} meta={meta} part="qc" onSaved={() => {}} />);
  expect(q("ins-line-tahanan").textContent).toContain("Manajer QC"); expect(q("ins-line-ikut").textContent).toContain("yard per grade A 40 yard, B 10 yard");
  await klik("ins-line-foto-lepas-0"); await klik("ins-line-ikut-kosongkan");
  mockPost.mockRejectedValueOnce(bentrok());
  const simpan = () => [...document.querySelectorAll("button")].find((b) => /^Simpan/.test(b.textContent.trim()));
  await act(async () => { simpan().click(); }); await act(async () => { await Promise.resolve(); });
  const [, satu] = mockPost.mock.calls[0];
  expect(Object.keys(satu).sort()).toEqual(SEMUA_QC); expect(satu).toMatchObject({ seen: ["T1"], decision: "tolak", photos: [], yard_split: {}, remark: "sobek panjang" });
  expect(satu.defects).toEqual(expect.arrayContaining([expect.objectContaining({ code: "KO", at_yard: 32.5 })]));
  expect(q("hp-dua-hasil").textContent).toContain("Budi sudah memeriksa roll ini"); expect(simpan().disabled).toBe(true);
  await jeda(650); mockPost.mockResolvedValueOnce({ data: doc }); await klik("ins-line-pakai-saya");
  expect(mockPost.mock.calls[1][1]).toEqual({ ...satu, seen: ["T1", "T2"] });
});

test("isian satu roll: catatan bagian lain tidak ikut menjadi catatan bagian ini", async () => {
  await pasang(<InspectLineModal open onClose={() => {}} doc={doc} line={{ ...line, qc_remark: "", md_remark: "warna pudar", remark: "warna pudar" }} meta={meta} part="qc" onSaved={() => {}} />);
  mockPost.mockResolvedValueOnce({ data: doc });
  await act(async () => { [...document.querySelectorAll("button")].find((b) => /^Simpan/.test(b.textContent.trim())).click(); }); await act(async () => { await Promise.resolve(); });
  expect(mockPost.mock.calls[0][1].remark).toBe("");
});

test("pembanding retur menunjukkan nasib barang, penyebab, keadaan, dan jumlah", () => {
  const baris = barisBanding({ fate: "potong_cacat", cause: "supplier", condition: "damaged", actual_qty: 12, defects: [] }, { part: "qc", condition: "ok", actual_qty: 20, defects: [] });
  const nama = Object.fromEntries(baris.map(([k, a, b]) => [k, [a, b]]));
  expect(nama["Keadaan barang"]).toEqual(["Rusak", "Baik"]); expect(nama["Jumlah sebenarnya"]).toEqual(["12", "20"]);
  ["Usulan nasib barang", "Penyebab"].forEach((k) => { expect(nama[k][0]).toBeTruthy(); expect(nama[k][1]).toBe(""); });
});

// ── Putaran 4 ────────────────────────────────────────────────────────────────────────────────────────────────────────
const KODE = [{ code: "C1", label: "Coretan" }, { code: "KOTOR", label: "" }, { code: "KO", label: "" }];
test("lembar mengenal kode apa pun dari Pengaturan: poinnya terhitung, tersimpan, dan tercetak sama", async () => {
  const defects = [{ point_value: 4, count: 1, code: "KOTOR", interval: 0, note: "tepi" }, { point_value: 2, count: 2, code: "C1", interval: 1 }];
  let isiCetak = ""; const asli = window.open; window.open = () => ({ document: { write: (h) => { isiCetak += h; }, close() {} }, focus() {}, print() {} });
  await pasang(<InspectSheetGrid doc={{ ...doc, lines: [{ ...line, defects }] }} meta={{ ...meta, defect_codes: KODE }} editable onSaved={() => {}} />);
  expect(q("ins-sheet-cell-l1-0").value).toBe("KOTOR4"); expect(q("ins-sheet-cell-l1-1").value).toBe("C12 C12"); expect(q("ins-sheet-points-l1").textContent).toBe("8");
  await klik("ins-sheet-print"); window.open = asli; ["KOTOR4", "C12 C12", "<td>8</td>", "C1 Coretan"].forEach((k) => expect(isiCetak).toContain(k));
  await isi(q("ins-sheet-cell-l1-2"), "kotor3"); expect(q("ins-sheet-points-l1").textContent).toBe("11");
  mockPost.mockResolvedValueOnce({ data: doc }); await klik("ins-sheet-save");
  expect(mockPost.mock.calls[0][1].defects.map((d) => [d.code, d.point_value, d.interval, d.note])).toEqual([["KOTOR", 4, 0, "tepi"], ["C1", 2, 1, ""], ["C1", 2, 1, ""], ["KOTOR", 3, 2, ""]]);
});

test("lembar: kode lama yang sudah tersimpan tetap terbaca walau tidak ada lagi di Pengaturan", async () => {
  const defects = [{ point_value: 3, count: 1, code: "K O", interval: 0 }, { point_value: 4, count: 1, code: "BENANGPUTUS2", interval: 0 }, { point_value: 1, count: 1, interval: 0 }];
  await pasang(<InspectSheetGrid doc={{ ...doc, lines: [{ ...line, defects }] }} meta={meta} editable onSaved={() => {}} />);
  expect(q("ins-sheet-cell-l1-0").value).toBe("K_O3 BENANGPUTUS24 X1"); expect(q("ins-sheet-points-l1").textContent).toBe("8");
  await act(async () => { q("ins-sheet-reject-l1").click(); }); mockPost.mockResolvedValueOnce({ data: doc }); await klik("ins-sheet-save");
  expect(mockPost.mock.calls[0][1].defects.map((d) => [d.code, d.point_value])).toEqual([["K O", 3], ["BENANGPUTUS2", 4], ["", 1]]);
});

test("lembar: tulisan yang tidak dikenal disebut di samping totalnya, tidak dibuang diam-diam", async () => {
  await pasang(<InspectSheetGrid doc={{ ...doc, lines: [{ ...line, defects: [] }] }} meta={{ ...meta, defect_codes: KODE }} editable onSaved={() => {}} />);
  await isi(q("ins-sheet-cell-l1-0"), "KO2 C1 ZZ91");   // C1 ditulis tanpa poin; ZZ9 tidak ada di daftar
  expect(q("ins-sheet-points-l1").textContent).toBe("22 isian belum terbaca, poinnya belum dihitung");
  await klik("ins-sheet-save"); expect(mockPost).not.toHaveBeenCalled(); ['"C1"', '"ZZ91"'].forEach((k) => expect(q("ins-sheet-error").textContent).toContain(k));
});

test("isian satu roll: kode dirapikan ke bentuk yang bisa dibaca lembar", async () => {
  await pasang(<InspectLineModal open onClose={() => {}} doc={doc} line={line} meta={meta} part="qc" onSaved={() => {}} />);
  await isi(q("ins-defect-code-0"), "1 ko-tor"); expect(q("ins-defect-code-0").value).toBe("KOTOR");
});

test("isian satu roll: Pakai hasil saya tertahan karena grade kosong, isian grade dibawa ke layar berikut pesannya", async () => {
  await pasang(<InspectLineModal open onClose={() => {}} doc={doc} line={{ ...line, grade_rule: {} }} meta={meta} part="qc" onSaved={() => {}} />);
  const gulir = []; Element.prototype.scrollIntoView = function ke() { gulir.push(this.dataset.testid); };
  const simpan = () => [...document.querySelectorAll("button")].find((b) => /^Simpan/.test(b.textContent.trim()));
  await act(async () => { simpan().click(); }); expect(mockPost).not.toHaveBeenCalled();
  expect(gulir).toEqual(["ins-line-belum-diisi"]); expect(q("ins-line-belum-diisi").textContent).toBe("Pilih grade roll dulu."); expect(q("ins-line-belum-diisi").parentElement.contains(q("ins-grade-input"))).toBe(true);
});

test("lembar: Pakai hasil saya tertahan karena grade kosong, pembandingnya tetap terbuka dan isian gradenya dibawa ke layar", async () => {
  await pasang(<InspectSheetGrid doc={{ ...doc, lines: [{ ...line, grade: "", grade_after: "", grade_rule: {} }] }} meta={meta} editable onSaved={() => {}} />);
  const gulir = []; Element.prototype.scrollIntoView = function ke() { gulir.push(this.dataset.testid); };
  await isi(q("ins-sheet-cell-l1-3"), "X1"); await klik("ins-sheet-save"); expect(mockPost).not.toHaveBeenCalled();
  expect(gulir.pop()).toBe("ins-sheet-belum-diisi"); expect(q("ins-sheet-belum-diisi").textContent).toBe("Pilih grade"); expect(q("ins-sheet-belum-diisi").parentElement.contains(q("ins-sheet-grade-l1"))).toBe(true);
  await isi(q("ins-sheet-cell-l1-3"), "??"); await klik("ins-sheet-save"); expect(q("ins-sheet-belum-diisi").parentElement.contains(q("ins-sheet-cell-l1-3"))).toBe(true);
});

test("PP-17: kolom yard mengikuti grade aktif di Master Grade, dan yard grade baru ikut tersimpan", async () => {
  mockPost.mockResolvedValue({ data: { ...doc, lines: [line] } }); const api = require("../../../services/apiClient").default; const asli = api.get;
  api.get = async () => ({ data: [{ code: "A", name: "A", active: true }, { code: "Z9", name: "Baru", active: true }, { code: "BS", name: "BS", active: true }] });
  await pasang(<InspectSheetGrid doc={{ ...doc, lines: [{ ...line, yard_split: { A: 40, B: 5 } }] }} meta={meta} editable onSaved={() => {}} />);
  await jeda(20); const kepala = [...document.querySelectorAll("thead tr:last-child th")].map((x) => x.textContent);
  expect(kepala.slice(-3)).toEqual(["A", "Z9", "B"]);                    // B sudah pernah diisi: tetap tampil; BS tidak dibagi per yard
  api.get = asli;
});

test("LN-051: tiap roll menyebut barang, kode, warna KN, warna pemasok, dan stoknya; pelanggan di kepalanya, di layar dan cetakan", async () => {
  mockGet.mockImplementation(async (u) => (u.endsWith("/identitas-roll") ? { data: { lines: {
    l1: { article: "Katun Poplin", sku: "KP-01", color: "NV Navy", supplier_color: "BL17 Biru tua", quantity: 48.5, unit: "yard" },
    l2: { article: "Katun Poplin", sku: "KP-02", color: "MR Merah", supplier_color: "", quantity: 50, unit: "yard" } } } } : { data: [{ code: "A", name: "A", active: true }] }));
  let isiCetak = ""; const asli = window.open;
  window.open = () => ({ document: { write: (h) => { isiCetak += h; }, close() {} }, focus() {}, print() {} });
  await pasang(<InspectSheetGrid doc={{ ...doc, customer_name: "Toko Sinar", lines: [line, { ...line, id: "l2", roll_id: "r2", roll_no: "RL-2" }] }} meta={meta} editable onSaved={() => {}} />);
  await act(async () => { await Promise.resolve(); });
  await klik("ins-sheet-print"); window.open = asli;
  expect(q("ins-sheet-barang-l2").textContent).toBe("Katun PoplinKP-02");
  expect([q("ins-sheet-warna-l1"), q("ins-sheet-warna-pemasok-l1"), q("ins-sheet-stok-l1"), q("ins-sheet-pelanggan")].map((e) => e.textContent)).toEqual(["NV Navy", "BL17 Biru tua", "48,5 yard", "Pelanggan: Toko Sinar"]);
  ["KP-01", "KP-02", "NV Navy", "MR Merah", "BL17 Biru tua", "48,5 yard", "Pelanggan: Toko Sinar"].forEach((k) => expect(isiCetak).toContain(k));
});
