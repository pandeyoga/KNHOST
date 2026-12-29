/** C43 — bukti terima yang dicatat belakangan memakai tanggal di surat jalannya, bukan tanggal unggahnya; sama di armada sendiri dan ekspedisi. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DeliveryDetailModal from "../DeliveryDetailModal";
import { SampaiForm } from "../rencana/ekspedisiKirim";
import { sebutTerima } from "../TanggalTerima";
import { todayWib } from "../../../utils/formatters";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), put: jest.fn() }, rememberDocEntities: () => {}, docEntityOf: () => "" }));
jest.mock("../../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (x) => x,
  default: (p) => <input data-testid={p["data-testid"]} data-min={p.min || ""} data-max={p.max || ""} value={p.value || ""} onChange={(e) => p.onChange(e.target.value)} /> }));
jest.mock("../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../kerja/Obrolan", () => () => null);
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askReason: jest.fn(), askConfirm: jest.fn() }));
jest.mock("../DeliveryPhoto", () => () => null);
jest.mock("../PositionMap", () => () => null);
jest.mock("../ManifestPanel", () => () => null);
const axios = require("../../../services/apiClient").default;
const { askConfirm } = require("../../../services/confirmService");
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = () => act(async () => { await new Promise((r) => setTimeout(r, 20)); });
const klik = async (id) => { await act(async () => { q(id).click(); }); await wait(); };
const isi = (id, v) => act(async () => { const el = q(id); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
let root;
const pasang = async (el) => { root = createRoot(document.body.appendChild(document.createElement("div"))); await act(async () => { root.render(el); }); await wait(); };
afterEach(async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; });

test("komputer dan HP gudang: terisi hari ini, dari hari berangkat sampai hari ini, dan ikut terkirim", async () => {
  const kirim = { id: "lg1", number: "LG-1", mode: "own_fleet", status: "in_transit", departed_at: "2026-12-20T18:30:00+00:00", customer_name: "Toko A", receiver_name_hint: "Bu Rina", shipment_nos: ["SJ-1"], order_number: "SO-1",
    photos: [{ id: "f1", kind: "pod" }], positions: [], timeline: [] };
  axios.get.mockImplementation(async (u) => ({ data: String(u).endsWith("/deliveries/lg1") ? kirim : [] })); axios.post.mockResolvedValue({ data: {} }); askConfirm.mockResolvedValue(true);
  await pasang(<DeliveryDetailModal id="lg1" currentUser={{ role: "admin", permissions: { logistics: ["view", "update", "manage"] } }} canUpdate canManage onClose={() => {}} onChanged={async () => {}} />);
  const el = q("logistics-tanggal-terima");
  expect([el.value, el.dataset.min, el.dataset.max]).toEqual([todayWib(), "2026-12-21", todayWib()]);   // 18.30 UTC = besoknya WIB
  await isi("logistics-tanggal-terima", "2026-12-23"); await klik("logistics-act-delivered");
  expect(axios.post).toHaveBeenLastCalledWith("/api/logistics/deliveries/lg1/transition", { to: "delivered", receiver_name: "Bu Rina", received_at: "2026-12-23" });
});

test("ekspedisi memakai isian yang sama; beberapa surat jalan: paling awal hari berangkat yang paling akhir di antara yang dicentang", async () => {
  await pasang(<SampaiForm kiriman={[{ id: "a", surat_jalan: "SJ-1", berangkat: "2026-12-18T03:00:00+00:00" }, { id: "b", surat_jalan: "SJ-2", berangkat: "2026-12-21T03:00:00+00:00" }]} onClose={() => {}} />);
  expect([q("sampai-tanggal").dataset.min, q("sampai-tanggal").dataset.max, q("sampai-tanggal").value]).toEqual(["2026-12-21", todayWib(), todayWib()]);
});

test("yang dicatat belakangan disebut kedua tanggalnya, tanpa jam", () => {
  expect(sebutTerima({ received_at: "2026-12-23T12:00:00+07:00", at: "2026-12-28T04:00:00+00:00" })).toBe("23 Des 2026, dicatat 28 Des 2026");
  expect(sebutTerima({ received_at: "2026-12-28T04:00:00+00:00", at: "2026-12-28T04:00:00+00:00" })).toMatch(/^28 Des 2026.*11\.00/);
  expect(sebutTerima(null)).toBe("");
});
