/**
 * WarehouseMasterView (FASE E-4 · E4.1) — layar MASTER GUDANG.
 *
 * Dulu gudang dikelola dari tab generik "Warehouse" di Master Data: formulir
 * tanpa aturan pemakaian, dan tombol "Update" yang hanya menyimpan kota. Setelah
 * keputusan pemilik #3 (ada gudang bersama & ada gudang khusus badan usaha),
 * gudang punya aturan yang berdampak pada stok dan uang — jadi ia butuh layarnya
 * sendiri, bukan satu baris di daftar serba-ada.
 *
 * Yang dijawab layar ini, dalam urutan pertanyaan pemilik:
 *   1. "Gudang apa saja yang ada, dan mana yang boleh dipakai badan usaha ini?"
 *      → kolom MODE + penyaring "Boleh dipakai / Semua".
 *   2. "Isi gudang ini punya siapa?" → kolom pemilik stok (roll per badan usaha).
 *   3. "Bagaimana mengubahnya tanpa mengurung barang orang?"
 *      → drawer mode dengan pagar & pintasan (WarehouseModeDrawer).
 *
 * Pemilih gudang di seluruh aplikasi TIDAK perlu diubah: `GET /api/warehouses`
 * sudah tersaring per badan usaha di server, jadi gudang khusus milik badan usaha
 * lain tidak pernah muncul sebagai pilihan.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Warehouse, Search, RefreshCw, Plus, X, Building2, Users, MapPin,
  CheckCircle2, Boxes, Settings2, Ban, RotateCcw,
} from "lucide-react";

import ErrorNotice from "../../../components/ErrorNotice";
import LocationFields, { locationIncomplete } from "../../../components/LocationFields";
const LOC_KEYS = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
const pickLoc = (o = {}) => Object.fromEntries(LOC_KEYS.map((k) => [k, o[k] || ""]));
import FormModal from "../../../components/FormModal";
import WarehouseModeBadge from "../../../components/WarehouseModeBadge";
import WarehouseStructure from "../inventory/WarehouseStructure";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { can, categoryOf } from "../../../config/roles";
import { entityFullById, entityShort } from "../../../utils/entityLabel";
import { formatQty } from "../../../utils/formatters";
import {
  WH_ROLES, createSite, createWarehouse, deactivateWarehouse, deleteSite, errText, listAllWarehouses, listCategories, listSites, listUsableWarehouses, patchWarehouse, seedBlueprint, warehouseIdsInScope, warehouseOccupancy,
} from "./warehouseApi";
import WarehouseModeDrawer from "./WarehouseModeDrawer";
import WarehouseProfileDrawer from "./WarehouseProfileDrawer";
import { gateSummary, rulesSummary } from "./warehouseProfileUtils";
import { usePemilikBarang } from "../../../components/PemilikBarang";
import WarehouseCreateModal from "./WarehouseCreateModal";
import KNSelect from "../../../components/KNSelect";
import { askConfirm } from "../../../services/confirmService";
import ExportMenu from "../../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)

const ROLE_LABELS = Object.fromEntries(WH_ROLES.map((r) => [r.key, r.label]));
import StatusBadge from "../../../components/StatusBadge";   // FIX-8 — lencana baku

// PREP-C (K-GDG-07) — semua gedung dipakai bersama semua PT: bawaan form kini "bersama" (mode khusus tetap bisa dipilih).
const EMPTY_FORM = { code: "", name: "", city: "", bin_code: "A1-01", bin_capacity: 1000, lat: "", lng: "", sharing_mode: "shared" };

const MASTER_SCOPE_CATEGORIES = ["gudang", "pengawas"];   // = backend routers/warehouses.py (PR-T4 — kategori kerja)

const SCOPE_FILTERS = [{ key: "usable", label: "Boleh dipakai" }, { key: "all", label: "Semua gudang" }];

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
  const [notice, setNotice] = useState("");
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
  const [newSite, setNewSite] = useState({ name: "", city: "" });
  const [showSiteForm, setShowSiteForm] = useState(false);
  const [siteError, setSiteError] = useState("");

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

  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    return rows.filter((w) => {
      // UAT 24 Okt (audit UI tahap 2) — gudang NONAKTIF dulu ikut tersaring "Boleh dipakai" & terhitung di KPI.
      if (scope === "usable" && (w.usable_by_active === false || w.active === false)) return false;
      if (!term) return true;
      return `${w.code} ${w.name} ${w.city} ${w.sharing_label}`.toLowerCase().includes(term);
    });
  }, [rows, q, scope]);

  const stats = useMemo(() => ({
    total: rows.length,
    shared: rows.filter((w) => w.sharing_mode !== "dedicated").length,
    dedicated: rows.filter((w) => w.sharing_mode === "dedicated").length,
    usable: rows.filter((w) => w.usable_by_active !== false && w.active !== false).length,
  }), [rows]);

  const submit = async () => {
    setError(""); setNotice("");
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
      setNotice(form.sharing_mode === "dedicated"
        ? `${created.name} dibuat sebagai gudang khusus ${entityShort(entities.find((e) => e.id === ptKhusus))}.`
        : `${created.name} dibuat sebagai gudang bersama.`);
      setForm(EMPTY_FORM); setShowCreate(false); setLocTried(false);
      load();
    } catch (e) {
      setError(errText(e, "Gagal menyimpan gudang."));
    } finally {
      setSaving(false);
    }
  };

  const toggleActive = async (w) => {
    setError(""); setNotice("");
    if (w.active !== false) {
      // UAT 24 Okt (audit UI tahap 2) — nonaktifkan gudang dulu langsung tanpa konfirmasi.
      const owners = occupancy[w.id] || [];
      const rolls = owners.reduce((n, o) => n + (Number(o.rolls) || 0), 0);
      const stockTxt = owners.length
        ? ` Gudang ini masih berisi stok${rolls ? ` ${formatQty(rolls)} roll` : ""} (${owners.map((o) => o.entity_name).filter(Boolean).join(", ") || "pemilik tak tercatat"}).`
        : "";
      if (!(await askConfirm({
        title: `Nonaktifkan ${w.name}?`, danger: true, confirmLabel: "Nonaktifkan",
        message: `Gudang tidak lagi muncul di pemilih gudang (transfer, penerimaan, stok awal).${stockTxt} Bisa diaktifkan kembali kapan saja.`,
      }))) return;
    }
    try {
      if (w.active === false) {
        await patchWarehouse(w.id, { active: true });
        setNotice(`${w.name} diaktifkan kembali.`);
      } else {
        await deactivateWarehouse(w.id);
        setNotice(`${w.name} dinonaktifkan — tidak lagi muncul di pemilih gudang.`);
      }
      load();
    } catch (e) {
      setError(errText(e, "Gagal mengubah status gudang."));
    }
  };

  const siteName = (id) => sites.find((s) => s.id === id)?.name || "";

  const addSite = async () => {
    setSiteError("");
    if (!newSite.name.trim()) { setSiteError("Nama lokasi wajib diisi."); return; }
    try {
      await createSite({ name: newSite.name.trim(), ...pickLoc(newSite) });
      setNewSite({ name: "", city: "" }); setShowSiteForm(false);
      setNotice("Lokasi ditambahkan."); load();
    } catch (e) { setSiteError(errText(e, "Gagal menambah lokasi.")); }
  };

  const removeSite = async (s) => {
    try { await deleteSite(s.id); setNotice(`Lokasi ${s.name} dihapus.`); load(); }
    catch (e) { setError(errText(e, "Gagal menghapus lokasi.")); }
  };

  const runSeed = async () => {
    try {
      const r = await seedBlueprint();
      setNotice(`Blueprint diterapkan: ${r.created_sites} lokasi + ${r.created_warehouses} gedung baru.`);
      load();
    } catch (e) { setError(errText(e, "Gagal menerapkan blueprint.")); }
  };

  return (
    <div data-testid="warehouse-master-view">
      <div className="mb-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi testId="wh-kpi-total" loading={loading} label="Total gudang" value={stats.total} icon={Warehouse} />
        <Kpi testId="wh-kpi-shared" loading={loading} label="Bersama" value={stats.shared} icon={Users} tone="text-[#0058CC]" />
        <Kpi testId="wh-kpi-dedicated" loading={loading} label="Khusus badan usaha" value={stats.dedicated} icon={Building2} tone="text-[#6B219A]" />
        <Kpi testId="wh-kpi-usable" loading={loading} label={`Boleh dipakai ${activeEntityLabel}`} value={stats.usable} icon={CheckCircle2} tone="text-[#1B7F4B]" />
      </div>

      <section className="section-card mb-3" data-testid="wh-sites-bar">
        <div className="section-body flex flex-wrap items-center gap-2 py-2.5">
          <span className="text-[11px] font-bold uppercase tracking-wide text-[#6B6B73]">
            <MapPin size={11} className="mr-0.5 inline" /> Lokasi Gudang:
          </span>
          {/* FIX-8 (B1b UI-50) — dulu "Belum ada lokasi." tampil selama data masih dimuat. */}
          {sites.length === 0 ? (
            <span className="text-[12px] text-[#8E8E93]" data-testid="wh-sites-state">{loading ? "Memuat lokasi…" : "Belum ada lokasi."}</span>
          ) : sites.map((s) => (
            <span key={s.id} data-testid={`wh-site-chip-${s.id}`}
              className="inline-flex items-center gap-1.5 rounded-full border border-[#E5E5EA] bg-[#FAFBFC] px-2.5 py-1 text-[11.5px] font-semibold">
              {s.name}{s.city ? <span className="font-normal text-[#8E8E93]">· {s.city}</span> : null}
              <span className="rounded bg-[#EAF2FF] px-1 text-[11px] font-bold text-[#0058CC]">{s.warehouse_count} gedung</span>
              {canDelete && s.warehouse_count === 0 && (
                <button data-testid={`wh-site-del-${s.id}`} onClick={() => removeSite(s)} aria-label="Hapus lokasi"
                  className="text-[#C0341D] hover:opacity-70"><X size={11} /></button>
              )}
            </span>
          ))}
          {canCreate && (
            <span className="ml-auto flex items-center gap-1.5">
              <button data-testid="wh-site-add" className="secondary-button text-[11px]" onClick={() => setShowSiteForm(true)}>
                <Plus size={12} /> Lokasi
              </button>
              {sites.length === 0 && (
                <button data-testid="wh-seed-blueprint" className="primary-button text-[11px]" onClick={runSeed}>
                  <Building2 size={12} /> Terapkan Blueprint Gudang
                </button>
              )}
            </span>
          )}
        </div>
      </section>

      <section className="section-card">
        <div className="section-head flex-wrap gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <span className="kicker">Master Gudang</span>
            <h2 data-testid="wh-master-title">Gudang bersama &amp; gudang khusus badan usaha</h2>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1" data-testid="wh-scope-filter">
              {SCOPE_FILTERS.filter((s) => masterScope || s.key !== "all").map((s) => (
                <button key={s.key} type="button" data-testid={`wh-scope-${s.key}`}
                  onClick={() => setScope(s.key)}
                  className={`rounded-md px-2 py-1 text-[11px] font-semibold transition-colors ${
                    scope === s.key ? "bg-[#007AFF] text-white"
                      : "border border-[#E5E5EA] bg-white text-[#6B6B73] hover:border-[#007AFF]"}`}>
                  {s.label}
                </button>
              ))}
            </div>
            <div className="relative">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9A9BA3]" />
              <input data-testid="wh-search" className="field w-[220px] py-1.5 pl-8 text-[12px]"
                placeholder="Cari kode / nama / kota" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <ExportMenu dataset="warehouses" label="data-gudang" testId="wh-export" search={q}
              unsupported={scope === "usable" ? "Daftar “boleh dipakai” dihitung per PT aktif — pilih “Semua” untuk mengunduh daftar gudang." : ""} />
            {canCreate && (
              <button data-testid="wh-toggle-create" className="primary-button"
                onClick={() => { setError(""); setShowCreate(true); }}>
                <Plus size={14} /> Gudang baru
              </button>
            )}
            <button data-testid="wh-refresh" className="icon-button" onClick={load} aria-label="Muat ulang">
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            </button>
          </div>
        </div>

        <div className="section-body">
          <ErrorNotice message={showCreate ? "" : error} onRetry={load} onDismiss={() => setError("")} testId="wh-error" />
          {notice && (
            <div data-testid="wh-notice"
              className="mb-3 flex items-center gap-2 rounded-md border border-[#BDE5CC] bg-[#E6F6EC] px-3 py-2 text-[12px] text-[#1B7F4B]">
              <CheckCircle2 size={14} />{notice}
              <button className="ml-auto" onClick={() => setNotice("")} aria-label="Tutup"><X size={13} /></button>
            </div>
          )}

          {/* Fase 3 · P5 (L-03) — "Gudang baru" dulu form inline yang mendorong tabel; kini FormModal (WarehouseCreateModal). */}
          <WarehouseCreateModal open={showCreate && canCreate} onClose={() => setShowCreate(false)}
            form={form} setForm={setForm} pickLoc={pickLoc} locTried={locTried} saving={saving}
            canWrite={canWrite} writeBlockHint={writeBlockHint} entities={entities} selectedEntity={ptKhusus} pemilik={pemilik}
            onSubmit={submit} error={showCreate ? error : ""} />

          {loading ? (
            <div className="grid gap-2" data-testid="wh-loading">
              {[0, 1, 2, 3].map((i) => <div key={i} className="h-12 animate-pulse rounded bg-[#F5F5F7]" />)}
            </div>
          ) : shown.length === 0 ? (
            <div data-testid="wh-empty" className="py-12 text-center text-[12px] text-[#8E8E93]">
              <Warehouse size={26} className="mx-auto mb-2 text-gray-300" />
              {scope === "usable"
                ? `Belum ada gudang yang boleh dipakai ${activeEntityLabel}.`
                : "Belum ada gudang."}
            </div>
          ) : (
            <div className="overflow-auto rounded-md border border-[#EFF0F2]">
              {/* min-w + kolom Aksi menempel kanan → di HP tabel digulir, tombol tetap terlihat. */}
              {/* UAT 24 Okt (audit UI tahap 2) — dulu min-w 980px → bergulir di 1440 & nama gudang patah 3–5 baris. */}
              <table className="w-full min-w-[860px] text-[12px]">
                <thead>
                  <tr className="whitespace-nowrap border-b border-[#EFF0F2] bg-[#FAFBFC] text-left text-[11px] font-bold uppercase text-[#8E8E93]">
                    <th className="px-3 py-2">Gudang</th>
                    <th className="px-3 py-2">Profil (peran · aturan · gerbang)</th>
                    <th className="px-3 py-2">Mode pemakaian</th>
                    <th className="px-3 py-2">Isi gudang (pemilik stok)</th>
                    <th className="px-3 py-2 text-center">Status</th>
                    <th className="sticky right-0 bg-[#FAFBFC] px-3 py-2 text-right">Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((w) => {
                    const owners = occupancy[w.id] || [];
                    return (
                      <tr key={w.id} data-testid={`wh-row-${w.id}`}
                        className="border-b border-[#F5F5F7] last:border-0 hover:bg-[#FBFCFE]">
                        <td className="min-w-[170px] px-3 py-2">
                          <span className="font-semibold text-[#1C1C1E]">{w.name}</span>
                          {w.active === false && <StatusBadge status="inactive" className="ml-1" testId={`wh-inactive-${w.id}`} />}
                          <span className="block text-[11px] text-[#8E8E93]">
                            <MapPin size={10} className="inline" /> {w.code} · {siteName(w.site_id) || w.city || "—"}
                          </span>
                        </td>
                        <td className="px-3 py-2" data-testid={`wh-profile-cell-${w.id}`}>
                          {(w.roles || []).length === 0 ? (
                            <span className="text-[11px] text-[#8E8E93]">peran belum diatur</span>
                          ) : (
                            <span className="flex flex-wrap gap-1">
                              {(w.roles || []).map((r) => (
                                <span key={r} className="rounded bg-[#EAF2FF] px-1.5 py-0.5 text-[11px] font-bold text-[#0058CC]">
                                  {ROLE_LABELS[r] || r}
                                </span>
                              ))}
                            </span>
                          )}
                          <span className="mt-0.5 block text-[11px] text-[#8E8E93]" data-testid={`wh-profile-summary-${w.id}`}>
                            {/* PREP-C — aturan (termasuk artikel/PT), bentuk simpan, mode stok & gate dari profil */}
                            {rulesSummary(w.storage_rules, entityNames)}
                            {w.storage_form === "floor" ? " · petak lantai" : ""}
                            {" · "}{gateSummary(w)}
                          </span>
                        </td>
                        <td className="px-3 py-2">
                          <WarehouseModeBadge warehouse={w} testId={`wh-mode-badge-${w.id}`} />
                          <label className="mt-1 flex items-center gap-1 whitespace-nowrap text-[11px] text-[#6B6B73]">
                            Cek muat
                            <KNSelect data-testid={`wh-lc-policy-${w.id}`} value={w.loading_check_policy || "optional"} disabled={!canWrite} aria-label="Kebijakan cek muat sebelum kirim"
                              onValueChange={async (v) => {
                                try { await patchWarehouse(w.id, { loading_check_policy: v }); load(); }
                                catch (ex) { setError(errText(ex, "Gagal mengubah kebijakan cek muat.")); }
                              }}
                              className="!h-auto !w-auto rounded border border-[#E5E5EA] bg-white !px-1 !py-0.5 text-[11px] font-semibold"
                              options={[{ value: "optional", label: "opsional" }, { value: "required", label: "wajib sebelum kirim" }]} />
                          </label>
                          {w.usable_by_active === false && (
                            <span data-testid={`wh-not-usable-${w.id}`}
                              className="mt-1 block text-[11px] font-semibold text-[#8C4A00]">
                              tidak bisa dipakai {activeEntityLabel}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2">
                          {occupancy[w.id] === null ? (
                            <span className="text-fs-12 text-kn-text-2">Di luar lokasi kerja Anda</span>
                          ) : owners.length === 0 ? (
                            <span className="text-[11px] text-[#9A9BA3]">kosong</span>
                          ) : (
                            <span className="flex flex-wrap gap-1" data-testid={`wh-owners-${w.id}`}>
                              {owners.map((o) => (
                                // UAT 24 Okt — server mengirim jumlah PER SATUAN (`qty_by_unit`); satuan berbeda tidak dijumlah.
                                <span key={o.entity_id || "none"}
                                  title={o.rolls ? Object.entries(o.qty_by_unit || {}).map(([u, q]) => `${formatQty(q)} ${u}`).join(" · ") : "Stok non-roll (saldo)"}
                                  className="inline-flex items-center gap-1 whitespace-nowrap rounded bg-[#F5F5F7] px-1.5 py-0.5 text-[11px] font-semibold text-[#3C3C43]">
                                  <Boxes size={10} /> {o.entity_name}: {o.rolls ? `${formatQty(o.rolls)} roll` : `${formatQty(o.balances || 0)} saldo stok`}
                                  {Object.entries(o.qty_by_unit || {}).map(([u, q]) => <span key={u} className="font-normal text-[#6B6B73]">· {formatQty(q)} {u}</span>)}
                                </span>
                              ))}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-center">
                          <StatusBadge status={w.active === false ? "inactive" : "active"} testId={`wh-active-${w.id}`} />
                        </td>
                        <td className="sticky right-0 bg-white px-3 py-2 text-right whitespace-nowrap shadow-[-6px_0_6px_-6px_rgba(0,0,0,0.12)]">
                          {(canEdit || canDelete) && (
                            <>
                              {canEdit && <button data-testid={`wh-edit-profile-${w.id}`} className="secondary-button text-[11px]"
                                title="Profil gudang" aria-label={`Profil ${w.name}`} onClick={() => setProfileFor(w)}>
                                <Building2 size={12} /> <span className="hidden sm:inline">Profil</span>
                              </button>}
                              {canEdit && <button data-testid={`wh-edit-mode-${w.id}`} className="secondary-button ml-1.5 text-[11px]"
                                title="Atur mode pemakaian" aria-label={`Atur mode ${w.name}`} onClick={() => setModeFor(w)}>
                                <Settings2 size={12} /> <span className="hidden sm:inline">Atur mode</span>
                              </button>}
                              {(w.active === false ? canEdit : canDelete) && <button data-testid={`wh-toggle-active-${w.id}`}
                                // Nonaktifkan = aksi jarang → tombol sekunder bertulisan merah, bukan blok merah penuh di tiap baris.
                                className={`secondary-button ml-1.5 text-[11px] ${w.active === false ? "" : "!text-[#C0392B]"}`}
                                title={w.active === false ? "Aktifkan" : "Nonaktifkan"}
                                aria-label={`${w.active === false ? "Aktifkan" : "Nonaktifkan"} ${w.name}`}
                                onClick={() => toggleActive(w)}>
                                {w.active === false ? <><RotateCcw size={12} /> <span className="hidden sm:inline">Aktifkan</span></> : <><Ban size={12} /> <span className="hidden sm:inline">Nonaktifkan</span></>}
                              </button>}
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      <div className="mt-3">
        <WarehouseStructure warehouses={shown} loading={loading} />
      </div>

      {/* INV-UI-05 — form "Lokasi baru" sebagai pop-up, bukan menyelip di bilah. */}
      <FormModal open={showSiteForm} onClose={() => setShowSiteForm(false)}
        title="Lokasi Gudang Baru" subtitle="Satu lokasi fisik dapat memuat beberapa gudang/gedung"
        icon={MapPin} size="sm" onSubmit={addSite} submitLabel="Simpan Lokasi"
        error={siteError} testId="wh-site-form" submitTestId="wh-site-save">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="field-label">Nama lokasi</span>
            <input data-testid="wh-site-name" className="field" placeholder="mis. Kawasan Industri Cikarang"
              value={newSite.name} onChange={(e) => setNewSite({ ...newSite, name: e.target.value })} />
          </label>
          <LocationFields testId="wh-site-loc" compact value={pickLoc(newSite)} onChange={(p) => setNewSite((s) => ({ ...s, ...p }))} />
        </div>
      </FormModal>

      {modeFor && (
        <WarehouseModeDrawer
          warehouse={modeFor}
          entities={entities}
          onClose={() => setModeFor(null)}
          onSaved={(_updated, msg) => { setModeFor(null); setNotice(msg); load(); }}
        />
      )}

      {profileFor && (
        <WarehouseProfileDrawer
          warehouse={profileFor}
          sites={sites}
          categories={categories}
          entities={entities}
          onClose={() => setProfileFor(null)}
          onSaved={(msg) => { setProfileFor(null); setNotice(msg); load(); }}
        />
      )}
    </div>
  );
}

// FIX-8 (B1b UI-50) — angka KPI selama memuat = "…" (bukan "0" yang terbaca sebagai fakta).
function Kpi({ label, value, icon: Icon, tone = "", testId, loading = false }) {
  return (
    <div className="section-card" data-testid={testId}>
      <div className="section-body flex items-center gap-3 py-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#EAF2FF]">
          <Icon size={17} className="text-[#0058CC]" />
        </div>
        <div className="min-w-0">
          <p className="text-[11px] font-bold uppercase tracking-wide text-[#8E8E93]">{label}</p>
          <p className={`truncate text-[17px] font-bold tabular-nums ${tone || "text-[#1C1C1E]"}`}
            data-testid={`${testId}-value`} aria-busy={loading || undefined}>{loading ? "…" : value}</p>
        </div>
      </div>
    </div>
  );
}
