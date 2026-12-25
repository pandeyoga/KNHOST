/**
 * StockOpnameTab — tab "Opname" di Operasi Gudang (fase 3 · P5, D-15).
 *
 * KENAPA ADA: dulu ada DUA alur stock opname — sesi hitung fisik di sini (mengubah stok lewat persetujuan
 * manajer) dan tab "Stock Opname (RFID)" di Lokasi RFID (sapu handheld, laporan saja). Petugas tidak tahu
 * mana yang "resmi". Kini satu tempat dengan dua METODE:
 *  · "Hitung fisik" (`CycleCount`) — satu-satunya jalan yang MENGUBAH stok (sesudah disetujui);
 *  · "Sapu RFID" (`rfid/CycleCountPanel`) — laporan akurasi saja, stok TIDAK diubah. Hanya untuk peran yang
 *    dulu bisa membuka menu RFID (`canOpen("cs-rfid-lokasi")`: admin, warehouse, + `hidden_views` peran
 *    kustom dipatuhi lewat SSOT menu) — tidak ada peran yang mendapat akses baru.
 * Lokasi RFID kini hanya menautkan ke sini (`operations` {tab:"cycle", method:"rfid", warehouse}).
 * PREP-B — metode ketiga "Pendaftaran awal" (opname awal RFID, KEPUTUSAN_GATE_RFID §8): daftar ulang stok gedung dari
 * fisik. Untuk pemegang `inventory.cycle_count` (penyetuju juga); peran tanpa menu RFID melihat baris pilihan sendiri
 * (Hitung fisik · Pendaftaran awal) supaya metode Sapu RFID tetap tertutup bagi mereka.
 */
import Button from "../../components/Button";
import { useAppNav } from "../../context/AppNavContext";
import CycleCount from "../inventory/CycleCount";
import CycleCountPanel from "../rfid/CycleCountPanel";
import InitialRegistration from "../inventory/registration/InitialRegistration";
import { canCurrent, roleIs } from "../../config/roles";

export default function StockOpnameTab({
  method = "count", onMethodChange, warehouseId = "", onWarehouseChange, warehouses = [],
  selectedEntity, cycleKey, cycleCountProps = {},
}) {
  const { canOpen, role } = useAppNav();
  // FIX-1 (K-B1-07) — manajer kini mendapat menu RFID untuk MEMBACA (Lokasi/Tag/Monitor Gerbang); metode Sapu RFID
  // (pekerjaan lapangan) tetap hanya peran yang dulu membuka Lokasi RFID (D-15: tidak ada peran yang mendapat akses baru).
  const rfidAllowed = canOpen("cs-rfid-lokasi") && !roleIs(role, ["manager"]);
  const canRegister = canCurrent("inventory", "cycle_count");
  // Tautan ke sesi opname tertentu (Meja Gudang/papan) selalu membuka metode Hitung fisik.
  const focus = !!cycleCountProps.focusSessionId;
  const active = focus ? "count" : (method === "rfid" && rfidAllowed ? "rfid" : (method === "register" && canRegister ? "register" : "count"));
  const metode = [
    { key: "count", label: "Hitung fisik", title: "Hasilnya mengubah stok sesudah disetujui" },
    rfidAllowed && { key: "rfid", label: "Sapu RFID", title: "Hanya laporan, stok tidak berubah" },
    canRegister && { key: "register", label: "Pendaftaran awal gudang", title: "Daftar ulang seluruh stok dari barang yang ada" },
  ].filter(Boolean);

  return (
    <div data-testid="wms-opname-tab" className="grid min-w-0 grid-cols-1 gap-3">
      {metode.length > 1 && (
        <div data-testid={rfidAllowed ? "wms-opname-method-row" : "wms-opname-register-row"} role="group" aria-label="Cara opname"
          className="flex flex-wrap items-center gap-2 text-fs-13">
          <span className="text-kn-text-2">Cara opname:</span>
          {metode.map((m) => (
            <Button key={m.key} kecil aria-pressed={active === m.key} title={m.title} testId={`wms-opname-method-${m.key}`}
              className={active === m.key ? "!border-kn-action !text-kn-action" : ""} onClick={() => onMethodChange?.(m.key)}>{m.label}</Button>
          ))}
        </div>
      )}
      {active === "register" ? (
        <InitialRegistration warehouses={warehouses} />
      ) : active === "rfid" ? (
        <div data-testid="wms-opname-rfid">
          <CycleCountPanel whId={warehouseId} selectedEntity={selectedEntity} warehouses={warehouses} onWarehouseChange={onWarehouseChange} />
        </div>
      ) : (
        <CycleCount key={cycleKey} {...cycleCountProps} />
      )}
    </div>
  );
}
