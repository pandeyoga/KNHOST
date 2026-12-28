// T-08 / U12 / U13 (pemilik, 28 Des 2026) · INV-MEJA-01 — satu susunan keempat Meja Peran: antrean berkelompok di kiri, isinya di tengah, rincian dan
// tombol kerjanya di kanan. Yang dijaga: urutan dari server, lanjut sendiri sesudah selesai, baris yang dikerjakan rekan, papan tombol, orang yang
// tidak berhak, semua kosong, isian yang belum disimpan, dan antrean yang panjang.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import MejaKerja from "../MejaKerja";
import { siapaBerhak, nilaiAntrean, kunciBaris } from "../mejaTeks";
import { susunAksi } from "../aksiMeja";
import FormModal from "../../../../components/FormModal";
import { inPlaceOf } from "../../../sales_admin/DeskQueueCard";

const { layarSempit } = require("../../../../../jest/meja");
const mockTanya = jest.fn();
jest.mock("../../../../services/confirmService", () => ({ __esModule: true, askConfirm: (...a) => mockTanya(...a), default: {} }));
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, default: { get: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } }, API: "/api" }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const klik = async (id) => { await act(async () => { q(id).dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })); }); await act(async () => {}); };
const tekan = async (key, el = document.activeElement || document.body) => { await act(async () => { el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true })); }); await act(async () => {}); };
const tunggu = async () => { for (let i = 0; i < 3; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };   // eslint-disable-line no-await-in-loop

const KELOMPOK = [{ id: "barang", nama: "Menahan barang" }, { id: "uang", nama: "Menahan uang" }, { id: "lain", nama: "Lainnya" }];
const baris = (n, over = {}) => ({ ref_type: "sales_order", ref_id: `so${n}`, number: `SO-${n}`, title: `Toko ${n}`, value: n * 1000, age_days: 100 - n, action: "Periksa", action_kind: "verify", entity_id: "e1", ...over });
const antrean = (id, kelompok, n, over = {}) => ({ id, label: `Antrean ${id}`, kelompok, count: n, total_value: n * 1000, oldest_age_days: 99, rows: Array.from({ length: n }, (_, i) => baris(i + 1, { ref_id: `${id}${i + 1}`, number: `${id.toUpperCase()}-${i + 1}` })), ...over });

/** Form kerja tiruan: sama seperti dialog aslinya, digambar di panel. */
const terkirim = jest.fn();
function FormUji({ row }) {
  const [v, setV] = useState("");
  return (
    <FormModal open onClose={() => {}} title="Periksa" testId="form-uji" submitLabel="Selesaikan" onSubmit={() => terkirim(row.ref_id, v)}>
      <input data-testid="isian" value={v} onChange={(e) => setV(e.target.value)} />
    </FormModal>
  );
}
const inPlace = inPlaceOf(["verify"]);
let atur;
function Meja({ awal, onAction = () => {}, pemegang = {}, kosong = {}, tanpaForm = false }) {
  const [s, setS] = useState({ queues: awal, proses: null });
  atur = (f) => act(async () => setS(f));
  return (
    <MejaKerja deskKey="uji" testPrefix="m" queues={s.queues} kelompok={KELOMPOK} proses={s.proses} onPakai={(id) => setS((x) => (x.proses?.id === id ? { ...x, proses: null } : x))} kosong={kosong} onAction={onAction} onOpenFull={() => {}}
      isiKerja={(row) => (tanpaForm || row._butuh ? null : <FormUji key={row.ref_id} row={row} />)}
      aksiBaris={(row, queue) => susunAksi({ row, queue, inPlace, pemegang, jalankan: onAction })} />
  );
}
let roots = [];
async function mount(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); roots.push(root);
  await act(async () => { root.render(el); }); await tunggu();
}
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = ""; sessionStorage.clear(); mockTanya.mockReset(); terkirim.mockReset(); layarSempit(false);
});
/** Pekerjaan `ref` selesai dikerjakan dari meja ini: simpanannya berhasil, lalu antrean terbarunya tiba tanpa barisnya (`useMeja`). */
const selesaikan = async (id, ref, teksKabar, { antaranya } = {}) => {
  let k;
  await atur((s) => { const row = s.queues.find((x) => x.id === id).rows.find((r) => r.ref_id === ref); k = { id: `${id}${ref}`, kunci: kunciBaris(row), antrean: id, teks: teksKabar, tahap: "muat" }; return { ...s, proses: k }; });
  await antaranya?.();
  await atur((s) => ({ ...s, queues: tanpaBaris(s.queues, id, ref), proses: { ...k, tahap: "siap" } }));
  await tunggu();
};
const tanpaBaris = (queues, id, ref) => queues.map((x) => (x.id !== id ? x : { ...x, count: x.count - 1, rows: x.rows.filter((r) => r.ref_id !== ref) }));

test("kiri: kelompok berurutan dengan jumlahnya, urutan antrean dari server, yang kosong diringkas", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 2), antrean("b", "barang", 1), antrean("c", "uang", 3), antrean("d", "lain", 0)]} />);
  const daftar = teks(q("m-daftar-antrean"));
  expect(daftar.indexOf("Menahan barang3")).toBeGreaterThan(-1);
  expect(daftar.indexOf("Menahan uang3")).toBeGreaterThan(daftar.indexOf("Menahan barang3"));
  expect(q("m-kelompok-lain")).toBeNull();
  expect([...document.body.querySelectorAll('button[data-testid^="m-queue-"]')].map((e) => e.dataset.testid)).toEqual(["m-queue-a", "m-queue-b", "m-queue-c"]);
  expect(teks(q("m-kosong"))).toContain("1 antrean kosong");
  await klik("m-kosong-buka");
  expect(teks(q("m-queue-d"))).toBe("Antrean d");
  // Antrean teratas langsung terbuka, pekerjaan terlama langsung tampil.
  expect(q("m-isi").dataset.antrean).toBe("a");
  expect(teks(q("m-kerja-nomor"))).toBe("A-1");
  expect(teks(q("m-count-c"))).toBe("3"); expect(teks(q("m-isi-jumlah"))).toBe("2");
});

test("antrean yang kelompoknya belum dikenal tetap tampil di kelompok terakhir, tidak hilang", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 1), antrean("baru", undefined, 2)]} />);
  expect(teks(q("m-kelompok-lain"))).toContain("Antrean baru");
});

test("sesudah selesai barisnya hilang dan yang berikutnya terbuka dengan kabarnya; yang terakhir → antrean berikutnya", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 3), antrean("c", "uang", 1)]} />);
  await klik("m-row-a2");
  await selesaikan("a", "a2", "A-2 dilepas ke gudang.");
  expect(teks(q("m-kerja-nomor"))).toBe("A-3");
  expect(teks(q("m-kabar"))).toBe("A-2 dilepas ke gudang. Ini berikutnya.");
  await selesaikan("a", "a3", "A-3 dilepas ke gudang.");
  expect(teks(q("m-kerja-nomor"))).toBe("A-1");           // tidak ada sesudahnya: kembali ke yang paling lama
  await selesaikan("a", "a1", "A-1 dilepas ke gudang.");
  expect(q("m-isi").dataset.antrean).toBe("c");
  expect(teks(q("m-kabar"))).toMatch(/A-1 dilepas ke gudang\. .*lanjut ke antrean berikutnya/);
  await selesaikan("c", "c1", "C-1 dicatat.");
  expect(teks(q("m-semua-kosong"))).toContain("Semua antrean sudah selesai");
});

test("sejak berhasil sampai data barunya tiba formnya dilepas; pindah ke pekerjaan lain selama menunggu tidak ditarik kembali", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 4)]} />);
  await selesaikan("a", "a1", "A-1 dilepas.", { antaranya: async () => {
    expect(q("form-uji")).toBeNull(); expect(teks(q("m-terkunci"))).toContain("A-1 dilepas. Memuat keadaan terbaru");
    await klik("m-row-a4"); expect(teks(q("m-kerja-nomor"))).toBe("A-4");
  } });
  expect(teks(q("m-kerja-nomor"))).toBe("A-4"); expect(teks(q("m-kabar"))).toBe("A-1 dilepas.");
});

test("barisnya hilang tanpa kita kerjakan: tidak pindah sendiri, ditulis apa adanya, Lanjut membuka yang berikutnya", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 3)]} />);
  await atur((s) => ({ ...s, queues: tanpaBaris(s.queues, "a", "a1") }));
  expect(teks(q("m-kabar"))).toBe("Pekerjaan ini sudah tidak ada di antrean.");
  expect(teks(q("m-kerja-nomor"))).toBe("A-1"); expect(teks(q("m-kerja-urutan"))).toBe("");
  expect(q("m-kaki-form").disabled).toBe(true);
  await klik("m-lanjut-berikutnya");
  expect(teks(q("m-kerja-nomor"))).toBe("A-2"); expect(q("m-kabar")).toBeNull();
});

test("rekan mengerjakan baris LAIN: pekerjaan yang sedang dibuka tidak bergeser", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 3)]} />);
  await klik("m-row-a3");
  await atur((s) => ({ ...s, queues: tanpaBaris(s.queues, "a", "a1") }));
  expect(teks(q("m-kerja-nomor"))).toBe("A-3"); expect(q("m-kabar")).toBeNull();
  expect(teks(q("m-kerja-urutan"))).toBe("2 dari 2");
});

test("papan tombol: panah memindahkan, Enter pertama menuju tombol kerja, Enter kedua menekannya; di dalam isian tidak diambil", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 3)]} />);
  await tekan("ArrowDown", document.body);
  expect(teks(q("m-kerja-nomor"))).toBe("A-2");
  await tekan("ArrowUp"); await tekan("ArrowUp");
  expect(teks(q("m-kerja-nomor"))).toBe("A-1");            // di ujung: diam
  const kerja = q("m-kerja").querySelector("[data-kerja-utama]");
  expect(teks(kerja)).toBe("Selesaikan");
  await tekan("Enter");
  expect(document.activeElement).toBe(kerja); expect(terkirim).not.toHaveBeenCalled();
  await act(async () => { kerja.click(); });                // Enter di tombol yang terfokus = klik (peramban)
  expect(terkirim).toHaveBeenCalledWith("a1", "");
  q("isian").focus();
  await tekan("ArrowDown", q("isian"));
  expect(teks(q("m-kerja-nomor"))).toBe("A-1");
});

test("isian yang belum disimpan: pindah pekerjaan bertanya dulu; batal = tetap di sini", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 2)]} />);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(q("isian"), "catatan");
    q("isian").dispatchEvent(new Event("input", { bubbles: true }));
  });
  mockTanya.mockResolvedValueOnce(false);
  await klik("m-row-a2"); await tunggu();
  expect(mockTanya).toHaveBeenCalledTimes(1); expect(teks(q("m-kerja-nomor"))).toBe("A-1"); expect(q("isian").value).toBe("catatan");
  mockTanya.mockResolvedValueOnce(true);
  await klik("m-row-a2"); await tunggu();
  expect(teks(q("m-kerja-nomor"))).toBe("A-2"); expect(q("isian").value).toBe("");
});

test("tidak berhak: pekerjaannya terlihat, tombolnya mati, yang berhak disebut dari jawaban server", async () => {
  const onAction = jest.fn();
  const kunci = { izin: [["order", "verify"]], nama: "Periksa & lepas", mati: true };
  await mount(<Meja awal={[antrean("a", "barang", 1, { rows: [baris(1, { ref_id: "a1", action: "Buka", action_kind: "open", _butuh: kunci })] })]}
    pemegang={{ "order.verify": ["Admin Sales", "Manajer"] }} onAction={onAction} />);
  expect(teks(q("m-berhak"))).toBe("Bisa dikerjakan oleh Admin Sales atau Manajer.");
  const t = q("m-detail-action");
  expect(teks(t)).toBe("Periksa & lepas"); expect(t.disabled).toBe(true);
  await klik("m-detail-action");
  expect(onAction).not.toHaveBeenCalled();
});

test("siapaBerhak: beberapa izin = peran yang memegang semuanya; belum ada pemegangnya dikatakan", () => {
  const p = { "order.verify": ["Admin Sales", "Manajer"], "order.approve": ["Manajer"] };
  expect(siapaBerhak([["order", "verify"], ["order", "approve"]], p)).toBe("Bisa dikerjakan oleh Manajer.");
  expect(siapaBerhak([["order", "verify"]], p, "Persetujuan ini")).toBe("Persetujuan ini dikerjakan oleh Admin Sales atau Manajer.");
  expect(siapaBerhak([["x", "y"]], p)).toMatch(/Belum ada peran/);
});

test("semua kosong: kabar, tombol utama, dan pekerjaan lain; antreannya tetap bisa dilihat", async () => {
  const buat = jest.fn(); const lain = jest.fn();
  await mount(<Meja awal={[antrean("a", "barang", 0), antrean("c", "uang", 0)]} kosong={{ teks: "Tidak ada yang menunggu Anda.", utama: { label: "Buat pesanan", onClick: buat },
    lanjut: [{ id: "x", ikon: () => null, nama: "Pesanan berjalan", ket: "Lihat tahapnya", jumlah: 4, onClick: lain }] }} />);
  expect(teks(q("m-semua-kosong"))).toContain("Semua antrean kosong");
  await klik("m-kosong-utama"); expect(buat).toHaveBeenCalled();
  await klik("m-lanjut-x"); expect(lain).toHaveBeenCalled();
  expect(teks(q("m-kosong-buka"))).toBe("Lihat 2 antrean");
  await klik("m-kosong-buka"); expect(teks(q("m-kosong-nama"))).toContain("Antrean c");
});

test("500 pekerjaan: yang digambar satu halaman saja; cari mencakup semuanya; angkanya tetap angka server", async () => {
  await mount(<Meja awal={[antrean("a", "barang", 500)]} />);
  expect(document.body.querySelectorAll('tr[data-testid^="m-row-"]')).toHaveLength(10);
  expect(teks(q("m-foot-a"))).toMatch(/1.10 dari 500/); expect(teks(q("m-count-a"))).toBe("500");
  await act(async () => {
    const c = q("m-search-a").matches("input") ? q("m-search-a") : q("m-search-a").querySelector("input");
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(c, "A-487");
    c.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
  expect([...document.body.querySelectorAll('tr[data-testid^="m-row-"]')].map((e) => e.dataset.testid)).toEqual(["m-row-a487"]);
  expect(teks(q("m-kerja-nomor"))).toBe("A-487"); expect(teks(q("m-kerja-urutan"))).toBe("1 dari 1");
  expect(teks(q("m-count-a"))).toBe("500");
});

test("nilai antrean: rupiah, per satuan, atau kosong; yang disamarkan tidak bisa diurutkan menurut nilainya", async () => {
  expect(nilaiAntrean({ total_value: 1500 })).toMatch(/Rp\s?1\.500/);
  expect(nilaiAntrean({ value_kind: "qty", per_satuan: { kg: 2, yard: 10 }, total_value: 12 })).toMatch(/2 kg.*10 yard/);
  expect(nilaiAntrean({ value_kind: "count", total_value: 3 })).toBe("");
  expect(nilaiAntrean({ total_value: null })).toBe("");
  await mount(<Meja awal={[antrean("a", "barang", 2, { value_masked: true })]} />);
  await klik("m-q-a-sort");
  expect(document.body.textContent).not.toContain("Nilai terbesar");
});

test("HP: tiga langkah, Kembali satu-satu, dan selesai tetap di rincian berikutnya", async () => {
  layarSempit();
  await mount(<Meja awal={[antrean("a", "barang", 2), antrean("c", "uang", 1)]} />);
  expect(q("m-isi")).toBeNull();
  const asli = Element.prototype.scrollIntoView; const gulir = jest.fn(); Element.prototype.scrollIntoView = gulir;
  await klik("m-queue-a"); expect(q("m-kerja")).toBeNull();
  await klik("m-row-a1"); expect(teks(q("m-kerja-nomor"))).toBe("A-1"); expect(q("m-row-a1")).toBeNull();
  expect(gulir).toHaveBeenCalledTimes(2);   // tiap langkah maju dibaca dari atas
  await selesaikan("a", "a1", "A-1 dilepas.");
  expect(teks(q("m-kerja-nomor"))).toBe("A-2"); expect(teks(q("m-kabar"))).toContain("A-1 dilepas.");
  await klik("m-kerja-kembali"); expect(q("m-row-a2")).not.toBeNull();
  await klik("m-kembali"); expect(q("m-queue-c")).not.toBeNull();
  expect(gulir).toHaveBeenCalledTimes(2); Element.prototype.scrollIntoView = asli;
});
