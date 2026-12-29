// C5 — yang tertahan syarat bayar terlihat sebab dan jalannya: pesanan (sales, Finance) dan Barang Keluar (gudang, tanpa angka uang).
import { act } from "react";
import { createRoot } from "react-dom/client";

const mockPost = jest.fn(); const mockGet = jest.fn(() => Promise.resolve({ data: [] }));
jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a) } }));
jest.mock("../../utils/moneyRequest", () => ({ moneyPost: (...a) => mockPost(...a) }));
jest.mock("../../hooks/useLiveList", () => ({ ...jest.requireActual("../../hooks/useLiveList"), useLive: () => {} }));
jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: ({ options = [], onValueChange, "data-testid": id }) => (
  <span>{options.map((o) => <button key={o.value} type="button" data-testid={`${id}-${o.value}`} onClick={() => onValueChange(o.value)}>{o.label}</button>)}</span>) }));

import OrderCreditHold, { barangTertahan } from "../orders/OrderCreditHold";
import { GateSummary } from "../orders/DispatchPaymentGatePanel";
import { isHeldForPayment } from "../orders/payReport/payReportApi";
import { releaseView } from "../orders/OrderReleaseSummary";
import { KirimanDitahan } from "../logistics/SiapDimuat";
import { KabarPickingList } from "../wms/outbound/PickingListRinci";
import { BarisBelumTurun, PitaBelumTurun } from "../wms/outbound/TahanKirim";
import { releaseMessage } from "../sales_admin/workDeskApi";
import { setAccessContext } from "../../config/roles";
import { deriveStageSub, masaPesanBerjalan, sebabKredit } from "../../utils/soStatus";

global.IS_REACT_ACT_ENVIRONMENT = true;
let root;
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await act(async () => {});
  return host;
}
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
afterEach(() => { act(() => root?.unmount()); document.body.innerHTML = ""; mockPost.mockReset(); mockGet.mockReset(); mockGet.mockImplementation(() => Promise.resolve({ data: [] })); });

const ALASAN = { since: "2026-12-28T03:00:00Z", checkpoint: "lepas_gudang", reasons: [{ code: "TELAT", result: "tahan", hari: 20, message: "Ada tagihan telat 20 hari (batas 14 hari) senilai Rp 1.000.000." }] };
const ORDER = { id: "so1", number: "KSC/SO-1", customer_id: "c1", customer_name: "Toko P", entity_id: "ent_ksc", grand_total: 1000000, status: "confirmed",
  items: [{ product_id: "p1", product_name: "Kain Linen", base_unit: "meter" }],
  allocations: [{ id: "a1", product_id: "p1", quantity: 60 }, { id: "a2", product_id: "p1", quantity: 40 }], tugas_tertahan: { sebab: ["kredit"], alokasi: ["a2"] } };

test("sales melihat sebab, barang yang menunggu, dan jalannya; tombolnya Ajukan", async () => {
  const host = await mount(<OrderCreditHold order={{ ...ORDER, credit_hold: true, credit_hold_info: ALASAN }} user={{ permissions: { order: ["update"], credit_override: ["create"] } }} />);
  expect(q(host, "order-credit-hold-reasons").textContent).toContain("telat 20 hari");
  expect(q(host, "order-credit-jalan").textContent).toContain("Finance memberi izin kredit");
  expect(q(host, "order-tugas-tertahan").textContent).toContain("40 meter Kain Linen");
  expect(q(host, "order-credit-ask").textContent).toContain("Ajukan izin kredit");
  expect(barangTertahan(ORDER)).toBe("40 meter Kain Linen");
});

async function isiIzin(jawab) {
  const Modal = (await import("../crm/CreditOverrideModal")).default;
  await mount(<Modal open langsung customer={{ id: "c1", name: "Toko P" }} order={{ id: "so1", number: "KSC/SO-1" }} amount={1000000} onClose={() => {}} onSaved={jawab} />);
  await act(async () => { q(document.body, "credit-override-submit").click(); });
  expect(q(document.body, "credit-override-missing").textContent).toContain("alasan");   // alasan wajib
  expect(mockPost).not.toHaveBeenCalled();
  await act(async () => { q(document.body, "credit-override-reason-code-cr_jaminan").click(); });
  await act(async () => { q(document.body, "credit-override-submit").click(); });
  for (let i = 0; i < 4; i += 1) await act(async () => {});
}

test("Finance memberi izin sekali jalan: diajukan lalu diputus dengan alasannya", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: [{ code: "cr_jaminan", label: "Ada jaminan" }] }));
  mockPost.mockImplementation(() => Promise.resolve({ data: { id: "cro1" } }));
  const host = await mount(<OrderCreditHold order={{ ...ORDER, credit_hold: true, credit_hold_info: ALASAN }} user={{ permissions: { credit_override: ["create", "approve"] } }} />);
  expect(q(host, "order-credit-ask").textContent).toContain("Beri izin kredit");
  act(() => root.unmount());
  const jawab = jest.fn();
  await isiIzin(jawab);
  expect(mockPost.mock.calls.map(([u]) => u)).toEqual(["/api/customers/c1/credit-override", "/api/credit-overrides/cro1/decision"]);
  expect(mockPost.mock.calls[0][1]).toMatchObject({ scope: "pesanan", order_id: "so1", amount: 1000000, reason_code: "cr_jaminan" });
  expect(mockPost.mock.calls[1][1]).toEqual({ decision: "approve", reason: "Ada jaminan" });
  expect(jawab.mock.calls[0][0]).toContain("diberikan");
});

test("aturan dua orang: pengajuannya tetap tersimpan dan sebabnya disebut", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: [{ code: "cr_jaminan", label: "Ada jaminan" }] }));
  mockPost.mockImplementation((u) => (u.includes("/decision") ? Promise.reject({ response: { status: 403, data: { detail: "Pengaju tidak boleh memutus pengajuannya sendiri." } } }) : Promise.resolve({ data: { id: "cro1" } })));
  const jawab = jest.fn();
  await isiIzin(jawab);
  expect(jawab.mock.calls[0][0]).toContain("harus diputus orang lain. Pengaju tidak boleh memutus");
});

test("blokir manual: jalannya membuka blokir, bukan izin kredit", async () => {
  const info = { ...ALASAN, reasons: [{ code: "BLOKIR_MANUAL", result: "tahan", message: "Pelanggan diblokir manual." }] };
  const host = await mount(<OrderCreditHold order={{ ...ORDER, credit_hold: true, credit_hold_info: info }} user={{ permissions: { credit_override: ["create", "approve"] } }} />);
  expect(q(host, "order-credit-jalan").textContent).toContain("membuka blokir");
  expect(q(host, "order-credit-ask")).toBeNull();
});

test("ringkasan sebelum gudang menyebut yang ditunggu", () => {
  const dasar = { status: "approved", release: { requested: true } };
  expect(releaseView({ ...dasar, credit_hold: true }).label).toBe("Ditahan kredit");
  expect(releaseView({ ...dasar, pay_hold: { since: "x" } }).label).toBe("Menunggu bayar");
  expect(releaseView(dasar).label).toBe("Sudah diperiksa · siap dilepas");
  expect(deriveStageSub({ status: "confirmed", tugas_tertahan: { sebab: ["bayar"] } })[1]).toEqual(["menunggu_bayar", "siap_pick"]);
});

const TAHAN = { judul: "Pelanggan menunggak", kalimat: "Pelanggan ini punya tagihan telat 20 hari. Tunggu pembayarannya dicatat, atau minta Finance memberi izin kredit untuk pesanan ini.", sebagian: true };
test("gudang: picking list dan kiriman yang ditahan menyebut sebab dan jalannya tanpa angka uang; kirimannya meminta izin Finance", async () => {
  const pl = await mount(<KabarPickingList d={{ tahan: { kalimat: TAHAN.kalimat, bayar: true }, barang: [] }} onSegar={() => {}} onGalat={() => {}} />);
  expect(q(pl, "pl-tahan").textContent).toMatch(/Ditahan.*Finance.*boleh disiapkan/);
  expect(pl.textContent).not.toContain("Rp");
  act(() => root.unmount());
  setAccessContext({ role: "warehouse", permissions: { logistics: ["view", "update"] } });
  const k = { order_id: "so1", rencana_id: "rk1", boleh: false, tahan: { kode: "bayar", kalimat: TAHAN.kalimat, minta_izin: "keuangan" } };
  mockPost.mockImplementation(() => Promise.resolve({ data: { pada: "2026-12-29T03:00:00Z", penerima: 2 } }));
  const host = await mount(<KirimanDitahan k={k} gudangId="w1" onBerubah={() => {}} testId="tahan" />);
  expect(host.textContent).toContain(TAHAN.kalimat); expect(host.textContent).not.toContain("Rp");
  await act(async () => { host.querySelector("button").click(); });
  expect(mockPost).toHaveBeenCalledWith("/api/logistics/siap-dimuat/minta-izin", { order_id: "so1", rencana_id: "rk1", warehouse_id: "w1" });
  setAccessContext(null);
});

const BARIS = { order_id: "so1", order_number: "KSC/SO-1", customer_name: "Toko P", khusus: true, judul: "Belum dibayar", kalimat: "Tunggu Finance mencatat pembayarannya.",
  barang: [{ nama: "Kain Linen", jumlah: 100, satuan: "meter", gudang: "Gudang A" }] };
test("pita Barang Keluar: barang yang belum turun, bisa dibuka; tidak tampil bila kosong", async () => {
  mockGet.mockImplementation((u) => Promise.resolve({ data: u.includes("tertahan") ? { rows: [BARIS], total: 1 } : [] }));
  const host = await mount(<PitaBelumTurun />);
  expect(q(host, "belum-turun").textContent).toContain("1 pesanan");
  await act(async () => { q(host, "belum-turun-lihat").click(); });
  const jendela = q(document.body, "belum-turun-jendela");
  expect(jendela.textContent).toContain("Kain Linen 100 meter, Gudang A");
  expect(jendela.textContent).toContain("Pesanan khusus");
  act(() => root.unmount()); document.body.innerHTML = "";
  mockGet.mockImplementation(() => Promise.resolve({ data: { rows: [], total: 0 } }));
  expect((await mount(<PitaBelumTurun />)).textContent).toBe("");
  act(() => root.unmount()); document.body.innerHTML = "";
  expect((await mount(<BarisBelumTurun row={BARIS} hp />)).textContent).toContain("pesanan khusus");
});

test("masa pesan hanya disebut bila memang bisa habis", () => {
  const o = { status: "reserved", reservation_expires_at: "2026-12-31T00:00:00+00:00" };
  expect(masaPesanBerjalan(o)).toBe(true);
  expect(masaPesanBerjalan({ ...o, tugas_tertahan: { sebab: ["bayar"] } })).toBe(false);   // barangnya sudah datang untuk pesanan ini
  expect(masaPesanBerjalan({ ...o, status: "approved" })).toBe(false);
});

test("sebabnya mengikuti alasan yang menahan: plafon hanya disebut bila memang itu sebabnya", () => {
  const o = (...codes) => ({ status: "approved", credit_hold: true, release: { requested: true }, credit_hold_info: { reasons: codes.map((code) => ({ code })) } });
  expect(sebabKredit(o("TELAT"))).toBe("pelanggan menunggak");
  expect(sebabKredit(o("TELAT", "LEWAT_PLAFON"))).toBe("pelanggan menunggak dan batas kredit pelanggan terlampaui");
  expect(sebabKredit(o())).toBe("menunggu izin kredit");
  expect(releaseMessage({ order: { ...o("TELAT"), number: "SO-1" }, release_state: { waiting: "kredit" } })).toBe("SO-1 diperiksa, pelanggan menunggak; dilepas ke gudang otomatis sesudah dibayar atau diizinkan Finance.");
});

test("izin kirim tanpa lunas yang nilainya terlampaui: tertahan lagi dan disebut sampai berapa berlakunya", async () => {
  const lama = { by: "Sri", at: "2026-12-28T01:00:00+00:00", reason: "transfer sore", shortfall_at_release: 1000000 };
  const gate = { applies: true, blocked: true, released: null, release_exceeded: lama, required: 10000000, paid: 0, shortfall: 10000000, dp_percent: 100, term_name: "CBD" };
  const el = document.createElement("div");
  const akar = createRoot(el);
  await act(async () => { akar.render(<GateSummary gate={gate} />); });
  expect(el.querySelector('[data-testid="gate-release-exceeded"]').textContent).toMatch(/sampai kekurangan Rp\s?1\.000\.000.*perlu izin baru/);
  expect(isHeldForPayment({ status: "approved", dispatch_payment_release: lama }, gate)).toBe(true);
  await act(async () => { akar.unmount(); });
});

test("untuk gudang kalimatnya tanpa angka dan tanpa titik-titik penyamar", async () => {
  const M = "••••";
  const gate = { applies: true, blocked: true, released: null, required: M, paid: M, shortfall: M, dp_percent: 100, term_name: "CBD",
    release_exceeded: { by: "Sri", shortfall_at_release: M } };
  const el = document.createElement("div");
  const akar = createRoot(el);
  await act(async () => { akar.render(<GateSummary gate={gate} />); });
  expect(el.textContent).toMatch(/Izin dari Sri tidak berlaku lagi/);
  expect(el.textContent).not.toMatch(/Rp|•|\d/);
  await act(async () => { akar.unmount(); });
});

