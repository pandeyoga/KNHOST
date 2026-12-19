// RFID-C — layar "Perangkat handheld (C5)": status dari umur detak, profil radio ERP vs alat, QR sekali tampil,
// ganti kunci, cabut (alasan), aktifkan kembali (butuh QR baru), izin per aksi (bukan nama peran).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import HandheldDevicesPanel from "../HandheldDevicesPanel";
import { ViewPresetProvider } from "../../../context/ViewPresetContext";
import {
  apiBaseUrl, baseUrlError, fmtAgo, lastBatchText, profileInfo, qrSummary, registerErrors, scopeText, statusOf,
} from "../handheldDevices";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockReason = jest.fn();
const mockConfirm = jest.fn();
const mockQr = jest.fn();
let mockIzin = { configure: true, revoke: true };
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } } },
  API: "/api",
  BACKEND_URL: "",
  setLocationScope: () => {},
}));
jest.mock("../../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../config/roles", () => ({
  ...jest.requireActual("../../../config/roles"),
  canCurrent: (modul, aksi) => (modul === "rfid_device" ? !!mockIzin[aksi] : true),
}));
jest.mock("../../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: (...a) => mockConfirm(...a),
  askReason: (...a) => mockReason(...a),
  REASON_MIN_LENGTH: 5,
}));
jest.mock("qrcode", () => ({ __esModule: true, default: { toDataURL: (...a) => mockQr(...a) } }));
jest.mock("../../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange?.(e.target.value)}>
    <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const KUNCI = "dk_0123456789abcdef0123456789abcdef";
const QR_TEXT = JSON.stringify({ kn: "c72", v: 1, url: "https://erp.uji.id", device_id: "hh1", code: "C5-01", key: KUNCI });
const ok = (data) => Promise.resolve({ data, headers: {} });
const ALAT = (extra = {}) => ({
  id: "hh1", code: "C5-01", name: "C5 Woven 1", type: "handheld", enabled: true, has_api_key: true, status: "online",
  warehouse_id: "wh1", warehouse_name: "Gudang Woven", site_name: "Rancamalang", scope_level: "site",
  last_heartbeat: "2026-12-20T10:41:00+07:00", heartbeat_age_sec: 12, app_version: "0.4.0",
  profile_version: "a1b2c3d4e5f60718", profile_seen: { version: "a1b2c3d4e5f60718", at: "2026-12-20T10:42:00+07:00" },
  operator: { user_name: "Sari", started_at: "2026-12-20T08:02:00+07:00" },
  last_batch: { at: "2026-12-20T10:41:00+07:00", kind: "outbound_so", kind_label: "Keluar · SO", range_preset: "near",
    power_dbm: 8, reads_count: 12 },
  ...extra,
});
let daftar = [ALAT()];
let mounted = [];
const flush = async (n = 12) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); }); await flush();
  mounted.push({ host, root }); return host;
}
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };
async function ketik(id, nilai) {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function pilih(id, nilai) {
  const el = q(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
}
const kirim = async (testId) => {   // tombol submit FormModal → submit <form>
  await act(async () => { q(testId).closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  await flush();
};
const panel = (props = {}) => mount(<HandheldDevicesPanel whId="" warehouses={[{ id: "wh1", name: "Gudang Woven" }]} {...props} />);

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset(); mockReason.mockReset(); mockConfirm.mockReset(); mockQr.mockReset();
  mockIzin = { configure: true, revoke: true };
  daftar = [ALAT()];
  mockQr.mockResolvedValue("data:image/png;base64,UVI=");
  mockGet.mockImplementation((url) => (url === "/api/handheld/devices"
    ? ok({ devices: daftar, stale_after_sec: 300, server_time: "2026-12-20T10:41:12+07:00" }) : ok({})));
  Element.prototype.scrollIntoView = jest.fn();
});
afterEach(async () => {
  for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); }
  mounted = [];
  jest.useRealTimers();
});

describe("logika murni", () => {
  test("status dari umur detak: tersambung → tidak melapor saat waktu berjalan; dicabut/nonaktif/tanpa kunci/belum pernah", () => {
    const d = ALAT();
    expect(statusOf(d, { fetchedAt: 1000, now: 1000 })).toMatchObject({ code: "online", label: "Tersambung · 12 dtk lalu" });
    // 290 dtk di layar sesudah dimuat → umur 302 dtk > ambang 300 → tidak melapor (label tersimpan tetap "online").
    expect(statusOf(d, { fetchedAt: 1000, now: 291000 })).toMatchObject({ code: "offline", label: "Tidak melapor · 5 mnt lalu" });
    expect(statusOf(d, { fetchedAt: 0, now: 0, staleAfterSec: 10 }).code).toBe("offline");
    expect(statusOf({ ...d, heartbeat_age_sec: null, last_heartbeat: null }).code).toBe("never");
    expect(statusOf({ ...d, enabled: false, revoked_at: "x" }).code).toBe("revoked");
    expect(statusOf({ ...d, enabled: false }).code).toBe("disabled");
    expect(statusOf({ ...d, has_api_key: false }).code).toBe("no_key");
    expect([fmtAgo(59), fmtAgo(3600 * 3), fmtAgo(86400 * 2)]).toEqual(["59 dtk lalu", "3 jam lalu", "2 hari lalu"]);
  });

  test("profil ERP vs alat, batch, jangkauan, alamat server, QR tanpa kunci", () => {
    expect(profileInfo(ALAT())).toMatchObject({ state: "same", erp: "a1b2c3", device: "a1b2c3" });
    expect(profileInfo(ALAT({ profile_seen: { version: "9f8e7d6c5b4a3921" } }))).toMatchObject({ state: "different", device: "9f8e7d" });
    expect(profileInfo(ALAT({ profile_seen: null }))).toMatchObject({ state: "unreported", text: "belum dilaporkan" });
    expect(lastBatchText(ALAT().last_batch)).toBe("Keluar · SO · Dekat 8 dBm · 12 bacaan");
    expect(lastBatchText({ kind_label: "Stock Opname RFID" })).toBe("Stock Opname RFID");
    expect(scopeText(ALAT())).toBe("semua gudang di area Rancamalang");
    expect(scopeText(ALAT({ scope_level: "warehouse" }))).toBe("gudang ini saja");
    expect(apiBaseUrl("https://api.erp.id/", "https://erp.id")).toBe("https://api.erp.id");
    expect(apiBaseUrl("", "https://erp.id/")).toBe("https://erp.id");
    expect(apiBaseUrl("/erp", "http://192.168.1.5:3000")).toBe("http://192.168.1.5:3000/erp");
    expect(baseUrlError("erp.id")).not.toBe("");
    expect(baseUrlError("http://192.168.1.10:8001")).toBe("");
    expect(registerErrors({ name: " ", warehouse_id: "", base_url: "https://erp.id" })).toEqual(
      { name: "Nama wajib diisi.", warehouse_id: "Pilih gudang." });
    const s = qrSummary(QR_TEXT);
    expect(s).toEqual({ url: "https://erp.uji.id", code: "C5-01" });
    expect(JSON.stringify(s)).not.toContain(KUNCI);
  });
});

describe("daftar C5", () => {
  test("baris: kode, gudang & area, status, operator, versi aplikasi, batch terakhir, profil radio", async () => {
    await panel();
    expect(mockGet).toHaveBeenCalledWith("/api/handheld/devices", { params: {} });
    expect(q("hh-wh-hh1").textContent).toContain("Gudang Woven");
    expect(q("hh-wh-hh1").textContent).toContain("semua gudang di area Rancamalang");
    expect(q("hh-status-hh1").textContent).toContain("Tersambung · 12 dtk lalu");
    expect(q("hh-operator-hh1").textContent).toContain("Sari");
    expect(q("hh-app-hh1").textContent).toBe("0.4.0");
    expect(q("hh-batch-hh1").textContent).toContain("Keluar · SO · Dekat 8 dBm · 12 bacaan");
    expect(q("hh-profile-hh1").textContent).toContain("a1b2c3 / a1b2c3");
    expect(q("hh-profile-state-hh1").textContent).toContain("sama dengan ERP");
  });

  test("tanpa laporan alat: versi aplikasi & profil 'belum dilaporkan', belum pernah tersambung", async () => {
    daftar = [ALAT({ heartbeat_age_sec: null, last_heartbeat: null, app_version: null, profile_seen: null, operator: null,
      last_batch: null })];
    await panel();
    expect(q("hh-status-hh1").textContent).toContain("Belum pernah tersambung");
    expect(q("hh-app-hh1").textContent).toBe("belum dilaporkan");
    expect(q("hh-profile-hh1").textContent).toContain("/ belum dilaporkan");
    expect(q("hh-batch-hh1").textContent).toContain("belum ada batch");
  });

  test("status berubah sendiri menjadi 'Tidak melapor' saat alat diam melewati ambang (tanpa muat ulang)", async () => {
    jest.useFakeTimers();
    daftar = [ALAT({ heartbeat_age_sec: 290 })];
    await panel();
    expect(q("hh-status-hh1").textContent).toContain("Tersambung · 4 mnt lalu");
    await act(async () => { jest.advanceTimersByTime(15000); }); await flush();
    expect(q("hh-status-hh1").textContent).toContain("Tidak melapor · 5 mnt lalu");
    expect(mockGet).toHaveBeenCalledTimes(1);   // umur dihitung di layar; daftar belum dimuat ulang (60 dtk)
  });

  test("saringan gudang dari layar induk dikirim ke server", async () => {
    await panel({ whId: "wh1" });
    expect(mockGet).toHaveBeenCalledWith("/api/handheld/devices", { params: { warehouse_id: "wh1" } });
  });

  test("alias 'Perangkat handheld' menggulir ke bagian ini", async () => {
    await mount(<ViewPresetProvider preset={{ view: "settings-devices", tab: "rfid", section: "handheld", nonce: 1 }}>
      <HandheldDevicesPanel warehouses={[]} />
    </ViewPresetProvider>);
    await act(async () => { await new Promise((r) => setTimeout(r, 80)); });
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
  });
});

describe("daftarkan → QR sekali tampil", () => {
  const JAWAB = { device: { id: "hh9", code: "C5-09" }, api_key: KUNCI, shown_once: true,
    provisioning: { qr_text: QR_TEXT.replace("C5-01", "C5-09"), url_note: "" } };

  test("isian → POST /handheld/devices; QR dari qr_text; kunci tersembunyi sampai diminta; ditutup = hilang", async () => {
    mockPost.mockResolvedValue({ data: JAWAB });
    await panel();
    await klik("hh-register-open");
    expect(q("hh-reg-url").value).toBe("http://localhost");   // asal API = asal halaman (BACKEND_URL kosong)
    await ketik("hh-reg-name", "C5 Woven 9");
    await ketik("hh-reg-code", "C5-09");
    await pilih("hh-reg-wh", "wh1");
    await pilih("hh-reg-scope", "warehouse");
    await ketik("hh-reg-url", "https://erp.uji.id");
    await kirim("hh-register-submit");
    expect(mockPost).toHaveBeenCalledWith("/api/handheld/devices", { name: "C5 Woven 9", code: "C5-09", warehouse_id: "wh1",
      scope_level: "warehouse", base_url: "https://erp.uji.id" });
    expect(mockQr).toHaveBeenCalledWith(JAWAB.provisioning.qr_text, expect.any(Object));
    expect(q("handheld-qr-img").getAttribute("src")).toBe("data:image/png;base64,UVI=");
    expect(q("handheld-qr-url").textContent).toBe("https://erp.uji.id");
    expect(q("handheld-qr-code").textContent).toBe("C5-09");
    expect(q("handheld-qr-warning").textContent).toContain("Tampil sekali");
    expect(q("handheld-qr-warning").textContent).toContain("jangan difoto");
    expect(document.body.textContent).not.toContain(KUNCI);
    await klik("handheld-qr-show-key");
    expect(q("handheld-qr-key").textContent).toBe(KUNCI);
    await klik("handheld-qr-done");
    expect(q("handheld-qr")).toBeNull();
    expect(document.body.innerHTML).not.toContain(KUNCI);
    expect(document.body.innerHTML).not.toContain("UVI=");
  });

  test("alamat server salah / nama kosong → galat di layar, tanpa POST", async () => {
    await panel();
    await klik("hh-register-open");
    await ketik("hh-reg-url", "erp.uji.id");
    expect(q("hh-reg-url-err").textContent).toContain("http://");
    await kirim("hh-register-submit");
    expect(mockPost).not.toHaveBeenCalled();
    expect(q("hh-reg-name-err").textContent).toContain("Nama wajib");
    expect(q("hh-reg-wh-err").textContent).toContain("Pilih gudang");
  });
});

describe("ganti kunci, cabut, aktifkan kembali", () => {
  test("Ganti kunci & QR → POST rotate-key dengan alamat server → QR baru", async () => {
    mockPost.mockResolvedValue({ data: { device: { id: "hh1", code: "C5-01" }, api_key: KUNCI, provisioning: { qr_text: QR_TEXT } } });
    await panel();
    await klik("hh-rotate-hh1");
    await ketik("hh-rotate-url", "http://192.168.1.10:8001");
    await kirim("hh-rotate-submit");
    expect(mockPost).toHaveBeenCalledWith("/api/handheld/devices/hh1/rotate-key", null,
      { params: { base_url: "http://192.168.1.10:8001" } });
    expect(q("handheld-qr-code").textContent).toBe("C5-01");
  });

  test("Cabut: alasan dari dialog (min 5 huruf) → POST revoke; batal → tanpa POST", async () => {
    mockPost.mockResolvedValue({ data: {} });
    await panel();
    mockReason.mockResolvedValueOnce(null);
    await klik("hh-revoke-hh1");
    expect(mockPost).not.toHaveBeenCalled();
    mockReason.mockResolvedValueOnce(" unit hilang ");
    await klik("hh-revoke-hh1");
    expect(mockReason.mock.calls[1][0]).toMatchObject({ reasonMinLength: 5, danger: true });
    expect(mockReason.mock.calls[1][0].message).toContain("kuncinya dibuang");
    expect(mockPost).toHaveBeenCalledWith("/api/handheld/devices/hh1/revoke", { reason: "unit hilang" });
  });

  test("perangkat dicabut: alasan tampil; Aktifkan kembali → kunci dibuang → langsung tawarkan QR baru", async () => {
    daftar = [ALAT({ enabled: false, has_api_key: false, revoked_at: "2026-12-18T09:00:00+07:00", revoked_reason: "unit hilang",
      revoked_by: "Admin", operator: null })];
    mockConfirm.mockResolvedValue(true);
    mockPost.mockResolvedValue({ data: { id: "hh1", code: "C5-01", enabled: true, needs_new_key: true } });
    await panel();
    expect(q("hh-status-hh1").textContent).toContain("Dicabut");
    expect(q("hh-revoked-hh1").textContent).toContain("unit hilang");
    expect(q("hh-revoke-hh1")).toBeNull();
    expect(q("hh-rotate-hh1")).toBeNull();
    await klik("hh-enable-hh1");
    expect(mockConfirm.mock.calls[0][0].message).toContain("buat QR baru");
    expect(mockPost).toHaveBeenCalledWith("/api/handheld/devices/hh1/enable");
    expect(q("hh-rotate-after-enable")).not.toBeNull();
  });
});

describe("izin per aksi", () => {
  test("tanpa rfid_device.configure: tidak ada Daftarkan/Ganti kunci/Radio; Cabut tetap bila punya rfid_device.revoke", async () => {
    mockIzin = { configure: false, revoke: true };
    await panel();
    expect(q("hh-register-open")).toBeNull();
    expect(q("hh-rotate-hh1")).toBeNull();
    expect(q("rfid-radio-hh1")).toBeNull();
    expect(q("hh-revoke-hh1")).not.toBeNull();
  });

  test("hanya lihat: daftar tampil tanpa tombol aksi", async () => {
    mockIzin = { configure: false, revoke: false };
    await panel();
    expect(q("hh-row-hh1")).not.toBeNull();
    expect(q("hh-revoke-hh1")).toBeNull();
    expect(q("hh-enable-hh1")).toBeNull();
  });
});
