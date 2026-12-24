import { useEffect, useState } from "react";
import { Route, ArrowUp, ArrowDown, MapPin, Clock, CheckCircle2, AlertTriangle, Navigation, Phone, MessageCircle } from "lucide-react";
import { listDeliveries, setMyRoute, STATUS_LABEL, STATUS_PILL, mapsUrl, telUrl, waUrl, todayWib, uniqueNos } from "./logisticsApi";
import { formatDateId } from "../../components/KNDatePicker";
import { wibDate } from "../../utils/formatters";

// Tugas sopir hari ini: pengiriman milik sopir yang login untuk PT mana pun, berurutan tujuan (bisa disusun ulang).
const ACTIVE = ["prepared", "loaded", "in_transit"];

export default function DriverTodayPanel({ onOpen, refreshKey, tanpaPerjalanan = false, sembunyiKosong = false }) {
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const today = todayWib();

  async function load() {
    try { setRows(await listDeliveries({ mine: true })); setErr(""); }
    catch (e) { setErr(e.response?.data?.detail || "Gagal memuat tugas."); }
  }
  useEffect(() => { load(); }, [refreshKey]); // eslint-disable-line

  // G4-A — kiriman yang ikut perjalanan diurus dari layar perjalanannya.
  const tasks = rows.filter((d) => ACTIVE.includes(d.status) && !(tanpaPerjalanan && d.perjalanan_id));
  const doneToday = rows.filter((d) => ["delivered", "completed"].includes(d.status) && wibDate(d.delivered_at || d.completed_at) === today);

  async function move(i, dir) {
    const j = i + dir;
    if (j < 0 || j >= tasks.length) return;
    const next = [...tasks]; [next[i], next[j]] = [next[j], next[i]];
    setBusy(true); setErr("");
    try { await setMyRoute(next.map((d) => d.id)); await load(); }
    catch (e) { setErr(e.response?.data?.detail || "Gagal menyimpan urutan."); }
    finally { setBusy(false); }
  }

  if (sembunyiKosong && !tasks.length && !err) return null;
  return (
    <section className="section-card !p-3" data-testid="driver-today-panel">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <span className="flex items-center gap-1.5 text-fs-13 font-bold"><Route size={15} className="text-kn-action" /> Tugas Saya Hari Ini <span className="text-kn-text-2 font-normal">· {formatDateId(today, "dd MMM yyyy")}</span></span>
        <span className="text-fs-12 text-kn-text-2 flex items-center gap-1" data-testid="driver-today-summary"><b>{tasks.length}</b> tujuan aktif · <CheckCircle2 size={12} className="text-kn-success-text" /> <b>{doneToday.length}</b> terkirim hari ini</span>
      </div>
      {err && <div className="notice-bar danger !my-2 !py-1.5" data-testid="driver-today-error"><span className="text-fs-12">{err}</span></div>}
      {tasks.length === 0 ? (
        <p className="text-fs-12 text-kn-text-2 mt-2" data-testid="driver-today-empty">Tidak ada pengiriman aktif yang ditugaskan kepada Anda.</p>
      ) : (
        <ol className="grid gap-1.5 mt-2" data-testid="driver-today-list">
          {tasks.map((d, i) => {
            const late = d.eta && d.eta < today;
            return (
              <li key={d.id} data-testid={`driver-task-${d.id}`} className="flex flex-wrap sm:flex-nowrap items-stretch gap-2 rounded-lg border border-kn-divider bg-white hover:bg-kn-neutral-soft">
                <div className="w-9 flex items-center justify-center rounded-l-lg bg-kn-action text-white text-fs-14 font-bold tabular-nums" data-testid={`driver-task-order-${d.id}`}>{i + 1}</div>
                <button type="button" className="flex-1 text-left py-2 min-w-0" onClick={() => onOpen(d.id)}>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono text-fs-12 font-bold text-kn-action">{d.number}</span>
                    <span className="text-fs-12 font-semibold truncate">{d.customer_name}</span>
                    <span className={`status-pill ${STATUS_PILL[d.status]}`}>{STATUS_LABEL[d.status]}</span>
                    {late && <span className="flex items-center gap-1 text-fs-12 font-bold text-kn-danger-text" data-testid={`driver-task-late-${d.id}`}><AlertTriangle size={11} /> Lewat ETA</span>}
                  </div>
                  <div className="text-fs-12 text-kn-text-2 mt-0.5 flex items-center gap-1 truncate"><MapPin size={11} className="shrink-0" /> {d.destination || "Tujuan belum diisi"}</div>
                  {d.receiver_phone && (
                    <div className="text-fs-12 text-kn-text mt-0.5 flex items-center gap-1 flex-wrap" data-testid={`driver-task-phone-${d.id}`}>
                      <Phone size={11} className="shrink-0 text-kn-action" /> {d.receiver_name_hint ? `${d.receiver_name_hint} · ` : ""}<span className="font-mono">{d.receiver_phone}</span>
                    </div>
                  )}
                  <div className="text-fs-12 text-kn-text-2 mt-0.5 flex items-center gap-2 flex-wrap">
                    <span className="flex items-center gap-1"><Clock size={10} /> ETA {d.eta ? formatDateId(d.eta, "dd MMM yyyy") : "—"}</span>
                    <span>SJ {uniqueNos(d).join(", ")}</span>
                    {d.work_entity_name && <span data-testid={`driver-task-pt-${d.id}`}>{d.work_entity_name}</span>}
                    {d.vehicle_plate && <span>{d.vehicle_plate}</span>}
                    {d.last_position && <span>Posisi: {d.last_position.location}</span>}
                  </div>
                </button>
                <div className="flex items-center gap-1 pr-1.5 pl-1.5 sm:pl-0 pb-1.5 sm:pb-0 w-full sm:w-auto flex-wrap">
                  {d.receiver_phone && (<>
                    <a data-testid={`driver-task-call-${d.id}`} href={telUrl(d.receiver_phone)} onClick={(e) => e.stopPropagation()}
                      className="secondary-button btn-touch whitespace-nowrap" title={`Telepon ${d.receiver_phone}`}><Phone size={13} /> Telepon</a>
                    <a data-testid={`driver-task-wa-${d.id}`} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}
                      href={waUrl(d.receiver_phone, `Halo${d.receiver_name_hint ? ` ${d.receiver_name_hint}` : ""}, saya ${"sopir"} Kain Nusantara membawa kiriman ${d.number} (${uniqueNos(d).join(", ")}) untuk ${d.customer_name}. Perkiraan tiba sebentar lagi, mohon disiapkan penerimaannya. Terima kasih.`)}
                      className="secondary-button btn-touch whitespace-nowrap !text-kn-success-text" title="Kirim WhatsApp ke penerima"><MessageCircle size={13} /> WA</a>
                  </>)}
                  {d.destination && (
                    <a data-testid={`driver-task-nav-${d.id}`} href={mapsUrl(d.destination)} target="_blank" rel="noopener noreferrer"
                      className="primary-button btn-touch whitespace-nowrap" title="Buka Google Maps ke alamat tujuan">
                      <Navigation size={13} /> Navigasi
                    </a>
                  )}
                  <div className="flex flex-col justify-center gap-0.5">
                    <button type="button" data-testid={`driver-task-up-${d.id}`} className="icon-button" disabled={busy || i === 0} onClick={() => move(i, -1)} title="Naikkan urutan" aria-label="Naikkan urutan"><ArrowUp size={15} /></button>
                    <button type="button" data-testid={`driver-task-down-${d.id}`} className="icon-button" disabled={busy || i === tasks.length - 1} onClick={() => move(i, 1)} title="Turunkan urutan" aria-label="Turunkan urutan"><ArrowDown size={15} /></button>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
