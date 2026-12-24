/**
 * GLAccountMappingView (GL-01) — Pengaturan › Keuangan & Pajak › Pemetaan Akun: tiap kebutuhan → akun pembukuan, untuk semua
 * PT atau satu PT. Fase 3 · P2 (D-02) — kategori pengeluaran kas kecil diatur di Kategori Beban (tautan di bawah tabel).
 *
 * G7-L6 — yang belum diatur atau akunnya nonaktif selalu paling atas; kartu angka = saringan; contoh jurnal & pemakainya
 * pindah ke jendela rincian. Tulis tetap `gl_mapping.update` (`PUT /gl/account-mappings/{key}`).
 */
import { useEffect, useMemo, useState } from "react";
import { History, Pencil, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { HelpTip } from "../../components/ListPageParts";
import LinkCard from "../../components/LinkCard";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { useEntityScope } from "../../context/EntityScopeContext";
import { can } from "../../config/roles";
import usePagedRows from "../../hooks/usePagedRows";
import { apiErrorText } from "../../utils/apiError";
import { MappingDetail } from "./glmapping/MappingDetail";
import { MappingEditDialog } from "./glmapping/MappingEditDialog";
import { MappingHistory } from "./glmapping/MappingHistory";

export const ASAL_AKUN = { default: ["Bawaan", "neutral"], global: ["Aturan semua PT", "info"], entity: ["Khusus PT", "special"] };
export const STATUS_AKUN = { ok: ["Sudah diatur", "success"], unset: ["Belum diatur", "danger"], inactive: ["Akun nonaktif", "danger"] };
const URUTAN = { unset: 0, inactive: 1 };
/** Yang belum diatur paling atas, lalu akun nonaktif; selebihnya urutan dari server. */
export const urutkanPemetaan = (rows) => [...(rows || [])].map((r, i) => [r, i])
  .sort(([a, i], [b, j]) => (URUTAN[a.status] ?? 2) - (URUTAN[b.status] ?? 2) || i - j).map(([r]) => r);

const Asal = ({ r }) => <StatusBadge testId={`glmap-source-${r.key}`} tone={(ASAL_AKUN[r.source] || ASAL_AKUN.default)[1]} label={(ASAL_AKUN[r.source] || ASAL_AKUN.default)[0]} />;
const Status = ({ r }) => <StatusBadge testId={`glmap-status-${r.key}`} tone={(STATUS_AKUN[r.status] || STATUS_AKUN.ok)[1]} label={(STATUS_AKUN[r.status] || STATUS_AKUN.ok)[0]} />;

export default function GLAccountMappingView({ currentUser }) {
  const { entities } = useEntityScope();
  const [scope, setScope] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [mod, setMod] = useState("");
  const [q, setQ] = useState("");
  const [saring, setSaring] = useState("");     // "" | unset | custom | entity (kartu angka)
  const [buka, setBuka] = useState(null);
  const [editing, setEditing] = useState(null);
  const [histKey, setHistKey] = useState(null);
  const canEdit = can(currentUser?.permissions, "gl_mapping", "update");   // Sisir gerbang peran (2026-10-20) — PUT /gl/account-mappings/{key}

  const load = async () => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/gl/account-mappings`, { params: scope ? { entity_id: scope } : {} });
      setData(r.data); setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat pemetaan akun.")); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [scope]); // eslint-disable-line

  const rows = useMemo(() => {
    const t = q.trim().toLowerCase();
    return urutkanPemetaan(data?.rows).filter((r) => (!mod || r.module === mod)
      && (saring !== "unset" || r.status !== "ok") && (saring !== "custom" || r.source !== "default") && (saring !== "entity" || r.source === "entity")
      && (!t || `${r.label} ${r.key} ${r.account_code} ${r.account_name} ${r.used_by.join(" ")}`.toLowerCase().includes(t)));
  }, [data, mod, q, saring]);
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 25, testId: "glmap" });
  const cakupan = [{ key: "", label: "Semua PT" }, ...(entities || []).filter((e) => e.id && e.id !== "all")
    .map((e) => ({ key: e.id, label: e.short_name || e.legal_name || e.name || "PT tanpa nama" }))];
  const s = data?.summary || {};
  const kartu = (key, label, value, testId, hint, tone) => ({ label, value: value ?? 0, testId, hint, tone, active: saring === key && key !== "",
    onClick: value > 0 || saring === key || !key ? () => setSaring(saring === key ? "" : key) : undefined });
  const tombol = (r, di = "") => (
    <>
      {canEdit && <Button jenis={di || r.status !== "ok" ? "utama" : "biasa"} kecil={!di} icon={Pencil} testId={`glmap-edit-${r.key}${di}`}
        onClick={() => { setBuka(null); setEditing(r); }}>{r.status === "unset" ? "Pilih akun" : scope ? "Atur untuk PT" : "Ubah"}</Button>}
      {di ? <Button icon={History} testId={`glmap-history-${r.key}${di}`} onClick={() => { setBuka(null); setHistKey(r); }}>Riwayat</Button>
        : <IconButton kecil icon={History} label={`Riwayat ${r.label}`} testId={`glmap-history-${r.key}`} onClick={() => setHistKey(r)} />}
    </>
  );
  const kolom = [
    { key: "label", header: "Kebutuhan", mobile: "title", wrap: true, render: (r) => <span className="font-semibold">{r.label}</span> },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <Status r={r} /> },
    // PK-28 — kebutuhan tanpa akun bawaan tampil "Belum dipilih", bukan kode kosong.
    { key: "account_code", header: "Akun yang dipakai", mobile: "subtitle", wrap: true, render: (r) => (
      <span data-testid={`glmap-account-${r.key}`}>{r.account_code ? <>{r.account_name || "Akun tanpa nama"} <span className="text-kn-text-2">{r.account_code}</span></> : <b>Belum dipilih</b>}
        {r.source !== "default" ? <span className="ml-2"><Asal r={r} /></span> : null}</span>) },
    { key: "used_when", header: "Dipakai saat", wrap: true, mobile: "field" },
  ];

  return (
    <div data-testid="gl-mapping-view">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="glmap-error" />
      <MetricRow testId="glmap-angka" items={[
        kartu("unset", "Belum diatur", s.unset, "glmap-kpi-unset", s.unset > 0 ? "Pilih akunnya dulu" : "Semua sudah diatur", "var(--kn-danger-text)"),
        kartu("", "Semua kebutuhan", s.total, "glmap-kpi-total"),
        kartu("custom", "Diubah dari bawaan", s.custom, "glmap-kpi-custom"),
        scope ? kartu("entity", "Khusus PT ini", s.entity_override, "glmap-kpi-entity") : null,
      ]} />
      <ListToolbar testId="glmap-bilah" count={<span data-testid="glmap-count">{rows.length} baris</span>}
        actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="glmap-refresh" onClick={load} disabled={loading} />}>
        <FilterSelect testId="glmap-scope" ariaLabel="Berlaku untuk" value={scope} onChange={setScope} options={cakupan} />
        <SearchInput value={q} onChange={setQ} placeholder="Cari kebutuhan, akun, atau fitur" testId="glmap-search" />
        <FilterSelect testId="glmap-module" ariaLabel="Bagian" value={mod} onChange={setMod}
          options={[{ key: "", label: "Semua bagian" }, ...(data?.modules || []).map((m) => ({ key: m.id, label: m.label }))]} />
        <HelpTip testId="glmap-notice" label="Tentang pemetaan akun"
          text={`Menentukan akun pembukuan yang dipakai tiap fitur. ${data?.notice || ""}${canEdit ? "" : " Anda dapat melihat, tetapi tidak dapat mengubahnya."}`.trim()} />
      </ListToolbar>
      <ResponsiveTable testId="glmap" rows={pageRows} rowKey="key" columns={kolom} loading={loading && !data} what="kebutuhan akun" stickyActions
        rowTestId={(r) => `glmap-row-${r.key}`} onRowClick={setBuka} activeKey={buka?.key} actions={(r) => tombol(r)} footer={pager}
        filtered={!!(q.trim() || mod || saring)} onReset={() => { setQ(""); setMod(""); setSaring(""); }}
        empty={(q.trim() || mod || saring) ? null : <span data-testid="glmap-empty">Belum ada kebutuhan akun yang terdaftar.</span>} />
      <LinkCard testId="glmap-expense-link" what="Akun beban per kategori pengeluaran kas kecil"
        where="Pengaturan › Keuangan & Pajak › Kategori Beban" view="expense-categories" hideWhenDenied className="mt-3" />

      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka?.label || ""} testId="glmap-rincian" maxWidth="max-w-xl"
        badges={buka ? <><Status r={buka} /><Asal r={buka} /></> : null} footer={buka ? tombol(buka, "-rincian") : null}>
        {buka ? <MappingDetail row={buka} /> : null}
      </DetailPopup>
      {editing && <MappingEditDialog row={editing} entityId={scope} scopeLabel={cakupan.find((o) => o.key === scope)?.label}
        onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
      {histKey && <MappingHistory mkey={histKey.key} label={histKey.label} entityId={scope} onClose={() => setHistKey(null)} />}
    </div>
  );
}
