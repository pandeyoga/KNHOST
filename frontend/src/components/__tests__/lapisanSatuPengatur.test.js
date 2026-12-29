// T-29 — satu pengatur lapisan untuk semua jendela, termasuk jendela bawaan pustaka (`ui/dialog`): yang dibuka terakhir selalu di atas,
// dan Esc menutup yang teratas saja. Dulu pemilih kain dasar memakai angka tetap 245 sehingga tertutup form (1002), dan Esc di
// pemilih ikut menutup formnya. Bukti di peramban: `scripts/ui/uji_lapisan.js`.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import BaseFabricPicker from "../BaseFabricPicker";
import ConfirmHost from "../ConfirmHost";
import ConfirmModal from "../ConfirmModal";
import DetailModal from "../DetailModal";
import DetailPopup from "../DetailPopup";
import FormModal from "../FormModal";
import MediaLightbox from "../MediaLightbox";
import ResponsiveTable from "../ResponsiveTable";
import { CommandDialog, CommandInput, CommandItem, CommandList } from "../ui/command";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "../ui/dialog";
import { askConfirm, settleConfirm } from "../../services/confirmService";
import MakloonYieldRuleModal from "../../features/purchasing/makloon/MakloonYieldRuleModal";
import PermintaanInternalRincian from "../../features/internal_requests/PermintaanInternalRincian";
import { convertInternalRequest } from "../../features/internal_requests/internalRequestsApi";

jest.unmock("../JendelaPortal");   // letak aslinya: di luar isi halaman (lihat `src/setupTests.js`)
jest.mock("../../features/catalog/catalogApi", () => ({
  catalogApi: { list: () => Promise.resolve({ items: [{ id: "tpl_1", name: "Ceruty 15 A", category: "Kain", variant_count: 3 }] }) },
  catalogError: (e) => String(e),
}));
jest.mock("../../features/purchasing/makloon/makloonApi", () => ({ fetchStages: () => Promise.resolve([]), saveYieldRule: jest.fn() }));
jest.mock("../../features/internal_requests/internalRequestsApi", () => ({
  ...jest.requireActual("../../features/internal_requests/internalRequestsApi"), convertInternalRequest: jest.fn(),
  internalRequestSources: () => Promise.resolve({ candidates: [{ entity_id: "ent_a", entity_name: "PT A", can_fulfill: true, active: true, lines: [] }] }),
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} };
Element.prototype.scrollIntoView ||= () => {};
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const z = (el) => Number(el.style.zIndex);
const latarPustaka = (isi) => isi.previousElementSibling;                 // latar gelap jendela pustaka dirender tepat sebelum isinya
const tunggu = (ms = 320) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = (id) => act(async () => { q(id).click(); });
const esc = () => act(async () => { (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); });
let host; let root;
const tampil = (el) => act(async () => { root.render(el); });
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

function FormBerpemilih({ tutup = () => {} }) {
  const [nilai, setNilai] = React.useState(null);
  return (
    <FormModal open title="Form" testId="form" onClose={tutup} onSubmit={() => {}}>
      <BaseFabricPicker testId="kain" value={nilai?.id || ""} valueName={nilai?.name || ""} onChange={setNilai} />
    </FormModal>
  );
}

test("pemilih berjendela pustaka di atas form: latarnya di atas form, isinya di atas latar", async () => {
  await tampil(<FormBerpemilih />);
  await klik("kain-trigger");
  expect(z(latarPustaka(q("kain-dialog")))).toBeGreaterThan(z(q("form-overlay")));
  expect(z(q("kain-dialog"))).toBeGreaterThan(z(latarPustaka(q("kain-dialog"))));
});

test("Esc di pemilih menutup pemilihnya saja; form dan isiannya tetap; Esc berikutnya baru menutup form", async () => {
  const tutup = jest.fn();
  await tampil(<FormBerpemilih tutup={tutup} />);
  await klik("kain-trigger"); await tunggu();
  await esc(); await tunggu(20);
  expect(q("kain-dialog")).toBeNull();
  expect(q("form")).not.toBeNull();
  expect(tutup).not.toHaveBeenCalled();
  await esc();
  expect(tutup).toHaveBeenCalledTimes(1);
});

test("palet menu di atas form tertutup oleh Esc walau isinya sendiri sebuah daftar", async () => {
  function Layar() {
    const [buka, setBuka] = React.useState(true);
    return <><FormModal open title="Form" testId="form" onClose={() => {}} onSubmit={() => {}}>isi</FormModal>
      <CommandDialog open={buka} onOpenChange={setBuka}><CommandInput data-testid="palet" /><CommandList><CommandItem>Pajak</CommandItem></CommandList></CommandDialog></>;
  }
  await tampil(<Layar />);
  expect(z(q("palet").closest('[role="dialog"]'))).toBeGreaterThan(z(q("form-overlay")));
  await esc(); await tunggu(20);
  expect(q("palet")).toBeNull();
  expect(q("form")).not.toBeNull();
});

test("urutannya mengikuti waktu dibuka, apa pun jenis jendelanya, dan tetap benar sesudah yang di tengah ditutup", async () => {
  function Layar({ rinci, pustaka, foto }) {
    return (
      <>
        <ConfirmHost />
        <MediaDiAtas buka={foto} />
        <Dialog open={Boolean(pustaka)} onOpenChange={() => {}}><DialogContent data-testid="pustaka"><DialogTitle>P</DialogTitle><DialogDescription>p</DialogDescription></DialogContent></Dialog>
        <DetailPopup open={Boolean(rinci)} onClose={() => {}} title="SO-1" testId="rinci">isi</DetailPopup>
        <FormModal open title="Form" testId="form" onClose={() => {}} onSubmit={() => {}}>isi</FormModal>
      </>
    );
  }
  function MediaDiAtas({ buka }) { return buka ? <MediaLightbox items={[{ url: "/x.zip", filename: "x.zip" }]} onClose={() => {}} testId="foto" /> : null; }
  await tampil(<Layar />);
  await tampil(<Layar rinci />);
  expect(z(q("rinci-overlay"))).toBeGreaterThan(z(q("form-overlay")));
  await tampil(<Layar rinci pustaka />);
  expect(z(latarPustaka(q("pustaka")))).toBeGreaterThan(z(q("rinci-overlay")));
  await tampil(<Layar rinci pustaka foto />);
  expect(z(q("foto"))).toBeGreaterThan(z(q("pustaka")));
  await tampil(<Layar pustaka foto />);                                     // rincian di tengah ditutup
  await act(async () => { askConfirm({ title: "Yakin?", testId: "tanya" }); });
  expect(z(q("tanya"))).toBeGreaterThan(z(q("foto")));
});

test("dua jendela yang terbuka bersamaan tidak mendapat angka yang sama", async () => {
  await tampil(<><DetailPopup open onClose={() => {}} title="A" testId="a">a</DetailPopup><FormModal open title="B" testId="b" onClose={() => {}} onSubmit={() => {}}>b</FormModal></>);
  expect(z(q("b-overlay"))).toBeGreaterThan(z(q("a-overlay")));
});

test("buka tutup berkali-kali di atas satu jendela tidak menaikkan angkanya sampai melewati pemberitahuan dan panduan", async () => {
  const Layar = ({ buka }) => <><DetailPopup open onClose={() => {}} title="A" testId="a">a</DetailPopup><FormModal open={buka} title="B" testId="b" onClose={() => {}} onSubmit={() => {}}>b</FormModal></>;
  await tampil(<Layar buka />);
  const awal = z(q("b-overlay"));
  for (let i = 0; i < 30; i += 1) { await tampil(<Layar />); await tampil(<Layar buka />); }
  expect(z(q("b-overlay"))).toBe(awal);
  expect(awal).toBeLessThan(9000);
});

test("Aturan Hasil Makloon: pemilih Artikel hasil menyebut isiannya sendiri dan nilai kosongnya Semua artikel", async () => {
  await tampil(<MakloonYieldRuleModal hariIni="2026-12-28" onClose={() => {}} />);
  expect(q("yield-rule-artikel-value").textContent).toBe("Semua artikel");
  await klik("yield-rule-artikel-trigger"); await tunggu();
  expect(q("yield-rule-artikel-dialog").querySelector("h2").textContent).toBe("Pilih artikel hasil");
  expect(q("yield-rule-artikel-none").textContent).toMatch(/^Semua artikel/);
  expect(q("yield-rule-artikel-dialog").textContent).not.toMatch(/kain dasar|Tidak ada/i);
  await klik("yield-rule-artikel-option-tpl_1");
  expect(q("yield-rule-artikel-value").textContent).toBe("Ceruty 15 A");
});

// Jendela Tahan roll (28 Des): dibuka dari kolom Aksi yang menempel, dulu digambar di dalam sel itu dan tertutup kepala tabelnya.
describe("jendela yang dibuka dari dalam tabel", () => {
  const Tabel = ({ isi, onBaris, onKirimLuar }) => (
    <form onSubmit={onKirimLuar}>
      <ResponsiveTable testId="t" mode="table" rows={[{ id: "a", no: "RL-1" }]} columns={[{ key: "no", header: "Roll", render: (r) => <>{r.no}{isi}</> }]} onRowClick={onBaris} />
    </form>
  );
  test.each([
    ["FormModal", () => <FormModal open title="Tahan roll" testId="j" onClose={() => {}} onSubmit={() => {}} submitLabel="Tahan"><p data-testid="isi">Roll tidak bisa diambil.</p></FormModal>],
    ["DetailPopup", () => <DetailPopup open title="Rincian" testId="j" onClose={() => {}}><p data-testid="isi">isi</p></DetailPopup>],
    ["DetailModal", () => <DetailModal open label="Rincian" testId="j" onClose={() => {}}><p data-testid="isi">isi</p></DetailModal>],
    ["ConfirmModal", () => <ConfirmModal open title="Yakin?" testId="j" message={<span data-testid="isi">isi</span>} onConfirm={() => {}} onCancel={() => {}} />],
  ])("%s digambar di luar tabel; menekan isi dan latarnya tidak membuka rincian barisnya", async (_nama, buat) => {
    const baris = jest.fn(), luar = jest.fn();
    await tampil(<Tabel isi={buat()} onBaris={baris} onKirimLuar={luar} />);
    expect(q("j")).not.toBeNull();
    expect(q("j").closest("table, td")).toBeNull();
    expect(q("j").closest("[data-jendela]").parentElement).toBe(document.body);
    await klik("isi");
    await act(async () => { q("j").closest(".modal-overlay").click(); });
    expect(baris).not.toHaveBeenCalled();
    await act(async () => { q("t").querySelector("tbody td").click(); });
    expect(baris).toHaveBeenCalledTimes(1);
  });

  test("mengirim formulir di jendela tidak ikut mengirim formulir di belakangnya", async () => {
    const dalam = jest.fn(), luar = jest.fn((e) => e.preventDefault());
    await tampil(<Tabel isi={<FormModal open title="Tahan roll" testId="j" onClose={() => {}} onSubmit={dalam}>isi</FormModal>} onKirimLuar={luar} />);
    await klik("j-submit");
    expect(dalam).toHaveBeenCalledTimes(1);
    expect(luar).not.toHaveBeenCalled();
  });

  test("di aplikasi HP jendelanya tetap di dalam cangkang HP, supaya ukuran sentuh dan hurufnya ikut", async () => {
    const cangkang = document.createElement("div"); cangkang.className = "m-shell"; document.body.appendChild(cangkang);
    await tampil(<FormModal open title="Tahan roll" testId="j" onClose={() => {}} onSubmit={() => {}}>isi</FormModal>);
    expect(cangkang.contains(q("j"))).toBe(true);
    await act(async () => { root.render(null); });
    cangkang.remove();
  });
});

// Dulu `busy` dan `dirty` DetailPopup hanya berlaku di panel Meja Peran: sebagai jendela, Esc di tengah simpanan menutupnya tanpa kabar (28 Des).
test("DetailPopup: selama menyimpan tidak bisa ditutup; sesudah pilihannya diubah bertanya dulu, juga dari tombol Batalnya", async () => {
  settleConfirm(false);   // pertanyaan yang ditinggalkan uji sebelumnya
  const tutup = jest.fn();
  const Layar = (p) => <><ConfirmHost /><DetailPopup open onClose={tutup} title="Taruh" testId="r" footer={({ tutup: batal }) => <button type="button" data-testid="batal" onClick={batal}>Batal</button>} {...p}>isi</DetailPopup></>;
  const semua = async () => { await esc(); await klik("batal"); await act(async () => { const l = q("r-overlay"); l.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true })); l.click(); }); await tunggu(20); };
  await tampil(<Layar busy dirty />); await semua();
  expect(q("r-close").disabled).toBe(true); expect(tutup).not.toHaveBeenCalled(); expect(q("buang-isian")).toBeNull();
  await tampil(<Layar dirty />); await klik("batal"); await tunggu(20);
  expect(tutup).not.toHaveBeenCalled(); expect(q("buang-isian")).not.toBeNull();
  await act(async () => { [...q("buang-isian").querySelectorAll("button")].find((b) => /Buang isian/.test(b.textContent)).click(); }); await tunggu(20);
  expect(tutup).toHaveBeenCalledTimes(1);
  await tampil(<Layar />); await esc();
  expect(tutup).toHaveBeenCalledTimes(2);   // tanpa perubahan: langsung
});

test("permintaan internal: sesudah dijadikan transaksi antar-PT, Esc menutup tanpa bertanya; yang gagal tersimpan tetap ditanya", async () => {
  if (q("confirm-modal")) await act(async () => { settleConfirm(false); });
  const tutup = jest.fn();
  const req = { id: "ir1", number: "PIN-1", status: "submitted", items: [], timeline: [] };
  await tampil(<><PermintaanInternalRincian req={req} canDecide onClose={tutup} /><ConfirmHost /></>); await tunggu(20);
  await klik("pin-submit-now");
  convertInternalRequest.mockRejectedValueOnce(new Error("gagal"));
  await klik("pin-convert-btn"); await tunggu(20);
  await esc(); await tunggu(20);
  expect(tutup).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain("Buang isian?");
  await act(async () => { settleConfirm(false); }); await tunggu();
  convertInternalRequest.mockResolvedValueOnce({ request: { interco_number_buyer: "B-1", interco_number_seller: "S-1" } });
  await klik("pin-convert-btn"); await tunggu(20);
  await esc(); await tunggu(20);
  expect(document.body.textContent).not.toContain("Buang isian?");
  expect(tutup).toHaveBeenCalledTimes(1);
});
