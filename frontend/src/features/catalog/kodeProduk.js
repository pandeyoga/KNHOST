/**
 * KODE (22 Des, Task 3) — pembantu layar kode produk baru `KF-WV26000001-L-ABC-002-A`
 * (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.1–§5.5, R-1/R-11/R-14).
 *
 * Kode artikel (induk) `{PT}-{KAT}{YY}{NNNNNN}-{ASAL}-{SUP}` dibuat SERVER saat induk pertama disimpan; layar hanya
 * mempratinjau (`GET /product-templates/kode-pratinjau`, tidak mengonsumsi nomor) dan tidak pernah mengirim kode ketikan.
 * Kode varian `{artikel}-{WWW}-{GRADE}`: nomor warna urut per artikel (satu nomor per warna, dipakai semua grade
 * warna itu), lalu akhiran grade — SELALU ada, termasuk A (`-A`, `-B`, `-BS`; P-14 pemilik 24 Des 2026). Kode lama
 * tanpa akhiran (dibuat sebelum 24 Des) tetap dibaca grade A oleh server. Pratinjau varian di sini memakai aturan yang
 * sama dengan penyusun server (`kode_produk_service.kode_varian`); nomor pasti saat disimpan.
 */
import axios, { API } from "../../services/apiClient";

/** Kode artikel format baru, juga bentuk tersamarnya untuk peran tanpa hak lihat asal/pemasok (`KF-WV26000001-•-•••`). */
const ARTIKEL_BARU_RE = /^[A-Z]{2}-[A-Z]{2}\d{8}-(?:[LI]|•)-(?:[A-Z0-9]{3}|•••)$/;

/** Induk berkode baru? (induk format lama `KNWVN0012`, `TMP-…` tetap berperilaku lama sampai diganti kodenya). */
export const isIndukKodeBaru = (tpl) => ARTIKEL_BARU_RE.test(String(tpl?.sku_prefix || "").trim());

/** R-14 — induk berkode baru hanya memakai atribut Warna dan Grade. */
export const SUMBU_KODE_BARU = ["color", "grade"];

export const ASAL_PILIHAN = [{ value: "lokal", label: "Lokal (L)" }, { value: "impor", label: "Impor (I)" }];
export const asalLabel = (v) => ({ lokal: "Lokal", impor: "Impor" })[String(v || "").toLowerCase()] || "—";

/** Kode varian: `KF-WV26000001-L-ABC` + 2 + "B" → `KF-WV26000001-L-ABC-002-B`; grade A / kosong → `…-002-A` (P-14). */
export function kodeVarian(artikel, nomor, grade = "A") {
  const g = String(grade || "").trim().toUpperCase() || "A";
  return `${artikel}-${String(nomor).padStart(3, "0")}-${g}`;
}

function nomorDariSku(artikel, sku) {
  const m = String(sku || "").slice(String(artikel || "").length).match(/^-(\d{3})(?:-|$)/);
  return m ? Number(m[1]) : 0;
}

/**
 * Pratinjau kode varian untuk `baris` = `[{ warna: kodePilihanWarna | "", grade: labelGrade }]` (urutan = urutan
 * dibuat). Warna yang sudah punya varian memakai nomornya; warna baru mendapat nomor sesudah nomor terakhir induk
 * (`nomor_warna_terakhir` / nomor varian terbesar), urut kemunculan. Nomor tidak pernah dipakai ulang.
 */
export function pratinjauKodeVarian(template, baris) {
  const artikel = template?.sku_prefix || "";
  const terpakai = new Map();
  let akhir = Number(template?.nomor_warna_terakhir || 0);
  for (const v of template?.variants || []) {
    const n = Number(v.nomor_warna) || nomorDariSku(artikel, v.sku);
    if (!n) continue;
    const k = String(v.variant_options?.color ?? "");
    if (!terpakai.has(k)) terpakai.set(k, n);
    akhir = Math.max(akhir, n);
  }
  return (baris || []).map((b) => {
    const k = String(b.warna ?? "");
    if (!terpakai.has(k)) { akhir += 1; terpakai.set(k, akhir); }
    return kodeVarian(artikel, terpakai.get(k), b.grade || "A");
  });
}

/** Kunci pilihan varian (sama dengan kunci kombinasi server `_kunci_opsi`): `{color: "MRH", grade: "B"}` → teks. */
export const kunciPilihan = (opsi) => JSON.stringify(Object.keys(opsi || {}).sort().map((k) => [k, String(opsi[k])]));

export const kodeApi = {
  /** `{kode, lengkap, kurang: [{bagian, pesan}]}` — tidak mengonsumsi nomor urut. */
  pratinjau: (p) => axios.get(`${API}/product-templates/kode-pratinjau`, { params: p }).then((r) => r.data),
  /** PT yang boleh dioperasikan akun ini (beserta `kode_produk`) + PT aktif. */
  konteksPt: () => axios.get(`${API}/auth/context`).then((r) => r.data),
  /** KODE P-10 — pemasok dari SEMUA PT yang boleh dibaca, SATU baris per identitas (salinan pemasok grup → wakil di buku
   *  PT `pt` bila ada), tiap baris ber-`identitas`. Dipakai pemilih pemasok induk artikel & tautan mitra makloon. */
  pemasokPerIdentitas: (pt) => axios.get(`${API}/suppliers`, { params: { per_identitas: true, pt: pt || "" } })
    .then((r) => (Array.isArray(r.data) ? r.data : r.data?.items || [])),
};

/** Label pilihan pemasok untuk kode produk: "Nama · ABC" (atau "kode singkat belum diisi"). */
export const labelPemasokKode = (s) => `${s.name} · ${s.kode_singkat || "kode singkat belum diisi"}`;

/** Status kunci kode singkat master dari server `{terkunci, contoh, alasan}` → teks alasan ("" = tidak terkunci). */
export const alasanKunci = (k) => (k?.terkunci ? (k.alasan || `Sudah dipakai kode artikel ${k.contoh || ""}.`) : "");

const BENTUK_USAHA = new Set(["PT", "CV", "UD", "PD", "TBK", "TB", "FIRMA", "KOPERASI"]);

/** Usulan kode singkat pemasok (3 huruf/angka) dari nama — hanya usulan; admin yang menetapkan (spec §5.1).
 *  "Sinar Jaya Abadi" → SJA; "ABC Textile" → ABC; "PT Kanda Fabric" → KND. */
export function usulKodeSingkat(nama) {
  const kata = String(nama || "").toUpperCase().replace(/[^A-Z0-9 ]/g, " ").split(/\s+/).filter((w) => w && !BENTUK_USAHA.has(w));
  if (!kata.length) return "";
  if (kata.length >= 3) return kata.slice(0, 3).map((w) => w[0]).join("");
  const huruf = kata.join("");
  const kode = (huruf[0] + huruf.slice(1).replace(/[AEIOU]/g, "") + huruf).slice(0, 3);
  return kode.length === 3 ? kode : "";
}
