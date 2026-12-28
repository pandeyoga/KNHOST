/**
 * useMenuGudang — menu Gudang & Logistik bekerja menurut GUDANG untuk semua orang (T-41, kata pemilik 28 Des: "gudang kan tidak
 * per entitas").
 *
 * Selama layar gudang terbuka: bilah atas menampilkan gudang (bukan PT), isinya barang semua PT yang boleh dilihat akun ini, dan PT
 * pemilik menjadi saringan di bilah tabel (`components/SaringanPt`), bawaannya "Semua PT". Server mengenalinya dari kepala
 * `X-Lingkup-Kerja` (`backend/services/lingkup_gudang.py`); pagar PT dan izinnya tetap di server.
 *
 * Keluar dari menu itu → PT yang dipilih sebelumnya kembali berlaku dan saringannya dikosongkan, supaya gudang tidak pernah tampak
 * kosong karena saringan yang terlupa. PT terarsip tetap dibaca menurut PT-nya.
 *
 * Kepala permintaan dipasang saat render (seperti `usePilihanPt`), jadi permintaan pertama layar anak sudah benar.
 */
import { useRef, useState } from "react";
import { setActiveEntity, setLingkupKerja } from "../services/apiClient";
import { tinggalkan } from "../utils/penjagaIsian";

export default function useMenuGudang(pt, layarGudang) {
  const aktif = Boolean(layarGudang) && !pt.archivedActive;
  const [saring, setSaring] = useState("");
  const boleh = pt.lingkupGudang ? pt.entities.map((e) => e.id) : pt.entityContext?.allowed_entity_ids || pt.entities.map((e) => e.id);
  const saringPt = aktif && boleh.includes(saring) ? saring : "";
  if (!aktif && saring) setSaring("");
  const satuPt = !pt.lingkupGudang && boleh.length === 1 ? boleh[0] : "";
  const selectedEntity = aktif ? saringPt || satuPt || "all" : pt.selectedEntity;

  const kepala = aktif ? `gudang${saringPt ? `:${saringPt}` : ""}` : "";
  const terpasang = useRef("");
  const kunci = `${kepala}|${selectedEntity}`;
  if (terpasang.current !== kunci) {
    terpasang.current = kunci;
    setActiveEntity?.(selectedEntity || "all");
    setLingkupKerja?.(kepala);
  }
  if (!aktif) return { ...pt, menuGudang: false, saringPt: "", kunciLayar: pt.selectedEntity };
  return {
    ...pt, selectedEntity, menuGudang: true, saringPt, kunciLayar: "gudang",
    lingkupGudang: true, canSwitchEntity: false, groupScope: false,
    switcherEntities: pt.entities.filter((e) => boleh.includes(e.id)),
    onSelectEntity: (id) => tinggalkan(() => setSaring(id === "all" ? "" : id)),   // "pilih PT" di layar gudang = saringan PT pemilik
  };
}
