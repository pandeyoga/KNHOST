// KODE perbaikan M-8 (P-11, R-17) — rincian order makloon menampilkan `peringatan` pemasok kode barang dari server
// (PEMASOK_MAKLOON_BEDA / MITRA_MAKLOON_BELUM_TERTAUT): tidak memblokir. Rincian dibuka sesudah order dibuat dan dimuat
// ulang sesudah terima hasil, jadi peringatan terlihat di ketiga saat itu.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MakloonOrderDetailPanel from "../MakloonOrderDetailPanel";

const mockGet = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: jest.fn(), patch: jest.fn(), put: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null }));
jest.mock("../makloon/MakloonClaimPanel", () => () => null);
jest.mock("../makloon/MakloonPartialReceipts", () => () => null);
jest.mock("../makloon/MakloonReturnMaterial", () => ({ __esModule: true, default: () => null, MakloonReturnHistory: () => null }));
jest.mock("../makloon/MakloonLossList", () => () => null);
jest.mock("../makloon/MakloonMaterialLedger", () => () => null);
jest.mock("../makloon/MkoStepDeadline", () => () => null);
jest.mock("../../../components/MakloonSelect", () => () => null);
jest.mock("../makloon/MkoForwardModal", () => () => null);
jest.mock("../makloon/MkoInvoiceMatchModal", () => () => null);
jest.mock("../makloon/MkoSelisihFakturPutus", () => () => null);
jest.mock("../makloon/MkoStepModals", () => ({ __esModule: true, IssueModal: () => null, ReceiveModal: () => null,
  RecordServiceModal: () => null }));
jest.mock("../makloon/MkoDaftarKirimSlot", () => () => null);
jest.mock("../../../hooks/useProcessTypes", () => () => ({ labelOf: (x) => x, options: () => [] }));
jest.mock("../../../hooks/useReceivingMode", () => () => ({ isGrn: false }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tunggu = async () => { for (let i = 0; i < 10; i += 1) await act(async () => {}); };
let akar = [];
async function pasang(order) {
  mockGet.mockImplementation((url) => {
    if (url === "/api/makloon-orders/mko_1") return Promise.resolve({ data: order });
    if (url.endsWith("/shipments")) return Promise.resolve({ data: { items: [] } });
    return Promise.resolve({ data: [] });
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  akar.push({ root, host });
  await act(async () => {
    root.render(<MakloonOrderDetailPanel mkoId="mko_1" currentUser={{ permissions: {} }} onBack={() => {}} onError={() => {}} />);
  });
  await tunggu();
}
afterEach(() => {
  akar.forEach(({ root, host }) => { act(() => root.unmount()); host.remove(); });
  akar = [];
  mockGet.mockReset();
});

const ORDER = { id: "mko_1", mko_number: "MKO-2612-0001", status: "in_progress", mode: "process_only", steps: [],
  costing: {}, timeline: [], warnings: [], entity_id: "ent_ksc" };

test("peringatan pemasok makloon tampil sebagai banner (kalimat server, tidak memblokir)", async () => {
  await pasang({ ...ORDER, peringatan: [
    { kode: "PEMASOK_MAKLOON_BEDA", produk: "ST-WV26000001-L-ABC-001", pesan: "ST-WV26000001-L-ABC-001: pemasok artikel ABC Textile, sedangkan mitra makloon langkah terakhir Tenun Jaya tertaut ke pemasok Tenun Jaya. Periksa lagi — tidak diblokir." },
    { kode: "MITRA_MAKLOON_BELUM_TERTAUT", produk: "ST-WV26000002-L-ABC-001", pesan: "Mitra makloon Celup Sari (langkah 2) belum tertaut ke pemasok." },
  ] });
  const banner = q("mko-detail-peringatan-pemasok");
  expect(banner).not.toBeNull();
  expect(q("mko-detail-peringatan-0").textContent).toContain("pemasok artikel ABC Textile");
  expect(q("mko-detail-peringatan-0").getAttribute("data-kode")).toBe("PEMASOK_MAKLOON_BEDA");
  expect(q("mko-detail-peringatan-1").getAttribute("data-kode")).toBe("MITRA_MAKLOON_BELUM_TERTAUT");
  expect(q("mko-detail-panel-title").textContent).toContain("MKO-2612-0001");      // rincian tetap utuh
});

test("tanpa peringatan → tidak ada banner pemasok", async () => {
  await pasang({ ...ORDER, peringatan: [] });
  expect(q("mko-detail-panel-title").textContent).toContain("MKO-2612-0001");
  expect(q("mko-detail-peringatan-pemasok")).toBeNull();
});
