// KODE (22 Des) — pesan galat master data SELALU kalimat (string). Server menolak POST /products tanpa induk dengan
// `detail` berupa objek `{code: "INDUK_WAJIB", message}`; dulu objek itu diteruskan ke `setNotice` dan dirender `{notice}`
// → React melempar "Objects are not valid as a React child" (layar Data SKU & impor runtuh).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { useAppActions } from "../useAppActions";
import axios from "../../services/apiClient";
import { askConfirm } from "@/services/confirmService";

jest.mock("../../services/apiClient", () => {
  const ax = { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } };
  return { __esModule: true, default: ax, API: "/api", setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {} };
});
jest.mock("@/services/confirmService", () => ({ askConfirm: jest.fn(), askReason: jest.fn() }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const noop = () => {};
function Harness({ onActions, setNotice }) {
  const state = {
    user: null, token: "", auditFilters: {}, selectedCustomer: null, selectedAddress: "", cart: [], data: {},
    selectedEntity: "all", entities: [], setNotice,
    setUser: noop, setToken: noop, setActiveView: noop, setData: noop, setTemplates: noop, setUoms: noop,
    setMovements: noop, setTasks: noop, setUsers: noop, setPermissions: noop, setAuditLogs: noop, setSelectedCustomer: noop,
    setSelectedAddress: noop, setSelectedProduct: noop, setBreakdown: noop, setCart: noop, setLastDocument: noop,
    setLastLabel: noop, setPreviewHtml: noop, setActiveDetail: noop, setLoading: noop, setEntities: noop,
    setNotifications: noop, setUnreadCount: noop, setNotifMeta: noop, setSettings: noop,
    setPaymentTerms: noop, setEntityContext: noop, setSelectedEntity: noop, setActiveNavId: noop, setLocationChoice: noop,
  };
  onActions(useAppActions(state));
  return null;
}
async function pasang() {
  const ref = {};
  const setNotice = jest.fn();
  const host = document.createElement("div");
  await act(async () => { createRoot(host).render(<Harness onActions={(a) => { ref.a = a; }} setNotice={setNotice} />); });
  return { ref, setNotice };
}
const PESAN = "Buat induk artikel dulu (PT, kategori, asal, pemasok), lalu tambahkan varian dari induk itu.";
const tolakObjek = () => Promise.reject({ response: { status: 400, data: { detail: { code: "INDUK_WAJIB", message: PESAN } } } });
const semuaString = (fn) => fn.mock.calls.every(([x]) => typeof x === "string");

beforeEach(() => {
  axios.get.mockResolvedValue({ data: [] });
  askConfirm.mockResolvedValue(true);   // CRA `resetMocks` membuang implementasi bawaan jest.fn sebelum tiap tes
});

test("KODE adminCreate: detail objek {code, message} → notice & error berupa kalimat, bukan objek", async () => {
  axios.post.mockImplementation(tolakObjek);
  const { ref, setNotice } = await pasang();
  let res;
  await act(async () => { res = await ref.a.adminCreate("products", { name: "X" }); });
  expect(setNotice).toHaveBeenLastCalledWith(PESAN);
  expect(semuaString(setNotice)).toBe(true);
  expect(res).toEqual({ ok: false, error: PESAN });
  // Notice itu bisa dirender tanpa React melempar galat.
  const host = document.createElement("div");
  await act(async () => { createRoot(host).render(<span>{setNotice.mock.calls.at(-1)[0]}</span>); });
  expect(host.textContent).toBe(PESAN);
});

test("KODE saudara adminCreate (ubah, impor, ekspor, nonaktifkan): detail objek → kalimat", async () => {
  const { ref, setNotice } = await pasang();
  axios.patch.mockImplementation(tolakObjek);
  let res;
  await act(async () => { res = await ref.a.adminPatch("products", "p1", { price: 1 }); });
  expect(res).toEqual({ ok: false, error: PESAN });
  axios.post.mockImplementation(tolakObjek);
  await act(async () => { await ref.a.importMaster("products", new Blob(["sku,name\n"]), false); });
  axios.get.mockImplementation(tolakObjek);
  await act(async () => { await ref.a.exportMaster("products", "csv"); });
  axios.delete.mockImplementation(tolakObjek);
  await act(async () => { await ref.a.adminDelete("suppliers", "s1", "PT X"); });
  expect(setNotice.mock.calls.filter(([x]) => x === PESAN)).toHaveLength(4);
  expect(semuaString(setNotice)).toBe(true);
  // Tanpa `detail` → kalimat cadangan masing-masing (tetap string).
  axios.post.mockImplementation(() => Promise.reject({ response: { status: 400, data: {} } }));
  await act(async () => { res = await ref.a.adminCreate("products", {}); });
  expect(res).toEqual({ ok: false, error: "Gagal membuat products." });
});
