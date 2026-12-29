/**
 * useKolomMenuGudang — kolom tabel di menu Gudang & Logistik mengikuti gudang yang dilihat (T-41). Dipakai `components/ResponsiveTable`,
 * jadi satu aturan untuk semua layar gudang:
 *   * PEMILIK (PT) selalu ada: yang belum punya ditambahkan sebelum Status. Bila tabelnya tidak muat, ia yang dilipat lebih dulu, dan di kartu HP
 *     ditulis paling akhir: orang gudang lebih dulu perlu pelanggan, jumlah, dan letaknya (GUDANG-2);
 *   * GUDANG hilang bila bilah atas sudah menunjuk satu gudang (isinya sama di semua baris). Lebih dari satu gudang: nama gudang dan
 *     lokasinya ditulis dua baris, tidak dipotong. Kolom judul baris (rincian per gudang) tidak diubah;
 *   * SKU tidak dipotong dan tidak dilipat: orang gudang mencocokkannya dengan label.
 * Di luar menu gudang tabelnya tidak berubah.
 */
import { createElement as h, useMemo } from "react";
import { useEntityScope } from "../context/EntityScopeContext";
import { entityShortById } from "../utils/entityLabel";

const PEMILIK_AKHIR = 900;   // di bawah semua kolom lain, di atas kolom yang memang disembunyikan di HP
const KUNCI_PT = new Set(["pemilik", "owner", "owner_entity_name", "owner_entity_id", "entity_id", "entity_name", "entity", "pt", "work_entity_id"]);
const KUNCI_GUDANG = new Set(["warehouse_name", "warehouse", "gudang", "warehouse_id"]);
const kolomPt = (c) => KUNCI_PT.has(c.key) || c.header === "Pemilik" || c.header === "PT";
const kolomGudang = (c, i) => i > 0 && c.mobile !== "title" && KUNCI_GUDANG.has(c.key) && c.header === "Gudang";
const kolomSku = (c) => c.key === "sku" && (c.header === "SKU" || c.header === "Kode");
const ptBaris = (r) => r?.owner_entity_id || r?.work_entity_id || r?.entity_id || "";

/** "Rancamalang · Gudang Woven" → "Woven" (kepala kolomnya sudah "Gudang"), lalu lokasinya di baris kedua. */
export function NamaGudang({ nama }) {
  const [lokasi, ...sisa] = String(nama || "").split(" · ");
  if (!sisa.length) return h("span", { title: nama }, lokasi || "—");
  return h("span", { title: nama }, sisa.join(" · ").replace(/^Gudang /, ""), h("span", { className: "block text-fs-12 text-kn-text-2" }, lokasi));
}

/** Nama gudang dilihat dari gudang lain (`acuan`): lokasi yang sama tidak diulang, "Rancamalang · Gudang Woven" → "Gudang Woven". */
export function gudangDekat(nama, acuan) {
  const [lokasi, ...sisa] = String(nama || "").split(" · ");
  return sisa.length && String(acuan || "").split(" · ")[0] === lokasi ? sisa.join(" · ") : nama || "";
}

export default function useKolomMenuGudang(columns, rows, tambahPemilik = true) {
  const { menuGudang, gudangTunggal, entities } = useEntityScope() || {};
  return useMemo(() => {
    let kolom = (columns || []).filter(Boolean);
    if (!menuGudang || !kolom.length) return kolom;
    kolom = kolom.filter((c, i) => !(gudangTunggal && kolomGudang(c, i))).map((c, i) => {
      if (kolomSku(c)) return { ...c, lebar: undefined, className: `${c.className || ""} rt-utuh`.trim(), tetap: true };
      if (c.wrap && c.mobile === "title") return { ...c, className: `${c.className || ""} rt-nama`.trim() };   // nama barang tidak terjepit kolom lain
      if (!kolomGudang(c, i)) return c;
      return { ...c, wrap: true, lebar: 190, className: `${c.className || ""} rt-gudang`.trim(), render: (r, n) => {
        const isi = [r?.warehouse_name, r?.gudang].find((x) => typeof x === "string" && x) || (c.render ? c.render(r, n) : r?.[c.key]);
        return typeof isi === "string" && isi ? h(NamaGudang, { nama: isi }) : isi;
      } };
    });
    const pts = (entities || []).filter((e) => e?.id && e.id !== "all");
    if (pts.length < 2) return kolom;
    if (kolom.some(kolomPt)) return kolom.map((c) => (kolomPt(c) ? { ...c, priority: PEMILIK_AKHIR, tetap: false, diKartu: true, mobile: c.mobile === "badge" ? "field" : c.mobile } : c));
    if (!tambahPemilik || !(rows || []).some((r) => pts.some((e) => e.id === ptBaris(r)))) return kolom;
    const baru = { key: "pemilik", header: "Pemilik", mobile: "field", priority: PEMILIK_AKHIR, diKartu: true, lebar: 130,
      render: (r) => (r.gudang_bersama ? "Gudang bersama" : ptBaris(r) ? entityShortById(entities, ptBaris(r), r.owner_entity_name || r.entity_name || "") || null : null) };
    const status = kolom.findIndex((c) => c.key === "status" || c.header === "Status");
    const di = status > 0 ? status : kolom.length;
    return [...kolom.slice(0, di), baru, ...kolom.slice(di)];
  }, [columns, rows, menuGudang, gudangTunggal, entities, tambahPemilik]);
}
