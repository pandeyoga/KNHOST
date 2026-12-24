// Penyusun baris Laba Rugi & Neraca (murni, tanpa layar) — dipakai FinancialStatementsView, diuji langsung.
import { formatPct } from "../../utils/formatters";

const barisAkun = (awalan) => (ln) => ({ id: `${awalan}-${ln.code || ln.name}`, kode: ln.code, nama: ln.name, jenis: "akun", nilai: Number(ln.amount || 0) });

/** G7-L5 — urutan Laba Rugi yang dibaca orang: Pendapatan → HPP → Laba Kotor → Beban → Laba Bersih. */
export function barisLabaRugi(data) {
  if (!data) return [];
  const bagian = Object.fromEntries((data.sections || []).map((s) => [s.key, s]));
  const isi = (key) => {
    const s = bagian[key];
    if (!s) return [];
    const lines = (s.lines || []).map(barisAkun(key));
    return [
      ...(lines.length ? lines : [{ id: `${key}-kosong`, nama: "Tidak ada mutasi pada periode ini.", jenis: "akun", nilai: 0 }]),
      { id: `${key}-jumlah`, nama: s.label, jenis: "jumlah", nilai: Number(s.total || 0), testId: `fs-pl-section-${key}`, nilaiId: `fs-pl-section-${key}-total` },
    ];
  };
  const lain = (data.sections || []).map((s) => s.key).filter((k) => !["revenue", "cogs", "opex"].includes(k));
  return [
    ...isi("revenue"), ...isi("cogs"),
    { id: "laba-kotor", nama: "Laba Kotor", catatan: `Marjin ${formatPct(Number(data.gross_margin || 0))}`, jenis: "akhir", nilai: Number(data.gross_profit || 0), testId: "fs-pl-laba-kotor" },
    ...isi("opex"), ...lain.flatMap(isi),
    { id: "laba-bersih", nama: Number(data.net_income || 0) < 0 ? "Rugi Bersih" : "Laba Bersih", catatan: `Marjin ${formatPct(Number(data.net_margin || 0))}`,
      jenis: "akhir", nilai: Number(data.net_income || 0), testId: "fs-pl-laba-bersih" },
  ];
}

/** Neraca: Aset, Kewajiban, Ekuitas; tiap kelompok ditutup jumlahnya. Kolom pembanding hanya terisi bila dibandingkan. */
export function barisNeraca(data) {
  if (!data) return [];
  const cmp = data.compare || {};
  const akun = (awalan) => (ln) => ({ ...barisAkun(awalan)(ln), banding: Number(ln.compare_amount || 0), selisih: Number(ln.delta || 0),
    testId: ln.code ? `fs-bs-line-${ln.code}` : undefined });
  const jumlah = (id, nama, nilai, banding, testId) => ({ id, nama, jenis: "akhir", nilai: Number(nilai || 0), banding: Number(banding || 0),
    selisih: Number(nilai || 0) - Number(banding || 0), nilaiId: testId });
  const kelompok = (awalan, sections) => (sections || []).flatMap((s) => [
    ...(s.lines || []).map(akun(`${awalan}-${s.key}`)),
    { id: `${awalan}-${s.key}-jumlah`, nama: s.label, jenis: "jumlah", nilai: Number(s.total || 0), banding: Number(s.compare_total || 0), selisih: Number(s.delta || 0) },
  ]);
  const wajib = data.liabilities?.sections || [];
  const eq = data.equity || {};
  return [
    { id: "g-aset", nama: "Aset", jenis: "judul" }, ...kelompok("a", data.assets?.sections),
    jumlah("t-aset", "Total Aset", data.assets_total, cmp.assets_total, "fs-bs-total-assets"),
    { id: "g-wajib", nama: "Kewajiban", jenis: "judul" },
    ...(wajib.length ? kelompok("l", wajib) : [{ id: "l-kosong", nama: "Tidak ada kewajiban.", jenis: "akun", nilai: 0, banding: 0, selisih: 0 }]),
    jumlah("t-wajib", "Total Kewajiban", data.liabilities_total, cmp.liabilities_total, "fs-bs-total-liab"),
    { id: "g-ekuitas", nama: "Ekuitas", jenis: "judul" }, ...(eq.lines || []).map(akun("e")),
    { id: "e-berjalan", nama: "Laba Tahun Berjalan", jenis: "akun", nilai: Number(eq.current_earnings || 0), banding: Number(eq.compare_current_earnings || 0),
      selisih: Number(eq.current_earnings || 0) - Number(eq.compare_current_earnings || 0) },
    jumlah("t-ekuitas", "Total Ekuitas", data.equity_total, cmp.equity_total, "fs-bs-total-equity"),
    jumlah("t-semua", `Total Kewajiban + Ekuitas${data.balanced ? "" : " (tidak seimbang)"}`, data.liabilities_equity_total, cmp.liabilities_equity_total, "fs-bs-total-liab-equity"),
  ];
}

/** FE-12 — hanya `true` dari hasil yang sudah dimuat boleh tampil "Seimbang"; `false` = Tidak Seimbang;
 *  memuat / gagal / tidak diketahui punya tampilan netral sendiri (bukan kesimpulan akuntansi). */
export function statusNeraca({ balanced, loading = false } = {}) {
  if (loading) return { keadaan: "loading", teks: "Memuat…" };
  if (balanced === true) return { keadaan: "ok", teks: "Seimbang", warna: "var(--kn-success-text)" };
  if (balanced === false) return { keadaan: "bad", teks: "Tidak Seimbang", warna: "var(--kn-danger-text)" };
  return { keadaan: "unknown", teks: "Belum diketahui" };
}
