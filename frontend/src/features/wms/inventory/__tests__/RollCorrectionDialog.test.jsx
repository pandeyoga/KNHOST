// ADAPTASI P4 — Ubah data roll (ERP): sebelum → sesudah, simpan mati tanpa perubahan / alasan < 5 huruf, 409 = data
// terbaru tampil & menjadi `expected` baru, sukses → Cetak ulang label (alasan `data_changed`). `expected` & aturan
// (alasan minimal) datang dari server (info roll), bukan salinan di layar.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RollCorrectionDialog from "../RollCorrectionDialog";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../../hooks/useDomainEnums", () => ({
  __esModule: true,
  default: () => ({ options: () => [{ value: "A", label: "A" }, { value: "B", label: "B" }], labelOf: (_n, v) => v }),
}));
// Pemilih Radix diganti <select> biasa supaya bisa diisi di jsdom (kontrak props sama).
jest.mock("../../../../components/KNSelect", () => ({
  __esModule: true,
  default: ({ value, onValueChange, options, testId }) => (
    <select data-testid={testId} value={value} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>),
}));
jest.mock("../../../../components/BinSelect", () => ({
  __esModule: true,
  default: ({ value, onChange, "data-testid": tid }) => (
    <select data-testid={tid} value={value}
      onChange={(e) => onChange(e.target.value, { bin_id: e.target.value, code: e.target.selectedOptions[0].text })}>
      <option value="bin_a">A-01</option><option value="bin_b">B-02</option>
    </select>),
}));

const ROLL = { id: "roll_1", roll_no: "RL-00026", length_remaining: 55, unit: "yard", lot: "KSC/LOT-2612-0001",
  dye_lot: "LOT 7", grade: "A", bin_id: "bin_a", bin_code: "A-01", note: "", warehouse_id: "wh_1", status: "available" };
const EXP = { length_remaining: 55, lot: "LOT 7", grade: "A", bin_id: "bin_a" };   // blok `expected` info roll
const ATURAN = { alasan_min: 5, status_boleh: ["available"] };
const Dialog = (p) => <RollCorrectionDialog roll={ROLL} expected={EXP} aturan={ATURAN} onCancel={() => {}} {...p} />;

let mounted = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  mounted.push({ host, root });
  return host;
}
const tid = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const setNilai = async (el, v) => {
  const proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype
    : el.tagName === "SELECT" ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
  await act(async () => { el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
};
const klik = async (el) => { await act(async () => { el.click(); }); };

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation(() => Promise.reject(new Error("layar ini tidak memuat apa pun sendiri")));
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
});

test("simpan mati tanpa perubahan atau alasan < 5 huruf; ringkasan sebelum → sesudah", async () => {
  await mount(<Dialog />);
  expect(tid("roll-correction-qty").value).toBe("55");
  expect(tid("roll-correction-lot").value).toBe("LOT 7");                 // lot persis (dye lot), bukan nomor lot ERP
  expect(tid("roll-correction-next").disabled).toBe(true);                // belum ada perubahan
  await setNilai(tid("roll-correction-qty"), "52,5");
  await setNilai(tid("roll-correction-reason"), "abc");
  expect(tid("roll-correction-next").disabled).toBe(true);                // alasan < 5 huruf
  await setNilai(tid("roll-correction-reason"), "salah ukur");
  await setNilai(tid("roll-correction-bin"), "bin_b");
  expect(tid("roll-correction-next").disabled).toBe(false);
  await klik(tid("roll-correction-next"));
  expect(tid("roll-correction-diff-qty").textContent).toBe("Qty55 yard52,5 yard");
  expect(tid("roll-correction-diff-bin_id").textContent).toBe("RakA-01B-02");
  expect(tid("roll-correction-diff-lot")).toBeNull();
  expect(mockGet).not.toHaveBeenCalled();                                   // kode rak dari pilihan, bukan /locations
  await klik(tid("roll-correction-save"));
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/inventory/rolls/roll_1/correct");
  expect(body).toEqual({ changes: { qty: 52.5, bin_id: "bin_b" }, reason: "salah ukur",
    expected: { length_remaining: 55, lot: "LOT 7", grade: "A", bin_id: "bin_a" } });
});

test("409: data terbaru tampil dan menjadi dasar (expected) permintaan berikutnya", async () => {
  mockPost.mockImplementationOnce(() => Promise.reject({ response: { status: 409, data: { detail: {
    code: "ROLL_CHANGED", message: "Data roll sudah berubah.",
    roll: { id: "roll_1", length_remaining: 54, unit: "yard", lot: "LOT 7", grade: "A", bin_id: "bin_a", bin_code: "A-01" } } } } }));
  await mount(<Dialog />);
  await setNilai(tid("roll-correction-qty"), "50");
  await setNilai(tid("roll-correction-reason"), "salah ukur");
  await klik(tid("roll-correction-next"));
  await klik(tid("roll-correction-save"));
  expect(tid("roll-correction-changed").textContent).toContain("qty 54 yard");
  expect(tid("roll-correction-qty").value).toBe("54");                    // form diisi ulang dengan data terbaru
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { applied: ["qty"], number: "KOR-RL-00026-2",
    label_outdated: true, roll: {} } }));
  await setNilai(tid("roll-correction-qty"), "50");
  await klik(tid("roll-correction-next"));
  await klik(tid("roll-correction-save"));
  expect(mockPost.mock.calls[1][1].expected.length_remaining).toBe(54);
});

test("sukses → label perlu dicetak ulang + tombol Cetak ulang label (alasan data_changed)", async () => {
  const done = jest.fn();
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { applied: ["lot"], number: "KOR-RL-00026-1",
    label_outdated: true, roll: {} } }));
  await mount(<Dialog canReprint onDone={done} />);
  await setNilai(tid("roll-correction-lot"), "LOT 8");
  await setNilai(tid("roll-correction-reason"), "lot salah ketik");
  await klik(tid("roll-correction-next"));
  expect(tid("roll-correction-diff-lot").textContent).toBe("LotLOT 7LOT 8");
  mockGet.mockImplementation(() => Promise.resolve({ data: { printers: [{ id: "prn_1", nama: "Printer RFID", lokasi: "Gudang", status: "siap", status_label: "Siap" }] } }));
  await klik(tid("roll-correction-save"));
  expect(tid("roll-correction-done").textContent).toContain("KOR-RL-00026-1");
  expect(tid("roll-correction-printer")).not.toBeNull();                     // G3-B — printer tujuan bisa dipilih
  expect(tid("roll-correction-label-outdated")).not.toBeNull();
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { job_number: "PJ-2612-0009" } }));
  await klik(tid("roll-correction-reprint"));
  expect(mockPost.mock.calls[1]).toEqual(["/api/rfid/rolls/roll_1/reprint-label",
    { reason_code: "data_changed", note: "Koreksi KOR-RL-00026-1", printer_id: "prn_1" }]);
  expect(tid("roll-correction-reprint-ok").textContent).toContain("PJ-2612-0009");
  await klik(tid("roll-correction-finish"));
  expect(done).toHaveBeenCalled();
});

test("KODE Task 7 — grade memindah varian: pesan server (kode varian baru + label cetak ulang) tampil", async () => {
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { applied: ["grade"], number: "KOR-RL-00026-4",
    label_outdated: true, roll: {}, varian: { kode_lama: "KF-WV26000001-L-ABC-002", kode_baru: "KF-WV26000001-L-ABC-002-B",
      grade: "B", varian_dibuat: false, label_perlu_cetak_ulang: true },
    message: "Roll RL-00026 pindah ke varian KF-WV26000001-L-ABC-002-B (grade B). Label perlu dicetak ulang dengan kode baru." } }));
  await mount(<Dialog canReprint />);
  await setNilai(tid("roll-correction-grade"), "B");
  await setNilai(tid("roll-correction-reason"), "regrade di gudang");
  await klik(tid("roll-correction-next"));
  await klik(tid("roll-correction-save"));
  expect(mockPost.mock.calls[0][1].changes).toEqual({ grade: "B" });
  const v = tid("roll-correction-varian");
  expect(v.textContent).toContain("KF-WV26000001-L-ABC-002-B");
  expect(v.textContent).toContain("Label perlu dicetak ulang");
  expect(tid("roll-correction-label-outdated")).not.toBeNull();
});

test("tanpa pindah varian: tidak ada kalimat varian", async () => {
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { applied: ["grade"], number: "KOR-RL-00026-5",
    label_outdated: true, roll: {}, varian: null, message: "" } }));
  await mount(<Dialog />);
  await setNilai(tid("roll-correction-grade"), "B");
  await setNilai(tid("roll-correction-reason"), "regrade di gudang");
  await klik(tid("roll-correction-next"));
  await klik(tid("roll-correction-save"));
  expect(tid("roll-correction-done")).not.toBeNull();
  expect(tid("roll-correction-varian")).toBeNull();
});

test("galat lain tampil sebagai kalimat (apiErrorText)", async () => {
  mockPost.mockImplementationOnce(() => Promise.reject({ response: { status: 409, data: { detail: {
    code: "ROLL_RESERVED", message: "Roll RL-00026 sedang dipegang dokumen — lepas dulu dari SO-0007." } } } }));
  await mount(<Dialog />);
  await setNilai(tid("roll-correction-qty"), "50");
  await setNilai(tid("roll-correction-reason"), "salah ukur");
  await klik(tid("roll-correction-next"));
  await klik(tid("roll-correction-save"));
  expect(tid("roll-correction-error").textContent).toContain("lepas dulu dari SO-0007");
  expect(tid("roll-correction-error").textContent).not.toContain("[object Object]");
});


test("alasan minimal dari server; galat sebagian (partial) menyebut nomor koreksi & yang sudah berlaku", async () => {
  await mount(<Dialog aturan={{ alasan_min: 8, status_boleh: [] }} />);
  await setNilai(tid("roll-correction-qty"), "50");
  await setNilai(tid("roll-correction-reason"), "lima5");
  expect(tid("roll-correction-next").disabled).toBe(true);                // 5 huruf < 8 (aturan server)
  await setNilai(tid("roll-correction-reason"), "salah ukur lama");
  mockPost.mockImplementationOnce(() => Promise.reject({ response: { status: 409, data: { detail: {
    code: "BIN_CAPACITY_FULL", message: "Bin penuh.", status: "partial", number: "KOR-RL-00026-3", applied: ["qty"],
    roll: { id: "roll_1", length_remaining: 50, unit: "yard", lot: "LOT 7", grade: "A", bin_id: "bin_a", bin_code: "A-01" } } } } }));
  await klik(tid("roll-correction-next"));
  await klik(tid("roll-correction-save"));
  expect(tid("roll-correction-error").textContent).toContain("KOR-RL-00026-3: qty");
  expect(tid("roll-correction-qty").value).toBe("50");
});
