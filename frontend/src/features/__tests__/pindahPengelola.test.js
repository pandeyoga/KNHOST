// PLB-T7 — pindah sales/PT dari dialog (meja Admin Sales + kartu pelanggan) + riwayat pemegang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AssignSalesDialog from "../sales_admin/AssignSalesDialog";
import OwnerHistoryList from "../crm/OwnerHistoryList";
import { EntityScopeProvider } from "../../context/EntityScopeContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../components/KNSelect", () => {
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

const PT = [{ id: "ent_ksc", short_name: "KSC" }, { id: "ent_kanda", short_name: "Kanda" }];
const SALES = { ent_ksc: [{ id: "s1", name: "Sari" }, { id: "s2", name: "Budi" }], ent_kanda: [{ id: "s9", name: "Wulan" }] };
const TOKO = { id: "c1", name: "Toko Maju", entity_id: "ent_ksc", assigned_sales_id: "s1", assigned_sales_name: "Sari" };
const mountDialog = (customer = TOKO, onDone = jest.fn()) => mount(
  <EntityScopeProvider selectedEntity="all" entities={PT}><AssignSalesDialog customer={customer} onClose={() => {}} onDone={onDone} /></EntityScopeProvider>);
const urlSales = () => mockGet.mock.calls.filter(([u]) => String(u).includes("/sales-users"));

test("sakelar PT: memilih PT memuat sales PT itu, simpan mengirim to_entity_id, teks dampak KP-5 bernama PT", async () => {
  mockGet.mockImplementation((u, cfg) => Promise.resolve({ data: SALES[cfg?.params?.entity_id] || [] }));
  mockPost.mockResolvedValue({ data: {} });
  const onDone = jest.fn();
  await mountDialog(TOKO, onDone);
  // Awal: sales PT asal; teks dampak pindah sales selalu tampil; belum ada teks PT.
  expect(urlSales()[0][1]).toEqual({ params: { entity_id: "ent_ksc" } });
  expect(teks(q("assign-sales-impact"))).toBe("Angka lama (komisi, capaian, piutang pesanan lama) tetap milik Sari.");
  expect(q("assign-tujuan-pt")).toBeNull();
  await klik("assign-sales-pindah-pt");
  expect(q("assign-tujuan-pt")).not.toBeNull();
  await ubah("assign-tujuan-pt", "ent_kanda"); await act(async () => {});
  expect(urlSales().some(([, c]) => c?.params?.entity_id === "ent_kanda")).toBe(true);
  expect(teks(q("assign-sales-impact"))).toContain(
    "Pesanan baru hanya bisa dibuat di Kanda. Plafon kredit dan harga khusus mulai dari bawaan Kanda (ajukan baru). Piutang dan pesanan lama tetap tercatat di KSC.");
  await ubah("assign-sales-select", "s9"); await ubah("assign-sales-reason", "toko pindah ke Kanda");
  await klik("assign-sales-dialog-submit"); await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/customers/c1/reassign",
    { assigned_sales_id: "s9", reason: "toko pindah ke Kanda", to_entity_id: "ent_kanda" });
  expect(onDone).toHaveBeenCalledWith("Toko Maju ditetapkan ke Wulan.");
});

test("sakelar PT menyala tetapi PT belum dipilih: tombol simpan mati; mematikan sakelar → tanpa to_entity_id", async () => {
  mockGet.mockImplementation((u, cfg) => Promise.resolve({ data: SALES[cfg?.params?.entity_id] || [] }));
  mockPost.mockResolvedValue({ data: {} });
  await mountDialog();
  await klik("assign-sales-pindah-pt");
  await ubah("assign-sales-reason", "wilayah Bandung");
  expect(q("assign-sales-dialog-submit").disabled).toBe(true);
  await klik("assign-sales-pindah-pt");
  expect(q("assign-sales-dialog-submit").disabled).toBe(false);
  await ubah("assign-sales-select", "s2");
  await klik("assign-sales-dialog-submit"); await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/customers/c1/reassign", { assigned_sales_id: "s2", reason: "wilayah Bandung" });
});

test("toko lama tanpa entity_id: daftar sales dimuat tanpa parameter (perilaku lama dipertahankan)", async () => {
  mockGet.mockResolvedValue({ data: [{ id: "s1", name: "Sari" }] });
  await mountDialog({ id: "c2", name: "Toko Lama", assigned_sales_id: "" });
  expect(urlSales()).toHaveLength(1);
  expect(urlSales()[0][1]).toBeUndefined();
  expect(q("assign-sales-select").options.length).toBe(2);   // kosong + Sari
});

test("OwnerHistoryList: dua baris berlabel Data awal dan Pindah PT, periode berakhir 'sekarang'", async () => {
  const rows = [
    { id: "h2", entity_id: "ent_kanda", sales_name: "Wulan", valid_from: "2026-12-01", valid_to: null, kind: "pindah_pt", reason: "toko pindah", by_name: "Admin" },
    { id: "h1", entity_id: "ent_ksc", sales_name: "Sari", valid_from: "2026-01-05", valid_to: "2026-12-01", kind: "isi_awal", reason: "", by_name: "Sistem" },
  ];
  mockGet.mockResolvedValue({ data: rows });
  await mount(<EntityScopeProvider selectedEntity="all" entities={PT}><OwnerHistoryList customerId="c1" /></EntityScopeProvider>);
  expect(mockGet).toHaveBeenCalledWith("/api/customers/c1/owner-history");
  const baris = [...document.body.querySelectorAll('[data-testid="owner-history-row"]')].map(teks);
  expect(baris).toHaveLength(2);
  expect(baris[0]).toContain("Pindah PT"); expect(baris[0]).toContain("sekarang"); expect(baris[0]).toContain("Kanda");
  expect(baris[1]).toContain("Data awal"); expect(baris[1]).toContain("Sari");
  expect([...document.body.querySelectorAll("thead th")].map(teks)).toEqual(["Periode", "Sales", "PT", "Jenis", "Alasan", "Oleh"]);
});
