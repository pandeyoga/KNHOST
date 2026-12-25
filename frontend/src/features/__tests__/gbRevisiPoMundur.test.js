// Revisi PO milik pesanan khusus yang tanggalnya mundur wajib menyebut sebabnya: sales membaca sebab itu, bukan alasan revisinya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { get: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } }, API: "/api",
}));
jest.mock("../../hooks/useUomConversions", () => ({ __esModule: true, default: () => ({}) }));
jest.mock("../../components/SiteSelect", () => ({ __esModule: true, default: () => null }));
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true, default: ({ value, onChange, "data-testid": id }) => <input data-testid={id} value={value} onChange={(e) => onChange(e.target.value)} />,
}));
jest.mock("../../components/KNSelect", () => ({
  __esModule: true,
  default: ({ options = [], value, onValueChange, "data-testid": id }) => (
    <select data-testid={id} value={value} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  ),
}));
import POAmendModal from "../admin/po/POAmendModal";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const isi = async (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
const PO = { id: "po1", po_number: "PO-1", version: 2, supplier_id: "s1", expected_delivery_date: "2027-01-10",
  items: [{ product_id: "p1", sku: "A", product_name: "Kain", quantity: 10, unit: "yard", price: 1000 }] };
let akar, kotak, kirim;
const buka = async (po) => {
  kirim = jest.fn();
  kotak = document.createElement("div"); document.body.appendChild(kotak); akar = createRoot(kotak);
  await act(async () => { akar.render(<POAmendModal po={po} onSubmit={kirim} onClose={() => {}} />); });
  await isi(q("po-amend-reason"), "harga naik dari CV Maju");
};
afterEach(async () => { await act(async () => akar.unmount()); kotak.remove(); });

test("PO pesanan khusus yang mundur: tidak terkirim sebelum sebabnya dipilih, lalu sebabnya ikut terkirim", async () => {
  await buka({ ...PO, special_order_id: "od1" });
  expect(q("po-amend-sebab")).toBeNull();
  await isi(q("po-amend-eta"), "2027-01-20");
  expect(q("po-amend-sebab")).not.toBeNull();
  await act(async () => q("po-amend-submit").click());
  expect(kirim).not.toHaveBeenCalled();
  await isi(q("po-amend-sebab"), "pengiriman");
  await act(async () => q("po-amend-submit").click());
  expect(kirim.mock.calls[0][0]).toMatchObject({ sebab_mundur: "pengiriman", expected_delivery_date: "2027-01-20" });
});

// G1-H (tinjauan 6) — PO yang sisanya ditutup dan masih menunggu persetujuan: penutupannya bisa diurungkan ke jumlah yang berlaku.
test("PO yang menunggu persetujuan: sisa yang ditutup bisa diurungkan, dan perubahan lain tidak menghapus persetujuannya", async () => {
  const potret = (quantity, status_before) => ({ snapshot_before: { status_before, items: [{ sku: "A", quantity }] } });
  await buka({ ...PO, status: "waiting_approval", items: [{ ...PO.items[0], quantity: 6, received_qty: 6 }],
    amendments: [potret(12, "pending"), potret(10, "partial"), potret(6, "waiting_approval")] });
  expect(q("po-amend-reapproval-warning").textContent).toContain("masih menunggu persetujuan");
  expect(q("po-amend-item-close-0").textContent).toBe("Sisa 4 yard ditutup, 10 → 6. Urungkan");
  await act(async () => q("po-amend-item-close-undo-0").click());
  await act(async () => q("po-amend-submit").click());
  expect(kirim.mock.calls[0][0].items[0].quantity).toBe(10);
});

test("PO biasa atau yang tanggalnya maju tidak ditanya sebabnya", async () => {
  await buka(PO);
  await isi(q("po-amend-eta"), "2027-01-20");
  expect(q("po-amend-sebab")).toBeNull();
  await act(async () => q("po-amend-submit").click());
  expect(kirim.mock.calls[0][0].sebab_mundur).toBe("");
});
