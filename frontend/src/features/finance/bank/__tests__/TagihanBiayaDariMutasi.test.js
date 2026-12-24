// Perbaikan tinjauan akhir G4 (kursi uang) I-3 — "Catat dari mutasi › Tagihan biaya" mengarah ke Bayar pemasok (bukan
// "Belum tersedia"); pemilih Bayar pemasok menampilkan tagihan PER JENIS hutang bagi pemegang izin lihat + bayar jenis itu
// (tagihan biaya = `expense_bill.*`), sama dengan kontrabon; tombol baris "Bayar pemasok" ikut bagi peran tagihan biaya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CatatMutasiModal from "../CatatMutasiModal";
import ReconPayablePicker, { jenisBayar, jenisTagihan } from "../ReconPayablePicker";
import ReconLinesTable from "../ReconLinesTable";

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
jest.mock("../../payments/PaySupplierModal", () => ({ target, bankLineId }) => (
  <div data-testid="pay-supplier-stub">{target.type}:{target.id}:{bankLineId}</div>
));
jest.mock("../../../../services/confirmService", () => ({
  __esModule: true, askConfirm: jest.fn(), askReason: jest.fn(), REASON_MIN_LENGTH: 5, default: {},
}));
jest.mock("../../../../context/EntityScopeContext", () => ({ useEntityScope: () => ({ entities: [] }) }));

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

const LINE = { id: "L9", amount: 3000000, direction: "out", stmt_date: "2026-11-10", description: "SEWA GUDANG",
  entity_id: "ent_ksc", status: "unmatched", bank_account_id: "ba_1" };
const TAGIHAN = [
  { id: "vb_biaya", bill_number: "VB-1", supplier_name: "Sewa Gudang", bill_type: "expense", ap_ledger: "biaya",
    financials: { outstanding: 3000000 } },
  { id: "vb_usaha", bill_number: "VB-2", supplier_name: "Pemasok Kain", po_number: "PO-7",
    financials: { outstanding: 3000000 } },
];

beforeEach(() => {
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset();
});

test("jenis tagihan & jenis yang boleh dibayar per izin (lihat + bayar)", () => {
  expect(jenisTagihan(TAGIHAN[0])).toBe("biaya");
  expect(jenisTagihan(TAGIHAN[1])).toBe("usaha");
  expect(jenisBayar({ expense_bill: ["view", "pay"] })).toEqual(["biaya"]);
  expect(jenisBayar({ vendor_bill: ["view", "pay"], expense_bill: ["view"] })).toEqual(["usaha"]);
  expect(jenisBayar({ vendor_bill: ["*"], expense_bill: ["*"] })).toEqual(["usaha", "biaya"]);
});

test("Catat dari mutasi: Tagihan biaya = arahan → membuka Bayar pemasok jenis biaya, tanpa POST catat", async () => {
  mockGet.mockResolvedValue({ data: {
    line: { ...LINE, entity_name: "KSC", bank_account_name: "BCA" }, alasan_baris: "", lampiran: [], ajuan: null,
    batas: { f8: 1000000, orang_kedua: 1000000 },
    jenis: [
      { id: "biaya", label: "Biaya (pilih akun)", tersedia: true, alasan: "", akun: [{ code: "6-4100", name: "" }],
        dua_orang: false, lampiran_wajib: false, batas_f8: 1000000, golongan: "langsung" },
      { id: "tagihan_biaya", label: "Tagihan biaya (pemasok tercatat)", tersedia: true, alasan: "", golongan: "arahan",
        arahan: { aksi: "bayar_pemasok", ledger: "biaya" }, keterangan: "Biaya besar dengan pemasok tercatat …" },
    ] } });
  const bayar = jest.fn();
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={() => {}} onBayarPemasok={bayar} />);
  expect(q(host, "recon-catat-f8").textContent).toContain("pilihan Tagihan biaya");
  await klik(q(host, "recon-catat-pilih-tagihan_biaya"));
  expect(q(host, "recon-catat-arahan").textContent).toContain("Buat tagihan biaya");
  expect(q(host, "recon-catat-isian")).toBeNull();
  expect(q(host, "recon-catat-submit").textContent).toBe("Pilih tagihan biaya");
  await klik(q(host, "recon-catat-submit"));
  expect(bayar).toHaveBeenCalledWith(expect.objectContaining({ id: "L9" }), "biaya");
  expect(mockPost).not.toHaveBeenCalled();
});

test("Bayar pemasok (ledger biaya): peran tagihan biaya saja melihat tagihan biaya PT mutasi dan memilihnya", async () => {
  mockGet.mockResolvedValue({ data: TAGIHAN });
  const host = await mount(<ReconPayablePicker line={LINE} ledger="biaya" perms={{ expense_bill: ["view", "pay"] }}
    onClose={() => {}} onDone={() => {}} />);
  const [url, cfg] = mockGet.mock.calls[0];
  expect(url).toBe("/api/vendor-bills");
  expect(cfg.params).toEqual({ status: "posted", entity_id: "ent_ksc", ledger: "biaya" });
  expect(q(host, "recon-payable-vb_biaya").textContent).toContain("Tagihan biaya");
  expect(q(host, "recon-payable-vb_usaha")).toBeNull();          // bukan jenis yang boleh dibayar
  await klik(q(host, "recon-payable-pick-vb_biaya"));
  expect(q(host, "pay-supplier-stub").textContent).toBe("vendor_bill:vb_biaya:L9");
});

test("Bayar pemasok: pemegang bayar tagihan usaha tanpa bayar tagihan biaya tidak ditawari tagihan biaya", async () => {
  mockGet.mockResolvedValue({ data: TAGIHAN });
  const host = await mount(<ReconPayablePicker line={LINE} perms={{ vendor_bill: ["view", "pay"], expense_bill: ["view"] }}
    onClose={() => {}} onDone={() => {}} />);
  expect(q(host, "recon-payable-vb_usaha")).not.toBeNull();
  expect(q(host, "recon-payable-vb_biaya")).toBeNull();
});

test("Bayar pemasok kosong (ledger biaya) menunjuk tempat membuat tagihan biaya", async () => {
  mockGet.mockResolvedValue({ data: [] });
  const host = await mount(<ReconPayablePicker line={LINE} ledger="biaya" perms={{ expense_bill: ["view", "pay"] }}
    onClose={() => {}} onDone={() => {}} />);
  expect(q(host, "recon-payable-empty").textContent).toContain("Keuangan › Hutang › Tagihan › Buat tagihan biaya");
});

test("ReconLinesTable: tombol Bayar pemasok bagi pemegang izin lihat + bayar tagihan biaya", async () => {
  const props = { lines: [LINE], busy: "", onAction: () => {}, onOpenMatch: () => {}, onReload: () => {},
    onError: () => {}, onNotify: () => {} };
  let host = await mount(<ReconLinesTable {...props} perms={{ expense_bill: ["view", "pay"] }} />);
  await klik(q(host, "recon-line-L9"));
  expect(q(host, "recon-contrabon-L9")).not.toBeNull();
  document.body.innerHTML = "";
  host = await mount(<ReconLinesTable {...props} perms={{ expense_bill: ["view"] }} />);
  await klik(q(host, "recon-line-L9"));
  expect(q(host, "recon-contrabon-L9")).toBeNull();
});

// G6-C putaran perbaikan 1 (wewenang) — tagihan dari mutasi disetujui, pengajunya tanpa izin bayar: baris menjelaskan
// keadaannya, tetap tertahan dari Cocokkan, dan tombol Catat dari mutasi tersedia untuk pemegang izin.
test("ReconLinesTable: baris tagihan dari mutasi yang menunggu pembayar berizin", async () => {
  const line = { ...LINE, dari_mutasi: { jenis: "tagihan_biaya_baru", label: "Tagihan biaya", doc_id: "vb_9",
    doc_number: "VB-9", status: "proses", menunggu_bayar: true } };
  const props = { lines: [line], busy: "", onAction: () => {}, onOpenMatch: () => {}, onReload: () => {},
    onError: () => {}, onNotify: () => {}, onCatat: () => {} };
  const host = await mount(<ReconLinesTable {...props} perms={{ bank_reconciliation: ["view", "update"] }} />);
  await klik(q(host, "recon-line-L9"));
  expect(q(host, "recon-dok-tunggu-bayar-L9").textContent).toContain("VB-9");
  expect(q(host, "recon-catat-L9")).not.toBeNull();
  expect(q(host, "recon-matchbtn-L9")).toBeNull();
});
