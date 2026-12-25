// P1-E butir 5 — K-3: sesudah uang tersimpan semua angka yang tampil ikut segar lewat satu sinyal. M-1: kartu harga khusus di HP
// menyebut "di bawah batas harga" dan menampilkan buktinya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import http from "../../services/apiClient";
import { JEDA_GABUNG_MS, PINTU_UANG, mengubahUang } from "../../services/perubahanUang";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import Supplier360Panel from "../../features/purchasing/Supplier360Panel";
import MobileApprovalInbox from "../../features/mobile/MobileApprovalInbox";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host; let root; let minta; let jawab; const asli = http.defaults.adapter;
const jeda = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); await jeda(20); };
beforeEach(() => {
  minta = []; jawab = () => ({}); Element.prototype.scrollTo = () => {};
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  http.defaults.adapter = async (c) => { minta.push(`${c.method} ${c.url}`); return { data: jawab(c), status: 200, statusText: "OK", headers: {}, config: c }; };
});
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; http.defaults.adapter = asli; });

test("bayar pemasok, kwitansi, dan kas dikenali; pratinjau dan simpanan lain tidak", () => {
  ["/api/vendor-bills/vb1/pay", "/api/contra-bons/cb1/pay-from-bank-line/l1", "/api/ar-receipts", "/api/supplier-prepayments", "/api/customers/c1/payment-reports"]
    .forEach((u) => expect([u, mengubahUang("post", `http://x${u}`)]).toEqual([u, true]));
  ["/api/ar-receipts/preview", "/api/products", "/api/notifications/read-all"].forEach((u) => expect([u, mengubahUang("post", u)]).toEqual([u, false]));
  expect(mengubahUang("get", "/api/vendor-bills/vb1")).toBe(false);
  expect(new Set(PINTU_UANG).size).toBe(PINTU_UANG.length);
});

test("beberapa simpanan beruntun menjadi satu sinyal; yang ditolak tidak bersinyal", async () => {
  const f = jest.fn(); window.addEventListener(MUAT_ULANG_EVENT, f);
  await http.post("/api/vendor-bills/a/pay", {}); await http.post("/api/vendor-bills/b/pay", {});
  await jeda(JEDA_GABUNG_MS + 60); expect(f).toHaveBeenCalledTimes(1);
  http.defaults.adapter = async (c) => { const e = new Error("409"); e.config = c; e.response = { status: 409, headers: {}, data: { detail: "sudah lunas" } }; throw e; };
  await http.post("/api/vendor-bills/a/pay", {}).catch(() => {});
  await jeda(JEDA_GABUNG_MS + 60); expect(f).toHaveBeenCalledTimes(1);
  window.removeEventListener(MUAT_ULANG_EVENT, f);
});

test("kartu pemasok: sesudah bayar, posisi bersih sama dengan saldo hutangnya", async () => {
  let sisa = 20878500;
  jawab = (c) => {
    if (/net-position/.test(c.url)) return { single_entity: true, by_entity: [{ entity_id: "e1", hutang: sisa, net: sisa }] };
    if (/\/360$/.test(c.url)) return { id: "s1", name: "PT Benang", entity_id: "e1", sections_allowed: [], payables: { ap_total: sisa, overdue: 0 } };
    return { items: [], total: 0 };
  };
  await mount(<Supplier360Panel supplierId="s1" selectedEntity="e1" currentUser={{ permissions: { vendor_bill: ["*"], supplier: ["*"] } }} />);
  const n = (pola) => minta.filter((m) => pola.test(m)).length;
  expect([n(/\/360$/), n(/net-position/)]).toEqual([1, 1]);
  sisa = 19878500; await act(async () => { await http.post("/api/vendor-bills/vb6/pay", { amount: 1000000 }); });
  await jeda(JEDA_GABUNG_MS + 80);
  expect([n(/\/360$/), n(/net-position/)]).toEqual([2, 2]);
  expect(host.textContent).not.toContain("20.878.500");
});

test("kartu harga khusus di HP: di bawah batas disebut, buktinya tampil", async () => {
  const harga = { id: "pa1", customer_name: "Toko Rama", product_name: "Summer", requested_price: 17500, normal_price: 25000, unit: "yard", min_quantity: 0,
    scope: "standing", discount_percent: 30, status: "pending", guard: { floor: 22500, below_floor: true, reasons: [] },
    attachments: [{ id: "a1", original_filename: "chat.jpg", content_type: "image/jpeg" }] };
  await mount(<MobileApprovalInbox pending={{ prices: [harga], specials: [], errors: {}, reload: () => {}, loading: false }} />);
  const isi = host.querySelector("[data-testid$='-isi-pa1']");
  expect(isi.textContent).toContain("Di bawah batas harga"); expect(isi.textContent).toContain("22.500");
  expect(isi.textContent).not.toContain("0 yard");
  expect(host.querySelector("[data-testid='mo-harga-bukti-pa1-thumb-0']")).not.toBeNull();
});
