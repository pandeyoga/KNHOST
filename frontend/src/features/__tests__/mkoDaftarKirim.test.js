// GRG-T6 — daftar kirim roll utuh di layar Order Makloon (spec 2026-12-16-greige-keluar-per-yard §10): saran roll utuh
// terdekat jumlah SPK, toleransi kirim, hasil cek muat C5, setujui selisih, kirim dari daftar, kolom alasan pop-up Issue.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import { ringkasan, labelStatusDaftar, LABEL_STATUS_TOLERANSI } from "../purchasing/makloon/daftarKirim";
import MkoDaftarKirimSlot from "../purchasing/makloon/MkoDaftarKirimSlot";
import MkoDaftarKirimPanel from "../purchasing/makloon/MkoDaftarKirimPanel";
import { IssueModal } from "../purchasing/makloon/MkoStepModals";

jest.mock("../../services/apiClient", () => {
  const fn = { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn() };
  return { __esModule: true, default: fn, API: "/api" };
});
jest.mock("../../services/live/liveClient", () => ({
  __esModule: true,
  liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../components/KNSelect", () => {
  const Sel = ({ value, onValueChange, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value} onChange={(e) => onValueChange?.(e.target.value)}>
      <option value="" />
      {options.map((o) => <option key={`${o.value}`} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: Sel, KNSelect: Sel };
});
const axios = require("../../services/apiClient").default;

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};   // jsdom (ErrorNotice menggulir)
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
let host; let root;
async function mount(el) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await flush(); await flush();
}
afterEach(async () => {
  if (root) await act(async () => { root.unmount(); });
  host?.remove(); root = null;
  axios.get.mockReset(); axios.post.mockReset();
});
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { await act(async () => { q(id).click(); }); await flush(); await flush(); };
const ketik = async (el, value) => {
  const proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
  await act(async () => { el.dispatchEvent(new Event("input", { bubbles: true })); });
};

const STEP = { seq: 1, status: "pending", material_flow: "moves", makloon_id: "mk1", makloon_name: "Mitra Celup",
  input_qty: 600, input_unit: "yard", input_name: "Greige A", source_stock: [{ warehouse_id: "w1", available_qty: 730 }] };
const WH = [{ id: "w1", name: "Gudang Greige", code: "GG" }];
const R = (id, no, length, bin) => ({ id, roll_no: no, length, unit: "yard", epc: `E${id}`, lot: `LOT-${no}`, bin_code: bin });
// Saran server sengaja TIDAK berurut rak: layar mengurutkan tabel menurut rak lalu nomor roll (rute ambil).
const SARAN = {
  mko_id: "mko1", seq: 1, warehouse_id: "w1", unit: "yard", target_qty: 600, toleransi_pct: 3, bawah: 582, atas: 618,
  status: "pas", rolls: [R("r170", "RG-0003", 170, "B-01"), R("r250", "RG-0001", 250, "A-01"), R("r180", "RG-0002", 180, "A-02")],
  total_qty: 600, roll_count: 3, selisih_qty: 0, selisih_pct: 0,
  tidak_disarankan: [
    { roll_id: "r9", roll_no: "RG-0009", length: 200, kode: "TANPA_TAG", alasan: "tanpa tag RFID aktif — cetak atau tulis tag dulu" },
    { roll_id: "r8", roll_no: "RG-0008", length: 150, kode: "PANJANG_BELUM_TERVERIFIKASI", alasan: "panjang belum terverifikasi — ukur dulu" },
  ],
  tidak_disarankan_total: 2, kandidat_total: 4, kandidat_dipakai: 4, kandidat_dibatasi: false, grid: 0.01,
};
const ROLL_PLAN = [
  { roll_id: "r250", roll_no: "RG-0001", epc: "Er250", length: 250, lot: "L1", bin_code: "A-01", asal: "saran" },
  { roll_id: "r180", roll_no: "RG-0002", epc: "Er180", length: 180, lot: "L1", bin_code: "A-02", asal: "saran" },
  { roll_id: "r170", roll_no: "RG-0003", epc: "Er170", length: 170, lot: "L2", bin_code: "B-01", asal: "saran" },
  { roll_id: "r130", roll_no: "RG-0004", epc: "Er130", length: 130, lot: "L2", bin_code: "B-01", asal: "tambahan" },
];
const PLAN = (o = {}) => ({
  id: "mip_1", nomor: "MKO-1/L1", mko_id: "mko1", step_seq: 1, warehouse_id: "w1", product_name: "Greige A",
  unit: "yard", makloon_name: "Mitra Celup", rolls: ROLL_PLAN, status: "draft", rev: 2, session_id: null, check: null,
  approval: null, target_qty: 600, toleransi_pct: 3, bawah: 582, atas: 618, total_qty: 730, roll_count: 4,
  selisih_qty: 130, selisih_pct: 21.67, dalam_toleransi: false, perlu_persetujuan: true,
  kirim: { roll_count: 4, qty: 730 }, cek: { open: false, matched: 0, expected: 0 }, ...o,
});
const CEK = (o = {}) => ({
  session_id: "rvs1", result: "clean", shipped_roll_ids: ["r250", "r180", "r170"], shipped_qty: 600, shipped_count: 3,
  tidak_dimuat: [{ roll_id: "r130", roll_no: "RG-0004", length: 130, alasan: "tidak_terbaca" }], kembalikan: [],
  excluded_count: 0, nearby_count: 0, manifest: [], dalam_toleransi: true, selisih_qty: 0, selisih_pct: 0,
  checked_at: "2026-12-16T03:00:00Z", checked_by: "Budi", device: "C5-GRG", ...o,
});
// `checked`: angka tampilan dinilai atas qty yang AKAN dikirim (hasil cek 600, di dalam 582–618).
const PLAN_CEK = (cek) => PLAN({ status: "checked", session_id: "rvs1", check: cek, selisih_qty: 0, selisih_pct: 0,
  dalam_toleransi: true, perlu_persetujuan: false, kirim: { roll_count: 3, qty: 600 } });

function apiGet({ plan = null, saran = SARAN } = {}) {
  axios.get.mockImplementation((url) => {
    if (String(url).includes("roll-suggestion")) return Promise.resolve({ data: saran });
    if (String(url).endsWith("/issue-plan")) return Promise.resolve({ data: { plan } });
    if (String(url).includes("issue-rolls")) return Promise.resolve({ data: { rolls: [], blocked: [], unit: "yard" } });
    return Promise.resolve({ data: {} });
  });
}
const PERM_KIRIM = { makloon_order: ["view", "issue"] };
const PERM_SETUJU = { makloon_order: ["view", "issue", "approve_issue_deviation"] };
const slot = (perms = PERM_KIRIM, onChanged = jest.fn()) => mount(
  <MkoDaftarKirimSlot mkoId="mko1" step={STEP} warehouses={WH} defaultWh="w1" perms={perms} onChanged={onChanged} />);

describe("daftarKirim.js — hitungan murni", () => {
  test("U1_ringkasan_murni: 250+180+170 = 600 di dalam 582–618; +130 = 730 di luar", () => {
    const rolls = [{ id: "a", length: 250 }, { id: "b", length: 180 }, { id: "c", length: 170 }, { id: "d", length: 130 }];
    const batas = { target: 600, bawah: 582, atas: 618 };
    // 250 + 180 + 170 = 600 → selisih 0 → 582 ≤ 600 ≤ 618 → pas
    expect(ringkasan(rolls, ["a", "b", "c"], batas)).toEqual({ n: 3, total: 600, selisih: 0, selisihPct: 0, status: "pas" });
    // 600 + 130 = 730 → selisih +130 = 130/600 = 21,67 % → di luar
    expect(ringkasan(rolls, ["a", "b", "c", "d"], batas)).toEqual(
      { n: 4, total: 730, selisih: 130, selisihPct: 21.67, status: "di_luar" });
    expect(ringkasan(rolls, [], batas).status).toBe("kosong");
    expect(LABEL_STATUS_TOLERANSI.pas).toBe("Di dalam toleransi");
    expect(LABEL_STATUS_TOLERANSI.di_luar).toBe("Di luar toleransi — perlu persetujuan");
  });

  test("labelStatusDaftar: teks status daftar kirim (progres sesi saat dicek)", () => {
    expect(labelStatusDaftar({ status: "draft" })).toBe("Siap dicek di handheld");
    expect(labelStatusDaftar({ status: "loading", cek: { open: true, matched: 2, expected: 4 } }))
      .toBe("Sedang dicek di handheld (2/4)");
    expect(labelStatusDaftar({ status: "checked" })).toBe("Sudah dicek");
    expect(labelStatusDaftar({ status: "issued" })).toBe("Terkirim");
    expect(labelStatusDaftar({ status: "cancelled" })).toBe("Dibatalkan");
  });
});

describe("Pop-up Daftar kirim roll utuh", () => {
  test("U2_modal_memuat_saran: tabel urut rak, ringkasan target & batas, cip, kotak tidak disarankan", async () => {
    apiGet();
    await slot();
    await klik("mko-dk-open-1");
    expect(axios.get).toHaveBeenCalledWith("/api/makloon-orders/mko1/steps/1/roll-suggestion",
      { params: { warehouse_id: "w1" } });
    const baris = [...q("mko-dk-rolls").querySelectorAll("[data-testid^='mko-dk-row-']")]
      .map((el) => el.getAttribute("data-testid"));
    expect(baris).toEqual(["mko-dk-row-r250", "mko-dk-row-r180", "mko-dk-row-r170"]);   // A-01, A-02, B-01
    expect(q("mko-dk-ringkasan").textContent).toContain("Target SPK 600 yard · batas 582–618 (3%)");
    expect(q("mko-dk-ringkasan").textContent).toContain("terpilih 3 roll = 600 yard");
    expect(q("mko-dk-status").textContent).toBe("Di dalam toleransi");
    const kotak = q("mko-dk-tidak-disarankan").textContent;
    expect(kotak).toContain("Tidak disarankan (2)");
    expect(kotak).toContain("tanpa tag RFID aktif — cetak atau tulis tag dulu");
    expect(kotak).toContain("RG-0009");
  });

  test("U3_centang_ubah_status: hapus centang 170 → 430 yard, di luar toleransi", async () => {
    apiGet();
    await slot();
    await klik("mko-dk-open-1");
    await klik("mko-dk-roll-r170");
    // 250 + 180 = 430 → selisih −170 (−28,33 %) → di luar 582–618
    expect(q("mko-dk-ringkasan").textContent).toContain("terpilih 2 roll = 430 yard");
    expect(q("mko-dk-status").textContent).toBe("Di luar toleransi — perlu persetujuan");
  });

  test("U4_simpan: Simpan daftar → POST …/issue-plan dengan roll terpilih (urut rak)", async () => {
    apiGet();
    axios.post.mockResolvedValue({ data: { plan: PLAN({ rolls: ROLL_PLAN.slice(0, 3), status: "draft", rev: 1 }) } });
    await slot();
    await klik("mko-dk-open-1");
    expect(q("mko-dk-simpan").textContent).toContain("Simpan daftar (cek muat di handheld)");
    await klik("mko-dk-simpan");
    expect(axios.post).toHaveBeenCalledWith("/api/makloon-orders/mko1/steps/1/issue-plan",
      { warehouse_id: "w1", roll_ids: ["r250", "r180", "r170"] });
    expect(q("mko-dk-modal")).toBeNull();                       // tertutup sesudah tersimpan
    expect(q("mko-dk-status-daftar").textContent).toBe("Siap dicek di handheld");
  });

  test("U9_kirim_tanpa_cek_muat: konfirmasi menyebut roll, qty, bahan, mitra → simpan lalu kirim ber-rev & kunci", async () => {
    apiGet();
    const onChanged = jest.fn();
    const tersimpan = PLAN({ rolls: ROLL_PLAN.slice(0, 3), rev: 1, total_qty: 600, roll_count: 3, dalam_toleransi: true,
      perlu_persetujuan: false });
    axios.post.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/issue")
      ? { plan: { ...tersimpan, status: "issued" }, order: {} } : { plan: tersimpan } }));
    await slot(PERM_KIRIM, onChanged);
    await klik("mko-dk-open-1");
    await klik("mko-dk-kirim");
    const pesan = q("mko-dk-konfirmasi-message").textContent;
    for (const t of ["3 roll", "600 yard", "Greige A", "Mitra Celup"]) expect(pesan).toContain(t);
    expect(q("mko-dk-konfirmasi-reason")).toBeNull();            // di dalam toleransi: tanpa alasan selisih
    await klik("mko-dk-konfirmasi-confirm");
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual(["/api/makloon-orders/mko1/steps/1/issue-plan",
      { warehouse_id: "w1", roll_ids: ["r250", "r180", "r170"] }]);
    const [url, body, cfg] = axios.post.mock.calls[1];
    expect(url).toBe("/api/makloon-orders/mko1/steps/1/issue-plan/issue");
    expect(body).toEqual({ alasan_selisih: "", rev: 1 });
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^mkoplan-/);
    expect(q("mko-dk-modal")).toBeNull();
    expect(onChanged).toHaveBeenCalled();
  });

  test("di luar toleransi: kirim langsung hanya untuk pemegang izin, dengan alasan selisih", async () => {
    apiGet();
    await slot(PERM_KIRIM);
    await klik("mko-dk-open-1");
    await klik("mko-dk-roll-r170");                              // 430 yard → di luar 582–618
    expect(q("mko-dk-kirim").disabled).toBe(true);
    await act(async () => { root.unmount(); }); host.remove(); root = null;

    apiGet();
    await slot(PERM_SETUJU);
    await klik("mko-dk-open-1");
    await klik("mko-dk-roll-r170");
    expect(q("mko-dk-kirim").disabled).toBe(false);
    await klik("mko-dk-kirim");
    expect(q("mko-dk-konfirmasi-reason")).not.toBeNull();
    expect(q("mko-dk-konfirmasi-confirm").disabled).toBe(true);   // alasan min. 5 huruf
  });

  test("ubah daftar: pop-up memuat roll daftar tersimpan dan menyimpan dengan rev yang ditampilkan", async () => {
    apiGet({ plan: PLAN() });
    axios.post.mockResolvedValue({ data: { plan: PLAN({ rev: 3 }) } });
    await slot();
    await klik("mko-dk-ubah");
    expect(q("mko-dk-roll-r130").checked).toBe(true);            // roll tambahan daftar tetap tercentang
    expect(q("mko-dk-ringkasan").textContent).toContain("terpilih 4 roll = 730 yard");
    await klik("mko-dk-roll-r130");
    await klik("mko-dk-simpan");
    expect(axios.post).toHaveBeenCalledWith("/api/makloon-orders/mko1/steps/1/issue-plan",
      { warehouse_id: "w1", roll_ids: ["r250", "r180", "r170"], rev: 2 });
  });

  // GRG-BSK-FIX (review akhir, I1) — kolom Grade: roll BS terlihat; alasan GRADE_BS di kotak "Tidak disarankan".
  test("grade_bs: kolom Grade (lencana BS untuk roll tambahan BS) dan alasan GRADE_BS di Tidak disarankan", async () => {
    const saran = {
      ...SARAN,
      rolls: SARAN.rolls.map((r) => ({ ...r, grade: "A" })),
      tidak_disarankan: [...SARAN.tidak_disarankan, { roll_id: "r130", roll_no: "RG-0004", length: 130, kode: "GRADE_BS",
        alasan: "Grade BS (barang sortir) — dijual lewat Pesanan BS" }],
      tidak_disarankan_total: 3,
    };
    const rolls = ROLL_PLAN.map((r) => ({ ...r, grade: r.roll_id === "r130" ? "BS" : "A" }));
    apiGet({ plan: PLAN({ rolls }), saran });
    await slot();
    await klik("mko-dk-ubah");
    const kepala = [...q("mko-dk-rolls").querySelectorAll("th")].map((th) => th.textContent);
    expect(kepala).toEqual(["Pilih", "No. roll", "Grade", "Panjang", "Lot", "Rak"]);
    expect(q("mko-dk-grade-r250").textContent).toBe("A");
    expect(q("mko-dk-grade-r130").textContent).toBe("BS");
    expect(q("mko-dk-grade-r130").querySelector("[data-tone='warning']")).not.toBeNull();
    expect(q("mko-dk-roll-r130").checked).toBe(true);   // roll BS tambahan daftar tetap tercentang (tidak diblokir)
    const kotak = q("mko-dk-tidak-disarankan").textContent;
    expect(kotak).toContain("Tidak disarankan (3)");
    expect(kotak).toContain("RG-0004 · 130 yard — Grade BS (barang sortir) — dijual lewat Pesanan BS");
  });
});

describe("Panel daftar kirim", () => {
  test("U5_panel_hasil_cek: TIDAK BERSIH memblokir kirim; BERSIH → kirim ber-Idempotency-Key", async () => {
    apiGet({ plan: PLAN_CEK(CEK({ result: "with_issues", kembalikan: [{ epc: "E9", roll_no: "RG-0240", sumber: "asing" }] })) });
    await slot();
    const cek = q("mko-dk-cek").textContent;
    expect(cek).toContain("TIDAK BERSIH");
    expect(q("mko-dk-kembalikan").textContent).toContain("RG-0240");
    expect(q("mko-dk-tidak-dimuat").textContent).toContain("Tidak dimuat (1)");
    expect(q("mko-dk-tidak-dimuat").textContent).toContain("RG-0004");
    expect(q("mko-dk-kirim-plan").textContent).toContain("Kirim bahan sesuai cek muat");
    expect(q("mko-dk-kirim-plan").disabled).toBe(true);
    await act(async () => { root.unmount(); }); host.remove(); root = null;

    const onChanged = jest.fn();
    apiGet({ plan: PLAN_CEK(CEK()) });
    axios.post.mockResolvedValue({ data: { plan: PLAN_CEK(CEK()), order: {} } });
    await slot(PERM_KIRIM, onChanged);
    expect(q("mko-dk-cek").textContent).toContain("BERSIH");
    expect(q("mko-dk-kirim-plan").disabled).toBe(false);
    await klik("mko-dk-kirim-plan");
    expect(q("mko-dk-konfirmasi-message").textContent).toContain("3 roll");   // konfirmasi menyebut roll, qty, mitra
    expect(q("mko-dk-konfirmasi-message").textContent).toContain("Mitra Celup");
    await klik("mko-dk-konfirmasi-confirm");
    const [url, body, cfg] = axios.post.mock.calls[0];
    expect(url).toBe("/api/makloon-orders/mko1/steps/1/issue-plan/issue");
    expect(body).toEqual({ alasan_selisih: "", rev: 2 });
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^mkoplan-/);
    expect(onChanged).toHaveBeenCalled();
  });

  test("U6_setujui_hanya_berizin: tombol Setujui selisih butuh izin DAN perlu_persetujuan; kirim membawa rev", async () => {
    apiGet({ plan: PLAN() });
    await slot(PERM_KIRIM);
    expect(q("mko-dk-setujui")).toBeNull();
    expect(q("mko-dk-kirim-plan").disabled).toBe(true);          // di luar toleransi tanpa izin setujui
    await act(async () => { root.unmount(); }); host.remove(); root = null;

    apiGet({ plan: PLAN({ perlu_persetujuan: false, dalam_toleransi: true }) });
    await slot(PERM_SETUJU);
    expect(q("mko-dk-setujui")).toBeNull();
    await act(async () => { root.unmount(); }); host.remove(); root = null;

    apiGet({ plan: PLAN() });
    axios.post.mockResolvedValue({ data: { plan: PLAN({ perlu_persetujuan: false, approval: {
      by: "Manajer", alasan: "Mitra minta lebih", qty: 730 } }) } });
    await slot(PERM_SETUJU);
    await klik("mko-dk-setujui");
    await ketik(q("mko-dk-konfirmasi-reason"), "Mitra minta lebih");
    await klik("mko-dk-konfirmasi-confirm");
    expect(axios.post).toHaveBeenCalledWith("/api/makloon-orders/mko1/steps/1/issue-plan/approve",
      { alasan: "Mitra minta lebih", rev: 2 });
    expect(q("mko-dk-persetujuan").textContent).toContain("Manajer");
    expect(q("mko-dk-setujui")).toBeNull();
  });

  test("U8_konflik_muat_ulang: 409 DAFTAR_KIRIM_BERUBAH → pesan tampil, daftar & SPK dimuat ulang", async () => {
    const onChanged = jest.fn();
    apiGet({ plan: PLAN_CEK(CEK()) });
    axios.post.mockRejectedValue({ response: { status: 409, data: { detail: {
      code: "DAFTAR_KIRIM_BERUBAH", message: "Daftar kirim langkah ini baru saja diubah orang lain — muat ulang." } } } });
    await slot(PERM_KIRIM, onChanged);
    const muatAwal = axios.get.mock.calls.filter(([u]) => String(u).endsWith("/issue-plan")).length;
    await klik("mko-dk-kirim-plan");
    await klik("mko-dk-konfirmasi-confirm");
    expect(q("mko-dk-galat").textContent).toContain("baru saja diubah orang lain");
    expect(axios.get.mock.calls.filter(([u]) => String(u).endsWith("/issue-plan")).length).toBeGreaterThan(muatAwal);
    expect(onChanged).toHaveBeenCalled();
  });

  // Review T6 (Important 1): sinyal seketika mengganti `plan` saat dialog terbuka. Yang dikirim & ditampilkan harus tetap
  // `rev` dan angka yang DILIHAT saat dialog dibuka → server menjawab 409 (bukan menyetujui/mengirim angka baru).
  test("U10_rev_dialog_dibekukan: setujui & kirim membawa rev saat dialog dibuka walau daftar berganti", async () => {
    const BERUBAH = { response: { status: 409, data: { detail: { code: "DAFTAR_KIRIM_BERUBAH",
      message: "Daftar kirim langkah ini baru saja diubah orang lain — muat ulang." } } } };
    const onReload = jest.fn(); const onGalat = jest.fn();
    const panel = (plan) => (<MkoDaftarKirimPanel mkoId="mko1" seq={1} plan={plan} perms={PERM_SETUJU}
      onEdit={() => {}} onReload={onReload} onChanged={() => {}} onGalat={onGalat} />);

    // (a) Setujui: dibuka pada rev 2 = 4 roll · 730 yard; admin lain menyimpan 6 roll · 1.000 yard (rev 3).
    axios.post.mockRejectedValue(BERUBAH);
    await mount(panel(PLAN()));
    await klik("mko-dk-setujui");
    await ketik(q("mko-dk-konfirmasi-reason"), "Mitra minta lebih");
    await act(async () => { root.render(panel(PLAN({ rev: 3, roll_count: 6, total_qty: 1000, selisih_qty: 400,
      selisih_pct: 66.67, kirim: { roll_count: 6, qty: 1000 } }))); });
    await flush();
    expect(q("mko-dk-jumlah").textContent).toContain("1.000 yard");          // panel sudah memuat daftar rev 3
    const pesan = q("mko-dk-konfirmasi-message").textContent;
    expect(pesan).toContain("4 roll · 730 yard");                            // dialog tetap angka rev 2
    expect(pesan).not.toContain("1.000");
    expect(q("mko-dk-konfirmasi-reason").value).toBe("Mitra minta lebih");
    await klik("mko-dk-konfirmasi-confirm");
    expect(axios.post).toHaveBeenCalledWith("/api/makloon-orders/mko1/steps/1/issue-plan/approve",
      { alasan: "Mitra minta lebih", rev: 2 });
    expect(onGalat).toHaveBeenLastCalledWith(expect.stringContaining("baru saja diubah orang lain"));
    expect(onReload).toHaveBeenCalled();
    await act(async () => { root.unmount(); }); host.remove(); root = null;
    axios.post.mockReset();

    // (b) Kirim sesuai cek muat: dibuka pada rev 2 = 3 roll · 600 yard; daftar diganti (rev 3) sebelum dikonfirmasi.
    axios.post.mockRejectedValue(BERUBAH);
    await mount(panel(PLAN_CEK(CEK())));
    await klik("mko-dk-kirim-plan");
    await act(async () => { root.render(panel({ ...PLAN_CEK(CEK({ shipped_qty: 730, shipped_count: 4 })), rev: 3,
      kirim: { roll_count: 4, qty: 730 } })); });
    await flush();
    expect(q("mko-dk-konfirmasi-message").textContent).toContain("3 roll · 600 yard");
    await klik("mko-dk-konfirmasi-confirm");
    const [url, body, cfg] = axios.post.mock.calls[0];
    expect(url).toBe("/api/makloon-orders/mko1/steps/1/issue-plan/issue");
    expect(body).toEqual({ alasan_selisih: "", rev: 2 });
    expect(cfg.headers["Idempotency-Key"]).toMatch(/^mkoplan-/);
  });

  test("langkah jasa murni atau bukan menunggu kirim: slot tidak tampil", async () => {
    apiGet();
    await mount(<MkoDaftarKirimSlot mkoId="mko1" step={{ ...STEP, material_flow: "service_only" }} warehouses={WH}
      defaultWh="w1" perms={PERM_KIRIM} onChanged={() => {}} />);
    expect(q("mko-dk-slot-1")).toBeNull();
    expect(axios.get).not.toHaveBeenCalled();
  });
});

describe("Pop-up Issue lama — alasan selisih", () => {
  test("U7_issue_modal_alasan: kolom alasan hanya untuk pemegang izin; diteruskan sebagai argumen ke-5", async () => {
    const onConfirm = jest.fn(() => Promise.resolve());
    await mount(<IssueModal step={STEP} warehouses={WH} defaultWh="w1" busy={false} mkoId="mko1" canApproveDeviation
      onClose={() => {}} onConfirm={onConfirm} />);
    const kolom = q("mko-issue-deviation-reason");
    expect(kolom).not.toBeNull();
    await ketik(kolom, "Mitra minta lebih");
    await act(async () => { q("mko-issue-confirm").click(); });
    await flush();
    expect(onConfirm).toHaveBeenCalledWith("w1", "", "", undefined, "Mitra minta lebih");
    await act(async () => { root.unmount(); }); host.remove(); root = null;

    await mount(<IssueModal step={STEP} warehouses={WH} defaultWh="w1" busy={false} mkoId="mko1"
      onClose={() => {}} onConfirm={jest.fn()} />);
    expect(q("mko-issue-deviation-reason")).toBeNull();
  });
});
