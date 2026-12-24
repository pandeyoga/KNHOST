// G1-C — tombol Unduh mengikuti saringan layar: tidak ada layar yang mengirim `filters: []` (diam-diam mengunduh semua),
// dan nama saringan server ikut terkirim apa adanya.
import fs from "fs";
import path from "path";
import { buildExportSpec, sortFromParam } from "../exportSpec";

const SRC = path.resolve(__dirname, "../..");
function berkas(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return e.name === "__tests__" || e.name === "node_modules" ? [] : berkas(p);
    return /\.jsx?$/.test(e.name) ? [p] : [];
  });
}

test("tidak ada tombol Unduh dengan saringan kosong yang ditulis tetap", () => {
  const salah = berkas(SRC).filter((p) => /dataset[:=][^\n]*filters(:|=\{)\s*\[\s*\]/.test(fs.readFileSync(p, "utf8")));
  expect(salah.map((p) => path.relative(SRC, p))).toEqual([]);
});

test("saringan layar & urutan server menjadi spesifikasi berkas", () => {
  expect(sortFromParam("-created_at")).toEqual([{ key: "created_at", dir: "desc" }]);
  expect(sortFromParam("customer_name")).toEqual([{ key: "customer_name", dir: "asc" }]);
  expect(sortFromParam("")).toEqual([]);
  expect(buildExportSpec({ dataset: "sales_orders", screenFilter: "penjualan_saya:keep" }).screen_filter).toBe("penjualan_saya:keep");
  expect(buildExportSpec({ dataset: "sales_orders", screenFilter: "" })).not.toHaveProperty("screen_filter");
});
