import { useState, useEffect } from "react";
import InventoryStockView from "./InventoryStockView";
import TransferManagement from "./TransferManagement";
import StockOpnameTab from "./StockOpnameTab";
import WmsHealthDashboard from "./WmsHealthDashboard";
import MenungguKeputusan from "./MenungguKeputusan";
import FilterChips from "../../components/FilterChips";
import ErrorNotice from "../../components/ErrorNotice";
import useAdaptasi from "./manual/useAdaptasi";
import ManualReceiptList from "./manual/ManualReceiptList";
import ManualIssueList from "./manual/ManualIssueList";
import { can } from "../../config/roles";
import useViewPreset from "../../hooks/useViewPreset";
import { useAppNav } from "../../context/AppNavContext";

// Saldo, roll, dan mutasi = tiga isi dari layar stok yang sama (saringan gudang dan pencarian ikut saat berpindah).
const ISI_STOK = { stok: "balances", roll: "rolls", mutasi: "ledger" };

export default function OperationsView({
  data,
  entities = [],
  selectedEntity = "all",
  onGenerateLabel,
  onCreateInboundTask,
  onCreateOutboundTasks,
  onScanTask,
  onAdvanceTask,
  onShowDetail,
  token,
  user,
  defaultTab,
  focusDoc,
  onClearFocus,
}) {
  const [wmsTab, setWmsTab] = useState(defaultTab || "stok");
  // Fase 3 · P5 — D-16: satu daftar transfer dengan saringan Jenis (dulu sub-tab "Antar gudang | Antar entitas (PT)"
  // yang menampilkan transfer antar-PT DUA kali). D-15: metode stock opname (hitung fisik | sapu RFID).
  const [transferKind, setTransferKind] = useState("all");
  const [opnameMethod, setOpnameMethod] = useState("count");
  const [opnameWarehouse, setOpnameWarehouse] = useState("");
  const { go } = useAppNav();

  // Sync tab when deep-link navigation from sidebar changes defaultTab
  useEffect(() => {
    if (defaultTab && defaultTab !== wmsTab) setWmsTab(defaultTab);
  }, [defaultTab]); // eslint-disable-line
  // Preset navigasi (alias `interco-transfers` → {tab:"transfer", kind:"inter_entity"}; tautan Lokasi RFID →
  // {tab:"cycle", method:"rfid", warehouse}). Diterapkan sekali per navigasi; pilihan manual tidak ditimpa.
  useViewPreset("operations", (p) => {
    if (p.tab) setWmsTab(p.tab);
    if (p.kind) setTransferKind(p.kind);
    if (p.method) setOpnameMethod(p.method);
    if (p.warehouse !== undefined) setOpnameWarehouse(p.warehouse || "");
  });
  const WMS_TABS = [
    // 2026-10 — Barang Masuk (termasuk Scan Terima PO mode lama) & Barang Keluar kini tab hub sendiri.
    { id: "stok",     label: "Saldo Stok", desc: "Stok per gudang" },
    { id: "roll",     label: "Roll", desc: "Daftar roll fisik" },
    { id: "mutasi",   label: "Mutasi", desc: "Barang masuk dan keluar per periode" },
    // ADAPTASI P1c (spec 2026-12-20 §6.2) — barang masuk tanpa PO / keluar tanpa SO selama mode adaptasi PT aktif.
    { id: "bmm",      label: "Barang Masuk Manual", desc: "Barang datang tanpa PO selama masa adaptasi" },
    { id: "bkl",      label: "Barang Keluar Manual", desc: "Roll keluar tanpa pesanan selama masa adaptasi" },
    { id: "transfer", label: "Pindah Gudang", desc: "Antar gudang dan antar PT" },
    { id: "cycle",    label: "Opname", desc: "Hitung fisik stok atau sapu RFID" },
    { id: "health",   label: "Kesehatan", desc: "Kejadian, opname, dan antrean per gudang" },
  ];
  // AUDIT SALES vs ADMIN SALES (2026-08-15) — tab disaring per IZIN, bukan per peran.
  // Admin Sales diberi `wms.view` supaya bisa MEMANTAU progres gudang, tetapi tab
  // "Stock Opname" memanggil `/cycle-count/sessions` yang menuntut
  // `inventory.cycle_count` — izin yang tidak (dan tidak seharusnya) ia punya. Dulu
  // tabnya tetap tampil, diklik, lalu 403: pengguna menabrak dinding tanpa alasan.
  // Daftar di atas SENGAJA tetap lengkap (gate `check_nav_map.py` CHECK 2 membacanya);
  // yang disaring adalah apa yang DIRENDER.
  const perms = user?.permissions || {};
  const TAB_PERMISSION = { cycle: ["inventory", "cycle_count"] };
  // ADAPTASI P1c — tab BMM/BKL hanya bila mode adaptasi PT konteks AKTIF dan pengguna punya izinnya
  // (`inventory.manual_in` / `inventory.manual_out`), keduanya dari `GET /inventory/adaptasi/status` (gagal = tertutup).
  const adaptasi = useAdaptasi(selectedEntity, can(perms, "inventory", "view"));
  const TAB_ADAPTASI = { bmm: adaptasi.bolehMasuk, bkl: adaptasi.bolehKeluar };
  const visibleTabs = WMS_TABS.filter((t) => {
    if (t.id in TAB_ADAPTASI) return TAB_ADAPTASI[t.id];
    const need = TAB_PERMISSION[t.id];
    return !need || can(perms, need[0], need[1]);
  });
  const activeTab = visibleTabs.some((t) => t.id === wmsTab)
    ? wmsTab
    : (visibleTabs[0]?.id || "stok");
  return (
    <div data-testid="operations-view">
      {/* Daftar dan keputusannya di Persetujuan / rincian dokumen; di sini cukup jumlahnya. D-28: barang ditahan dibuka di Inspeksi. */}
      <MenungguKeputusan entityId={selectedEntity} onBuka={(key) => {
        if (key === "inspection_hold") go("inspections", { preset: { hold: true } });
        else if (key === "wms_escalation") go("escalations");
        else setWmsTab(key === "cycle_count" ? "cycle" : "transfer");
      }} />

      {/* Tinjauan P1c 7 — galat status hanya untuk pemegang izin BMM/BKL (server kini 503 hanya bila mode PT menyala). */}
      {adaptasi.errorText && (can(perms, "inventory", "manual_in") || can(perms, "inventory", "manual_out")) && (
        <ErrorNotice testId="wms-adaptasi-error" onRetry={adaptasi.reload}
          message={`Barang Masuk Manual dan Barang Keluar Manual belum bisa ditampilkan. ${adaptasi.errorText}`} />
      )}

      <FilterChips className="mb-3" value={activeTab} onChange={setWmsTab} testId="wms-tab" ariaLabel="Bagian operasi gudang"
        options={visibleTabs.map((t) => ({ key: t.id, label: t.label, title: t.desc }))} />

      {/* STOK TAB — inventory balances per warehouse + rolls (Roll-as-SSOT) */}
      {ISI_STOK[activeTab] && (
        <InventoryStockView
          tab={ISI_STOK[activeTab]}
          warehouses={data.warehouses || []}
          entities={entities}
          selectedEntity={selectedEntity}
          user={user}
          focusDoc={focusDoc} onClearFocus={onClearFocus}
        />
      )}

      {/* ADAPTASI P1c — Barang Masuk Manual / Barang Keluar Manual (mode adaptasi). Tinjauan akhir I2: tautan dokumen
          (Laporan Mutasi, Info roll) membuka rinciannya lewat pembaca fokus daftar. */}
      {activeTab === "bmm" && (
        <ManualReceiptList user={user} selectedEntity={selectedEntity}
          warehouses={data.warehouses || []}
          focusDoc={focusDoc} onClearFocus={onClearFocus} />
      )}
      {activeTab === "bkl" && (
        <ManualIssueList user={user} selectedEntity={selectedEntity}
          warehouses={data.warehouses || []} tujuan={adaptasi.tujuan}
          focusDoc={focusDoc} onClearFocus={onClearFocus} />
      )}

      {/* TRANSFER TAB — D-16: satu daftar (antar gudang + antar PT) dengan kolom dan saringan Jenis. */}
      {activeTab === "transfer" && (
        <TransferManagement user={user} kind={transferKind} onKindChange={setTransferKind}
          focusTransferId={focusDoc?.focus_type === "warehouse_transfer" ? focusDoc.focus_id : ""} onFocusConsumed={onClearFocus} />
      )}

      {/* STOCK OPNAME TAB — D-15: satu alur, dua metode (hitung fisik · sapu RFID). */}
      {activeTab === "cycle" && (
        <StockOpnameTab method={opnameMethod} onMethodChange={setOpnameMethod}
          warehouseId={opnameWarehouse} onWarehouseChange={setOpnameWarehouse}
          warehouses={data.warehouses || []} selectedEntity={selectedEntity}
          cycleCountProps={{
            token, warehouses: data.warehouses || [], userRole: user?.role,
            focusSessionId: focusDoc?.focus_type === "cycle_count" ? focusDoc.focus_id : "",
            onFocusConsumed: onClearFocus,
          }} />
      )}

      {/* KESEHATAN TAB — ringkasan insiden, opname & antrean per gudang */}
      {activeTab === "health" && (
        <WmsHealthDashboard selectedEntity={selectedEntity} />
      )}
    </div>
  );
}
