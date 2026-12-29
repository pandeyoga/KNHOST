// PP-03 — aksi satu roll di picking list, dan roll yang tidak ikut saat pindah gudang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AksiRollAmbil from "../muat/AksiRollAmbil";
import TransferDetailModal from "../transfer/TransferDetailModal";
import { setAccessContext } from "../../../config/roles";

const mockGet = jest.fn(); const mockPost = jest.fn(); const mockTanya = jest.fn(); const mockYa = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../services/confirmService", () => ({ ...jest.requireActual("../../../services/confirmService"), askReason: (...a) => mockTanya(...a), askConfirm: (...a) => mockYa(...a) }));
jest.mock("../../logistics/SuratJalanMuatanList", () => () => null);
jest.mock("../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../../components/RowMenu", () => ({ items }) => <>{items.filter(Boolean).map((x) => <button key={x.key} type="button" data-testid={x.testId} onClick={x.onClick}>{x.label}</button>)}</>);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
const tunggu = async () => { for (let i = 0; i < 8; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (ui) => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); await act(async () => { root.render(ui); }); await tunggu(); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => { [mockGet, mockPost, mockTanya, mockYa].forEach((m) => m.mockReset()); window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  setAccessContext({ role: "gudang_uji", permissions: { wms: ["*"], transfer: ["*"] } }); });
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; setAccessContext(null); });

test("pindaian yang salah dibatalkan dengan alasan; roll rusak ditahan lalu diganti", async () => {
  mockTanya.mockResolvedValueOnce("salah ambil rak").mockResolvedValueOnce("sobek di tengah"); mockPost.mockResolvedValue({ data: { roll_no: "RL-1", ganti: [{ roll_no: "RL-8" }], pending: 0 } });
  const segar = jest.fn();
  await pasang(<AksiRollAmbil r={{ roll_id: "r1", roll_no: "RL-1", task_id: "t1", keadaan: "diambil", panjang: 50, satuan: "yard" }} orderId="so1" onBerubah={segar} testId="aksi" />);
  await klik("aksi-batal-RL-1"); expect(mockPost).toHaveBeenLastCalledWith("/api/outbound/tasks/t1/scan-pick/batal", { roll_id: "r1", alasan: "salah ambil rak" });
  await klik("aksi-rusak-RL-1"); expect(mockPost).toHaveBeenLastCalledWith("/api/outbound/so/so1/roll/r1/ganti", { rusak: "sobek di tengah" });
  expect(segar).toHaveBeenCalledTimes(2);
});

test("pindah gudang: roll yang tidak dicentang disebut dulu, lalu tetap di gudang asal", async () => {
  const t = { id: "tr1", code: "TRF-1", status: "staging", source_warehouse_name: "Kopo", dest_warehouse_name: "Cimahi", items: [{ product_id: "a", product_name: "Kain A", unit: "yard", rolls: [{ roll_id: "r1", roll_no: "RL-1", length: 50 }, { roll_id: "r2", roll_no: "RL-2", length: 50 }] }] };
  mockPost.mockResolvedValue({ data: { roll_ids: ["r1"] } }); mockYa.mockResolvedValueOnce(false).mockResolvedValueOnce(true); const maju = jest.fn();
  await pasang(<TransferDetailModal transfer={t} user={{ permissions: { transfer: ["*"] } }} onClose={() => {}} onUpdateStatus={maju} />);
  expect(q("transfer-muatan-ringkas").textContent).toMatch(/2 dari 2 roll/);
  await act(async () => { q("transfer-muatan-RL-2").querySelector("input").click(); }); await tunggu();
  expect(mockPost).toHaveBeenCalledWith("/api/transfers/tr1/muat", { lepas: ["r2"] }); expect(q("transfer-muatan-ringkas").textContent).toMatch(/1 dari 2 roll. 1 roll tetap di Kopo/);
  await klik("dispatch-button"); expect(maju).not.toHaveBeenCalled(); expect(mockYa.mock.calls[0][0].message).toContain("RL-2");
  await klik("dispatch-button"); expect(maju).toHaveBeenCalledWith("tr1", "dispatched", { roll_ids: ["r1"], setuju_kurang: true });
});
