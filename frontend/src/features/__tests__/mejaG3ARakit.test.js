// G3-A (06-D1) — Meja Saya dirakit dari izin kerja: pilihan halaman awal "Meja Saya" di editor Sifat peran dihitung dengan
// predikat yang SAMA dengan server (`role_registry.home_allowed`): kategori kerja (tata letak bawaan) ATAU salah satu
// alternatif izin kerja `requires_alt` (semua pasangannya wajib). Dulu `needs_category` saja: peran tanpa kategori yang
// memegang izin menyetujui PO tidak bisa memilih Meja Saya, dan servernya menjawab 404.
import { CATEGORY_EFFECT, homeAllowed } from "../settings/entities/RoleTraitsPanel";

const MEJA_SAYA = {
  view: "my-desk", label: "Meja Saya", requires: null, needs_category: false, or_category: true,
  requires_alt: [[["purchase_order", "approve"], ["purchase_order", "view"]], [["design_request", "deliver"], ["design_request", "view"]]],
};

test("izin kerja lengkap → boleh; izin kerja tanpa izin lihatnya → tidak", () => {
  expect(homeAllowed(MEJA_SAYA, { purchase_order: ["view", "approve"] }, "")).toBe(true);
  expect(homeAllowed(MEJA_SAYA, { design_request: ["view", "deliver"] }, "")).toBe(true);
  expect(homeAllowed(MEJA_SAYA, { purchase_order: ["approve"] }, "")).toBe(false);
  expect(homeAllowed(MEJA_SAYA, { customer: ["view"] }, "")).toBe(false);
});

test("kategori kerja terisi = tata letak bawaan → boleh walau tanpa izin kerja", () => {
  expect(homeAllowed(MEJA_SAYA, { customer: ["view"] }, "gudang")).toBe(true);
});

test("pilihan lama ber-needs_category tetap dihormati", () => {
  const lama = { view: "my-desk", requires: null, needs_category: true };
  expect(homeAllowed(lama, { purchase_order: ["view", "approve"] }, "")).toBe(false);
  expect(homeAllowed(lama, {}, "sales")).toBe(true);
});

test("kalimat akibat kategori 'Tidak ada' tidak lagi berkata 'tidak punya Meja Saya'", () => {
  expect(CATEGORY_EFFECT[""]).not.toMatch(/tidak punya Meja Saya/);
  expect(CATEGORY_EFFECT[""]).toMatch(/Meja Saya berisi antrean yang izin kerjanya dipegang/);
});
