/**
 * VehicleLogsView: perjalanan & biaya kendaraan. Tab: Perjalanan, Rekap per kendaraan, Data kendaraan.
 * Saringan kendaraan & bulan berlaku untuk angka di atas, daftar perjalanan, dan rekap. Ketiganya dihitung server atas SEMUA baris yang
 * cocok (PP-05), jadi angkanya selalu cocok dengan barisnya, juga untuk bulan lama.
 */
import { useEffect, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ConfirmModal from "../../components/ConfirmModal";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { MetricRow } from "../../components/ListPageParts";
import ListToolbar from "../../components/ListToolbar";
import PageTabs from "../../components/PageTabs";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import usePagedList from "../../hooks/usePagedList";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatCurrency, formatQty, todayWib } from "../../utils/formatters";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import { fmtDate } from "./pettyCashShared";
import { JENIS, LogFormModal, VehicleFormModal } from "./VehicleLogForms";

const TABS = [
  { key: "logs", label: "Perjalanan" },
  { key: "recap", label: "Rekap per kendaraan" },
  { key: "vehicles", label: "Data kendaraan" },
];
const namaBulan = (b) => new Date(`${b}-15T00:00:00Z`).toLocaleDateString("id-ID", { month: "long", year: "numeric", timeZone: "UTC" });
const emptyLog = () => ({
  vehicle_id: "", no_polisi: "", tanggal: todayWib(),
  km_awal: "", km_akhir: "", bbm: "", tol: "", parkir: "", lain_lain: "",
  tujuan: "", driver: "", pemakai: "", mengetahui: "",
});

const UNDUH = [{ key: "tanggal", header: "Tanggal", type: "date" }, { key: "number", header: "Nomor" }, { key: "tujuan", header: "Tujuan" }, { key: "no_polisi", header: "Kendaraan" },
  { key: "driver", header: "Sopir", get: (r) => r.driver || r.pemakai }, { key: "jarak_tempuh", header: "Jarak (km)", type: "num" }, { key: "total", header: "Biaya (Rp)", type: "num" }];

export default function VehicleLogsView({ currentUser, selectedEntity = "all", entities = [] }) {
  const [tab, setTab] = useState("logs");
  const [vehicles, setVehicles] = useState([]);
  const [summary, setSummary] = useState({ grand_total: 0, count: 0, per_vehicle: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [plat, setPlat] = useState("");
  const [bulan, setBulan] = useState("");
  const [cari, setCari] = useState("");
  const saring = { ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), ...(plat ? { plat } : {}), ...(bulan ? { bulan } : {}) };
  const daftar = usePagedList("/vehicle-usage-logs", { params: saring, search: cari });

  const [logForm, setLogForm] = useState(null);   // null | {} (create/edit)
  const [vehForm, setVehForm] = useState(null);
  const [delTarget, setDelTarget] = useState(null); // {kind, item}
  const canCreate = can(currentUser?.permissions, "vehicle_log", "create");   // Sisir lanjutan gerbang peran (2026-10-21) — /vehicle-usage-logs, /vehicles
  const canManageVeh = can(currentUser?.permissions, "vehicle_log", "update");
  const canDelete = can(currentUser?.permissions, "vehicle_log", "delete");

  useEffect(() => { muat(); }, [selectedEntity, plat, bulan]); // eslint-disable-line react-hooks/exhaustive-deps

  async function muat() {
    setLoading(true);
    try {
      const [v, r] = await Promise.all([
        axios.get(`${API}/vehicles`, { params: saring.entity_id ? { entity_id: saring.entity_id } : {} }),
        axios.get(`${API}/vehicle-usage-logs/summary`, { params: saring }),
      ]);
      setVehicles(Array.isArray(v.data) ? v.data : []);
      setSummary(r.data || {});
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data kendaraan."));
    } finally { setLoading(false); }
  }
  const loadAll = () => { daftar.refresh(); return muat(); };

  async function doDelete() {
    const { kind, item } = delTarget;
    return tutupBilaBerhasil(() => axios.delete(kind === "log" ? `${API}/vehicle-usage-logs/${item.id}` : `${API}/vehicles/${item.id}`), () => {
      setDelTarget(null); notifySuccess("Data dihapus"); loadAll();
    }, "Gagal menghapus.");
  }

  const disaring = !!(plat || bulan);
  const rekap = summary.per_vehicle || [];
  const totalBiaya = summary.grand_total || 0;
  const opsiPlat = (summary.pilihan?.plat || []).map((k) => ({ key: k, label: k }));
  const opsiBulan = (summary.pilihan?.bulan || []).map((k) => ({ key: k, label: namaBulan(k) }));
  const kosongkan = () => { setPlat(""); setBulan(""); setCari(""); };
  const saringan = (
    <>
      <FilterSelect testId="veh-filter-vehicle" ariaLabel="Kendaraan" value={plat} onChange={setPlat} options={[{ key: "", label: "Semua kendaraan" }, ...opsiPlat]} />
      <FilterSelect testId="veh-filter-month" ariaLabel="Bulan" value={bulan} onChange={setBulan} options={[{ key: "", label: "Semua bulan" }, ...opsiBulan]} />
    </>
  );

  return (
    <div data-testid="vehicle-logs-view" className="space-y-4">
      {(daftar.items.length > 0 || vehicles.length > 0) && <ErrorNotice message={error} onRetry={loadAll} onDismiss={() => setError("")} testId="veh-error" />}
      <MetricRow testId="veh-metrics" items={[
        { label: "Kendaraan dipakai", value: loading ? "…" : rekap.length, testId: "veh-metric-count" },
        { label: "Perjalanan", value: loading ? "…" : formatQty(summary.count || 0), testId: "veh-metric-trips" },
        { label: "Jarak", value: loading ? "…" : `${formatQty(rekap.reduce((n, x) => n + (x.jarak || 0), 0))} km`, testId: "veh-metric-km" },
        { label: "Biaya", value: loading ? "…" : formatCurrency(totalBiaya), testId: "veh-metric-cost" },
      ]} />
      <PageTabs testId="veh-tabs" ariaLabel="Kendaraan" value={tab} onChange={setTab}
        tabs={TABS.map((t) => ({ ...t, testId: `veh-tab-${t.key}` }))} aksi={(<>
        {tab !== "vehicles" && canCreate && <Button jenis="utama" icon={Plus} testId="veh-log-create-btn" onClick={() => setLogForm(emptyLog())}>Catat perjalanan</Button>}
        {tab === "vehicles" && canManageVeh && <Button jenis="utama" icon={Plus} testId="veh-create-btn" onClick={() => setVehForm({ no_polisi: "", nama: "", jenis: "mobil", active: true })}>Tambah kendaraan</Button>}
      </>)} />

      {tab === "logs" && (
        <div className="space-y-2">
          <ListToolbar testId="veh-log-toolbar" count={daftar.loading ? "" : `${daftar.total} perjalanan`}>
            <SearchInput value={cari} onChange={setCari} placeholder="Cari tujuan, sopir, atau nomor" testId="veh-log-search" />{saringan}
            <SaringanPt />
          </ListToolbar>
          <ResponsiveTable testId="veh-log" rows={daftar.items} rowKey="id" rowTestId={(r) => `veh-log-row-${r.id}`} footer={<PaginationBar {...propHalaman(daftar)} label="perjalanan" testId="veh-log-halaman" exportSpec={{ tabel: true }}
            exportConfig={{ columns: UNDUH, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "perjalanan-kendaraan" }} />} what="perjalanan" loading={daftar.loading} error={daftar.error} onRetry={loadAll}
            filtered={disaring || !!cari} onReset={kosongkan} empty="Belum ada perjalanan yang dicatat." columns={[
              { key: "tanggal", header: "Tanggal", render: (r) => fmtDate(r.tanggal) },
              { key: "number", header: "Nomor" },
              { key: "tujuan", header: "Tujuan", mobile: "title", wrap: true, mobileWrap: true, lebar: 260, render: (r) => <b>{r.tujuan || "Tujuan belum diisi"}</b> },
              { key: "no_polisi", header: "Kendaraan", mobile: "subtitle" },
              { key: "driver", header: "Sopir", render: (r) => r.driver || r.pemakai },
              { key: "jarak_tempuh", header: "Jarak", align: "right", render: (r) => `${formatQty(r.jarak_tempuh)} km` },
              { key: "total", header: "Biaya", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.total)}</b> },
            ]} actions={(canCreate || canDelete) ? (r) => (
              <div className="flex justify-end gap-1">
                {canCreate && <IconButton icon={Pencil} label={`Ubah ${r.number || ""}`} testId={`veh-log-edit-${r.id}`} onClick={() => setLogForm({ ...r, tanggal: (r.tanggal || "").slice(0, 10) })} />}
                {canDelete && <IconButton icon={Trash2} label={`Hapus ${r.number || ""}`} testId={`veh-log-del-${r.id}`} onClick={() => setDelTarget({ kind: "log", item: r })} />}
              </div>
            ) : undefined} />
        </div>
      )}

      {tab === "recap" && (
        <div className="space-y-2">
          <ListToolbar testId="veh-recap-toolbar" count={loading ? "" : `${rekap.length} kendaraan`}>{saringan}</ListToolbar>
          <ResponsiveTable testId="veh-recap" rows={rekap} rowKey="no_polisi" rowTestId={(p, i) => `veh-recap-${i}`} what="rekap" loading={loading} error={rekap.length ? null : error} onRetry={loadAll} filtered={disaring} onReset={kosongkan}
            empty="Belum ada perjalanan yang dicatat." onRowClick={(p) => { setPlat(p.no_polisi); setTab("logs"); }} columns={[
              { key: "no_polisi", header: "Kendaraan", mobile: "title", render: (p) => <b>{p.no_polisi}</b> },
              { key: "count", header: "Perjalanan", align: "right" },
              { key: "jarak", header: "Jarak", align: "right", render: (p) => `${formatQty(p.jarak)} km` },
              { key: "total", header: "Biaya", align: "right", mobile: "amount", render: (p) => <b>{formatCurrency(p.total)}</b> },
            ]} footer={rekap.length > 0 && <p className="flex justify-between gap-2 px-3 py-2.5 text-fs-13 font-bold"><span>Jumlah biaya</span><span className="tabular-nums" data-testid="veh-recap-grand">{formatCurrency(totalBiaya)}</span></p>} />
        </div>
      )}

      {tab === "vehicles" && (
        <ResponsiveTable testId="veh" rows={vehicles} rowKey="id" rowTestId={(v) => `veh-row-${v.id}`} what="data kendaraan" loading={loading} error={vehicles.length ? null : error} onRetry={loadAll} empty="Belum ada kendaraan yang didaftarkan." columns={[
          { key: "no_polisi", header: "Nomor polisi", mobile: "title", render: (v) => <b>{v.no_polisi}</b> },
          { key: "nama", header: "Nama atau merek", mobile: "subtitle" },
          { key: "jenis", header: "Jenis", render: (v) => JENIS.find((j) => j.value === v.jenis)?.label || v.jenis },
          { key: "active", header: "Status", mobile: "badge", render: (v) => <StatusBadge tone={v.active ? "success" : "neutral"} label={v.active ? "Aktif" : "Tidak dipakai"} /> },
        ]} actions={(canManageVeh || canDelete) ? (v) => (
          <div className="flex justify-end gap-1">
            {canManageVeh && <IconButton icon={Pencil} label={`Ubah ${v.no_polisi}`} testId={`veh-edit-${v.id}`} onClick={() => setVehForm(v)} />}
            {canDelete && <IconButton icon={Trash2} label={`Hapus ${v.no_polisi}`} testId={`veh-del-${v.id}`} onClick={() => setDelTarget({ kind: "vehicle", item: v })} />}
          </div>
        ) : undefined} />
      )}

      {logForm && <LogFormModal form={logForm} setForm={setLogForm} vehicles={vehicles} entities={entities} selectedEntity={selectedEntity} onClose={() => setLogForm(null)} onSaved={(msg) => { notifySuccess(msg); setLogForm(null); loadAll(); }} />}
      {vehForm && <VehicleFormModal form={vehForm} entities={entities} selectedEntity={selectedEntity} onClose={() => setVehForm(null)} onSaved={(msg) => { notifySuccess(msg); setVehForm(null); loadAll(); }} />}

      <ConfirmModal open={!!delTarget} title={delTarget?.kind === "log" ? `Hapus perjalanan ${delTarget.item.number || ""}?` : `Hapus kendaraan ${delTarget?.item.no_polisi || ""}?`}
        message={delTarget?.kind === "log" ? "Catatan perjalanan dan biayanya hilang dari daftar." : "Kendaraan yang sudah punya catatan perjalanan tidak dihapus, hanya ditandai tidak dipakai."}
        confirmLabel="Hapus" danger onConfirm={doDelete} onCancel={() => setDelTarget(null)} testId="veh-del-modal" />
    </div>
  );
}
