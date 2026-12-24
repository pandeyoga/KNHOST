/**
 * RoleAccessPanel — tab "Peran & Hak Akses": daftar peran (bawaan + kustom),
 * jumlah akun, ringkasan tingkat akses, dan pintu ke editor.
 *
 * Pola UI 16 Nov (`docs/blueprint/04_POLA_UI.md`, pemilik M43): SATU bilah daftar (cari · jumlah · (?) · muat ulang ·
 * + Buat Peran Baru) — dua bilah penjelasan panjang pindah ke ikon ?, tombol muat ulang tidak lagi sendirian di satu
 * baris. G7-L6 — tabel: jumlah modul per tingkat akses sejajar di kolomnya, tiap baris punya tombol Ubah.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, Lock, Pencil, Copy, RefreshCw } from "lucide-react";

import RoleEditorDrawer from "./RoleEditorDrawer";
import Button, { IconButton } from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { HelpTip, ListToolbar, SearchInput } from "../../../components/ListPageParts";
import { accessModules, accessRolesFull, errText } from "./entityApi";

const NO_MANAGE_HINT = "Peran Anda tidak diberi wewenang mengelola akun/peran ini.";
const BANTUAN = "Peran menentukan modul mana yang boleh dilihat dan dikelola. Tingkat per modul: Tidak ada (menu "
  + "tersembunyi) · Lihat saja (baca tanpa tombol ubah) · Semua aksi; bila hanya sebagian aksi yang diberikan, modul "
  + "berlencana Sebagian (rinciannya di \"Rinci\"). Notifikasi mengikuti pengaturan ini — pengguna hanya menerima "
  + "pemberitahuan untuk layar yang boleh dibukanya. Buat peran kustom bila peran bawaan tidak pas — misalnya \"Staf "
  + "Penagihan\" yang hanya butuh piutang & pelanggan.";

/** Jumlah modul per tingkat akses. PR-T5 — tingkat yang hanya sebagian dihitung terpisah. */
export function hitungTingkat(role) {
  const lv = Object.values(role.levels || {});
  const n = (k) => lv.filter((x) => x.level === k && !x.partial).length;
  return { manage: n("manage"), partial: lv.filter((x) => x.partial).length, view: n("view"), none: n("none") };
}

/** Tabel peran (G7-L6): angka akses sejajar di kolomnya, tombol Ubah & Duplikat di tiap baris; klik baris = membuka peran. */
function TabelPeran({ rows, testId, onOpen, duplicate, canManage, empty, filtered, onReset }) {
  const angka = (kunci, header) => ({ key: kunci, header, align: "right", priority: 3, render: (r) => (
    <span data-testid={`role-card-count-${kunci}-${r.id}`} title={`${hitungTingkat(r)[kunci]} modul`}>{hitungTingkat(r)[kunci]}</span>
  ) });
  return (
    <ResponsiveTable testId={testId} rows={rows} rowKey="id" rowTestId={(r) => `role-card-${r.id}`} what="peran" empty={filtered ? null : empty}
      filtered={filtered} onReset={onReset} onRowClick={onOpen}
      columns={[
        { key: "label", header: "Peran", mobile: "title", render: (r) => (
          <span className="inline-flex flex-wrap items-center gap-1.5" title={r.description || undefined}>
            <b data-testid={`role-card-label-${r.id}`}>{r.label}</b>
            {r.locked && <span className="badge-red"><Lock size={11} /> dikunci</span>}
            {r.modified && <span className="badge-orange" data-testid={`role-card-modified-${r.id}`}>diubah dari bawaan</span>}
            {r.can_manage === false && !r.locked && (
              <span className="badge-muted" title={NO_MANAGE_HINT} data-testid={`role-card-no-manage-${r.id}`}>hanya baca</span>
            )}
          </span>
        ) },
        { key: "jangkauan", header: "Melihat data", mobile: "subtitle", priority: 2, render: (r) => (
          <>
            {r.cross_entity ? <span data-testid={`role-card-cross-${r.id}`}>Semua PT</span> : "PT yang ditugaskan"}
            {r.base_role_label ? ` · peran dasar ${r.base_role_label}` : ""}
          </>
        ) },
        { key: "users", header: "Akun", align: "right", mobile: "amount", render: (r) => (
          <span data-testid={`role-card-users-${r.id}`}>{r.users}<span className="sm:hidden"> akun</span></span>
        ) },
        angka("manage", "Semua aksi"), angka("partial", "Sebagian"), angka("view", "Lihat saja"), angka("none", "Tidak ada"),
      ]}
      actions={(r) => (
        <span className="inline-flex items-center gap-1.5">
          <Button kecil icon={canManage && r.can_manage !== false && !r.locked ? Pencil : null} testId={`role-card-edit-${r.id}`}
            onClick={() => onOpen(r)}>{canManage && r.can_manage !== false && !r.locked ? "Ubah" : "Lihat"}</Button>
          {duplicate && !r.locked ? (
            <IconButton kecil icon={Copy} label={`Duplikat ${r.label}`} testId={`role-card-duplicate-${r.id}`} onClick={() => duplicate(r)} />
          ) : null}
        </span>
      )} />
  );
}

export default function RoleAccessPanel({ canManage, onChanged, onError, onOpenAccounts }) {
  const [roles, setRoles] = useState([]);
  const [modules, setModules] = useState([]);
  const [labels, setLabels] = useState({});
  const [loading, setLoading] = useState(true);
  const [canEditAssignable, setCanEditAssignable] = useState(false);
  const [editor, setEditor] = useState(null);   // null | {} (baru) | {template} (duplikat) | role
  const [q, setQ] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [full, m] = await Promise.all([accessRolesFull(), accessModules()]);
      const r = full.roles;
      setRoles(r); setModules(m.modules || []); setCanEditAssignable(full.canEditAssignable);
      setLabels({ resource_labels: m.resource_labels || {}, action_labels: m.action_labels || {} });
      return r;
    } catch (e) { onError?.(errText(e, "Gagal memuat daftar peran.")); return null; }
    finally { setLoading(false); }
  }, [onError]);

  useEffect(() => { load(); }, [load]);

  const duplicate = canManage ? (r) => setEditor({ template: r }) : null;
  const refreshEditor = async (msg) => {
    onChanged?.(msg);
    const list = await load();
    const cur = list?.find((x) => x.id === editor?.id);
    setEditor(cur || null);
  };

  const term = q.trim().toLowerCase();
  const shown = useMemo(() => (term ? roles.filter((r) => [r.label, r.name, r.id, r.description]
    .some((v) => String(v || "").toLowerCase().includes(term))) : roles), [roles, term]);
  const customs = shown.filter((r) => r.custom);
  const builtins = shown.filter((r) => !r.custom);

  return (
    <div data-testid="role-access-panel">
      <ListToolbar testId="role-toolbar" count={loading ? null : `${shown.length} peran`}
        actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="role-access-refresh" disabled={loading} onClick={() => load()} />
            {canManage && (
              <Button jenis="utama" icon={Plus} testId="role-create-button" onClick={() => setEditor({})}>Buat Peran Baru</Button>
            )}
          </>
        )}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari peran" testId="role-search" />
        <HelpTip text={BANTUAN} testId="role-access-help" label="Tentang peran & hak akses" />
      </ListToolbar>

      {loading ? <p className="cfg-hint" data-testid="role-access-loading">Memuat peran…</p> : (
        <>
          <section className="cfg-section" data-testid="role-custom-grid">
            <h4 className="cfg-section-title">Peran buatan sendiri ({customs.length})</h4>
            <TabelPeran testId="role-custom" rows={customs} onOpen={setEditor} duplicate={duplicate} canManage={canManage}
              filtered={!!term} onReset={() => setQ("")}
              empty="Belum ada peran buatan sendiri. Salin peran bawaan yang paling mirip, lalu sesuaikan modulnya." />
          </section>
          <section className="cfg-section" data-testid="role-builtin-grid">
            <h4 className="cfg-section-title">Peran bawaan ({builtins.length})</h4>
            <TabelPeran testId="role-builtin" rows={builtins} onOpen={setEditor} duplicate={duplicate} canManage={canManage}
              filtered={!!term} onReset={() => setQ("")} empty="Tidak ada peran bawaan." />
          </section>
        </>
      )}

      {editor && (
        <RoleEditorDrawer key={`${editor.id || editor.template?.id || "new"}:${editor.version || ""}`}
                          role={editor.id ? editor : null} template={editor.template || null} roles={roles} modules={modules} labels={labels}
                          canEditAssignable={canEditAssignable} canFollow={canManage} canManage={canManage}
                          onOpenAccounts={onOpenAccounts ? () => { setEditor(null); onOpenAccounts(); } : undefined}
                          onClose={() => setEditor(null)}
                          onSaved={(msg) => { setEditor(null); onChanged?.(msg); load(); }}
                          onRefresh={refreshEditor}
                          onError={onError} />
      )}
    </div>
  );
}
