/**
 * EntitiesAccessView (FASE E-3) — SATU PINTU untuk badan usaha & hak akses.
 *
 * KP-T9 — layar ini kini dibuka SATU BAGIAN per tab hub (prop `only`, AppViewRouter): Pengaturan › Perusahaan (PT) ›
 * Profil PT (`entities`) · Kesiapan PT (`readiness`); Pengaturan › Pengguna & Hak Akses › Akun (`accounts`) · Peran & Hak
 * Akses (`roles`) · Cek Peran (`role-reality`). Dengan `only` bilah tab dalam tidak dirender; isi tiap bagian tidak
 * berubah. Preset navigasi dibaca dari id tab hub bagian itu (`PART_VIEW`).
 *
 * Mengganti tab "Entities" dan "Users" lama di Master Data. Tab lama DIHAPUS
 * (bukan dibiarkan hidup berdampingan) supaya tidak ada dua pintu yang bisa
 * saling bertentangan — dulu formulir lama bisa mengetik `home_entity_id` bebas
 * sehingga bertentangan dengan data HR.
 *
 * Tiga tab:
 *   Badan Usaha · Akun & Akses · Kesiapan
 *
 * KP-T2 — tombol "Lengkapi" (`EntityCompletionSteps`) membuka layar ini lewat preset navigasi `{tab, entity_id}`:
 * tab tujuan dipilih dan, untuk tab Badan Usaha, detail PT itu dibuka. Wizard tidak menutup setelah simpan — ia
 * menampilkan langkah "Lengkapi PT"; Selesai menutup dan membuka detail PT baru.
 */
import { useCallback, useEffect, useState } from "react";
import { can } from "../../../config/roles";
import { Building2, Users, ClipboardCheck, Plus, RefreshCw, UserCheck, ShieldCheck } from "lucide-react";

import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import PageTabs from "../../../components/PageTabs";
import { HelpTip } from "../../../components/ListPageParts";
import EntityList from "./EntityList";
import EntityWizard from "./EntityWizard";
import EntityDetailDrawer from "./EntityDetailDrawer";
import AccountList from "./AccountList";
import RoleRealityPanel from "./RoleRealityPanel";
import RoleAccessPanel from "./RoleAccessPanel";
import EntityReadinessPanel from "./EntityReadinessPanel";
import { listEntities, errText } from "./entityApi";
import useViewPreset from "../../../hooks/useViewPreset";
import { useAppNav } from "../../../context/AppNavContext";

// PR-T6 — `need` = izin yang membuka tab (tanpa izin tab tidak tampil; dulu tampil lalu 403).
const TABS = [
  { key: "entities", label: "Badan Usaha", icon: Building2 },
  { key: "accounts", label: "Akun & Akses", icon: Users, need: ["user", "view"] },
  // Peran kustom & tingkat akses per modul — diatur admin dari layar ini.
  { key: "roles", label: "Peran & Hak Akses", icon: ShieldCheck, need: ["permission", "view"] },
  // Utang migrasi (ii) E-8 — tab ini menjawab "peran siapa yang tidak cocok dengan
  // pekerjaannya", dihitung dari jejak nyata. Letaknya SETELAH "Akun & Akses"
  // karena ia menilai isi tab itu.
  { key: "role-reality", label: "Cek Peran", icon: UserCheck, need: ["permission", "view"] },
  { key: "readiness", label: "Kesiapan", icon: ClipboardCheck },
];

/** KP-T9 — bagian → id tab hub yang merendernya (preset navigasi & tautan antarbagian). */
export const PART_VIEW = { entities: "settings-pt-profile", readiness: "settings-pt-readiness", accounts: "settings-accounts",
  roles: "permission-matrix", "role-reality": "settings-role-check" };
/** Modul akses yang membuka bagian ber-`need` (kalimat bila bagian dibuka tanpa izin). */
const PART_MODULE = { accounts: "Akun Pengguna", roles: "Peran & Hak Akses", "role-reality": "Peran & Hak Akses" };
/** Isi ikon ? (dulu pita penjelas permanen di atas setiap bagian). */
const INTRO = "Satu grup, beberapa PT — buku keuangan, pajak, harga, dan pelanggan tiap PT terpisah. Karyawan hanya "
  + "melihat data PT tempat dia ditugaskan. PT utama akun diambil dari data karyawan (HR) supaya penggajian dan hak "
  + "akses tidak pernah bertentangan.";

export default function EntitiesAccessView({ currentUser, selectedEntity, onNavigate, initialTab = "entities", only = "" }) {
  const perms = currentUser?.permissions;
  const nav = useAppNav();
  const part = TABS.some((t) => t.key === only) ? only : "";
  const allowed = TABS.filter((t) => !t.need || can(perms, t.need[0], t.need[1]));   // PR-T6
  const tabs = part ? allowed.filter((t) => t.key === part) : allowed;
  const [tabState, setTab] = useState(part || initialTab);
  const tab = tabs.some((t) => t.key === tabState) ? tabState : (tabs[0]?.key || (part ? "" : "entities"));
  const [entities, setEntities] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [wizardOpen, setWizardOpen] = useState(false);
  const [detailId, setDetailId] = useState("");
  const [flash, setFlash] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // FE-04 — izin efektif per aksi (badan usaha / matriks peran), bukan nama peran Admin.
  const canCreateEntity = can(perms, "entity", "create");
  const canEditEntity = can(perms, "entity", "update");
  const canEditRoles = can(perms, "permission", "update");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      // status=all: layar pengelolaan HARUS bisa melihat yang terarsip juga,
      // berbeda dari pemilih entitas yang hanya menampilkan yang aktif.
      const rows = await listEntities({ status: "all", with_readiness: true });
      setEntities(rows);
      setError("");
    } catch (e) {
      setError(errText(e, "Gagal memuat daftar badan usaha."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load, reloadKey]);

  const refreshAll = () => setReloadKey((k) => k + 1);

  // KP-T2 — tautan "Lengkapi" dari daftar kesiapan: tab tujuan (+ detail PT untuk tab Badan Usaha). Detail hanya dibuka
  // bila PT itu memang PT aktif (preset juga diterapkan ulang saat layar dipasang ulang karena ganti PT).
  // KP-T9 — dengan `only`, preset dibaca dari id tab hub bagian ini (mis. Profil PT `{entity_id}` dari "Lengkapi").
  useViewPreset(part ? PART_VIEW[part] : "entities-access", (p) => {
    const want = part || p.tab;
    if (!part && p.tab && TABS.some((t) => t.key === p.tab)) setTab(p.tab);
    setWizardOpen(false);
    setDetailId(want === "entities" && p.entity_id && p.entity_id === selectedEntity ? p.entity_id : "");
  });
  // Tombol "buka Akun" dari Peran & Hak Akses: tab dalam bila layar utuh, tab hub Akun bila dibuka per bagian.
  const openAccounts = part
    ? (nav.canOpen(PART_VIEW.accounts) ? () => nav.go(PART_VIEW.accounts) : undefined)
    : (tabs.some((t) => t.key === "accounts") ? () => setTab("accounts") : undefined);

  // G7-L6 — tiap bagian punya SATU bilah (ListToolbar); ikon ?, muat ulang, dan tombol utama menempel di bilah itu.
  const bantuan = <HelpTip text={INTRO} testId="entities-access-intro" label="Tentang PT & hak akses" />;
  const muatUlang = (
    <IconButton icon={RefreshCw} label="Muat ulang" testId="entities-access-refresh" onClick={refreshAll} disabled={loading} />
  );
  return (
    <div data-testid="entities-access-view">
      {/* Fase 3 · P2 (L-01) — PageTabs baku (tingkat 2); testid `entities-access-tab-<key>` tetap. KP-T9 — dibuka per bagian
          (`only`): tanpa bilah tab dalam. */}
      {!part && (
        <PageTabs testId="entities-access-tabs" tabTestId={(k) => `entities-access-tab-${k}`} value={tab} onChange={setTab}
          ariaLabel="Badan Usaha & Akses" tabs={tabs.map((t) => ({ key: t.key, label: t.label, icon: t.icon }))} />
      )}
      <OkNotice message={flash} onDismiss={() => setFlash("")} testId="entities-access-flash" />
      <ErrorNotice
        message={error}
        onRetry={refreshAll}
        onDismiss={() => setError("")}
        testId="entities-access-error"
      />

      {tab === "entities" && (
        <EntityList
          entities={entities}
          loading={loading}
          canManage={canEditEntity}
          onOpen={(id) => setDetailId(id)}
          onChanged={(msg) => { setFlash(msg); refreshAll(); }}
          onError={setError}
          bantuan={bantuan}
          aksi={(
            <>
              {muatUlang}
              {canCreateEntity && (
                <Button jenis="utama" icon={Plus} testId="entity-add-button" onClick={() => setWizardOpen(true)}>Tambah PT</Button>
              )}
            </>
          )}
        />
      )}

      {tab === "accounts" && (
        <AccountList
          entities={entities}
          currentUser={currentUser}
          selectedEntity={selectedEntity}
          onChanged={(msg) => { setFlash(msg); refreshAll(); }}
          onError={setError} error={error} onDismissError={() => setError("")}
          bantuan={bantuan}
          muatUlang={muatUlang}
          versi={reloadKey}
        />
      )}

      {part && !tab && (
        <EmptyState kind="forbidden" testId="entities-access-no-part" title="Anda belum punya akses untuk membuka bagian ini."
          text={`Minta Admin menambahkan akses ‘${PART_MODULE[part]}’.`} />
      )}

      {tab === "roles" && (
        <RoleAccessPanel
          canManage={canEditRoles}
          onChanged={(msg) => { setFlash(msg); window.dispatchEvent(new CustomEvent("kn:roles-changed")); }}
          onError={setError}
          onOpenAccounts={openAccounts}
        />
      )}

      {tab === "role-reality" && (
        <RoleRealityPanel
          canManage={canEditRoles}
          onChanged={(msg) => { setFlash(msg); refreshAll(); }}
          bantuan={bantuan}
          muatUlang={muatUlang}
          versi={reloadKey}
        />
      )}

      {tab === "readiness" && (
        <EntityReadinessPanel
          entities={entities}
          selectedEntity={selectedEntity}
          canManage={canEditEntity}
          onError={setError}
          bantuan={bantuan}
          muatUlang={muatUlang}
          versi={reloadKey}
        />
      )}

      {wizardOpen && (
        <EntityWizard
          entities={entities}
          canManage={canEditEntity}
          onClose={() => setWizardOpen(false)}
          onCreated={(ent) => {
            // KP-T2 — wizard tetap terbuka (langkah "Lengkapi PT"); daftar dimuat ulang supaya PT baru ikut tampil.
            setFlash(
              `Badan usaha “${ent.legal_name || ent.name}” dibuat. Nomor dokumennya akan ` +
              `berawalan ${ent.provisioning?.number_preview || ent.doc_prefix}.`
            );
            refreshAll();
          }}
          onDone={(ent) => {
            setWizardOpen(false);
            if (ent?.id) setDetailId(ent.id);
          }}
        />
      )}

      {detailId && (
        <EntityDetailDrawer
          entityId={detailId}
          canManage={canEditEntity}
          onClose={() => setDetailId("")}
          onChanged={(msg) => { setFlash(msg); refreshAll(); }}
          onNavigate={onNavigate}
        />
      )}
    </div>
  );
}
