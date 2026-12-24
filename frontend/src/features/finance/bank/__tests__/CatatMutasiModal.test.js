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
    { id: "tagihan_biaya", label: "Tagihan biaya", tersedia: false, golongan: "arahan",
      alasan: "Tagihan biaya belum dipakai di KSC. Pemegang izin kelola pengaturan bisa menyalakannya." },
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
  await klik(q(host, "recon-line-A1"));
  await klik(q(host, "recon-catat-A1"));
  expect(onCatat).toHaveBeenCalledWith(expect.objectContaining({ id: "A1" }));
  await klik(q(host, "recon-line-A2"));
  expect(q(host, "recon-catat-A2")).toBeNull();                         // pengajuan menunggu: tidak dicatat ulang
  expect(q(host, "recon-ajuan-A2").textContent).toContain("Rina");
  expect(q(host, "recon-ajuan-batal-A2")).not.toBeNull();               // pengajunya sendiri
  await klik(q(host, "recon-ajuan-setujui-A2"));
  expect(mockAsk.mock.calls[0][0]).toMatchObject({ testId: "recon-ajuan-setujui-confirm" });
  expect(onAction).toHaveBeenCalledWith("A2", "catat/setujui", {}, expect.stringContaining("disetujui"));
  await klik(q(host, "recon-line-A3"));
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
  await klik(q(host, "recon-line-B1"));
  expect(q(host, "recon-ajuan-setujui-B1")).toBeNull();
  expect(q(host, "recon-ajuan-batal-B1")).toBeNull();
  await klik(q(host, "recon-line-B2"));
  expect(q(host, "recon-charge-B2")).toBeNull();
  expect(q(host, "recon-catat-B2")).not.toBeNull();
});


// ── Perbaikan putaran 1 — kas tertinggal, unggah bukti, Tolak pengajuan, baris terkunci ───────────────────────────────
test("kas tertinggal (jurnal gagal): pesan + Batalkan pencatatan sebelumnya mengirim catat/batal beralasan", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: pilihan({ kas_tertinggal: { id: "cash_1", number: "KSC/CASH-9",
    jenis: "biaya", account_code: "6-3000", gl_status: "failed", pesan: "Kas KSC/CASH-9 dari mutasi ini sudah tercatat …" } }) }));
  mockReason.mockResolvedValue("salah jenis biaya");
  mockPost.mockResolvedValue({ data: {} });
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={() => {}} />);
  expect(q(host, "recon-catat-tertinggal").textContent).toContain("KSC/CASH-9");
  await klik(q(host, "recon-catat-tertinggal-batal"));
  expect(mockReason.mock.calls[0][0]).toMatchObject({ testId: "recon-catat-tertinggal-reason" });
  const [url, body, cfg] = mockPost.mock.calls[0];
  expect(url).toBe("/api/bank-reconciliation/lines/L1/catat/batal");
  expect(body).toEqual({ reason: "salah jenis biaya" });
  expect(cfg.headers["Idempotency-Key"]).toMatch(/^brcatatbatal-/);
  expect(mockGet).toHaveBeenCalledTimes(2);   // pilihan dimuat ulang
});

test("unggah bukti: berkas dikirim ke …/lampiran lalu pilihan dimuat ulang", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: pilihan({ jenis: [
    { id: "biaya_bank", label: "Biaya bank", tersedia: true, alasan: "", akun: [{ code: "6-8000", name: "" }],
      dua_orang: true, lampiran_wajib: true }] }) }));
  mockPost.mockResolvedValue({ data: { id: "att_1" } });
  const host = await mount(<CatatMutasiModal line={LINE} onClose={() => {}} onDone={() => {}} />);
  const input = q(host, "recon-catat-unggah");
  const berkas = new File(["%PDF-1.4"], "nota.pdf", { type: "application/pdf" });
  Object.defineProperty(input, "files", { value: [berkas] });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush();
  const [url, body] = mockPost.mock.calls[0];
  expect(url).toBe("/api/bank-reconciliation/lines/L1/lampiran");
  expect(body.get("file").name).toBe("nota.pdf");
  expect(mockGet).toHaveBeenCalledTimes(2);
});

test("ReconLinesTable: Tolak pengajuan beralasan; baris terkunci tanpa Cocokkan/Abaikan/pilih", async () => {
  const lines = [
    { ...LINE, id: "C1", ajuan_catat: { status: "menunggu", label: "Biaya", account_code: "6-2000", nominal: 3000000,
      diajukan_oleh: "Rina", diajukan_oleh_id: "u_rina" } },
    { ...LINE, id: "C2", dari_mutasi: { status: "menunggu_persetujuan", label: "Pindah Dana", doc_number: "KSC/PDN-0002" } },
    { ...LINE, id: "C3" },
  ];
  const onAction = jest.fn(async () => true);
  mockReason.mockResolvedValue("akun salah, sewa");
  const host = await mount(<ReconLinesTable lines={lines} busy="" onAction={onAction} onOpenMatch={() => {}}
    onReload={() => {}} onError={() => {}} onNotify={() => {}} perms={{}} onCatat={() => {}} canApprove userId="u_lain" />);
  await klik(q(host, "recon-line-C1"));
  await klik(q(host, "recon-ajuan-tolak-C1"));
  expect(mockReason.mock.calls[0][0]).toMatchObject({ testId: "recon-ajuan-tolak-reason" });
  expect(onAction).toHaveBeenCalledWith("C1", "catat/tolak", { reason: "akun salah, sewa" }, "Pengajuan ditolak.");
  for (const id of ["C1", "C2"]) {
    await klik(q(host, `recon-line-${id}`));
    for (const tid of ["recon-matchbtn", "recon-ignore", "recon-pick", "recon-charge", "recon-catat"]) {
      expect(q(host, `${tid}-${id}`)).toBeNull();
    }
  }
  await klik(q(host, "recon-line-C2"));
  expect(q(host, "recon-dok-menunggu-C2").textContent).toContain("KSC/PDN-0002");
  await klik(q(host, "recon-line-C3"));
  for (const tid of ["recon-matchbtn", "recon-ignore", "recon-pick", "recon-catat"]) expect(q(host, `${tid}-C3`)).not.toBeNull();
});

test("Pindah dana: Pindah Dana yang sudah ada untuk sisi ini → ditautkan tanpa memilih rekening", async () => {
  mockGet.mockImplementation(() => Promise.resolve({ data: pilihan({ jenis: [
    { id: "pindah_dana", label: "Pindah dana", tersedia: true, alasan: "", rekening: [{ id: "ba_b", name: "Mandiri" }],
      pdn_terbuka: [{ id: "pdn_1", number: "KSC/PDN-0007", status: "selesai", rekening_lawan: "BCA Operasional" }] }] }) }));
  const host = await mount(<CatatMutasiModal line={{ ...LINE, direction: "in" }} onClose={() => {}} onDone={() => {}} />);
  expect(q(host, "recon-catat-pdn-ada").textContent).toContain("KSC/PDN-0007");
  expect(q(host, "recon-catat-rekening")).toBeNull();
  await klik(q(host, "recon-catat-submit"));
  expect(mockPost.mock.calls[0][1]).toEqual({ jenis: "pindah_dana", note: "" });
});

test("ReconLinesTable: Lepas baris catat-langsung hanya bagi pemegang bank_line.post; dokumen diproses bisa dibatalkan", async () => {
  const lines = [
    { ...LINE, id: "D1", status: "matched", match_type: "charge", match_kind: "1:1",
      charge: { label: "Biaya", account_code: "6-3000", cash_txn_id: "c1" } },
    { ...LINE, id: "D2", status: "matched", match_type: "manual", match_kind: "1:1" },
    { ...LINE, id: "D3", dari_mutasi: { status: "proses", label: "Setor pajak", doc_number: "STP-1", doc_id: "trm_1" } },
  ];
  const host = await mount(<ReconLinesTable lines={lines} busy="" onAction={() => {}} onOpenMatch={() => {}}
    onReload={() => {}} onError={() => {}} onNotify={() => {}} perms={{}} onCatat={() => {}} canBook={false} />);
  await klik(q(host, "recon-line-D1"));
  expect(q(host, "recon-unmatch-D1")).toBeNull();
  await klik(q(host, "recon-line-D2"));
  expect(q(host, "recon-unmatch-D2")).not.toBeNull();
  await klik(q(host, "recon-line-D3"));
  expect(q(host, "recon-catat-batal-D3")).not.toBeNull();
});

test("ReconLinesTable (putaran 2): baris dengan kas catat-langsung tertinggal terkunci, Catat dari mutasi tetap", async () => {
  const lines = [{ ...LINE, id: "E1", kas_tertinggal: { number: "KSC/CASH-77", gl_status: "failed" } }];
  const host = await mount(<ReconLinesTable lines={lines} busy="" onAction={() => {}} onOpenMatch={() => {}}
    onReload={() => {}} onError={() => {}} onNotify={() => {}} perms={{}} onCatat={() => {}} />);
  await klik(q(host, "recon-line-E1"));
  expect(q(host, "recon-kas-tertinggal-E1").textContent).toContain("KSC/CASH-77");
  for (const tid of ["recon-matchbtn", "recon-ignore", "recon-pick", "recon-charge"]) expect(q(host, `${tid}-E1`)).toBeNull();
  expect(q(host, "recon-catat-E1")).not.toBeNull();
});

// Tinjauan akhir G3 (U-I3) — Setujui yang jurnalnya gagal: pengajuan tidak ditawarkan Tolak/Batalkan pengajuan selama
// kasnya hidup; kalimat mengarahkan ke Setujui lagi / Posting Gagal, Batalkan pencatatan mengirim catat/batal beralasan.
test("ReconLinesTable: pengajuan berkas tertinggal — tanpa Tolak/Batalkan pengajuan, Batalkan pencatatan beralasan", async () => {
  const aj = { status: "menunggu", label: "Biaya", account_code: "6-3000", nominal: 3000000, diajukan_oleh: "Rina",
    diajukan_oleh_id: "u_rina" };
  const lines = [
    { ...LINE, id: "F1", amount: 3000000, ajuan_catat: aj, kas_tertinggal: { number: "KSC/CASH-88", gl_status: "failed" } },
    { ...LINE, id: "F2", amount: 3000000, ajuan_catat: aj },
  ];
  const onAction = jest.fn(async () => true);
  mockReason.mockResolvedValue("salah pilih akun beban");
  const host = await mount(<ReconLinesTable lines={lines} busy="" onAction={onAction} onOpenMatch={() => {}}
    onReload={() => {}} onError={() => {}} onNotify={() => {}} perms={{}} onCatat={() => {}} canApprove userId="u_rina" />);
  await klik(q(host, "recon-line-F1"));
  expect(q(host, "recon-ajuan-kas-F1").textContent).toMatch(/KSC\/CASH-88 dari persetujuan sudah tercatat \(jurnalnya gagal\)/);
  expect(q(host, "recon-ajuan-kas-F1").textContent).toContain("Setujui lagi");
  expect(q(host, "recon-ajuan-setujui-F1")).not.toBeNull();
  expect(q(host, "recon-ajuan-tolak-F1")).toBeNull();
  expect(q(host, "recon-ajuan-batal-F1")).toBeNull();
  expect(q(host, "recon-kas-tertinggal-F1")).toBeNull();   // satu kalimat saja, di kotak pengajuan
  // pengajuan biasa tetap punya Tolak & Batalkan pengajuan, tanpa Batalkan pencatatan
  await klik(q(host, "recon-line-F2"));
  expect(q(host, "recon-ajuan-tolak-F2")).not.toBeNull();
  expect(q(host, "recon-ajuan-batal-F2")).not.toBeNull();
  expect(q(host, "recon-ajuan-kas-batal-F2")).toBeNull();
  await klik(q(host, "recon-line-F1"));
  await klik(q(host, "recon-ajuan-kas-batal-F1"));
  expect(mockReason.mock.calls[0][0]).toMatchObject({ testId: "recon-ajuan-kas-batal-reason" });
  expect(onAction).toHaveBeenCalledWith("F1", "catat/batal", { reason: "salah pilih akun beban" },
    expect.stringContaining("KSC/CASH-88"));
});
