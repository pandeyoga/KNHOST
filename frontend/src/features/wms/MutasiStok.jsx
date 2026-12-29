/**
 * MutasiStok — bagian Mutasi di Operasi Gudang (ADAPTASI P2, `MovementReport`): barang masuk dan keluar per periode. Stok dan rollnya dilihat di Stok
 * Barang (STOK-1), jadi di sini hanya saringan gudang, PT, dan pencariannya.
 */
import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { IconButton } from "../../components/Button";
import ListToolbar from "../../components/ListToolbar";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import SearchInput from "../../components/SearchInput";
import MovementReport from "./inventory/MovementReport";
import WarehouseStructure from "./inventory/WarehouseStructure";

export default function MutasiStok({ warehouses = [], user }) {
  const [gudang, setGudang] = useState("all");
  const [cari, setCari] = useState("");
  const [ulang, setUlang] = useState(0);
  return (
    <div data-testid="mutasi-stok" className="flex flex-col gap-3">
      <ListToolbar testId="mutasi-bilah" actions={<IconButton icon={RefreshCw} label="Muat ulang" onClick={() => setUlang((n) => n + 1)} testId="mutasi-muat-ulang" />}>
        <SearchInput testId="mutasi-cari" value={cari} onChange={setCari} placeholder="Cari nomor roll, dokumen, atau lot" />
        <SaringanGudang testId="mutasi-gudang" ariaLabel="Saring gudang" kosong="all" value={gudang} onChange={setGudang} warehouses={warehouses} />
        <SaringanPt />
      </ListToolbar>
      <MovementReport warehouseId={gudang === "all" ? "" : gudang} search={cari} perms={user?.permissions || {}} refreshKey={ulang} />
      <WarehouseStructure warehouses={warehouses} />
    </div>
  );
}
