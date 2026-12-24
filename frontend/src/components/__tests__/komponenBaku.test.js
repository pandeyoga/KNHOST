// Des 2026 (rancangan tampilan) — komponen baku: tombol 4 jenis, kepala tabel selalu ada, pager satu baris, kartu angka,
// satu tombol di keadaan kosong. Kontrak pemakaian: docs/gelombang-besar/KOMPONEN.md.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Button, { IconButton } from "../Button";
import EmptyState from "../EmptyState";
import ErrorNotice from "../ErrorNotice";
import ListToolbar from "../ListToolbar";
import MetricRow from "../MetricRow";
import ResponsiveTable from "../ResponsiveTable";
import SearchInput from "../SearchInput";
import StatusBadge from "../StatusBadge";
import * as LamaBagian from "../ListPageParts";
import * as LamaKontrol from "../ListControls";
import PaginationBar from "../PaginationBar";

jest.mock("../KNSelect", () => function Pilih({ value, options, onValueChange, ...p }) {
  return <select data-testid={p["data-testid"]} value={value} onChange={(e) => onValueChange(e.target.value)}>
    {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>;
});
jest.mock("../ExportMenu", () => () => null);

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
let host; let root;
async function mount(el) {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(el); });
}
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); delete window.matchMedia; });
const q = (id) => host.querySelector(`[data-testid="${id}"]`);
const klik = (el) => act(async () => { el.click(); });
function layar(lebar) {
  window.matchMedia = (query) => {
    const m = /max-width:\s*(\d+)px/.exec(query);
    return { matches: m ? lebar <= Number(m[1]) : false, addEventListener() {}, removeEventListener() {} };
  };
}

test("Button: empat jenis, tidak ikut mengirim form, sibuk = terkunci; IconButton wajib bernama", async () => {
  const kirim = jest.fn((e) => e.preventDefault()); const tekan = jest.fn();
  await mount(<form onSubmit={kirim}>
    <Button jenis="utama" testId="u" onClick={tekan}>Buat</Button><Button testId="b">Batal</Button>
    <Button jenis="bahaya" testId="d" kecil>Hapus</Button><Button jenis="teks" testId="t">Lihat</Button>
    <Button testId="s" sibuk onClick={tekan}>Simpan</Button><IconButton icon={() => <i />} label="Tutup" testId="i" /></form>);
  expect(["u", "b", "d", "t"].map((k) => q(k).className)).toEqual(
    ["primary-button", "secondary-button", "danger-button btn-sm", "ghost-button"]);
  await klik(q("u")); await klik(q("s"));
  expect(tekan).toHaveBeenCalledTimes(1);
  expect(kirim).not.toHaveBeenCalled();
  expect(q("s").getAttribute("aria-busy")).toBe("true");
  expect(q("i").getAttribute("aria-label")).toBe("Tutup");
});

const KOL = [{ key: "no", header: "Nomor" }, { key: "pihak", header: "Pelanggan", mobile: "subtitle" },
  { key: "total", header: "Total", align: "right", mobile: "amount" }, { key: "st", header: "Status", mobile: "badge" }];

test("tabel: kepala kolom tetap ada saat memuat, kosong, hasil saringan kosong, dan galat (+ Coba lagi)", async () => {
  layar(1366);
  const ulang = jest.fn();
  const T = (p) => <ResponsiveTable testId="t" columns={KOL} rows={[]} what="pesanan" actions={() => null} {...p} />;
  await mount(<T loading />);
  const kepala = () => [...host.querySelectorAll("thead th")].map((x) => x.textContent);
  const utuh = ["Nomor", "Pelanggan", "Total", "Status", "Aksi"];
  expect(kepala()).toEqual(utuh);
  expect(q("t-loading").closest("td").colSpan).toBe(5);
  await act(async () => { root.render(<T empty="Belum ada pesanan." />); });
  expect(kepala()).toEqual(utuh); expect(q("t-empty").closest("tbody")).not.toBeNull();
  await act(async () => { root.render(<T filtered onReset={ulang} />); });
  expect(kepala()).toEqual(utuh); expect(q("t-state-reset")).not.toBeNull();
  await act(async () => { root.render(<T error={{ message: "Gagal", status: 500 }} onRetry={ulang} />); });
  expect(kepala()).toEqual(utuh);
  await klik(q("t-state-retry"));
  expect(ulang).toHaveBeenCalledTimes(1);
});

test("tabel: angka rata kanan, teks panjang tetap terbaca lewat keterangan, baris terbuka disorot; HP dua baris teks", async () => {
  layar(1366);
  const baris = [{ id: "a", no: "SO-1", pihak: "PT Sinar Tekstil Nusantara Abadi", total: "Rp 1", st: "Dipesan" }];
  await mount(<ResponsiveTable testId="t" columns={KOL} rows={baris} onRowClick={() => {}} activeKey="a" />);
  const td = q("t-row-a").querySelectorAll("td");
  expect(td[2].className).toMatch(/text-right rt-num/);
  expect(host.querySelectorAll("th")[2].className).toMatch(/rt-num/);
  expect(td[1].title).toBe("PT Sinar Tekstil Nusantara Abadi");
  expect(q("t-row-a").className).toMatch(/rt-active/);
  layar(390);
  await act(async () => { root.render(<ResponsiveTable key="hp" testId="t" columns={KOL} rows={baris} />); });
  const kartu = q("t-row-a");
  expect(kartu.querySelector(".rt-card-head").textContent).toBe("SO-1Rp 1");
  expect(kartu.querySelector(".rt-card-line").textContent).toBe("PT Sinar Tekstil Nusantara AbadiDipesan");
});

test("pager satu baris: '1–20 dari 95 pesanan', pilihan jumlah baris, 'Halaman 1 dari 5', tombol panah bernama", async () => {
  const ukuran = jest.fn(); const maju = jest.fn();
  await mount(<PaginationBar testId="p" page={1} pageSize={20} total={95} hasMore label="pesanan" onNext={maju} onPageSize={ukuran} />);
  expect(q("p-info").textContent).toMatch(/1–20 dari 95 pesanan$/);
  expect(q("p-page").textContent).toBe("Halaman 1 dari 5");
  expect([...q("p-sizes").querySelectorAll("option")].map((o) => o.textContent)).toEqual(["20 per halaman", "50 per halaman", "100 per halaman"]);
  await act(async () => { q("p-sizes").value = "50"; q("p-sizes").dispatchEvent(new Event("change", { bubbles: true })); });
  expect(ukuran).toHaveBeenCalledWith(50);
  expect(q("p-prev").disabled).toBe(true);
  expect(q("p-next").getAttribute("aria-label")).toBe("Halaman berikutnya");
  await klik(q("p-next"));
  expect(maju).toHaveBeenCalledTimes(1);
});

test("kartu angka: yang bisa diklik = tombol bertanda aktif; nol tidak berwarna; bilah daftar & kotak cari satu bentuk", async () => {
  const pilih = jest.fn(); const cari = jest.fn();
  await mount(<><MetricRow testId="m" items={[{ label: "Menunggu", value: 3, onClick: pilih, active: true, tone: "red" }, { label: "Lewat", value: 0, tone: "red" }]} />
    <ListToolbar testId="b" count="95 pesanan" actions={<i data-testid="aksi" />}><SearchInput value="so" onChange={cari} testId="c" placeholder="Cari nomor" /></ListToolbar></>);
  expect(q("m-0").tagName).toBe("BUTTON"); expect(q("m-0").getAttribute("aria-pressed")).toBe("true");
  expect(q("m-1").tagName).toBe("DIV"); expect(q("m-1").querySelector(".metric-value").style.color).toBe("");
  await klik(q("m-0")); expect(pilih).toHaveBeenCalled();
  expect(q("b-count").textContent).toBe("95 pesanan");
  expect(q("c").getAttribute("aria-label")).toBe("Cari nomor");
  await klik(q("c-clear")); expect(cari).toHaveBeenCalledWith("");
  // Nama lama = komponen yang sama (satu bentuk, bukan salinan).
  expect(LamaBagian.ListToolbar).toBe(ListToolbar); expect(LamaKontrol.ListToolbar).toBe(ListToolbar);
  expect(LamaBagian.SearchInput).toBe(SearchInput); expect(LamaBagian.MetricRow).toBe(MetricRow);
});

test("kosong = sebab + SATU tombol biasa; galat terbaca pembaca layar; lencana status satu kosakata", async () => {
  const aksi = jest.fn();
  await mount(<><EmptyState testId="e" title="Belum ada retur." text="Retur dibuat dari pesanan yang sudah dikirim." actionLabel="Buat retur" onAction={aksi} />
    <ErrorNotice message="Gagal menyimpan." testId="g" onRetry={aksi} />
    <StatusBadge testId="s1" domain="sales_order" status="Reserved" /><StatusBadge testId="s2" domain="sales_order" status="Delivered" />
    <StatusBadge testId="s3" domain="sales_return" status="pending_approval" /><StatusBadge testId="s4" domain="sales_return" status="refund_settled" /></>);
  expect(q("e").querySelectorAll("button").length).toBe(1);
  expect(q("e-action").className).toBe("secondary-button");
  expect(q("g").getAttribute("role")).toBe("alert");
  expect([q("s1"), q("s2"), q("s3"), q("s4")].map((x) => [x.textContent, x.dataset.tone])).toEqual(
    [["Dipesan", "neutral"], ["Selesai", "success"], ["Menunggu persetujuan", "warning"], ["Selesai · refund", "success"]]);
});
