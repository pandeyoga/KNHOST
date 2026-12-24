// PLG-T12 — pratinjau gabung pelanggan: hambatan (bukan hanya harga bentrok) menutup tombol gabung, bentrok
// "milik target dipakai" dan titipan yang ikut pindah ditampilkan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CustomerMergeSection from "../CustomerMergeSection";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
const mockPelanggan = [{ id: "cus_s", name: "Toko Sumber" }];
// G5-D — pelanggan dicari di server (`PelangganSelect`); di sini <select> polos dengan pelanggan uji.
jest.mock("../picker/PelangganSelect", () => ({ __esModule: true, pelangganPerId: async () => [],
  default: (p) => (
    <select data-testid={p.testId} value={p.value || ""} disabled={!!p.disabled} onChange={(e) => p.onSelect(mockPelanggan.find((c) => c.id === e.target.value) || null)}>
      <option value="">-</option>{mockPelanggan.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
    </select>) }));
jest.mock("../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const flush = async (n = 4) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push({ root, host });
  await act(async () => { root.render(el); });
  await flush();
}
async function pilih(value) {
  const el = q("customer-merge-source");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
afterEach(async () => {
  for (const { root, host } of roots) { await act(async () => { root.unmount(); }); host.remove(); }
  roots = [];
  mockGet.mockReset();
});

function siapkan(pratinjau) {
  mockGet.mockImplementation((url) => Promise.resolve(url.endsWith("/merge-preview")
    ? { data: pratinjau }
    : { data: [{ id: "cus_s", name: "Toko Sumber", code: "S1", city: "Bandung", status: "active" }] }));
}

test("PLG12 FE — hambatan pengajuan kredit tampil apa adanya dan tombol gabung disembunyikan", async () => {
  siapkan({ total: 3, references: { sales_orders: 3 }, can_merge: false, price_conflicts: [], bentrok: [], titipan: {},
            hambatan: ["Selesaikan pengajuan kredit terbuka di KSC dulu."] });
  await mount(<CustomerMergeSection customer={{ id: "cus_t", name: "Toko Target" }} />);
  await pilih("cus_s");
  expect(teks(q("customer-merge-conflict"))).toBe("Selesaikan pengajuan kredit terbuka di KSC dulu.");
  expect(teks(q("customer-merge-conflict"))).not.toContain("Harga khusus");
  expect(q("customer-merge-submit")).toBeNull();
});

test("PLG12 FE — bentrok milik target & titipan ikut pindah tampil; gabung boleh", async () => {
  siapkan({ total: 1, references: { sales_orders: 1 }, can_merge: true, price_conflicts: [], hambatan: [],
            titipan: { ent_ksc: 75000 },
            bentrok: [{ koleksi: "customer_credit_profiles", kunci: "ent_ksc",
                        pesan: "Profil kredit di KSC: profil target dipakai; profil sumber tetap di pelanggan sumber." }] });
  await mount(<CustomerMergeSection customer={{ id: "cus_t", name: "Toko Target" }} />);
  await pilih("cus_s");
  expect(teks(q("customer-merge-bentrok"))).toContain("profil target dipakai");
  expect(teks(q("customer-merge-titipan"))).toMatch(/Titipan pelanggan ikut pindah: Rp\s?75\.000/);
  expect(q("customer-merge-conflict")).toBeNull();
  expect(q("customer-merge-submit")).not.toBeNull();
});
