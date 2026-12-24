import { useEffect, useMemo, useRef, useState } from "react";
import apiErrorText from "../../utils/apiError";
import L from "leaflet";
import axios, { API } from "../../services/apiClient";
import { RefreshCw } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import { ListToolbar } from "../../components/ListPageParts";
import StatusBadge from "../../components/StatusBadge";
import EntityBadge from "../../components/EntityBadge";
import { timeAgo, fmtTime, todayStr, wsTrackUrl, upsertPosition, isFreshTs } from "./trackingUtils";

const BANDUNG = [-6.91747, 107.61912];
// Warna titik di peta (pustaka peta memerlukan nilai warna langsung); di luar peta keadaan ditulis dengan lencana.
const ONLINE_COLOR = "#1F9D55";
const OFFLINE_COLOR = "#6E6E73";
const keadaan = (p) => (p.online ? "Aktif" : "Tidak aktif");
const Titik = ({ aktif }) => <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-full" aria-hidden="true" style={{ background: aktif ? ONLINE_COLOR : OFFLINE_COLOR }} />;

export default function LiveTrackingView({ currentUser, selectedEntity }) {
  const params = useMemo(
    () => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}),
    [selectedEntity]
  );
  const token = typeof window !== "undefined" ? localStorage.getItem("kn_token") || "" : "";

  const [positions, setPositions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedEmp, setSelectedEmp] = useState("");
  const [wsLive, setWsLive] = useState(false);
  const [trailEmp, setTrailEmp] = useState("");
  const [trailInfo, setTrailInfo] = useState({ loaded: 0, total: 0, loading: false });

  const mapRef = useRef(null);
  const containerRef = useRef(null);
  const markersRef = useRef({});
  const trailRef = useRef(null);
  const didFitRef = useRef(false);
  const wsRef = useRef(null);

  // ─── Init Leaflet map (sekali) ───
  useEffect(() => {
    if (mapRef.current || !containerRef.current) return undefined;
    const map = L.map(containerRef.current, { zoomControl: true, attributionControl: true }).setView(BANDUNG, 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: "\u00a9 OpenStreetMap",
    }).addTo(map);
    mapRef.current = map;
    setTimeout(() => map.invalidateSize(), 200);
    return () => {
      try { map.remove(); } catch (_) { /* noop */ }
      mapRef.current = null;
      markersRef.current = {};
      trailRef.current = null;
      didFitRef.current = false;
    };
  }, []);

  // ─── Polling backbone (selalu jalan; WS hanya pempercepat realtime) ───
  async function loadLatest(showSpin = false) {
    if (showSpin) setLoading(true);
    try {
      const r = await axios.get(`${API}/hr/field-tracks/latest`, { params });
      const list = (Array.isArray(r.data) ? r.data : []).map((p) => ({ ...p, online: isFreshTs(p.ts) }));
      setPositions(list);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat posisi lapangan."));
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { loadLatest(true); }, [selectedEntity]); // eslint-disable-line
  useEffect(() => {
    const id = setInterval(() => loadLatest(false), 12000);
    return () => clearInterval(id);
  }, [selectedEntity]); // eslint-disable-line

  // ─── WebSocket realtime (subscribe) — merge ke state; fallback polling tetap aktif ───
  useEffect(() => {
    if (!token) return undefined;
    let ws;
    try {
      ws = new WebSocket(wsTrackUrl(token, "subscribe"));
    } catch (_) { return undefined; }
    wsRef.current = ws;
    ws.onopen = () => setWsLive(true);
    ws.onclose = () => setWsLive(false);
    ws.onerror = () => setWsLive(false);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "snapshot" && Array.isArray(msg.data)) {
          setPositions((prev) => {
            let next = prev;
            msg.data.forEach((p) => { next = upsertPosition(next, p); });
            return next;
          });
        } else if (msg.type === "position" && msg.data) {
          setPositions((prev) => upsertPosition(prev, msg.data));
        }
      } catch (_) { /* noop */ }
    };
    return () => { try { ws.close(); } catch (_) { /* noop */ } wsRef.current = null; };
  }, [token]);

  // ─── Sync marker peta saat positions berubah ───
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const seen = new Set();
    positions.forEach((p) => {
      if (p.lat == null || p.lon == null) return;
      seen.add(p.employee_id);
      const color = p.online ? ONLINE_COLOR : OFFLINE_COLOR;
      const ll = [p.lat, p.lon];
      let mk = markersRef.current[p.employee_id];
      if (mk) {
        mk.setLatLng(ll);
        mk.setStyle({ color, fillColor: color });
      } else {
        mk = L.circleMarker(ll, { radius: 8, color, fillColor: color, fillOpacity: 0.85, weight: 3 });
        mk.addTo(map);
        mk.on("click", () => { setSelectedEmp(p.employee_id); loadTrail(p.employee_id); });
        markersRef.current[p.employee_id] = mk;
      }
      mk.bindTooltip(`${p.employee_name}: ${keadaan(p).toLowerCase()}, ${timeAgo(p.ts)}`, { direction: "top", offset: [0, -6] });
    });
    // hapus marker karyawan yang hilang
    Object.keys(markersRef.current).forEach((eid) => {
      if (!seen.has(eid)) { try { map.removeLayer(markersRef.current[eid]); } catch (_) { /* noop */ } delete markersRef.current[eid]; }
    });
    if (!didFitRef.current && positions.length) {
      const pts = positions.filter((p) => p.lat != null).map((p) => [p.lat, p.lon]);
      if (pts.length) { try { map.fitBounds(pts, { padding: [40, 40], maxZoom: 15 }); didFitRef.current = true; } catch (_) { /* noop */ } }
    }
  }, [positions]);

  // ─── Breadcrumb (jejak) seorang karyawan hari ini ───
  // T-03 Lapis 4 — dimuat PER HALAMAN (500 titik) dan digambar bertahap: ribuan titik
  // tidak lagi ditarik dalam satu respons; garis diperpanjang tiap halaman tiba.
  async function loadTrail(empId) {
    setTrailEmp(empId);
    setTrailInfo({ loaded: 0, total: 0, loading: true });
    try {
      const map = mapRef.current;
      if (!map) return;
      if (trailRef.current) { try { map.removeLayer(trailRef.current); } catch (_) { /* noop */ } trailRef.current = null; }
      let page = 1; let pts = []; let total = 0; let hasMore = true;
      while (hasMore && page <= 40) {
        const r = await axios.get(`${API}/hr/field-tracks`, { params: { ...params, employee_id: empId, date: todayStr(), page, page_size: 500 } });
        const rows = Array.isArray(r.data?.items) ? r.data.items : [];
        total = Number(r.data?.total || 0); hasMore = Boolean(r.data?.has_more);
        pts = pts.concat(rows.filter((x) => x.lat != null).map((x) => [x.lat, x.lon]));
        if (pts.length >= 2) {
          if (!trailRef.current) trailRef.current = L.polyline(pts, { color: "#0058CC", weight: 3, opacity: 0.7, dashArray: "4 4" }).addTo(map);
          else trailRef.current.setLatLngs(pts);
          if (page === 1) { try { map.fitBounds(pts, { padding: [50, 50], maxZoom: 16 }); } catch (_) { /* noop */ } }
        }
        setTrailInfo({ loaded: pts.length, total, loading: hasMore });
        page += 1;
      }
      setTrailInfo({ loaded: pts.length, total, loading: false });
    } catch (_) { setTrailInfo({ loaded: 0, total: 0, loading: false }); }
  }
  function focusEmp(p) {
    setSelectedEmp(p.employee_id);
    loadTrail(p.employee_id);
    if (mapRef.current && p.lat != null) mapRef.current.setView([p.lat, p.lon], 16);
  }

  const semuaPt = !selectedEntity || selectedEntity === "all";
  const onlineCount = positions.filter((p) => p.online).length;

  return (
    <div data-testid="live-tracking-view">
      <ErrorNotice message={error} onRetry={() => loadLatest(true)} onDismiss={() => setError("")} testId="live-tracking-error" />

      <ListToolbar testId="live-bilah" count={loading ? null : <span data-testid="live-online-count">{`${onlineCount} aktif dari ${positions.length} karyawan lapangan`}</span>}
        actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="live-tracking-refresh" onClick={() => loadLatest(true)} />}>
        {/* UAT 24 Okt (audit UI tahap 2) — G5-65: lencana menyatakan sambungan, bukan jumlah yang aktif (bisa 0). */}
        <StatusBadge testId="live-ws-status" tone={wsLive ? "success" : "neutral"} icon={wsLive ? "check" : "clock"} label={wsLive ? "Terhubung langsung" : "Diperbarui berkala"} />
      </ListToolbar>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[320px_minmax(0,1fr)]">
        {/* Peta — di HP tampil lebih dulu, daftar karyawan di bawahnya. */}
        <div className="section-card overflow-hidden lg:order-2">
          <div ref={containerRef} data-testid="live-tracking-map" role="application" aria-label="Peta posisi karyawan lapangan" className="h-[340px] w-full lg:h-[560px]" />
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2 text-fs-14 text-kn-text-2">
            <span className="inline-flex items-center gap-1.5"><Titik aktif /> Aktif (kurang dari 10 menit)</span>
            <span className="inline-flex items-center gap-1.5"><Titik /> Tidak aktif</span>
            {positions[0]?.ts && <span className="lg:ml-auto">Posisi terakhir pukul {fmtTime(positions[0].ts)}</span>}
          </div>
        </div>

        {/* Daftar karyawan lapangan */}
        <div className="section-card lg:order-1">
          {loading ? (
            <div className="py-10 text-center text-fs-14 text-kn-text-2" data-testid="live-tracking-loading">Memuat posisi…</div>
          ) : positions.length === 0 ? (
            <EmptyState compact testId="live-tracking-empty" title="Belum ada posisi yang terkirim." text="Posisi terkirim saat karyawan lapangan memulai kunjungan dari HP-nya." />
          ) : (
            <div className="max-h-[600px] divide-y divide-kn-divider overflow-y-auto">
              {positions.map((p) => (
                <button key={p.employee_id} type="button" data-testid={`live-emp-${p.employee_id}`} onClick={() => focusEmp(p)} aria-pressed={selectedEmp === p.employee_id}
                  className={`block min-h-[44px] w-full px-3 py-2.5 text-left hover:bg-kn-neutral-soft ${selectedEmp === p.employee_id ? "bg-kn-action-soft" : ""}`}>
                  <span className="flex items-center gap-2 text-fs-14">
                    <Titik aktif={p.online} />
                    <b className="min-w-0 flex-1 truncate text-kn-text">{p.employee_name}</b>
                    {semuaPt && <EntityBadge entityId={p.entity_id} />}
                    <span className={p.online ? "text-kn-success-text" : "text-kn-text-2"}>{keadaan(p)}</span>
                  </span>
                  <span className="mt-0.5 block pl-[18px] text-fs-13 text-kn-text-2">
                    {[timeAgo(p.ts), p.battery != null && `baterai ${Math.round(p.battery)}%`, p.accuracy != null && `akurasi ±${Math.round(p.accuracy)} m`].filter(Boolean).join(", ")}
                  </span>
                </button>
              ))}
            </div>
          )}
          {trailEmp && (
            <div className="flex items-center justify-between gap-2 border-t border-kn-divider px-3 py-2 text-fs-14 text-kn-text-2">
              <span data-testid="live-trail-info">{trailInfo.loading ? `Memuat jejak… ${trailInfo.loaded}/${trailInfo.total} titik` : `Jejak hari ini: ${trailInfo.loaded} titik${trailInfo.total > trailInfo.loaded ? ` dari ${trailInfo.total}` : ""}`}</span>
              <Button jenis="teks" kecil testId="live-clear-trail" onClick={() => {
                setTrailEmp("");
                if (trailRef.current && mapRef.current) { try { mapRef.current.removeLayer(trailRef.current); } catch (_) { /* noop */ } trailRef.current = null; }
              }}>Sembunyikan jejak</Button>
            </div>
          )}
          {!loading && positions.length > 0 && !trailEmp && <p className="border-t border-kn-divider px-3 py-2 text-fs-13 text-kn-text-2">Klik karyawan untuk melihat jejaknya hari ini di peta.</p>}
        </div>
      </div>
    </div>
  );
}
