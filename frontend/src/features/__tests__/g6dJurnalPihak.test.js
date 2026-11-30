// G6-D T6 (kartu pihak Bagian 4, E8) — Jurnal Manual Baru: baris akun piutang/hutang/uang muka/titipan memilih pihaknya.
//  · Akun ber-`party_types` memunculkan pilihan pihak (dimuat dari `GET /gl/party-options`, dicari di server).
//  · Akun pihak wajib tanpa pihak ditahan di layar (tanpa kiriman); sesudah dipilih, `party_type` + `party_id` ikut terkirim.
//  · Akun bukan pihak tidak menampilkan pilihan pihak dan tidak mengirim bidang pihak.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import JournalEntryModal from "../finance/JournalEntryModal";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a),
    patch: () => Promise.resolve({ data: {} }), put: () => Promise.resolve({ data: {} }),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
}));
jest.mock("../../services/confirmService", () => ({
  __esModule: true, askConfirm: jest.fn(async () => true), askReason: jest.fn(async () => null),
  askText: jest.fn(async () => null), askChoice: jest.fn(async () => null), default: {},
}));
jest.mock("../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../components/KNDatePicker", () => (p) => (
  <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange && p.onChange(e.target.value)} />
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
async function flush() { await act(async () => {}); await act(async () => {}); }
async function tunggu(ms) { await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); }
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  return host;
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); }
async function type(el, value) {
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
  await act(async () => {
    setter.call(el, value);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
}

const ACCOUNTS = [
  { code: "6-4000", name: "Beban Operasional", is_postable: true, party_types: [], party_required: false },
  { code: "2-1400", name: "Uang Muka Pelanggan", is_postable: true, party_types: ["pelanggan"], party_required: true },
];

beforeEach(() => {
  mockGet.mockImplementation((url, cfg) => {
    if (url === "/api/gl/party-options") {
      return Promise.resolve({ data: { items: [{ id: "cus_a", name: "Toko A", code: "TA", q: cfg?.params?.q }] } });
    }
    return Promise.resolve({ data: { closed: false } });
  });
  mockPost.mockResolvedValue({ data: { id: "je_1", number: "JE-0001" } });
});
afterEach(() => { mockGet.mockReset(); mockPost.mockReset(); document.body.innerHTML = ""; });

test("akun pihak wajib: pilihan pihak muncul, kosong ditahan, terpilih ikut terkirim", async () => {
  const onSaved = jest.fn(async () => {});
  const host = await mount(<JournalEntryModal accounts={ACCOUNTS} onClose={() => {}} onSaved={onSaved} />);
  await type(q(host, "je-line-account-0"), "6-4000");
  await type(q(host, "je-line-debit-0"), "50000");
  expect(q(host, "je-line-party-box-0")).toBeNull();
  await type(q(host, "je-line-account-1"), "2-1400");
  await type(q(host, "je-line-credit-1"), "50000");
  expect(q(host, "je-line-party-box-1")).not.toBeNull();
  await tunggu(300);
  const panggil = mockGet.mock.calls.filter((c) => c[0] === "/api/gl/party-options");
  expect(panggil[panggil.length - 1][1].params).toEqual({ party_type: "pelanggan", q: "" });
  expect([...q(host, "je-line-party-1").querySelectorAll("option")].map((o) => o.value)).toContain("cus_a");

  await click(q(host, "je-submit"));
  await flush();
  expect(mockPost).not.toHaveBeenCalled();
  expect(q(host, "je-error").textContent).toContain("2-1400 wajib memilih pelanggan");

  await type(q(host, "je-line-party-q-1"), "Toko");
  await tunggu(300);
  const akhir = mockGet.mock.calls.filter((c) => c[0] === "/api/gl/party-options").pop();
  expect(akhir[1].params).toEqual({ party_type: "pelanggan", q: "Toko" });
  await type(q(host, "je-line-party-1"), "cus_a");
  await click(q(host, "je-submit"));
  await flush();
  expect(mockPost).toHaveBeenCalledTimes(1);
  const body = mockPost.mock.calls[0][1];
  expect(body.lines[0]).not.toHaveProperty("party_id");
  expect(body.lines[1]).toEqual(expect.objectContaining({ account_code: "2-1400", party_type: "pelanggan",
    party_id: "cus_a" }));
});
