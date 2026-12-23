// PLB-T8 — permintaan pegang toko lepas: tombol di pemilih toko (Ajukan pegang / Menunggu keputusan / Batalkan permintaan),
// dialog alasan ≥ 5 huruf, dialog keputusan Admin Sales (setujui/tolak).
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));

/* eslint-disable import/first */
import TokoPicker from "../crm/picker/TokoPicker";
import ClaimDecisionDialog from "../crm/claims/ClaimDecisionDialog";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 6; i += 1) await act(async () => {});
}
const ubah = async (id, nilai) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, nilai);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const klik = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await act(async () => {}); };
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); mockPost.mockReset();
});

const dasar = { entity_id: "ent_ksc", entity_name: "Sukacita", code: "", verification_status: "belum", last_order_at: "", hari_sejak_belanja: null,
  assigned_sales_id: "", assigned_sales_name: "", kunci: "TOKO_LEPAS", relasi: "lepas", bisa_pilih: false, city: "Cimahi" };
const ROWS = [
  { ...dasar, id: "c1", name: "Toko Bebas", permintaan_pegang: null },
  { ...dasar, id: "c2", name: "Toko Diajukan Lain",
    permintaan_pegang: { id: "ccr_2", requested_by_id: "s2", requested_by_name: "Budi", milik_anda: false } },
  { ...dasar, id: "c3", name: "Toko Diajukan Saya",
    permintaan_pegang: { id: "ccr_3", requested_by_id: "s1", requested_by_name: "Sari", milik_anda: true } },
];
const envelope = (items) => ({ data: { items, total: items.length, page: 1, page_size: 30, has_more: false } });

test("baris lepas tanpa permintaan: Ajukan pegang membuka dialog alasan; alasan 4 huruf menonaktifkan kirim", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  mockPost.mockResolvedValue({ data: { id: "ccr_9", status: "diajukan" } });
  await mount(<TokoPicker entityId="ent_ksc" testId="tp" onPick={() => {}} />);
  expect(teks(q("tp-ajukan-c1"))).toBe("Ajukan pegang");
  expect(q("tp-claim")).toBeNull();
  await klik("tp-ajukan-c1");
  expect(q("tp-claim")).not.toBeNull();
  await ubah("tp-claim-reason", "abcd");
  expect(teks(q("tp-claim-reason-count"))).toBe("4/5 huruf");
  expect(q("tp-claim-submit").disabled).toBe(true);
  await ubah("tp-claim-reason", "dekat wilayah saya");
  expect(q("tp-claim-submit").disabled).toBe(false);
  mockGet.mockClear();
  await klik("tp-claim-submit");
  expect(mockPost).toHaveBeenCalledWith("/api/customers/c1/claim-requests", { reason: "dekat wilayah saya" });
  expect(q("tp-claim")).toBeNull();            // dialog tertutup
  expect(mockGet).toHaveBeenCalled();           // daftar dimuat ulang
  expect(teks(q("tp-info"))).toContain("Permintaan pegang Toko Bebas dikirim");
});

test("baris dengan permintaan: Menunggu keputusan nonaktif; milik sendiri: Batalkan permintaan", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  mockPost.mockResolvedValue({ data: { status: "dibatalkan" } });
  await mount(<TokoPicker entityId="ent_ksc" testId="tp" onPick={() => {}} />);
  const tunggu = q("tp-menunggu-c2");
  expect(teks(tunggu)).toBe("Menunggu keputusan");
  expect(tunggu.disabled).toBe(true);
  expect(q("tp-ajukan-c2")).toBeNull();
  expect(teks(q("tp-batalkan-c3"))).toBe("Batalkan permintaan");
  expect(q("tp-menunggu-c3")).toBeNull();
  await klik("tp-batalkan-c3");
  expect(mockPost).toHaveBeenCalledWith("/api/customer-claims/ccr_3/cancel");
});

test("onAjukanPegang dari pemanggil menggantikan dialog bawaan", async () => {
  mockGet.mockResolvedValue(envelope(ROWS));
  const onAjukanPegang = jest.fn();
  await mount(<TokoPicker entityId="ent_ksc" testId="tp" onPick={() => {}} onAjukanPegang={onAjukanPegang} />);
  await klik("tp-ajukan-c1");
  expect(onAjukanPegang).toHaveBeenCalledWith(expect.objectContaining({ id: "c1" }));
  expect(q("tp-claim")).toBeNull();
});

test("dialog keputusan: bawaan Setujui, alasan ≥ 5 huruf, kirim ke decide", async () => {
  mockPost.mockResolvedValue({ data: { status: "disetujui" } });
  const onDone = jest.fn();
  await mount(<ClaimDecisionDialog permintaan={{ id: "ccr_1", customer_name: "Toko Maju", requested_by_name: "Sari", reason: "dekat rumah" }}
    onClose={() => {}} onDone={onDone} />);
  expect(teks(q("claim-decision-alasan-pengaju"))).toBe("Alasan pengaju: dekat rumah");
  expect(q("claim-decision-submit").disabled).toBe(true);
  await ubah("claim-decision-reason", "wilayah sesuai");
  expect(q("claim-decision-submit").disabled).toBe(false);
  await klik("claim-decision-submit");
  expect(mockPost).toHaveBeenCalledWith("/api/customer-claims/ccr_1/decide", { aksi: "setujui", reason: "wilayah sesuai" });
  expect(onDone).toHaveBeenCalledWith("Permintaan pegang Toko Maju disetujui.");
});

test("dialog keputusan: Tolak, dan 409 KASUS_SUDAH_DIPUTUS tampil di pop-up + onStale", async () => {
  const galat = { response: { status: 409, data: { detail: { code: "KASUS_SUDAH_DIPUTUS", message: "Kasus ini sudah diputus oleh Adi. Muat ulang daftar." } } } };
  mockPost.mockRejectedValue(galat);
  const onStale = jest.fn(); const onDone = jest.fn();
  await mount(<ClaimDecisionDialog permintaan={{ id: "ccr_1", customer_name: "Toko Maju", requested_by_name: "Sari" }}
    onClose={() => {}} onDone={onDone} onStale={onStale} />);
  await klik("claim-aksi-tolak");
  await ubah("claim-decision-reason", "belum waktunya");
  await klik("claim-decision-submit");
  expect(mockPost).toHaveBeenCalledWith("/api/customer-claims/ccr_1/decide", { aksi: "tolak", reason: "belum waktunya" });
  expect(document.body.textContent).toContain("Kasus ini sudah diputus oleh Adi. Muat ulang daftar.");
  expect(onStale).toHaveBeenCalled();
  expect(onDone).not.toHaveBeenCalled();
});
