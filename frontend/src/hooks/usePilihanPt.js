/**
 * usePilihanPt — PT yang sedang dilihat + konteks PT akun ini (dulu ditulis langsung di `App.js`).
 *
 * Dua cara kerja:
 *  1. **Per PT** (penjualan, keuangan, …): pengguna memilih satu PT atau "Semua PT" di bilah atas; pilihan disimpan.
 *  2. **Per gudang** (G3-A, sifat peran "Lingkup kerja: Gudang" → `entity_context.lingkup_gudang` dari server): tidak ada
 *     pilihan PT. Semua PT di gudangnya tampil, dan PT sebuah dokumen diambil server dari barang atau dokumennya. Karena
 *     itu `selectedEntity` selalu "all" dan tombol buat/simpan TIDAK terkunci (`EntityScopeProvider lingkupGudang`).
 *
 * Header `X-Entity-Id` dipasang saat render (seperti cakupan lokasi) supaya permintaan pertama layar anak sudah benar.
 */
import { useRef, useState } from "react";
import { setActiveEntity } from "../services/apiClient";
import { tinggalkan } from "../utils/penjagaIsian";
import { isGroupScope } from "../utils/writeScope";

export default function usePilihanPt({ onGanti } = {}) {
  const [entities, setEntities] = useState([]);
  const [entityContext, setEntityContext] = useState(() => JSON.parse(localStorage.getItem("kn_entity_ctx") || "null"));
  const [pilihan, setSelectedEntity] = useState(() => localStorage.getItem("kn_entity") || "all");
  const lingkupGudang = Boolean(entityContext?.lingkup_gudang);
  const selectedEntity = lingkupGudang ? "all" : pilihan;

  const terpasang = useRef(undefined);
  if (terpasang.current !== selectedEntity) { terpasang.current = selectedEntity; setActiveEntity?.(selectedEntity || "all"); }

  const onSelectEntity = (id) => { if (!lingkupGudang) tinggalkan(() => gantiPt(id)); };   // isian yang belum disimpan milik PT lama
  const gantiPt = (id) => {
    if (id !== selectedEntity) onGanti?.();
    setSelectedEntity(id);
    localStorage.setItem("kn_entity", id);
    terpasang.current = id;
    setActiveEntity(id);  // sinkron header X-Entity-Id sebelum view anak re-fetch
  };

  // Akun lintas PT melihat semua PT-nya; akun satu PT terkunci; akun gudang tidak memilih PT sama sekali.
  const canSwitchEntity = !lingkupGudang && (entityContext ? entityContext.can_switch_entity !== false : entities.length > 1);
  const allowedEntityIds = entityContext?.allowed_entity_ids || entities.map((e) => e.id);
  const switcherEntities = canSwitchEntity || lingkupGudang ? entities : entities.filter((e) => allowedEntityIds.includes(e.id));
  const archivedEntities = entityContext?.archived_entities || [];
  return {
    entities, setEntities, entityContext, setEntityContext, selectedEntity, setSelectedEntity, onSelectEntity,
    lingkupGudang, canSwitchEntity, switcherEntities, archivedEntities,
    // FASE E-3 (user story 7) — mode "Semua PT" = hanya lihat; tidak berlaku bagi akun gudang.
    groupScope: isGroupScope(selectedEntity) && canSwitchEntity,
    archivedActive: archivedEntities.find((e) => e.id === selectedEntity),
  };
}
