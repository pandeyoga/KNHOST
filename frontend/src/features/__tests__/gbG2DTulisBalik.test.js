// G2-D putaran 3 — formulir yang sebagian isinya tidak tampil ("••••"): barisnya tidak dibuang, nilainya tidak dijadikan 0 atau
// "A", dan penandanya tidak dikirim. Juga: layar impor menyebut kolom kosong = tidak diubah dan nilai lama → baru.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ContractFormModal from "../purchasing/contracts/ContractFormModal";
import ReturnClaimModal from "../sales/returns/ReturnClaimModal";
import RepairOrderDetail, { gradeAwal } from "../wms/repair/RepairOrderDetail";
import WhatsAppModal from "../documents/WhatsAppModal";
import { AlasanCek, parseRolls } from "../wms/grn/GrnLineRow";
import HasilImpor, { KAIDAH_IMPOR, ringkasImpor } from "../../components/HasilImpor";
import MoneyInput from "../../components/MoneyInput";
import { adaNilai, angkaHitung, angkaKirim, tanpaTersamar } from "../../utils/isianTertutup";

const mockGet = jest.fn(); const mockPatch = jest.fn(); const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a), defaults: { headers: { common: {} } } },
  API: "/api",
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const M = "••••";
let host; let root;
async function pasang(el) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await act(async () => {});
}
beforeEach(() => { mockGet.mockReset(); mockPatch.mockReset(); mockPost.mockReset(); mockGet.mockResolvedValue({ data: {} }); });
afterEach(async () => { if (root) await act(async () => { root.unmount(); }); host?.remove(); root = null; host = null; });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const ketik = async (id, nilai) => { await act(async () => {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(q(id), nilai);
  q(id).dispatchEvent(new Event("input", { bubbles: true }));
}); };
const klik = async (id) => { await act(async () => { q(id).click(); }); await act(async () => {}); };

test("pembantu isian: tersamar tidak pernah menjadi angka", () => {
  expect([angkaKirim(M), angkaKirim("Rp ••••"), angkaKirim(""), angkaKirim("12500"), angkaKirim(0)]).toEqual([undefined, undefined, 0, 12500, 0]);
  expect([adaNilai(M), adaNilai(""), adaNilai("0"), adaNilai("5")]).toEqual([true, false, false, true]);
  expect(angkaHitung(M)).toBeNaN(); expect(angkaHitung("")).toBe(0);
  expect(tanpaTersamar({ a: M, b: 0, c: "" })).toEqual({ b: 0, c: "" });
});

test("kotak uang yang tidak tampil hanya dibaca", async () => {
  await pasang(<><MoneyInput testId="a" value={M} onChange={() => {}} /><MoneyInput testId="b" value="5000" onChange={() => {}} /></>);
  expect(q("a").readOnly).toBe(true); expect(q("a-tertutup")).not.toBeNull();
  expect(q("b").readOnly).toBe(false);
});

test("Kontrak Harga: biaya tambahan yang jumlahnya tersembunyi tetap terkirim, tanpa jumlahnya", async () => {
  mockPatch.mockResolvedValue({ data: { id: "c1" } });
  const kontrak = { id: "c1", contract_type: "makloon", partner_id: "m1", partner_name: "Celup", process_type: "celup", tariff_basis: "meter", tariff_rate: M, min_charge: M,
    aux_fees: [{ line_id: "b1", code: "obat", label: "Obat", basis: "lumpsum", amount: M }, { line_id: "b2", code: "obat", label: "Obat", basis: "lumpsum", amount: M }] };
  await pasang(<ContractFormModal contract={kontrak} selectedEntity="ent_ksc" onClose={() => {}} onSaved={() => {}} />);
  await ketik("contract-aux-label-0", "Obat pelembut");   // P1-C — hanya isian yang diubah yang dikirim
  await klik("contract-save");
  const badan = JSON.parse(JSON.stringify(mockPatch.mock.calls[0][1]));
  expect(badan.aux_fees.map((a) => [a.line_id, a.code, "amount" in a])).toEqual([["b1", "obat", false], ["b2", "obat", false]]);
  expect("tariff_rate" in badan).toBe(false); expect("min_charge" in badan).toBe(false);
  expect(badan.dilihat.aux_fees.map((a) => a.amount)).toEqual(["(tidak tampil)", "(tidak tampil)"]);
  expect(JSON.stringify(badan)).not.toContain("•");
});

test("Kontrak Harga: yang melihat harganya tetap mengirim angkanya, dan biaya kosong tidak ikut", async () => {
  mockPatch.mockResolvedValue({ data: { id: "c1" } });
  await pasang(<ContractFormModal contract={{ id: "c1", contract_type: "makloon", partner_id: "m1", process_type: "celup", tariff_rate: 2750, min_charge: 0,
    aux_fees: [{ line_id: "b1", code: "obat", label: "Obat", basis: "lumpsum", amount: 150000 }, { line_id: "b2", code: "x", label: "X", basis: "lumpsum", amount: 0 }] }}
    selectedEntity="ent_ksc" onClose={() => {}} onSaved={() => {}} />);
  await ketik("contract-rate", "2800"); await ketik("contract-aux-amount-0", "160000");
  await klik("contract-save");
  const badan = mockPatch.mock.calls[0][1];
  expect([badan.tariff_rate, "min_charge" in badan, badan.aux_fees.length, badan.aux_fees[0].amount, badan.dilihat.tariff_rate]).toEqual([2800, false, 1, 160000, 2750]);
});

test("Terima perbaikan: grade lama yang tidak tampil tidak dikirim sebagai A", async () => {
  expect([gradeAwal({ grade_before: "B" }), gradeAwal({ grade_before: "" }), gradeAwal({ roll_id: "r" })]).toEqual(["B", "A", ""]);
  mockPost.mockResolvedValue({ data: {} });
  await pasang(<RepairOrderDetail onChanged={() => {}} ro={{ id: "ro1", number: "PRB-1", status: "sent", kind_label: "Celup ulang", partner_name: "Celup", cost: {}, cost_estimate: M,
    lines: [{ roll_id: "r1", roll_no: "R-1", qty_sent: 50, unit: "meter" }] }} currentUser={{ permissions: { repair_order: ["view", "receive"] } }} />);
  await klik("repair-receive-open");
  await klik("repair-receive-submit");
  const badan = JSON.parse(JSON.stringify(mockPost.mock.calls[0][1]));
  expect(badan.lines[0].grade || "").toBe("");
  expect(badan.actual_cost ?? null).toBeNull();
});

test("Klaim pemasok: harga baris yang tidak tampil tidak dikirim sebagai 0", async () => {
  const k = { id: "k1", number: "KRP-1", status: "draf", party_type: "pemasok", party_id: "s1", return_id: "r", return_number: "RET-1", total: M, ongkir_amount: M,
    lines: [{ roll_id: "r1", roll_no: "R-1", qty: 5, unit: "m", unit_price: M, amount: M }] };
  mockGet.mockResolvedValue({ data: k }); mockPost.mockResolvedValue({ data: k });
  await pasang(<ReturnClaimModal open claimId="k1" currentUser={{ permissions: { sales_return: ["view", "post"] } }} onClose={() => {}} />);
  expect(q("krp-price-R-1")).toBeNull();
  await klik("krp-check");
  const badan = JSON.parse(JSON.stringify(mockPost.mock.calls[0][1]));
  expect(badan.lines).toEqual([{ roll_id: "r1" }]); expect("ongkir_amount" in badan).toBe(false);
});

test("Packing list: lot, grade, dan nomor roll tidak bergeser saat satu baris dihapus", () => {
  const lama = [{ seq: 1, length: 50, lot: "L1", grade: "A", weight_kg: 9 }, { seq: 2, length: 60, lot: "L2", grade: "B" }, { seq: 3, length: 70, lot: "L3", grade: "A" }];
  expect(parseRolls("60; 70", "yard", lama, "LX")).toEqual([{ seq: 2, length: 60, length_unit: "yard", lot: "L2", grade: "B" }, { seq: 3, length: 70, length_unit: "yard", lot: "L3", grade: "A" }]);
  expect(parseRolls("51; 60; 70", "yard", lama, "LX")[0]).toEqual({ seq: 1, length: 51, length_unit: "yard", lot: "L1", grade: "A", weight_kg: 9 });
  expect(parseRolls("50; 60; 70; 80", "yard", lama, "LX")[3]).toEqual({ length: 80, length_unit: "yard", lot: "LX", grade: "" });
});

test("Baris surat jalan: kode pemasok yang dipakai beberapa warna menyebut sebabnya sampai barisnya dikonfirmasi", async () => {
  const ln = { line_no: 1, verified: false, match: { status: "ambiguous", alasan: "Kode K-20 dipakai untuk beberapa warna, dan warnanya tidak terbaca. Pilih barangnya." } };
  await pasang(<><AlasanCek ln={ln} /><AlasanCek ln={{ ...ln, line_no: 2, verified: true }} /></>);
  expect(q("grn-line-alasan-1").textContent).toContain("beberapa warna");
  expect(q("grn-line-alasan-2")).toBeNull();
});

const DOK = { doc_type: "inspection_spk", source_id: "i1", label: "SPK inspeksi", number: "INS-1" };
test("Kirim WhatsApp: saran nomor dan riwayat yang gagal dibaca disebut", async () => {
  mockGet.mockRejectedValue({ response: { status: 403, data: { detail: "Anda belum punya akses." } } });
  await pasang(<WhatsAppModal open doc={DOK} onClose={() => {}} />);
  expect(document.body.textContent).toContain("Anda belum punya akses.");
  expect(q("wa-history-error")).not.toBeNull();
});

test("Hasil impor: lama → baru, jumlah barang yang harganya berubah, dan kolom yang tidak ikut ditulis", async () => {
  const data = { created: 1, berubah: 2, tidak_berubah: 40, errors: ["x"], harga_berubah: 1, perubahan: [
    { baris: 2, kode: "K-1", nama: "Katun", ubah: [{ kolom: "price", label: "Harga jual", lama: 60000, baru: 65500 }, { kolom: "motif", label: "Motif", lama: null, baru: "Garis" }] }],
    diabaikan: [{ baris: 3, kode: "K-2", kolom: "Status", alasan: "tidak bisa diganti lewat impor" }] };
  await pasang(<HasilImpor data={data} />);
  const t = document.body.textContent.replace(/\s/g, " ");
  expect(t).toMatch(/Harga jual: Rp ?60\.000 → Rp ?65\.500/); expect(t).toContain("Motif: kosong → Garis");
  expect(q("hasil-impor-harga").textContent).toContain("1 barang berubah harganya"); expect(q("hasil-impor-diabaikan").textContent).toContain("Status tidak bisa diganti");
  expect(ringkasImpor(data)).toBe("1 baru, 2 berubah, 40 tidak berubah, 1 ditolak");
  expect(KAIDAH_IMPOR).toMatch(/dikosongkan tidak diubah/);
});
