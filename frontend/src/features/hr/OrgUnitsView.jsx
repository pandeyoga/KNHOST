import { useEffect, useMemo, useState } from "react";
import apiErrorText from "../../utils/apiError";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import axios, { API } from "../../services/apiClient";
import { Network, Pencil, Plus, Power } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import { HelpTip, ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import TreeCell, { useTreeRows } from "../../components/TreeCell";
import KNSelect from "../../components/KNSelect";
import EntityBadge from "../../components/EntityBadge";
import FormModal from "../../components/FormModal";
import ErrorNotice from "../../components/ErrorNotice";
import ConfirmModal from "../../components/ConfirmModal";
import { can } from "../../config/roles";

const EMPTY = { name: "", code: "", description: "", entity_id: "", parent_id: "", unit_type: "department" };

function Field({ label, req, children }) {
  return (
    <div>
      <label className="field-label">{label} {req && <span className="req">*</span>}</label>
      {children}
    </div>
  );
}

export default function OrgUnitsView({ currentUser, selectedEntity }) {
  const [tree, setTree] = useState([]);
  const [entities, setEntities] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [delTarget, setDelTarget] = useState(null);
  const [cari, setCari] = useState("");

  const canManage = can(currentUser?.permissions, "hr", "manage_org");   // Sisir gerbang peran (2026-10-20) — /hr/org-units

  useEffect(() => { loadAll(); }, [selectedEntity]); // eslint-disable-line

  async function loadAll() {
    setLoading(true);
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
      const [tRes, eRes] = await Promise.all([
        axios.get(`${API}/hr/org-units/tree`, { params }),
        axios.get(`${API}/entities`).catch(() => ({ data: [] })),
      ]);
      setTree(Array.isArray(tRes.data) ? tRes.data : []);
      setEntities(Array.isArray(eRes.data) ? eRes.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat struktur organisasi."));
    } finally {
      setLoading(false);
    }
  }

  function openCreateDept() {
    setEditId(null);
    setForm({ ...EMPTY, unit_type: "department", entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "" });
    setShowForm(true);
  }
  function openCreatePosition(dept) {
    setEditId(null);
    setForm({ ...EMPTY, unit_type: "position", parent_id: dept.id, entity_id: dept.entity_id });
    setShowForm(true);
  }
  function openEdit(unit) {
    setEditId(unit.id);
    setForm({ name: unit.name || "", code: unit.code || "", description: unit.description || "", entity_id: unit.entity_id || "", parent_id: unit.parent_id || "", unit_type: unit.unit_type });
    setShowForm(true);
  }

  async function submit() {
    if (!form.name.trim()) { setError("Nama unit wajib diisi."); return; }
    try {
      if (editId) {
        await axios.patch(`${API}/hr/org-units/${editId}`, { data: { name: form.name, code: form.code, description: form.description } });
        setNotice("Unit organisasi diperbarui.");
      } else {
        await axios.post(`${API}/hr/org-units`, form);
        setNotice(form.unit_type === "department" ? "Departemen dibuat." : "Jabatan dibuat.");
      }
      setShowForm(false); setForm(EMPTY); setEditId(null);
      await loadAll();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menyimpan unit organisasi."));
    }
  }

  // G5-32: hambatan nonaktif dihitung dari pohon yang sudah dimuat (jabatan aktif & karyawan non-keluar).
  const subCount = (delTarget?.children || []).length;
  const empCount = Number(delTarget?.employee_count || 0);
  const delBlocker = [subCount > 0 && `${subCount} jabatan aktif`, empCount > 0 && `${empCount} karyawan aktif`].filter(Boolean).join(" & ");

  async function doDelete(unit) {
    return tutupBilaBerhasil(() => axios.delete(`${API}/hr/org-units/${unit.id}`), () => {
      setNotice(`${unit.name} dinonaktifkan.`);
      setDelTarget(null);
      loadAll();
    }, "Gagal menonaktifkan unit.");
  }

  // G7-L5 — departemen dan jabatannya jadi satu daftar bertingkat yang bisa dilipat dan dicari.
  const semua = useMemo(() => tree.flatMap((d) => [{ ...d, induk: "" }, ...(d.children || []).map((p) => ({ ...p, induk: d.id }))]), [tree]);
  const kata = cari.trim().toLowerCase();
  const cocok = useMemo(() => {
    if (!kata) return semua;
    const kena = semua.filter((u) => `${u.name} ${u.code || ""}`.toLowerCase().includes(kata));
    const id = new Set(kena.flatMap((u) => [u.id, u.induk]));
    return semua.filter((u) => id.has(u.id));
  }, [semua, kata]);
  const pohon = useTreeRows(cocok, { idOf: (u) => u.id, parentOf: (u) => u.induk, all: semua });
  const jabatan = semua.length - tree.length;
  const semuaPt = !selectedEntity || selectedEntity === "all";

  return (
    <div data-testid="org-units-view">
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="org-notice" />
      <ErrorNotice message={error} onRetry={loadAll} onDismiss={() => setError("")} testId="org-error" />
      <ListToolbar testId="org-bilah" count={loading ? null : `${tree.length} departemen, ${jabatan} jabatan`} actions={(
        <>
          {pohon.adaInduk && <Button jenis="teks" testId="org-lipat-semua" onClick={pohon.gantiSemua}>{pohon.adaTerlipat ? "Buka semua" : "Lipat semua"}</Button>}
          <HelpTip label="Struktur organisasi" text="Tiap PT punya departemen, dan tiap departemen punya jabatan. Pilih PT di kanan atas untuk melihat strukturnya." />
          {canManage && <Button jenis="utama" icon={Plus} testId="create-department-button" onClick={openCreateDept}>Tambah departemen</Button>}
        </>
      )}>
        <SearchInput testId="org-cari" value={cari} onChange={setCari} placeholder="Cari departemen atau jabatan" />
      </ListToolbar>

      {/* FASE P4 — form unit organisasi menjadi POP-UP (dulu menyelip di atas pohon
          struktur sehingga hierarkinya terdorong ke bawah). Logika form tidak diubah. */}
      <FormModal
        open={showForm && canManage}
        onClose={() => { setShowForm(false); setEditId(null); }}
        title={editId ? "Ubah unit organisasi" : form.unit_type === "department" ? "Tambah departemen" : "Tambah jabatan"}
        subtitle="PT, departemen, lalu jabatan"
        icon={Network}
        size="md"
        testId="org-form"
        onSubmit={submit}
        submitLabel={editId ? "Simpan perubahan" : "Simpan"}
        submitTestId="submit-org-button"
        cancelTestId="cancel-org-button"
        error={error}
      >
        <div className="grid grid-cols-2 gap-3">
            <Field label="Nama Unit" req>
              <input data-testid="org-name-input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="field" placeholder={form.unit_type === "department" ? "Penjualan" : "Sales Executive"} />
            </Field>
            <Field label="Kode (opsional)">
              <input data-testid="org-code-input" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} className="field" placeholder="Otomatis bila kosong" />
            </Field>
            {!editId && (
              <Field label="PT">
                <KNSelect data-testid="org-entity-select" value={form.entity_id} onValueChange={(v) => setForm({ ...form, entity_id: v })} className="field" placeholder="Pilih PT"
                  options={[{ value: "", label: "PT yang sedang dipilih" }, ...entities.map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.id }))]} />
              </Field>
            )}
            <div className="col-span-2">
              <Field label="Deskripsi">
                <input data-testid="org-desc-input" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="field" placeholder="Deskripsi singkat" />
              </Field>
            </div>
        </div>
      </FormModal>

      <ResponsiveTable halaman={false} testId="org-tree" rows={pohon.rows} loading={loading} what="struktur organisasi" onRowClick={canManage ? openEdit : undefined}
        rowTestId={(u) => `${u.induk ? "org-position" : "org-dept"}-${u.id}`} filtered={Boolean(kata)} onReset={() => setCari("")}
        empty={kata ? "Tidak ada departemen atau jabatan yang cocok." : <EmptyState compact testId="org-empty" title="Belum ada struktur organisasi di PT ini." text="Mulai dari departemen, lalu tambahkan jabatannya." />}
        columns={[
          { key: "name", header: "Departemen dan jabatan", mobile: "title", lebar: 420, render: (u) => (
            <TreeCell pohon={pohon} row={u} label={u.name} testId={`org-lipat-${u.id}`}>{u.induk ? u.name : <b>{u.name}</b>}</TreeCell>) },
          { key: "code", header: "Kode", mobile: "subtitle" },
          semuaPt && { key: "entity_id", header: "PT", render: (u) => <EntityBadge entityId={u.entity_id} /> },
          { key: "description", header: "Deskripsi", priority: 3, lebar: 300 },
          { key: "employee_count", header: "Karyawan", align: "right", priority: 1, render: (u) => u.employee_count || 0 },
        ]}
        actions={canManage ? (u) => (
          <RowMenu label={`Aksi ${u.name}`} testId={`org-menu-${u.id}`} items={[
            !u.induk && { key: "jabatan", label: "Tambah jabatan", icon: Plus, testId: `add-position-${u.id}`, onClick: () => openCreatePosition(u) },
            { key: "ubah", label: "Ubah", icon: Pencil, testId: `edit-org-${u.id}`, onClick: () => openEdit(u) },
            { key: "nonaktif", label: "Nonaktifkan", icon: Power, bahaya: true, testId: `delete-org-${u.id}`, onClick: () => setDelTarget(u) },
          ]} />
        ) : undefined} />

      {/* UAT 24 Okt (audit UI tahap 2) — G5-32: unit yang masih punya jabatan/karyawan aktif tidak bisa dicoba
          dinonaktifkan — dialog menyebut hambatannya & tidak menawarkan tombol merah (dulu kalimat umum + tombol merah
          yang pasti gagal). */}
      <ConfirmModal
        open={!!delTarget && !delBlocker}
        title={`Nonaktifkan ${delTarget?.name || "unit"}?`}
        message="Unit ini tidak dipakai lagi untuk penempatan karyawan baru."
        confirmLabel="Nonaktifkan"
        danger
        onConfirm={() => doDelete(delTarget)}
        onCancel={() => setDelTarget(null)}
        testId="org-delete-modal"
      />
      <ConfirmModal
        open={!!delTarget && !!delBlocker}
        title={`${delTarget?.name || "Unit"} belum bisa dinonaktifkan`}
        message={`Unit ini masih punya ${delBlocker}. Pindahkan atau nonaktifkan dulu, lalu coba lagi.`}
        confirmLabel="Mengerti"
        cancelLabel="Tutup"
        onConfirm={() => setDelTarget(null)}
        onCancel={() => setDelTarget(null)}
        testId="org-delete-blocked-modal"
      />
    </div>
  );
}
