import { useEffect, useMemo, useState } from "react";
import apiErrorText from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { Plus, Power, RefreshCw } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import { usePagedList } from "../../hooks/usePagedList";
import { StatusKaryawan, pilihanStatus } from "./hrShared";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import ConfirmModal from "../../components/ConfirmModal";
import { formatCurrency } from "../../utils/formatters";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import { EmployeeFormDrawer } from "./EmployeeFormDrawer";
import Employee360Panel from "./Employee360Panel";
import { can, roleLabel } from "../../config/roles";
import { CSV_KARYAWAN, unduhExcel } from "./hrCsv";

const EMP_TYPE_LABEL = { tetap: "Tetap", kontrak: "Kontrak", harian: "Harian", borongan: "Borongan" };

export default function EmployeesView({ currentUser, selectedEntity }) {
  const semuaPt = !selectedEntity || selectedEntity === "all";
  const [departments, setDepartments] = useState([]);
  const [positions, setPositions] = useState([]);
  const [entities, setEntities] = useState([]);
  const [users, setUsers] = useState([]);
  const [shifts, setShifts] = useState([]);
  const [settings, setSettings] = useState({});
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [filterDept, setFilterDept] = useState("");
  const [filterStatus, setFilterStatus] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editEmployee, setEditEmployee] = useState(null);
  const [deactivateTarget, setDeactivateTarget] = useState(null);
  const [detailId, setDetailId] = useState(null);

  // Sisir gerbang peran (2026-10-20): buat = hr.create, ubah = hr.update, resign/nonaktif = hr.delete.
  const canManage = can(currentUser?.permissions, "hr", "create");
  const canUpdate = can(currentUser?.permissions, "hr", "update");
  const canDeactivate = can(currentUser?.permissions, "hr", "delete");

  const saring = useMemo(() => ({ ...(semuaPt ? {} : { entity_id: selectedEntity }), ...(filterDept ? { department_id: filterDept } : {}), ...(filterStatus ? { status: filterStatus } : {}) }),
    [semuaPt, selectedEntity, filterDept, filterStatus]);
  const daftar = usePagedList("/hr/employees", { params: saring, search, pageSize: 50 });

  useEffect(() => { loadAll(); }, [selectedEntity]); // eslint-disable-line

  // Daftar karyawannya sendiri berhalaman dari server (`daftar`); di sini pilihan untuk saringan dan formulir.
  async function loadAll() {
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
      const [orgRes, entRes, usrRes, setRes, sumRes, shiftRes] = await Promise.all([
        axios.get(`${API}/hr/org-units`, { params }),
        axios.get(`${API}/entities`).catch(() => ({ data: [] })),
        // K-SDM-01 — Finance kini membuka Karyawan tanpa izin akun pengguna: daftar akun (untuk "Tautkan ke Akun
        // Pengguna") hanya diminta bila berizin `user.view` (dulu 403 di setiap muat).
        can(currentUser?.permissions, "user", "view")
          ? axios.get(`${API}/users`).catch(() => ({ data: [] })) : Promise.resolve({ data: [] }),
        axios.get(`${API}/hr/settings`).catch(() => ({ data: {} })),
        axios.get(`${API}/hr/summary`, { params }).catch(() => ({ data: null })),
        axios.get(`${API}/hr/shifts`, { params }).catch(() => ({ data: [] })),
      ]);
      const org = Array.isArray(orgRes.data) ? orgRes.data : [];
      setDepartments(org.filter((u) => u.unit_type === "department" && u.status === "active"));
      setPositions(org.filter((u) => u.unit_type === "position" && u.status === "active"));
      setEntities(Array.isArray(entRes.data) ? entRes.data : []);
      setUsers(Array.isArray(usrRes.data) ? usrRes.data : []);
      setSettings(setRes.data || {});
      setSummary(sumRes.data || null);
      setShifts((Array.isArray(shiftRes.data) ? shiftRes.data : []).filter((s) => s.status === "active"));
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data karyawan."));
    }
  }
  const muatUlang = () => { loadAll(); daftar.refresh(); };

  function openCreate() { setEditEmployee(null); setDrawerOpen(true); }
  function openEdit(emp) { setEditEmployee(emp); setDrawerOpen(true); }

  async function doDeactivate(emp) {
    return tutupBilaBerhasil(() => axios.delete(`${API}/hr/employees/${emp.id}`), () => {
      setNotice(`${emp.name} ditandai keluar.`);
      setDeactivateTarget(null);
      muatUlang();
    }, "Gagal menonaktifkan karyawan.");
  }

  const tersaring = Boolean(search || filterDept || filterStatus);
  const reset = () => { setSearch(""); setFilterDept(""); setFilterStatus(""); };

  return (
    <div data-testid="employees-view">
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="employee-notice" />
      <ErrorNotice message={error} onRetry={muatUlang} onDismiss={() => setError("")} testId="employee-error" />
      <ListToolbar testId="employee-bilah" count={daftar.raw ? (
        <span data-testid="stat-total-employees">{daftar.total} karyawan{!tersaring && summary ? <span className="text-kn-text-2" data-testid="stat-linked-accounts">, {summary.linked_accounts ?? 0} punya akun</span> : null}</span>) : null}
        actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="employee-refresh" onClick={muatUlang} />
            {canManage && <Button jenis="utama" icon={Plus} testId="create-employee-button" onClick={openCreate}>Tambah karyawan</Button>}
          </>
        )}>
        <SearchInput testId="employee-search" value={search} onChange={setSearch} placeholder="Cari nama, kode, NIK, atau jabatan" />
        <FilterSelect testId="employee-filter-dept" ariaLabel="Departemen" value={filterDept} onChange={(v) => setFilterDept(v || "")}
          options={[{ key: "", label: "Semua departemen" }, ...departments.map((d) => ({ key: d.id, label: d.name }))]} />
        <FilterSelect testId="employee-filter-status" ariaLabel="Status" value={filterStatus} onChange={(v) => setFilterStatus(v || "")}
          options={pilihanStatus({ active: "Aktif", inactive: "Nonaktif", resigned: "Keluar" }, daftar.raw)} />
      </ListToolbar>
      <ResponsiveTable testId="employees-table" rows={daftar.items} loading={daftar.loading} error={daftar.error} onRetry={daftar.refresh} what="karyawan"
        rowTestId={(e) => `employee-row-${e.id}`} onRowClick={(e) => setDetailId(e.id)} filtered={tersaring} onReset={reset}
        empty={tersaring ? "Tidak ada karyawan yang cocok." : <EmptyState compact testId="employees-empty" title="Belum ada karyawan di PT ini." text={canManage ? "Mulai dari tombol Tambah karyawan." : undefined} />}
        columns={[
          { key: "code", header: "Kode", mobile: "subtitle", render: (e) => <b className="text-kn-action">{e.code}</b> },
          { key: "name", header: "Nama", mobile: "title", lebar: 195, render: (e) => <><b title={e.name}>{e.name}</b> {semuaPt && <EntityBadge entityId={e.entity_id} />}</> },
          { key: "position_name", header: "Jabatan", mobile: "subtitle", lebar: 155 },
          { key: "department_name", header: "Departemen", mobile: "field", priority: 2, lebar: 150 },
          { key: "employment_type", header: "Tipe", priority: 3, render: (e) => EMP_TYPE_LABEL[e.employment_type] || e.employment_type || "—" },
          { key: "akun", header: "Akun", mobile: "field", priority: 4, render: (e) => (e.has_account ? roleLabel(e.user_role) : <span className="text-kn-text-2">Tanpa akun</span>) },
          { key: "base_salary", header: "Gaji pokok", align: "right", mobile: "amount", render: (e) => (e.pii_redacted ? "•••" : formatCurrency(e.base_salary)) },
          { key: "status", header: "Status", mobile: "badge", render: (e) => <StatusKaryawan status={e.status} testId={`employee-status-${e.id}`} /> },
        ]}
        actions={(e) => (
          <span className="inline-flex items-center gap-1.5">
            {canUpdate && <Button kecil testId={`edit-employee-${e.id}`} onClick={() => openEdit(e)}>Ubah</Button>}
            <RowMenu label={`Aksi lain ${e.name}`} testId={`employee-menu-${e.id}`} items={[
              { key: "rincian", label: "Buka rincian", testId: `detail-employee-${e.id}`, onClick: () => setDetailId(e.id) },
              canDeactivate && e.status !== "resigned" && { key: "keluar", label: "Tandai keluar", icon: Power, bahaya: true, testId: `deactivate-employee-${e.id}`, onClick: () => setDeactivateTarget(e) },
            ]} />
          </span>
        )}
        footer={<PaginationBar {...propHalaman(daftar)}
          exportConfig={{ columns: CSV_KARYAWAN, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "karyawan" }}
          exportSpec={unduhExcel("hr_employees", "karyawan", [filterStatus && ["status", "eq", filterStatus]], Boolean(search || filterDept))} testId="employees-pager" label="karyawan" />} />

      {detailId && (
        <Employee360Panel employeeId={detailId} currentUser={currentUser} onError={setError}
          onBack={() => { setDetailId(null); muatUlang(); }}
          onEdit={(e) => { setDetailId(null); openEdit(e); }} />
      )}

      <EmployeeFormDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        onSaved={(msg) => { setNotice(msg); muatUlang(); }}
        editEmployee={editEmployee}
        departments={departments}
        positions={positions}
        entities={entities}
        users={users}
        settings={settings}
        shifts={shifts}
        defaultEntity={selectedEntity}
      />

      <ConfirmModal
        open={!!deactivateTarget}
        title={`Tandai ${deactivateTarget?.name || "karyawan"} keluar?`}
        message="Karyawan akan ditandai Keluar dan tidak muncul di daftar aktif. Anda dapat mengubah statusnya kembali lewat Ubah."
        confirmLabel="Tandai keluar"
        danger
        onConfirm={() => doDeactivate(deactivateTarget)}
        onCancel={() => setDeactivateTarget(null)}
        testId="employee-deactivate-modal"
      />
    </div>
  );
}
