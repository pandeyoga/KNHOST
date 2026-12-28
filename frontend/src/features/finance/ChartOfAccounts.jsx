/**
 * ChartOfAccounts (EPIC7-C) — Bagan Akun / Chart of Accounts.
 * Akses admin/manager (permission "accounting"). Sumber: /api/gl/accounts.
 *
 * Fase 3 · P4 (L-03) — form Tambah Akun (dulu inline di atas tabel), Ubah Akun & Detail Akun kini pop-up baku
 * (FormModal/DetailModal) di `ChartOfAccountsParts.jsx`; banner "paling nyaman di desktop" di HP (L-04 kelas C).
 *
 * Pola UI 16 Nov (04_POLA_UI §2.A · masukan pemilik M36/M37):
 *  · Kepala SATU baris "Bagan Akun · {lingkup}" — penjelasan lingkup (dulu bilah ungu panjang) di ikon ?.
 *  · Lingkup MENGIKUTI PT di bilah atas (prinsip §1.7): satu PT → bagan PT itu; "Semua PT" → Template Global. Deret chip
 *    Lingkup (ungu, PT dobel dengan bilah atas) dicabut; "Template Global" saat satu PT dipilih = satu pilihan dropdown
 *    di bilah daftar.
 *  · Kartu angka = saringan cepat (klik → daftar tersaring; klik lagi → semua). Kartu gabungan "Aset / Beban" &
 *    "Kewajiban / Ekuitas" (tidak bisa ditindak) dicabut — jumlah per tipe kini di dropdown Tipe.
 *  · SATU bilah daftar: cari · tipe · lingkup · jumlah · muat ulang · + Tambah Akun.
 *
 * G7-L5 — satu tabel bertingkat menurut induk akun yang bisa dilipat (dulu satu tabel per tipe). Lencana yang sama di semua
 * baris ("global", "Dipakai <PT>") dihapus: hanya yang berbeda ditulis (khusus PT, tidak dipakai, akun kontrol). Menyalakan /
 * mematikan akun untuk satu PT, ubah, dan hapus ada di menu baris; klik baris = rincian & riwayat.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Plus, BookOpen, Pencil, Trash2, Layers, Building2, History, Power, PowerOff } from "lucide-react";
import { can } from "../../config/roles";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import TreeCell, { useTreeRows } from "../../components/TreeCell";
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import { entityShortById } from "../../utils/entityLabel";
import {
  TYPE_META, TYPE_ORDER, AddAccountModal, EditAccountModal, AccountDetailModal,
} from "./ChartOfAccountsParts";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyDelete, moneyPatch } from "../../utils/moneyRequest";
import { askConfirm } from "../../services/confirmService";

const GLOBAL_LABEL = "Template Global";

/** Penjelasan lingkup (dulu bilah ungu permanen) — kini di ikon ? kepala halaman. */
export function teksLingkup(scopeEntityId, scopeLabel) {
  if (!scopeEntityId) {
    return `${GLOBAL_LABEL}: bagan akun bersama seluruh grup. Akun yang ditambah di sini dipakai semua PT. Pilih satu PT `
      + "di bilah atas untuk melihat bagan PT itu — akun khusus PT dan akun yang dimatikan hanya untuk PT itu.";
  }
  return `Bagan ${scopeLabel}: akun tanpa keterangan adalah warisan template grup (dipakai apa adanya); akun `
    + `"khusus PT" hanya untuk ${scopeLabel}. Menu di ujung baris menyalakan/mematikan akun hanya untuk PT ini — `
    + "PT lain tidak terpengaruh, dan kode akun tetap bersama sehingga jurnal lama tetap sah. Template Global bisa dibuka "
    + "dari dropdown Lingkup di bilah daftar.";
}

export default function ChartOfAccounts({ entities = [], currentUser, selectedEntity = "all" }) {
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filterType, setFilterType] = useState("");
  const [kind, setKind] = useState("");   // saringan cepat dari kartu angka: "" | postable | inactive | override
  const [q, setQ] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editAcc, setEditAcc] = useState(null);
  const [detailAcc, setDetailAcc] = useState(null);
  const canAudit = can(currentUser?.permissions, "audit", "view");
  // Pelatihan 18 Nov (F16) — Finance hanya MELIHAT Bagan Akun (K-09, izin `accounting.view`): tombol tambah/ubah/hapus/
  // pakai-di-PT memanggil endpoint ber-izin `accounting.manage` (403 untuk Finance) → disembunyikan. Pemanggil tanpa
  // data izin (komponen lama) tetap melihat tombolnya; server tetap menegakkan.
  const bolehUbah = !currentUser?.permissions || can(currentUser.permissions, "accounting", "manage");
  // M37 — lingkup mengikuti PT di bilah atas (`selectedEntity`: id PT atau "all"); `globalView` = pilihan
  // "Template Global" di dropdown Lingkup saat satu PT dipilih. Ganti PT di bilah atas → kembali ke bagan PT itu.
  const ptId = typeof selectedEntity === "string"
    ? (selectedEntity === "all" ? "" : selectedEntity)
    : (selectedEntity?.id || "");
  const [globalView, setGlobalView] = useState(false);
  useEffect(() => { setGlobalView(false); setKind(""); }, [ptId]);
  const scopeEntityId = ptId && !globalView ? ptId : "";
  // FASE E-4 (E4.4) — pemakaian akun per badan usaha
  const [togglingCode, setTogglingCode] = useState("");
  // PK-12 — tulis ke /api/gl/ ber-Idempotency-Key; tombol hapus mati selama menunggu jawaban.
  const [deletingCode, setDeletingCode] = useState("");
  const deleteIntent = useIntentKey("coad");
  const toggleIntent = useIntentKey("coat");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = scopeEntityId ? { entity_id: scopeEntityId } : {};
      const res = await axios.get(`${API}/gl/accounts`, { params });
      setAccounts(Array.isArray(res.data) ? res.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat bagan akun."));
    } finally {
      setLoading(false);
    }
  }, [scopeEntityId]);

  useEffect(() => { load(); }, [load]);

  const ptLabel = useMemo(() => (ptId ? entityShortById(entities, ptId, "PT ini") : ""), [ptId, entities]);
  const scopeLabel = scopeEntityId ? ptLabel : GLOBAL_LABEL;

  const parentOptions = useMemo(
    () => [{ value: "", label: "— Tanpa induk (root) —" },
      ...accounts.map((a) => ({ value: a.code, label: `${a.code} — ${a.name}` }))],
    [accounts]);

  const stats = useMemo(() => {
    const byType = {};
    TYPE_ORDER.forEach((t) => { byType[t] = 0; });
    accounts.forEach((a) => { byType[a.type] = (byType[a.type] || 0) + 1; });
    return {
      total: accounts.length,
      postable: accounts.filter((a) => a.is_postable).length,
      inactive: accounts.filter((a) => a.is_active === false).length,
      override: scopeEntityId ? accounts.filter((a) => a.entity_id === scopeEntityId).length : 0,
      byType,
    };
  }, [accounts, scopeEntityId]);

  const { urut, cocok } = useMemo(() => {
    const t = q.trim().toLowerCase();
    const pass = {
      postable: (a) => a.is_postable,
      inactive: (a) => a.is_active === false,
      override: (a) => Boolean(scopeEntityId) && a.entity_id === scopeEntityId,
    }[kind] || (() => true);
    const semua = [...accounts].sort((x, y) => (x.code > y.code ? 1 : -1));
    return { urut: semua, cocok: semua.filter((a) => (!filterType || a.type === filterType) && pass(a)
      && (!t || `${a.code} ${a.name}`.toLowerCase().includes(t))) };
  }, [accounts, filterType, q, kind, scopeEntityId]);
  const pohon = useTreeRows(cocok, { idOf: (a) => a.code, parentOf: (a) => a.parent_code || "", all: urut });
  const disaring = Boolean(q || filterType || kind);
  const bersihkan = () => { setQ(""); setFilterType(""); setKind(""); };

  // Pelatihan 18 Nov (K01) — hapus akun dulu tanpa konfirmasi (sekali klik ikon sampah = akun hilang), dan di bagan PT
  // tombolnya juga tampil untuk akun warisan Template Global: klik → server diminta menghapus akun TEMPLATE (semua PT;
  // akun baku ditolak 400). Kini tombol hanya untuk baris milik lingkup yang dibuka (bagan PT: baris "khusus PT";
  // Template Global: akun bukan baku) dan ada konfirmasi yang menyebut akibatnya.
  const removeAccount = async (acc) => {
    if (deletingCode) return;
    const milikPt = Boolean(acc.entity_id);
    const ok = await askConfirm({
      title: `Hapus akun ${acc.code} · ${acc.name}?`,
      message: milikPt
        ? `Akun ini dihapus dari bagan ${scopeLabel}. PT lain tidak terpengaruh. Akun yang sudah dipakai jurnal atau `
          + "Pemetaan Akun tidak bisa dihapus — nonaktifkan saja."
        : "Akun ini dihapus dari Template Global, jadi hilang dari bagan SEMUA PT. Akun yang sudah dipakai jurnal atau "
          + "Pemetaan Akun tidak bisa dihapus — nonaktifkan saja.",
      confirmLabel: "Hapus akun", danger: true, testId: "coa-delete-confirm",
    });
    if (!ok) return;
    setError(""); setDeletingCode(acc.code);
    try {
      // Kalau kita di scope PT dan akun yg dihapus punya entity_id = scope → hapus override.
      // Kalau template global (entity_id null) → hapus dari template global.
      const params = acc.entity_id ? { entity_id: acc.entity_id } : {};
      await deleteIntent.send({ id: acc.code, aksi: "delete", ...params },
        (k) => moneyDelete(`${API}/gl/accounts/${acc.code}`, k, { params }));
      await load();
    } catch (err) {
      setError(apiErrorText(err, "Gagal menghapus akun."));
    } finally { setDeletingCode(""); }
  };

  // FASE E-4 (E4.4) — nyalakan/matikan akun HANYA untuk badan usaha yang sedang dibuka.
  // Sebelumnya pengguna harus membuka modal dan menebak bahwa mencentang "aktif" akan
  // melahirkan override; sekarang satu tombol dengan akibat yang tertulis jelas.
  const toggleEntityActive = async (acc) => {
    if (!scopeEntityId) return;
    setError(""); setTogglingCode(acc.code);
    try {
      const next = acc.is_active === false;
      const body = { name: acc.name, is_active: next };
      await toggleIntent.send({ id: acc.code, entity_id: scopeEntityId, ...body },
        (k) => moneyPatch(`${API}/gl/accounts/${acc.code}`, body, k, { params: { entity_id: scopeEntityId } }));
      setNotice(next
        ? `Akun ${acc.code} sekarang dipakai ${scopeLabel}.`
        : `Akun ${acc.code} tidak dipakai ${scopeLabel} lagi (badan usaha lain tidak terpengaruh).`);
      setTimeout(() => setNotice(""), 4000);
      await load();
    } catch (err) {
      setError(apiErrorText(err, "Gagal mengubah pemakaian akun di badan usaha ini."));
    } finally { setTogglingCode(""); }
  };

  // Kartu angka = saringan cepat (pola UI §1.5): klik → daftar tersaring, klik lagi → semua.
  const cards = [
    { k: "total", label: "Total akun", value: stats.total, icon: BookOpen, kind: "" },
    { k: "postable", label: "Akun detail (bisa diposting)", value: stats.postable, icon: Layers, kind: "postable" },
    ...(scopeEntityId
      ? [{ k: "override", label: `Khusus ${scopeLabel}`, value: stats.override, icon: Building2, kind: "override" },
        { k: "inactive", label: `Tidak dipakai ${scopeLabel}`, value: stats.inactive, icon: PowerOff, kind: "inactive" }]
      : [{ k: "inactive", label: "Nonaktif", value: stats.inactive, icon: PowerOff, kind: "inactive" }]),
  ];

  return (
    <div data-testid="coa-view">
      <DesktopOnlyNotice testId="coa-desktop-notice" what="Bagan Akun" hint="Semua fungsi tetap bisa dipakai di HP." />
      <PageHeader icon={BookOpen} testId="coa-header" help={teksLingkup(scopeEntityId, scopeLabel)}
        title={<span data-testid="coa-title">Bagan Akun <span className="font-normal text-kn-text-2">· {scopeLabel}</span></span>} />

      <div className="mb-3"><MetricRow testId="coa-kpis" items={cards.map((c) => ({
        label: c.label, value: c.value, icon: c.icon, testId: `coa-kpi-${c.k}`,
        active: Boolean(c.kind) && kind === c.kind,
        onClick: () => setKind(kind === c.kind ? "" : c.kind),
      }))} /></div>

      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="coa-notice" />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="coa-error" />

      <div className="mt-3">
        <ListToolbar testId="coa-toolbar" count={loading ? null : `${cocok.length} akun`}
          actions={(
            <>
              {pohon.adaInduk && <Button jenis="teks" onClick={pohon.gantiSemua} testId="coa-lipat-semua">{pohon.adaTerlipat ? "Buka semua" : "Lipat semua"}</Button>}
              <IconButton icon={RefreshCw} label="Muat ulang" testId="coa-refresh" onClick={load} />
              {bolehUbah && <Button jenis="utama" icon={Plus} testId="coa-add-toggle" onClick={() => setShowForm(true)}>Tambah akun</Button>}
            </>
          )}>
          <SearchInput testId="coa-search" placeholder="Cari kode atau nama akun" value={q} onChange={setQ} />
          <FilterSelect testId="coa-filter-type" ariaLabel="Tipe akun" value={filterType} onChange={(v) => setFilterType(v || "")}
            options={[{ key: "", label: "Semua tipe", count: stats.total },
              ...TYPE_ORDER.map((t) => ({ key: t, label: TYPE_META[t].label, count: stats.byType[t] || 0 }))]} />
          {/* M37 — satu PT di bilah atas: lingkup = PT itu; Template Global = satu pilihan di sini (bukan deret chip). */}
          {ptId && (
            <FilterSelect testId="coa-scope" ariaLabel="Lingkup" value={globalView ? "global" : "pt"}
              onChange={(v) => { setGlobalView(v === "global"); setKind(""); }}
              options={[{ key: "pt", label: `Bagan ${ptLabel}` }, { key: "global", label: GLOBAL_LABEL }]} />
          )}
        </ListToolbar>
      </div>

      <ResponsiveTable halaman={false} testId="coa-table" rows={pohon.rows} rowKey={(a) => `${a.code}|${a.entity_id || "g"}`} loading={loading} what="akun"
        filtered={disaring} onReset={bersihkan} rowTestId={(a) => `coa-row-${a.code}`} onRowClick={setDetailAcc} activeKey={detailAcc ? `${detailAcc.code}|${detailAcc.entity_id || "g"}` : undefined}
        rowClassName={(a) => `${a.is_postable ? "" : "font-bold"} ${a.is_active === false ? "text-kn-text-2" : ""}`.trim()}
        empty={disaring ? undefined : <EmptyState testId="coa-empty" title="Belum ada akun." text="Akun pertama ditambah lewat Tambah akun." />}
        columns={[
          { key: "code", header: "Kode", mobile: "subtitle", lebar: 220,
            render: (a) => <TreeCell pohon={pohon} row={a} testId={`coa-lipat-${a.code}`} label={a.name}><span className="tabular-nums text-kn-action">{a.code}</span></TreeCell> },
          { key: "name", header: "Nama akun", mobile: "title", lebar: 420 },
          { key: "type", header: "Tipe", mobile: "badge", render: (a) => TYPE_META[a.type]?.label || a.type },
          { key: "normal_balance", header: "Saldo normal", mobile: "field", priority: 1, render: (a) => (a.normal_balance === "debit" ? "Debit" : "Kredit") },
          { key: "ket", header: "Keterangan", mobile: "badge", render: (a) => {
            const khusus = scopeEntityId && a.entity_id === scopeEntityId;
            const isi = [
              // PK-36 (IC-06) — akun kontrol: saldonya hanya berubah lewat dokumen buku pembantunya.
              a.is_control && <StatusBadge key="k" testId={`coa-badge-control-${a.code}`} tone="warning" icon="lock" label="Akun kontrol"
                title={`Hanya berubah lewat dokumen ${a.control_ledger_label || ""}`.trim()} />,
              khusus && <StatusBadge key="o" testId={`coa-badge-override-${a.code}`} tone="info" icon="tag" label="khusus PT" title={`Akun/penyesuaian khusus ${scopeLabel}`} />,
              a.is_active === false && <StatusBadge key="n" testId={`coa-badge-inactive-${a.code}`} tone="neutral" icon="circle"
                label={scopeEntityId ? "Tidak dipakai" : "Nonaktif"} />,
            ].filter(Boolean);
            return isi.length ? <span className="inline-flex gap-1.5">{isi}</span> : <span aria-hidden="true" />;
          } },
        ]}
        actions={(a) => (
          <RowMenu label={`Aksi ${a.code} ${a.name}`} testId={`coa-menu-${a.code}`} items={[
            { key: "detail", label: "Rincian dan riwayat", icon: History, onClick: () => setDetailAcc(a), testId: `coa-detail-${a.code}` },
            bolehUbah && { key: "ubah", label: "Ubah akun", icon: Pencil, onClick: () => setEditAcc(a), testId: `coa-edit-${a.code}` },
            // FASE E-4 (E4.4) — nyalakan/matikan akun hanya untuk PT yang dibuka.
            bolehUbah && scopeEntityId && { key: "pakai", icon: a.is_active === false ? Power : PowerOff, disabled: togglingCode === a.code,
              label: a.is_active === false ? `Pakai di ${scopeLabel}` : `Berhenti pakai di ${scopeLabel}`, onClick: () => toggleEntityActive(a),
              testId: `coa-toggle-entity-active-${a.code}` },
            bolehUbah && (scopeEntityId ? a.entity_id === scopeEntityId : !a.system) && { key: "hapus", label: "Hapus akun", icon: Trash2, bahaya: true,
              disabled: deletingCode === a.code, onClick: () => removeAccount(a), testId: `coa-delete-${a.code}` },
          ]} />
        )} />

      <AddAccountModal open={showForm} scopeEntityId={scopeEntityId} scopeLabel={scopeLabel}
        parentOptions={parentOptions} onClose={() => setShowForm(false)}
        onSaved={async () => { setShowForm(false); await load(); }} />
      {editAcc && (
        <EditAccountModal acc={editAcc} scopeEntityId={scopeEntityId} scopeLabel={scopeLabel}
          onClose={() => setEditAcc(null)}
          onSaved={async () => { setEditAcc(null); await load(); }} />
      )}
      {detailAcc && (
        <AccountDetailModal acc={detailAcc} canAudit={canAudit} scopeLabel={scopeLabel} entities={entities} onClose={() => setDetailAcc(null)} />
      )}
    </div>
  );
}
