/**
 * ConfigHealthPanel — layar "Kesehatan Konfigurasi" (user story G-0 #8).
 *
 * Menjawab pertanyaan auditor: *"apakah setiap tombol pengaturan benar-benar
 * mengubah perilaku sistem?"* — masalah nyata yang ditemukan audit 2026-07-26:
 * dulu ada **6 tombol palsu** (ORPHAN_UI: ada UI tapi nol pembaca di kode) dan
 * **31 aturan tersembunyi** (dipakai mesin tapi tak ada UI sama sekali).
 *
 * Sumber: GET /api/config/health (registry × pemindaian kode nyata).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ShieldCheck, RefreshCw, AlertTriangle, Ban } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import usePagedRows from "@/hooks/usePagedRows";
import { configApi, errMsg, WIRING_LABEL, WIRING_TONE } from "./configApi";
import { CONFIG_GROUPS } from "./configDeepLink";

const GROUP_LABEL = Object.fromEntries(CONFIG_GROUPS.map((g) => [g.id, g.label]));

const STATUS_HELP = {
  OK: "Setting ini dibaca oleh kode yang benar-benar ada. Mengubahnya PASTI mengubah perilaku sistem.",
  STALE: "Referensi kode tercatat, tetapi berkas/fungsinya sudah berpindah. Perlu diperbarui.",
  MISSING: "Registry menunjuk kode yang TIDAK ADA — inilah 'tombol palsu': diubah tapi tak berefek.",
  NOT_USED: "Sengaja tidak dipakai. Alasannya ditampilkan agar tidak dihidupkan tanpa sadar.",
};
export default function ConfigHealthPanel({ onOpenSetting }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(true);
  const [q, setQ] = useState("");
  const [only, setOnly] = useState("");
  const [buka, setBuka] = useState(null);      // baris yang rinciannya terbuka

  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      setData(await configApi.health());
    } catch (e) {
      setErr(errMsg(e, "Gagal memuat kesehatan konfigurasi."));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => {
    const all = data?.rows || [];
    const term = q.trim().toLowerCase();
    return all.filter((r) => {
      if (only && r.wiring_status !== only) return false;
      if (!term) return true;
      return `${r.key} ${r.label} ${r.group}`.toLowerCase().includes(term);
    });
  }, [data, q, only]);
  const pgRows = usePagedRows(rows, { pageSize: 30, testId: "config-health-pager" });

  const summary = data?.summary || {};
  // BENTUK DATA NYATA dari GET /api/config/health (diverifikasi via curl):
  //   healthy: bool · broken: ARRAY berisi key yang bermasalah (bukan angka)
  //   scheduled_applied: OBJEK {applied, pending} (bukan angka)
  //   legend: {STATUS: penjelasan} — dipakai sebagai sumber kebenaran teks status
  // Merender objek/array langsung ke JSX memicu React error #31, jadi selalu
  // diturunkan dulu ke primitif di sini.
  // `broken` berisi OBJEK baris {key,label,…} — turunkan ke teks dulu, jangan di-join langsung ([object Object]).
  const brokenList = (Array.isArray(data?.broken) ? data.broken : [])
    .map((b) => (typeof b === "string" ? b : (b?.label || b?.key || "")))
    .filter(Boolean);
  const broken = brokenList.length;
  const sched = data?.scheduled_applied || {};
  const schedApplied = Number(sched.applied || 0);
  const schedPending = Number(sched.pending || 0);
  const legend = data?.legend || {};
  const orderedStatuses = ["OK", "STALE", "MISSING", "NOT_USED"];
  const helpFor = (s) => legend[s] || STATUS_HELP[s] || "";

  return (
    <section className="cfg-health" data-testid="cfg-health-panel">
      <ErrorNotice message={err} onRetry={load} />

      {/* UAT 24 Okt (audit UI tahap 2, G5-15) — dulu galat muat (mis. tanpa izin) tetap diikuti vonis hijau "Semua
          setting aktif benar-benar tersambung … Diperiksa 0 setting" + 4 KPI 0. Tanpa data: tidak ada vonis & KPI. */}
      {data ? (<>
      <div className={`cfg-health-verdict ${broken ? "bad" : "good"}`}
        data-testid="cfg-health-verdict">
        {broken ? <AlertTriangle size={20} /> : <ShieldCheck size={20} />}
        <div>
          <h3>
            {broken
              ? `${broken} pengaturan BELUM tersambung ke sistem`
              : "Semua pengaturan aktif benar-benar tersambung ke sistem"}
          </h3>
          <p>
            {broken
              ? `Pengaturan berikut bisa diubah dari layar ini tetapi TIDAK akan mengubah perilaku sistem (tombol palsu): ${brokenList.slice(0, 6).join(", ")}${brokenList.length > 6 ? ` … +${brokenList.length - 6} lagi` : ""}.`
              : `Diperiksa ${data?.total || 0} pengaturan: setiap pengaturan yang berstatus aktif punya kode pembaca yang nyata, sehingga mengubahnya pasti berefek. Tidak ada tombol palsu.`}
          </p>
        </div>
        <Button kecil icon={RefreshCw} onClick={load} sibuk={busy} testId="cfg-health-refresh">Periksa ulang</Button>
      </div>

      {/* G2-B — catatan riwayat dokumen yang gagal ditulis tidak menggagalkan pekerjaan pengguna; di sinilah ia terlihat. */}
      {(Number(data.kejadian?.gagal) > 0 || Number(data.kejadian?.dibuang) > 0) && (
        <div className="notice-bar warning" role="status" data-testid="cfg-health-kejadian">
          <span>
            {data.kejadian.tertunda > 0
              ? `${data.kejadian.tertunda} riwayat dokumen belum tercatat dan akan dicoba lagi otomatis.`
              : data.kejadian.gagal > 0 ? `${data.kejadian.gagal} riwayat dokumen sempat gagal tercatat, sekarang tidak ada yang tertunda.` : ""}
            {data.kejadian.dibuang > 0
              ? ` ${data.kejadian.dibuang} riwayat dokumen tidak bisa disusulkan; linimasa dokumennya diberi tanda.` : ""}
            {data.kejadian.contoh?.length ? ` Contoh: ${data.kejadian.contoh.slice(-3).join(", ")}.` : ""}
          </span>
        </div>
      )}

      <MetricRow testId="cfg-health-kpi" items={orderedStatuses.map((s) => ({
        label: WIRING_LABEL[s], value: Number(summary[s] || 0), active: only === s, testId: `cfg-health-kpi-${s}`,
        // Nol masalah tidak boleh tampil merah: itu justru kabar baik (MetricRow menetralkan angka nol).
        tone: s === "MISSING" ? "var(--kn-danger)" : s === "STALE" ? "var(--kn-warning-text)" : undefined,
        onClick: () => setOnly(only === s ? "" : s),
      }))} />
      </>) : null}

      {data ? (
        <ListToolbar testId="cfg-health-bilah" count={`${rows.length} dari ${data?.total || 0} pengaturan`}
          actions={only ? (
            <Button jenis="teks" kecil onClick={() => setOnly("")} testId="cfg-health-clear-filter">Tampilkan semua status</Button>
          ) : null}>
          <SearchInput value={q} onChange={setQ} placeholder="Cari pengaturan" testId="cfg-health-search" />
          <HelpTip testId="cfg-health-legend" label="Arti setiap status"
            text={orderedStatuses.map((s) => `${WIRING_LABEL[s]}: ${helpFor(s)}`).join(" ")} />
        </ListToolbar>
      ) : null}

      {data || busy ? (
        <ResponsiveTable testId="cfg-health-table" rows={pgRows.pageRows} rowKey="key" what="pengaturan" loading={busy && !data}
          rowTestId={(r) => `cfg-health-row-${r.key}`} filtered={!!q.trim() || !!only} onReset={() => { setQ(""); setOnly(""); }}
          onRowClick={setBuka} activeKey={buka?.key} footer={rows.length > 30 ? pgRows.pager : null}
          columns={[
            { key: "label", header: "Pengaturan", mobile: "title", wrap: true, render: (r) => <b>{r.label}</b> },
            // KF-T4 — nama kelompok, bukan id.
            { key: "group", header: "Kelompok", mobile: "subtitle", render: (r) => GROUP_LABEL[r.group] || r.group },
            { key: "wiring_status", header: "Tersambung ke sistem?", mobile: "badge",
              render: (r) => <span className={`badge-${WIRING_TONE[r.wiring_status]}`}>{WIRING_LABEL[r.wiring_status]}</span> },
            { key: "consumer_count", header: "Dipakai di", align: "right", mobile: "hidden",
              render: (r) => (r.consumer_count > 0 ? `${r.consumer_count} tempat` : "—") },
          ]} />
      ) : null}

      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka?.label || ""} testId="cfg-health-rincian"
        subtitle={GROUP_LABEL[buka?.group] || buka?.group || ""}
        badges={buka ? <span className={`badge-${WIRING_TONE[buka.wiring_status]}`}>{WIRING_LABEL[buka.wiring_status]}</span> : null}
        footer={buka ? (
          <Button jenis="utama" onClick={() => onOpenSetting?.(buka)} testId={`cfg-health-open-${buka.key}`}>Buka pengaturan</Button>
        ) : null}>
        {buka ? (
          <div className="grid gap-2">
            <p className="text-fs-13">{helpFor(buka.wiring_status)}</p>
            {buka.wiring_status === "NOT_USED" && buka.not_used_reason ? (
              <p className="text-fs-13">{buka.not_used_reason}</p>
            ) : null}
            {buka.consumers_missing?.length ? (
              <p className="cfg-inline-err"><Ban size={12} /> tak ditemukan: {buka.consumers_missing.join(", ")}</p>
            ) : null}
            {buka.consumers_stale?.length ? (
              <p className="cfg-inline-warn"><AlertTriangle size={12} /> basi: {buka.consumers_stale.join(", ")}</p>
            ) : null}
            {/* KF-T4 — kunci teknis & nama berkas pemakai hanya di "Detail teknis". */}
            <details data-testid={`cfg-health-detail-${buka.key}`}>
              <summary>Detail teknis</summary>
              <p className="grid gap-1 pt-1">
                <code className="cfg-key">{buka.key}</code>
                {(buka.consumers_ok || []).map((c) => <code key={c}>{c}</code>)}
                {(buka.consumers_unverified || []).map((c) => (
                  <code key={c} title="Kode tampilan — tidak dibawa ke server ini, jadi tidak diperiksa di sini">{c} (tampilan)</code>
                ))}
              </p>
            </details>
          </div>
        ) : null}
      </DetailPopup>

      {schedApplied || schedPending ? (
        <p className="cfg-hint-sm" data-testid="cfg-health-scheduled">
          {schedApplied
            ? `${schedApplied} perubahan terjadwal baru saja jatuh tempo dan sudah diaktifkan. `
            : ""}
          {schedPending
            ? `${schedPending} perubahan masih menunggu tanggal berlakunya.`
            : ""}
        </p>
      ) : null}
    </section>
  );
}
