// U-18 — satu perangkat grafik: angka ikut di keterangan, tabel selalu ada, nominal tersamar tidak digambar sebagai nol.
import { act } from "react";
import { createRoot } from "react-dom/client";
import Grafik, { GrafikPorsi, KotakTip } from "../Grafik";

let mockKlik = null;
jest.mock("recharts", () => {
  const Kosong = () => null;
  const Wadah = ({ children }) => <div>{children}</div>;
  const ComposedChart = ({ children, onClick, layout }) => { mockKlik = onClick; return <div data-testid="kanvas" data-arah={layout}>{children}</div>; };
  const Bentuk = (nama) => ({ dataKey, strokeDasharray, children }) => (
    <i data-testid={`${nama}-${dataKey}`} data-putus={strokeDasharray || ""}>{children}</i>);
  return { ResponsiveContainer: Wadah, ComposedChart, PieChart: Wadah, Pie: Wadah, Bar: Bentuk("batang"), Line: Bentuk("garis"), Area: Bentuk("luas"),
    Cell: ({ fill }) => <b data-warna={fill} />, LabelList: Kosong, XAxis: Kosong, YAxis: Kosong, CartesianGrid: Kosong, Tooltip: Kosong,
    ReferenceLine: ({ label }) => <u data-testid="garis-acuan">{label?.value || "nol"}</u> };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let pasangan = [];
afterEach(() => { pasangan.forEach((p) => { act(() => p.root.unmount()); p.host.remove(); }); pasangan = []; });
function pasang(el) {
  const host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host); pasangan.push({ host, root });
  act(() => { root.render(el); });
  return host;
}
const q = (h, id) => h.querySelector(`[data-testid="${id}"]`);
const DATA = [{ label: "Jan", masuk: 1000000, hasil: 400000 }, { label: "Feb", masuk: 2000000, hasil: -100000 }];
const SERI = [{ key: "masuk", nama: "Pendapatan", ringkas: "jumlah" }, { key: "hasil", nama: "Laba bersih", jenis: "garis", ringkas: "akhir" }];

test("keterangan membawa jumlah dan nilai akhir; batang dan garis di satu kanvas; garis nol bila ada yang negatif", () => {
  const h = pasang(<Grafik data={DATA} seri={SERI} />);
  const ket = h.querySelector(".kn-grafik-ket").textContent;
  expect(ket).toMatch(/Pendapatan\s*Rp\s*3\.000\.000/);
  expect(ket).toMatch(/Laba bersih.*100\.000/);
  expect(q(h, "batang-masuk")).not.toBeNull();
  expect(q(h, "garis-hasil")).not.toBeNull();
  expect(q(h, "garis-acuan").textContent).toBe("nol");
});

test("Lihat tabel menampilkan angka yang sama, lalu kembali ke grafik", () => {
  const h = pasang(<Grafik data={DATA} seri={SERI} judulKolom="Bulan" />);
  act(() => { q(h, "grafik-tabel").click(); });
  expect(q(h, "kanvas")).toBeNull();
  const t = q(h, "grafik-isi-tabel").textContent;
  expect(t).toContain("Bulan"); expect(t).toContain("Feb"); expect(t).toMatch(/2\.000\.000/);
  act(() => { q(h, "grafik-tabel").click(); });
  expect(q(h, "kanvas")).not.toBeNull();
});

test("nominal tersamar dan data kosong tidak digambar sebagai nol", () => {
  const samar = pasang(<Grafik data={[{ label: "Jan", masuk: "••••" }]} seri={[SERI[0]]} />);
  expect(q(samar, "kanvas")).toBeNull();
  expect(q(samar, "grafik-tersamar").textContent).toMatch(/tersembunyi/);
  const nol = pasang(<Grafik data={[{ label: "Jan", masuk: 0 }]} seri={[SERI[0]]} kosong="Belum ada penjualan." />);
  expect(q(nol, "grafik-kosong").textContent).toBe("Belum ada penjualan.");
  const porsi = pasang(<GrafikPorsi data={[{ label: "A", value: "••••" }]} />);
  expect(q(porsi, "grafik-porsi-tersamar")).not.toBeNull();
});

test("bentuk datar, warna per batang, garis target, dan klik memberi baris aslinya", () => {
  const klik = jest.fn();
  const h = pasang(<Grafik data={DATA} seri={[{ key: "hasil", nama: "Hasil" }]} bentuk="datar" warnaButir={(r) => (r.hasil < 0 ? "merah" : "biru")}
    batas={{ nilai: 5, nama: "Target" }} format={(v) => `${v}`} onKlik={klik} />);
  expect(q(h, "kanvas").dataset.arah).toBe("vertical");
  expect([...h.querySelectorAll("[data-warna]")].map((e) => e.dataset.warna)).toEqual(["biru", "merah"]);
  expect(h.textContent).toContain("Target 5");
  act(() => { mockKlik({ activeTooltipIndex: "1" }); });
  expect(klik).toHaveBeenCalledWith(DATA[1], 1);
});

test("kotak tooltip menulis nama dan angka tiap seri; nilai yang tidak ada dilewati", () => {
  const seri = [{ key: "a", nama: "Masuk", warna: "#000" }, { key: "b", nama: "Keluar", warna: "#000" }];
  const h = pasang(<KotakTip active payload={[{ payload: { label: "Mar", a: 10, b: null } }]} seri={seri} format={(v) => `${v} kali`} judul={(r) => r.label} />);
  expect(h.textContent).toContain("Mar"); expect(h.textContent).toContain("Masuk10 kali"); expect(h.textContent).not.toContain("Keluar");
});
