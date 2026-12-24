/**
 * ReceivingOcrSettings — Pengaturan › Gudang › Penerimaan Barang (konfigurasi, bukan pekerjaan harian gudang).
 * G7-L6 — "OCR" ditulis "Baca surat jalan otomatis"; tab memakai bahasa sehari-hari, kunci tab tidak berubah.
 */
import { useState } from "react";
import EmptyState from "../../components/EmptyState";
import PageTabs from "../../components/PageTabs";
import GrnProfilesPanel from "../wms/grn/GrnProfilesPanel";
import GrnOcrSamplesPanel from "../wms/grn/GrnOcrSamplesPanel";
import GrnOcrUsagePanel from "../wms/grn/GrnOcrUsagePanel";
import GrnModePanel from "../wms/grn/GrnModePanel";
import useViewPreset from "../../hooks/useViewPreset";
import { can } from "../../config/roles";

// PR-T7 (#20) — tiap tab memakai izin endpoint-nya (dulu daftar nama peran). Baca surat jalan & Uji ketepatan = tab
// pengaturan (ubah profil `PATCH /goods-receipts/dn-profiles/*`, kelola contoh `/ocr-samples/*`) = goods_receipt.review;
// Biaya `GET /goods-receipts/usage` = goods_receipt.approve; Cara mencatat `PUT /goods-receipts/mode` = goods_receipt.configure.
const TABS = [
  { key: "profiles", label: "Baca surat jalan otomatis", perm: ["goods_receipt", "review"], Panel: GrnProfilesPanel },
  { key: "samples", label: "Uji ketepatan baca", perm: ["goods_receipt", "review"], Panel: GrnOcrSamplesPanel },
  { key: "usage", label: "Biaya baca otomatis", perm: ["goods_receipt", "approve"], Panel: GrnOcrUsagePanel },
  { key: "mode", label: "Cara mencatat barang datang", perm: ["goods_receipt", "configure"], Panel: GrnModePanel },
];

export default function ReceivingOcrSettings({ currentUser }) {
  const tabs = TABS.filter((t) => can(currentUser?.permissions, ...t.perm));
  // KF-T4 — kartu Pengaturan "Cara mencatat barang datang" menautkan ke sini dengan preset `{ tab: "mode" }`.
  const preset = useViewPreset("settings-receiving-ocr", (p) => { if (tabs.some((t) => t.key === p.tab)) setTab(p.tab); });
  const [tab, setTab] = useState(() => (tabs.some((t) => t.key === preset?.tab) ? preset.tab : tabs[0]?.key || ""));
  const active = tabs.find((t) => t.key === tab) || tabs[0];
  if (!active) {
    return <EmptyState kind="forbidden" testId="ocr-settings-denied" title="Anda belum punya akses ke pengaturan penerimaan barang."
      text="Minta admin membuka izin Penerimaan Barang untuk peran Anda." />;
  }
  return (
    <div data-testid="receiving-ocr-settings">
      <PageTabs testId="ocr-settings-tabs" tabTestId={(k) => `ocr-settings-tab-${k}`} value={active.key} onChange={setTab}
        ariaLabel="Penerimaan Barang" tabs={tabs.map((t) => ({ key: t.key, label: t.label }))} />
      <active.Panel />
    </div>
  );
}
