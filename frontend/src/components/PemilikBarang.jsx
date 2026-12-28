/**
 * PemilikBarang — isian "Pemilik barang" (PT) untuk formulir yang barangnya belum ada di sistem (barang masuk manual, karung
 * BS, lot manual, kendaraan, kiriman retur). G3-A: di layar gudang bilah atas tidak memilih PT (T-41: untuk semua orang), jadi PT
 * disebut di formulirnya — hanya di sini. Barang yang sudah tercatat tidak perlu: PT-nya diambil dari rollnya.
 *
 *   const pemilik = usePemilikBarang();
 *   <PemilikBarang pemilik={pemilik} testId="bmm-form-pemilik" />       // tidak tampil bagi akun lain
 *   if (pemilik.kurang) return setErr(pemilik.kurang);
 *   axios.post(url, { ...isi, ...pemilik.isian("owner_entity_id") });
 *
 * `hanyaPenugasan` = dokumen di luar gudang (mis. permintaan pembelian): yang ditawarkan hanya PT penugasan akun.
 */
import { useCallback, useState } from "react";
import { useEntityScope } from "../context/EntityScopeContext";
import { allowedEntityIds } from "../services/docEntityRegistry";
import { entityFull } from "../utils/entityLabel";
import KNSelect from "./KNSelect";

export function usePemilikBarang({ hanyaPenugasan = false } = {}) {
  const { lingkupGudang, saringPt, entities } = useEntityScope();
  const [pilihan, setNilai] = useState(null);
  const nilai = pilihan ?? saringPt ?? "";   // T-41 — awalnya PT yang sedang disaring di layar gudang; tetap terlihat dan bisa diganti
  const opsi = (entities || []).filter((e) => e?.id && e.id !== "all" && e.status !== "archived" && !e.write_locked
    && (!hanyaPenugasan || allowedEntityIds().includes(e.id)));
  const tampil = Boolean(lingkupGudang) && opsi.length > 1;
  const isian = useCallback((kunci = "owner_entity_id") => (tampil && nilai ? { [kunci]: nilai } : {}), [tampil, nilai]);
  return { tampil, opsi, nilai, setNilai, isian, kurang: tampil && !nilai ? "Pilih dulu barang ini milik PT mana." : "" };
}

export default function PemilikBarang({ pemilik, label = "Pemilik barang", testId = "pemilik-barang", className = "", labelClassName = "field-label",
  selectClassName = "field" }) {
  if (!pemilik?.tampil) return null;
  return (
    <label className={className}>
      <span className={labelClassName}>{label} <span className="req">*</span></span>
      <KNSelect data-testid={testId} className={selectClassName} value={pemilik.nilai} placeholder="Pilih PT"
        options={pemilik.opsi.map((e) => ({ value: e.id, label: entityFull(e) }))} onValueChange={(v) => pemilik.setNilai(v || "")} />
    </label>
  );
}
