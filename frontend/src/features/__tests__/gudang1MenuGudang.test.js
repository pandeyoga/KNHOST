// GUDANG-1 (T-41) — menu Gudang & Logistik menurut gudang: kepala permintaan, saringan PT pemilik, dan keluarnya dari menu itu.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ResponsiveTable from "../../components/ResponsiveTable";
import { gudangDilihat } from "../../components/LocationScopeBar";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import { HUB_TABS, layarGudang, namaLayar, NAV_STRUCTURE } from "../../config/navigationConfig";
import { originLabel } from "../../hooks/useAppNavigation";
import { EntityScopeProvider, useEntityScope } from "../../context/EntityScopeContext";
import useMenuGudang from "../../hooks/useMenuGudang";
import axios from "../../services/apiClient";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const PTS = [{ id: "ent_ksc", short_name: "KSC" }, { id: "ent_kanda", short_name: "Kanda" }, { id: "ent_cst", short_name: "CST" }];
const kepala = () => ({ pt: axios.defaults.headers.common["X-Entity-Id"], lingkup: axios.defaults.headers.common["X-Lingkup-Kerja"] });
let akar; let kini;
function Isi() { kini.scope = useEntityScope(); return <SaringanPt />; }
function Layar({ gudang, pt }) {
  const m = useMenuGudang({ selectedEntity: "ent_ksc", entities: PTS, lingkupGudang: false, archivedActive: false,
    entityContext: { allowed_entity_ids: ["ent_ksc", "ent_kanda"] }, onSelectEntity: () => {}, canSwitchEntity: true, ...pt }, gudang);
  kini.menu = m;
  return (
    <EntityScopeProvider selectedEntity={m.selectedEntity} entities={m.switcherEntities || PTS} canSwitch={m.canSwitchEntity} lingkupGudang={m.lingkupGudang}
      menuGudang={m.menuGudang} saringPt={m.saringPt} pickEntity={m.onSelectEntity}><Isi /></EntityScopeProvider>
  );
}
const tampil = (el) => act(async () => { akar.render(el); });
beforeEach(() => { kini = {}; const h = document.createElement("div"); document.body.appendChild(h); akar = createRoot(h); axios.defaults.headers.common["X-Entity-Id"] = "ent_ksc"; });
afterEach(async () => { await act(async () => { akar.unmount(); }); document.body.innerHTML = ""; delete axios.defaults.headers.common["X-Lingkup-Kerja"]; });

test("semua layar menu gudang, bukan Keuangan / Penjualan / Pembelian", () => {
  for (const v of ["operations", "inventory-board", "logistics", "goods-receipts", "stock-bs"]) expect(layarGudang(v, "", "admin")).toBe(true);
  for (const v of ["general-ledger", "stock-cost", "sales-orders", "purchase-orders", "vendor-bills"]) expect(layarGudang(v, "", "admin")).toBe(false);
});

test("di menu gudang: semua PT yang boleh; saringan satu PT; keluar = PT semula tanpa saringan", async () => {
  await tampil(<Layar gudang />);
  expect(kepala()).toEqual({ pt: "all", lingkup: "gudang" });
  expect(kini.scope.entities.map((e) => e.id)).toEqual(["ent_ksc", "ent_kanda"]);   // CST bukan penugasannya
  expect(document.querySelector('[data-testid="saring-pt"]')).not.toBeNull();
  await act(async () => { kini.scope.pickEntity("ent_kanda"); });
  expect(kepala()).toEqual({ pt: "ent_kanda", lingkup: "gudang:ent_kanda" });
  await act(async () => { kini.scope.pickEntity("ent_cst"); });
  expect(kepala().lingkup).toBe("gudang");   // PT di luar penugasan tidak pernah dikirim sebagai saringan
  await act(async () => { kini.scope.pickEntity("ent_kanda"); });
  await tampil(<Layar gudang={false} />);
  expect(kini.menu.selectedEntity).toBe("ent_ksc");
  expect(kepala().lingkup).toBeUndefined();
  expect(document.querySelector('[data-testid="saring-pt"]')).toBeNull();
  await tampil(<Layar gudang />);
  expect(kepala()).toEqual({ pt: "all", lingkup: "gudang" });
});

test("tabel di menu gudang selalu punya kolom pemilik; di luar menu itu tidak ditambah", async () => {
  const rows = [{ id: "a", number: "T-1", entity_id: "ent_kanda", status: "Baru" }];
  const kolom = [{ key: "number", header: "Nomor" }, { key: "status", header: "Status" }];
  const kepalaTabel = () => [...document.querySelectorAll("th")].map((t) => t.textContent);
  const T = ({ gudang, columns = kolom }) => (
    <EntityScopeProvider selectedEntity="all" entities={PTS} canSwitch menuGudang={gudang} pickEntity={() => {}}>
      <ResponsiveTable rows={rows} columns={columns} mode="table" testId="t" /></EntityScopeProvider>);
  await tampil(<T gudang />);
  expect(kepalaTabel()).toEqual(["Nomor", "Pemilik", "Status"]);
  expect(document.querySelector("tbody").textContent).toMatch(/Kanda/);
  await tampil(<T gudang columns={[...kolom, { key: "owner", header: "Pemilik", priority: 7, render: () => "KSC" }]} />);
  expect(kepalaTabel()).toEqual(["Nomor", "Status", "Pemilik"]);   // sudah punya: tidak dobel
  await tampil(<T gudang={false} />);
  expect(kepalaTabel()).toEqual(["Nomor", "Status"]);
});

describe("satu gudang dipilih di bilah atas", () => {
  const rows = [{ id: "a", sku: "KNWVN0005-L-ASPX-XA-XX-XX", number: "T-1", warehouse_name: "Rancamalang · Gudang Woven", owner_entity_id: "ent_kanda", status: "Baru" }];
  const kolom = [{ key: "number", header: "Nomor" }, { key: "sku", header: "SKU", lebar: 90 }, { key: "warehouse_name", header: "Gudang", lebar: 100 }, { key: "status", header: "Status" }];
  const ganti = jest.fn();
  const T = ({ ids, nilai = "" }) => (
    <EntityScopeProvider selectedEntity="all" entities={PTS} canSwitch menuGudang gudangIds={ids} pickEntity={() => {}}>
      <SaringanGudang testId="sg" value={nilai} onChange={ganti} options={[{ value: "wh1", label: "Woven" }, { value: "wh2", label: "Knitting" }]} />
      <ResponsiveTable rows={rows} columns={kolom} mode="table" testId="t" /></EntityScopeProvider>);
  const kepalaTabel = () => [...document.querySelectorAll("th")].map((t) => t.textContent);

  test("saringan dan kolom gudang hilang; saringan yang tertinggal dikosongkan; SKU utuh", async () => {
    await tampil(<T ids={["wh1"]} nilai="wh2" />);
    expect(kepalaTabel()).toEqual(["Nomor", "SKU", "Pemilik", "Status"]);
    expect(document.querySelector('[data-testid="sg"]')).toBeNull();
    expect(ganti).toHaveBeenCalledWith("");
    expect(document.querySelectorAll("tbody td")[1].className).toMatch(/rt-utuh/);
  });

  test("beberapa gudang: kolomnya ada, nama dan lokasinya tidak dipotong", async () => {
    await tampil(<T ids={null} />);
    expect(kepalaTabel()).toEqual(["Nomor", "SKU", "Gudang", "Pemilik", "Status"]);
    const sel = document.querySelectorAll("tbody td")[2];
    expect(sel.className).toMatch(/rt-wrap/);
    expect(sel.innerHTML).toMatch(/>Woven<.*Rancamalang/);
    expect(document.querySelector('[data-testid="sg"]')).not.toBeNull();
  });
});

test("daftar sempit yang barisnya sudah menyebut PT: kolom Pemilik tidak ditambahkan", async () => {
  await tampil(
    <EntityScopeProvider selectedEntity="all" entities={PTS} canSwitch menuGudang pickEntity={() => {}}>
      <ResponsiveTable rows={[{ id: "a", number: "KSC/SJ-1", owner_entity_id: "ent_kanda" }]} columns={[{ key: "number", header: "Nomor" }]} mode="table" testId="t" kolomPemilik={false} />
    </EntityScopeProvider>);
  expect([...document.querySelectorAll("th")].map((t) => t.textContent)).toEqual(["Nomor"]);
});

test("gudang di bilah atas: pilihan satu gudang berlaku sebelum server menjawab; jawaban untuk pilihan lama diabaikan", () => {
  expect(gudangDilihat("wh:wh1", null)).toEqual(["wh1"]);
  expect(gudangDilihat("", { view: { choice: "", ids: ["wh3"] } })).toEqual(["wh3"]);   // petugas satu gudang
  expect(gudangDilihat("", { view: { choice: "wh:wh1", ids: ["wh1"] } })).toBeNull();
  expect(gudangDilihat("all", { view: { choice: "all", ids: null } })).toBeNull();
});

test("satu nama untuk menu, tab, dan judul", () => {
  for (const [hub, tabs] of Object.entries(HUB_TABS)) for (const t of tabs) {
    const nav = NAV_STRUCTURE.flatMap((e) => (e.type === "group" ? e.items : [e])).find((i) => i.hub === hub);
    if (nav && t.label !== "Beranda") expect(`${t.view}: ${namaLayar(t.view, nav.id, "admin")}`).toBe(`${t.view}: ${t.label}`);
  }
  expect(namaLayar("vehicle-logs", "", "admin")).toBe("Kendaraan");
  expect(namaLayar("admin-home", "", "admin")).toBe("");      // di luar menu: PAGE_META
  expect(originLabel("operations")).toBe("Operasi Gudang › Pindah Gudang, Opname & Mutasi");
  expect(originLabel("vehicle-logs")).toBe("Kendaraan");
});

test("akun satu PT: tanpa saringan, tetap PT-nya", async () => {
  await tampil(<Layar gudang pt={{ entityContext: { allowed_entity_ids: ["ent_ksc"] }, canSwitchEntity: false }} />);
  expect(kepala()).toEqual({ pt: "ent_ksc", lingkup: "gudang" });
  expect(document.querySelector('[data-testid="saring-pt"]')).toBeNull();
});
