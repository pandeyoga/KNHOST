// PLB-T6 — dialog keputusan kasus toko tanpa belanja: alasan ≥ 5 huruf, daftar sales ikut PT tujuan, teks dampak per
// pilihan, kirim ke `POST /customer-dormancy-cases/{id}/decide`. Lencana kartu 360 hanya bila ada kasus terbuka.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DormancyDecisionDialog from "../crm/dormancy/DormancyDecisionDialog";
import DormancyBadge from "../crm/dormancy/DormancyBadge";
import { keepUntil, teksDampak } from "../crm/dormancy/dormancyDecision";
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

const KASUS = { id: "cdc_1", customer_name: "Toko Maju", entity_id: "ent_ksc", owner_sales_id: "s1",
  owner_sales_name: "Sari", days_without_order: 60, batas: 60 };
const PT = [{ id: "ent_ksc", short_name: "KSC" }, { id: "ent_kanda", short_name: "Kanda" }];
const dialog = (props = {}) => (
  <EntityScopeProvider selectedEntity="ent_ksc" entities={PT} canSwitch pickEntity={() => {}}>
    <DormancyDecisionDialog kasus={KASUS} hariIni="2026-12-11" onClose={() => {}} onDone={() => {}} {...props} />
  </EntityScopeProvider>
);
const salesDari = (url, cfg) => {
  const pt = cfg?.params?.entity_id;
  if (!String(url).endsWith("/sales-users")) return Promise.resolve({ data: [] });
  return Promise.resolve({ data: pt === "ent_kanda" ? [{ id: "k1", name: "Kiki" }] : [{ id: "s1", name: "Sari" }, { id: "s2", name: "Budi" }] });
};

test("keepUntil: hari ini + batas hari kalender (11 Des + 60 = 9 Feb)", () => {
  expect(keepUntil("2026-12-11", 60)).toBe("2027-02-09");
  expect(keepUntil("2026-12-11", 0)).toBe("2026-12-11");
});

test("teks dampak per pilihan", () => {
  expect(teksDampak("pertahankan", { sales: "Sari", keepUntil: "2027-02-09" }))
    .toBe("Toko tetap dipegang Sari. Toko muncul lagi bila sampai 2027-02-09 belum belanja.");
  expect(teksDampak("pindah_sales", { sales: "Sari" })).toBe("Angka lama (komisi, capaian, piutang pesanan lama) tetap milik Sari.");
  expect(teksDampak("pindah_pt", { sales: "Sari" })).toBe("Angka lama (komisi, capaian, piutang pesanan lama) tetap milik Sari.");
  expect(teksDampak("lepas", { sales: "Sari" })).toBe("Toko masuk antrean Pelanggan tanpa sales.");
});

test("alasan 4 huruf menonaktifkan tombol simpan; 5 huruf mengaktifkan", async () => {
  mockGet.mockImplementation(salesDari);
  await mount(dialog());
  expect(q("dormancy-decision")).not.toBeNull();
  expect(teks(q("dormancy-decision-reason-count"))).toBe("0/5 huruf");
  await ubah("dormancy-decision-reason", "abcd");
  expect(q("dormancy-decision-submit").disabled).toBe(true);
  expect(teks(q("dormancy-decision-reason-count"))).toBe("4/5 huruf");
  await ubah("dormancy-decision-reason", "abcde");
  expect(q("dormancy-decision-submit").disabled).toBe(false);
});

test("pilihan bawaan Pertahankan: teks dampak memuat tanggal; kirim ke server", async () => {
  mockGet.mockImplementation(salesDari);
  mockPost.mockResolvedValue({ data: { id: "cdc_1", status: "dipertahankan" } });
  const onDone = jest.fn();
  await mount(dialog({ onDone }));
  expect(teks(q("dormancy-decision-impact"))).toBe("Toko tetap dipegang Sari. Toko muncul lagi bila sampai 2027-02-09 belum belanja.");
  await ubah("dormancy-decision-reason", "toko musiman");
  await klik("dormancy-decision-submit"); await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/customer-dormancy-cases/cdc_1/decide",
    { aksi: "pertahankan", reason: "toko musiman", to_sales_id: "", to_entity_id: "" });
  expect(onDone).toHaveBeenCalled();
});

test("Pindah sales memuat sales PT kasus; wajib pilih sales", async () => {
  mockGet.mockImplementation(salesDari);
  mockPost.mockResolvedValue({ data: {} });
  await mount(dialog());
  await klik("dormancy-aksi-pindah_sales"); await act(async () => {});
  expect(mockGet).toHaveBeenCalledWith("/api/sales-users", { params: { entity_id: "ent_ksc" } });
  expect(teks(q("dormancy-decision-impact"))).toBe("Angka lama (komisi, capaian, piutang pesanan lama) tetap milik Sari.");
  const opsi = [...q("dormancy-tujuan-sales").querySelectorAll("option")].map((o) => o.textContent).filter(Boolean);
  expect(opsi).toEqual(["Budi"]);   // pemegang sekarang (Sari) tidak ditawarkan
  expect(q("dormancy-tujuan-pt")).toBeNull();
  await ubah("dormancy-decision-reason", "wilayah berubah");
  expect(q("dormancy-decision-submit").disabled).toBe(true);   // belum memilih sales
  await ubah("dormancy-tujuan-sales", "s2");
  expect(q("dormancy-decision-submit").disabled).toBe(false);
  await klik("dormancy-decision-submit"); await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/customer-dormancy-cases/cdc_1/decide",
    { aksi: "pindah_sales", reason: "wilayah berubah", to_sales_id: "s2", to_entity_id: "" });
});

test("Pindah PT: pilihan PT selain PT asal, lalu daftar sales PT tujuan dimuat", async () => {
  mockGet.mockImplementation(salesDari);
  mockPost.mockResolvedValue({ data: {} });
  await mount(dialog());
  await klik("dormancy-aksi-pindah_pt"); await act(async () => {});
  const pt = [...q("dormancy-tujuan-pt").querySelectorAll("option")].map((o) => o.textContent).filter(Boolean);
  expect(pt).toEqual(["Kanda"]);   // PT asal (KSC) tidak ditawarkan
  expect(mockGet).not.toHaveBeenCalledWith("/api/sales-users", { params: { entity_id: "ent_kanda" } });   // belum memilih PT
  await ubah("dormancy-tujuan-pt", "ent_kanda"); await act(async () => {});
  expect(mockGet).toHaveBeenCalledWith("/api/sales-users", { params: { entity_id: "ent_kanda" } });
  const sales = [...q("dormancy-tujuan-sales").querySelectorAll("option")].map((o) => o.textContent).filter(Boolean);
  expect(sales).toEqual(["Kiki"]);
  await ubah("dormancy-tujuan-sales", "k1");
  await ubah("dormancy-decision-reason", "pindah ke Kanda");
  await klik("dormancy-decision-submit"); await act(async () => {});
  expect(mockPost).toHaveBeenCalledWith("/api/customer-dormancy-cases/cdc_1/decide",
    { aksi: "pindah_pt", reason: "pindah ke Kanda", to_sales_id: "k1", to_entity_id: "ent_kanda" });
});

test("Lepas: teks dampak, tanpa pilihan tujuan; galat server tampil di dalam pop-up", async () => {
  mockGet.mockImplementation(salesDari);
  mockPost.mockRejectedValue({ response: { status: 409, data: { detail: { code: "KASUS_TIDAK_BERLAKU",
    message: "Toko ini sudah belanja lagi atau pemegangnya sudah berubah, jadi kasus ditutup." } } } });
  await mount(dialog());
  await klik("dormancy-aksi-lepas");
  expect(teks(q("dormancy-decision-impact"))).toBe("Toko masuk antrean Pelanggan tanpa sales.");
  expect(q("dormancy-tujuan-sales")).toBeNull();
  await ubah("dormancy-decision-reason", "tidak dikunjungi");
  await klik("dormancy-decision-submit"); await act(async () => {});
  expect(teks(q("dormancy-decision-error"))).toContain("sudah belanja lagi");
});

test("409 kasus sudah diputus: pesan tampil dan meja diminta memuat ulang", async () => {
  mockGet.mockImplementation(salesDari);
  const onStale = jest.fn();
  for (const kode of ["KASUS_SUDAH_DIPUTUS", "KASUS_TIDAK_BERLAKU", "GANTI_BERSAING"]) {
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: kode, message: `pesan ${kode}` } } } });
  }
  await mount(dialog({ onStale }));
  await ubah("dormancy-decision-reason", "toko musiman");
  for (const kode of ["KASUS_SUDAH_DIPUTUS", "KASUS_TIDAK_BERLAKU", "GANTI_BERSAING"]) {
    await klik("dormancy-decision-submit"); await act(async () => {});
    expect(teks(q("dormancy-decision-error"))).toContain(`pesan ${kode}`);
  }
  expect(onStale).toHaveBeenCalledTimes(3);
});

test("lencana kartu 360: hanya bila ada kasus terbuka", async () => {
  mockGet.mockResolvedValueOnce({ data: { id: "cdc_1", days_without_order: 62, batas: 60 } });
  await mount(<DormancyBadge customerId="c1" />);
  expect(mockGet).toHaveBeenCalledWith("/api/customers/c1/dormancy-case");
  expect(teks(q("dormancy-badge"))).toBe("Tanpa belanja 62 hari — menunggu keputusan");
  mockGet.mockResolvedValueOnce({ data: null });
  await mount(<DormancyBadge customerId="c2" />);
  expect(document.body.querySelectorAll('[data-testid="dormancy-badge"]').length).toBe(1);
});
