/** ContentCalendar — kalender konten bulanan/mingguan + daftar; klik tanggal = konten baru, klik konten = rinciannya.
 *  Saringan (platform · status · kampanye) ada di balik "Saring (n)"; pilihan tampilan = PageTabs. */
import { useCallback, useEffect, useMemo, useState } from "react";
import apiErrorText from "../../utils/apiError";
import { CalendarDays, CalendarRange, ChevronLeft, ChevronRight, List, Plus, Filter, FileDown } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import PageTabs from "../../components/PageTabs";
import PostFormModal from "./PostFormModal";
import PostDetailModal from "./PostDetailModal";
import { mktApi, monthKey, monthLabel, StatusKonten, STATUS_KONTEN, PILIHAN_PLATFORM, latarStatus, namaKanal, fmtWhen, weekStart, weekDays, weekLabel, shiftDays } from "./marketingShared";
import WeekGrid from "./WeekGrid";
import { can } from "../../config/roles";
import { renderErrorText } from "../documents/docTypesAccess";
import { todayWib } from "../../utils/formatters";

const DOW = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"];

export default function ContentCalendar({ currentUser, selectedEntity = "all" }) {
  const [month, setMonth] = useState(monthKey());
  const [mode, setMode] = useState("month");
  const [week, setWeek] = useState(weekStart());
  const [posts, setPosts] = useState([]);
  const [meta, setMeta] = useState(null);
  const [campaigns, setCampaigns] = useState([]);
  const [filters, setFilters] = useState({ platform: "", status: "", campaign_id: "" });
  const [creating, setCreating] = useState(null);
  const [detailId, setDetailId] = useState("");
  const [loading, setLoading] = useState(true);
  const [galat, setGalat] = useState(null);
  const [exporting, setExporting] = useState(false);
  const [moveMsg, setMoveMsg] = useState(null);
  const [showFilters, setShowFilters] = useState(false);
  const multi = selectedEntity === "all";

  const load = useCallback(async () => {
    setLoading(true);
    const range = mode === "week" ? { from_date: week, to_date: weekDays(week)[6] } : { month };
    try { setPosts(await mktApi.posts({ ...range, entity_id: selectedEntity || undefined, ...Object.fromEntries(Object.entries(filters).filter(([, v]) => v)) })); setGalat(null); }
    catch (e) { setGalat(e); } finally { setLoading(false); }
  }, [month, week, mode, filters, selectedEntity]);
  const exportPdf = async () => {
    setExporting(true);
    try {
      const r = await axios.get(`${API}/marketing/calendar.pdf`, { params: { month, entity_id: selectedEntity || undefined }, responseType: "blob" });
      const url = URL.createObjectURL(r.data); const a = document.createElement("a"); a.href = url; a.download = `kalender-konten-${month}.pdf`; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    } catch (e) { setMoveMsg({ ok: false, text: await renderErrorText(e, "Kalender belum bisa diunduh.") }); } finally { setExporting(false); }
  };
  useEffect(() => { load(); }, [load]);
  useEffect(() => { mktApi.meta().then(setMeta).catch(() => {}); mktApi.campaigns().then(setCampaigns).catch(() => {}); }, []);

  const isWeek = mode === "week";
  const activeFilters = Object.values(filters).filter(Boolean).length;
  const shift = (d) => {
    if (isWeek) { setWeek(shiftDays(week, 7 * d)); return; }
    const [y, m] = month.split("-").map(Number); setMonth(monthKey(new Date(y, m - 1 + d, 1)));
  };
  const byDay = useMemo(() => { const map = {}; posts.forEach((p) => { const k = p.publish_at ? p.publish_at.slice(0, 10) : "__unscheduled"; (map[k] ||= []).push(p); }); return map; }, [posts]);
  const cells = useMemo(() => {
    const [y, m] = month.split("-").map(Number); const first = new Date(y, m - 1, 1); const lead = (first.getDay() + 6) % 7; const days = new Date(y, m, 0).getDate();
    const out = []; for (let i = 0; i < lead; i++) out.push(null); for (let d = 1; d <= days; d++) out.push(`${month}-${String(d).padStart(2, "0")}`); while (out.length % 7) out.push(null); return out;
  }, [month]);
  const today = todayWib();
  const unscheduled = byDay.__unscheduled || [];
  const canCreate = can(currentUser?.permissions, "marketing", "create");   // Sisir gerbang peran (2026-10-20) — POST /marketing/posts
  const hapusSaringan = () => setFilters({ platform: "", status: "", campaign_id: "" });
  const movePost = async (post, day) => {
    const to = `${day}T${post.publish_at.slice(11, 16) || "10:00"}`;
    setPosts((l) => l.map((p) => (p.id === post.id ? { ...p, publish_at: to } : p)));
    try {
      await mktApi.reschedule(post.id, to, post.publish_at);
      setMoveMsg({ ok: true, text: `"${post.title}" dipindah ke ${Number(day.slice(8))}/${Number(day.slice(5, 7))} jam ${to.slice(11)}.` });
    } catch (e) {
      setMoveMsg({ ok: false, text: apiErrorText(e, "Gagal memindah jadwal.") });
    }
    load();
  };

  return (
    <div className="grid grid-cols-1 gap-3" data-testid="mkt-calendar">
      <ListToolbar testId="mkt-toolbar"
        count={<span data-testid="mkt-post-count">{isWeek ? posts.filter((p) => p.publish_at).length : posts.length} konten{loading ? ", memuat…" : ""}</span>}
        actions={<>
          <Button icon={FileDown} sibuk={exporting} onClick={exportPdf} testId="mkt-export-pdf">Unduh PDF</Button>
          {canCreate && <Button jenis="utama" icon={Plus} onClick={() => setCreating({ publish_at: "" })} testId="mkt-new-post">Konten baru</Button>}
        </>}>
        <div className="flex items-center gap-1">
          <IconButton icon={ChevronLeft} label={isWeek ? "Minggu sebelumnya" : "Bulan sebelumnya"} onClick={() => shift(-1)} testId={isWeek ? "mkt-prev-week" : "mkt-prev-month"} />
          <span className="min-w-[130px] text-center text-fs-14 font-bold" data-testid={isWeek ? "mkt-week-label" : "mkt-month-label"}>{isWeek ? weekLabel(week) : monthLabel(month)}</span>
          <IconButton icon={ChevronRight} label={isWeek ? "Minggu berikutnya" : "Bulan berikutnya"} onClick={() => shift(1)} testId={isWeek ? "mkt-next-week" : "mkt-next-month"} />
        </div>
        <Button onClick={() => (isWeek ? setWeek(weekStart()) : setMonth(monthKey()))} testId="mkt-today">{isWeek ? "Minggu ini" : "Bulan ini"}</Button>
        <Button icon={Filter} aria-expanded={showFilters} onClick={() => setShowFilters((v) => !v)} testId="mkt-filter-toggle">Saring{activeFilters ? ` (${activeFilters})` : ""}</Button>
      </ListToolbar>
      {showFilters && (
        <ListToolbar testId="mkt-filters">
          <FilterSelect testId="mkt-filter-platform" ariaLabel="Platform" value={filters.platform} onChange={(v) => setFilters((f) => ({ ...f, platform: v }))}
            options={[{ key: "", label: "Semua platform" }, ...PILIHAN_PLATFORM]} />
          <FilterSelect testId="mkt-filter-status" ariaLabel="Status konten" value={filters.status} onChange={(v) => setFilters((f) => ({ ...f, status: v }))}
            options={[{ key: "", label: "Semua status" }, ...Object.entries(STATUS_KONTEN).map(([key, label]) => ({ key, label }))]} />
          <FilterSelect testId="mkt-filter-campaign" ariaLabel="Kampanye" value={filters.campaign_id} onChange={(v) => setFilters((f) => ({ ...f, campaign_id: v }))}
            options={[{ key: "", label: "Semua kampanye" }, ...campaigns.map((c) => ({ key: c.id, label: c.name }))]} />
          {activeFilters > 0 && <Button jenis="teks" testId="mkt-filter-reset" onClick={hapusSaringan}>Hapus saringan</Button>}
        </ListToolbar>
      )}
      {galat && mode !== "list" && <ErrorNotice message={galat} onRetry={load} />}
      {moveMsg && <div className={`notice-bar ${moveMsg.ok ? "success" : "danger"}`} data-testid="mkt-move-msg"><span>{moveMsg.text}</span></div>}
      <PageTabs testId="mkt-mode" value={mode} onChange={setMode} ariaLabel="Tampilan kalender" className="!mb-0"
        tabs={[
          { key: "month", label: "Kalender", icon: CalendarDays, testId: "mkt-mode-month" },
          { key: "week", label: "Minggu", icon: CalendarRange, testId: "mkt-mode-week" },
          { key: "list", label: "Daftar", icon: List, testId: "mkt-mode-list" },
        ]} />

      {isWeek ? (
        <WeekGrid week={week} posts={posts} multi={multi} canCreate={canCreate} onCreate={(day) => setCreating({ publish_at: `${day}T10:00` })} onOpen={setDetailId} onMove={canCreate ? movePost : null} />
      ) : mode === "month" ? (
        <div className="overflow-x-auto rounded-lg border border-kn-divider bg-white" data-testid="mkt-month-grid">
          <div className="min-w-[760px]">
            <div className="grid grid-cols-7 border-b border-kn-divider text-center text-fs-12 font-bold text-kn-text-2">{DOW.map((d) => <div key={d} className="py-1.5">{d}</div>)}</div>
            <div className="grid grid-cols-7">
              {cells.map((day, i) => (
                <div key={i} className={`min-h-[104px] min-w-0 border-b border-r border-kn-divider p-1 ${day ? (canCreate ? "cursor-pointer hover:bg-kn-action-soft" : "") : "bg-kn-neutral-soft"}`} data-testid={day ? `mkt-day-${day}` : undefined}
                  onClick={() => day && canCreate && setCreating({ publish_at: `${day}T10:00` })}>
                  {day && <p className={`mb-1 text-right text-fs-12 font-bold ${day === today ? "text-kn-action" : "text-kn-text-2"}`}>{Number(day.slice(8))}{day === today ? " · hari ini" : ""}</p>}
                  {(byDay[day] || []).slice(0, 4).map((p) => <KotakKonten key={p.id} post={p} multi={multi} onClick={(e) => { e.stopPropagation(); setDetailId(p.id); }} />)}
                  {(byDay[day] || []).length > 4 && (
                    <button type="button" className="text-fs-12 text-kn-action" data-testid={`mkt-day-lagi-${day}`}
                      onClick={(e) => { e.stopPropagation(); setWeek(weekStart(new Date(`${day}T00:00:00`))); setMode("week"); }}>{byDay[day].length - 4} lagi</button>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : (
        <div data-testid="mkt-list">
          <ResponsiveTable testId="mkt-list-tabel" rows={posts} rowTestId={(p) => `mkt-list-row-${p.id}`} what="konten" onRowClick={(p) => setDetailId(p.id)} activeKey={detailId}
            loading={loading} error={galat} onRetry={load} filtered={activeFilters > 0} onReset={hapusSaringan}
            empty="Belum ada konten bulan ini. Tekan Konten baru atau tanggal di kalender."
            columns={[
              { key: "title", header: "Konten", mobile: "title", lebar: 320, render: (p) => <b>{p.title}</b> },
              { key: "publish_at", header: "Tayang", mobile: "subtitle", render: (p) => (p.publish_at ? fmtWhen(p.publish_at) : "Belum dijadwalkan") },
              { key: "platforms", header: "Platform", priority: 1, render: (p) => namaKanal(p.platforms) },
              { key: "accounts", header: "Akun", priority: 4, render: (p) => (p.accounts || []).map((a) => `@${a.handle}`).join(", ") },
              { key: "campaign_name", header: "Kampanye", priority: 3 },
              multi && { key: "entity_name", header: "Badan usaha", priority: 5, render: (p) => <span data-testid={`mkt-entity-badge-${p.id}`}>{p.entity_name}</span> },
              { key: "pic_name", header: "Penanggung jawab", priority: 2, render: (p) => p.pic_name || "Belum ada" },
              { key: "status", header: "Status", mobile: "badge", render: (p) => <StatusKonten status={p.status} /> },
            ]} />
        </div>
      )}

      {unscheduled.length > 0 && mode === "month" && (
        <section className="section-card" data-testid="mkt-unscheduled">
          <div className="section-head"><h2>Ide dan draf belum berjadwal ({unscheduled.length})</h2></div>
          <div className="section-body flex flex-wrap gap-2">{unscheduled.map((p) => <KotakKonten key={p.id} post={p} lebar onClick={() => setDetailId(p.id)} />)}</div>
        </section>
      )}

      {creating && <PostFormModal meta={meta} campaigns={campaigns} initial={creating} currentUser={currentUser} onClose={() => setCreating(null)} onSaved={(p) => { setCreating(null); load(); setDetailId(p.id); }} />}
      {detailId && <PostDetailModal postId={detailId} meta={meta} campaigns={campaigns} currentUser={currentUser} onClose={() => setDetailId("")} onChanged={load} onOpenPost={setDetailId} />}
    </div>
  );
}

/** Satu konten di kalender: judul terbaca utuh (sampai dua baris), latarnya mengikuti arti status. */
function KotakKonten({ post, onClick, lebar, multi }) {
  const jam = post.publish_at ? `${post.publish_at.slice(11, 16)} ` : "";
  return (
    <button type="button" onClick={onClick} data-testid={`mkt-post-chip-${post.id}`} title={[STATUS_KONTEN[post.status], namaKanal(post.platforms), post.entity_name].filter(Boolean).join(" · ")}
      className={`rounded px-1.5 py-1 text-left text-fs-12 leading-tight ${latarStatus(post.status)} ${lebar ? "max-sm:min-h-touch" : "mb-1 block w-full"}`}>
      <span className="line-clamp-2 break-words"><b>{jam}</b>{post.title}</span>
      {multi && post.entity_name && <span className="block truncate text-kn-text-2">{post.entity_name}</span>}
    </button>
  );
}
