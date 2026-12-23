// PLG-T2 — pindah sales lewat pintu kepemilikan tunggal: alasan wajib ≥ 5 huruf (kalimat sama dengan server
// `ALASAN_WAJIB`), tombol simpan mati sampai alasannya cukup; `to_entity_id` hanya dikirim bila PT ikut pindah.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import {
  TEKS_ALASAN_WAJIB, alasanCukup, hitungHuruf, reassignCustomer,
} from "../customerReassign";
import AssignSalesDialog from "../../sales_admin/AssignSalesDialog";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>);
  return { __esModule: true, default: M, KNSelect: M };
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await act(async () => {});
}
const ubah = async (id, nilai) => act(async () => {
  const el = q(id);
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, nilai);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
const klik = async (id) => act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); });
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset();
});

test("kalimat alasan = pesan server ALASAN_WAJIB", () => {
  expect(TEKS_ALASAN_WAJIB).toBe("Tulis alasan pindah (minimal 5 huruf).");
});

test("alasan dihitung per huruf: angka, spasi, tanda baca tidak dihitung", () => {
  expect(hitungHuruf("ok")).toBe(2);
  expect(alasanCukup("ok")).toBe(false);
  expect(alasanCukup("a b c d")).toBe(false);      // 4 huruf
  expect(alasanCukup("12345 !!")).toBe(false);     // 0 huruf
  expect(alasanCukup("  wilayah  ")).toBe(true);   // 7 huruf
  expect(alasanCukup("uji PR-T4")).toBe(true);     // u j i P R T = 6 huruf
});

test("body: to_entity_id hanya bila PT ikut pindah", async () => {
  mockPost.mockResolvedValue({ data: {} });
  await reassignCustomer("c1", { assigned_sales_id: "s2", reason: "wilayah sales berubah" });
  expect(mockPost).toHaveBeenLastCalledWith("/api/customers/c1/reassign",
    { assigned_sales_id: "s2", reason: "wilayah sales berubah" });
  await reassignCustomer("c1", { assigned_sales_id: "s9", reason: "toko pindah ke Jakarta", to_entity_id: "ent_kanda" });
  expect(mockPost).toHaveBeenLastCalledWith("/api/customers/c1/reassign",
    { assigned_sales_id: "s9", reason: "toko pindah ke Jakarta", to_entity_id: "ent_kanda" });
});

test("dialog Tetapkan sales: tombol mati + petunjuk sampai alasan ≥ 5 huruf", async () => {
  mockGet.mockResolvedValue({ data: [{ id: "s1", name: "Sari" }, { id: "s2", name: "Budi" }] });
  mockPost.mockResolvedValue({ data: {} });
  const onDone = jest.fn();
  await mount(<AssignSalesDialog customer={{ id: "c1", name: "Toko Baru", entity_id: "ent_ksc" }}
    onClose={() => {}} onDone={onDone} />);
  await ubah("assign-sales-select", "s2");
  expect(q("assign-sales-dialog-submit").disabled).toBe(true);
  expect(teks(q("assign-sales-reason-hint"))).toBe(TEKS_ALASAN_WAJIB);
  await ubah("assign-sales-reason", "ok");
  expect(q("assign-sales-dialog-submit").disabled).toBe(true);
  await klik("assign-sales-dialog-submit");
  expect(mockPost).not.toHaveBeenCalled();
  await ubah("assign-sales-reason", "wilayah Bandung");
  expect(q("assign-sales-dialog-submit").disabled).toBe(false);
  expect(q("assign-sales-reason-hint")).toBeNull();
  await klik("assign-sales-dialog-submit"); await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/customers/c1/reassign", { assigned_sales_id: "s2", reason: "wilayah Bandung" });
  expect(onDone).toHaveBeenCalled();
});
