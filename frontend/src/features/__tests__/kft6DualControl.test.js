// KF-T6 — tab Pengaturan › Persetujuan › Kontrol dua orang (`DualControlView`).
// Uji komponen (U18 bagian layar; uji jalan peramban terpisah): memuat aturan per lapisan, tombol Tim kecil (dialog
// baku + alasan wajib → satu PUT berisi 35 butir "1" pada lapisan terpilih), Simpan mati sampai ada perubahan,
// hanya-baca bila `can_edit` salah, galat + coba lagi.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../../components/ConfirmHost";

const mockGet = jest.fn();
const mockPut = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: {
    get: (...a) => mockGet(...a), put: (...a) => mockPut(...a),
    post: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    defaults: { headers: { common: {} } },
  },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
// Pemilih bawaan (cmdk/radix) diganti <select> polos.
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});

// eslint-disable-next-line import/first
import DualControlView, { itemsPerubahan, sumberLabel } from "../settings/kontrol/DualControlView";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const ENTS = [
  { id: "ent_ksc", legal_name: "PT Kain Suka Cita", short_name: "Sukacita" },
  { id: "ent_kanda", legal_name: "CV Kanda Suka", short_name: "Kanda" },
];
const BAGIAN = ["Pembelian & hutang", "Penjualan & piutang", "Gudang & produksi", "SDM", "Buku besar"];
const row = (aksi, label, bagian, min, nominal, sumber = "default") => ({
  aksi, label, bagian, kelompok: "B", punya_nominal: nominal, min_orang: min, batas_nominal: nominal ? 0 : null,
  sumber, kunci_min_orang: `kontrol.${aksi}.min_orang`, kunci_batas: nominal ? `kontrol.${aksi}.batas_nominal` : null,
});
const DATA = (over = {}) => ({
  rows: [row("setujui_po", "Persetujuan PO", BAGIAN[0], "2", true),
    row("transfer_gudang", "Transfer gudang / antar-PT", BAGIAN[2], "1", false, "global"),
    row("jurnal_manual", "Jurnal manual", BAGIAN[4], "1", true, "entity")],
  bagian: BAGIAN, entity_id: "ent_ksc", admin_boleh_sendiri: true,
  admin_tetap_dua_orang: ["susut_makloon"], can_edit: true, ...over,
});

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 6) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(props = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<><DualControlView selectedEntity="ent_ksc" entities={ENTS} {...props} /><ConfirmHost /></>);
  });
  await flush();
  return host;
}
async function click(el) {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await flush();
}
async function type(el, value) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
  await act(async () => {
    setter.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function choose(el, value) {
  await act(async () => {
    el.value = value;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}

afterEach(async () => {
  const openCancel = document.body.querySelector(".modal-overlay [data-testid$='-cancel']");
  if (openCancel) await click(openCancel);
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  mockGet.mockReset(); mockPut.mockReset();
  document.body.innerHTML = "";
});

test("memuat aturan PT aktif: kelompok, label sumber, kalimat (bukan garis) untuk aksi tanpa nominal", async () => {
  mockGet.mockResolvedValue({ data: DATA() });
  await mount();
  expect(mockGet).toHaveBeenCalledWith("/api/kontrol/aturan", { params: { entity_id: "ent_ksc" } });
  expect(q("dual-section-Pembelian & hutang")).not.toBeNull();
  expect(q("dual-section-SDM")).toBeNull();                               // kelompok tanpa baris tidak ditampilkan
  expect(q("dual-min-setujui_po").value).toBe("2");
  expect(q("dual-source-setujui_po").textContent).toBe("Bawaan");
  expect(q("dual-source-transfer_gudang").textContent).toBe("Mengikuti semua PT");
  expect(q("dual-source-jurnal_manual").textContent).toBe("Aturan PT ini");
  // G7-L6 — garis "—" diganti kalimat yang menyebut siapa yang memutuskan.
  expect(q("dual-limit-transfer_gudang").textContent).toBe("Pengaju boleh memutuskan sendiri");
  expect(q("dual-save").disabled).toBe(true);
  expect(document.body.textContent).not.toContain("ent_ksc");
});

test("Tim kecil: dialog menyebut PT, alasan wajib, Batal = 0 PUT; lanjut = 1 PUT berisi semua min_orang '1'", async () => {
  mockGet.mockResolvedValue({ data: DATA() });
  mockPut.mockResolvedValue({ data: { count: 3 } });
  await mount();
  await click(q("dual-small-team"));
  expect(q("dual-small-team-confirm-message").textContent).toBe(
    "Semua aksi untuk Sukacita akan cukup diputuskan satu orang. Batas nominal tidak diubah. Lanjutkan?");
  await click(q("dual-small-team-confirm-cancel"));
  expect(mockPut).not.toHaveBeenCalled();

  await click(q("dual-small-team"));
  expect(q("dual-small-team-confirm-confirm").disabled).toBe(true);        // alasan wajib
  await type(q("dual-small-team-confirm-reason"), "Tim keuangan hanya satu orang");
  await click(q("dual-small-team-confirm-confirm"));
  expect(mockPut).toHaveBeenCalledTimes(1);
  const [url, body] = mockPut.mock.calls[0];
  expect(url).toBe("/api/config/values");
  expect(body.items).toEqual(["setujui_po", "transfer_gudang", "jurnal_manual"].map((a, i) => ({
    key: `kontrol.${a}.min_orang`, value: "1", reason: "Tim keuangan hanya satu orang",
    scope_type: "entity", scope_id: "ent_ksc", dilihat: i ? "1" : "2" })));   // P1-C — nilai yang tampil ikut dikirim
  expect(q("dual-ok").textContent).toContain("Aturan kontrol dua orang tersimpan.");
});

test("Simpan mati sampai ada perubahan; satu alasan untuk semua butir; lapisan Semua PT = global", async () => {
  mockGet.mockResolvedValue({ data: DATA({ entity_id: "" }) });
  mockPut.mockResolvedValue({ data: {} });
  await mount({ selectedEntity: "all" });
  expect(mockGet).toHaveBeenCalledWith("/api/kontrol/aturan", { params: {} });
  expect(q("dual-source-transfer_gudang").textContent).toBe("Aturan semua PT");
  await choose(q("dual-min-transfer_gudang"), "2");
  await click(q("dual-admin-self"));
  expect(q("dual-save").disabled).toBe(false);
  await click(q("dual-save"));
  await type(q("dual-save-confirm-reason"), "Gudang wajib dua orang");
  await click(q("dual-save-confirm-confirm"));
  expect(mockPut).toHaveBeenCalledTimes(1);
  expect(mockPut.mock.calls[0][1].items).toEqual([
    { key: "kontrol.transfer_gudang.min_orang", value: "2", reason: "Gudang wajib dua orang", scope_type: "global", scope_id: "", dilihat: "1" },
    { key: "kontrol.admin_boleh_sendiri", value: false, reason: "Gudang wajib dua orang", scope_type: "global", scope_id: "", dilihat: true },
  ]);
});

test("hanya-baca bila can_edit salah: tanpa tombol simpan/tim kecil, pilihan terkunci", async () => {
  mockGet.mockResolvedValue({ data: DATA({ can_edit: false }) });
  await mount();
  expect(q("dual-readonly")).not.toBeNull();
  expect(q("dual-save")).toBeNull();
  expect(q("dual-small-team")).toBeNull();
  expect(q("dual-min-setujui_po").disabled).toBe(true);
  expect(q("dual-admin-self").disabled).toBe(true);
});

test("galat memuat tampil dengan Coba lagi", async () => {
  mockGet.mockRejectedValueOnce({ response: { status: 500, data: { detail: "Server sedang sibuk." } } });
  mockGet.mockResolvedValueOnce({ data: DATA() });
  await mount();
  expect(q("dual-error")).not.toBeNull();
  const retry = q("dual-error").querySelector("button");
  await click(retry);
  expect(q("dual-error")).toBeNull();
  expect(q("dual-min-setujui_po")).not.toBeNull();
});

test("itemsPerubahan & sumberLabel", () => {
  const d = DATA();
  expect(itemsPerubahan(d, { rows: {} }, "ent_ksc", "x")).toEqual([]);
  expect(itemsPerubahan(d, { rows: { setujui_po: { batas_nominal: "5.000.000" } } }, "ent_ksc", "x")).toEqual([
    { key: "kontrol.setujui_po.batas_nominal", value: 5000000, reason: "x", scope_type: "entity", scope_id: "ent_ksc",
      dilihat: d.rows.find((r) => r.aksi === "setujui_po").batas_nominal }]);
  expect(sumberLabel("default", false)).toBe("Bawaan");
});

// G2-C1 (keputusan pemilik M7 b dan O0-1) — bagian "Memutuskan dokumen sendiri": wewenang dari IZIN, bukan nama peran.
test("G2-C1: bagian memutuskan dokumen sendiri — izin berlaku, satu-satunya pemegang izin, aksi selalu dua orang", async () => {
  mockGet.mockResolvedValue({ data: DATA({ satu_pemegang_boleh_sendiri: true, admin_tetap_dua_orang: ["setujui_po"] }) });
  mockPut.mockResolvedValue({ data: {} });
  await mount();
  const bagian = q("dual-admin");
  expect(bagian.querySelector("h4").textContent).toBe("Memutuskan dokumen sendiri");
  expect(bagian.textContent).not.toContain("Pengecualian Admin");
  expect(bagian.textContent).toContain("Izin memutuskan dokumen sendiri berlaku");
  expect(bagian.textContent).toContain("Satu-satunya pemegang izin di PT boleh memutus");
  expect(bagian.textContent).toContain("Aksi yang selalu dua orang");
  expect(bagian.textContent).not.toMatch(/walau Admin|Admin boleh/);
  expect(q("dual-single-holder").checked).toBe(true);
  expect(q("dual-admin-keep-count").textContent).toBe("1 aksi");
  await click(q("dual-single-holder"));
  await click(q("dual-admin-self"));
  expect(q("dual-admin-keep-count").textContent).toContain("tidak berlaku");   // kedua jalan mati
  await click(q("dual-save"));
  await type(q("dual-save-confirm-reason"), "Semua wajib orang kedua");
  await click(q("dual-save-confirm-confirm"));
  expect(mockPut.mock.calls[0][1].items).toEqual([
    { key: "kontrol.admin_boleh_sendiri", value: false, reason: "Semua wajib orang kedua", scope_type: "entity", scope_id: "ent_ksc", dilihat: true },
    { key: "kontrol.satu_pemegang_boleh_sendiri", value: false, reason: "Semua wajib orang kedua", scope_type: "entity", scope_id: "ent_ksc", dilihat: true },
  ]);
});

test("G2-C1: itemsPerubahan mengirim sakelar satu-satunya pemegang izin hanya bila berubah", () => {
  const d = DATA({ satu_pemegang_boleh_sendiri: true });
  expect(itemsPerubahan(d, { rows: {}, satu_pemegang_boleh_sendiri: true }, "all", "x")).toEqual([]);
  expect(itemsPerubahan(d, { rows: {}, satu_pemegang_boleh_sendiri: false }, "all", "x")).toEqual([
    { key: "kontrol.satu_pemegang_boleh_sendiri", value: false, reason: "x", scope_type: "global", scope_id: "", dilihat: true }]);
});

test("G5-C R1 (T2 M3): batas berlapis lokasi menautkan kartu pengaturannya (panel Atur per lokasi)", async () => {
  const kk = { ...row("pengeluaran_kas_kecil", "Pengeluaran kas kecil", BAGIAN[0], "1", true), batas_per_lokasi: true };
  mockGet.mockResolvedValue({ data: DATA({ rows: [kk, row("setujui_po", "Persetujuan PO", BAGIAN[0], "1", true)] }) });
  const terima = [];
  const dengar = (e) => terima.push(e.detail);
  window.addEventListener("kn-open-config", dengar);
  await mount();
  expect(q("dual-limit-loc-setujui_po")).toBeNull();
  await click(q("dual-limit-loc-pengeluaran_kas_kecil"));
  window.removeEventListener("kn-open-config", dengar);
  expect(terima.map((d) => d.key)).toEqual(["kontrol.pengeluaran_kas_kecil.batas_nominal"]);
});

test("P1-C: aturan yang sama sudah diubah orang lain → pesannya tampil, pilihan tetap, simpan lagi membawa nilai terbarunya", async () => {
  const baru = DATA(); baru.rows = baru.rows.map((r) => (r.aksi === "transfer_gudang" ? { ...r, min_orang: "3" } : r));
  mockGet.mockResolvedValueOnce({ data: DATA() }).mockResolvedValue({ data: baru });
  mockPut.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "ISIAN_USANG",
    message: "Transfer gudang sudah diubah Dewi Manager (09.12 WIB) sejak layar ini dibuka.", isian: [] } } } })
    .mockResolvedValue({ data: {} });
  const simpan = async () => {
    await click(q("dual-save"));
    await type(q("dual-save-confirm-reason"), "Gudang wajib dua orang");
    await click(q("dual-save-confirm-confirm"));
  };
  await mount();
  await choose(q("dual-min-transfer_gudang"), "2");
  await simpan();
  expect(mockPut.mock.calls[0][1].items[0]).toMatchObject({ value: "2", dilihat: "1" });
  expect(document.body.textContent).toContain("sudah diubah Dewi Manager");
  expect(q("dual-min-transfer_gudang").value).toBe("2");
  await simpan();
  expect(mockPut.mock.calls[1][1].items[0]).toMatchObject({ value: "2", dilihat: "3" });
});
