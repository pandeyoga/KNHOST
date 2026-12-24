// G3-A (06-D1) — Meja Saya dirakit dari izin kerja: pilihan halaman awal "Meja Saya" di editor Sifat peran dihitung dengan
// predikat yang SAMA dengan server (`role_registry.home_allowed`): kategori kerja (tata letak bawaan) ATAU salah satu
// alternatif izin kerja `requires_alt` (semua pasangannya wajib). Dulu `needs_category` saja: peran tanpa kategori yang
// memegang izin menyetujui PO tidak bisa memilih Meja Saya, dan servernya menjawab 404.
import { CATEGORY_EFFECT, homeAllowed } from "../settings/entities/RoleTraitsPanel";
import { badgeLabel, DEFAULT_QUEUE_META, queueMeta, rowLink } from "../sales_admin/workDeskApi";

const MEJA_SAYA = {
  view: "my-desk", label: "Kotak Kerja", requires: null, needs_category: false, or_category: true,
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

test("kalimat akibat kategori 'Tidak ada' tidak berkata 'tidak punya Kotak Kerja' (G8-B: nama layarnya kini Kotak Kerja)", () => {
  expect(CATEGORY_EFFECT[""]).not.toMatch(/tidak punya Kotak Kerja/);
  expect(CATEGORY_EFFECT[""]).toMatch(/Kotak Kerja berisi antrean yang izin kerjanya dipegang/);
});

// G3-A T2 (M43 a) — antrean kasir di Meja Saya membuka layar yang sama dengan baris Meja Keuangan (Opname Kas tersaring
// rekening baris), bukan jatuh ke daftar pesanan (cadangan `ROW_TARGET.sales_order` untuk `ref_type` tak dikenal).
test("baris opname kas di Meja Saya → Opname Kas tersaring rekening", () => {
  const row = { ref_type: "bank_account", ref_id: "acc1", account_id: "acc1", number: "Kas Kasir" };
  expect(rowLink(row, "opname_kas_jatuh_tempo", "me")).toEqual({
    view: "cash-counts", nav_id: "cash-bank", focus_type: "bank_account", focus_id: "acc1", number: "Kas Kasir", tab: undefined });
  expect(rowLink(row, "opname_kas_jatuh_tempo", "finance").view).toBe("cash-counts");
});

// G3-A T4 (N10-04) — kartu "SPK makloon mendekati / lewat tenggat" di Meja MD: ikon sendiri dan lencana berbahasa
// Indonesia (bukan kata mentah server).
test("kartu tenggat makloon punya ikon & lencana", () => {
  expect(queueMeta("makloon_tenggat")).not.toBe(DEFAULT_QUEUE_META);
  expect(badgeLabel("lewat tenggat")).toBe("Lewat tenggat");
  expect(badgeLabel("mendekati tenggat")).toBe("Mendekati tenggat");
});
