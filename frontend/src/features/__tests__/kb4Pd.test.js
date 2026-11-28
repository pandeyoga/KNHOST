// Kas & Bank bagian 4 (Tugas 4a) — layar Form PD (C7). Rancangan
// `docs/superpowers/specs/2026-11-28-kas-bank-4-uang-muka-design.md` §5.1, §5.2, §5.6, §7.9 (3–5); kontrak server Tugas 2
// (`pemegang`, `bisa_ajukan`/`alasan_ajukan`, `POST …/cancel {alasan}`, `GET /cash-advances/karyawan`, `lpj_jatuh_tempo` +
// `tenggat_status` + `tenggat_hari_lewat`, antrean meja `lpj_uang_muka_lewat_tenggat`, pemberitahuan
// `lpj_uang_muka_tenggat`).
//  F1  form PD: "Pemegang uang" bawaan "Saya sendiri"; pemegang izin buat memilih karyawan HR PT itu (pemilih server);
//      kiriman `pemegang` {jenis: pengguna} / {jenis: karyawan, id}; ganti PT mengosongkan karyawan; ubah draf membaca
//      pemegang tersimpan; tanpa izin buat → pilihan mati beralasan dan `pemegang` tidak dikirim.
//  R1  rincian: Ajukan mati + kalimat server (`alasan_ajukan`) di sebelahnya bila `bisa_ajukan` false; selain itu hidup.
//  R2  Batalkan PD: pembuat ber-izin buat / pemegang izin tolak, PD belum cair; alasan wajib (askReason) → satu POST
//      ber-Idempotency-Key; PD cair / bukan pembuat tanpa izin tolak → tanpa tombol; PD batal → status & alasan tampil.
//  R3  rincian: pemegang uang (+ pembuat), tenggat LPJ (tanggal + lencana / "LPJ sudah diajukan"); cairkan menyebut
//      pemegang.
//  D1  daftar Kas Kecil: lencana tenggat ("LPJ jatuh tempo 5 Des" · "Lewat 3 hari") di kolom pertanggungjawaban; nama
//      pemegang di kolom pemohon; PD batal bertanda "Dibatalkan".
//  M1  Meja Keuangan: kartu "LPJ uang muka lewat tenggat" (izin `cash_advance.view`); baris → pop-up → "Buka PD di Kas
//      Kecil" membuka rincian PD (petty-cash, fokus cash_advance).
//  N1  pemberitahuan tenggat LPJ: label jenis + membuka rincian PD (doc server, atau id dari `ref`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CashAdvanceForm from "../pettycash/CashAdvanceForm";
import CashAdvanceDetail from "../pettycash/CashAdvanceDetail";
import PettyCashView from "../pettycash/PettyCashView";
import { CA_STATUS, namaPemegang, tanggalRingkas, tenggatLencana } from "../pettycash/pettyCashShared";
import FinanceDesk, { PERLU_TINDAKAN, susunKelompok } from "../finance/FinanceDesk";
import { docLinkTarget, rowLink } from "../sales_admin/workDeskApi";
import { notifDocTarget } from "../notifications/notifDocTarget";
import { typeLabel } from "../../components/NotificationCenter";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { todayWib } from "../../utils/formatters";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    delete: () => Promise.resolve({ data: {} }), put: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const Sel = (p) => (<>
    {p.onSearchChange && <input data-testid={`${p["data-testid"]}-search`} onChange={(e) => p.onSearchChange(e.target.value)} />}
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="">-</option>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select></>
  );
  return { __esModule: true, default: Sel, KNSelect: Sel };
});
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={() => {}} />,
  formatDateId: (v) => String(v || ""),
}));
const mockAskReason = jest.fn();
const mockAskConfirm = jest.fn();
jest.mock("../../services/confirmService", () => ({
  __esModule: true,
  askConfirm: (...a) => mockAskConfirm(...a),
  askReason: (...a) => mockAskReason(...a),
  askText: jest.fn(async () => null),
  askChoice: jest.fn(async () => null),
  REASON_MIN_LENGTH: 5,
  default: {},
}));
const mockGo = jest.fn();
jest.mock("../../context/AppNavContext", () => ({
  __esModule: true,
  useAppNav: () => ({ go: mockGo, canOpen: () => true, openDocument: () => {}, previewsEnabled: false,
    openDocPreview: () => {}, closeDocPreview: () => {}, openSupplierCard: () => {}, cardsEnabled: false }),
}));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: () => {} }));
jest.mock("../../components/AskKnButton", () => ({ __esModule: true, AskKnButton: () => null, PENDING_KEY: "x" }));
jest.mock("../sales_admin/SoTrackerCard", () => () => null);
jest.mock("../finance/TaxIssueDialog", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const ENTS = [{ id: "ent_ksc", legal_name: "PT Kain Suka Cita", short_name: "KSC" },
  { id: "ent_kanda", legal_name: "PT Kanda", short_name: "KANDA" }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const txt = (el) => String(el?.textContent || "").replace(/\s+/g, " ").trim();
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={ENTS}>{el}</EntityScopeProvider>);
  });
  await flush();
  return host;
}
async function click(el) {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await flush();
}
async function choose(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
async function ketik(el, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await flush();
}
const gets = (frag) => mockGet.mock.calls.filter(([u]) => String(u).includes(frag));
const posts = (frag) => mockPost.mock.calls.filter(([u]) => String(u).includes(frag));

const KARYAWAN = [{ id: "emp_a", code: "K-01", name: "Andi Sopir" }, { id: "emp_b", code: "", name: "Budi Gudang" }];
function rute(map = {}) {
  mockGet.mockImplementation((url, cfg) => {
    if (url.endsWith("/cash-advances/karyawan")) {
      const eid = cfg?.params?.entity_id;
      return Promise.resolve({ data: eid === "ent_ksc" ? KARYAWAN : [] });
    }
    const hit = Object.keys(map).sort((a, b) => b.length - a.length).find((k) => url.endsWith(k));
    return Promise.resolve({ data: hit ? map[hit] : [] });
  });
}
beforeEach(() => {
  rute();
  mockPost.mockResolvedValue({ data: {} });
  mockPatch.mockResolvedValue({ data: {} });
  mockAskConfirm.mockResolvedValue(true);
});
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  mockGet.mockReset(); mockPost.mockReset(); mockPatch.mockReset(); mockAskReason.mockReset(); mockAskConfirm.mockReset();
  mockGo.mockReset();
  document.body.innerHTML = "";
});

const STAF = { id: "usr_sari", name: "Sari", role: "sales",
  permissions: { cash_advance: ["view", "create", "update", "submit"] } };
const PENYUNTING = { id: "usr_edit", name: "Edi", role: "x", permissions: { cash_advance: ["view", "update"] } };
const PENOLAK = { id: "usr_tolak", name: "Tono", role: "manager", permissions: { cash_advance: ["view", "reject"] } };
const FIN = { id: "usr_fin", name: "Fina", role: "finance", permissions: { cash_advance: ["view", "create", "disburse"] } };
const HARI_INI = todayWib();
const geser = (n) => {
  const d = new Date(`${HARI_INI}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
const pd = (over = {}) => ({
  id: "ca1", number: "KSC/PD-0001", status: "draft", entity_id: "ent_ksc", total_amount: 500000, lines: [], approvals: [],
  kegiatan: "Kirim barang", created_by: "Sari", created_by_id: "usr_sari",
  pemegang: { jenis: "pengguna", id: "usr_sari", nama: "Sari" }, bisa_ajukan: true, alasan_ajukan: "",
  lpj_jatuh_tempo: null, tenggat_status: null, tenggat_hari_lewat: 0, ...over,
});

const BARIS = [{ description: "solar", qty: 1, satuan: "unit", unit_price: 500000, amount: 500000, catatan: "" }];

// ── F1 — form PD: pemegang uang ─────────────────────────────────────────────────────────────────────────────────────
describe("F1 — form PD: Pemegang uang", () => {
  async function isiBaris() {
    await ketik(q("ca-line-qty-0"), "1");
    await ketik(q("ca-line-price-0"), "500000");
  }

  test("bawaan Saya sendiri → POST pemegang {jenis: pengguna}; pilihan karyawan dari server PT itu", async () => {
    const onSaved = jest.fn();
    mockPost.mockResolvedValue({ data: pd() });
    await mount(<CashAdvanceForm entities={ENTS} selectedEntity="ent_ksc" currentUser={STAF} onCancel={() => {}}
      onSaved={onSaved} />);
    const sel = q("ca-pemegang");
    expect(sel.value).toBe("pengguna");
    expect(sel.disabled).toBe(false);
    expect([...sel.options].map((o) => o.textContent)).toEqual(["-", "Saya sendiri", "Andi Sopir · K-01", "Budi Gudang"]);
    expect(gets("/cash-advances/karyawan")[0][1]).toEqual({ params: { entity_id: "ent_ksc" } });
    await isiBaris();
    await click(q("ca-submit"));
    expect(posts("/cash-advances")).toHaveLength(1);
    expect(mockPost.mock.calls[0][1].pemegang).toEqual({ jenis: "pengguna" });
    expect(onSaved).toHaveBeenCalledTimes(1);
  });

  test("ketik di pemilih → dicari ke server (q, sesudah jeda); daftar penuh 50 → kalimat terpotong; pilihan tetap terbaca", async () => {
    const banyak = Array.from({ length: 50 }, (_, i) => ({ id: `emp_${i}`, code: "", name: `Karyawan ${i}` }));
    mockGet.mockImplementation((url, cfg) => {
      if (!url.endsWith("/cash-advances/karyawan")) return Promise.resolve({ data: [] });
      return Promise.resolve({ data: cfg.params.q ? [{ id: "emp_z", code: "Z-9", name: "Zaki Kurir" }] : banyak });
    });
    await mount(<CashAdvanceForm entities={ENTS} selectedEntity="ent_ksc" currentUser={FIN} onCancel={() => {}}
      onSaved={() => {}} />);
    expect(q("ca-pemegang-terpotong").textContent).toBe("Menampilkan 50 pertama — ketik nama untuk mencari.");
    expect(gets("/cash-advances/karyawan")[0][1]).toEqual({ params: { entity_id: "ent_ksc" } });
    await ketik(q("ca-pemegang-search"), "zak");
    expect(gets("/cash-advances/karyawan")).toHaveLength(1);   // belum: masih dalam jeda ketik
    await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
    await flush();
    expect(gets("/cash-advances/karyawan")).toHaveLength(2);
    expect(gets("/cash-advances/karyawan")[1][1]).toEqual({ params: { entity_id: "ent_ksc", q: "zak" } });
    expect(document.querySelector('[data-testid="ca-pemegang-terpotong"]')).toBeNull();
    await choose(q("ca-pemegang"), "emp_z");
    // Hapus teks cari → daftar penuh lagi; pilihan Zaki tetap ada di opsi.
    await ketik(q("ca-pemegang-search"), "");
    await flush();
    expect([...q("ca-pemegang").options].map((o) => o.textContent)).toContain("Zaki Kurir · Z-9");
    expect(q("ca-pemegang").value).toBe("emp_z");
  });

  test("pilih karyawan → POST pemegang {jenis: karyawan, id}; ganti PT mengosongkan karyawan", async () => {
    mockPost.mockResolvedValue({ data: pd() });
    await mount(<CashAdvanceForm entities={ENTS} selectedEntity="ent_ksc" currentUser={FIN} onCancel={() => {}}
      onSaved={() => {}} />);
    await choose(q("ca-pemegang"), "emp_a");
    expect(q("ca-pemegang").value).toBe("emp_a");
    await isiBaris();
    await click(q("ca-submit"));
    expect(mockPost.mock.calls[0][1].pemegang).toEqual({ jenis: "karyawan", id: "emp_a" });
    // PT lain: karyawan PT pertama tidak berlaku lagi → kembali ke pembuat sendiri, daftar dimuat untuk PT baru
    await choose(q("ca-entity"), "ent_kanda");
    expect(q("ca-pemegang").value).toBe("pengguna");
    expect(gets("/cash-advances/karyawan").at(-1)[1]).toEqual({ params: { entity_id: "ent_kanda" } });
  });

  test("ubah draf berpemegang karyawan: terbaca; penyunting bukan pembuat → label pembuat PD", async () => {
    const rec = pd({ pemegang: { jenis: "karyawan", id: "emp_b", nama: "Budi Gudang" }, created_by: "Sari", lines: BARIS });
    mockPatch.mockResolvedValue({ data: rec });
    await mount(<CashAdvanceForm record={rec} entities={ENTS} selectedEntity="ent_ksc"
      currentUser={{ ...FIN, permissions: { cash_advance: ["view", "create", "update"] } }} onCancel={() => {}}
      onSaved={() => {}} />);
    const sel = q("ca-pemegang");
    expect(sel.value).toBe("emp_b");
    expect(sel.options[1].textContent).toBe("Pembuat PD (Sari)");
    await choose(sel, "pengguna");
    await click(q("ca-submit"));
    expect(mockPatch.mock.calls[0][0]).toBe("/api/cash-advances/ca1");
    expect(mockPatch.mock.calls[0][1].pemegang).toEqual({ jenis: "pengguna" });
  });

  test("tanpa izin buat (hanya ubah): pilihan mati beralasan, daftar karyawan tidak diminta, pemegang tidak dikirim", async () => {
    const rec = pd({ pemegang: { jenis: "karyawan", id: "emp_b", nama: "Budi Gudang" }, lines: BARIS });
    mockPatch.mockResolvedValue({ data: rec });
    await mount(<CashAdvanceForm record={rec} entities={ENTS} selectedEntity="ent_ksc" currentUser={PENYUNTING}
      onCancel={() => {}} onSaved={() => {}} />);
    const sel = q("ca-pemegang");
    expect(sel.disabled).toBe(true);
    expect(txt(q("ca-pemegang-reason"))).toContain("izin membuat pengajuan dana");
    expect(gets("/cash-advances/karyawan")).toHaveLength(0);
    // pemegang tersimpan tetap terlihat walau daftar karyawan tidak dimuat
    expect([...sel.options].map((o) => o.textContent)).toContain("Budi Gudang");
    await click(q("ca-submit"));
    expect(mockPatch.mock.calls[0][1]).not.toHaveProperty("pemegang");
  });

  test("daftar karyawan gagal dimuat → kalimat galat, Saya sendiri tetap bisa", async () => {
    mockGet.mockImplementation((url) => (url.endsWith("/cash-advances/karyawan")
      ? Promise.reject({ response: { status: 500, data: { detail: "boom" } } }) : Promise.resolve({ data: [] })));
    await mount(<CashAdvanceForm entities={ENTS} selectedEntity="ent_ksc" currentUser={STAF} onCancel={() => {}}
      onSaved={() => {}} />);
    expect(txt(q("ca-pemegang-error"))).toContain("Daftar karyawan belum bisa dimuat");
    expect(q("ca-pemegang").value).toBe("pengguna");
  });
});

// ── R1 — Ajukan mati beralasan ──────────────────────────────────────────────────────────────────────────────────────
const ALASAN = "Anda masih memegang uang muka KSC/PD-0000 (Rp 300.000, LPJ jatuh tempo 5 Desember 2026). Selesaikan "
  + "LPJ-nya dulu sebelum mengajukan uang muka baru.";
const rincian = (ca, user, extra = {}) => mount(<CashAdvanceDetail ca={ca} currentUser={user} entities={ENTS}
  onEdit={extra.onEdit || (() => {})} onChanged={extra.onChanged || (() => {})} flash={extra.flash || (() => {})} />);

describe("R1 — Ajukan mati dengan kalimat server", () => {
  test("bisa_ajukan false → tombol mati, kalimat server di sebelahnya, tanpa POST", async () => {
    await rincian(pd({ bisa_ajukan: false, alasan_ajukan: ALASAN }), STAF);
    const b = q("ca-submit-btn");
    expect(b.disabled).toBe(true);
    expect(txt(q("ca-submit-reason"))).toBe(ALASAN);
    expect(b.getAttribute("aria-describedby")).toBe("ca-submit-reason");
    await click(b);
    expect(mockPost).not.toHaveBeenCalled();
  });

  test("bisa_ajukan true → hidup, satu POST submit; tanpa bidang (dokumen lama/jawaban aksi) juga hidup", async () => {
    mockPost.mockResolvedValue({ data: pd({ status: "pending_atasan" }) });
    await rincian(pd(), STAF);
    expect(q("ca-submit-reason")).toBeNull();
    await click(q("ca-submit-btn"));
    expect(posts("/cash-advances/ca1/submit")).toHaveLength(1);
    for (const r of roots) await act(async () => { r.unmount(); });
    roots = []; document.body.innerHTML = "";
    const lama = pd();
    delete lama.bisa_ajukan; delete lama.alasan_ajukan;
    await rincian(lama, STAF);
    expect(q("ca-submit-btn").disabled).toBe(false);
  });
});

// ── R2 — Batalkan PD ────────────────────────────────────────────────────────────────────────────────────────────────
describe("R2 — Batalkan PD beralasan", () => {
  test("pembuat ber-izin buat, PD draf → alasan wajib → satu POST cancel ber-Idempotency-Key", async () => {
    const onChanged = jest.fn(); const flash = jest.fn();
    mockAskReason.mockResolvedValue("salah ketik nominal");
    mockPost.mockResolvedValue({ data: pd({ status: "cancelled", cancelled_reason: "salah ketik nominal" }) });
    await rincian(pd(), STAF, { onChanged, flash });
    await click(q("ca-cancel-btn"));
    expect(mockAskReason).toHaveBeenCalledTimes(1);
    const opsi = mockAskReason.mock.calls[0][0];
    expect(opsi.title).toBe("Batalkan KSC/PD-0001?");
    expect(opsi.danger).toBe(true);
    expect(posts("/cash-advances/ca1/cancel")).toHaveLength(1);
    const [, body, cfg] = mockPost.mock.calls[0];
    expect(body).toEqual({ alasan: "salah ketik nominal" });
    expect(cfg?.headers?.["Idempotency-Key"]).toBeTruthy();
    expect(onChanged).toHaveBeenCalledWith(expect.objectContaining({ status: "cancelled" }));
    expect(flash).toHaveBeenCalledWith("KSC/PD-0001 dibatalkan.");
  });

  test("alasan dibatalkan → tanpa POST; galat server tampil di rincian", async () => {
    mockAskReason.mockResolvedValueOnce(null);
    await rincian(pd({ status: "approved" }), STAF);
    await click(q("ca-cancel-btn"));
    expect(mockPost).not.toHaveBeenCalled();
    mockAskReason.mockResolvedValueOnce("sudah tidak perlu");
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: "PD KSC/PD-0001 sedang dicairkan." } } });
    await click(q("ca-cancel-btn"));
    expect(txt(q("ca-detail-error"))).toContain("sedang dicairkan");
  });

  test("siapa & kapan: pemegang izin tolak boleh (bukan pembuat); pembuat lain tanpa izin tolak & PD cair → tanpa tombol", async () => {
    await rincian(pd({ status: "pending_finance" }), PENOLAK);
    expect(q("ca-cancel-btn")).not.toBeNull();
    for (const r of roots) await act(async () => { r.unmount(); });
    roots = []; document.body.innerHTML = "";
    await rincian(pd({ status: "pending_finance" }), FIN);                     // izin buat, tetapi bukan pembuat
    expect(q("ca-cancel-btn")).toBeNull();
    for (const r of roots) await act(async () => { r.unmount(); });
    roots = []; document.body.innerHTML = "";
    await rincian(pd({ status: "disbursed" }), { ...STAF, permissions: { cash_advance: ["view", "create", "reject"] } });
    expect(q("ca-cancel-btn")).toBeNull();
  });

  test("PD batal: status Dibatalkan, alasan & pembatal tampil, tanpa aksi", async () => {
    await rincian(pd({ status: "cancelled", cancelled_reason: "salah ketik nominal", cancelled_by: "Sari",
      bisa_ajukan: false, alasan_ajukan: "Hanya PD draft/ditolak yang bisa diajukan" }), STAF);
    expect(txt(q("ca-detail-status"))).toBe("Dibatalkan");
    expect(txt(q("ca-detail-cancelled"))).toContain("salah ketik nominal");
    expect(txt(q("ca-detail-cancelled"))).toContain("Sari");
    expect(q("ca-cancel-btn")).toBeNull();
    expect(q("ca-submit-btn")).toBeNull();
    expect(q("ca-submit-reason")).toBeNull();
    expect(CA_STATUS.cancelled.label).toBe("Dibatalkan");
  });
});

// ── R3 — rincian: pemegang & tenggat; cairkan menyebut pemegang ─────────────────────────────────────────────────────
describe("R3 — rincian: pemegang uang & tenggat LPJ", () => {
  test("pemegang karyawan: nama + pembuat; tenggat lewat → tanggal + lencana", async () => {
    await rincian(pd({ status: "disbursed", created_by: "Fina", created_by_id: "usr_fin",
      pemegang: { jenis: "karyawan", id: "emp_a", nama: "Andi Sopir" },
      lpj_jatuh_tempo: "2026-12-05", tenggat_status: "lewat", tenggat_hari_lewat: 3 }), FIN);
    expect(txt(q("ca-detail-pemegang"))).toBe("Andi Sopir (karyawan)");
    expect(txt(q("ca-detail-tenggat"))).toContain("05 Des 2026");
    expect(txt(q("ca-detail-tenggat-badge"))).toBe("Lewat 3 hari");
  });

  test("tenggat terpenuhi → 'LPJ sudah diajukan', tanpa lencana; belum cair → tanpa baris tenggat", async () => {
    await rincian(pd({ status: "disbursed", lpj_jatuh_tempo: "2026-12-05", tenggat_status: "terpenuhi" }), STAF);
    expect(txt(q("ca-detail-tenggat"))).toContain("LPJ sudah diajukan");
    expect(q("ca-detail-tenggat-badge")).toBeNull();
    expect(txt(q("ca-detail-pemegang"))).toBe("Sari");
    for (const r of roots) await act(async () => { r.unmount(); });
    roots = []; document.body.innerHTML = "";
    await rincian(pd(), STAF);
    expect(q("ca-detail-tenggat")).toBeNull();
  });

  test("cairkan: konfirmasi menyebut pemegang uang (bukan pembuat)", async () => {
    rute({ "/bank-accounts": [{ id: "rek_k", name: "Kas Kecil KSC", entity_id: "ent_ksc", account_type: "cash",
      cash_type: "kas_kecil", is_active: true }] });
    mockAskConfirm.mockResolvedValue(false);
    await rincian(pd({ status: "approved", created_by: "Fina", pemegang: { jenis: "karyawan", id: "emp_a",
      nama: "Andi Sopir" } }), FIN);
    await click(q("ca-disburse-btn"));
    await click(q("ca-disburse-confirm"));
    expect(mockAskConfirm).toHaveBeenCalledTimes(1);
    const efek = mockAskConfirm.mock.calls[0][0].message.props.children[0];   // `moneyMessage`: {effect}<br/>Nominal …
    expect(efek).toContain("sebagai uang muka Andi Sopir.");
  });
});

// ── D1 — daftar Kas Kecil: lencana tenggat, pemegang, PD batal ─────────────────────────────────────────────────────
describe("D1 — daftar Kas Kecil", () => {
  const tahun = HARI_INI.slice(0, 4);
  test("tenggatLencana: aman/besok/hari ini/lewat/terpenuhi/belum cair", () => {
    const jt = `${tahun}-12-05`;
    expect(tenggatLencana({ lpj_jatuh_tempo: jt, tenggat_status: "aman" }, `${tahun}-11-28`).teks)
      .toBe("LPJ jatuh tempo 5 Des");
    expect(tenggatLencana({ lpj_jatuh_tempo: jt, tenggat_status: "jatuh_tempo_besok" }, `${tahun}-12-04`).teks)
      .toBe("LPJ jatuh tempo besok, 5 Des");
    expect(tenggatLencana({ lpj_jatuh_tempo: jt, tenggat_status: "aman" }, jt).teks).toBe("LPJ jatuh tempo hari ini");
    const lewat = tenggatLencana({ lpj_jatuh_tempo: jt, tenggat_status: "lewat", tenggat_hari_lewat: 3 }, `${tahun}-12-08`);
    expect(lewat.teks).toBe("Lewat 3 hari");
    expect(lewat.judul).toContain("05 Des");
    expect(lewat.nada).toBe("lewat");
    expect(tenggatLencana({ lpj_jatuh_tempo: jt, tenggat_status: "terpenuhi" })).toBeNull();
    expect(tenggatLencana({ lpj_jatuh_tempo: null, tenggat_status: null })).toBeNull();
    expect(tanggalRingkas(`${Number(tahun) + 1}-01-03`, `${tahun}-12-30`)).toBe(`3 Jan ${Number(tahun) + 1}`);
    expect(namaPemegang({ created_by: "Sari" })).toBe("Sari");
    expect(namaPemegang({ created_by: "Sari", pemegang: { jenis: "karyawan", nama: "Andi" } })).toBe("Andi");
  });

  const baris = (over) => ({ entity_id: "ent_ksc", requester: "Fina", purpose: "Kirim", divisi: "", amount: 500000,
    status: "disbursed", stage: "dicairkan", settlement: null, updated_at: "2026-11-27T03:00:00Z",
    pemegang: { jenis: "pengguna", id: "usr_fin", nama: "Fina" }, lpj_jatuh_tempo: null, tenggat_status: null,
    tenggat_hari_lewat: 0, ...over });
  const WL = { items: [
    baris({ id: "ca_l", number: "PD-L", lpj_jatuh_tempo: geser(-3), tenggat_status: "lewat", tenggat_hari_lewat: 3,
      pemegang: { jenis: "karyawan", id: "emp_a", nama: "Andi Sopir" } }),
    baris({ id: "ca_a", number: "PD-A", lpj_jatuh_tempo: geser(5), tenggat_status: "aman" }),
    baris({ id: "ca_t", number: "PD-T", lpj_jatuh_tempo: geser(-1), tenggat_status: "terpenuhi", stage: "dipertanggungjawabkan",
      settlement: { id: "stl_t", number: "LPJ-T", status: "submitted", spent: 400000, refund_due: 100000, reimburse_due: 0 } }),
    baris({ id: "ca_d", number: "PD-D", status: "draft", stage: "diajukan" }),
    baris({ id: "ca_x", number: "PD-X", status: "cancelled", stage: "selesai" }),
  ], total: 5, page: 1, page_size: 25, stage_counts: { diajukan: 1, dicairkan: 2, dipertanggungjawabkan: 1, selesai: 1 } };

  test("lencana di kolom pertanggungjawaban; nama pemegang; PD batal bertanda", async () => {
    rute({ "/petty-cash/worklist": WL });
    await mount(<PettyCashView currentUser={FIN} selectedEntity="ent_ksc" entities={ENTS} />);
    expect(txt(q("pc-tenggat-ca_l"))).toBe("Lewat 3 hari");
    expect(q("pc-tenggat-ca_l").getAttribute("data-tone")).toBe("danger");
    expect(q("pc-tenggat-ca_a").getAttribute("data-tone")).toBe("info");
    expect(txt(q("pc-tenggat-ca_a"))).toMatch(/^LPJ jatuh tempo \d{1,2} [A-Z][a-z]{2}( \d{4})?$/);
    expect(q("pc-tenggat-ca_t")).toBeNull();
    expect(q("pc-tenggat-ca_d")).toBeNull();
    expect(txt(q("pc-row-ca_l"))).toContain("Andi Sopir");
    expect(txt(q("pc-row-stage-sub-ca_x"))).toBe("Dibatalkan");
  });

  test("buka baris → rincian dimuat ulang dari server (bisa_ajukan); sesudah aksi pun dimuat ulang", async () => {
    const draf = pd({ id: "ca_d", number: "PD-D", bisa_ajukan: false, alasan_ajukan: ALASAN });
    rute({ "/petty-cash/worklist": WL, "/cash-advances/ca_d": draf });
    mockAskReason.mockResolvedValue("tidak jadi berangkat");
    mockPost.mockResolvedValue({ data: { ...draf, status: "cancelled", bisa_ajukan: undefined } });
    await mount(<PettyCashView currentUser={STAF} selectedEntity="ent_ksc" entities={ENTS} />);
    await click(q("pc-open-ca_d"));
    expect(q("ca-submit-btn").disabled).toBe(true);
    expect(txt(q("ca-submit-reason"))).toBe(ALASAN);
    const sebelum = gets("/cash-advances/ca_d").length;
    await click(q("ca-cancel-btn"));
    expect(posts("/cash-advances/ca_d/cancel")).toHaveLength(1);
    expect(gets("/cash-advances/ca_d").length).toBeGreaterThan(sebelum);
  });

  test("simpan form → rincian PD dibaca dari server (bidang turunan ikut)", async () => {
    const baru = pd({ id: "ca_new", number: "PD-NEW", bisa_ajukan: false, alasan_ajukan: ALASAN });
    rute({ "/petty-cash/worklist": { ...WL, items: [] }, "/cash-advances/ca_new": baru });
    mockPost.mockResolvedValue({ data: { ...baru, bisa_ajukan: undefined, alasan_ajukan: undefined } });
    await mount(<PettyCashView currentUser={STAF} selectedEntity="ent_ksc" entities={ENTS} />);
    await click(q("pc-create-btn"));
    await ketik(q("ca-line-qty-0"), "1");
    await ketik(q("ca-line-price-0"), "500000");
    await click(q("ca-submit"));
    expect(gets("/cash-advances/ca_new")).toHaveLength(1);
    expect(q("ca-submit-btn").disabled).toBe(true);
    expect(txt(q("ca-submit-reason"))).toBe(ALASAN);
  });

  test("tautan pemberitahuan/meja (fokus cash_advance) membuka rincian PD", async () => {
    rute({ "/petty-cash/worklist": WL, "/cash-advances/ca_l": pd({ id: "ca_l", number: "PD-L", status: "disbursed" }) });
    await mount(<PettyCashView currentUser={FIN} selectedEntity="ent_ksc" entities={ENTS}
      focusDoc={{ focus_type: "cash_advance", focus_id: "ca_l", number: "PD-L", nonce: 1 }} onClearFocus={() => {}} />);
    expect(q("pc-detail-modal")).not.toBeNull();
    expect(txt(q("ca-detail-number"))).toBe("PD-L");
  });
});

// ── M1 — Meja Keuangan: LPJ uang muka lewat tenggat ────────────────────────────────────────────────────────────────
const BARIS_LPJ = { ref_type: "cash_advance", ref_id: "ca_l", number: "KSC/PD-0007", title: "Andi Sopir",
  subtitle: "Kirim barang · jatuh tempo 25 November 2026 · dibuat Fina", value: 750000, age_days: 3,
  at: "2026-11-25", age_kind: "overdue", badge: "lewat", action: "Buka", action_kind: "open", entity_id: "ent_ksc",
  pemegang: { jenis: "karyawan", id: "emp_a", nama: "Andi Sopir" }, lpj_jatuh_tempo: "2026-11-25", hari_lewat: 3,
  kegiatan: "Kirim barang", pembuat: "Fina" };
const MEJA = { queues: [{ id: "lpj_uang_muka_lewat_tenggat", label: "LPJ uang muka lewat tenggat", count: 1,
  rows: [BARIS_LPJ], oldest_age_days: 3, action_label: "Buka", value_label: "Nominal" }], not_my_desk: [] };

describe("M1 — Meja Keuangan: LPJ uang muka lewat tenggat", () => {
  test("kelompok tampil bagi pemegang cash_advance.view; tidak bagi yang lain", () => {
    const g = PERLU_TINDAKAN.find((x) => x.queues?.includes("lpj_uang_muka_lewat_tenggat"));
    expect(g).toMatchObject({ key: "lpj_uang_muka", label: "LPJ uang muka lewat tenggat" });
    const k = susunKelompok({ cash_advance: ["view"] }, { desk: MEJA }).find((x) => x.id === "lpj_uang_muka");
    expect(k).toMatchObject({ count: 1, total_value: 750000, value_label: "Nominal" });
    expect(k.hint).toContain("Pengaturan");
    expect(susunKelompok({ payment_variance: ["decide"] }, { desk: MEJA }).some((x) => x.id === "lpj_uang_muka")).toBe(false);
  });

  test("tujuan baris = rincian PD di Kas Kecil (ROW_TARGET cash_advance)", () => {
    expect(rowLink(BARIS_LPJ, "lpj_uang_muka_lewat_tenggat", "finance")).toEqual({ view: "petty-cash", nav_id: "cash-bank",
      focus_type: "cash_advance", focus_id: "ca_l", number: "KSC/PD-0007", tab: undefined });
  });

  test("baris → pop-up → 'Buka PD di Kas Kecil' membuka rincian PD", async () => {
    mockGet.mockImplementation((url) => Promise.resolve({ data: url.includes("/finance/desk") ? MEJA : null }));
    const onOpenDocument = jest.fn();
    await mount(<FinanceDesk currentUser={{ permissions: { payment_variance: ["decide"], cash_advance: ["view"] } }}
      selectedEntity="ent_ksc" onOpenDocument={onOpenDocument} />);
    const aksi = q("fin-desk-lpj_uang_muka-action-ca_l");
    expect(txt(aksi)).toBe("Buka");
    await click(aksi);
    expect(q("fin-desk-detail-action")).toBeNull();          // satu tombol saja: ke layar penuh bernama tujuannya
    const penuh = q("fin-desk-detail-open-full");
    expect(txt(penuh)).toBe("Buka PD di Kas Kecil");
    await click(penuh);
    expect(onOpenDocument).toHaveBeenCalledWith(expect.objectContaining({ view: "petty-cash", focus_type: "cash_advance",
      focus_id: "ca_l" }));
  });
});

// ── N1 — pemberitahuan tenggat LPJ ──────────────────────────────────────────────────────────────────────────────────
describe("N1 — pemberitahuan tenggat LPJ", () => {
  test("label jenis; doc server / id dari ref → rincian PD", () => {
    const tujuan = { view: "petty-cash", nav_id: "cash-bank", focus_type: "cash_advance", focus_id: "ca_l" };
    expect(typeLabel("lpj_uang_muka_tenggat")).toBe("Tenggat LPJ uang muka");
    expect(notifDocTarget({ type: "lpj_uang_muka_tenggat", ref: "ca_l:lewat", link: "/?view=petty-cash",
      doc: { ref_type: "cash_advance", ref_id: "ca_l", number: "KSC/PD-0007", label: "Pengajuan dana KSC/PD-0007" } }).link)
      .toMatchObject({ ...tujuan, number: "KSC/PD-0007" });
    expect(notifDocTarget({ type: "lpj_uang_muka_tenggat", ref: "ca_l:h-1", link: "/?view=petty-cash" }).link)
      .toMatchObject(tujuan);
    expect(notifDocTarget({ type: "lpj_uang_muka_tenggat", ref: "ca_l:lewat#usr_fin" }).link).toMatchObject(tujuan);
    expect(docLinkTarget({ ref_type: "cash_advance", ref_id: "ca_9", number: "X" })).toMatchObject({ view: "petty-cash",
      focus_type: "cash_advance", focus_id: "ca_9" });
  });
});
