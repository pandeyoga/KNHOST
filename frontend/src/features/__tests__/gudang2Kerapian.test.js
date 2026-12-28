// GUDANG-2, sisa pemeriksa GUDANG-1: di layar 1280 kolom Pemilik yang dilipat lebih dulu, bukan Pelanggan; PT tidak dua kali dalam satu baris; di kartu HP
// pemilik ditulis paling akhir, sesudah yang dicari orang gudang.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import DocNumber from "../../components/DocNumber";
import ResponsiveTable from "../../components/ResponsiveTable";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import { urutanLipat } from "../../hooks/useKolomMuat";
import useKolomMenuGudang from "../../hooks/useKolomMenuGudang";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const PTS = [{ id: "ent_ksc", short_name: "KSC", code: "KSC" }, { id: "ent_kanda", short_name: "Kanda", code: "KANDA" }];
const ROWS = [{ id: "a", number: "KANDA/SJ-00012", customer: "Toko Makmur", qty: 12, owner_entity_id: "ent_kanda", status: "Baru", tanggal: "28 Des" }];
const KOLOM = [{ key: "number", header: "Nomor", render: (r) => <DocNumber number={r.number} entityId={r.owner_entity_id} /> }, { key: "customer", header: "Pelanggan", priority: 1 }, { key: "qty", header: "Jumlah", align: "right" },
  { key: "tanggal", header: "Tanggal", priority: 5 }, { key: "owner", header: "Pemilik", mobile: "badge", render: () => "Kanda" }, { key: "status", header: "Status" }];
let root; let kolom;
const Intip = () => { kolom = useKolomMenuGudang(KOLOM, ROWS); return null; };
const tampil = (gudang, isi) => act(async () => { root.render(<EntityScopeProvider selectedEntity="all" entities={PTS} menuGudang={gudang} pickEntity={() => {}}>{isi}</EntityScopeProvider>); });
beforeEach(() => { const h = document.createElement("div"); document.body.appendChild(h); root = createRoot(h); });
afterEach(async () => { await act(async () => { root.unmount(); }); document.body.innerHTML = ""; });

test("kolom yang dilipat pertama adalah Pemilik; Pelanggan paling akhir di antara keterangan", async () => {
  await tampil(true, <Intip />);
  const urut = urutanLipat(kolom);
  expect(urut[0]).toBe("owner");
  expect(urut.indexOf("tanggal")).toBeLessThan(urut.indexOf("customer"));
});
test("di luar menu gudang urutannya tidak berubah", async () => {
  await tampil(false, <Intip />);
  expect(kolom).toEqual(KOLOM);
});
test("nomor dokumen di menu gudang tanpa lencana PT, karena sudah ada kolom Pemilik; di luar menu itu lencananya tetap", async () => {
  await tampil(true, <ResponsiveTable rows={ROWS} columns={KOLOM} mode="table" testId="t" />);
  expect(document.querySelector("tbody td").textContent).toBe("KANDA/SJ-00012");   // nomornya utuh
  expect(document.querySelector("tbody .kn-docno-pt")).toBeNull();
  await tampil(false, <DocNumber number="KANDA/SJ-00012" entityId="ent_kanda" testId="n" />);
  expect(document.querySelector('[data-testid="n"] .kn-docno-pt').textContent).toBe("KANDA");
});
test("kartu HP: pelanggan dan jumlah lebih dulu, pemilik paling akhir", async () => {
  await tampil(true, <ResponsiveTable rows={ROWS} columns={KOLOM} mode="cards" testId="t" />);
  const teks = document.querySelector('[data-testid^="t"]').textContent;
  expect(teks.indexOf("Toko Makmur")).toBeGreaterThan(-1);
  expect(teks.lastIndexOf("Kanda")).toBeGreaterThan(teks.indexOf("28 Des"));   // terakhir, tetapi tidak disembunyikan di balik "+N lainnya"
});
