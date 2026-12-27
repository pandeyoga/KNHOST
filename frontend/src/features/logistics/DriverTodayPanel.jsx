import { useEffect, useState } from "react";
import { ArrowUp, ArrowDown, MapPin, Clock, Navigation, Phone, MessageCircle } from "lucide-react";
import { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Bagian } from "../../components/Kotak";
import StatusBadge from "../../components/StatusBadge";
import { listDeliveries, setMyRoute, STATUS_LABEL, mapsUrl, telUrl, waUrl, todayWib, uniqueNos } from "./logisticsApi";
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
    <Bagian testId="driver-today-panel" judul="Tugas saya hari ini" ket={formatDateId(today, "dd MMM yyyy")}
      kanan={<span className="text-fs-13 text-kn-text-2" data-testid="driver-today-summary"><b>{tasks.length}</b> tujuan aktif, <b>{doneToday.length}</b> terkirim hari ini</span>}>
      <ErrorNotice message={err} onRetry={load} testId="driver-today-error" />
      {tasks.length === 0 ? (
        <p className="text-fs-12 text-kn-text-2 mt-2" data-testid="driver-today-empty">Tidak ada pengiriman aktif yang ditugaskan kepada Anda.</p>
      ) : (
        <ol className="divide-y divide-kn-divider border-y border-kn-divider" data-testid="driver-today-list">
          {tasks.map((d, i) => {
            const late = d.eta && d.eta < today;
            return (
              <li key={d.id} data-testid={`driver-task-${d.id}`} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3 hover:bg-kn-neutral-soft sm:flex-nowrap">
                {/* Urutan tujuan: panah mengapit nomornya, jadi tombol kerja di bawah tetap satu baris rapi di HP. */}
                <div className="flex w-10 shrink-0 flex-col items-center gap-1">
                  <IconButton icon={ArrowUp} label="Naikkan urutan" testId={`driver-task-up-${d.id}`} disabled={busy || i === 0} onClick={() => move(i, -1)} />
                  <span className="text-fs-16 font-bold tabular-nums text-kn-text" data-testid={`driver-task-order-${d.id}`}>{i + 1}</span>
                  <IconButton icon={ArrowDown} label="Turunkan urutan" testId={`driver-task-down-${d.id}`} disabled={busy || i === tasks.length - 1} onClick={() => move(i, 1)} />
                </div>
                <button type="button" className="flex-1 text-left min-w-0" onClick={() => onOpen(d.id)}>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-fs-14 font-bold text-kn-action">{d.number}</span>
                    <span className="truncate text-fs-14 font-semibold">{d.customer_name}</span>
                    <StatusBadge status={d.status} domain="delivery" label={STATUS_LABEL[d.status]} />
                    {late && <StatusBadge tone="danger" label="Lewat perkiraan tiba" testId={`driver-task-late-${d.id}`} />}
                  </div>
                  <div className="text-fs-12 text-kn-text mt-0.5 flex items-start gap-1"><MapPin size={12} className="mt-0.5 shrink-0" /> <span className="min-w-0 break-words">{d.destination || "Tujuan belum diisi"}</span></div>
                  {d.receiver_phone && (
                    <div className="text-fs-12 text-kn-text mt-0.5 flex items-center gap-1 flex-wrap" data-testid={`driver-task-phone-${d.id}`}>
                      <Phone size={11} className="shrink-0 text-kn-action" /> {d.receiver_name_hint ? `${d.receiver_name_hint}, ` : ""}<span>{d.receiver_phone}</span>
                    </div>
                  )}
                  <div className="text-fs-12 text-kn-text-2 mt-0.5 flex items-center gap-2 flex-wrap">
                    <span className="flex items-center gap-1"><Clock size={12} aria-hidden="true" /> Perkiraan tiba {d.eta ? formatDateId(d.eta, "dd MMM yyyy") : "belum diisi"}</span>
                    <span>SJ {uniqueNos(d).join(", ")}</span>
                    {d.work_entity_name && <span data-testid={`driver-task-pt-${d.id}`}>{d.work_entity_name}</span>}
                    {d.vehicle_plate && <span>{d.vehicle_plate}</span>}
                    {d.last_position && <span>Posisi: {d.last_position.location}</span>}
                  </div>
                </button>
                <div className="grid w-full auto-cols-fr grid-flow-col gap-2 sm:flex sm:w-auto sm:items-center">
                  {d.receiver_phone && (<>
                    <a data-testid={`driver-task-call-${d.id}`} href={telUrl(d.receiver_phone)} onClick={(e) => e.stopPropagation()}
                      className="secondary-button btn-touch whitespace-nowrap max-sm:!px-2" title={`Telepon ${d.receiver_phone}`}><Phone size={13} /> Telepon</a>
                    <a data-testid={`driver-task-wa-${d.id}`} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}
                      href={waUrl(d.receiver_phone, `Halo${d.receiver_name_hint ? ` ${d.receiver_name_hint}` : ""}, saya ${"sopir"} Kain Nusantara membawa kiriman ${d.number} (${uniqueNos(d).join(", ")}) untuk ${d.customer_name}. Perkiraan tiba sebentar lagi, mohon disiapkan penerimaannya. Terima kasih.`)}
                      className="secondary-button btn-touch whitespace-nowrap max-sm:!px-2 !text-kn-success-text" title="Kirim WhatsApp ke penerima"><MessageCircle size={13} /> WhatsApp</a>
                  </>)}
                  {d.destination && (
                    <a data-testid={`driver-task-nav-${d.id}`} href={mapsUrl(d.destination)} target="_blank" rel="noopener noreferrer"
                      className="primary-button btn-touch whitespace-nowrap max-sm:!px-2" title="Buka Google Maps ke alamat tujuan">
                      <Navigation size={13} /> Navigasi
                    </a>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </Bagian>
  );
}
