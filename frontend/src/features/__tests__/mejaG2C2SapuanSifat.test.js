// G2-C2 T9 (SW-06) — uji pengunci sapuan BERBASIS SIFAT. `mejaG3SapuanPagar.test.js` memakai empat himpunan izin tulisan
// tangan; di sini himpunan izin dibangkitkan acak dengan benih tetap (dicatat di nama kasus, bisa diulang), lalu tiga meja
// dirender, setiap antrean, baris & tombol panel/pop-up diklik, dan mock GET menjawab 403 menurut PETA endpoint → izin yang dibaca dari
// router (`scripts/audit_sales_roles_ux.py --ekspor-peta`, berkas `data/petaEndpointIzin.json`, dijaga tidak basi oleh
// `backend/tests_mem/test_G2C2_T5_sapuan_alat.py`). Jawaban meja mengikuti saringan server (`izin` tiap antrean).
// Lulus bila NOL panggilan yang server tolak (kecuali TEMUAN_DIKETAHUI, masing-masing beralasan).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import RoleDesk from "../desks/RoleDesk";
import SalesAdminDesk from "../sales_admin/SalesAdminDesk";
import FinanceDesk from "../finance/FinanceDesk";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { forgetDocEntities } from "../../services/docEntityRegistry";
import PETA from "./data/petaEndpointIzin.json";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), patch: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setActiveEntity: () => {}, setAuthToken: () => {},
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: () => {} }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

// ── peta endpoint → izin ────────────────────────────────────────────────────────────────────────────────────────────
const ATURAN = Object.entries(PETA).map(([k, syarat]) => {
  const [metode, path] = k.split(" ");
  return { metode, seg: path.split("/").filter(Boolean), syarat };
}).sort((a, b) => b.seg.filter((s) => s !== "*").length - a.seg.filter((s) => s !== "*").length);
const pegang = (perms, [r, a]) => ((perms || {})[r] || []).includes(a) || ((perms || {})[r] || []).includes("*");
export function syaratGet(url) {
  const seg = String(url).replace(/^\/api/, "").split("?")[0].split("/").filter(Boolean);
  return ATURAN.find((x) => x.metode === "GET" && x.seg.length === seg.length
    && x.seg.every((s, i) => s === "*" || s === seg[i]))?.syarat || null;
}
export function bolehGet(url, perms) {
  const s = syaratGet(url);
  if (!s) return true;
  return s.semua.every((p) => pegang(perms, p)) && (!s.salah_satu.length || s.salah_satu.some((p) => pegang(perms, p)));
}

// ── pembangkit izin acak bernih (mulberry32) ────────────────────────────────────────────────────────────────────────
function acak(seed) {
  let t = seed >>> 0;
  return () => { t += 0x6D2B79F5; let r = Math.imul(t ^ (t >>> 15), 1 | t); r ^= r + Math.imul(r ^ (r >>> 7), 61 | r);
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296; };
}
const KOLAM = [
  ["order", "view"], ["order", "confirm"], ["order", "update"], ["order", "approve"], ["order", "verify"],
  ["purchase_order", "view"], ["purchase_order", "approve"], ["sales_return", "view"], ["sales_return", "approve"],
  ["purchase_return", "view"], ["price_approval", "view"], ["price_approval", "approve"], ["design_request", "view"],
  ["wms", "view"], ["wms", "approve"], ["logistics", "view"], ["inspection", "view"], ["document", "print"],
  ["internal_request", "view"], ["internal_request", "convert"], ["internal_request", "reject"], ["customer", "view"],
  ["sales_force", "assign"], ["ar_receipt", "create"], ["payment_variance", "decide"], ["tax_invoice", "create"],
  ["penalty", "issue"], ["cash", "create"], ["cash", "view"], ["cash_advance", "view"], ["accounting", "view"],
  ["sample_order", "approve_payment"], ["vendor_bill", "view"], ["contra_bon", "view"], ["od_pricing", "lock"],
  ["ar_receipt", "view"], ["payment_variance", "view"],
];
export function izinAcak(seed) {
  const r = acak(seed); const perms = {};
  for (const [res, act] of KOLAM) if (r() < 0.35) perms[res] = [...(perms[res] || []), act];
  return perms;
}

// ── jawaban meja = saringan server (tabel antrean → izin, bentuk `izin` jawaban server) ─────────────────────────────
const S = (...p) => p.map((x) => [x]);
const baris = (id, over) => ({ ref_type: "sales_order", ref_id: id, number: id.toUpperCase(), title: "Toko Uji", value: 1000,
  age_days: 2, entity_id: "ent_ksc", action: "Lihat", action_kind: "open", ...over });
const ME = [
  { id: "so_acc", izin: S(["order", "view"]), rows: [baris("so1", { action: "Putuskan" })] },
  { id: "po_acc", izin: S(["purchase_order", "view"]), rows: [baris("po1", { ref_type: "purchase_order", action: "Putuskan" })] },
  { id: "retur_acc", izin: S(["sales_return", "view"], ["purchase_return", "view"]),
    rows: [baris("sr1", { ref_type: "sales_return", action: "Putuskan" })] },
  { id: "harga_khusus", izin: S(["price_approval", "view"]), rows: [baris("pa1", { ref_type: "price_approval", action: "Putuskan" })] },
  { id: "so_menunggu", izin: S(["order", "view"]), rows: [baris("so2")] },
  { id: "tugas_wms", izin: S(["wms", "view"]), rows: [baris("t1", { ref_type: "wms_task", action: "Kerjakan" })] },
  { id: "desain_saya", izin: S(["design_request", "view"]), rows: [baris("dr1", { ref_type: "design_request", action: "Kerjakan" })] },
  { id: "kiriman", izin: S(["logistics", "view"]), rows: [baris("sj1", { ref_type: "shipment", action: "Antar" })] },
];
const SA = [
  { id: "perlu_verifikasi", izin: [[["order", "confirm"]]], rows: [baris("so3", { action: "Periksa & lepas", action_kind: "verify" })] },
  { id: "siap_cetak_dokumen", izin: [[["order", "confirm"], ["document", "print"]]], rows: [baris("so4", { action: "Cetak", action_kind: "print" })] },
  { id: "retur", izin: [[["order", "confirm"], ["sales_return", "view"]]], rows: [baris("sr2", { ref_type: "sales_return", action: "Proses" })] },
  { id: "permintaan_internal", izin: [[["order", "confirm"], ["internal_request", "view"]]],
    rows: [baris("pin1", { ref_type: "internal_request", action: "Tindak" })] },
  { id: "pelanggan_tanpa_sales", izin: [[["order", "confirm"], ["customer", "view"]]],
    rows: [baris("c1", { ref_type: "customer", action: "Tetapkan sales" })] },
];
const FIN = [
  { id: "uang_masuk", izin: [[["ar_receipt", "create"], ["ar_receipt", "view"]]],
    rows: [baris("cus1", { ref_type: "customer", order_id: "so5", action: "Catat kwitansi", action_kind: "receipt" })] },
  { id: "selisih_bayar", izin: [[["payment_variance", "decide"], ["payment_variance", "view"]]],
    rows: [baris("rc1", { ref_type: "ar_receipt", action: "Putuskan", action_kind: "decide_variance" })] },
  { id: "siap_faktur_pajak", izin: S(["tax_invoice", "create"]), rows: [baris("so6", { action: "Terbitkan", action_kind: "issue_tax" })] },
  { id: "jatuh_tempo", izin: S(["accounting", "view"], ["penalty", "issue"]), rows: [baris("so7", { customer_id: "cus2" })] },
  { id: "opname_kas_jatuh_tempo", izin: [[["cash", "create"], ["cash", "view"]]],
    rows: [baris("ba1", { ref_type: "bank_account", action: "Opname", account_id: "ba1", cash_type: "kasir", jarak_hari: 1 })] },
  { id: "lpj_uang_muka_lewat_tenggat", izin: S(["cash_advance", "view"]), rows: [baris("pd1", { ref_type: "cash_advance" })] },
];
const tersaring = (qs, perms) => qs.filter((q) => q.izin.some((alt) => alt.every((p) => pegang(perms, p))))
  .map((q) => ({ ...q, label: q.id, count: q.rows.length }));

/** Panggilan yang server TOLAK menurut peta, tetapi diterima di sini sebagai TEMUAN (bukan pagar layar yang hilang). */
const TEMUAN_DIKETAHUI = [
  // G3-A — dulu "/payment-variances/meta": form Terima pembayaran memuat alasan selisih, pemegang izin kwitansi tanpa
  // `payment_variance.view` ditolak. Kini pintunya `payment_variance.view` ATAU `ar_receipt.create` (peta dibangkitkan
  // ulang) — tidak ada temuan yang dimaafkan.
];

const ditolak = [];
function pasangMock(perms, deskPath, queues) {
  mockGet.mockImplementation((u) => {
    const url = String(u);
    if (url.includes(deskPath)) return Promise.resolve({ data: { queues, not_my_desk: [] } });
    if (!bolehGet(url, perms)) {
      ditolak.push(url.replace(/^\/api/, "").split("?")[0]);
      return Promise.reject(Object.assign(new Error("403"), { response: { status: 403, data: { detail: "Ditolak" } } }));
    }
    return Promise.resolve({ data: {} });
  });
}

let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(
    <EntityScopeProvider selectedEntity="ent_ksc" entities={[{ id: "ent_ksc", short_name: "KSC" }]}>{el}</EntityScopeProvider>); });
  for (let i = 0; i < 4; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}
const klikSemua = async (sel) => {
  for (const el of Array.from(document.body.querySelectorAll(sel))) {
    await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  }
};
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; mockGet.mockReset(); sessionStorage.clear(); forgetDocEntities();
  ditolak.length = 0;
});

const BENIH = Array.from({ length: 10 }, (_, i) => 1009 + i * 7919);
const MEJA = [
  ["Meja Saya", "/desks/me", ME, (perms) => <RoleDesk desk="me" currentUser={{ role: "sintetis", permissions: perms }} onOpenDocument={() => {}} />],
  ["Meja Admin Sales", "/sales-admin/desk", SA, (perms) => <SalesAdminDesk currentUser={{ role: "sintetis", permissions: perms }} selectedEntity="ent_ksc" />],
  ["Meja Keuangan", "/finance/desk", FIN, (perms) => <FinanceDesk currentUser={{ role: "sintetis", permissions: perms }} selectedEntity="ent_ksc" />],
];
const KASUS = MEJA.flatMap(([nama, path, qs, el]) => BENIH.map((b) => [nama, b, path, qs, el]));

test("peta endpoint → izin terbaca dan memuat pintu meja", () => {
  expect(syaratGet("/api/finance/desk")?.salah_satu).toEqual(expect.arrayContaining([["tax_invoice", "create"]]));
  expect(bolehGet("/api/finance/desk", { tax_invoice: ["create"] })).toBe(true);
  expect(bolehGet("/api/finance/desk", { customer: ["view"] })).toBe(false);
  expect(izinAcak(1009)).toEqual(izinAcak(1009));
});

test.each(KASUS)("%s · benih %i: nol panggilan yang server tolak", async (_nama, benih, path, qs, el) => {
  const perms = izinAcak(benih);
  pasangMock(perms, path, tersaring(qs, perms));
  await mount(el(perms));
  // T-08 — Meja Peran: satu antrean terbuka sekali waktu, jadi tiap antrean dibuka, tiap barisnya dipilih, lalu semua tombol di panel kerjanya ditekan.
  for (const id of Array.from(document.body.querySelectorAll('button[data-testid*="-queue-"]')).map((b) => b.dataset.testid)) {
    await klikSemua(`[data-testid="${id}"]`);
    await klikSemua('tr[data-testid*="-row-"]');
    await klikSemua('[data-testid$="-kerja"] button');
  }
  await klikSemua('[data-testid*="-row-"] button');
  await klikSemua('[data-testid*="-row-"]');
  await klikSemua('[role="dialog"] button');
  const tak = ditolak.filter((u) => !TEMUAN_DIKETAHUI.some((t) => u === t));
  expect({ benih, perms, ditolak: [...new Set(tak)].sort() }).toEqual({ benih, perms, ditolak: [] });
});
