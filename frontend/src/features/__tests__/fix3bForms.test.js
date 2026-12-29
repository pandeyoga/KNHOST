// FIX-3b (audit 9 Nov B2b/B3b) — layar keluar: ambil HP WAJIB pindai roll (ketik qty = jalur darurat + alasan,
// K-B1-05/K-B3b-01), tugas dieskalasi tanpa aksi (STM-OUT-2), cek muat: EPC tempel manual bukan bukti (K-B3b-02) +
// batal sesi (FLW-OUT-6) + reader gate OUT tidak sehat (RFID-12).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { setAccessContext } from "../../config/roles";
import Ambil from "../mobile/gudang/Ambil";
import LoadingCheckPanel from "../wms/LoadingCheckPanel";

jest.mock("../../services/apiClient", () => {
  const fn = { get: jest.fn(), post: jest.fn(), patch: jest.fn() };
  return { __esModule: true, default: fn, API: "/api" };
});
jest.mock("../../utils/offlineQueue", () => ({ ...jest.requireActual("../../utils/offlineQueue"), offlinePost: jest.fn(() => Promise.resolve({ data: {} })) }));
jest.mock("../../hooks/useReceivingMode", () => () => ({ isGrn: () => false, data: {} }));
jest.mock("../../hooks/useDomainEnums", () => () => ({ options: () => [], labelOf: (_k, v) => v }));
const axios = require("../../services/apiClient").default;
const { offlinePost } = require("../../utils/offlineQueue");

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush();
  return host;
}
const typeInto = async (el, v) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
};

const PL = { order_id: "so1", rencana_id: "rk1", warehouse_id: "w1", gudang: "Gudang Woven", order_number: "SO-1", customer_name: "Toko P", status: "belum_diambil", status_label: "Belum diambil", cara: "kirim", jalur: { cara: "transit", transit_nama: "Gudang Transit" },
  roll: { total: 1, diambil: 0, dibawa: 0, tiba: 0 }, barang: [{ task_id: "t2", product_name: "Katun", unit: "yard", qty: 20, diambil: 0 }], bawaan: [], qc: {}, aksi: { bawa: { boleh: false, sebab: "Belum ada roll yang diambil.", roll: 0, roll_ids: [] } },
  rolls: [{ roll_id: "r7", roll_no: "RL-0007", task_id: "t2", product_name: "Katun", panjang: 20, satuan: "yard", bin: "A-01", keadaan: "belum_diambil" }] };
const ambilHp = async (d, izin = ["view", "update"]) => { const user = { role: "warehouse", permissions: { wms: izin } }; setAccessContext(user); axios.get.mockImplementation(() => Promise.resolve({ data: d })); return mount(<Ambil baris={d} user={user} onTutup={() => {}} onBerubah={() => {}} />); };

test("HP Ambil: yang tercatat kode rollnya, bukan jumlah; tanpa roll terambil tidak ada tombol Bawa", async () => {
  offlinePost.mockClear();
  const host = await ambilHp(PL);
  expect(q(host, "hp-ambil-darurat-buka")).toBeNull();           // jumlah tanpa pindai hanya untuk pemegang persetujuan
  expect(q(host, "hp-ambil-bawa")).toBeNull();
  await act(async () => { q(host, "hp-ambil-roll-RL-0007").click(); }); await flush();
  expect(offlinePost.mock.calls[0]).toEqual(["/api/outbound/tasks/t2/scan-pick", null, { params: { roll_id: "RL-0007" }, label: "Ambil roll RL-0007" }]);
});

test("HP Ambil darurat: jumlah + alasan ≥ 5 huruf, terkirim sebagai jalur darurat, lalu isiannya ditutup", async () => {
  axios.post.mockReset(); axios.post.mockResolvedValue({ data: {} });
  const host = await ambilHp(PL, ["view", "update", "approve"]);
  await act(async () => { q(host, "hp-ambil-darurat-buka").click(); });
  await typeInto(q(host, "hp-ambil-darurat-qty"), "5,5");
  expect(q(host, "hp-ambil-darurat-simpan").disabled).toBe(true);
  await typeInto(q(host, "hp-ambil-darurat-alasan"), "label rusak scanner mati");
  expect(q(host, "hp-ambil-darurat-simpan").disabled).toBe(false);
  await act(async () => { q(host, "hp-ambil-darurat-simpan").click(); });
  await flush();
  expect(axios.post.mock.calls[0]).toEqual(["/api/outbound/tasks/t2/scan-pick", null, { params: { actual_qty: 5.5, reason: "label rusak scanner mati" } }]);
  expect(q(host, "hp-ambil-darurat")).toBeNull();                // tidak tercatat dua kali
});

test("HP: barang yang menunggu keputusan tidak bisa diambil", async () => {
  const host = await ambilHp({ ...PL, barang: [{ ...PL.barang[0], terhenti: true, escalation: { reason: "tidak ketemu" } }] });
  expect(q(host, "pl-kendala-t2").textContent).toMatch(/menunggu keputusan Admin Gudang.*tidak ketemu/);
  expect(q(host, "hp-ambil-roll-RL-0007").disabled).toBe(true); expect(q(host, "hp-ambil-berikut")).toBeNull();
});

test("cek muat: EPC yang ditempel bukan bukti, alat pintu mati disebut satu kalimat, nomor yang diketik menghitung, sesi bisa dibatalkan", async () => {
  axios.get.mockImplementation(() => Promise.resolve({ data: {
    open_session: null, last_result: { result: "manual_unverified", matched: 1, expected: 1 }, last_scan_log: [],
    by_warehouse: [], rfid_simulation: false, untagged_rolls: [], gate_out_primary: false,
    wajib_cek: true, kalimat_cek: "Alat baca di pintu sedang tidak jalan. Cek muat wajib di gudang ini, selesaikan sebelum berangkat." } }));
  const host = await mount(<LoadingCheckPanel orderId="so1" warehouseId="wh1" soNumber="SO-1" />);
  expect(q(host, "lc-last-result").textContent).toContain("hanya ditempel");
  expect(q(host, "lc-last-result").textContent).toContain("Belum terbukti");
  expect(q(host, "lc-kalimat").textContent).toBe("Alat baca di pintu sedang tidak jalan. Cek muat wajib di gudang ini, selesaikan sebelum berangkat.");
  axios.post.mockImplementation(() => Promise.resolve({ data: { id: "rvs1", expected: [], untagged: [], status: "open" } }));
  await act(async () => { q(host, "lc-start").click(); });
  await flush();
  axios.post.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/scan-roll") ? { roll_no: "RL-1", sudah: false, dicek: 1, dari: 2, session: { id: "rvs1", matched_count: 1, expected_count: 2, untagged: [], status: "open",
    scanned_epcs: ["E1"], expected: [{ epc: "E1", roll_no: "RL-1" }, { epc: "E2", roll_no: "RL-2" }] } } : {} }));
  await typeInto(q(host, "lc-input"), "RL-1");   // COBA-1 — yang diketik dihitung, sama dengan pindaian alat
  await act(async () => { q(host, "lc-scan").click(); });
  await flush();
  expect(axios.post.mock.calls.some(([url, body]) => url.endsWith("/rvs1/scan-roll") && body?.code === "RL-1" && body.cara === "ketik")).toBe(true);
  expect(q(host, "lc-progress").textContent).toContain("1 dari 2 roll"); expect(q(host, "lc-belum").textContent).toBe("Belum dicek: RL-2");
  const cancelBtn = q(host, "lc-cancel");
  expect(cancelBtn.disabled).toBe(true);
  await typeInto(q(host, "lc-cancel-reason"), "salah mulai sesi");
  expect(cancelBtn.disabled).toBe(false);
  await act(async () => { cancelBtn.click(); });
  await flush();
  expect(axios.post.mock.calls.some(([url, body]) => url === "/api/outbound/loading-check/rvs1/cancel" && body.reason === "salah mulai sesi")).toBe(true);
});
