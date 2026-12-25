// P1-D (X2-A S-1) — jendela tertutup hanya bila berhasil: galat tampil di dalamnya, isian dan alasannya tidak hilang.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import ConfirmModal from "../../components/ConfirmModal";
import ConfirmHost from "../../components/ConfirmHost";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import CashAdvanceDetail from "../pettycash/CashAdvanceDetail";
import { EscalationPanel } from "../admin/scheduler/SchedulerPolicy";
import { useAppActions } from "../../hooks/useAppActions";

const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } },
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {} }));
jest.mock("../../components/KNSelect", () => { const S = (p) => <select data-testid={p["data-testid"]} value={p.value || ""} onChange={() => {}} />; return { __esModule: true, default: S, KNSelect: S }; });
jest.mock("../../utils/offlineQueue", () => ({ __esModule: true, offlinePost: (url, body) => mockPost(url, body) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 6) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const click = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); };
const ketik = async (id, v) => { const el = q(id); const P = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
  await act(async () => { Object.getOwnPropertyDescriptor(P.prototype, "value").set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
let roots = [];
const mount = async (el) => { const host = document.createElement("div"); document.body.appendChild(host); const r = createRoot(host); roots.push(r);
  await act(async () => { r.render(el); }); await flush(); };
const tolak = (detail) => Promise.reject({ response: { status: 409, data: { detail } } });
beforeEach(() => { mockGet.mockImplementation((u) => Promise.resolve({ data: u.endsWith("/bank-accounts")
  ? [{ id: "rek_k", name: "Kas Kecil", entity_id: "ent_ksc", account_type: "cash", cash_type: "kas_kecil", is_active: true }] : [] })); });
afterEach(async () => { for (const r of roots) await act(async () => { r.unmount(); }); roots = []; mockPost.mockReset(); document.body.innerHTML = ""; });

describe("dialog konfirmasi", () => {
  function Dialog({ aksi }) {
    const [buka, setBuka] = useState(true);
    return <ConfirmModal open={buka} title="Tolak?" withReason testId="dlg" onCancel={() => setBuka(false)}
      onConfirm={async (r) => { const h = await aksi(r); if (h?.ok) setBuka(false); return h; }} />;
  }
  test.each([
    ["hasil gagal", () => Promise.resolve({ ok: false, error: "Sudah diputus orang lain." }), "Sudah diputus orang lain."],
    ["galat server", () => tolak("Sudah diputus orang lain."), "Sudah diputus orang lain."],
    ["false", () => Promise.resolve(false), "Belum berhasil. Coba lagi."],
  ])("%s: tetap terbuka, alasan tidak hilang, tombol hidup lagi", async (_n, aksi, pesan) => {
    await mount(<Dialog aksi={aksi} />);
    await ketik("dlg-reason", "stok sudah habis"); await click("dlg-confirm");
    expect(q("dlg").textContent).toContain(pesan);
    expect(q("dlg-reason").value).toBe("stok sudah habis");
    expect(q("dlg-confirm").disabled).toBe(false);
  });
  test("berhasil: tertutup", async () => {
    await mount(<Dialog aksi={() => Promise.resolve({ ok: true })} />);
    await ketik("dlg-reason", "ya"); await click("dlg-confirm");
    expect(q("dlg")).toBeNull();
  });
});

describe("PD kas kecil", () => {
  const pasang = (status, permissions) => mount(<EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", legal_name: "PT Kain Suka Cita" }]}>
    <CashAdvanceDetail ca={{ id: "ca1", number: "PD-0003", status, entity_id: "ent_ksc", total_amount: 500000, lines: [], approvals: [], created_by: "Sari" }}
      currentUser={{ id: "u1", name: "Fina", permissions: { cash_advance: permissions } }} entities={[{ id: "ent_ksc", legal_name: "PT Kain Suka Cita" }]}
      onEdit={() => {}} onChanged={() => {}} flash={() => {}} /><ConfirmHost /></EntityScopeProvider>);
  test("cairkan ditolak server: jendela pencairan tetap terbuka dengan alasannya", async () => {
    mockPost.mockImplementation(() => tolak("Saldo Kas Kecil tidak cukup."));
    await pasang("approved", ["view", "disburse"]);
    await click("ca-disburse-btn"); await click("ca-disburse-confirm"); await click("ca-disburse-money-confirm-confirm");
    expect(q("ca-disburse-modal")).not.toBeNull();
    expect(q("ca-disburse-modal").textContent).toContain("Saldo Kas Kecil tidak cukup.");
  });
});

test("aturan naik ke atasan: gagal disimpan → isian tetap di jendela", async () => {
  const simpan = jest.fn(() => Promise.resolve({ ok: false, error: "Batas jam terlalu kecil." }));
  await mount(<EscalationPanel esc={{ enabled: true, after_hours: 4, min_severity: "warning", max_level: 2 }} stats={{}} perms={{ configure: true }} saving={false} onSave={simpan} />);
  await click("esc-edit");
  await ketik("esc-hours-input", "1");
  await click("esc-save-button");
  expect(simpan).toHaveBeenCalledTimes(1);
  expect(q("esc-modal").textContent).toContain("Batas jam terlalu kecil.");
  expect(q("esc-hours-input").value).toBe("1");
});

describe("membuat pesanan", () => {
  const noop = () => {};
  async function aksi(setNotice = jest.fn()) {
    const ref = {};
    const state = new Proxy({ user: null, token: "", auditFilters: {}, selectedCustomer: { id: "c1", name: "Toko" }, selectedAddress: "a1",
      cart: [{ product: { id: "p1", name: "Rayon", base_unit: "yard" }, quantity: 5, unit: "yard" }], data: {}, selectedEntity: "ent_ksc", entities: [], setNotice },
    { get: (t, k) => (k in t ? t[k] : noop) });
    function H() { ref.a = useAppActions(state); return null; }
    await mount(<H />);
    return ref.a;
  }
  test("server menolak: hasilnya gagal beserta kalimatnya, bukan pemberitahuan sekilas", async () => {
    const setNotice = jest.fn(); const a = await aksi(setNotice);
    mockPost.mockImplementation(() => tolak({ code: "X", message: "Stok tinggal 2 yard." }));
    let r; await act(async () => { r = await a.submitOrder({}); });
    expect(r).toEqual({ ok: false, error: "Stok tinggal 2 yard." });
    expect(setNotice).not.toHaveBeenCalled();
  });
  test("pesanan jadi walau daftar gagal dimuat ulang: hasilnya tetap berhasil", async () => {
    const a = await aksi();
    mockPost.mockResolvedValue({ data: { id: "so1", number: "SO-1", customer_name: "Toko" } });
    mockGet.mockImplementation(() => Promise.reject(new Error("jaringan putus")));
    let r; await act(async () => { r = await a.submitOrder({}); });
    expect(r.ok).toBe(true);
  });
});
