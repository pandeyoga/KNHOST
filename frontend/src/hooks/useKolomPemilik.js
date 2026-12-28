/**
 * useKolomPemilik — kolom "Pemilik" (PT pemilik barang) di semua tabel menu Gudang & Logistik (T-41: PT pemilik menjadi kolom dan
 * saringan). Dipakai `components/ResponsiveTable`, jadi tidak ada layar gudang yang lupa menampilkannya:
 *   * tabelnya sudah punya kolom PT → kolom itu diutamakan supaya tidak dilipat saat tempatnya sempit;
 *   * belum punya, tetapi barisnya memuat PT-nya → kolomnya ditambahkan sebelum Status.
 * Di luar menu gudang dan untuk akun satu PT tabelnya tidak berubah.
 */
import { useMemo } from "react";
import { useEntityScope } from "../context/EntityScopeContext";
import { entityShortById } from "../utils/entityLabel";

const KUNCI = new Set(["pemilik", "owner", "owner_entity_name", "owner_entity_id", "entity_id", "entity_name", "entity", "pt", "work_entity_id"]);
const punyaPt = (c) => KUNCI.has(c.key) || c.header === "Pemilik" || c.header === "PT";
const ptBaris = (r) => r?.owner_entity_id || r?.work_entity_id || r?.entity_id || "";

export default function useKolomPemilik(columns, rows) {
  const { menuGudang, entities } = useEntityScope() || {};
  return useMemo(() => {
    const kolom = (columns || []).filter(Boolean);
    const pts = (entities || []).filter((e) => e?.id && e.id !== "all");
    if (!menuGudang || pts.length < 2 || !kolom.length) return kolom;
    if (kolom.some(punyaPt)) return kolom.map((c) => (punyaPt(c) ? { ...c, priority: Math.min(c.priority ?? 1, 1) } : c));
    if (!(rows || []).some((r) => pts.some((e) => e.id === ptBaris(r)))) return kolom;
    const baru = { key: "pemilik", header: "Pemilik", mobile: "field", priority: 1, lebar: 130,
      render: (r) => (ptBaris(r) ? entityShortById(entities, ptBaris(r), r.owner_entity_name || r.entity_name || "") || null : null) };
    const status = kolom.findIndex((c) => c.key === "status" || c.header === "Status");
    const di = status > 0 ? status : kolom.length;
    return [...kolom.slice(0, di), baru, ...kolom.slice(di)];
  }, [columns, rows, menuGudang, entities]);
}
