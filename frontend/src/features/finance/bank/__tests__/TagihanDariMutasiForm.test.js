// G6-C (RB-2) — "Buat tagihan biaya dari mutasi ini" di pop-up Catat dari mutasi: total wajib = nominal mutasi, kirim
// POST …/catat berjenis `tagihan_biaya_baru` dengan isian tagihan + lampiran baris, konfirmasi menyebut nominal & PT,
// dan label "Ajukan tagihan" di atas batas orang kedua.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CatatMutasiModal from "../CatatMutasiModal";
import { cekTagihan, kirimTagihan, perluOrangKedua, tagihanAwal } from "../TagihanDariMutasiForm";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../../../components/FormModal", () => ({ title, children, onSubmit, submitLabel, submitDisabled,
  submitTestId, testId }) => (
  <div data-testid={testId}><h2>{title}</h2>{children}
    {onSubmit && <button type="button" data-testid={submitTestId} disabled={submitDisabled} onClick={onSubmit}>{submitLabel}</button>}
  </div>
));
jest.mock("../../../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
const mockAsk = jest.fn();
jest.mock("../../../../services/confirmService", () => ({
  __esModule: true, askConfirm: (...a) => mockAsk(...a), askReason: jest.fn(), REASON_MIN_LENGTH: 5, default: {},
}));
jest.mock("../../../../context/EntityScopeContext", () => ({
  useEntityScope: () => ({ entities: [{ id: "ent_ksc", short_name: "KSC" }] }) }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (host, tid) => host.querySelector(`[data-testid="${tid}"]`);
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(el); });
  await flush();
  return host;
}
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };
const isi = async (el, v) => {
  const setter = Object.getOwnPropertyDescriptor(el.tagName === "SELECT" ? HTMLSelectElement.prototype
    : HTMLInputElement.prototype, "value").set;
  await act(async () => { setter.call(el, v); el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true })); });
  await flush();
};

const LINE = { id: "L7", amount: 900000, direction: "out", stmt_date: "2026-11-12", description: "SEWA GUDANG",
  entity_id: "ent_ksc", status: "unmatched", bank_account_id: "ba_1" };
const PILIH = (kontrol) => ({ data: {
  line: { ...LINE, entity_name: "KSC", bank_account_name: "BCA" }, alasan_baris: "", ajuan: null,
  lampiran: [{ id: "att_1", filename: "nota.png" }], batas: { f8: 0, orang_kedua: 1000000 },
  jenis: [{ id: "tagihan_biaya_baru", label: "Buat tagihan biaya dari mutasi ini", tersedia: true, alasan: "",
    golongan: "dokumen", keterangan: "…", pemasok: [{ id: "sup_1", code: "V01", name: "Sewa Gudang",
      default_expense_account_code: "6-4100" }], akun_beban: [{ code: "6-4100", name: "Beban sewa" }],
    wajib_lampiran: false, ppn_rate: 11, ppn_efektif: 11, kontrol }] } });

beforeEach(() => {
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockAsk.mockReset();
  mockAsk.mockResolvedValue(true);
});

test("pembantu: total harus sama dengan nominal mutasi; tanggal tidak sesudah mutasi; batas orang kedua", () => {
  const t = { ...tagihanAwal(LINE), vendor_id: "sup_1" };
  t.lines = [{ description: "Sewa gudang", expense_account_code: "6-4100", amount: "900000" }];
  expect(cekTagihan(t, LINE, 11)).toBe("");
  expect(cekTagihan({ ...t, lines: [{ ...t.lines[0], amount: "850000" }] }, LINE, 11)).toContain("harus sama dengan nominal mutasi");
  expect(cekTagihan({ ...t, bill_date: "2026-11-20" }, LINE, 11)).toContain("sesudah tanggal mutasi");
  expect(kirimTagihan(t, 11)).toEqual({ vendor_id: "sup_1", supplier_invoice_no: "", bill_date: "2026-11-12",
    tax_mode: "non_ppn", ppn_amount: 0, lines: [{ description: "Sewa gudang", expense_account_code: "6-4100", amount: 900000 }] });
  expect(perluOrangKedua({ min_orang: 1, batas_nominal: 1000000 }, 900000)).toBe(false);
  expect(perluOrangKedua({ min_orang: 1, batas_nominal: 1000000 }, 3000000)).toBe(true);
  expect(perluOrangKedua({ min_orang: "2", batas_nominal: 0 }, 1)).toBe(true);
});

test("form dari mutasi: kirim POST catat berjenis tagihan_biaya_baru dengan isian tagihan & lampiran baris", async () => {
  mockGet.mockResolvedValue(PILIH({ min_orang: 1, batas_nominal: 1000000 }));
  mockPost.mockResolvedValue({ data: { hasil: "dicatat", pesan: "Tagihan biaya VB-1 dicatat." } });
  const done = jest.fn();
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={done} />);
  expect(q(host, "recon-catat-submit").disabled).toBe(true);   // pemasok & baris belum lengkap
  await isi(q(host, "recon-tb-vendor"), "sup_1");
  await isi(q(host, "recon-tb-line-desc-0"), "Sewa gudang November");
  expect(q(host, "recon-tb-line-akun-0").value).toBe("6-4100");   // akun bawaan pemasok
  expect(q(host, "recon-catat-submit").textContent).toContain("Buat & bayar tagihan");
  expect(q(host, "recon-catat-submit").disabled).toBe(false);
  await klik(q(host, "recon-catat-submit"));
  expect(mockAsk).toHaveBeenCalledTimes(1);
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/bank-reconciliation/lines/L7/catat");
  expect(body.jenis).toBe("tagihan_biaya_baru");
  expect(body.tagihan).toMatchObject({ vendor_id: "sup_1", bill_date: "2026-11-12", tax_mode: "non_ppn",
    lampiran_ids: ["att_1"], lines: [{ description: "Sewa gudang November", expense_account_code: "6-4100", amount: 900000 }] });
  expect(done).toHaveBeenCalledWith("Tagihan biaya VB-1 dicatat.");
});

test("total beda menahan tombol; di atas batas label Ajukan tagihan", async () => {
  mockGet.mockResolvedValue(PILIH({ min_orang: 1, batas_nominal: 500000 }));
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={() => {}} />);
  await isi(q(host, "recon-tb-vendor"), "sup_1");
  await isi(q(host, "recon-tb-line-desc-0"), "Sewa gudang November");
  await isi(q(host, "recon-tb-line-amount-0"), "800000");
  expect(q(host, "recon-catat-submit").disabled).toBe(true);
  expect(q(host, "recon-tb-salah").textContent).toContain("harus sama dengan nominal mutasi");
  await isi(q(host, "recon-tb-line-amount-0"), "900000");
  expect(q(host, "recon-catat-submit").textContent).toContain("Ajukan tagihan");
  expect(q(host, "recon-tb-dua-orang")).not.toBeNull();
});

// G6-C putaran perbaikan 1 (wewenang) — tagihan dari baris ini sudah disetujui tetapi pengajunya tanpa izin bayar:
// pemegang izin melanjutkan "bayar dari mutasi ini" tanpa mengisi ulang form (POST catat tanpa isian tagihan).
test("lanjutkan tagihan yang menunggu pembayar: tanpa form, kirim catat tanpa isian tagihan", async () => {
  const p = PILIH({ min_orang: 1, batas_nominal: 500000 });
  p.data.line.dari_mutasi = { jenis: "tagihan_biaya_baru", doc_id: "vb_9", doc_number: "VB-9", status: "proses",
    menunggu_bayar: true, pesan: "Tagihan biaya VB-9 sudah disetujui dan menunggu dibayar dari mutasi ini." };
  mockGet.mockResolvedValue(p);
  mockPost.mockResolvedValue({ data: { hasil: "dicatat", pesan: "Tagihan biaya VB-9 dicatat." } });
  const done = jest.fn();
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={done} />);
  expect(q(host, "recon-tb-vendor")).toBeNull();
  expect(q(host, "recon-tb-lanjut").textContent).toContain("VB-9");
  expect(q(host, "recon-catat-submit").textContent).toContain("Bayar tagihan");
  expect(q(host, "recon-catat-submit").disabled).toBe(false);
  await klik(q(host, "recon-catat-submit"));
  expect(mockAsk).toHaveBeenCalledTimes(1);
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/bank-reconciliation/lines/L7/catat");
  expect(body.jenis).toBe("tagihan_biaya_baru");
  expect(body.tagihan).toBeUndefined();
  expect(done).toHaveBeenCalledWith("Tagihan biaya VB-9 dicatat.");
});

test("PP-15: tagihan terbuka yang mirip ditawarkan dibayar dari mutasi ini, atau tetap dicatat baru tanpa konfirmasi kedua", async () => {
  mockGet.mockResolvedValue(PILIH({ min_orang: "1", batas_nominal: 0 }));
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "MUNGKIN_PEMBAYARAN", message: "Sewa Gudang punya tagihan VB-7 yang belum dibayar.",
    mirip: [{ id: "vb7", nomor: "VB-7", tanggal: "2026-11-02", nilai: 900000, bisa_dibayar: true, status: "posted" },
      { id: "vb8", nomor: "VB-8", tanggal: "2026-11-03", nilai: 900000, bisa_dibayar: false, status: "draft" }] } } } }).mockResolvedValueOnce({ data: { pesan: "ok" } });
  const onBayar = jest.fn(); const onDone = jest.fn();
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={onDone} onBayarPemasok={onBayar} />);
  await isi(q(host, "recon-tb-vendor"), "sup_1");
  await isi(q(host, "recon-tb-line-desc-0"), "Sewa gudang");
  await klik(q(host, "recon-catat-submit"));
  expect(q(host, "recon-tb-mirip").textContent).toMatch(/VB-7 yang belum dibayar/);
  expect(q(host, "recon-tb-mirip-vb8").textContent).toMatch(/masih draf/);
  expect(q(host, "recon-tb-mirip-bayar-vb8")).toBeNull();
  await klik(q(host, "recon-tb-mirip-bayar-vb7"));
  expect(onBayar.mock.calls[0][2]).toEqual({ type: "vendor_bill", id: "vb7" });
  await klik(q(host, "recon-tb-mirip-tetap"));
  expect(mockAsk).toHaveBeenCalledTimes(1);
  expect(mockPost.mock.calls[1][2].headers["X-Tetap-Catat"]).toBe("1");
  expect(mockPost.mock.calls[1][1]).toEqual(mockPost.mock.calls[0][1]);
  expect(onDone).toHaveBeenCalled();
});

test("PP-15: pembayaran yang sudah tercatat dicocokkan, tidak dicatat lagi", async () => {
  mockGet.mockResolvedValue(PILIH({ min_orang: "1", batas_nominal: 0 }));
  mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "MUNGKIN_PEMBAYARAN", message: "sudah tercatat",
    mirip: [{ id: "vb7", nomor: "VB-7", tanggal: "2026-11-02", nilai: 900000, bisa_dibayar: false, status: "lunas", kas_id: "k7", kas_nomor: "CASH-7", bisa_dicocokkan: true },
      { id: "vb8", nomor: "VB-8", tanggal: "2026-11-02", nilai: 900000, bisa_dibayar: false, status: "lunas", kas_id: "k8", kas_nomor: "CASH-8", bisa_dicocokkan: false }] } } } })
    .mockResolvedValueOnce({ data: {} });
  const onDone = jest.fn();
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={onDone} onBayarPemasok={jest.fn()} />);
  await isi(q(host, "recon-tb-vendor"), "sup_1");
  await isi(q(host, "recon-tb-line-desc-0"), "Sewa gudang");
  await klik(q(host, "recon-catat-submit"));
  expect(q(host, "recon-tb-mirip-cocok-vb8")).toBeNull();
  await klik(q(host, "recon-tb-mirip-cocok-vb7"));
  expect(mockPost.mock.calls[1][0]).toMatch(/lines\/L7\/match$/);
  expect(mockPost.mock.calls[1][1]).toEqual({ txn_id: "k7" });
  expect(onDone.mock.calls[0][0]).toMatch(/dicocokkan/);
});
