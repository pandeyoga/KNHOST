// C6 — pesanan yang dikirim bertahap: roll di depan, yard atau kg di bawahnya, dan yang nol tidak ditampilkan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PosisiPesanan, { Kirimannya, TandaKirim, sebutPosisi } from "../kiriman/PosisiPesanan";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const x = (roll, qty, unit = "yard") => ({ roll, jumlah: qty ? [{ qty, unit }] : [] });
const P = { order_id: "so1", dipesan: x(5, 214), terkirim: x(2, 101), belum_terkirim: x(3, 113),
  bagian: [{ kunci: "jalan", label: "Di jalan", kelompok: "terkirim", ...x(2, 101) }, { kunci: "dimuat", label: "Siap dimuat", kelompok: "belum_terkirim", ...x(1, 52) }, { kunci: "gudang", label: "Disiapkan gudang", kelompok: "belum_terkirim", ...x(2, 61) }],
  kiriman: [{ id: "s1", ke: 1, shipment_no: "KSC/SJ-1", roll: 2, qty_text: "101 yard", kunci: "jalan", label: "Di jalan", pada: "2026-12-29T03:00:00Z", pengangkut: "D 8800 AK", gudang: "Transit", barang: [{ product_name: "Katun", roll: 2, qty: 101, unit: "yard" }] }] };
P.barang = [{ product_id: "a", product_name: "Katun", ...P, dipesan: x(3, 153), belum_terkirim: x(1, 52) }, { product_id: "b", product_name: "Linen", dipesan: x(2, 61), terkirim: x(0, 0), belum_terkirim: x(2, 61), bagian: [P.bagian[2]] }];
let akar;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const pasang = async (el) => { akar = createRoot(document.body.appendChild(document.createElement("div"))); await act(async () => { akar.render(el); }); };
afterEach(async () => { await act(async () => { akar?.unmount(); }); document.body.innerHTML = ""; });

test("tiga angka, keadaan yang ada isinya saja, dan tiap barang", async () => {
  await pasang(<PosisiPesanan posisi={P} />);
  expect(q("posisi-pesanan-dipesan").textContent).toBe("Dipesan5 roll214 yard"); expect(q("posisi-pesanan-terkirim").textContent).toBe("Terkirim2 roll101 yard"); expect(q("posisi-pesanan-sisa").textContent).toBe("Sisa3 roll113 yard");
  expect([...q("posisi-pesanan-bagian").children].map((li) => li.textContent)).toEqual(["Di jalan 2 roll101 yard", "Siap dimuat 1 roll52 yard", "Disiapkan gudang 2 roll61 yard"]);
  expect(q("posisi-pesanan-barang-a").textContent).toContain("2 dari 3 roll"); expect(q("posisi-pesanan-barang-b").textContent).toContain("0 dari 2 roll");
});

test("roll yang belum diketahui: jumlahnya di depan, bukan '0 roll'; satuan berbeda tidak dijumlahkan", () => {
  expect(sebutPosisi({ roll: null, jumlah: [{ qty: 150, unit: "yard" }] })).toEqual(["150 yard", ""]);
  expect(sebutPosisi({ roll: 3, jumlah: [{ qty: 1200.5, unit: "yard" }, { qty: 20, unit: "kg" }] })).toEqual(["3 roll", "1.200,5 yard + 20 kg"]);
  expect(sebutPosisi({ roll: 0, jumlah: [] })).toEqual(["0 roll", ""]);
});

test("tanda di daftar hanya untuk yang baru sebagian berangkat; di rincian pengiriman selalu, beserta sisanya", async () => {
  await pasang(<><TandaKirim posisi={P} testId="a" /><TandaKirim posisi={{ ...P, belum_terkirim: x(0, 0) }} testId="b" /><TandaKirim posisi={{ ...P, terkirim: x(0, 0) }} testId="c" /><TandaKirim posisi={null} testId="d" /><TandaKirim singkat posisi={P} testId="s" />
    <TandaKirim selalu posisi={P} sebut="Pesanannya: " testId="e" /><Kirimannya posisi={P} testId="k" /></>);
  expect(q("a").textContent).toBe("2 dari 5 roll terkirim"); expect(q("b")).toBeNull(); expect(q("c")).toBeNull(); expect(q("d")).toBeNull(); expect(q("s").textContent).toBe("2 dari 5 roll"); expect(q("s").title).toBe("Di jalan 2 roll, Siap dimuat 1 roll, Disiapkan gudang 2 roll");
  expect(q("e").textContent).toBe("Pesanannya: 2 dari 5 roll terkirim, sisa 3 roll");
  expect(q("k-1").textContent).toContain("Pengiriman ke-1: 2 roll"); expect(q("k-1").textContent).toContain("KSC/SJ-1"); expect(q("k-1").textContent).toContain("Di jalan");
});
