// KODE Task 7 (P-13) — override grade roll yang kodenya membawa grade: pesan sukses menyebut kode varian baru & "label
// perlu dicetak ulang" (kalimat dari server); penolakan 409 (roll dicadangkan / varian nonaktif) tampil sebagai kalimat
// — dulu `detail` objek diberikan mentah ke ErrorNotice.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RollGradePanel from "../RollGradePanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
window.HTMLElement.prototype.scrollIntoView = jest.fn();   // jsdom tanpa scrollIntoView (ErrorNotice)
const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../hooks/useDomainEnums", () => ({
  __esModule: true,
  default: () => ({ options: () => [{ value: "A", label: "A" }, { value: "B", label: "B" }], labelOf: (_n, v) => v }),
}));
jest.mock("../../../components/KNSelect", () => ({
  __esModule: true,
  default: ({ value, onValueChange, options, "data-testid": tid }) => (
    <select data-testid={tid} value={value} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>),
}));
jest.mock("../../../components/FormModal", () => ({
  __esModule: true,
  default: ({ children, footer, testId }) => <div data-testid={testId}>{children}{footer}</div>,
}));

const USER = { permissions: { inventory: ["override_grade"], wms: ["view"] } };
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
  const proto = el.tagName === "SELECT" ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
  await act(async () => { el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
};
const klik = async (el) => { await act(async () => { el.click(); }); };

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/grade-history")
    ? { roll_id: "roll_1", roll_no: "RL-1", grade: "A", history: [] } : { history: [] } }));
});
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
});

async function ubahKeB() {
  await mount(<RollGradePanel rollId="roll_1" rollNo="RL-1" currentUser={USER} onClose={() => {}} />);
  await setNilai(tid("roll-grade-select"), "B");
  await setNilai(tid("roll-grade-reason-input"), "salah input grade awal");
  await klik(tid("roll-grade-submit"));
}

test("sukses pindah varian → pesan menyebut kode baru dan label perlu dicetak ulang", async () => {
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { grade_before: "A", grade_after: "B", varian: {
    kode_baru: "KF-WV26000001-L-ABC-002-B", pesan: "Roll RL-1 pindah ke varian KF-WV26000001-L-ABC-002-B (grade B). "
      + "Label perlu dicetak ulang dengan kode baru." } } }));
  await ubahKeB();
  expect(mockPost.mock.calls[0]).toEqual(["/api/inventory/rolls/roll_1/grade-override",
    { grade: "B", reason: "salah input grade awal" }]);
  const ok = tid("roll-grade-success").textContent;
  expect(ok).toContain("Grade diubah A → B.");
  expect(ok).toContain("KF-WV26000001-L-ABC-002-B");
  expect(ok).toContain("Label perlu dicetak ulang");
});

test("tanpa pindah varian: pesan lama saja", async () => {
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { grade_before: "A", grade_after: "B", varian: null } }));
  await ubahKeB();
  expect(tid("roll-grade-success").textContent).toContain("Grade diubah A → B.");
  expect(tid("roll-grade-success").textContent).not.toContain("varian");
});

test("409 roll dicadangkan → kalimat server, bukan [object Object]", async () => {
  mockPost.mockImplementationOnce(() => Promise.reject({ response: { status: 409, data: { detail: {
    code: "GRADE_ROLL_DIPEGANG", message: "Roll RL-1 sedang dicadangkan untuk SO-0007 — lepaskan cadangan dulu, baru ubah "
      + "grade (grade menentukan kode varian roll)." } } } }));
  await ubahKeB();
  const err = tid("roll-grade-error").textContent;
  expect(err).toContain("lepaskan cadangan dulu");
  expect(err).not.toContain("[object Object]");
});
