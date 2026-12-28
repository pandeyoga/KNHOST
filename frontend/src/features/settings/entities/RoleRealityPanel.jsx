/**
 * RoleRealityPanel — Cek Peran (utang migrasi (ii) FASE E-8): akun mana yang perannya tidak cocok dengan pekerjaannya,
 * dihitung dari kegiatan yang benar-benar tercatat, bukan dari jabatan.
 *
 * G7-L6 — hasilnya ditulis sebagai PETUNJUK beserta dasarnya ("Bisa dipertimbangkan jadi Finance: 141 kegiatannya semua
 * bisa dilakukan peran itu"), bukan perintah. Klik baris membuka buktinya; di sana pula peran bisa diubah, sesudah
 * ditanya. Akun tanpa kegiatan tidak dinilai. Label peran selalu dari registri (INV-ROLE-01).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ShieldCheck } from "lucide-react";

import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import OkNotice from "../../../components/OkNotice";
import ErrorNotice from "../../../components/ErrorNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { HelpTip } from "../../../components/ListPageParts";
import { roleLabel, ROLE_OPTIONS } from "../../../config/roles";
import { moduleLabel, actionLabel } from "../../../config/auditLabels";
import { formatDate } from "../../../utils/formatters";
import { askConfirm } from "@/services/confirmService";
import useListSearch from "@/hooks/useListSearch";
import { roleReality, applyRoleReality, errText } from "./entityApi";

const VERDICTS = {
  kuasa_berlebih: { label: "Kuasa berlebih", tone: "warning", icon: "alert",
    hint: "Peran sekarang lebih tinggi daripada yang dibutuhkan pekerjaannya." },
  pisah_tugas: { label: "Dua tugas yang dipisah", tone: "danger", icon: "alert",
    hint: "Mengerjakan dua wilayah yang sengaja dipisah; sebaiknya dua akun." },
  di_luar_peran: { label: "Di luar peran", tone: "special", icon: "alert",
    hint: "Ada kegiatan yang tidak boleh dilakukan peran sekarang." },
  sesuai: { label: "Sesuai", tone: "success", icon: "check", hint: "Peran sudah pas dengan kegiatannya." },
  tanpa_jejak: { label: "Belum dinilai", tone: "neutral", icon: "dot", hint: "Belum ada kegiatan tercatat, jadi tidak dinilai." },
};
const PERLU = ["kuasa_berlebih", "pisah_tugas", "di_luar_peran"];

/** Kalimat petunjuk satu akun beserta dasarnya (murni, diuji). */
export function petunjuk(r) {
  const n = Number(r.activity_total || 0);
  const usul = r.suggested_role ? roleLabel(r.suggested_role) : "";
  if (r.verdict === "tanpa_jejak") return "Belum ada kegiatan tercatat, jadi tidak dinilai.";
  if (r.verdict === "pisah_tugas") return `Sebaiknya dua akun: ${n} kegiatannya mencakup dua tugas yang sengaja dipisah.`;
  if (r.verdict === "kuasa_berlebih" && usul) return `Bisa dipertimbangkan jadi ${usul}: ${n} kegiatannya semua bisa dilakukan peran itu.`;
  if (r.verdict === "di_luar_peran") {
    const luar = (r.evidence || []).filter((e) => e.beyond_current_role).length;
    return `Periksa dulu: ${luar || "ada"} jenis kegiatannya di luar peran sekarang.`
      + (usul ? ` Bila memang tugasnya, peran ${usul} mencakup semuanya.` : "");
  }
  return `Tidak perlu diubah: ${n} kegiatannya sesuai peran sekarang.`;
}

// UAT 24 Okt (G5-02) — izin ditulis dengan label modul/aksi; id teknis contoh dokumen disembunyikan.
const permText = (perm) => String(perm || "").split("/").filter(Boolean).map((p) => {
  const [m, a] = p.split(".");
  return a ? `${moduleLabel(m)}: ${actionLabel(a, m)}` : moduleLabel(m);   // PR-T5 — label khusus pasangan
}).join(" · ") || "—";
const isTechId = (v) => /^[a-z][a-z0-9]*_[a-z0-9_]+$/.test(String(v || ""));

function Kesimpulan({ verdict, testId }) {
  const v = VERDICTS[verdict] || VERDICTS.tanpa_jejak;
  return <StatusBadge tone={v.tone} icon={v.icon} label={v.label} title={v.hint} testId={testId} />;
}

export default function RoleRealityPanel({ canManage = false, onChanged, bantuan = null, muatUlang = null, versi = 0 }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [filter, setFilter] = useState("temuan");
  const [roleFilter, setRoleFilter] = useState("");
  const [open, setOpen] = useState("");        // user_id yang buktinya dibuka
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await roleReality(roleFilter ? { role: roleFilter } : {}));
      setError("");
    } catch (e) {
      setError(errText(e, "Gagal memuat hasil cek peran."));
    } finally {
      setLoading(false);
    }
  }, [roleFilter]);

  useEffect(() => { load(); }, [load, versi]);

  const rows = useMemo(() => {
    const all = Array.isArray(data?.rows) ? data.rows : [];
    if (filter === "temuan") return all.filter((r) => PERLU.includes(r.verdict));
    return filter ? all.filter((r) => r.verdict === filter) : all;
  }, [data, filter]);
  const daftar = useListSearch(rows, (r) => `${r.name} ${r.email} ${roleLabel(r.role)} ${r.home_entity_name || ""}`,
    { testId: "role-reality", pageSize: 20 });
  const baris = (data?.rows || []).find((r) => r.user_id === open) || null;

  const summary = data?.summary || {};
  // G5-02 — cakupan penilaian selalu terlihat: kesimpulan hanya sejauh kegiatan yang sudah dikenali izinnya.
  const unmapped = Array.isArray(data?.unmapped_actions) ? data.unmapped_actions : [];
  const dikenali = Number(data?.activities_mapped || 0);

  const apply = async (row) => {
    const jadi = roleLabel(row.suggested_role);
    if (!(await askConfirm({ title: `Ubah peran ${row.name} menjadi ${jadi}?`,
      message: "Menu dan hak aksesnya mengikuti peran baru. Semua sesinya dicabut dan ia harus masuk lagi.",
      confirmLabel: "Ya, ubah peran", testId: "role-reality-confirm" }))) return;
    setBusy(row.user_id); setError("");
    try {
      const res = await applyRoleReality(row.user_id, row.suggested_role);
      setOpen("");
      setOk(onChanged ? "" : res.message);
      onChanged?.(res.message);
      await load();
    } catch (e) {
      setError(errText(e, "Gagal menerapkan peran usulan."));
    } finally {
      setBusy("");
    }
  };

  const rincianTemuan = [["kuasa berlebih", summary.kuasa_berlebih], ["dua tugas", summary.pisah_tugas],
    ["di luar peran", summary.di_luar_peran]].filter(([, n]) => n > 0).map(([l, n]) => `${n} ${l}`).join(" · ");
  const kartu = (key, label, value, hint, testId, tone) => ({ label, value: value || 0, hint, testId, tone,
    active: filter === key, onClick: () => setFilter(filter === key ? "" : key) });

  return (
    <div data-testid="role-reality-card">
      <OkNotice message={ok} onDismiss={() => setOk("")} />
      <MetricRow testId="role-reality-summary" items={[
        kartu("temuan", "Perlu ditinjau", summary.perlu_ditinjau, rincianTemuan, "role-reality-stat-review", "var(--kn-warning-text)"),
        kartu("sesuai", "Sesuai", summary.sesuai, "", "role-reality-stat-ok"),
        kartu("tanpa_jejak", "Belum dinilai", summary.tanpa_jejak, "belum ada kegiatan", "role-reality-stat-none"),
      ]} />
      <div className="mt-2">
        <ListToolbar testId="role-reality-bilah" actions={muatUlang}
          count={data ? `${daftar.shown.length} dari ${summary.accounts || 0} akun` : ""}>
          <SearchInput value={daftar.q} onChange={daftar.setQ} placeholder="Cari nama akun" testId="role-reality-search" />
          <FilterSelect testId="role-reality-filters" ariaLabel="Kesimpulan" value={filter} onChange={(v) => setFilter(v || "")}
            options={[{ key: "temuan", label: "Perlu ditinjau" }, { key: "", label: "Semua akun" },
              ...Object.entries(VERDICTS).map(([k, v]) => ({ key: k, label: v.label }))]} />
          <FilterSelect testId="role-reality-role" ariaLabel="Peran" value={roleFilter} onChange={(v) => setRoleFilter(v || "")}
            options={[{ key: "", label: "Semua peran" }, ...ROLE_OPTIONS.map((r) => ({ key: r.value, label: roleLabel(r.value) }))]} />
          <HelpTip testId="role-reality-method" label="Cara peran diperiksa"
            text={`Peran diperiksa dari pekerjaan yang benar-benar tercatat, bukan dari jabatan. ${data?.method || ""} Akun tanpa `
              + "kegiatan tidak dinilai."} />
          {bantuan}
        </ListToolbar>
      </div>
      {unmapped.length > 0 ? (
        <p className="cfg-pita mb-2" data-testid="role-reality-coverage">
          <span>Ini petunjuk, bukan keputusan: baru <b>{dikenali}</b> dari <b>{dikenali + unmapped.length}</b> jenis kegiatan yang
            sudah dikenali izinnya, sisanya belum ikut menilai.</span>
        </p>
      ) : null}
      <ErrorNotice message={baris ? "" : error} onRetry={load} onDismiss={() => setError("")} testId="role-reality-error" />

      <ResponsiveTable testId="role-reality-table" rows={daftar.pageRows} rowKey="user_id" what="akun"
        rowTestId={(r) => `role-reality-row-${r.user_id}`} loading={loading && !data} onRowClick={(r) => setOpen(r.user_id)}
        activeKey={open} footer={daftar.pager}
        filtered={!!daftar.q.trim() || !!roleFilter || (filter !== "temuan" && filter !== "")}
        onReset={() => { daftar.setQ(""); setRoleFilter(""); setFilter(""); }}
        empty={(daftar.q.trim() || roleFilter || (filter !== "temuan" && filter !== "")) ? null : "Tidak ada akun yang perlu ditinjau. Semua peran sudah sepadan dengan pekerjaan yang tercatat."}
        columns={[
          { key: "name", header: "Akun", mobile: "title", render: (r) => <b title={r.email}>{r.name}</b> },
          { key: "role", header: "Peran sekarang", mobile: "subtitle",
            render: (r) => <span data-testid={`role-reality-current-${r.user_id}`}>{roleLabel(r.role)}</span> },
          { key: "verdict", header: "Kesimpulan", mobile: "badge",
            render: (r) => <Kesimpulan verdict={r.verdict} testId={`role-reality-verdict-${r.user_id}`} /> },
          { key: "petunjuk", header: "Petunjuk dan dasarnya", wrap: true, priority: 1,
            render: (r) => <span data-testid={`role-reality-suggest-${r.user_id}`}>{petunjuk(r)}</span> },
          { key: "home_entity_name", header: "PT utama", priority: 3,
            render: (r) => <span data-testid={`role-reality-entity-${r.user_id}`}
              title={(r.entity_names || []).join(", ")}>{r.home_entity_name || "—"}</span> },
        ]} />

      {/* G5-02 — daftar kode kegiatan yang belum dikenali: rincian teknis, terlipat. */}
      {unmapped.length > 0 && (
        <details className="section-card section-pad mt-3 text-fs-12 text-kn-text-2" data-testid="role-reality-unmapped">
          <summary className="cursor-pointer">Daftar teknis kegiatan yang belum dikenali ({unmapped.length})</summary>
          <p className="mt-1 break-words">{unmapped.map((u) => u.action).join(", ")}</p>
        </details>
      )}

      <DetailPopup open={!!baris} onClose={() => setOpen("")} error={error} onDismissError={() => setError("")} title={baris?.name || ""} testId="role-reality-rincian"
        maxWidth="max-w-4xl" badges={baris ? <Kesimpulan verdict={baris.verdict} /> : null}
        subtitle={baris ? [roleLabel(baris.role), baris.email, baris.home_entity_name].filter(Boolean).join(" · ") : ""}
        footer={baris && canManage && baris.suggested_role ? (
          <Button icon={ShieldCheck} sibuk={busy === baris.user_id} testId={`role-reality-apply-${baris.user_id}`}
            onClick={() => apply(baris)}>Ubah peran jadi {roleLabel(baris.suggested_role)}</Button>
        ) : null}>
        {baris ? (
          <div className="grid gap-3">
            <p className="text-fs-14" data-testid={`role-reality-headline-${baris.user_id}`}>{petunjuk(baris)}</p>
            <p className="text-fs-13 text-kn-text-2" data-testid={`role-reality-domains-${baris.user_id}`}>
              Yang dikerjakan: {(baris.domains || []).map((d) => d.label).join(" · ") || "belum ada kegiatan"}
            </p>
            {(baris.split || []).length > 0 && (
              <div data-testid={`role-reality-split-${baris.user_id}`}>
                <p className="text-fs-13 font-semibold">Pembagian tugas yang disarankan</p>
                {baris.split.map((s) => (
                  <p key={s.domain} className="text-fs-13">
                    {s.domain_label}: <b>{s.suggested_role ? roleLabel(s.suggested_role) : "perlu peran khusus"}</b>{" "}
                    <span className="text-kn-text-2">({(s.activities || []).join(", ")})</span>
                  </p>
                ))}
              </div>
            )}
            <ResponsiveTable testId={`role-reality-evidence-${baris.user_id}`} rows={baris.evidence || []} rowKey="key"
              rowTestId={(e) => `role-reality-ev-${baris.user_id}-${e.key}`}
              empty="Tidak ada kegiatan tercatat, jadi tidak ada saran perubahan peran."
              columns={[
                { key: "label", header: "Kegiatan", mobile: "title", wrap: true, render: (e) => (
                  <>{e.label}{e.beyond_current_role ? <span className="badge-purple ml-1">di luar peran sekarang</span> : null}</>
                ) },
                { key: "count", header: "Kali", align: "right", mobile: "amount" },
                { key: "last_at", header: "Terakhir", mobile: "subtitle", render: (e) => formatDate(e.last_at) },
                { key: "permission", header: "Izin yang dipakai", wrap: true, render: (e) => permText(e.permission) },
                { key: "samples", header: "Contoh dokumen", wrap: true,
                  render: (e) => (e.samples || []).filter((x) => !isTechId(x)).join(" · ") || "—" },
              ]} />
          </div>
        ) : null}
      </DetailPopup>
    </div>
  );
}
