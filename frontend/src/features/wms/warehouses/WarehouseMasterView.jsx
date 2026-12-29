/**
 * Data gudang: gudang apa saja, siapa yang boleh memakainya, dan isinya punya PT mana. Aturan pemakaiannya dijaga server
 * (`GET /api/warehouses` sudah tersaring), jadi pemilih gudang di layar lain tidak perlu menyaring lagi.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Ban, Building2, ListTree, Plus, RotateCcw, Settings2 } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import ExportMenu from "../../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import { locationIncomplete } from "../../../components/LocationFields";
import PageTabs from "../../../components/PageTabs";
import { usePemilikBarang } from "../../../components/PemilikBarang";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";   // FIX-8: lencana baku
import { can, categoryOf } from "../../../config/roles";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { askConfirm } from "../../../services/confirmService";
import { entityFullById, entityShort } from "../../../utils/entityLabel";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import {
  WH_ROLES, createWarehouse, deactivateWarehouse, errText, listAllWarehouses, listCategories, listSites, listUsableWarehouses, patchWarehouse, warehouseIdsInScope, warehouseOccupancy,
} from "./warehouseApi";
import { belumDiisi, beraturan, pickLoc, rulesSummary } from "./warehouseProfileUtils";
import WarehouseCreateModal from "./WarehouseCreateModal";
import WarehouseDetail from "./WarehouseDetail";
import WarehouseModeDrawer from "./WarehouseModeDrawer";
import WarehouseProfileDrawer from "./WarehouseProfileDrawer";
import WarehouseSites from "./WarehouseSites";

const ROLE_LABELS = Object.fromEntries(WH_ROLES.map((r) => [r.key, r.label]));
const CEK_MUAT = { optional: "Opsional", required: "Wajib sebelum kirim" };

// PREP-C (K-GDG-07) — semua gedung dipakai bersama semua PT: bawaan form kini "bersama" (mode khusus tetap bisa dipilih).
const EMPTY_FORM = { code: "", name: "", city: "", bin_code: "A1-01", bin_capacity: 1000, lat: "", lng: "", sharing_mode: "shared" };

const MASTER_SCOPE_CATEGORIES = ["gudang", "pengawas"];   // = backend routers/warehouses.py (PR-T4 — kategori kerja)

export default function WarehouseMasterView({ entities = [], selectedEntity, currentUser }) {
  const { canWrite, writeBlockHint } = useEntityScope();
  const pemilik = usePemilikBarang();   // G3-A — akun gudang menyebut PT-nya di formulir (gudang khusus satu PT)
  const ptKhusus = pemilik.tampil ? pemilik.nilai : selectedEntity;
  // FE-05 — `scope=all` (semua gudang + lencana mode) hanya untuk peran master di server
  // (MASTER_SCOPE_CATEGORIES, sifat peran). Peran lain (mis. Admin Gudang) memuat gudang yang
  // boleh dipakai PT aktif — scope sah dari server, BUKAN dibuka seluruhnya.
  const masterScope = MASTER_SCOPE_CATEGORIES.includes(categoryOf(currentUser?.role));
  // FE-04 — izin efektif per aksi (POST → create · PATCH → update · DELETE/nonaktif → delete).
  const perms = currentUser?.permissions;
  const canCreate = can(perms, "warehouse", "create");
  const canEdit = can(perms, "warehouse", "update");
  const canDelete = can(perms, "warehouse", "delete");
  const [rows, setRows] = useState([]);
  const [occupancy, setOccupancy] = useState({});     // { [warehouseId]: owners[] | null }; null = di luar lokasi kerja akun ini
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [scope, setScope] = useState("usable");
  const [showCreate, setShowCreate] = useState(false);
  // UAT 24 Okt (audit UI tahap 2) — galat kelengkapan alamat tampil setelah simpan ditolak validasi (G0 LocationFields).
  const [locTried, setLocTried] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [modeFor, setModeFor] = useState(null);
  const [profileFor, setProfileFor] = useState(null);
  const [sites, setSites] = useState([]);
  const [categories, setCategories] = useState([]);
  const [showSites, setShowSites] = useState(false);
  const [mode, setMode] = useState("");
  const [detailId, setDetailId] = useState(null);

  const activeEntityLabel = entityFullById(entities, selectedEntity);
  const entityNames = useMemo(() => Object.fromEntries(entities.map((e) => [e.id, entityShort(e)])), [entities]);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [list, siteList, catList, lokasi] = await Promise.all([
        masterScope ? listAllWarehouses() : listUsableWarehouses(),
        listSites().catch(() => []),
        listCategories().catch(() => []),
        warehouseIdsInScope(),
      ]);
      setRows(list); setSites(siteList); setCategories(catList);
      // Isi gudang dimuat paralel — dipakai kolom "pemilik stok" supaya keputusan
      // mode gudang tidak diambil buta.
      const pairs = await Promise.all(list.map(async (w) => {
        if (lokasi && !lokasi.includes(w.id)) return [w.id, null];   // G3-A — pasti ditolak server, jadi tidak diminta
        try { return [w.id, (await warehouseOccupancy(w.id)).owners || []]; }
        catch { return [w.id, []]; }
      }));
      setOccupancy(Object.fromEntries(pairs));
    } catch (e) {
      setError(errText(e, "Gagal memuat daftar gudang."));
    } finally {
      setLoading(false);
    }
  }, [masterScope]);

  useEffect(() => { load(); }, [load, selectedEntity]);

  // Gudang nonaktif tidak termasuk "Boleh dipakai".
  const bolehDipakai = useMemo(() => rows.filter((w) => w.usable_by_active !== false && w.active !== false), [rows]);
  const lingkup = scope === "usable" ? bolehDipakai : rows;
  const khusus = (w) => w.sharing_mode === "dedicated";
  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    return lingkup.filter((w) => (!mode || khusus(w) === (mode === "dedicated"))
      && (!term || `${w.code} ${w.name} ${w.city} ${w.sharing_label}`.toLowerCase().includes(term)));
  }, [lingkup, q, mode]);

  const submit = async () => {
    setError("");
    if (!form.code.trim() || !form.name.trim()) {
      setError("Kode dan nama gudang wajib diisi."); return;
    }
    const locErr = locationIncomplete(pickLoc(form));
    if (locErr) { setLocTried(true); setError(`Alamat gudang: ${locErr}`); return; }
    if (form.sharing_mode === "dedicated" && pemilik.kurang) { setError("Pilih dulu gudang ini khusus untuk PT mana."); return; }
    setSaving(true);
    try {
      const payload = {
        code: form.code.trim(), name: form.name.trim(), ...pickLoc(form),
        bin_code: form.bin_code || "A1-01",
        bin_capacity: Number(form.bin_capacity) || 0,
        lat: form.lat === "" ? null : Number(form.lat),
        lng: form.lng === "" ? null : Number(form.lng),
        sharing_mode: form.sharing_mode,
        entity_ids: form.sharing_mode === "dedicated" && ptKhusus && ptKhusus !== "all"
          ? [ptKhusus] : [],
      };
      const created = await createWarehouse(payload);
      notifySuccess("Tersimpan", form.sharing_mode === "dedicated"
        ? `${created.name} dibuat khusus untuk ${entityShort(entities.find((e) => e.id === ptKhusus))}.`
        : `${created.name} dibuat dan bisa dipakai semua PT.`);
      setForm(EMPTY_FORM); setShowCreate(false); setLocTried(false);
      load();
    } catch (e) {
      setError(errText(e, "Gagal menyimpan gudang."));
    } finally {
      setSaving(false);
    }
  };

  const toggleActive = async (w) => {
    setError("");
    if (w.active !== false) {
      // UAT 24 Okt (audit UI tahap 2) — nonaktifkan gudang dulu langsung tanpa konfirmasi.
      const owners = occupancy[w.id] || [];
      const rolls = owners.reduce((n, o) => n + (Number(o.rolls) || 0), 0);
      const stockTxt = owners.length
        ? ` Gudang ini masih berisi stok${rolls ? ` ${formatQty(rolls)} roll` : ""} (${owners.map((o) => o.entity_name).filter(Boolean).join(", ") || "pemilik tak tercatat"}).`
        : "";
      if (!(await askConfirm({
        title: `Nonaktifkan ${w.name}?`, danger: true, confirmLabel: "Nonaktifkan",
        message: `Gudang ini tidak muncul lagi di pilihan gudang.${stockTxt} Bisa diaktifkan kembali kapan saja.`,
      }))) return;
    }
    try {
      if (w.active === false) {
        await patchWarehouse(w.id, { active: true });
        notifySuccess("Tersimpan", `${w.name} diaktifkan kembali.`);
      } else {
        await deactivateWarehouse(w.id);
        notifySuccess("Tersimpan", `${w.name} dinonaktifkan dan tidak muncul lagi di pilihan gudang.`);
      }
      load();
    } catch (e) {
      setError(errText(e, "Gagal mengubah status gudang."));
    }
  };

  const setCekMuat = async (w, v) => {
    try { await patchWarehouse(w.id, { loading_check_policy: v }); notifySuccess("Tersimpan", `Cek muat ${w.name}: ${CEK_MUAT[v].toLowerCase()}.`); load(); }
    catch (ex) { setDetailId(null); setError(errText(ex, "Gagal mengubah aturan cek muat.")); }   // jendelanya ditutup supaya sebabnya terbaca
  };
  const siteName = (w) => sites.find((s) => s.id === w.site_id)?.name || w.city || "";
  const buka = (w) => setDetailId(w.id);
  const detail = rows.find((w) => w.id === detailId);
  const isi = (w) => {
    const owners = occupancy[w.id];
    if (owners === null) return <span className="text-kn-text-2">Di luar lokasi kerja Anda</span>;
    if (!owners) return null;
    if (!owners.length) return <span className="text-kn-text-2">Kosong</span>;
    return (
      <span data-testid={`wh-owners-${w.id}`}>
        {owners.map((o) => (
          <span key={o.entity_id || "none"} className="block whitespace-nowrap">
            {o.entity_name} {o.rolls ? `${formatQty(o.rolls)} roll` : `${formatQty(o.balances || 0)} saldo stok`}
          </span>
        ))}
      </span>
    );
  };
  const aksi = (w) => [
    { key: "rincian", label: "Lihat rincian", icon: ListTree, onClick: () => buka(w), testId: `wh-open-${w.id}` },
    canEdit && { key: "profil", label: "Ubah profil", icon: Building2, onClick: () => setProfileFor(w), testId: `wh-edit-profile-${w.id}` },
    canEdit && { key: "mode", label: "Atur PT yang boleh memakai", icon: Settings2, onClick: () => setModeFor(w), testId: `wh-edit-mode-${w.id}` },
    (w.active === false ? canEdit : canDelete) && { key: "aktif", label: w.active === false ? "Aktifkan" : "Nonaktifkan", bahaya: w.active !== false,
      icon: w.active === false ? RotateCcw : Ban, onClick: () => toggleActive(w), testId: `wh-toggle-active-${w.id}` },
  ];

  return (
    <div data-testid="warehouse-master-view" className="space-y-3">
      <ErrorNotice message={showCreate ? "" : error} onRetry={load} onDismiss={() => setError("")} testId="wh-error" />
      <PageTabs value={scope} onChange={setScope} testId="wh-scope-filter" tabTestId={(k) => `wh-scope-${k}`} ariaLabel="Gudang yang ditampilkan" tabs={[
        { key: "usable", label: `Boleh dipakai ${activeEntityLabel}`, count: bolehDipakai.length },
        { key: "all", label: "Semua gudang", count: rows.length, hidden: !masterScope },
      ]} />
      <ListToolbar testId="wh-bilah" count={loading ? "" : `${shown.length} gudang`} actions={(
        <>
          <Button testId="wh-sites-open" onClick={() => setShowSites(true)}>Lokasi ({formatQty(sites.length)})</Button>
          <ExportMenu dataset="warehouses" label="data-gudang" testId="wh-export" search={q}
            unsupported={scope === "usable" ? "Daftar yang boleh dipakai dihitung per PT. Buka tab Semua gudang untuk mengunduh." : ""} />
          {canCreate && <Button jenis="utama" icon={Plus} testId="wh-toggle-create" onClick={() => { setError(""); setShowCreate(true); }}>Gudang baru</Button>}
        </>
      )}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari kode, nama, atau kota" testId="wh-search" />
        <FilterSelect value={mode} onChange={setMode} ariaLabel="Siapa yang memakai" testId="wh-mode-filter" options={[
          { key: "", label: "Bersama dan khusus" },
          { key: "shared", label: "Dipakai bersama", count: lingkup.filter((w) => !khusus(w)).length },
          { key: "dedicated", label: "Khusus PT", count: lingkup.filter(khusus).length },
        ]} />
      </ListToolbar>

      <ResponsiveTable testId="wh-table" rows={shown} rowTestId={(w) => `wh-row-${w.id}`} what="gudang" loading={loading} filtered={!!(q || mode)}
        onReset={() => { setQ(""); setMode(""); }} onRowClick={buka} activeKey={detailId}
        empty={scope === "usable" ? `Belum ada gudang yang boleh dipakai ${activeEntityLabel}.` : "Belum ada gudang."}
        actions={(w) => <RowMenu label={`Aksi ${w.name}`} testId={`wh-menu-${w.id}`} items={aksi(w)} />}
        columns={[
          { key: "name", header: "Gudang", wrap: true, lebar: 240, render: (w) => <><b>{w.name}</b><span className="block text-fs-12 text-kn-text-2">{w.code}</span></> },
          { key: "site", header: "Lokasi", mobile: "subtitle", render: siteName },
          { key: "roles", header: "Fungsi", wrap: true, mobileWrap: true, render: (w) => (w.roles || []).map((r) => ROLE_LABELS[r] || r).join(", ") || <span className="text-kn-text-2">Belum diatur</span> },
          { key: "aturan", header: "Barang yang boleh", priority: 1, wrap: true, mobileWrap: true, lebar: 180, render: (w) => (
            <span data-testid={`wh-aturan-${w.id}`} className={belumDiisi(w.storage_rules) ? "text-kn-warning-text" : beraturan(w.storage_rules) ? "" : "text-kn-text-2"}>{rulesSummary(w.storage_rules, entityNames)}</span>) },
          { key: "isi", header: "Isi gudang", wrap: true, mobileWrap: true, priority: 1, render: isi },
          { key: "mode", header: "Dipakai oleh", wrap: true, priority: 2, render: (w) => (
            <span data-testid={`wh-mode-badge-${w.id}`}>
              {w.sharing_mode === "dedicated" ? (w.entity_names || []).join(", ") || "PT tertentu" : "Semua PT"}
              {w.usable_by_active === false && <span data-testid={`wh-not-usable-${w.id}`} className="block text-fs-12 text-kn-warning-text">Bukan untuk {activeEntityLabel}</span>}
            </span>
          ) },
          { key: "cek", header: "Cek muat", render: (w) => (w.loading_check_policy === "required" ? "Wajib" : "Opsional") },
          { key: "status", header: "Status", mobile: "badge", render: (w) => <StatusBadge status={w.active === false ? "inactive" : "active"} testId={`wh-active-${w.id}`} /> },
        ]} />

      <WarehouseCreateModal open={showCreate && canCreate} onClose={() => setShowCreate(false)}
        form={form} setForm={setForm} pickLoc={pickLoc} locTried={locTried} saving={saving}
        canWrite={canWrite} writeBlockHint={writeBlockHint} entities={entities} selectedEntity={ptKhusus} pemilik={pemilik}
        onSubmit={submit} error={showCreate ? error : ""} />
      {showSites && <WarehouseSites sites={sites} canCreate={canCreate} canDelete={canDelete} onClose={() => setShowSites(false)} onChanged={load} />}
      {detail && (
        <WarehouseDetail warehouse={detail} site={siteName(detail)} owners={occupancy[detail.id]} entityNames={entityNames} onClose={() => setDetailId(null)}
          cekMuat={canWrite && canEdit ? (v) => setCekMuat(detail, v) : null}
          onProfile={canEdit ? () => setProfileFor(detail) : null} onMode={canEdit ? () => setModeFor(detail) : null} />
      )}
      {modeFor && (
        <WarehouseModeDrawer warehouse={modeFor} entities={entities} onClose={() => setModeFor(null)}
          onSaved={(_updated, msg) => { setModeFor(null); notifySuccess("Tersimpan", msg); load(); }} />
      )}
      {profileFor && (
        <WarehouseProfileDrawer warehouse={profileFor} sites={sites} categories={categories} entities={entities} transit={rows.filter((w) => (w.roles || []).includes("transit") && w.active !== false)} onClose={() => setProfileFor(null)}
          onSaved={(msg) => { setProfileFor(null); notifySuccess("Tersimpan", msg); load(); }} />
      )}
    </div>
  );
}
