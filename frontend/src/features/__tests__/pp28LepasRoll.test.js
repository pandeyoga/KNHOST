// PP-28 — Lepas semua roll dan Pesan ulang barangnya: siapa yang melihat tombolnya, kalimatnya, dan status pesanan tanpa roll.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockPost = jest.fn(), mockAlasan = jest.fn(), mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { post: (...a) => mockPost(...a), get: (...a) => mockGet(...a), defaults: { headers: { common: {} } } } }));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askReason: (...a) => mockAlasan(...a), askConfirm: jest.fn() }));
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn(), notifyError: jest.fn() }));

import TombolRoll, { CatatanDilepas } from "../orders/TombolRoll";
import { notifySuccess } from "../../utils/feedback";
import { deriveStageSub, getSubStatus, labelAlasan, masaPesanBerjalan, menungguPutusan, subStatusLabel } from "../../utils/soStatus";
import { kalimatKekurangan, namaKekurangan } from "../orders/soStatusView";
import PasokanPesanan from "../orders/PasokanPesanan";
import { GateSummary, tungguCair } from "../orders/DispatchPaymentGatePanel";
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";
import { barisUnduhBarang, kolomPemegang, kolomPendingBarang, teksKedatangan } from "../sales_admin/keepPendingKolom";
import { kalimatBatas, teksTahan } from "../../utils/keepPending";

if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const klik = async (el) => { await act(async () => { el.click(); }); await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
let root;
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
}
afterEach(async () => { await act(async () => { root?.unmount(); }); root = null; document.body.innerHTML = ""; [mockPost, mockAlasan, mockGet, notifySuccess].forEach((m) => m.mockReset()); });

const SALES = { order: ["view", "update"] }, ADMIN_SALES = { order: ["view", "update"], inventory: ["pegging"] };
const ADA = { id: "s1", number: "SO-1", customer_name: "Toko A", status: "reserved", allocations: [{ quantity: 60 }], backorders: [] };
const KOSONG = { ...ADA, status: "waiting_stock", has_backorder: true, allocations: [], backorders: [{ backorder_qty: 60, status: "waiting_stock", stok_sejak: "2026-12-29T01:00:00+00:00" }],
  reservation_releases: [{ by: "Dewi", at: "2026-12-29T01:00:00+00:00", reason: "toko menunda" }] };

test("yang memegang roll: hanya pemegang izin pemenuhan melihat Lepas semua roll, dan alasannya ditanyakan", async () => {
  await mount(<TombolRoll order={ADA} perms={SALES} />);
  expect(q("lepas-semua-tombol-s1")).toBeNull();
  await act(async () => { root.unmount(); });
  const selesai = jest.fn();
  await mount(<TombolRoll order={ADA} perms={ADMIN_SALES} onDone={selesai} />);
  mockAlasan.mockResolvedValueOnce(null);
  await klik(q("lepas-semua-tombol-s1"));
  expect(mockPost).not.toHaveBeenCalled(); expect(selesai).not.toHaveBeenCalled();
  mockAlasan.mockResolvedValueOnce("toko menunda"); mockPost.mockResolvedValueOnce({ data: { status: "waiting_stock" } });
  await klik(q("lepas-semua-tombol-s1"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/s1/items/semua/release-rolls", { roll_ids: [], reason: "toko menunda" });
  expect(selesai).toHaveBeenCalledTimes(1);
});

test("ditolak: kalimat server tetap tampil dan pesanannya dimuat ulang", async () => {
  const selesai = jest.fn();
  await mount(<TombolRoll order={ADA} perms={ADMIN_SALES} onDone={selesai} />);
  mockAlasan.mockResolvedValueOnce("toko menunda");
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: "Roll hanya bisa dilepas sebelum pesanannya dikonfirmasi atau diambil gudang." } } });
  await klik(q("lepas-semua-tombol-s1"));
  expect(q("tombol-roll-error").textContent).toMatch(/sebelum pesanannya dikonfirmasi/);
  expect(selesai).toHaveBeenCalledTimes(1);
});

test("sudah dilepas: sales bisa memesan ulang; siapa dan alasannya tertulis; jumlahnya disebut jujur", async () => {
  await mount(<><CatatanDilepas order={KOSONG} /><TombolRoll order={KOSONG} perms={SALES} /></>);
  expect(q("order-barang-dilepas").textContent).toMatch(/dilepas oleh Dewi .*alasannya: toko menunda/);
  mockPost.mockResolvedValueOnce({ data: { ditahan: 40, kurang: 20, status: "reserved" } });
  await klik(q("pesan-ulang-tombol-s1"));
  expect(mockPost).toHaveBeenCalledWith("/api/sales-orders/s1/extend-reservation", { pesan_ulang: true });
  expect(notifySuccess.mock.calls[0][1]).toMatch(/Ditahan 40, masih ditunggu 20/);
});

test("barang lainnya sudah di gudang: sisa yang dilepas masih bisa dipesan ulang, rollnya tidak bisa dilepas lagi", async () => {
  await mount(<TombolRoll order={{ ...KOSONG, status: "confirmed", allocations: [{ quantity: 40 }] }} perms={ADMIN_SALES} />);
  expect(q("pesan-ulang-tombol-s1")).not.toBeNull(); expect(q("lepas-semua-tombol-s1")).toBeNull();
});

test("draf lama: tertulis barangnya sudah dilepas, bukan Siap disahkan, tanpa batas waktu", async () => {
  const draf = { ...ADA, status: "draft", allocations: [], sub_status: ["siap_disahkan"], reservation_expires_at: "2026-12-30T01:00:00+00:00" };
  expect(getSubStatus(draf).map(subStatusLabel)).toEqual(["Barangnya sudah dilepas"]);
  expect(deriveStageSub(draf)[1]).toEqual(["barang_dilepas"]);
  expect(masaPesanBerjalan(draf)).toBe(false);
  await mount(<><CatatanDilepas order={draf} /><TombolRoll order={draf} perms={ADMIN_SALES} /></>);
  expect(q("order-barang-dilepas").textContent).toMatch(/Pesan ulang barangnya.*Batal/);
  expect(q("pesan-ulang-tombol-s1")).not.toBeNull(); expect(q("lepas-semua-tombol-s1")).toBeNull();
});

test("disetujui tanpa satu roll pun = Pending, bukan Sebagian Pending; menunggu manajer dikenali", () => {
  const o = { ...KOSONG, status: "approved" };
  expect(deriveStageSub(o)).toEqual(["Approved", ["menunggu_stok"]]);
  expect(getSubStatus({ ...o, sub_status: ["menunggu_stok"] })).toEqual(["menunggu_stok"]);
  expect(namaKekurangan(o)).toBe("Pending (menunggu barang)");
  expect(namaKekurangan({ ...o, allocations: [{ quantity: 10 }] })).toBe("Sebagian Pending");
  expect(menungguPutusan({ status: "reserved", pending_approvals: [{ status: "pending", type: "special_price" }] })).toBe(true);
  expect(menungguPutusan({ status: "waiting_approval", pending_approvals: [{ status: "pending", type: "pembayaran_sampel" }] })).toBe(false);
});

test("rollnya baru dilepas: tidak disebut perlu dibeli, karena stoknya bisa jadi masih ada", async () => {
  const o = { ...KOSONG, backorders: [{ ...KOSONG.backorders[0], product_id: "p1" }] };
  mockGet.mockResolvedValue({ data: { pasokan: [{ product_id: "p1", product_name: "Denim", unit: "meter", kurang: 60, kedatangan: [], dilepas: 60, belum_ada_pasokan: 0 }] } });
  await mount(<PasokanPesanan order={o} testId="pas" />);
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect(q("pas-dilepas-p1").textContent).toMatch(/60 meter belum ditahan lagi sejak rollnya dilepas/);
  expect(q("pas-kosong-p1")).toBeNull();
  expect(kalimatKekurangan(o)).toMatch(/sebelum dipesan ulang atau ada kedatangan baru/);
  expect(kalimatKekurangan({ backorders: [{ backorder_qty: 5 }] })).toMatch(/menunggu barang masuk/);
});

test("giro belum cair: tertulis menunggu cair dan jalannya, bukan belum dibayar (C19)", async () => {
  const gate = { applies: true, blocked: true, released: null, required: 1000000, paid: 0, shortfall: 1000000, paid_giro_pending: 1000000, dp_percent: 100, term_name: "CBD" };
  await mount(<GateSummary gate={gate} held />);
  expect(q("gate-state").textContent).toMatch(/menunggu giro cair/);
  expect(q("gate-hint").textContent).toMatch(/cocok dengan mutasi bank, atau pemegang izin .* alasan/);
  expect(tungguCair({ ...gate, paid_giro_pending: 400000 })).toBe(false);
  expect(tungguCair({ ...gate, blocked: false })).toBe(false);
  await act(async () => { root.render(<GateSummary gate={{ ...gate, paid_giro_pending: 0, paid_giro_batal: 1000000 }} held />); });
  expect(q("gate-state").textContent).toMatch(/gironya batal dan belum diganti/);
  expect(q("gate-giro-batal").textContent).toMatch(/Giro Rp\s?1\.000\.000 ditolak atau dibatalkan, jadi pesanan ini kembali belum dibayar/);
  expect(q("gate-hint").textContent).toMatch(/Lapor bayar/);
  await act(async () => { root.render(<GateSummary gate={{ ...gate, paid_giro_pending: 0, paid_giro_batal: 2000000, giro_batal_lembar: 2 }} />); });
  expect(q("gate-giro-batal").textContent).toBe("2 giro ditolak atau dibatalkan, jadi pesanan ini kembali belum dibayar.");
  await act(async () => { root.render(<GateSummary gate={{ ...gate, paid_giro_pending: 400000, paid_giro_batal: 1000000, giro_batal_lembar: 1, release_exceeded: { by: "Dewi", sebab: "giro" } }} />); });
  expect(q("gate-giro-batal").textContent).toMatch(/ditolak atau dibatalkan dan tidak dihitung lagi. Giro lain Rp\s?400\.000 masih ditunggu cair/);
  expect(q("gate-state").textContent).toMatch(/sebagian gironya batal/);
  expect(q("gate-release-exceeded").textContent).toMatch(/Izin kirim tanpa lunas dari Dewi gugur karena giro/);
  const o = { status: "approved", grand_total: 1000000, paid_total: 1000000, pay_hold: {}, payments: [{ method: "giro", amount: 1000000 }] };
  expect(labelAlasan(o, "menunggu_bayar")).toBe("Menunggu giro cair");
  expect(labelAlasan({ ...o, paid_total: 400000 }, "menunggu_bayar")).toBe("Menunggu bayar");
  expect(labelAlasan({ ...o, payments: [{ method: "giro", amount: 1000000, reversed_by: "x" }, { method: "transfer", amount: 1000000 }] }, "menunggu_bayar")).toBe("Menunggu bayar");
  expect(labelAlasan({ ...o, payments: [{ method: "transfer", amount: 1000000 }] }, "menunggu_bayar")).toBe("Menunggu bayar");
});

test("layar keputusan manajer: roll yang sudah dilepas tidak disebut masih ditahan; yang disambung disebut berapa kali", async () => {
  const p = { id: "a1", type: "special_price", status: "pending", product_id: "p1", normal_price: 10000, requested_price: 9000 };
  const item = { id: "a1", isSO: true, orderId: "s1", title: "SO-1" };
  const doc = { ...KOSONG, pending_approvals: [p], items: [{ product_id: "p1", quantity: 60, unit: "meter" }], reservation_expires_at: "2027-01-05T01:00:00+00:00", tahan: { kali: 2, sejak: "2026-12-12T01:00:00+00:00" } };
  mockGet.mockResolvedValue({ data: doc });
  await mount(<ApprovalDecisionModal item={item} onClose={() => {}} />);
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect(q("decision-keadaan-barang").textContent).toMatch(/Rollnya sudah dilepas/);
  expect(document.body.textContent).not.toMatch(/ditahan sampai/);
  await act(async () => { root.unmount(); });
  mockGet.mockResolvedValue({ data: { ...doc, status: "waiting_approval", allocations: [{ quantity: 60 }], backorders: [], has_backorder: false, tahan: { kali: 3, sejak: "2026-12-12T01:00:00+00:00" } } });
  await mount(<ApprovalDecisionModal item={{ ...item }} onClose={() => {}} />);
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect(q("decision-keadaan-barang").textContent).toMatch(/Barang ditahan sampai 0?5 Jan 2027.*Stoknya sudah ditahan 3 kali sejak 12 Des/);
});

test("Keep & Pending: yang rollnya dilepas bukan belum ada pasokan; batas menunggu manajer dan jumlah penahanannya disebut", () => {
  const o = { order_id: "s1", number: "SO-1", kedatangan: [], terikat: 0, perkiraan: 0, ditahan_lot: 0, dilepas: 100, belum_ada_pasokan: 0, short_qty: 100, sejak: "2026-12-29T01:00:00+00:00" };
  const b = { ...o, product_name: "Denim", unit: "meter", orders: [o] };
  expect(teksKedatangan(o, "meter")).toBe("100 meter rollnya dilepas, belum dipesan ulang");
  const sel = kolomPendingBarang().find((k) => k.key === "belum_ada_pasokan").render(b);
  expect(JSON.stringify(sel)).toMatch(/rollnya dilepas, belum dipesan ulang/); expect(JSON.stringify(sel)).not.toMatch(/danger/);
  expect(barisUnduhBarang([b], "pending")[0]).toMatchObject({ dilepas: 100, belum_ada: 0 });
  expect(teksTahan({ kali: 1, sejak: "2026-12-12T01:00:00+00:00" })).toBe("");
  const sampai = kolomPemegang("keep", "meter", "kp", []).find((k) => k.key === "sampai").render({ order_id: "s1", tahan: { kali: 4, sejak: "2026-12-12T01:00:00+00:00" } });
  expect(JSON.stringify(sampai)).toMatch(/ditahan 4 kali sejak 12 Des/);
  expect(kalimatBatas({ hari_tahan: 3, hari_umur: 0, hari_tunggu: 7 })).toMatch(/menunggu keputusan manajer paling lama 7 hari/);
  expect(kalimatBatas({ hari_tahan: 3, hari_umur: 0 })).not.toMatch(/manajer/);
});
