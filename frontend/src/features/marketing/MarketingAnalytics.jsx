/** MarketingAnalytics — kinerja konten sebulan: empat angka utama, tren enam bulan, jadwal dekat, perbandingan, dan rincian per kanal. */
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Eye, Clock3, Heart, Send } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { monthKey, monthLabel, fmtN, fmtWhen, namaKanal, namaPlatform, StatusKonten, STATUS_KONTEN } from "./marketingShared";

const adaTepat = (x) => Boolean((x.on_time || 0) + (x.late || 0));
const persen = (x) => (adaTepat(x) ? `${x.on_time_rate_pct}%` : "—");
const tanda = (n) => `${n > 0 ? "+" : ""}${fmtN(n)}`;
const banding = (kini, lalu) => {
  const beda = (kini || 0) - (lalu || 0);
  if (!beda) return "sama dengan bulan lalu";
  return `${tanda(beda)}${lalu ? ` (${beda > 0 ? "+" : ""}${Math.round((beda / lalu) * 100)}%)` : ""} dari bulan lalu`;
};
const UKURAN = [["posts", "Konten dibuat", "mkt-kpi-total"], ["published", "Konten tayang", "mkt-kpi-published"], ["reach", "Jangkauan", "mkt-kpi-reach"],
  ["engagement", "Interaksi", "mkt-kpi-engagement"], ["clicks", "Klik", "mkt-kpi-clicks"], ["leads", "Prospek", "mkt-kpi-leads"]];

function Bagian({ judul, bantuan, aksi, testId, className = "", children }) {
  return (
    <section className={`section-card ${className}`} data-testid={testId}>
      <div className="section-head"><div className="flex items-center gap-1.5"><h2>{judul}</h2>{bantuan && <HelpTip text={bantuan} />}</div>{aksi}</div>
      <div className="section-body">{children}</div>
    </section>
  );
}

export default function MarketingAnalytics({ selectedEntity = "all" }) {
  const [month, setMonth] = useState(monthKey());
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [menurut, setMenurut] = useState("platform");
  const load = useCallback(() => {
    const params = { month }; if (selectedEntity) params.entity_id = selectedEntity;
    return axios.get(`${API}/marketing/dashboard`, { params }).then((r) => { setD(r.data); setErr(null); }).catch(setErr);
  }, [month, selectedEntity]);
  useEffect(() => { load(); }, [load]);
  const shift = (x) => { const [y, m] = month.split("-").map(Number); setMonth(monthKey(new Date(y, m - 1 + x, 1))); };
  if (err) return <ErrorNotice message={err} onRetry={load} />;
  if (!d) return <div data-testid="mkt-dashboard-loading"><EmptyState kind="loading" what="analitik konten" /></div>;
  const k = d.kpi, p = d.kpi_prev;
  const maxTrend = Math.max(1, ...d.trend.map((t) => t.reach));
  const multi = Object.keys(d.by_entity || {}).length > 1;
  const jadwal = [...d.overdue.map((o) => ({ ...o, terlambat: true })), ...d.upcoming];
  const alur = Object.entries(d.pipeline).filter(([, n]) => n > 0);
  const rincian = {
    platform: Object.entries(d.by_platform).map(([c, v]) => ({ id: c, nama: namaPlatform(c), ...v })),
    account: Object.entries(d.by_account).map(([id, v]) => ({ id, nama: `@${v.handle}`, sub: [namaPlatform(v.platform), multi && v.entity_name].filter(Boolean).join(" · "), ...v })),
    entity: Object.entries(d.by_entity).map(([id, v]) => ({ id, nama: v.entity_name, ...v })),
  };
  return (
    <div className="grid gap-3" data-testid="mkt-dashboard">
      <ListToolbar testId="mkt-an-bilah" count={<span data-testid="mkt-an-scope">{selectedEntity === "all" ? "Semua badan usaha" : "Badan usaha aktif"}, dibanding {monthLabel(d.prev_month)}</span>}>
        <div className="flex items-center gap-1">
          <IconButton icon={ChevronLeft} label="Bulan sebelumnya" onClick={() => shift(-1)} testId="mkt-an-prev" />
          <span className="min-w-[130px] text-center text-fs-14 font-bold" data-testid="mkt-an-month">{monthLabel(month)}</span>
          <IconButton icon={ChevronRight} label="Bulan berikutnya" onClick={() => shift(1)} testId="mkt-an-next" />
        </div>
      </ListToolbar>
      <MetricRow testId="mkt-angka" items={[
        { label: "Konten tayang", value: fmtN(k.published), hint: banding(k.published, p.published), icon: Send },
        { label: "Jangkauan", value: fmtN(k.reach), hint: banding(k.reach, p.reach), icon: Eye },
        { label: "Interaksi", value: fmtN(k.engagement), hint: k.reach ? `${k.engagement_rate_pct}% dari jangkauan` : "belum ada jangkauan", icon: Heart },
        { label: "Tayang tepat waktu", value: persen(k), hint: adaTepat(k) ? `${k.on_time} tepat, ${k.late} terlambat` : "belum ada konten tayang", icon: Clock3 },
      ]} />
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <Bagian judul="Jangkauan enam bulan" testId="mkt-trend">
          <div className="flex h-52 items-stretch gap-3">
            {d.trend.map((t) => (
              <div key={t.month} className="flex h-full min-w-0 flex-1 flex-col items-center gap-1 text-fs-12" data-testid={`mkt-trend-${t.month}`} title={`${t.label}: jangkauan ${fmtN(t.reach)}, interaksi ${fmtN(t.engagement)}, ${t.published} dari ${t.posts} konten tayang`}>
                <span className="text-kn-text-2">{fmtN(t.reach)}</span>
                <div className="relative w-full flex-1">
                  <div className={`absolute inset-x-0 bottom-0 rounded-t ${t.month === month ? "bg-kn-action" : "bg-kn-action opacity-40"}`} data-testid={`mkt-trend-bar-${t.month}`}
                    style={{ height: `${Math.max(2, (t.reach / maxTrend) * 100)}%` }} />
                </div>
                <span className={t.month === month ? "font-bold" : ""}>{t.label}</span>
              </div>
            ))}
          </div>
        </Bagian>
        <Bagian judul="Perbandingan dengan bulan lalu" testId="mkt-banding">
          <ResponsiveTable testId="mkt-banding-tabel" rowKey="key" mode="table" rowTestId={(r) => r.testId}
            rows={[...UKURAN.map(([key, nama, testId]) => ({ key, nama, testId, kini: fmtN(k[key]), lalu: fmtN(p[key]), beda: tanda((k[key] || 0) - (p[key] || 0)) })),
              { key: "tepat", nama: "Tayang tepat waktu", testId: "mkt-kpi-ontime", kini: persen(k), lalu: persen(p),
                beda: adaTepat(k) && adaTepat(p) ? `${Math.round((k.on_time_rate_pct - p.on_time_rate_pct) * 10) / 10} poin` : "—" }]}
            columns={[{ key: "nama", header: "Ukuran" }, { key: "kini", header: monthLabel(month), align: "right", render: (r) => <b>{r.kini}</b> },
              { key: "lalu", header: monthLabel(d.prev_month), align: "right" }, { key: "beda", header: "Selisih", align: "right" }]} />
        </Bagian>
      </div>
      <Bagian judul="Jadwal terdekat" testId="mkt-pipeline" bantuan="Konten yang terlambat tayang dan yang dijadwalkan tujuh hari ke depan."
        aksi={alur.length > 0 && <span className="text-fs-12 text-kn-text-2" data-testid="mkt-alur">Bulan ini: {alur.map(([s, n]) => `${STATUS_KONTEN[s] || s} ${n}`).join(", ")}</span>}>
        <ResponsiveTable testId="mkt-upcoming" rows={jadwal} rowKey={(r) => `${r.terlambat ? "t" : "j"}-${r.id}`} empty="Tidak ada jadwal tayang."
          rowTestId={(r) => (r.terlambat ? `mkt-an-overdue-${r.id}` : `mkt-upcoming-${r.id}`)}
          columns={[
            { key: "title", header: "Konten", mobile: "title", lebar: 360, render: (r) => <b>{r.title}</b> },
            { key: "publish_at", header: "Tayang", mobile: "subtitle", render: (r) => fmtWhen(r.publish_at) },
            { key: "platforms", header: "Platform", priority: 1, render: (r) => namaKanal(r.platforms) },
            { key: "pic_name", header: "Penanggung jawab", priority: 2, render: (r) => r.pic_name || "Belum ada" },
            multi && { key: "entity_name", header: "Badan usaha", priority: 3 },
            { key: "status", header: "Status", mobile: "badge", render: (r) => (r.terlambat ? <StatusBadge tone="warning" label="Terlambat" icon="clock" /> : <StatusKonten status={r.status || "scheduled"} />) },
          ]} />
      </Bagian>
      <Bagian judul="Rincian kinerja" testId={`mkt-by-${menurut}`} bantuan="Satu konten bisa tayang di beberapa kanal. Angkanya dihitung penuh di tiap kanal, jadi jumlah antarkanal tidak sama dengan total."
        aksi={<FilterSelect value={menurut} onChange={setMenurut} ariaLabel="Rincian menurut" testId="mkt-rincian-menurut"
          options={[{ key: "platform", label: "Per platform" }, { key: "account", label: "Per akun" }, { key: "entity", label: "Per badan usaha" }]} />}>
        <ResponsiveTable testId="mkt-rincian-tabel" rows={[...rincian[menurut]].sort((a, b) => (b.reach || 0) - (a.reach || 0))}
          empty={menurut === "account" ? "Belum ada konten yang ditautkan ke akun." : "Belum ada konten."}
          columns={[
            { key: "nama", header: { platform: "Platform", account: "Akun", entity: "Badan usaha" }[menurut], mobile: "title", render: (r) => <><b>{r.nama}</b>{r.sub && <span className="text-kn-text-2"> · {r.sub}</span>}</> },
            { key: "published", header: "Tayang", align: "right", priority: 2, render: (r) => `${fmtN(r.published)} dari ${fmtN(r.posts)}` },
            { key: "reach", header: "Jangkauan", align: "right", mobile: "amount", render: (r) => fmtN(r.reach) },
            { key: "engagement", header: "Interaksi", align: "right", priority: 1, render: (r) => fmtN(r.engagement) },
          ]} />
      </Bagian>
      <Bagian judul="Konten terbaik bulan ini" testId="mkt-an-top" bantuan="Diurutkan dari interaksi terbanyak.">
        <ResponsiveTable testId="mkt-top-tabel" rows={d.top_posts} empty="Belum ada konten tayang yang angkanya dicatat."
          columns={[
            { key: "title", header: "Konten", mobile: "title", lebar: 340, render: (t) => <b>{t.title}</b> },
            { key: "kanal", header: "Kanal", mobile: "subtitle", render: (t) => [namaKanal(t.platforms), (t.accounts || []).map((a) => `@${a.handle}`).join(", ")].filter(Boolean).join(" · ") },
            multi && { key: "entity_name", header: "Badan usaha", priority: 5 },
            { key: "publish_at", header: "Tayang", priority: 4, render: (t) => fmtWhen(t.publish_at) },
            { key: "likes", header: "Suka", align: "right", priority: 1, render: (t) => fmtN(t.metrics?.likes) },
            { key: "comments", header: "Komentar", align: "right", priority: 2, render: (t) => fmtN(t.metrics?.comments) },
            { key: "reach", header: "Jangkauan", align: "right", priority: 3, render: (t) => fmtN(t.metrics?.reach) },
          ]} />
      </Bagian>
    </div>
  );
}
