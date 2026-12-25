// P1-D (X2-A S-7) — di HP tidak ada sorot tetikus: menekan tombol mati memunculkan alasannya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AlasanTombolMati from "../AlasanTombolMati";
import RollReconcileSheet from "../RollReconcileSheet";

const mockToast = jest.fn();
jest.mock("../../hooks/use-toast", () => ({ toast: (...a) => mockToast(...a) }));
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { post: (...a) => mockPost(...a), get: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
const pasang = async (el) => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h);
  await act(async () => { root.render(el); }); await act(async () => { await new Promise((r) => setTimeout(r, 20)); }); };
const sentuh = (el, jenis = "touch") => { const e = new Event("pointerup", { bubbles: true }); e.pointerType = jenis; el.dispatchEvent(e); };
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; mockToast.mockReset(); });

test("alasan di tombol mati atau di pembungkusnya tampil saat disentuh", async () => {
  await pasang(<><AlasanTombolMati /><button disabled title="Pilih satu PT dulu" data-testid="a"><i data-testid="ikon" /></button>
    <span title="Belum ada barang"><button disabled data-testid="b">B</button></span></>);
  sentuh(document.querySelector("[data-testid=ikon]"));
  expect(mockToast.mock.calls[0][0].description).toBe("Pilih satu PT dulu");
  sentuh(document.querySelector("[data-testid=b]"));
  expect(mockToast.mock.calls[1][0].description).toBe("Belum ada barang");
});
test("tombol hidup, tetikus, tombol yang sedang memproses, dan nama tombol ikon tidak memunculkan apa-apa", async () => {
  await pasang(<><AlasanTombolMati /><button title="Simpan" data-testid="hidup">S</button><button disabled title="X" data-testid="mati">M</button>
    <button disabled aria-busy="true" title="X" data-testid="sibuk">P</button><button disabled title="Halaman berikutnya" aria-label="Halaman berikutnya" data-testid="ikon">›</button></>);
  const el = (id) => document.querySelector(`[data-testid=${id}]`);
  sentuh(el("hidup")); sentuh(el("mati"), "mouse"); sentuh(el("sibuk")); sentuh(el("ikon"));
  expect(mockToast).not.toHaveBeenCalled();
});
test("potong roll tanpa wewenang: alasannya tertulis di pilihannya", async () => {
  mockPost.mockResolvedValue({ data: [{ can_exact_cut: false, options: { exact_cut: { total_qty: 100, delta: 0, roll_count: 2, roll_lines: [], snapshot: [] } } }] });
  await pasang(<RollReconcileSheet open productId="p1" targetQty={100} baseUnit="yard" onClose={() => {}} onConfirm={() => {}} />);
  expect(document.querySelector("[data-testid=reconcile-option-exact_cut]").textContent).toContain("Potong roll hanya untuk yang berwenang");
});
