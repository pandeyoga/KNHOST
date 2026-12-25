// DS-T21 — layar "Radio C5" (spec §14): modal profil radio per jenis tugas + hasil cek muat (bacaan dikeluarkan).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import HandheldRadioModal from "../HandheldRadioModal";
import RfidDevicesView from "../RfidDevicesView";
import LoadingCheckPanel from "../../wms/LoadingCheckPanel";

const mockGet = jest.fn();
const mockPut = jest.fn();
let mockBoleh = true;
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), put: (...a) => mockPut(...a), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } } },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../config/roles", () => ({
  ...jest.requireActual("../../../config/roles"),
  canCurrent: (modul, aksi) => (modul === "rfid_device" && aksi === "configure" ? mockBoleh : true),
}));
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)}>
    <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ok = (data) => Promise.resolve({ data, headers: {} });
const HH = { id: "hh1", code: "C5-01", name: "C5 Gudang", type: "handheld", enabled: true, status: "online",
  profile_overrides: { trigger: { mode: "hold" }, rfid: { power_dbm: 18 } } };
let mounted = [];
const flush = async (n = 10) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); }); await flush();
  mounted.push({ host, root }); return host;
}
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
async function ketik(id, nilai) {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
beforeEach(() => {
  mockGet.mockReset(); mockPut.mockReset(); mockBoleh = true;
  mockPut.mockResolvedValue({ data: {} });
  mockGet.mockImplementation((url) => {
    if (url === "/api/warehouses") return ok([]);
    if (url === "/api/handheld/devices") return ok({ devices: [HH] });
    if (url === "/api/rfid/devices") return ok({ devices: [{ id: "hh1", code: "C5-01", name: "C5", type: "handheld", enabled: true, status: "online" }] });
    if (url.startsWith("/api/outbound/so/")) return ok({ open_session: null, last_result: {
      result: "blocked", matched: 2, expected: 3, missing: ["x"], extra: [],
      scan_ranges: [{ preset: "normal", power_dbm: 10, at: "2026-12-09T10:00:00+07:00", by: "Budi" }],
      excluded_reads: [{ epc: "E1", roll_no: "R-77", rssi: -50, reason: "nearby", note: "", by: "Budi", at: "2026-12-09T10:01:00+07:00" },
        { epc: "E4", roll_no: "R-78", rssi: -48, reason: "removed", note: "", by: "Budi", at: "2026-12-09T10:02:00+07:00" }],
      nearby_reads: [{ epc: "E2", rssi: -75 }, { epc: "E3", rssi: -80 }] } });
    return ok({});
  });
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
});

describe("Modal Radio C5", () => {
  const buka = () => mount(<HandheldRadioModal device={HH} open onClose={() => {}} onSaved={() => {}} />);

  test("memuat profil, mengubah outbound_so.normal ke 12 → PUT berisi nilai itu; kunci lain tetap", async () => {
    await buka();
    expect(q("radio-outbound_so-normal").value).toBe("10");
    expect(q("radio-outbound_so-strong").value).toBe("-60");
    expect(q("handheld-radio-help").textContent).toContain("Turun 6 dBm kira-kira separuh jarak");
    await ketik("radio-outbound_so-normal", "12");
    await act(async () => { q("handheld-radio-save").click(); }); await flush();
    expect(mockPut).toHaveBeenCalledTimes(1);
    const [url, body] = mockPut.mock.calls[0];
    expect(url).toBe("/api/handheld/devices/hh1/profile");
    expect(body.profile.rfid.range.outbound_so.normal).toBe(12);
    expect(body.profile.rfid.range.outbound_so.strong_rssi_dbm).toBe(-60);
    expect(body.profile.rfid.power_dbm).toBe(18);          // kunci tak dikenal layar ini tetap
    expect(body.profile.trigger).toEqual({ mode: "hold" });
  });

  test("tanpa `profile` dari server: preset bawaan per jenis tugas mengikuti spec §14", async () => {
    mockGet.mockImplementation((url) => (url === "/api/handheld/devices"
      ? ok({ devices: [{ id: "hh1", code: "C5-01", type: "handheld" }] }) : ok({})));
    await buka();
    const bawaan = (k) => q(`radio-${k}-default`).value;
    expect([bawaan("default"), bawaan("outbound_so"), bawaan("outbound_sample"), bawaan("cycle_count")])
      .toEqual(["normal", "near", "near", "far"]);
    expect(q("radio-default-far").value).toBe("30");
    expect(q("radio-cycle_count-far").value).toBe("30");
    expect(q("radio-outbound_sample-strong").value).toBe("-60");
    // GRG-T6 — cek muat kirim makloon = baris muat (8/10/14, Dekat, −60 dBm), sama dengan cek muat SO (K-RFID-13).
    expect([bawaan("outbound_makloon"), q("radio-outbound_makloon-normal").value]).toEqual(["near", "10"]);
    expect(q("radio-outbound_makloon-strong").value).toBe("-60");
    expect(q("radio-locate-power").value).toBe("30");
    expect(q("radio-locate-hold").value).toBe("3000");
  });

  test("nilai di luar 5–30 ditolak di layar dengan pesan, tanpa PUT", async () => {
    await buka();
    await ketik("radio-outbound_so-normal", "31");
    expect(q("radio-outbound_so-normal-err").textContent).toContain("5–30");
    await act(async () => { q("handheld-radio-save").click(); }); await flush();
    expect(mockPut).not.toHaveBeenCalled();
  });

  test("ambang sinyal kuat & jeda tahan dibatasi", async () => {
    await buka();
    await ketik("radio-outbound_so-strong", "-20");
    await ketik("radio-locate-hold", "100");
    expect(q("radio-outbound_so-strong-err")).not.toBeNull();
    expect(q("radio-locate-hold-err").textContent).toContain("500");
    await act(async () => { q("handheld-radio-save").click(); }); await flush();
    expect(mockPut).not.toHaveBeenCalled();
  });
});

describe("Tombol Radio di daftar perangkat", () => {
  test("terlihat untuk izin rfid_device.configure", async () => {
    await mount(<RfidDevicesView currentUser={{ role: "admin" }} embedded />);
    expect(q("rfid-radio-hh1")).not.toBeNull();
  });
  test("tidak terlihat tanpa izin", async () => {
    mockBoleh = false;
    await mount(<RfidDevicesView currentUser={{ role: "admin" }} embedded />);
    expect(q("rfid-radio-hh1")).toBeNull();
  });
});

describe("Hasil cek muat", () => {
  test("menampilkan jangkauan, alasan 'Roll di sekitar, tidak dimuat', dan jumlah roll di sekitar", async () => {
    await mount(<LoadingCheckPanel orderId="so1" soNumber="SO-1" />);
    expect(q("lc-radio-range").textContent).toContain("Normal · 10 dBm");
    expect(q("lc-radio-excluded").textContent).toContain("Dikeluarkan petugas (2)");
    expect(q("lc-radio-excluded-list")).toBeNull();   // DS-FR3 (I2) — rincian saat diperluas
    await act(async () => { q("lc-radio-excluded-toggle").click(); });
    expect(q("lc-radio-excluded").textContent).toContain("R-77");
    expect(q("lc-radio-excluded").textContent).toContain("Bacaan nyasar — roll di sekitar, tidak dimuat");
    expect(q("lc-radio-excluded").textContent).toContain("Sudah dikeluarkan dari truk");
    expect(q("lc-radio-excluded").textContent).toContain("Budi");
    expect(q("lc-radio-nearby").textContent).toContain("2 roll di sekitar");
  });

  // DS-FR3 (ulasan akhir I2) — hasil tersimpan yang menentukan boleh kirim menyebut pengecualian operator C5.
  const BERSIH = (extra = {}) => ({ open_session: null, by_warehouse: [
    { warehouse_id: "wh1", result: "clean", matched: 3, expected: 3, excluded_count: 1, nearby_count: 2 },
    { warehouse_id: "wh2", result: "with_issues", matched: 1, expected: 2, excluded_count: 0, nearby_count: 0 }],
  last_result: { result: "clean", matched: 3, expected: 3, missing: [], extra: [], excluded_count: 1, nearby_count: 2,
    excluded: [{ epc: "E9", roll_no: "R-90", reason: "removed", note: "", by: "Budi", at: "2026-12-09T10:05:00+07:00",
      device_name: "C5 Gudang A" }], scan_ranges: [], excluded_reads: [], nearby_reads: [], ...extra } });
  const muat = (data) => mockGet.mockImplementation((url) => (url.startsWith("/api/outbound/so/") ? ok(data) : ok({})));

  test("Cocok, N dikeluarkan petugas; rincian (roll, alasan, siapa, kapan, alat) saat diklik; by_warehouse", async () => {
    muat(BERSIH());
    await mount(<LoadingCheckPanel orderId="so1" soNumber="SO-1" warehouseId="wh1" />);
    expect(q("lc-last-result").textContent).toMatch(/^Cocok3 dari 3 roll.*1 bacaan dikeluarkan petugas$/);
    expect(q("lc-radio-excluded-list")).toBeNull();
    await act(async () => { q("lc-last-excluded").click(); });
    const rincian = q("lc-radio-excluded-list").textContent;
    for (const t of ["R-90", "Sudah dikeluarkan dari truk", "Budi", "C5 Gudang A"]) expect(rincian).toContain(t);
    expect(q("lc-last-excluded").getAttribute("aria-expanded")).toBe("true");
    expect(q("lc-radio-nearby").textContent).toContain("2 roll di sekitar");
    expect(q("lc-by-warehouse").textContent).toContain("1 dari 2 gudang sudah cocok, 1 bacaan dikeluarkan petugas");
  });

  test("hasil bersih tanpa pengecualian: teks lama, tanpa tombol rincian", async () => {
    muat(BERSIH({ excluded_count: 0, nearby_count: 0, excluded: [] }));
    await mount(<LoadingCheckPanel orderId="so1" soNumber="SO-1" warehouseId="wh1" />);
    expect(q("lc-last-result").textContent).toContain("Cocok3 dari 3 roll");
    expect(q("lc-last-excluded")).toBeNull();
    expect(q("lc-last-rejected")).toBeNull();
    expect(q("lc-radio")).toBeNull();
  });

  // DS-FR4 (K-RFID-12) — pengecualian yang ditolak ERP dihitung roll asing → TIDAK BERSIH, dengan rincian.
  const DITOLAK = { epc: "E7", roll_no: "R-70", reason: "other", note: "", error: "Alasan 'Lainnya' wajib disertai catatan.",
    by: "Budi", at: "2026-12-09T10:07:00+07:00", device_name: "C5 Gudang A" };
  test("Belum cocok, N pengecualian tidak diterima; rincian (roll, alasan, galat, siapa, alat) saat diklik; by_warehouse", async () => {
    muat({ ...BERSIH({ result: "with_issues", extra: ["E7"], excluded_count: 0, excluded: [], nearby_count: 0,
      rejected_exclusion_count: 1, rejected_exclusions: [DITOLAK] }),
    by_warehouse: [{ warehouse_id: "wh1", result: "with_issues", rejected_exclusion_count: 1 },
      { warehouse_id: "wh2", result: "clean", rejected_exclusion_count: 0 }] });
    await mount(<LoadingCheckPanel orderId="so1" soNumber="SO-1" warehouseId="wh1" />);
    const kepala = q("lc-last-result").textContent;
    expect(kepala).toMatch(/^Belum cocok.*1 pengecualian tidak diterima$/);
    expect(kepala).toContain("lebih 1");
    expect(kepala).toContain("belum boleh dikirim");
    expect(q("lc-radio-rejected-list")).toBeNull();
    await act(async () => { q("lc-last-rejected").click(); });
    expect(q("lc-last-rejected").getAttribute("aria-expanded")).toBe("true");
    const rincian = q("lc-radio-rejected-list").textContent;
    for (const t of ["R-70", "Lainnya", "wajib disertai catatan", "Budi", "C5 Gudang A"]) expect(rincian).toContain(t);
    expect(q("lc-radio-rejected").textContent).toContain("Pengecualian tidak diterima (1)");
    expect(q("lc-radio-excluded")).toBeNull();
    expect(q("lc-by-warehouse").textContent).toContain("1 dari 2 gudang sudah cocok, 1 pengecualian tidak diterima");
  });

  test("sesi terbuka: pengecualian yang ditolak ERP tampil (dihitung roll asing saat Selesaikan)", async () => {
    muat({ open_session: { id: "rvs1", matched_count: 1, expected_count: 1, expected: [], scan_log: [],
      rejected_exclusions: [DITOLAK], scan_ranges: [], excluded_reads: [], nearby_reads: [] }, last_result: null, by_warehouse: [] });
    await mount(<LoadingCheckPanel orderId="so1" soNumber="SO-1" warehouseId="wh1" />);
    expect(q("lc-radio-rejected").textContent).toContain("Pengecualian tidak diterima (1)");
    expect(q("lc-radio-rejected").textContent).toContain("dihitung roll asing");
    await act(async () => { q("lc-radio-rejected-toggle").click(); });
    expect(q("lc-radio-rejected-list").textContent).toContain("R-70");
  });
});
