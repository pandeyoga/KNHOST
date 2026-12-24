// G5-D — pita "isi layar belum lengkap" dan daftar pilihan yang sangat panjang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PeringatanTerpotong from "../PeringatanTerpotong";
import KNSelect from "../KNSelect";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
global.ResizeObserver = global.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
let host; let root;
const gambar = async (el) => { await act(async () => { root.render(el); }); await flush(); };
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tandai = () => act(async () => { window.dispatchEvent(new CustomEvent("kn:data-terpotong")); });
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); };

test("pita muncul saat server menandai jawaban terpotong, sekali per layar", async () => {
  await gambar(<PeringatanTerpotong kunci="stok" />);
  expect(q("peringatan-terpotong")).toBeNull();
  await tandai();
  expect(q("peringatan-terpotong").textContent).toContain("belum lengkap");
  await klik("peringatan-terpotong-tutup");
  await tandai();
  expect(q("peringatan-terpotong")).toBeNull();   // sudah ditutup di layar ini
  await gambar(<PeringatanTerpotong kunci="harga" />);
  expect(q("peringatan-terpotong")).toBeNull();
  await tandai();
  expect(q("peringatan-terpotong")).not.toBeNull();
});

test("pilihan ke-4.000 ditemukan lewat kotak cari; yang digambar paling banyak 200", async () => {
  const opsi = Array.from({ length: 4000 }, (_, i) => ({ value: `t${i}`, label: `Artikel ${i}` }));
  const pilih = jest.fn();
  await gambar(<KNSelect data-testid="induk" value="t3000" options={opsi} onValueChange={pilih} />);
  await klik("induk");
  expect(document.querySelectorAll("[data-option-value]").length).toBe(200);
  expect(q("induk-option-t3000")).not.toBeNull();   // yang terpilih tetap terlihat
  expect(q("induk-sisa").textContent).toContain("3.800");
  await act(async () => {
    const el = q("induk-search");
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, "artikel 3999");
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush();
  await klik("induk-option-t3999");
  expect(pilih).toHaveBeenCalledWith("t3999");
});
