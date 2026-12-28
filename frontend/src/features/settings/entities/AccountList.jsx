/**
 * AccountList (FASE E-3 / E-2) — daftar akun: siapa bekerja di PT mana, tertaut ke data karyawan atau tidak, dan masih
 * dipakai atau tidak (terakhir masuk). Kolom "Data karyawan" sengaja menampilkan peringatan: akun tanpa tautan itu adalah
 * sumber utama PT akun yang berbeda dari PT penggajian.
 *
 * G7-L6 — 21 tombol saringan (PT, status, peran) menjadi tiga kotak pilihan di satu bilah. Klik baris membuka rincian;
 * semua aksi akun ada di sana, dan **Ubah** juga di barisnya. Kolom PT yang diizinkan dan lini produk ringkas di tabel.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { can, roleLabel } from "../../../config/roles";
import { UserPlus, KeyRound, Power, RotateCcw, LogOut, Pencil } from "lucide-react";

import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useAturanSandi from "../../../hooks/useAturanSandi";
import { formatDate, formatDateTime } from "../../../utils/formatters";
import Rincian from "../Rincian";
import AccountFormDrawer from "./AccountFormDrawer";
import { listUsers, deactivateUser, reactivateUser, resetUserPassword,
  revokeUserSessions, ROLE_OPTIONS, errText } from "./entityApi";
import { askConfirm, askText } from "@/services/confirmService";

const NO_MANAGE = "Peran Anda tidak diberi wewenang mengelola akun/peran ini.";

export default function AccountList({ entities = [], currentUser, selectedEntity,
  onChanged, onError, error: galatAksi = "", onDismissError, bantuan = null, muatUlang = null, versi = 0 }) {
  const minimalSandi = useAturanSandi();
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [cari, setCari] = useState("");
  const [q, setQ] = useState("");                 // `cari` yang sudah ditunda, dikirim ke server
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const [entityFilter, setEntityFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState("");
  const [editing, setEditing] = useState(null);   // {} = akun baru
  const [buka, setBuka] = useState("");           // id akun yang rinciannya terbuka

  // FE-04 — POST /users → user.create · ubah/reset/cabut sesi/aktifkan → user.update · nonaktifkan → user.delete.
  const canAddUser = can(currentUser?.permissions, "user", "create");
  const canEditUser = can(currentUser?.permissions, "user", "update");
  const canDeactivateUser = can(currentUser?.permissions, "user", "delete");
  // PR-T1 — server menolak mengelola akun yang perannya di luar daftar kelola pelaku (`can_manage` per baris).
  const blockedOf = (u) => u.can_manage === false;
  const activeEntities = useMemo(
    () => entities.filter((e) => e.status === "active"), [entities]);

  useEffect(() => {
    const t = setTimeout(() => { setQ((lama) => { if (lama !== cari.trim()) setPage(1); return cari.trim(); }); }, 300);
    return () => clearTimeout(t);
  }, [cari]);

  const saringan = useMemo(() => ({
    ...(q ? { q } : {}),
    ...(role ? { role } : {}),
    ...(status ? { status } : {}),
    ...(entityFilter ? { entity_id: entityFilter } : {}),
  }), [q, role, status, entityFilter]);
  const saring = (atur) => (v) => { atur(v || ""); setPage(1); };
  const tersaring = Object.keys(saringan).length > 0;
  const ulang = () => { setCari(""); setQ(""); setRole(""); setStatus(""); setEntityFilter(""); setPage(1); };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await listUsers({ page, page_size: pageSize, ...saringan });
      setRows(res?.items || []);
      setTotal(res?.total || 0);
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [page, pageSize, saringan]);

  useEffect(() => { load(); }, [load, versi]);

  // ── FASE P6 — Unduh CSV ────────────────────────────────────────────────────
  const entityName = useCallback((id) => {
    if (!id) return "";
    const e = entities.find((x) => x.id === id);
    return e?.short_name || e?.legal_name || "";
  }, [entities]);

  // Penyusur halaman memakai saringan yang SAMA seperti daftar di layar, hanya halamannya yang berjalan.
  const fetchAllAccounts = useCallback(async ({ onProgress, isCancelled } = {}) => {
    const out = [];
    let p = 1;
    for (;;) {
      const res = await listUsers({ ...saringan, page: p, page_size: 200 });
      const items = res?.items || [];
      out.push(...items);
      const grand = res?.total ?? out.length;
      if (typeof onProgress === "function") onProgress(out.length, grand);
      if (items.length === 0 || out.length >= grand || out.length >= 50000) break;
      if (typeof isCancelled === "function" && isCancelled()) break;
      p += 1;
    }
    return out;
  }, [saringan]);

  const ptIzin = (u) => (u.allowed_entity_ids || []).map(entityName).filter(Boolean);
  // FASE L — kosong = boleh SEMUA lini, jangan tampil sebagai sel kosong.
  const lini = (u) => ((u.allowed_line_codes || []).length ? u.allowed_line_codes.join(", ") : "Semua lini");
  const karyawan = (u) => [u.employee?.code, u.employee?.name].filter(Boolean).join(" ");

  const accountCsvColumns = useMemo(() => [
    { key: "name", header: "Nama" },
    { key: "email", header: "Email" },
    { header: "Peran",
      get: (u) => roleLabel(u.role) },
    { header: "Badan Usaha Utama", get: (u) => entityName(u.home_entity_id) },
    { header: "Badan Usaha Diizinkan",
      get: (u) => (u.allowed_entity_ids || []).map(entityName).filter(Boolean).join(", ") },
    { header: "Lini Produk",
      get: (u) => ((u.allowed_line_codes || []).length
        ? (u.allowed_line_codes || []).join(", ") : "Semua lini") },
    { header: "Taut HR",
      get: (u) => (u.hr_link_warning
        ? u.hr_link_warning
        : [u.employee?.code, u.employee?.name].filter(Boolean).join(" ")) },
    { key: "last_login_at", header: "Terakhir Masuk", type: "date" },
    { header: "Sesi Aktif", get: (u) => Boolean(u.has_active_session) },
    { header: "Status", get: (u) => (u.status === "active" ? "Aktif" : "Nonaktif") },
  ], [entityName]);

  const act = async (fn, id, okMsg) => {
    setBusy(id); onDismissError?.();
    try {
      const res = await fn(id);
      onChanged?.(typeof okMsg === "function" ? okMsg(res) : okMsg);
      await load();
    } catch (e) {
      onError?.(errText(e, "Aksi akun gagal."));
    } finally {
      setBusy("");
    }
  };

  const doReset = async (u) => {
    // FASE P5 — kata sandi baru diketik tersamar (`inputType: "password"`), bukan di kotak bawaan peramban.
    const pwd = await askText({
      title: `Setel ulang kata sandi ${u.name}?`,
      message: "Semua sesi lama akun ini dicabut dan dia harus masuk lagi dengan kata sandi baru.",
      reasonLabel: `Kata sandi baru (minimal ${minimalSandi} karakter)`,
      inputType: "password",
      confirmLabel: "Setel Ulang",
      danger: true,
      testId: "account-reset-pwd",
    });
    if (pwd === null) return;
    onDismissError?.();
    if (pwd.length < minimalSandi) {
      onError?.(`Kata sandi baru minimal ${minimalSandi} karakter.`);
      return;
    }
    setBusy(u.id);
    try {
      const res = await resetUserPassword(u.id, pwd);
      onChanged?.(`${res.message} (${res.sessions_revoked} sesi dicabut)`);
    } catch (e) {
      onError?.(errText(e, "Gagal menyetel ulang kata sandi."));
    } finally {
      setBusy("");
    }
  };
  const doRevoke = async (u) => {
    if (!(await askConfirm({ title: `Cabut semua sesi ${u.name}?`,
      message: "Akun ini keluar dari semua perangkat dan harus masuk lagi.", confirmLabel: "Cabut sesi" }))) return;
    act(revokeUserSessions, u.id, (r) => `${r.sessions_revoked} sesi ${u.name} dicabut.`);
  };
  const doDeactivate = async (u) => {
    if (!(await askConfirm({ title: `Nonaktifkan akun ${u.name}?`,
      message: "Akun tidak bisa masuk lagi; datanya tetap tersimpan dan bisa diaktifkan kembali.",
      confirmLabel: "Nonaktifkan", danger: true }))) return;
    act(deactivateUser, u.id, `Akun ${u.name} dinonaktifkan. Datanya tetap tersimpan.`);
  };

  const ubah = (u) => { setBuka(""); setEditing(u); };
  const tombolUbah = (u, testId) => (
    <Button kecil icon={Pencil} testId={testId} disabled={blockedOf(u)} title={blockedOf(u) ? NO_MANAGE : undefined}
      onClick={() => ubah(u)}>Ubah</Button>
  );
  const statusAkun = (u) => (
    <StatusBadge testId={`account-status-pill-${u.id}`} tone={u.status === "active" ? "success" : "neutral"}
      icon={u.status === "active" ? "check" : "ban"} label={u.status === "active" ? "Aktif" : "Nonaktif"} />
  );
  const akun = rows.find((u) => u.id === buka) || null;

  return (
    <div data-testid="account-list-card">
      <ListToolbar testId="account-list" count={`${total} akun`}
        actions={(
          <>
            {muatUlang}
            {canAddUser && (
              <Button jenis="utama" icon={UserPlus} testId="account-add-button" onClick={() => setEditing({})}>Buat Akun</Button>
            )}
          </>
        )}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari nama atau email" testId="account-search-input" />
        <FilterSelect testId="account-status-filter" ariaLabel="Status akun" value={status} onChange={saring(setStatus)}
          options={[{ key: "", label: "Semua status" }, { key: "active", label: "Aktif" }, { key: "inactive", label: "Nonaktif" }]} />
        <FilterSelect testId="account-entity-filter" ariaLabel="PT" value={entityFilter} onChange={saring(setEntityFilter)}
          options={[{ key: "", label: "Semua PT" }, ...activeEntities.map((e) => ({ key: e.id, label: e.short_name || e.legal_name }))]} />
        <FilterSelect testId="account-role-filter" ariaLabel="Peran" value={role} onChange={saring(setRole)}
          options={[{ key: "", label: "Semua peran" }, ...ROLE_OPTIONS.map((r) => ({ key: r.value, label: roleLabel(r.value) }))]} />
        {bantuan}
      </ListToolbar>

      <ResponsiveTable testId="account-list-table" rows={rows} rowKey="id" rowTestId={(u) => `account-row-${u.id}`} what="akun"
        loading={loading} error={error} onRetry={load} filtered={tersaring} onReset={ulang} empty={tersaring ? null : "Belum ada akun."}
        onRowClick={(u) => setBuka(u.id)} activeKey={buka}
        columns={[
          { key: "name", header: "Nama", mobile: "title", render: (u) => (
            <><b>{u.name}</b>{u.hr_link_warning ? (
              <span className="ml-1.5 text-fs-12 font-semibold text-kn-warning-text" title={u.hr_link_warning} data-testid={`account-hr-${u.id}`}>Data karyawan belum cocok</span>) : null}</>) },
          { key: "status", header: "Status", mobile: "badge", render: statusAkun },
          { key: "email", header: "Email", mobile: "subtitle" },
          { key: "role", header: "Peran", priority: 1,
            render: (u) => <span data-testid={`account-role-cell-${u.id}`} title={roleLabel(u.role, true)}>{roleLabel(u.role)}</span> },
          { key: "home_entity_id", header: "PT utama", priority: 2,
            render: (u) => <span data-testid={`account-home-${u.id}`}>{entityName(u.home_entity_id) || "—"}</span> },
          { key: "allowed", header: "PT diizinkan", priority: 4, render: (u) => {
            const pt = ptIzin(u);
            return <span data-testid={`account-allowed-${u.id}`} title={pt.join(", ")}>{pt.length > 1 ? `${pt.length} PT` : pt[0] || "—"}</span>;
          } },
          { key: "last_login_at", header: "Terakhir masuk", priority: 3,
            render: (u) => (u.last_login_at
              ? <span title={formatDateTime(u.last_login_at)}>{formatDate(u.last_login_at)}</span> : "Belum pernah") },
        ]}
        actions={canEditUser ? (u) => tombolUbah(u, `account-edit-${u.id}`) : undefined}
        footer={rows.length > 0 ? (
          <div data-testid="account-list-pager">
            <PaginationBar
              testId="account-pager" label="akun"
              page={page} pageSize={pageSize} total={total}
              hasMore={page * pageSize < total} loading={loading}
              onPrev={() => setPage((p) => Math.max(1, p - 1))}
              onNext={() => setPage((p) => p + 1)}
              onPageSize={(n) => { setPageSize(n); setPage(1); }}
              exportConfig={{ columns: accountCsvColumns, rows,
                fetchAll: fetchAllAccounts, filename: "akun-pengguna" }}
            />
          </div>
        ) : null} />

      <DetailPopup open={!!akun} onClose={() => setBuka("")} error={galatAksi} onDismissError={onDismissError} title={akun?.name || ""} subtitle={akun?.email || ""}
        testId="account-rincian" maxWidth="max-w-xl" badges={akun ? statusAkun(akun) : null}
        footer={akun && (canEditUser || canDeactivateUser) ? (
          <>
            {canDeactivateUser && akun.status === "active" && (
              <Button jenis="bahaya" icon={Power} testId={`account-deactivate-${akun.id}`} disabled={busy === akun.id || blockedOf(akun)}
                title={blockedOf(akun) ? NO_MANAGE : undefined} onClick={() => doDeactivate(akun)}>Nonaktifkan</Button>
            )}
            {canEditUser && akun.status !== "active" && (
              <Button icon={RotateCcw} testId={`account-reactivate-${akun.id}`} disabled={busy === akun.id || blockedOf(akun)}
                title={blockedOf(akun) ? NO_MANAGE : undefined}
                onClick={() => act(reactivateUser, akun.id, `Akun ${akun.name} aktif kembali.`)}>Aktifkan</Button>
            )}
            {canEditUser && akun.has_active_session && (
              <Button icon={LogOut} testId={`account-revoke-${akun.id}`} disabled={busy === akun.id || blockedOf(akun)}
                title={blockedOf(akun) ? NO_MANAGE : undefined} onClick={() => doRevoke(akun)}>Cabut sesi</Button>
            )}
            {canEditUser && (
              <Button icon={KeyRound} testId={`account-reset-${akun.id}`} disabled={busy === akun.id || blockedOf(akun)}
                title={blockedOf(akun) ? NO_MANAGE : undefined} onClick={() => doReset(akun)}>Setel ulang sandi</Button>
            )}
            {canEditUser && (
              <Button jenis="utama" icon={Pencil} testId="account-rincian-ubah" disabled={blockedOf(akun)}
                title={blockedOf(akun) ? NO_MANAGE : undefined} onClick={() => ubah(akun)}>Ubah</Button>
            )}
          </>
        ) : null}>
        {akun ? (
          <Rincian testId="account-rincian-isi" isi={[["Peran", roleLabel(akun.role, true)],
            ["PT utama", entityName(akun.home_entity_id) || "—"], ["PT yang diizinkan", ptIzin(akun).join(", ") || "—"],
            ["Lini produk", lini(akun)], ["Data karyawan", akun.hr_link_warning || karyawan(akun) || "—"],
            ["Terakhir masuk", akun.last_login_at ? formatDateTime(akun.last_login_at) : "Belum pernah"],
            ["Sesi", akun.has_active_session ? "Sedang masuk" : "Tidak ada sesi aktif"]]} />
        ) : null}
        {akun && blockedOf(akun) ? <p className="cfg-pita">{NO_MANAGE}</p> : null}
      </DetailPopup>

      {editing && (
        <AccountFormDrawer
          user={editing.id ? editing : null}
          entities={activeEntities}
          selectedEntity={selectedEntity}
          onClose={() => setEditing(null)}
          onSaved={(msg) => { setEditing(null); onChanged?.(msg); load(); }}
          onError={onError}
          canViewRoles={can(currentUser?.permissions, "permission", "view")}
          canConfigureAi={can(currentUser?.permissions, "ai", "configure")}
        />
      )}
    </div>
  );
}
