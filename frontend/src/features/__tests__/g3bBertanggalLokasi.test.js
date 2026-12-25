// G3-B — kartu Pusat Pengaturan: (4d) kunci bertanggal berlencana "Ikut tanggal dokumen" + keterangan umum di kotak
// "Berlaku sejak"; (4e) kunci berlapis lokasi: ringkasan "Bisa dibedakan per lokasi — n lokasi diatur khusus" dan panel
// "Atur per lokasi" (pilih lokasi di PT terpilih → nilai lokasi / aturan PT → simpan lapisan `location` ber-scope_id
// "PT|lokasi" → kembali ikut aturan PT). Uji komponen; uji jalan peramban di akhir paket.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";

const mockGet = jest.fn();
const mockPut = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), put: (...a) => mockPut(...a), post: (...a) => mockPost(...a),
    delete: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="">-</option>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("@/components/KNDateTimePicker", () => () => null);

// eslint-disable-next-line import/first
import SettingCard from "../settings/config/SettingCard";
// eslint-disable-next-line import/first
import { KETERANGAN_BERTANGGAL, SCOPE_CAN, scopeText } from "../settings/config/configApi";
// eslint-disable-next-line import/first
import { lapisanKhusus } from "../settings/config/ScopedRulesSection";
// eslint-disable-next-line import/first
import { lokasiScopeId } from "../settings/config/LocationRulesPanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const KUNCI = "kas.opname_kas_kecil_hari";
const OPNAME = {
  key: KUNCI, label: "Jarak opname kas kecil (hari)", type: "duration", unit: "hari", min: 1, max: 90,
  help: "Rekening kas kecil yang terakhir dihitung uang fisiknya lebih lama dari sekian hari muncul di Meja Keuangan.",
  impact: "", example: "", scopes: ["global", "entity", "location"], status: "active", risk: "medium",
  requires_reason: false, can_edit: true, value: 7, default: 7, source_layer: "code_default", consumers: [],
  scheduled: [], bertanggal: false,
};
const PPN = { ...OPNAME, key: "tax.ppn_rate", label: "Tarif PPN", type: "pct", unit: "%", value: 12, default: 12,
  scopes: ["global", "entity"], risk: "high", requires_reason: true, bertanggal: true };

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(<>{el}<ConfirmHost /></>); });
  await flush();
  return host;
}
async function click(el) {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await flush();
}
async function pilih(el, value) {
  await act(async () => {
    el.value = value;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
async function type(el, value) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => {
    setter.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush();
}
const noop = () => {};
const kartu = (item, props = {}) => (
  <SettingCard item={item} scopeType="entity" scopeId="ent_ksc" scopeLabel="PT KSC" canEdit onSave={async () => true}
    onReset={noop} onClearEntity={noop} onWhy={noop} onSimulate={noop} onHistory={noop} {...props} />
);

let efektif = [];
let lapisan = { rows: [], total: 0 };
beforeEach(() => {
  efektif = [{ ...OPNAME, layer_value: null, inherited_value: 7 }];
  lapisan = { rows: [], total: 0 };
  mockGet.mockImplementation((url) => {
    if (url === "/api/warehouse-sites") {
      return Promise.resolve({ data: { sites: [{ id: "site_l", name: "Soreang" }, { id: "site_m", name: "Jakarta" }] } });
    }
    if (url === "/api/config/layers") return Promise.resolve({ data: lapisan });
    if (url === "/api/config/effective") return Promise.resolve({ data: { items: efektif, total: efektif.length } });
    return Promise.resolve({ data: {} });
  });
  mockPut.mockResolvedValue({ data: { count: 1 } });
  mockPost.mockResolvedValue({ data: {} });
});

afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  mockGet.mockReset(); mockPut.mockReset(); mockPost.mockReset();
  document.body.innerHTML = "";
});

test("4d: kunci bertanggal berlencana 'Ikut tanggal dokumen'; kunci biasa tidak", async () => {
  await mount(kartu(PPN));
  const lencana = q("cfg-bertanggal-badge-tax.ppn_rate");
  expect(lencana.textContent).toContain("Ikut tanggal dokumen");
  expect(lencana.getAttribute("title")).toBe(KETERANGAN_BERTANGGAL);
  expect(KETERANGAN_BERTANGGAL).toContain("tetap memakai nilai lama");
  await mount(kartu(OPNAME));
  expect(q(`cfg-bertanggal-badge-${KUNCI}`)).toBeNull();
});

test("4e: ringkasan per lokasi dan teks cakupan", async () => {
  lapisan = { rows: [{ scope_id: "ent_ksc|site_l", scope_label: "Soreang · PT KSC", value: 3 }], total: 1 };
  expect(lapisanKhusus(OPNAME)).toBe("location");
  expect(SCOPE_CAN.location).toBe("Satu lokasi di PT");
  expect(scopeText("location", "ent_ksc|site_l", "Soreang · PT KSC")).toBe("Lokasi: Soreang · PT KSC");
  expect(lokasiScopeId("ent_ksc", "site_l")).toBe("ent_ksc|site_l");
  expect(lokasiScopeId("all", "site_l")).toBe("");
  await mount(kartu(OPNAME));
  expect(mockGet).toHaveBeenCalledWith("/api/config/layers", { params: { key: KUNCI, scope_type: "location" } });
  expect(q(`cfg-scoped-${KUNCI}`).textContent).toContain("Bisa dibedakan per lokasi");
  await click(q(`cfg-scoped-count-${KUNCI}`));
  expect(q(`cfg-scoped-list-${KUNCI}`).textContent).toContain("Soreang · PT KSC: 3 hari");
  expect(document.body.textContent).not.toContain("site_l");
});

test("4e: panel lokasi — pilih lokasi, simpan lapisan lokasi, kembali ikut aturan PT", async () => {
  await mount(kartu(OPNAME));
  expect(q(`cfg-loc-${KUNCI}-closed`).textContent).toContain("Bisa dibedakan per lokasi di dalam satu PT.");
  await click(q(`cfg-loc-${KUNCI}-open`));
  await pilih(q(`cfg-loc-${KUNCI}-site`), "site_l");
  expect(mockGet).toHaveBeenCalledWith("/api/config/effective", { params: {
    scope: "location", entity_id: "ent_ksc", location_id: "site_l", q: KUNCI } });
  expect(q(`scoped-${KUNCI}-status`).textContent).toBe("Mengikuti aturan PT KSC: 7 hari");

  efektif = [{ ...OPNAME, layer_value: 3, inherited_value: 7 }];
  await click(q(`scoped-${KUNCI}-edit`));
  await type(q(`scoped-${KUNCI}-input`), "3");
  await click(q(`scoped-${KUNCI}-save`));
  expect(mockPut).toHaveBeenCalledWith("/api/config/values", { items: [
    { key: KUNCI, value: 3, scope_type: "location", scope_id: "ent_ksc|site_l", reason: "", dilihat: null }] });
  expect(q(`scoped-${KUNCI}-status`).textContent).toBe("Khusus lokasi ini: 3 hari (aturan PT KSC: 7 hari)");
  expect(q(`cfg-loc-${KUNCI}-ok`).textContent).toContain("Aturan khusus tersimpan.");

  efektif = [{ ...OPNAME, layer_value: null, inherited_value: 7 }];
  await click(q(`scoped-${KUNCI}-clear`));
  expect(q(`scoped-${KUNCI}-clear-confirm-message`).textContent)
    .toBe("Soreang · PT KSC akan kembali mengikuti aturan PT.");
  await click(q(`scoped-${KUNCI}-clear-confirm-confirm`));
  expect(mockPost).toHaveBeenCalledWith("/api/config/values/clear",
    { key: KUNCI, scope_type: "location", scope_id: "ent_ksc|site_l", reason: "Kembali ikut aturan PT", dilihat: 3 });
  expect(q(`scoped-${KUNCI}-status`).textContent).toBe("Mengikuti aturan PT KSC: 7 hari");
});

test("4e: tanpa PT terpilih (Semua PT) panel meminta pilih satu PT dulu", async () => {
  await mount(kartu(OPNAME, { scopeType: "global", scopeId: "", scopeLabel: "" }));
  await click(q(`cfg-loc-${KUNCI}-open`));
  expect(q(`cfg-loc-${KUNCI}-need-entity`).textContent).toContain("Pilih “Satu PT”");
  expect(q(`cfg-loc-${KUNCI}-site`)).toBeNull();
  expect(mockGet).not.toHaveBeenCalledWith("/api/config/effective", expect.anything());
});
