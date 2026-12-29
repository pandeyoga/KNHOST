// Cek UI UAT v3 (2026-10-21) — celah antarmuka dari skenario S1: daftar roll yang harus diambil di Barang Keluar,
// kartu antrean meja (ringkasan qty per satuan, keterangan bila baris dibatasi), lencana status tugas gudang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PickingListRinci from "../wms/outbound/PickingListRinci";
import { setAccessContext } from "../../config/roles";
import DeskQueueCard from "../sales_admin/DeskQueueCard";
import { badgeLabel } from "../sales_admin/workDeskApi";

jest.mock("../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() }, API: "/api" }));
const mockTanya = jest.fn();
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askReason: (...a) => mockTanya(...a) }));
jest.mock("../../components/RowMenu", () => ({ items }) => <>{items.filter(Boolean).map((x) => <button key={x.key} type="button" data-testid={x.testId} onClick={x.onClick}>{x.label}</button>)}</>);
const axios = require("../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);

async function mount(el) {
  const host = document.createElement("div");
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => {});
  return { host, root };
}

test("picking list: rak tiap roll terlihat, yang harus dipotong ditandai, dan [Ambil] mencatat roll itu", async () => {
  setAccessContext({ role: "warehouse", permissions: { wms: ["view", "update"] } });
  const r = (n, x) => ({ roll_id: `r${n}`, roll_no: `RL-${n}`, task_id: "t1", product_name: "Katun", lot: "L1", panjang: 30, satuan: "yard", keadaan: "belum_diambil", ...x });
  const d = { order_id: "so1", rencana_id: "rk1", warehouse_id: "w1", gudang: "Gudang Woven", order_number: "KSC/SO-1", customer_name: "Toko P", status: "sebagian", status_label: "Sebagian diambil", cara: "kirim", jalur: { cara: "transit", transit_nama: "Gudang Transit" },
    roll: { total: 3, diambil: 1, dibawa: 0, tiba: 0 }, barang: [], bawaan: [], qc: {}, aksi: { bawa: { boleh: true, sebab: "", roll: 1, roll_ids: ["r2"] } }, rolls: [r(1, { bin: "A-01-02" }), r(2, { keadaan: "diambil" }), r(9, { potong: true })] };
  axios.get.mockResolvedValue({ data: d });
  const { host, root } = await mount(<PickingListRinci baris={d} user={{}} />);
  expect(axios.get.mock.calls[0][0]).toBe("/api/picking-list/w1/so1/rk1");
  expect(q(host, "pl-roll-RL-1").textContent).toMatch(/A-01-02/); expect(q(host, "pl-roll-RL-2").textContent).toMatch(/sudah diambil/i);
  expect(q(host, "pl-roll-RL-9").textContent).toMatch(/Potong dulu/); expect(q(host, "pl-ambil-RL-9")).toBeNull();
  expect(q(host, "pl-bawa").textContent).toBe("Bawa 1 roll ke Transit");
  let catat; axios.post.mockImplementationOnce(() => new Promise((r) => { catat = r; }));
  await act(async () => { q(host, "pl-ambil-RL-1").click(); });
  expect(q(host, "pl-bawa").disabled).toBe(true);                // rollnya masih dicatat: jangan sampai tertinggal dari dokumen bawanya
  axios.get.mockResolvedValue({ data: { ...d, roll: { total: 3, diambil: 2, dibawa: 0, tiba: 0 }, rolls: [r(1, { keadaan: "diambil" }), d.rolls[1], d.rolls[2]] } });
  await act(async () => { catat({ data: {} }); }); await act(async () => {});
  expect(q(host, "pl-bawa").disabled).toBe(false); expect(q(host, "pl-pindai").textContent).toMatch(/Sisa 1 roll/);
  expect(axios.post.mock.calls[0]).toEqual(["/api/outbound/tasks/t1/scan-pick", null, { params: { roll_id: "RL-1" } }]);
  expect(q(host, "pl-roll-RL-1").textContent).toMatch(/sudah diambil/i);
  await act(async () => { root.unmount(); }); setAccessContext(null);
});

test("Ambil alih: hanya bagi yang berwenang, dan alasannya dikirim untuk tiap barang yang belum selesai", async () => {
  const d = { order_id: "so1", rencana_id: "rk1", warehouse_id: "w1", gudang: "Gudang Woven", order_number: "SO-1", customer_name: "Toko P", status: "belum_diambil", status_label: "Belum diambil", cara: "kirim", jalur: { cara: "langsung" }, roll: { total: 1, diambil: 0, dibawa: 0, tiba: 0 },
    barang: [{ task_id: "t1", status: "created" }, { task_id: "t2", status: "dispatched" }], bawaan: [], qc: {}, aksi: { bawa: null }, rolls: [] };
  axios.post.mockReset(); axios.post.mockResolvedValue({ data: {} }); axios.get.mockResolvedValue({ data: d }); mockTanya.mockResolvedValue("petugasnya sakit");
  for (const [izin, ada] of [[["view", "update"], false], [["view", "update", "approve"], true]]) {
    setAccessContext({ role: "warehouse", permissions: { wms: izin } });
    const { host, root } = await mount(<PickingListRinci baris={d} user={{}} />);
    expect(Boolean(q(host, "pl-ambil-alih"))).toBe(ada);
    if (ada) { await act(async () => { q(host, "pl-ambil-alih").click(); }); await act(async () => {}); expect(axios.post.mock.calls).toEqual([["/api/wms/tasks/t1/takeover", { reason: "petugasnya sakit" }]]); }
    await act(async () => { root.unmount(); });
  }
  setAccessContext(null);
});

test("kartu antrean qty: ringkasan per satuan, keterangan bila baris dibatasi", async () => {
  const queue = { id: "sj_belum_diangkut", label: "SJ", value_kind: "qty", count: 250, total_value: 99,
    rows: [{ ref_id: "a", number: "SJ-1", title: "T", value: 10, unit: "yard", age_days: 0 },
           { ref_id: "b", number: "SJ-2", title: "T", value: 5, unit: "kg", age_days: 0 }] };
  const { host, root } = await mount(<DeskQueueCard queue={queue} testPrefix="wh-desk" defaultOpen />);
  expect(host.textContent).toMatch(/5 kg · 10 yard/);                    // dulu: "15 yard"
  expect(q(host, "wh-desk-truncated-sj_belum_diangkut").textContent).toMatch(/2 tertua dari 250/);
  await act(async () => { root.unmount(); });
});

test("lencana status tugas gudang diterjemahkan", () => {
  expect(badgeLabel("created")).toBe("Siap diambil");
  expect(badgeLabel("staging")).toBe("Siap muat");
});
