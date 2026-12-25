// P1-D (X2-A S-11) — alasan selisih bayar dipilih orangnya. Dulu "Dipotong biaya bank" terisi sendiri untuk setiap kurang bayar,
// sehingga pelanggan yang membayar setengah tercatat sebagai potongan bank bila kasir langsung menekan Simpan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PaymentVarianceDialog from "../PaymentVarianceDialog";

jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: () => Promise.resolve({ data: {} }), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../components/KNSelect", () => (p) => (
  <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange(e.target.value)}>
    <option value="" />{(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>));
jest.mock("@/components/KNDatePicker", () => () => null);
jest.mock("../../../../config/paymentMethods", () => ({ __esModule: true, canonicalMethod: (m, d) => m || d, usePaymentMethods: () => ({ methods: [] }) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const REASONS = [{ code: "bank_charge", label: "Dipotong biaya bank" }, { code: "partial_payment_agreed", label: "Bayar sebagian (disepakati)" },
  { code: "customer_overtransfer", label: "Pelanggan kelebihan transfer" }];
const OPSI = [{ value: "outstanding", label: "Biarkan sisa ditagih", help: "h", impact: "i", available: true, default: true }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
let root;
async function pasang(delta, onConfirm) {
  const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h);
  await act(async () => { root.render(<PaymentVarianceDialog reasons={REASONS} onCancel={() => {}} onConfirm={onConfirm}
    assessment={{ delta, funds: 500000, expected: 500000 - delta, direction: delta < 0 ? "under" : "over", options: OPSI }} />); });
  await act(async () => {});
}
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; });

test.each([[-500000, "Bayar sebagian (disepakati)"], [20000, "Pelanggan kelebihan transfer"]])(
  "selisih %p: alasan kosong, Simpan mati berketerangan; yang lazim hanya disebut", async (delta, lazim) => {
    const kirim = jest.fn();
    await pasang(delta, kirim);
    expect(q("pv-reason").value).toBe("");
    expect(q("pv-submit").disabled).toBe(true);
    expect(q("pv-reason-hint").textContent).toContain(lazim);
    expect(q("pv-reason-hint").textContent).not.toMatch(/server/i);
    expect(q("pv-blocked").textContent).toMatch(/pilih alasan/i);
    await act(async () => { const el = q("pv-reason"); el.value = "partial_payment_agreed"; el.dispatchEvent(new Event("change", { bubbles: true })); });
    expect(q("pv-submit").disabled).toBe(false);
    expect(q("pv-blocked")).toBeNull();
    await act(async () => { q("pv-submit").click(); });
    expect(kirim).toHaveBeenCalledWith(expect.objectContaining({ kind: "outstanding", reason_code: "partial_payment_agreed" }));
  });
