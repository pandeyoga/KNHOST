/**
 * IntegrationsAuditView — Pengaturan › Sistem › Integrasi & Audit (alamat `admin`).
 *
 * G7-L6 — dulu dua tab di `AdminView` yang memuat lima panel sekaligus; sekarang bagian terpisah: kunci layanan,
 * WhatsApp, penyimpanan foto (G9-A), dan catatan audit. Wewenang: `integration.manage` untuk tiga yang pertama (KP-T8, KP-32), `audit.view` untuk
 * catatan audit. "Ganti dengan data contoh" menghapus seluruh data, jadi tetap terpisah di paling bawah Kunci layanan.
 */
import { useState } from "react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import { StatusTabs } from "../../components/ListControls";
import { can } from "../../config/roles";
import useViewPreset from "../../hooks/useViewPreset";
import AdminAuditList from "./AdminAuditList";
import GeminiIntegrationPanel from "./GeminiIntegrationPanel";
import IntegrationsPanel from "./IntegrationsPanel";
import OpenAiIntegrationPanel from "./OpenAiIntegrationPanel";
import PenyimpananFotoPanel from "./PenyimpananFotoPanel";
import WhatsAppConnectionPanel from "./WhatsAppConnectionPanel";

export default function IntegrationsAuditView({ currentUser, onSeedDemo }) {
  const atur = can(currentUser?.permissions, "integration", "manage");
  const audit = can(currentUser?.permissions, "audit", "view");
  const tabs = [
    { key: "integrations", label: "Kunci layanan", boleh: atur }, { key: "whatsapp", label: "WhatsApp", boleh: atur },
    { key: "penyimpanan-foto", label: "Penyimpanan foto", boleh: atur }, { key: "audit", label: "Catatan audit", boleh: audit },
  ].filter((t) => t.boleh).map((t) => ({ ...t, testKey: `${t.key}-button` }));
  const [tab, setTab] = useState(atur ? "integrations" : "audit");
  useViewPreset("admin", (p) => { if (tabs.some((t) => t.key === p?.tab)) setTab(p.tab); });

  if (!atur && !audit) return <EmptyState kind="forbidden" testId="integrations-denied" text="Minta admin membukakan pengaturan integrasi atau catatan audit di Peran & Izin." />;
  return (
    <div data-testid="admin-view">
      <StatusTabs testIdPrefix="admin-tab" value={tab} onChange={setTab} tabs={tabs} />
      {tab === "integrations" ? (
        <div className="grid gap-5">
          <IntegrationsPanel canManage />
          <GeminiIntegrationPanel />
          <OpenAiIntegrationPanel />
          {onSeedDemo ? (
            <section className="grid max-w-3xl gap-2 border-t border-[var(--kn-divider)] pt-4" data-testid="admin-danger-zone">
              <h3 className="text-fs-14 font-bold text-kn-danger-text">Ganti seluruh data dengan data contoh</h3>
              <p className="text-fs-13 text-kn-text-2">Menghapus semua pesanan, stok, pengguna, dan produk, lalu mengisinya dengan data contoh. Hanya untuk tempat uji. Tidak bisa dibatalkan.</p>
              <div><Button jenis="bahaya" testId="admin-seed-demo-button" onClick={onSeedDemo}>Hapus dan isi data contoh</Button></div>
            </section>
          ) : null}
        </div>
      ) : null}
      {tab === "whatsapp" ? <WhatsAppConnectionPanel canManage /> : null}
      {tab === "penyimpanan-foto" ? <PenyimpananFotoPanel /> : null}
      {tab === "audit" ? <AdminAuditList /> : null}
    </div>
  );
}
