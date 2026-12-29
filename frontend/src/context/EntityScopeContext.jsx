/**
 * EntityScopeContext (FASE E-3 · user story 7) — konteks badan usaha aktif untuk
 * SELURUH layar, tanpa harus menurunkan prop lewat 50 komponen.
 *
 * Dipakai untuk satu pertanyaan yang muncul di mana-mana:
 *   "Boleh saya menyimpan sesuatu sekarang?"
 *
 * Jawabannya TIDAK bila pengguna sedang di mode "Semua Entitas" (gabungan),
 * karena sistem tidak tahu buku badan usaha mana yang harus menerima dokumennya.
 * Server menegakkan aturan yang sama di `entity_write_guard.py` — layar hanya
 * membuatnya terlihat lebih awal (tombol mati + alasannya di tooltip).
 */
import { createContext, useContext, useMemo } from "react";

import { canWriteInScope, WRITE_BLOCK_HINT } from "../utils/writeScope";

const EntityScopeContext = createContext({
  selectedEntity: "all",
  entities: [],
  canWrite: true,
  writeBlockHint: "",
  pickEntity: () => {},
  lingkupGudang: false,
  menuGudang: false,
  saringPt: "",
  gudangIds: null,
  gudangTunggal: "",
  pilihGudang: null,
  lokasiHp: null,
});

export function EntityScopeProvider({ selectedEntity, entities, canSwitch, lingkupGudang = false, menuGudang = false, saringPt = "", gudangIds = null, pickEntity, pilihGudang = null, lokasiHp = null, children }) {
  const value = useMemo(() => {
    // Pengguna yang terkunci di satu badan usaha tidak pernah berada di mode
    // gabungan — jangan pernah mematikan tombolnya karena alasan ini.
    // G3-A — akun yang bekerja per gudang juga tidak: PT dokumennya diambil dari barang atau dokumen sumbernya.
    const canWrite = canSwitch === false || lingkupGudang ? true : canWriteInScope(selectedEntity);
    return {
      selectedEntity: selectedEntity || "all",
      entities: entities || [],
      canWrite,
      writeBlockHint: canWrite ? "" : WRITE_BLOCK_HINT,
      pickEntity: pickEntity || (() => {}),
      lingkupGudang: Boolean(lingkupGudang),
      menuGudang: Boolean(menuGudang),   // T-41 — layar di menu Gudang & Logistik (`hooks/useMenuGudang.js`)
      saringPt: saringPt || "",
      gudangIds: menuGudang ? gudangIds : null,   // gudang yang dilihat menurut bilah atas (null = semua)
      gudangTunggal: menuGudang && gudangIds?.length === 1 ? gudangIds[0] : "",
      pilihGudang: menuGudang && pilihGudang ? (id) => pilihGudang(`wh:${id}`) : null,   // sama dengan memilihnya di bilah atas
      lokasiHp,      // pilihan gudang di kepala HP (`{ nilai, pilih }`), supaya tombol Saring memakai pilihan yang sama
    };
  }, [selectedEntity, entities, canSwitch, lingkupGudang, menuGudang, saringPt, gudangIds, pickEntity, pilihGudang, lokasiHp]);

  return (
    <EntityScopeContext.Provider value={value}>{children}</EntityScopeContext.Provider>
  );
}

export const useEntityScope = () => useContext(EntityScopeContext);

export default EntityScopeContext;
