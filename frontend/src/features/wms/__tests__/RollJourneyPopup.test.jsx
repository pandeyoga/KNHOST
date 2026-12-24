// ADAPTASI P3 — popup Jejak Barang memakai bentuk info roll satu sumber (ERP = C5): kartu roll, tab Riwayat | Dokumen,
// tempat tombol Ubah data / Cetak ulang label (diisi P4). Galat objek lewat apiErrorText (bukan "[object Object]").
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RollJourneyPopup from "../RollJourneyPopup";
import { setAccessContext } from "../../../config/roles";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../hooks/useDomainEnums", () => ({
  __esModule: true, default: () => ({ options: () => [], labelOf: (_n, v) => v }),
}));
jest.mock("../../../components/BinSelect", () => ({ __esModule: true, default: () => <select data-testid="bin" /> }));

const INFO = {
  roll: {
    id: "roll_1", roll_no: "RL-00026", product_name: "Katun Combed 30s", sku: "KC30", lot: "LOT 7", dye_lot: "LOT 7",
    grade: "A", length_remaining: 30, unit: "yard", status: "reserved", status_label: "Dipesan",
    warehouse_name: "Gudang Soreang", bin_code: "A-01-03", owner_name: "Sukacita", epc_tail: "ABCD1234",
    label_outdated: true, parent_roll_no: "", hold: {}, journey_stage_label: "—", last_scan: null,
  },
  documents: [
    { type: "so", id: "so_1", number: "SO-0007", label: "Pesanan Penjualan (SO)", status: "confirmed",
      status_label: "Dikonfirmasi (server)" },
    { type: "transfer", id: "trn_1", number: "TRF-0001", label: "Surat Jalan Transfer", status: "dispatched" },
    { type: "child_roll", id: "roll_2", number: "RL-00026-1", label: "Potongan Roll", status: "delivered" },
  ],
  events: [
    { at: "2026-12-20T01:00:00+00:00", kind: "movement", title: "Barang Masuk Manual", doc_number: "BMM-2612-0007",
      qty_delta: 50, from: "", to: "", actor: "Siti Gudang", note: "" },
    { at: "2026-12-20T02:00:00+00:00", kind: "status", title: "Status Tersedia → Dipesan", doc_number: "SO-0007",
      qty_delta: null, from: "Tersedia", to: "Dipesan", actor: "Sistem", note: "roll dipilih untuk dokumen" },
    { at: "2026-12-20T03:00:00+00:00", kind: "movement", title: "Transfer Keluar", doc_number: "TRF-0001",
      qty_delta: -20, from: "", to: "", actor: "", note: "" },
    { at: "2026-12-20T04:00:00+00:00", kind: "correction", title: "Koreksi Data Roll", doc_number: "",
      qty_delta: 0, from: "LOT 7", to: "LOT 8", actor: "", note: "salah lot" },
  ],
  can_correct: true, can_reprint: true,
  expected: { length_remaining: 30, lot: "LOT 7", grade: "A", bin_id: "bin_a" },
  aturan_koreksi: { alasan_min: 5, status_boleh: ["available", "quarantine", "hold", "blocked", "damaged"] },
};

let mounted = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 5; i += 1) await act(async () => {});
  mounted.push({ host, root });
  return host;
}
const tid = (id) => document.body.querySelector(`[data-testid="${id}"]`);

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset();
  setAccessContext({ role: "warehouse", permissions: { wms: ["view", "scan", "print"] } });
});
afterAll(() => setAccessContext(null));
afterEach(() => {
  mounted.forEach(({ host, root }) => { act(() => root.unmount()); host.remove(); });
  mounted = [];
});

test("kartu roll + tab Riwayat: judul katalog, nomor dokumen, qty bertanda, label perlu dicetak ulang", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: INFO }));
  await mount(<RollJourneyPopup rollId="roll_1" onClose={() => {}} />);
  expect(mockGet.mock.calls[0][0]).toBe("/api/inventory/rolls/roll_1/journey-timeline");
  expect(tid("roll-journey-roll-no").textContent).toBe("RL-00026");
  expect(tid("roll-journey-qty").textContent).toBe("30");
  expect(tid("roll-journey-status").textContent).toContain("Dipesan");
  expect(tid("roll-journey-label-outdated")).not.toBeNull();
  expect(tid("roll-journey-head").textContent).toContain("…ABCD1234");
  expect(tid("roll-journey-head").textContent).not.toContain("roll_1");
  expect(tid("roll-journey-actions")).not.toBeNull();   // tempat tombol P4
  const ev = tid("roll-journey-events");
  expect(ev.querySelectorAll("li")).toHaveLength(4);
  expect(tid("roll-journey-ev-0").textContent).toContain("Barang Masuk Manual");
  expect(tid("roll-journey-ev-0").textContent).toContain("BMM-2612-0007 · Siti Gudang");
  expect(tid("roll-journey-ev-0-qty").textContent).toBe("+50 yard");
  expect(tid("roll-journey-ev-1").textContent).toContain("Tersedia → Dipesan");
  expect(tid("roll-journey-ev-1-qty")).toBeNull();          // perubahan status: tanpa qty
  expect(tid("roll-journey-ev-2-qty").textContent).toBe("−20 yard");
  expect(tid("roll-journey-ev-3-qty").textContent).toBe("0 yard");            // qty 0 tanpa tanda (bukan "−0")
  expect(tid("roll-journey-ev-3").textContent).toContain("LOT 7 → LOT 8");
  expect(tid("roll-journey-tabs-riwayat").getAttribute("aria-selected")).toBe("true");
  expect(tid("roll-journey-docs")).toBeNull();
});

test("tab Dokumen: dokumen terkait dengan nomor, jenis, dan status Indonesia", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: INFO }));
  await mount(<RollJourneyPopup rollId="roll_1" onClose={() => {}} />);
  await act(async () => { tid("roll-journey-tabs-dokumen").click(); });
  const docs = tid("roll-journey-docs");
  expect(docs.querySelectorAll("li")).toHaveLength(3);
  expect(tid("roll-journey-doc-so").textContent).toContain("SO-0007");
  expect(tid("roll-journey-doc-so").textContent).toContain("Pesanan Penjualan (SO)");
  expect(tid("roll-journey-doc-so").textContent).toContain("Dikonfirmasi (server)");   // label status dari server
  expect(tid("roll-journey-doc-transfer").textContent).toContain("TRF-0001");
  expect(tid("roll-journey-doc-child_roll").textContent).toContain("Terkirim");   // status roll anak (ranah roll)
  expect(docs.textContent).not.toMatch(/dispatched|confirmed|delivered/);
  expect(tid("roll-journey-events")).toBeNull();
});

test("galat objek dari server tampil sebagai kalimat, bukan [object Object]", async () => {
  mockGet.mockImplementation(() => Promise.reject({
    response: { status: 404, data: { detail: "Roll tidak ditemukan di PT dan lokasi kerja Anda." } } }));
  await mount(<RollJourneyPopup rollId="roll_x" onClose={() => {}} />);
  const err = tid("roll-journey-error");
  expect(err).not.toBeNull();
  expect(err.textContent).toContain("Roll tidak ditemukan di PT dan lokasi kerja Anda.");
  expect(err.textContent).not.toContain("[object Object]");
  expect(tid("roll-journey-head")).toBeNull();
});

test("P4: Ubah data membuka form di dalam pop-up (tanpa pop-up kedua); Cetak ulang label membuat job", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: INFO }));
  await mount(<RollJourneyPopup rollId="roll_1" onClose={() => {}} />);
  expect(tid("roll-journey-edit").disabled).toBe(true);                    // status Dipesan → nonaktif beralasan
  expect(tid("roll-journey-edit").getAttribute("title")).toContain("Dipesan");
  // G1-B — printer tujuan & alasan dipilih dulu di dialog (rincian perilakunya: rfid/__tests__/cetakUlangLabel.test.jsx)
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/preview") ? { rows: [], jumlah: 1, bisa_cetak: true }
    : { jobs: [{ id: "j1", job_number: "PJ-2612-0001" }], jumlah: 1, dilewati: [] } }));
  await act(async () => { tid("roll-journey-reprint").click(); });
  await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
  await act(async () => { tid("cetak-ulang-kirim").click(); });
  const kirim = mockPost.mock.calls.filter(([u]) => u === "/api/rfid/print-jobs/ulang");
  expect(kirim).toHaveLength(1);
  expect(kirim[0][1].roll_ids).toEqual(["roll_1"]);
  expect(tid("cetak-ulang-hasil").textContent).toContain("PJ-2612-0001");
});

test("P4: roll di gudang → Ubah data → form menggantikan tab; Batal kembali", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { ...INFO, roll: { ...INFO.roll, status: "available",
    status_label: "Tersedia" } } }));
  await mount(<RollJourneyPopup rollId="roll_1" onClose={() => {}} />);
  await act(async () => { tid("roll-journey-edit").click(); });
  expect(tid("roll-correction")).not.toBeNull();
  expect(tid("roll-journey-tabs")).toBeNull();
  expect(document.body.querySelectorAll('[role="dialog"]')).toHaveLength(1);
  await act(async () => { tid("roll-correction-cancel").click(); });
  expect(tid("roll-correction")).toBeNull();
  expect(tid("roll-journey-tabs")).not.toBeNull();
});

test("P4: tanpa izin → tanpa tombol", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: { ...INFO, can_correct: false, can_reprint: false } }));
  await mount(<RollJourneyPopup rollId="roll_1" onClose={() => {}} />);
  expect(tid("roll-journey-edit")).toBeNull();
  expect(tid("roll-journey-reprint")).toBeNull();
});

test("uji pakai T6: sesudah Simpan perubahan berhasil, kartu roll di atas langsung memuat qty baru (sebelum Selesai)", async () => {
  const TERSEDIA = { ...INFO, roll: { ...INFO.roll, status: "available", status_label: "Tersedia" } };
  let n = 0;
  mockGet.mockImplementation((url) => {
    if (!/roll_1/.test(url)) return Promise.resolve({ data: [] });           // daftar printer untuk label barunya
    n += 1;
    return Promise.resolve({ data: n === 1 ? TERSEDIA : { ...TERSEDIA, roll: { ...TERSEDIA.roll, length_remaining: 27.5 },
      expected: { ...TERSEDIA.expected, length_remaining: 27.5 } } });
  });
  await mount(<RollJourneyPopup rollId="roll_1" onClose={() => {}} />);
  expect(tid("roll-journey-qty").textContent).toContain("30");
  await act(async () => { tid("roll-journey-edit").click(); });
  const ketik = async (id, v) => {
    const el = tid(id);
    const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
    await act(async () => { setter.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
  };
  await ketik("roll-correction-qty", "27,5");
  await ketik("roll-correction-reason", "salah ukur saat terima");
  await act(async () => { tid("roll-correction-next").click(); });
  mockPost.mockImplementationOnce(() => Promise.resolve({ data: { number: "KOR-RL-00026-1", status: "applied", label_outdated: true } }));
  await act(async () => { tid("roll-correction-save").click(); });
  for (let i = 0; i < 3; i += 1) await act(async () => {});
  expect(mockPost.mock.calls[0][0]).toBe("/api/inventory/rolls/roll_1/correct");
  expect(tid("roll-correction-done")).not.toBeNull();                       // masih di langkah hasil
  expect(n).toBe(2);                                                          // info roll dimuat ulang seketika
  expect(tid("roll-journey-qty").textContent).toContain("27,5");              // kartu sudah qty baru
  expect(tid("roll-journey-qty").textContent).not.toMatch(/^30\b/);
});

test("tinjauan akhir m7: klik ganda Cetak ulang label di Info roll = SATU job", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: INFO }));
  let selesai;
  mockPost.mockImplementation((url) => (url.endsWith("/preview") ? Promise.resolve({ data: { rows: [], jumlah: 1, bisa_cetak: true } })
    : new Promise((resolve) => { selesai = () => resolve({ data: { jobs: [{ id: "j9", job_number: "PJ-2612-0009" }], jumlah: 1, dilewati: [] } }); })));
  await mount(<RollJourneyPopup rollId="roll_1" onClose={() => {}} />);
  await act(async () => { tid("roll-journey-reprint").click(); });
  await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
  const tombol = tid("cetak-ulang-kirim");
  await act(async () => { tombol.click(); tombol.click(); });
  expect(mockPost.mock.calls.filter(([u]) => u === "/api/rfid/print-jobs/ulang")).toHaveLength(1);
  await act(async () => { selesai(); });
  expect(tid("cetak-ulang-hasil").textContent).toContain("PJ-2612-0009");
});
