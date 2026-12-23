// RFID-D — form "Pengaturan reader" U300: logika murni (EIRP, batas otomatis, peringatan), seksi "Radio & antena"
// (diterbitkan vs nilai aktual dari alat), alur ubah → pratinjau → terbit, unggah JSON lewat pratinjau (bukan PUT).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import U300RadioForm from "../U300RadioForm";
import U300RadioStatus from "../U300RadioStatus";
import U300Operations from "../U300Operations";
import {
  derivedCap, eirp, localReview, regionOptions, stateFromForm, toPayload, validateState,
} from "../u300RadioProfile";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPut = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: (...a) => mockPut(...a), patch: jest.fn(),
    delete: jest.fn(), defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } } },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)}>
    <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const LIMITS = {
  owner_max_dbm: 30, safe_cap_dbm: 16, eirp_hint_dbm: 26, default_gain_dbi: 12, default_cable_loss_db: 2,
  gain_range: [0, 20], loss_range: [0, 20], reason_min: 10, proven_region: 63,
  regions: [{ code: 63, label: "Indonesia 920–923 MHz (terbukti uji meja)", proven: true },
    { code: 2, label: "Kode SDK 0x02 — China 920–925 MHz", proven: false }],
};
const FORM = {
  supported: true, config_version: "GATE-r1", logical_gate_id: "G1", direction: "out", commissioned: true,
  radio_apply: true, legacy_04: false,
  region_code: 63, max_conducted_dbm: 16, max_conducted_source: "bawaan", antenna_gain_dbi: 12, cable_loss_db: 2,
  antenna_connect_check: "block", builtin_action: "block",
  gen2: { query_session: 0, query_target: 0, start_q: null },
  photo_eye: { enabled: false, a: "GPI1", b: "GPI2", active_state: 1 },
  indicators: { enabled: false, green_output: 1, yellow_output: 2, red_output: 3, buzzer_output: 4 },
  ports: [{ port: "1", enabled: true, dbm: 15, position: "atas" }, { port: "2", enabled: true, dbm: 15, position: "kiri" },
    { port: "3", enabled: true, dbm: 15, position: "kanan" }, { port: "4", enabled: false, dbm: null, position: "lainnya" }],
};
const REVIEW = { errors: [], warnings: [], needs_reason: false, max_conducted_dbm: 16, antenna_gain_dbi: 12, cable_loss_db: 2,
  ports: ["1", "2", "3"].map((p) => ({ port: p, dbm: 15, eirp_dbm: 25, above_safe: false, above_hint: false })) };
const readback = (state, extra = {}) => ({
  state, published_version: "GATE-r2", agent_version: state === "pending" ? "GATE-r1" : "GATE-r2",
  reported_at: "2026-12-20T03:00:00Z", radio_state: "ready", mismatches: [], power_cap: 16,
  region: { requested: 63, requested_label: "Indonesia 920–923 MHz · kode 63", installed: 63,
    installed_label: "Indonesia 920–923 MHz · kode 63", match: state === "ok" ? true : null },
  ports: ["1", "2", "3"].map((p) => ({ port: p, requested: 15, wanted: 15, installed: 15, ok: true, connected: true,
    match: state === "ok" ? true : null })),
  ...extra,
});
const RADIO = { form: FORM, review: REVIEW, limits: LIMITS, readback: readback("ok") };

let mounted = [];
const flush = async (n = 10) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); }); await flush();
  mounted.push({ host, root }); return host;
}
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
async function ketik(id, nilai, proto = HTMLInputElement) {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function klik(id) { await act(async () => { q(id).click(); }); await flush(); }
beforeEach(() => { mockGet.mockReset(); mockPost.mockReset(); mockPut.mockReset(); });
afterEach(() => {
  for (const { host, root } of mounted) { act(() => root.unmount()); host.remove(); }
  mounted = [];
});

describe("logika murni", () => {
  test("EIRP = dBm + gain − rugi kabel; batas otomatis tidak mewarisi batas yang pernah dinaikkan", () => {
    expect(eirp(16, 12, 2)).toBe(26);
    expect(eirp(20, 12, 2)).toBe(30);
    expect(eirp(30, 12, 0)).toBe(42);
    expect(derivedCap(16, [15, 15], 16)).toBe(16);
    expect(derivedCap(16, [22], 16)).toBe(22);
    expect(derivedCap(25, [15], 16)).toBe(16);
    expect(derivedCap(14, [12], 16)).toBe(14);
  });
  test("di atas 16 dBm = peringatan EIRP & alasan; di atas 30 = galat isian", () => {
    const s = stateFromForm(FORM);
    s.ports[0].dbm = "20";
    const lr = localReview(s, LIMITS);
    expect(lr.cap).toBe(20);
    expect(lr.needsReason).toBe(true);
    expect(lr.warnings.map((w) => w.code)).toEqual(["POWER_ABOVE_SAFE"]);
    expect(lr.warnings[0].message).toContain("EIRP ≈ 30 dBm");
    expect(validateState(s, LIMITS)).toEqual({});
    s.ports[0].dbm = "31";
    expect(validateState(s, LIMITS)["port.1.dbm"]).toContain("0–30");
    s.ports[0].dbm = "15"; s.region = "2";
    expect(localReview(s, LIMITS).warnings.map((w) => w.code)).toEqual(["REGION_NOT_PROVEN"]);
  });
  test("isian layar → isian server; region di luar tabel tetap tampil berlabel", () => {
    const s = stateFromForm(FORM);
    s.ports[3].enabled = true; s.ports[3].dbm = "12"; s.startQ = "4"; s.session = "";
    const p = toPayload(s);
    expect(p.ports[3]).toEqual({ port: "4", enabled: true, dbm: 12, position: "lainnya" });
    expect(p.gen2).toEqual({ query_session: null, query_target: 0, start_q: 4 });
    expect(p.photo_eye).toEqual({ enabled: false });
    expect(p.antenna_gain_dbi).toBe(12);
    expect(regionOptions(LIMITS, "99").pop().label).toContain("tidak ada di tabel SDK");
  });
});

describe("seksi Radio & antena", () => {
  test("sesuai profil: nilai terpasang per port + lencana", async () => {
    await mount(<U300RadioStatus radio={RADIO} isAdmin onEdit={() => {}} onHistory={() => {}} onUpload={() => {}} />);
    expect(q("u300-radio-state").textContent).toContain("Radio sesuai profil");
    expect(q("u300-radio-row-1-installed").textContent).toBe("15");
    expect(q("u300-radio-row-4").textContent).toContain("tidak");
    expect(q("u300-radio-edit")).not.toBeNull();
  });
  test("menunggu alat mengambil profil & beda: pesan jelas, tanpa tombol ubah untuk pelihat", async () => {
    await mount(<U300RadioStatus radio={{ ...RADIO, readback: readback("pending") }} isAdmin={false} />);
    expect(q("u300-radio-state").textContent).toContain("Menunggu alat mengambil profil");
    expect(q("u300-radio-pending").textContent).toContain("GATE-r1");
    expect(q("u300-radio-edit")).toBeNull();
    expect(q("u300-upload")).toBeNull();
    mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); }); mounted = [];
    const beda = readback("mismatch", { mismatches: [{ item: "power:2", message: "Port 2: diminta 15 dBm, terpasang 14 dBm." }] });
    await mount(<U300RadioStatus radio={{ ...RADIO, readback: beda }} isAdmin={false} />);
    expect(q("u300-radio-state").textContent).toContain("Beda dengan profil");
    expect(q("u300-radio-mismatch").textContent).toContain("terpasang 14 dBm");
  });
});

describe("alur ubah → pratinjau → terbit", () => {
  test("20 dBm: peringatan di layar, pratinjau server, alasan wajib sebelum terbit", async () => {
    const onPublished = jest.fn();
    mockPost.mockImplementation((url) => {
      if (url.endsWith("/radio/preview")) {
        return Promise.resolve({ data: {
          mode: "form", config_version: "GATE-r3-20261220", base_version: "GATE-r2", restored_from: null, needs_reason: true,
          reason_min: 10, changes: { fields: [{ key: "ports.1.dbm", label: "Port 1 daya (dBm)", old: "15", new: "20" }], technical: [] },
          review: { ...REVIEW, needs_reason: true, warnings: [{ code: "POWER_ABOVE_SAFE", message: "Port 1: 20 dBm di atas batas aman 16 dBm — perkiraan 20 dBm + 12 dBi − 2 dB ≈ 30 dBm EIRP" }] },
        } });
      }
      return Promise.resolve({ data: { config_version: "GATE-r3-20261220" } });
    });
    await mount(<U300RadioForm device={{ id: "dev1", name: "Gate A" }} radio={RADIO} baseVersion="GATE-r2"
      source={{ mode: "form" }} open onClose={() => {}} onPublished={onPublished} />);
    await ketik("u300-radio-port-1-dbm", "20");
    expect(q("u300-radio-port-1-eirp").textContent).toContain("≈ 30 dBm");
    expect(q("u300-radio-cap").textContent).toBe("20 dBm");
    expect(q("u300-radio-local-warnings").textContent).toContain("di atas batas aman 16 dBm");
    await klik("u300-radio-preview");
    const [url, body] = mockPost.mock.calls[0];
    expect(url).toBe("/api/rfid/v2/ops/devices/dev1/radio/preview");
    expect(body.base_version).toBe("GATE-r2");
    expect(body.form.ports[0]).toEqual({ port: "1", enabled: true, dbm: 20, position: "atas" });
    expect(q("u300-radio-changes").textContent).toContain("Port 1 daya (dBm)");
    expect(q("u300-radio-version").textContent).toContain("nama ini dipakai saat terbit");
    expect(q("u300-radio-warnings").textContent).toContain("≈ 30 dBm EIRP");
    expect(q("u300-radio-publish").disabled).toBe(true);           // alasan kosong
    await ketik("u300-radio-reason", "pendek", HTMLTextAreaElement);
    expect(q("u300-radio-publish").disabled).toBe(true);           // < 10 huruf
    await ketik("u300-radio-reason", "Uji jangkauan gate lebar 4 m", HTMLTextAreaElement);
    expect(q("u300-radio-publish").disabled).toBe(false);
    await klik("u300-radio-publish");
    const [url2, body2] = mockPost.mock.calls[1];
    expect(url2).toBe("/api/rfid/v2/ops/devices/dev1/radio");
    expect(body2.reason).toBe("Uji jangkauan gate lebar 4 m");
    expect(body2.form.ports[0].dbm).toBe(20);
    expect(body2.form.radio_apply).toBe(true);
    expect(body2.config_version).toBe("GATE-r3-20261220");           // M-8: nama pratinjau = nama terbit
    expect(onPublished).toHaveBeenCalledWith({ config_version: "GATE-r3-20261220" });
  });

  test("galat server (di atas 30 dBm / region di luar tabel) menahan tombol terbit", async () => {
    mockPost.mockResolvedValue({ data: {
      mode: "restore", config_version: "GATE-r4", base_version: "GATE-r3", restored_from: "GATE-r1", needs_reason: true,
      reason_min: 10, changes: { fields: [{ key: "region_code", label: "Region", old: "63", new: "99" }], technical: [] },
      review: { ...REVIEW, errors: [{ code: "REGION_UNKNOWN", message: "Kode region 99 tidak ada di tabel kode SDK reader" }] },
    } });
    await mount(<U300RadioForm device={{ id: "dev1", name: "Gate A" }} radio={RADIO} baseVersion="GATE-r3"
      source={{ mode: "restore", version: "GATE-r1" }} open onClose={() => {}} />);
    expect(mockPost.mock.calls[0][1]).toEqual({ restore: "GATE-r1", base_version: "GATE-r3" });
    expect(q("u300-radio-errors").textContent).toContain("Kode region 99");
    await ketik("u300-radio-reason", "kembali ke profil uji meja", HTMLTextAreaElement);
    expect(q("u300-radio-publish").disabled).toBe(true);
    expect(q("u300-radio-back")).toBeNull();                         // pemulihan: tanpa langkah ubah
  });
});

describe("panel U300: unggah JSON lewat pratinjau", () => {
  test("berkas JSON membuka pratinjau (POST preview), bukan PUT langsung terbit", async () => {
    if (!File.prototype.text) {   // jsdom lama tanpa Blob.text()
      File.prototype.text = function teks() {
        return new Promise((res) => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsText(this); });
      };
    }
    mockGet.mockResolvedValue({ data: { device_id: "dev1", protocol: "v2", config_version: "GATE-r2", config: null,
      radio: { ...RADIO, readback: readback("ok") }, health: [], passages: [], bindings: [], sessions: [] } });
    mockPost.mockResolvedValue({ data: { mode: "config", config_version: "GATE-r3", base_version: "GATE-r2",
      needs_reason: false, reason_min: 10, review: REVIEW,
      changes: { fields: [], technical: [{ path: "logical_gates.0.passage_parameters.tail_ms", old: "—", new: "1800" }] } } });
    await mount(<U300Operations device={{ id: "dev1", name: "Gate A" }} isAdmin />);
    expect(q("u300-radio-card")).not.toBeNull();
    const input = q("u300-upload");
    const file = new File([JSON.stringify({ schema_version: 2, device_id: "dev1" })], "profil.json", { type: "application/json" });
    Object.defineProperty(input, "files", { value: [file] });
    await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
    await flush(20);
    expect(mockPut).not.toHaveBeenCalled();
    const [url, body] = mockPost.mock.calls[0];
    expect(url).toBe("/api/rfid/v2/ops/devices/dev1/radio/preview");
    expect(body).toEqual({ config: { schema_version: 2, device_id: "dev1" }, base_version: "GATE-r2" });
    expect(q("u300-radio-technical").textContent).toContain("tail_ms");
  });
});

describe("perbaikan review A–D (M-5, M-6)", () => {
  test("perubahan berisiko terhadap versi aktif = peringatan (cermin server)", () => {
    const awal = stateFromForm({ ...FORM, radio_apply: false, max_conducted_dbm: 14,
      ports: FORM.ports.map((p) => (p.enabled ? { ...p, dbm: 12 } : p)),
      photo_eye: { enabled: true, a: "GPI1", b: "GPI2", active_state: 1 } });
    const s = { ...awal, ports: awal.ports.map((p) => ({ ...p })) };
    const kode = () => localReview(s, LIMITS, awal).warnings.map((w) => w.code);
    expect(kode()).toEqual([]);
    s.ports[0].dbm = "13";                       // hanya memeriksa + nilai berubah
    expect(kode()).toEqual(["VERIFY_ONLY_CHANGED"]);
    s.apply = true;                              // pindah ke menyetel
    expect(kode()).toEqual(["APPLY_ON"]);
    s.ports[0].dbm = "15";                       // batas sengaja 14 → otomatis 15
    expect(kode()).toEqual(["APPLY_ON", "CAP_RAISED"]);
    s.apply = false; s.ports[0].dbm = "12";
    s.photo = { ...awal.photo, enabled: false };
    expect(kode()).toEqual(["PHOTO_EYE_OFF"]);
    s.photo = { ...awal.photo, active: "0" };
    expect(kode()).toEqual(["SENSOR_CHANGED"]);
    expect(toPayload(s).radio_apply).toBe(false);
  });

  test("profil hanya-memeriksa & profil 0.4: bidang Reader menyetel radio tampil, centang = peringatan", async () => {
    const radio = { ...RADIO, form: { ...FORM, radio_apply: false, legacy_04: true } };
    await mount(<U300RadioForm device={{ id: "dev1", name: "Gate A" }} radio={radio} baseVersion="GATE-r2"
      source={{ mode: "form" }} open onClose={() => {}} />);
    expect(q("u300-radio-apply").checked).toBe(false);
    expect(q("u300-radio-apply-note").textContent).toContain("hanya memeriksa");
    expect(q("u300-radio-legacy-note").textContent).toContain("0.4");
    expect(q("u300-radio-local-warnings")).toBeNull();
    await act(async () => { q("u300-radio-apply").click(); });
    expect(q("u300-radio-local-warnings").textContent).toContain("MENYETEL");
  });
});
