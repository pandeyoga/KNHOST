// G5-B T11 (E7 + VB-4 + O9-3) — layar Uang Muka Pemasok: tombol "Beri uang muka" hanya dengan izin jenis hutang pihak,
// form menolak tanpa alasan, jaminan hanya pemasok non-produk, aksi baris mengikuti `aksi` dari server (izin per jenis
// hutang), konfirmasi menyebut nominal & PT dokumen, aksi uang memakai Idempotency-Key.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../../../components/ConfirmHost";
import { EntityScopeProvider } from "../../../../context/EntityScopeContext";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    put: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="" />
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
    onChange={(e) => p.onChange?.(e.target.value)} />,
  formatDateId: (v) => String(v || ""),
}));

/* eslint-disable import/first */
import SupplierPrepaymentsPanel from "../SupplierPrepaymentsPanel";
import { BIAYA, USAHA, aksiBaris, bolehUmp, catatanKontrolUmp, cekFormUmp, jenisPilihan, ledgerPihak, umpBody,
  umpKonfirmasi } from "../supplierPrepaymentShared";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const ENT = [{ id: "ent_ksc", short_name: "Sukacita", legal_name: "PT Kain Suka Cita" }];
const nb = (s) => String(s || "").replace(/[  ]/g, " ");
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el, selectedEntity = "ent_ksc") {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<EntityScopeProvider selectedEntity={selectedEntity} entities={ENT} canSwitch>{el}<ConfirmHost /></EntityScopeProvider>);
  });
  await flush();
}
async function click(el) { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); }
async function type(el, value) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
  await act(async () => { setter.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
  await flush(3);
}
async function pilih(el, value) {
  await act(async () => { el.value = value; el.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush(3);
}
const pengguna = (perms) => ({ id: "u1", role: "finance", permissions: perms });
const UMP = (over = {}) => ({ id: "ump_1", number: "KSC/UMP-00001", entity_id: "ent_ksc", pihak_id: "sup_a",
  pihak_nama: "Pabrik Benang", jenis: "uang_muka", jenis_label: "Uang muka", ledger: "usaha", amount: 2500000,
  alasan: "DP benang", status: "draft", status_label: "Draf", aksi: ["ubah", "ajukan", "batal"], ...over });
function route(items = [UMP()], meta = { kontrol: { min_orang: "2", batas_nominal: 0 }, tagihan_biaya_aktif: true }) {
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/supplier-prepayments/meta")) return Promise.resolve({ data: meta });
    if (url.endsWith("/supplier-prepayments")) return Promise.resolve({ data: { items, total: items.length } });
    if (url.endsWith("/bank-accounts")) {
      return Promise.resolve({ data: [{ id: "rek_a", name: "BCA Operasional", bank_name: "BCA", account_number: "777",
        entity_id: "ent_ksc", account_type: "bank", cash_type: "kas_besar", is_active: true }] });
    }
    if (url.endsWith("/expense-bills/meta")) return Promise.resolve({ data: { akun_beban: [{ code: "6-4100", name: "Beban Sewa" }] } });
    return Promise.resolve({ data: {} });
  });
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  [mockGet, mockPost, mockPatch].forEach((m) => m.mockReset());
  document.body.innerHTML = "";
});

test("pembantu — jenis hutang pihak, izin per jenis hutang, cek form, isi kiriman, jaminan hanya non-produk", () => {
  expect(ledgerPihak({ vendorKind: "non_produk" })).toBe(BIAYA);
  expect(ledgerPihak({ vendorKind: "produk" })).toBe(USAHA);
  expect(ledgerPihak({ pihakJenis: "makloon", vendorKind: "non_produk" })).toBe(USAHA);
  const p = { supplier_prepayment: ["view", "create"], expense_bill: ["view"] };
  expect(bolehUmp(p, USAHA, "create")).toBe(true);
  expect(bolehUmp(p, BIAYA, "create")).toBe(false);
  expect(bolehUmp(p, BIAYA, "view")).toBe(true);
  expect(cekFormUmp({ amount: "1000000", alasan: "" })).toBe("Tulis alasan uang muka (min. 5 huruf).");
  expect(cekFormUmp({ amount: "1000000", alasan: "DP" })).toBe("Tulis alasan uang muka (min. 5 huruf).");
  expect(cekFormUmp({ amount: "0", alasan: "DP benang" })).toBe("Isi nominal uang muka.");
  expect(cekFormUmp({ amount: "1000000", alasan: "DP benang" })).toBe("");
  expect(cekFormUmp({ amount: "1000000", alasan: "DP benang", allPt: true })).toMatch(/Pilih satu PT/);
  expect(cekFormUmp({ amount: "1", alasan: "jaminan sewa", jenis: "jaminan", ledger: USAHA })).toBe("Jaminan hanya untuk pemasok non-produk.");
  expect(cekFormUmp({ amount: "1", alasan: "DP sewa", ledger: BIAYA, tagihanBiayaAktif: false })).toMatch(/belum memakai Tagihan Biaya/);
  expect(jenisPilihan(USAHA).map((o) => o.value)).toEqual(["uang_muka"]);
  expect(jenisPilihan(BIAYA).map((o) => o.value)).toEqual(["uang_muka", "jaminan"]);
  expect(umpBody({ pihakId: "sup_a", amount: "2.500.000", alasan: "  DP benang ", rencanaTanggal: "2026-12-01" }))
    .toEqual({ pihak_jenis: "pemasok", pihak_id: "sup_a", jenis: "uang_muka", amount: 2500000, alasan: "DP benang",
      rencana_tanggal: "2026-12-01", notes: "" });
  expect(catatanKontrolUmp({ min_orang: "2", batas_nominal: 0 })).toBe("Setiap uang muka disetujui orang lain sebelum dibayar.");
  // G5-B putaran 1 (butir 3) — Ajukan tidak pernah menyetujui; jumlah orang 1 = pemegang izin setuju boleh sendiri
  expect(catatanKontrolUmp({ min_orang: "1", batas_nominal: 0 })).toMatch(/boleh pengajunya sendiri/);
  expect(catatanKontrolUmp({ min_orang: "1", batas_nominal: 5000000 })).not.toMatch(/langsung disetujui/);
  expect(aksiBaris({ aksi: ["batal", "ajukan", "ubah"] }).map((a) => a.key)).toEqual(["ajukan", "ubah", "batal"]);
});

test("konfirmasi menyebut nominal & PT dokumen (bayar: rekening; kembali/hangus: nominal sisa)", () => {
  const bayar = umpKonfirmasi("bayar", UMP({ status: "approved" }), { pihak: "Pabrik Benang", rekening: "BCA Operasional" });
  expect(bayar).toMatchObject({ amount: 2500000, entityId: "ent_ksc", title: "Bayar uang muka KSC/UMP-00001?" });
  expect(bayar.effect).toMatch(/ke Pabrik Benang dari BCA Operasional/);
  const hangus = umpKonfirmasi("hanguskan", UMP({ jenis: "jaminan", status: "paid", sisa: 700000 }), { akun: "6-4100 Beban Sewa" });
  expect(hangus).toMatchObject({ amount: 700000, entityId: "ent_ksc", danger: true });
  expect(hangus.effect).toMatch(/akun 6-4100 Beban Sewa/);
});

test("tombol 'Beri uang muka' hanya dengan izin buat jenis hutang pihak; tanpa izin lihat panel tidak tampil", async () => {
  route([]);
  await mount(<SupplierPrepaymentsPanel pihakId="sup_a" pihakNama="Pabrik Benang" currentUser={pengguna({ supplier_prepayment: ["view"] })} />);
  expect(q("ump-panel")).not.toBeNull();
  expect(q("ump-panel-create")).toBeNull();
  expect(q("ump-panel-state").textContent).toMatch(/Belum ada uang muka/);
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";
  mockGet.mockClear();

  // pemasok non-produk: izin Hutang Usaha saja tidak cukup (izin per jenis hutang, M25 a)
  await mount(<SupplierPrepaymentsPanel pihakId="sup_b" vendorKind="non_produk"
    currentUser={pengguna({ supplier_prepayment: ["view", "create"] })} />);
  expect(q("ump-panel")).toBeNull();
  expect(mockGet.mock.calls.some(([u]) => u === "/api/supplier-prepayments")).toBe(false);
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";

  await mount(<SupplierPrepaymentsPanel pihakId="sup_b" vendorKind="non_produk"
    currentUser={pengguna({ expense_bill: ["view", "create"] })} />);
  expect(q("ump-panel-create")).not.toBeNull();
  expect(q("ump-panel-create").disabled).toBe(false);
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = []; document.body.innerHTML = "";

  // Semua PT: tombol mati + alasan tertulis
  await mount(<SupplierPrepaymentsPanel pihakId="sup_a" currentUser={pengguna({ supplier_prepayment: ["view", "create"] })} />, "all");
  expect(q("ump-panel-create").disabled).toBe(true);
});

test("form menolak tanpa alasan; terisi → POST draf dengan Idempotency-Key", async () => {
  route([]);
  mockPost.mockResolvedValue({ data: UMP() });
  await mount(<SupplierPrepaymentsPanel pihakId="sup_a" pihakNama="Pabrik Benang"
    currentUser={pengguna({ supplier_prepayment: ["view", "create"] })} />);
  await click(q("ump-panel-create"));
  expect(q("ump-form")).not.toBeNull();
  expect(q("ump-form-kontrol").textContent).toBe("Setiap uang muka disetujui orang lain sebelum dibayar.");
  expect(q("ump-form-jenis").querySelector('option[value="jaminan"]')).toBeNull();   // pemasok produk: tanpa jaminan
  await type(q("ump-form-amount"), "2500000");
  expect(q("ump-form-submit").disabled).toBe(true);
  expect(q("ump-form-blok").textContent).toBe("Tulis alasan uang muka (min. 5 huruf).");
  await type(q("ump-form-alasan"), "DP benang");
  expect(q("ump-form-submit").disabled).toBe(false);
  await click(q("ump-form-submit"));
  const buat = mockPost.mock.calls.filter(([u]) => u === "/api/supplier-prepayments");
  expect(buat).toHaveLength(1);
  expect(buat[0][1]).toMatchObject({ pihak_id: "sup_a", amount: 2500000, alasan: "DP benang", jenis: "uang_muka" });
  expect(buat[0][2].headers["Idempotency-Key"]).toMatch(/^ump-form-/);
  expect(nb(q("ump-panel-notice").textContent)).toMatch(/KSC\/UMP-00001 dibuat sebagai draf — Rp 2\.500\.000/);
});

test("aksi baris mengikuti `aksi` server; ajukan/setujui/bayar berkonfirmasi nominal & PT", async () => {
  route([UMP(), UMP({ id: "ump_2", number: "KSC/UMP-00002", status: "submitted", status_label: "Diajukan", aksi: ["setujui", "tolak"] }),
    UMP({ id: "ump_3", number: "KSC/UMP-00003", status: "approved", status_label: "Disetujui", aksi: ["bayar"] }),
    UMP({ id: "ump_4", number: "KSC/UMP-00004", status: "submitted", status_label: "Diajukan", aksi: [] })]);
  mockPost.mockImplementation((url) => Promise.resolve({ data: { status: url.endsWith("/submit") ? "submitted" : "approved" } }));
  await mount(<SupplierPrepaymentsPanel pihakId="sup_a" pihakNama="Pabrik Benang"
    currentUser={pengguna({ supplier_prepayment: ["view", "create", "approve", "pay"] })} />);
  expect(q("ump-act-ajukan-ump_1")).not.toBeNull();
  expect(q("ump-act-setujui-ump_1")).toBeNull();
  expect(q("ump-act-setujui-ump_2")).not.toBeNull();
  expect(q("ump-act-bayar-ump_3")).not.toBeNull();
  expect(q("ump-row-ump_4").querySelectorAll("button")).toHaveLength(0);   // server tidak memberi aksi → tanpa tombol

  await click(q("ump-act-ajukan-ump_1"));
  const pesan = nb(q("ump-confirm-ajukan-message").textContent);
  expect(pesan).toMatch(/Rp 2\.500\.000/);
  expect(pesan).toMatch(/PT Kain Suka Cita/);
  await click(q("ump-confirm-ajukan-confirm"));
  const ajukan = mockPost.mock.calls.filter(([u]) => u === "/api/supplier-prepayments/ump_1/submit");
  expect(ajukan).toHaveLength(1);
  expect(ajukan[0][2].headers["Idempotency-Key"]).toBeTruthy();
  expect(q("ump-panel-notice").textContent).toMatch(/diajukan; menunggu persetujuan\./);

  // Batal di dialog → tidak ada kiriman
  await click(q("ump-act-setujui-ump_2"));
  await click(q("ump-confirm-setujui-cancel"));
  expect(mockPost.mock.calls.filter(([u]) => u.endsWith("/ump_2/approve"))).toHaveLength(0);

  // Bayar: rekening tunggal terisi otomatis → konfirmasi menyebut rekening, nominal, PT
  await click(q("ump-act-bayar-ump_3"));
  expect(q("ump-bayar-modal")).not.toBeNull();
  expect(q("ump-bayar-submit").disabled).toBe(false);
  await click(q("ump-bayar-submit"));
  const bayarPesan = nb(q("ump-confirm-bayar-message").textContent);
  expect(bayarPesan).toMatch(/dari BCA Operasional · BCA 777/);
  expect(bayarPesan).toMatch(/Rp 2\.500\.000/);
  expect(bayarPesan).toMatch(/PT Kain Suka Cita/);
  await click(q("ump-confirm-bayar-confirm"));
  const bayar = mockPost.mock.calls.filter(([u]) => u === "/api/supplier-prepayments/ump_3/pay");
  expect(bayar).toHaveLength(1);
  expect(bayar[0][1]).toMatchObject({ account_id: "rek_a", method: "transfer" });
});

test("jaminan pemasok non-produk: pilihan jaminan ada; hangus wajib akun beban & alasan", async () => {
  route([UMP({ id: "ump_j", number: "KSC/UMP-00009", jenis: "jaminan", jenis_label: "Jaminan", ledger: "biaya", status: "paid",
    status_label: "Dibayar", sisa: 700000, aksi: ["kembalikan", "hanguskan"] })]);
  mockPost.mockResolvedValue({ data: { status: "paid" } });
  await mount(<SupplierPrepaymentsPanel pihakId="sup_b" pihakNama="Sewa Ruko" vendorKind="non_produk"
    currentUser={pengguna({ expense_bill: ["view", "create", "approve", "pay"] })} />);
  await click(q("ump-panel-create"));
  expect(q("ump-form-jenis").querySelector('option[value="jaminan"]')).not.toBeNull();
  await click(q("ump-form-close"));
  await click(q("ump-act-hanguskan-ump_j"));
  expect(q("ump-hanguskan-amount").value).toBe("700000");
  expect(q("ump-hanguskan-blok").textContent).toBe("Pilih akun beban.");
  await pilih(q("ump-hanguskan-akun"), "6-4100");
  expect(q("ump-hanguskan-blok").textContent).toBe("Tulis alasan (min. 5 huruf).");
  await type(q("ump-hanguskan-notes"), "kontrak putus, deposit tidak kembali");
  expect(q("ump-hanguskan-submit").disabled).toBe(false);
  await click(q("ump-hanguskan-submit"));
  expect(nb(q("ump-confirm-hanguskan-message").textContent)).toMatch(/6-4100 Beban Sewa[\s\S]*Rp 700\.000/);
  await click(q("ump-confirm-hanguskan-confirm"));
  const h = mockPost.mock.calls.filter(([u]) => u === "/api/supplier-prepayments/ump_j/forfeit");
  expect(h).toHaveLength(1);
  expect(h[0][1]).toMatchObject({ amount: 700000, akun_beban: "6-4100", alasan: "kontrak putus, deposit tidak kembali" });
});
