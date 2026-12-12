// PLG-T11 (U5) — "Nonaktifkan" pelanggan di Master Data = PATCH status "inactive" (server tak punya DELETE pelanggan);
// resource lain tetap DELETE; batal di dialog konfirmasi tidak memanggil apa pun.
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

beforeEach(() => {
  axios.get.mockResolvedValue({ data: [] });
  axios.patch.mockResolvedValue({ data: {} });
  axios.delete.mockResolvedValue({ data: {} });
});

test("PLG11_U5 Nonaktifkan pelanggan memanggil PATCH status inactive, bukan DELETE", async () => {
  askConfirm.mockResolvedValue(true);
  const { ref, setNotice } = await pasang();
  await act(async () => { await ref.a.adminDelete("customers", "cus_1", "Toko Michi"); });
  expect(axios.patch).toHaveBeenCalledWith("/api/customers/cus_1", { data: { status: "inactive" } });
  expect(axios.delete).not.toHaveBeenCalled();
  expect(setNotice).toHaveBeenCalledWith("Pelanggan Toko Michi dinonaktifkan.");
});

test("PLG11_U5b resource lain tetap DELETE; batal konfirmasi tidak memanggil apa pun", async () => {
  const { ref } = await pasang();
  askConfirm.mockResolvedValue(true);
  await act(async () => { await ref.a.adminDelete("suppliers", "sup_1", "PT X"); });
  expect(axios.delete).toHaveBeenCalledWith("/api/suppliers/sup_1");
  axios.delete.mockClear();
  askConfirm.mockResolvedValue(false);
  await act(async () => { await ref.a.adminDelete("customers", "cus_2"); });
  expect(axios.delete).not.toHaveBeenCalled();
  expect(axios.patch).not.toHaveBeenCalled();
});
