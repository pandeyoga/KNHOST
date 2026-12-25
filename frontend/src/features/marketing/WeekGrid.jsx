/** WeekGrid — tampilan mingguan kalender konten: 7 kolom Senin–Minggu, konten terurut jam tayang. */
import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { IconButton } from "../../components/Button";
import { namaKanal, StatusKonten, weekDays } from "./marketingShared";
import { todayWib } from "../../utils/formatters";

const DOW = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"];

export default function WeekGrid({ week, posts, multi, canCreate, onCreate, onOpen, onMove }) {
  const [dragId, setDragId] = useState("");
  const [overDay, setOverDay] = useState("");
  const movable = (p) => !!onMove && p.status !== "published";
  const drop = (day) => {
    const p = posts.find((x) => x.id === dragId);
    setDragId(""); setOverDay("");
    if (p && p.publish_at.slice(0, 10) !== day) onMove(p, day);
  };
  const days = weekDays(week);
  const today = todayWib();   // sorotan "hari ini" = tanggal WIB (bukan zona perangkat)
  const byDay = useMemo(() => {
    const map = {};
    posts.filter((p) => p.publish_at).forEach((p) => { (map[p.publish_at.slice(0, 10)] ||= []).push(p); });
    Object.values(map).forEach((l) => l.sort((a, b) => a.publish_at.localeCompare(b.publish_at)));
    return map;
  }, [posts]);

  return (
    <div className="grid gap-1.5">
    {onMove && <p className="m-0 text-fs-12 text-kn-text-2" data-testid="mkt-week-drag-hint">Seret konten ke hari lain untuk memindah jadwal; jamnya tetap. Konten yang sudah tayang tidak bisa dipindah.</p>}
    <div className="overflow-x-auto rounded-lg border border-kn-divider bg-white" data-testid="mkt-week-grid">
      <div className="grid min-w-[840px] grid-cols-7">
        {days.map((day, i) => (
          <div key={day} data-testid={`mkt-week-day-${day}`}
            onDragOver={(e) => { if (!dragId) return; e.preventDefault(); e.dataTransfer.dropEffect = "move"; setOverDay(day); }}
            onDragLeave={() => setOverDay((d) => (d === day ? "" : d))}
            onDrop={(e) => { e.preventDefault(); drop(day); }}
            className={`flex min-h-[320px] min-w-0 flex-col border-r border-kn-divider last:border-r-0 ${overDay === day ? "bg-kn-action-soft" : ""}`}>
            <div className="flex items-center justify-between border-b border-kn-divider px-2 py-1.5">
              <div>
                <p className="m-0 text-fs-12 text-kn-text-2">{DOW[i]}{day === today ? " · hari ini" : ""}</p>
                <p className={`m-0 text-fs-16 font-bold leading-tight ${day === today ? "text-kn-action" : "text-kn-text"}`}>{Number(day.slice(8))}</p>
              </div>
              {canCreate && <IconButton kecil icon={Plus} label="Konten baru di hari ini" onClick={() => onCreate(day)} testId={`mkt-week-add-${day}`} />}
            </div>
            <div className="grid content-start gap-1.5 p-1.5">
              {(byDay[day] || []).map((p) => (
                <button key={p.id} type="button" onClick={() => onOpen(p.id)} data-testid={`mkt-week-card-${p.id}`}
                  draggable={movable(p)} onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", p.id); setDragId(p.id); }}
                  onDragEnd={() => { setDragId(""); setOverDay(""); }}
                  className={`grid min-w-0 gap-1 rounded-md border border-kn-divider bg-white p-2 text-left text-fs-12 hover:border-kn-action ${movable(p) ? "cursor-grab active:cursor-grabbing" : ""} ${dragId === p.id ? "opacity-40" : ""}`}>
                  <span className="font-bold text-kn-text-2">{p.publish_at.slice(11, 16)}</span>
                  <span className="break-words text-fs-13 font-semibold leading-snug">{p.title}</span>
                  <span className="text-kn-text-2">{namaKanal(p.platforms)}</span>
                  <span className="text-kn-text-2">{p.pic_name || "Belum ada penanggung jawab"}{multi && p.entity_name ? ` · ${p.entity_name}` : ""}</span>
                  <span><StatusKonten status={p.status} /></span>
                </button>
              ))}
              {!(byDay[day] || []).length && <p className="m-0 py-4 text-center text-fs-12 text-kn-text-2">Kosong</p>}
            </div>
          </div>
        ))}
      </div>
    </div>
    </div>
  );
}
