// KODE Task 7 (P-12) — label roll peramban 58×40: grade hanya lewat akhiran kode. "Grade A" tidak pernah ditulis; grade
// non-A hanya bila kode produk tidak membawanya (kode lama tanpa grade, atau kode yang membawa grade lain).
import { gradeTertulis, printInboundRollLabels } from "../rollLabels";

const ambilHtml = async (task, rolls) => {
  let html = "";
  const w = { document: { open() {}, write(h) { html += h; }, close() {} } };
  const asli = window.open;
  window.open = () => w;
  try { await printInboundRollLabels(task, rolls); } finally { window.open = asli; }
  return html;
};

test("gradeTertulis = aturan server (grade_tertulis)", () => {
  expect(gradeTertulis({ grade: "A", sku: "KNLAMA-01" })).toBe("");
  expect(gradeTertulis({ grade: "", sku: "KNLAMA-01" })).toBe("");
  expect(gradeTertulis({ grade: "B", sku: "KF-WV26000001-L-ABC-002-B" })).toBe("");
  expect(gradeTertulis({ grade: "BS", sku: "KF-WV26000001-L-ABC-002-BS" })).toBe("");
  expect(gradeTertulis({ grade: "B", sku: "KF-WV26000001-L-ABC-002" })).toBe("B");      // kode membawa A
  expect(gradeTertulis({ grade: "B", sku: "KNLAMA-01" })).toBe("B");                    // kode tanpa grade
  expect(gradeTertulis({ grade: "B", sku: "KNLAMA-MERAH-B", grade_kode: "B" })).toBe("");  // varian lama bersumbu grade
  expect(gradeTertulis({ grade: "B", sku: "KF-WV26000001-L-ABC-002-B", grade_kode: "" })).toBe("B");
});

test("label: kode tercetak, tanpa Grade bila kode membawa grade; Grade non-A untuk kode tanpa grade", async () => {
  const html = await ambilHtml({ product_name: "Katun", warehouse_id: "wh1" }, [
    { roll_no: "R-1", length: 25.5, unit: "yard", grade: "B", lot: "L1", sku: "KF-WV26000001-L-ABC-002-B" },
    { roll_no: "R-2", length: 10, unit: "yard", grade: "A", lot: "L1", sku: "KF-WV26000001-L-ABC-002" },
    { roll_no: "R-3", length: 12, unit: "yard", grade: "B", lot: "L1", sku: "KNLAMA-01" }]);
  const hal = html.split("<section>").slice(1);
  expect(hal[0]).toContain("KF-WV26000001-L-ABC-002-B");
  expect(hal[0]).not.toContain("Grade");
  expect(hal[1]).toContain('<span class="b">10 yard</span></div>');
  expect(hal[1]).not.toContain("Grade");
  expect(hal[2]).toContain("· Grade B");
});

test("pemilik 22 Des — asal (LOKAL/IMPOR) tidak dicetak di label peramban (kode baru membawa asal)", async () => {
  const html = await ambilHtml({ product_name: "Katun", warehouse_id: "wh1" }, [
    { roll_no: "R-1", length: 25.5, unit: "yard", grade: "A", lot: "L1", sku: "KF-WV26000001-L-ABC-002", origin: "lokal" },
    { roll_no: "R-2", length: 10, unit: "yard", grade: "B", lot: "L1", sku: "KF-WV26000001-I-ABC-002-B", origin: "impor" }]);
  expect(html).toContain("KF-WV26000001-L-ABC-002");
  expect(html).not.toMatch(/LOKAL|IMPOR/i);
});

test("pemilik 22 Des — kode baru dicetak utuh tanpa kode lama", async () => {
  const html = await ambilHtml({ product_name: "Katun", warehouse_id: "wh1" }, [
    { roll_no: "R-1", length: 25.5, unit: "yard", grade: "B", lot: "L1", sku: "KF-WV26000001-L-ABC-002-B",
      legacy_sku: "WP9999", origin: "lokal" }]);
  expect(html).toContain("KF-WV26000001-L-ABC-002-B");
  expect(html).not.toContain("WP9999");
  expect(html).not.toContain("Grade");
});

test("label yang ditempel di kain tidak pernah memuat kode sistem: gudang tanpa nama dilewati, barang tanpa nama disebut", async () => {
  const html = await ambilHtml({ product_id: "prd_9f2c", warehouse_id: "wh_ba26a6c240bc", po_number: "KSC/PO-1" }, [{ roll_no: "R-1", length: 10, unit: "yard", grade: "A", lot: "L1" }]);
  expect(html).not.toMatch(/wh_|prd_/); expect(html).toContain("Barang tanpa nama"); expect(html).toMatch(/<div class="small">KSC\/PO-1 · \d/);
  expect(await ambilHtml({ product_name: "Katun", warehouse_name: "Gudang Woven" }, [{ roll_no: "R-1", length: 10, unit: "yard", lot: "L1" }])).toContain('<div class="small">Gudang Woven · ');
});
