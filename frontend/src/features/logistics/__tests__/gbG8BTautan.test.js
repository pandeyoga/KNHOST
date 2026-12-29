// G8-B — tugas dan tautan dokumen logistik membuka layar tempat mengerjakannya: kiriman, perjalanan, atau ongkir.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { docLinkTarget } from "../../sales_admin/workDeskApi";
import useLogisticsDeepLink from "../../../hooks/useLogisticsDeepLink";
import { openLogistics } from "../logisticsDeepLink";
import LogisticsView from "../LogisticsView";

jest.mock("../logisticsApi", () => ({ __esModule: true, STATUS_LABEL: {}, logisticsSummary: () => Promise.resolve({ total: 0, counts: {} }),
  listDeliveriesPage: () => Promise.resolve({ rows: [], total: 0 }) }));
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../SiapDimuat", () => (p) => <i data-testid="panel-siap">{p.cariAwal}</i>);
jest.mock("../DriverTodayPanel", () => () => null);
jest.mock("../DeliveryDetailModal", () => (p) => <i data-testid={`kiriman-${p.id}`} />);
jest.mock("../rencana/PerjalananPanel", () => () => <i data-testid="panel-perjalanan" />);
jest.mock("../rencana/OngkirPanel", () => () => <i data-testid="panel-ongkir" />);
jest.mock("../rencana/PerjalananRinci", () => (p) => <button type="button" data-testid={`perjalanan-${p.id}`} onClick={p.onClose} />);
jest.mock("../rencana/OngkirRinci", () => (p) => <i data-testid={`ongkir-${p.id}`} />);
jest.mock("../../mobile/sopir/PerjalananSopir", () => (p) => <button type="button" data-testid={`sopir-${p.id}`} onClick={p.onTutup} />);
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const IZIN = { logistics: ["view", "update"] };

function Layar({ role }) {
  const [fokus, bersih] = useLogisticsDeepLink(() => {});
  return <LogisticsView currentUser={{ id: "u", role, permissions: IZIN }} selectedEntity="all" focusDelivery={fokus} onFocusConsumed={bersih} />;
}
let root;
const pasang = async (role, tujuan) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Layar role={role} />); });
  await act(async () => { openLogistics(tujuan); });
};
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

test.each([["logistics_delivery", { deliveryId: "x" }], ["perjalanan_kirim", { perjalananId: "x" }], ["biaya_kirim", { ongkirId: "x" }], ["shipment", { search: "NO-1" }]])(
  "%s membuka layar Pengiriman pada dokumennya", (jenis, isi) => {
    expect(docLinkTarget({ ref_type: jenis, ref_id: "x", number: "NO-1" })).toMatchObject({ view: "logistics", nav_id: "logistics", focus_type: jenis, focus_id: "x", logistics: isi });
  });

test("perjalanan dan ongkir dari tautan terbuka di tabnya", async () => {
  await pasang("warehouse", { perjalananId: "pj1" });
  expect(q("panel-perjalanan")).toBeTruthy();
  await act(async () => { q("perjalanan-pj1").click(); });
  expect(q("perjalanan-pj1")).toBeNull();
  await act(async () => { openLogistics({ ongkirId: "bk1" }); });
  expect(q("panel-ongkir")).toBeTruthy(); expect(q("ongkir-bk1")).toBeTruthy();
});

test("kiriman siap dimuat dari meja dan picking list terbuka di tab Siap dimuat dengan nomornya", async () => {
  await pasang("warehouse", { siap: "SO-77" });
  expect(q("panel-siap").textContent).toBe("SO-77");
});

test("sopir mendapat layar perjalanannya sendiri, lalu kembali ke daftar", async () => {
  await pasang("driver", { perjalananId: "pj1" });
  expect(q("sopir-pj1")).toBeTruthy(); expect(q("logistics-view")).toBeNull();
  await act(async () => { q("sopir-pj1").click(); });
  expect(q("logistics-view")).toBeTruthy(); expect(q("panel-perjalanan")).toBeTruthy(); expect(q("panel-siap")).toBeNull();      // daftar pengirimannya, bukan Siap dimuat
});
