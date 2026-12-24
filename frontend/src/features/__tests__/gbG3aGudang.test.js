// G3-A — layar gudang bekerja per gudang, bukan per PT: tanpa pilihan PT, tombol buat tidak terkunci, PT disebut hanya untuk
// barang baru, saringan pekerjaan sama di komputer dan HP, hasil opname per PT, dan nilai uang tidak ditulis.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

import EntityGatedButton, { EntityGateNote } from "../../components/EntityGatedButton";
import EntitySwitcher from "../../components/EntitySwitcher";
import PemilikBarang, { usePemilikBarang } from "../../components/PemilikBarang";
import { EntityScopeProvider, useEntityScope } from "../../context/EntityScopeContext";
import usePilihanPt from "../../hooks/usePilihanPt";
import OpnamePerPt, { AdjustmentLine } from "../inventory/OpnamePerPt";
import { kalimatPecahan } from "../../utils/pecahanPt";
import SaringanKerja, { KeteranganKerja, paramKerja, useSaringanKerja } from "../wms/SaringanKerja";
import SaringanRoll, { useSaringanRoll } from "../wms/inventory/SaringanRoll";
import { ptText } from "../settings/entities/RoleSummaryPanel";
import { TRAIT_KEYS, traitChangeLines, traitValueLabel } from "../settings/entities/RoleTraitsPanel";

const mockGet = jest.fn();
const mockPasang = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api", setActiveEntity: (...a) => mockPasang(...a),
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
}));
jest.mock("../../components/LocationScopeBar", () => ({
  __esModule: true,
  useLocationScopeSummary: () => ({ view: { mode: "single", choice: "wh_w" }, restricted: false }),
  locationLabel: () => "Gudang Woven", locationOptions: () => [{ value: "wh_w", label: "Gudang Woven" }, { value: "wh_k", label: "Gudang Knit" }],
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid, className }) => (
    <select data-testid={tid} className={className} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>
      {!options.some((o) => o.value === "") && <option value="" />}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const PT = [{ id: "ent_ksc", short_name: "KSC", legal_name: "PT Sukacita" }, { id: "ent_kanda", short_name: "Kanda", legal_name: "CV Kanda Fabric" }];
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const pilih = (id, v) => act(async () => {
  const el = q(id);
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, v);
  el.dispatchEvent(new Event("change", { bubbles: true }));
});
let root;
let kotak;
const tampil = (ui) => act(async () => { root.render(ui); });
beforeEach(() => {
  localStorage.clear();
  mockGet.mockReset(); mockPasang.mockReset();
  kotak = document.createElement("div"); document.body.appendChild(kotak); root = createRoot(kotak);
});
afterEach(async () => { await act(async () => root.unmount()); kotak.remove(); });

const Gudang = ({ children, gudang = true }) => (
  <EntityScopeProvider selectedEntity="all" entities={PT} canSwitch={!gudang} lingkupGudang={gudang}>{children}</EntityScopeProvider>
);

test("akun gudang tidak punya pilihan PT: header selalu semua PT, pilihan lama diabaikan", async () => {
  localStorage.setItem("kn_entity", "ent_ksc");
  localStorage.setItem("kn_entity_ctx", JSON.stringify({ lingkup_gudang: true, can_switch_entity: false, allowed_entity_ids: ["ent_ksc"], entities: PT }));
  let h;
  const Cek = () => { h = usePilihanPt(); return null; };
  await tampil(<Cek />);
  expect(h).toMatchObject({ selectedEntity: "all", lingkupGudang: true, canSwitchEntity: false, groupScope: false });
  expect(mockPasang).toHaveBeenLastCalledWith("all");
  await act(async () => h.onSelectEntity("ent_kanda"));
  expect(h.selectedEntity).toBe("all");
  expect(localStorage.getItem("kn_entity")).toBe("ent_ksc");
});

test("akun lain tetap memilih PT seperti biasa", async () => {
  localStorage.setItem("kn_entity", "ent_ksc");
  localStorage.setItem("kn_entity_ctx", JSON.stringify({ can_switch_entity: true, allowed_entity_ids: ["ent_ksc", "ent_kanda"], entities: PT }));
  let h;
  const Cek = () => { h = usePilihanPt(); return null; };
  await tampil(<Cek />);
  expect(h).toMatchObject({ selectedEntity: "ent_ksc", canSwitchEntity: true, groupScope: false });
  await act(async () => h.onSelectEntity("all"));
  expect(h).toMatchObject({ selectedEntity: "all", groupScope: true });
  expect(mockPasang).toHaveBeenLastCalledWith("all");
});

test("bilah atas gudang hanya menyebut gudangnya", async () => {
  await tampil(<EntitySwitcher entities={PT} value="all" canSwitch={false} hanyaLokasi lokasi={{ value: "wh_w", onChange: () => {}, entityKey: "x" }} />);
  expect(kotak.textContent).toContain("Gudang Woven");
  expect(kotak.textContent).not.toMatch(/PT|KSC|Kanda/);
  await act(async () => q("location-scope-bar-trigger").click());
  expect(q("entity-option-ent_ksc")).toBeNull();
  expect(q("entity-option-all")).toBeNull();
});

test("tombol buat tidak terkunci bagi akun gudang, tetap terkunci bagi akun lain di Semua PT", async () => {
  const Isi = () => {
    const { canWrite } = useEntityScope();
    return (<><EntityGatedButton selectedEntity="all" what="membuat transfer" data-testid="buat">Buat</EntityGatedButton>
      <EntityGateNote selectedEntity="all" testId="alasan" /><i data-testid="tulis">{String(canWrite)}</i></>);
  };
  await tampil(<Gudang><Isi /></Gudang>);
  expect(q("buat").disabled).toBe(false);
  expect(q("alasan")).toBeNull();
  expect(q("tulis").textContent).toBe("true");
  await tampil(<Gudang gudang={false}><Isi /></Gudang>);
  expect(q("buat").disabled).toBe(true);
  expect(q("alasan")).not.toBeNull();
});

test("pemilik barang: ditanya hanya kepada akun gudang, wajib sebelum menyimpan", async () => {
  let p;
  const Isi = () => { p = usePemilikBarang(); return <PemilikBarang pemilik={p} testId="milik" />; };
  await tampil(<Gudang><Isi /></Gudang>);
  expect(p.kurang).toBe("Pilih dulu barang ini milik PT mana.");
  expect([...q("milik").options].map((o) => o.textContent)).toEqual(["", "PT Sukacita", "CV Kanda Fabric"]);
  await pilih("milik", "ent_kanda");
  expect(p.kurang).toBe("");
  expect(p.isian()).toEqual({ owner_entity_id: "ent_kanda" });
  expect(p.isian("entity_id")).toEqual({ entity_id: "ent_kanda" });
  await tampil(<Gudang gudang={false}><Isi /></Gudang>);
  expect(q("milik")).toBeNull();
  expect(p.isian()).toEqual({});
});

const PILIHAN = {
  kapan: [{ key: "terlambat", label: "Terlambat", count: 2 }, { key: "hari_ini", label: "Hari ini", count: 1 }],
  kota: [{ key: "Bandung", label: "Bandung", count: 3 }], pengantar: [{ key: "ambil", label: "Ambil sendiri", count: 1 }], pemasok: [],
};
test.each([["komputer", false], ["HP", true]])("saringan barang mau dikirim di %s mengirim parameter yang sama", async (_n, hp) => {
  mockGet.mockResolvedValue({ data: PILIHAN });
  let k;
  const Isi = () => { k = useSaringanKerja("keluar", { warehouseId: "wh_w" }); return <SaringanKerja kerja={k} hp={hp} testId="sk" />; };
  await tampil(<Isi />);
  expect(mockGet).toHaveBeenCalledWith("/api/outbound/filter-options", { params: { warehouse_id: "wh_w" } });
  expect(k.param).toEqual({});
  await pilih("sk-kapan", "terlambat");
  await pilih("sk-kota", "Bandung");
  await pilih("sk-pengantar", "ambil");
  expect(k.param).toEqual({ kapan: "terlambat", kota: "Bandung", pengantar: "ambil", terbuka: 1, urut: "tanggal" });
  expect(k.jumlahSaringan).toBe(3);
  expect(q("sk-pemasok")).toBeNull();
  expect(q("sk-kapan").className.includes("kn-input-touch")).toBe(hp);
  await act(async () => k.kosongkan());
  expect(k.param).toEqual({});
});

test("rentang tanggal sendiri tidak mengirim kunci pilihannya", () => {
  expect(paramKerja({ kapan: "rentang", dari: "2026-12-01", sampai: "" })).toEqual({ dari: "2026-12-01", terbuka: 1, urut: "tanggal" });
  expect(paramKerja({ kapan: "rentang", dari: "", sampai: "" })).toEqual({});
});

test("tugas menulis tanggal kirim, kota, pengantar, dan tanda terlambat", async () => {
  await tampil(<KeteranganKerja task={{ id: "t1", tanggal_kirim: "2026-12-01", kota_tujuan: "Solo", pengantar: "Indah Cargo", terlambat: true }} />);
  expect(q("kerja-ket-t1").textContent).toMatch(/Kirim .*2026 · Solo · Indah Cargo/);
  expect(q("kerja-terlambat-t1").textContent).toContain("Terlambat");
  await tampil(<KeteranganKerja task={{ id: "t2", tanggal_datang: "2026-12-01" }} arah="masuk" />);
  expect(q("kerja-ket-t2").textContent).toMatch(/^Datang /);
  await tampil(<KeteranganKerja task={{ id: "t3" }} />);
  expect(kotak.textContent).toBe("");
});

test("saringan roll: warna, grade, status; rak dikosongkan saat gudang berganti", async () => {
  mockGet.mockResolvedValue({ data: { warna: [{ key: "Biru", label: "Biru" }], grade: ["A"], status: ["available"], rak: [{ key: "b1", label: "A-01" }] } });
  let s;
  const Isi = ({ wh }) => { s = useSaringanRoll({ warehouseId: wh }); return <SaringanRoll saring={s} testId="sr" />; };
  await tampil(<Isi wh="wh_w" />);
  await pilih("sr-warna", "Biru"); await pilih("sr-grade", "A"); await pilih("sr-bin_id", "b1");
  expect(s.param).toEqual({ warna: "Biru", grade: "A", bin_id: "b1" });
  await tampil(<Isi wh="wh_k" />);
  expect(s.param).toEqual({ warna: "Biru", grade: "A" });
});

test("hasil opname per PT tampil bila barangnya milik lebih dari satu PT", async () => {
  const rows = [{ entity_id: "ent_ksc", dihitung: 3, cocok: 3, selisih: 0, lebih: 0, kurang: 0, hilang: 0, journal_ids: [] },
    { entity_id: "ent_kanda", dihitung: 2, cocok: 1, selisih: 1, lebih: 0, kurang: 5, hilang: 0, journal_ids: ["je_1"] }];
  await tampil(<Gudang><OpnamePerPt rows={rows} testId="opn" /></Gudang>);
  expect(q("opn").textContent).toContain("KSC");
  expect(q("opn").textContent).toContain("1 selisih");
  expect(q("opn").textContent).toContain("1 jurnal tercatat");
  await tampil(<Gudang><OpnamePerPt rows={rows.slice(0, 1)} testId="opn" /></Gudang>);
  expect(q("opn")).toBeNull();
});

test("baris penyesuaian tidak menulis nilai yang disembunyikan", async () => {
  const adj = { status: "applied", requested: 5, applied: 5, journal_id: "je_1", cost_basis: "roll" };
  await tampil(<AdjustmentLine itemId="i1" adj={{ ...adj, value: "••••", unit_cost: "••••" }} />);
  expect(q("cc-adj-i1").textContent).toBe("Diminta 5 · diterapkan 5 · jurnal tercatat");
  await tampil(<AdjustmentLine itemId="i1" adj={{ ...adj, value: 50000, unit_cost: 10000 }} />);
  expect(q("cc-adj-i1").textContent).toContain("nilai Rp 50.000");
});

test("dokumen yang dipecah per PT dijelaskan dalam satu kalimat", () => {
  localStorage.setItem("kn_entity_ctx", JSON.stringify({ entities: PT }));
  expect(kalimatPecahan({ pecahan: [{ code: "TRF-1", entity_id: "ent_ksc" }, { code: "TRF-2", entity_id: "ent_kanda" }] }, "transfer"))
    .toBe("Barangnya milik 2 PT, jadi dicatat sebagai 2 transfer: TRF-1 (KSC), TRF-2 (Kanda).");
  expect(kalimatPecahan({ id: "x" })).toBe("");
});

test("sifat peran: lingkup kerja bisa diatur dan tertulis di ringkasan", () => {
  expect(TRAIT_KEYS).toContain("lingkup_kerja");
  expect(traitValueLabel("lingkup_kerja", "gudang")).toBe("Per gudang, semua PT");
  const role = { id: "r1", custom: true, traits: { lingkup_kerja: "pt" }, traits_default: { lingkup_kerja: "pt" }, traits_overridden: [] };
  expect(traitChangeLines({ role, roles: [], draft: { lingkup_kerja: "gudang" } })[0].text)
    .toBe("Lingkup kerja: Per PT yang ditugaskan → Per gudang, semua PT");
  expect(ptText(false, { value: "gudang" })).toBe("PT: semua PT di gudangnya (layar gudang)");
  expect(ptText(false)).toBe("PT: hanya yang ditugaskan per akun");
});
