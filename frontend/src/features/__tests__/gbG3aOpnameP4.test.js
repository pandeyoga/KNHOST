// G3-A putaran 4 — opname per roll: kartu persetujuan memakai angka yang sama dengan tabel per PT, dan kode yang tidak dikenal
// diisi atau ditutup di layar mana pun, tidak pernah hilang diam-diam.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";
import RollCountPanel from "../inventory/RollCountPanel";
import { CatatanOpname } from "../inventory/OpnamePerPt";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockAlasan = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), defaults: { headers: { common: {} } } },
}));
jest.mock("../../services/confirmService", () => ({ ...jest.requireActual("../../services/confirmService"), askReason: (...a) => mockAlasan(...a) }));
jest.mock("../../components/ProductSelect", () => ({ onSelect, triggerTestId, value }) => <button data-testid={triggerTestId} data-nilai={value} onClick={() => onSelect({ id: "p1" })} />);
jest.mock("../../components/KNSelect", () => {
  const M = ({ onValueChange, value, "data-testid": tid }) => <button data-testid={tid} data-nilai={value} onClick={() => onValueChange("ent_ksc")} />;
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../documents/DocumentActionsBar", () => () => null);
jest.mock("../rfid/CetakUlangDialog", () => ({ CetakUlangButton: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let host;
let root;
let jawab;
const tunggu = async () => { for (let i = 0; i < 6; i += 1) await act(async () => { await Promise.resolve(); }); };
const pasang = async (ui) => { await act(async () => { root.render(ui); }); await tunggu(); };
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const teks = (id) => (q(id)?.textContent || "").replace(/\s+/g, " ");
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
beforeEach(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  jawab = {};
  [mockGet, mockPost, mockAlasan].forEach((m) => m.mockReset());
  mockGet.mockImplementation((url) => Promise.resolve({ data: jawab[url] ?? [], headers: {} }));
  mockPost.mockResolvedValue({ data: {} });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });

const PT = (entity_id, x = {}) => ({ entity_id, dihitung: 0, cocok: 0, salah_tempat: 0, selisih: 0, lebih: 0, kurang: 0, hilang: 0, temuan: 0, belum_ketemu: 0, tertahan: 0, journal_ids: [], ...x });
const sesi = (x) => ({ id: "cc1", status: "submitted", warehouse_name: "Jakarta", items: [], discrepancies: [], roll_count: { scans: [] },
  tindak_lanjut: { belum_ketemu: 0, kode: 0, tertahan: 0, label: 0, kalimat: "" }, ...x });
const kartu = async (doc, props = {}) => {
  jawab["/api/cycle-count/sessions/cc1"] = doc;
  await pasang(<ApprovalDecisionModal item={{ kind: "cycle", id: "cc1", title: "Opname Jakarta" }} currentUser={{ permissions: { inventory: ["*"] } }}
    onClose={() => {}} onOpenFull={() => {}} onDecided={() => {}} {...props} />);
};

test("kartu persetujuan: angka dan kalimatnya dari hasil per PT", async () => {
  await kartu(sesi({ per_pt: [PT("ent_ksc", { dihitung: 3, cocok: 1, selisih: 2, kurang: 7, belum_ketemu: 70 }), PT("ent_kanda", { dihitung: 1, selisih: 1, lebih: 4, belum_ketemu: 8 })],
    tindak_lanjut: { belum_ketemu: 78, kode: 1, tertahan: 0, label: 0, kalimat: "78 roll belum ketemu dan 1 kode belum diisi produk dan PT-nya." } }));
  expect(teks("decision-cycle-dihitung")).toMatch(/4 roll/);
  expect(teks("decision-cycle-selisih")).toMatch(/3 roll/);
  expect(teks("decision-catatan")).toContain("78 roll belum ketemu dan 1 kode");
  expect(teks("decision-modal")).not.toContain("Tidak ada selisih");
  expect(teks("decision-per-pt")).toContain("70");
});

test.each([["cocok semua, satu PT", {}, {}, true], ["ada yang belum ketemu", { belum_ketemu: 2 }, { belum_ketemu: 2 }, false], ["ada kode belum diisi", {}, { kode: 1 }, false],
  ["ada yang salah rak", { salah_tempat: 1 }, {}, false]])("kalimat tidak ada selisih: %s", async (_, baris, lanjut, tampil) => {
  await kartu(sesi({ per_pt: [PT("ent_ksc", { dihitung: 5, cocok: 5, ...baris })], tindak_lanjut: { belum_ketemu: 0, kode: 0, tertahan: 0, label: 0, kalimat: "", ...lanjut } }));
  expect(teks("decision-modal").includes("Tidak ada selisih")).toBe(tampil);
  expect(teks("decision-cycle-dihitung")).toMatch(/5 roll/);
  if (baris.belum_ketemu) expect(teks("decision-per-pt")).not.toMatch(/Cocok$/);
});

test("opname per barang tetap memakai barangnya", async () => {
  await kartu(sesi({ roll_count: undefined, tindak_lanjut: undefined, items: [{ id: "a" }, { id: "b" }], per_pt: [PT("ent_ksc", { dihitung: 2, cocok: 1, selisih: 1, kurang: 3 })],
    discrepancies: [{ product_name: "Katun", expected_qty: 10, actual_qty: 7, difference: -3 }] }));
  expect(teks("decision-cycle-dihitung")).toMatch(/2 barang/); expect(teks("decision-cycle-selisih")).toMatch(/1 barang/);
  expect(teks("decision-items")).toContain("Katun");
});

test("barang tanpa harga pokok: alasannya ditanyakan lalu keputusan diteruskan; kabarnya dari server", async () => {
  const putus = jest.fn();
  await kartu(sesi({ per_pt: [PT("ent_ksc", { dihitung: 1, temuan: 1, selisih: 1, lebih: 4 })] }), { onDecided: putus });
  mockPost.mockRejectedValueOnce({ response: { status: 400, data: { detail: { code: "alasan_biaya_nol", message: "Kode L1: produk tanpa biaya acuan" } } } });
  mockPost.mockResolvedValueOnce({ data: { status: "approved_with_exceptions", message: "1 kode belum diisi: dilanjutkan di opname Hitung ulang." } });
  mockAlasan.mockResolvedValue("Contoh dari pemasok");
  await klik("decision-modal-approve");
  expect(mockAlasan.mock.calls[0][0].message).toContain("Kode L1");
  expect(mockPost.mock.calls.map(([, b]) => b.zero_cost_reason)).toEqual([undefined, "Contoh dari pemasok"]);
  expect(putus.mock.calls[0][0]).toContain("dilanjutkan di opname Hitung ulang");
});

test("roll berubah saat disetujui: tidak ditulis disetujui", async () => {
  const putus = jest.fn();
  await kartu(sesi({ per_pt: [PT("ent_ksc", { dihitung: 1 })] }), { onDecided: putus });
  mockPost.mockResolvedValueOnce({ data: { status: "open", recount: ["R1"], message: "1 roll berubah sesudah dihitung." } });
  await klik("decision-modal-approve");
  expect(putus.mock.calls[0][0]).toContain("1 roll berubah"); expect(putus.mock.calls[0][0]).not.toContain("disetujui");
});

const rec = (lines) => ({ enabled: true, node_label: "Rak A", expected_rolls: 0, scanned_rolls: 0, duplicates: 0, counts: {}, labels: {}, missing: [], lines });
const kode = (id, x) => ({ id, code: id, kinds: ["unknown"], measured_qty: 5, ...x });

test.each([["petugas, sesi terbuka", "open", false, true], ["penyetuju, sudah dikirim", "submitted", true, true], ["petugas, sudah dikirim", "submitted", false, false]])(
  "mengisi kode yang tidak dikenal di komputer: %s", async (_, status, bolehPutus, bisa) => {
    jawab["/api/cycle-count/sessions/cc2/roll-reconcile"] = rec([kode("s1")]);
    await pasang(<RollCountPanel session={{ id: "cc2", status, warehouse_id: "w1" }} canApprove={bolehPutus} onChanged={() => {}} />);
    expect(Boolean(q("unknown-roll-form"))).toBe(bisa);
    expect(teks("roll-line-adj-s1")).toContain("belum diisi");
    if (!bisa) return;
    await klik("unknown-roll-product-s1"); await klik("unknown-roll-owner-s1"); await klik("unknown-roll-simpan-s1");
    expect(mockPost.mock.calls).toEqual([["/api/cycle-count/sessions/cc2/roll-scans/s1/temuan", { product_id: "p1", owner_entity_id: "ent_ksc", qty: null }]]);
    mockAlasan.mockResolvedValue("Kode kardus");
    await klik("unknown-roll-bukan-s1");
    expect(mockPost.mock.calls[1]).toEqual(["/api/cycle-count/sessions/cc2/roll-scans/s1/temuan", { bukan_roll: true, alasan: "Kode kardus" }]);
  });

test("isian yang tersimpan terbaca kembali; salah pindai tertulis alasannya", async () => {
  jawab["/api/cycle-count/sessions/cc2/roll-reconcile"] = rec([kode("s1", { temuan: { product_id: "p9", sku: "KTN-9", owner_entity_id: "ent_kanda", qty: 7, unit: "yard" } }),
    kode("s2", { temuan: { bukan_roll: true, alasan: "Kode kardus" } })]);
  await pasang(<RollCountPanel session={{ id: "cc2", status: "open", warehouse_id: "w1" }} canApprove onChanged={() => {}} />);
  expect(q("unknown-roll-product-s1").dataset.nilai).toBe("p9"); expect(q("unknown-roll-owner-s1").dataset.nilai).toBe("ent_kanda");
  expect(teks("roll-line-adj-s1")).toContain("KTN-9"); expect(teks("roll-line-adj-s2")).toContain("Kode kardus");
  await klik("roll-finalize-button");
  expect(mockPost.mock.calls[0][1].new_rolls).toEqual([]);   // sudah tersimpan di server, tidak dikirim ulang
});

test("catatan sesi: yang belum selesai dan opname lanjutannya bisa dibuka", async () => {
  const buka = jest.fn();
  const lanjutan = { id: "cc9", name: "Hitung ulang — Opname Jakarta", status: "open" };
  await pasang(<CatatanOpname session={{ status: "approved_with_exceptions", lanjutan, tindak_lanjut: { kalimat: "1 kode belum diisi." } }} onBuka={buka} />);
  expect(teks("opname-catatan")).toContain("1 kode belum diisi.");
  await klik("opname-catatan-buka"); expect(buka).toHaveBeenCalledWith(lanjutan);
});

// ─── Putaran 5: kode yang ditutup sebagai bukan roll ───
const DITUTUP = [{ kode: "LBL-UKUR", diukur: 47.5, alasan: "Label kardus pemasok yang ikut terpindai", oleh: "Gilang Ramadhan", at: "2026-12-25T02:00:00Z" },
  { kode: "899123", diukur: null, alasan: "Kode kardus", oleh: "Gilang Ramadhan", at: "2026-12-25T02:00:00Z" }];

test("kartu persetujuan: kode yang ditutup tertulis lengkap, yang sempat diukur bertanda kuning, tanpa kalimat hijau", async () => {
  await kartu(sesi({ per_pt: [PT("ent_ksc", { dihitung: 5, cocok: 5 })],
    tindak_lanjut: { belum_ketemu: 0, kode: 0, tertahan: 0, label: 0, bukan_roll: 2, ditutup: DITUTUP, kalimat: "2 kode ditutup sebagai bukan roll dan tidak masuk stok." } }));
  expect(teks("decision-modal")).not.toContain("Tidak ada selisih");
  expect(teks("decision-cycle-bukan-roll")).toContain("2 kode");
  expect(teks("decision-per-pt-ditutup")).toContain("Ditutup sebagai bukan roll (2)");
  ["LBL-UKUR", "47,5", "Label kardus pemasok yang ikut terpindai", "Gilang Ramadhan"].forEach((x) => expect(teks("decision-per-pt-ditutup-LBL-UKUR")).toContain(x));
  expect(q("decision-per-pt-ditutup-LBL-UKUR").className).toContain("kn-warning"); expect(q("decision-per-pt-ditutup-899123").className).not.toContain("kn-warning");
  expect(q("decision-modal-approve").disabled).toBe(false);
});

test("rekap di komputer: kode yang ditutup tampil walau hanya satu PT, dan masih bisa dijadikan roll", async () => {
  jawab["/api/cycle-count/sessions/cc2/roll-reconcile"] = { ...rec([kode("LBL-UKUR", { measured_qty: 47.5, temuan: { bukan_roll: true, alasan: DITUTUP[0].alasan, by: "Gilang Ramadhan", diukur: 47.5 } })]),
    per_pt: [PT("ent_ksc", { dihitung: 5, cocok: 5 })], tindak_lanjut: { bukan_roll: 1, ditutup: DITUTUP.slice(0, 1), kalimat: "" } };
  await pasang(<RollCountPanel session={{ id: "cc2", status: "submitted", warehouse_id: "w1" }} canApprove onChanged={() => {}} />);
  expect(teks("roll-count-per-pt-ditutup")).toContain("Gilang Ramadhan");
  expect(teks("roll-line-adj-LBL-UKUR")).toMatch(/bukan roll.*Gilang Ramadhan/);
  expect(q("unknown-roll-bukan-LBL-UKUR")).toBeNull();
  await klik("unknown-roll-product-LBL-UKUR"); await klik("unknown-roll-owner-LBL-UKUR"); await klik("unknown-roll-simpan-LBL-UKUR");
  expect(mockPost.mock.calls[0][1]).toEqual({ product_id: "p1", owner_entity_id: "ent_ksc", qty: null });
});

test.each([["sempat diukur", { measured_qty: 47.5 }, 20, /47,5/], ["tidak diukur", { measured_qty: null }, undefined, /tidak mengubah stok/]])(
  "menutup kode: %s", async (_, x, minimal, kata) => {
    jawab["/api/cycle-count/sessions/cc2/roll-reconcile"] = rec([kode("s1", x)]);
    await pasang(<RollCountPanel session={{ id: "cc2", status: "open", warehouse_id: "w1" }} canApprove onChanged={() => {}} />);
    mockAlasan.mockResolvedValue(DITUTUP[0].alasan);
    await klik("unknown-roll-bukan-s1");
    expect(mockAlasan.mock.calls[0][0].reasonMinLength).toBe(minimal); expect(mockAlasan.mock.calls[0][0].message).toMatch(kata);
  });
