// G3-E1 (RB-1) — "Catat dari mutasi": pop-up jenis dari server (yang tidak tersedia mati berpesan), kirim satu
// permintaan ber-Idempotency-Key, pengajuan di atas batas orang kedua (bukti wajib), dan tombol baris di ReconLinesTable
// (Catat dari mutasi, Setujui/Tolak pengajuan, Batalkan pencatatan dokumen).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CatatMutasiModal, { masaSebelum } from "../CatatMutasiModal";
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
    <button type="button" data-testid={submitTestId} disabled={submitDisabled} onClick={onSubmit}>{submitLabel}</button>
  </div>
));
jest.mock("../../../../components/KNSelect", () => {
  const Pilih = (p) => (
    <div data-testid={p["data-testid"]}>
      {(p.options || []).map((o) => (
        <button type="button" key={o.value} data-testid={`${p["data-testid"]}-${o.value}`}
          onClick={() => p.onValueChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
  return { __esModule: true, KNSelect: Pilih, default: Pilih };
});
const mockAsk = jest.fn();
const mockReason = jest.fn();
jest.mock("../../../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: (...a) => mockAsk(...a),
  askReason: (...a) => mockReason(...a),
  REASON_MIN_LENGTH: 5,
  default: {},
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

const LINE = { id: "L1", amount: 850000, direction: "out", stmt_date: "2026-11-10", description: "PLN NOV",
  entity_id: "ent_ksc", status: "unmatched" };
const pilihan = (over = {}) => ({
  line: { ...LINE, entity_name: "KSC", bank_account_name: "BCA Operasional" },
  alasan_baris: "", batas: { f8: 0, orang_kedua: 1000000 }, lampiran: [], ajuan: null,
  jenis: [
    { id: "biaya_bank", label: "Biaya bank", tersedia: true, alasan: "", akun: [{ code: "6-8000", name: "Beban Adm Bank" }],
      dua_orang: false, lampiran_wajib: false },
    { id: "biaya", label: "Biaya (pilih akun)", tersedia: true, alasan: "", akun: [{ code: "6-3000", name: "Beban Utilitas" }],
      dua_orang: false, lampiran_wajib: false, batas_f8: 0 },
    { id: "prive", label: "Prive (diambil pemilik)", tersedia: false, alasan: "Akun Prive belum ditetapkan untuk KSC.",
      akun: [], dua_orang: false, lampiran_wajib: false },
    { id: "tagihan_biaya", label: "Tagihan biaya", tersedia: false, alasan: "Belum tersedia: tagihan biaya menyusul." },
  ],
  ...over,
});

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset(); mockAsk.mockReset(); mockReason.mockReset();
  mockGet.mockImplementation(() => Promise.resolve({ data: pilihan() }));
  mockPost.mockImplementation(() => Promise.resolve({ data: { pesan: "Biaya dicatat: kas KSC/CASH-1." } }));
});

test("masa bawaan = bulan sebelum tanggal mutasi", () => {
  expect(masaSebelum("2026-11-10")).toBe("2026-10");
  expect(masaSebelum("2026-01-05")).toBe("2025-12");
});

test("jenis dari server: yang tidak tersedia mati berpesan; Biaya berakun pilihan terkirim satu permintaan", async () => {
  const done = jest.fn();
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={done} />);
  expect(mockGet.mock.calls[0][0]).toBe("/api/bank-reconciliation/lines/L1/catat-pilihan");
  expect(q(host, "recon-catat-pilih-prive").disabled).toBe(true);
  expect(q(host, "recon-catat-alasan-prive").textContent).toContain("Akun Prive belum ditetapkan");
  expect(q(host, "recon-catat-pilih-tagihan_biaya").disabled).toBe(true);
  expect(q(host, "recon-catat-pilih-biaya_bank").checked).toBe(true);      // jenis tersedia pertama
  expect(q(host, "recon-catat-akun-tetap").textContent).toContain("6-8000");
  await klik(q(host, "recon-catat-pilih-biaya"));
  expect(q(host, "recon-catat-submit").disabled).toBe(true);               // akun belum dipilih
  await klik(q(host, "recon-catat-akun-6-3000"));
  expect(q(host, "recon-catat-submit").disabled).toBe(false);
  expect(q(host, "recon-catat-submit").textContent).toMatch(/^Catat Rp\s*850\.000/);
  await klik(q(host, "recon-catat-submit"));
  expect(mockPost).toHaveBeenCalledTimes(1);
  const [url, body, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/bank-reconciliation/lines/L1/catat");
  expect(body).toEqual({ jenis: "biaya", note: "", account_code: "6-3000" });
  expect(cfg.headers["Idempotency-Key"]).toMatch(/^brcatat-/);
  expect(done).toHaveBeenCalledWith("Biaya dicatat: kas KSC/CASH-1.");
});

test("di atas batas orang kedua: tombol Ajukan, bukti wajib menahan kirim", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: pilihan({ jenis: [
    { id: "biaya_bank", label: "Biaya bank", tersedia: true, alasan: "", akun: [{ code: "6-8000", name: "" }],
      dua_orang: true, lampiran_wajib: true }] }) }));
  const host = await mount(<CatatMutasiModal line={{ ...LINE, amount: 3000000 }} onClose={() => {}} onDone={() => {}} />);
  expect(q(host, "recon-catat-dua-orang").textContent).toContain("diajukan");
  expect(q(host, "recon-catat-lampiran").textContent).toContain("Bukti transfer");
  expect(q(host, "recon-catat-submit").disabled).toBe(true);
  expect(q(host, "recon-catat-submit").textContent).toMatch(/^Ajukan/);
});

test("ReconLinesTable: Catat dari mutasi, Setujui pengajuan, Batalkan pencatatan dokumen", async () => {
  const lines = [
    { ...LINE, id: "A1" },
    { ...LINE, id: "A2", amount: 3000000, ajuan_catat: { status: "menunggu", label: "Biaya", account_code: "6-2000",
      nominal: 3000000, diajukan_oleh: "Rina", diajukan_oleh_id: "u_rina" } },
    { ...LINE, id: "A3", status: "matched", match_type: "dokumen", match_kind: "1:1",
      dari_mutasi: { label: "Pindah Dana", doc_number: "KSC/PDN-0001", doc_id: "pdn_x", status: "tertaut" } },
  ];
  const onAction = jest.fn(async () => true);
  const onCatat = jest.fn();
  mockAsk.mockResolvedValue(true);
  mockReason.mockResolvedValue("salah rekening tujuan");
  const host = await mount(<ReconLinesTable lines={lines} busy="" onAction={onAction} onOpenMatch={() => {}}
    onReload={() => {}} onError={() => {}} onNotify={() => {}} perms={{}} onCatat={onCatat} canApprove userId="u_rina" />);
  await klik(q(host, "recon-catat-A1"));
  expect(onCatat).toHaveBeenCalledWith(expect.objectContaining({ id: "A1" }));
  expect(q(host, "recon-catat-A2")).toBeNull();                         // pengajuan menunggu: tidak dicatat ulang
  expect(q(host, "recon-ajuan-A2").textContent).toContain("Rina");
  expect(q(host, "recon-ajuan-batal-A2")).not.toBeNull();               // pengajunya sendiri
  await klik(q(host, "recon-ajuan-setujui-A2"));
  expect(mockAsk.mock.calls[0][0]).toMatchObject({ testId: "recon-ajuan-setujui-confirm" });
  expect(onAction).toHaveBeenCalledWith("A2", "catat/setujui", {}, expect.stringContaining("disetujui"));
  expect(q(host, "recon-dok-A3").textContent).toContain("KSC/PDN-0001");
  await klik(q(host, "recon-catat-batal-A3"));
  expect(mockReason.mock.calls[0][0]).toMatchObject({ testId: "recon-catat-batal-reason" });
  expect(onAction).toHaveBeenCalledWith("A3", "catat/batal", { reason: "salah rekening tujuan" },
    expect.stringContaining("KSC/PDN-0001"));
});

test("ReconLinesTable: tanpa izin setuju tidak ada Setujui/Tolak; pintasan biaya bank mengikuti canBook", async () => {
  const lines = [{ ...LINE, id: "B1", ajuan_catat: { status: "menunggu", label: "Biaya", nominal: 3000000,
    diajukan_oleh: "Rina", diajukan_oleh_id: "u_rina" } }, { ...LINE, id: "B2" }];
  const host = await mount(<ReconLinesTable lines={lines} busy="" onAction={() => {}} onOpenMatch={() => {}}
    onReload={() => {}} onError={() => {}} onNotify={() => {}} perms={{}} onCatat={() => {}} canBook={false}
    userId="u_lain" />);
  expect(q(host, "recon-ajuan-setujui-B1")).toBeNull();
  expect(q(host, "recon-ajuan-batal-B1")).toBeNull();
  expect(q(host, "recon-charge-B2")).toBeNull();
  expect(q(host, "recon-catat-B2")).not.toBeNull();
});
