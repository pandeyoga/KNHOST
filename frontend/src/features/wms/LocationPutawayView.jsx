/**
 * Lokasi Rak: denah gudang (isi tiap rak, roll yang belum punya rak, alamat yang sudah tidak ada), stok per rak, simpan antar gedung, dan antrean
 * potong. Gudangnya dipilih di bilah atas saja. Angkanya dari satu bacaan (`/locations`), semua PT, karena raknya dipakai bersama; tiap angka ditulis di satu
 * tempat, jadi tidak ada kartu yang mengulang isi tab.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MapPin } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import { PageHeader } from "../../components/ListPageParts";
import PageTabs from "../../components/PageTabs";
import { can } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { useLive } from "../../hooks/useLiveList";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import { entityShortById } from "../../utils/entityLabel";
import { useLocationScope, LocationScopeBadge } from "./LocationScopeBadge";
import PendingCutsPanel from "./PendingCutsPanel";
import PutawayOrdersPanel from "./PutawayOrdersPanel";
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import DaftarGudangRak from "./location/DaftarGudangRak";
import StockTreePanel from "./location/StockTreePanel";
import SusunanGudang from "./location/SusunanGudang";
import { alamatTingkat, angkaPt, fmtUnits, normalizeZones, rollPerBin, TERMS } from "./location/locUtils";

export default function LocationPutawayView({ currentUser, selectedEntity }) {
  const { gudangTunggal, gudangIds, pilihGudang, entities } = useEntityScope() || {};   // T-41 — gudangnya dipilih di bilah atas
  const [tab, setTab] = useState("susunan");
  const locScope = useLocationScope();
  const [pilihan, setPilihan] = useState("");     // PT terarsip dibaca menurut PT-nya: bilah atas tidak memilih gudang, jadi disimpan di sini
  const whId = gudangTunggal || pilihan;
  const [loc, setLoc] = useState(null);
  const [pohonPt, setPohonPt] = useState(null);   // pohon stok PT yang disaring; null = semua PT
  const [segar, setSegar] = useState(0);          // naik tiap datanya dibaca ulang, supaya daftar roll yang terbuka ikut
  const [error, setError] = useState(null);
  const [owners, setOwners] = useState([]);
  useEffect(() => {
    axios.get(`${API}/entities`).then((r) => setOwners((Array.isArray(r.data) ? r.data : r.data?.items || [])
      .map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.name || "PT tanpa nama" })))).catch(() => setOwners([]));
  }, []);
  const perms = currentUser?.permissions;
  const isSup = can(perms, "wms", "approve");   // PR-T7 — = placement_rules.is_supervisor (izin wms.approve sejak PR-T2)
  const bolehTaruh = can(perms, "warehouse", "update");

  const pt = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";
  const giliran = useRef(0);
  const muat = useCallback(async ({ quiet = true } = {}) => {
    if (!whId) { setSegar((n) => n + 1); return; }
    giliran.current += 1;
    const saya = giliran.current;   // jawaban gudang/PT sebelumnya yang datang belakangan diabaikan
    if (!quiet) setError(null);
    try {
      const [l, tree] = await Promise.all([
        axios.get(`${API}/warehouses/${whId}/locations`),
        // Isi rak dihitung semua PT. Angka satu PT dibaca dari pohon stoknya.
        pt ? axios.get(`${API}/warehouses/${whId}/stock-tree`, { params: { owner: pt } }).catch(() => null) : Promise.resolve(null),
      ]);
      if (saya !== giliran.current) return;
      setLoc(l.data); setPohonPt(tree?.data?.tree || null); setSegar((n) => n + 1);
    } catch (e) {
      if (!quiet && saya === giliran.current) setError(e);
    }
  }, [whId, pt]);
  useEffect(() => { setLoc(null); setError(null); }, [whId]);
  useEffect(() => { if (whId) muat({ quiet: false }); }, [muat, whId]);
  useLive(LIVE_TOPICS_WMS.stock, () => muat(), { anyEntity: true });

  const zones = useMemo(() => normalizeZones(loc?.zones), [loc]);
  const bins = useMemo(() => {   // rak tanpa tingkat: alamatnya "Baris A/A-01", tingkatnya tidak disebut
    const n = {};
    (loc?.bins || []).forEach((b) => { n[b.rack_id] = (n[b.rack_id] || 0) + 1; });
    return (loc?.bins || []).map((b) => ({ ...b, path: n[b.rack_id] === 1 ? [b.zone, b.rack].filter(Boolean).join(", ") : alamatTingkat(b.path) }));
  }, [loc]);
  const binOptions = useMemo(() => bins.map((b) => ({ value: b.bin_id, kode: b.code, batas: b.capacity_rolls || null, roll: b.roll_count || 0,
    label: `${b.code}, ${b.path}${b.capacity_rolls ? ` (${b.roll_count} dari ${b.capacity_rolls} roll)` : b.roll_count ? ` (${b.roll_count} roll)` : " (kosong)"}` })), [bins]);
  const milikPt = useMemo(() => (pohonPt ? rollPerBin(pohonPt) : null), [pohonPt]);
  const namaPt = pt ? entityShortById(entities, pt, "PT ini") : "";

  // Angka mengikuti PT yang dipilih; jumlah semua PT tetap disebut di bawahnya karena raknya dipakai bersama.
  const angka = useMemo(() => {
    const semua = { binned: { rolls: loc?.binned_rolls ?? 0, by_unit: loc?.binned_by_unit }, unassigned: loc?.unassigned || { rolls: 0 }, orphan: loc?.orphan || { rolls: 0 } };
    const punya = pohonPt ? angkaPt(pohonPt) : null;
    return Object.fromEntries(Object.entries(semua).map(([k, s]) => {
      const n = punya ? punya[k] : s;
      return [k, { rolls: n.rolls || 0, ket: punya && s.rolls !== n.rolls ? `Semua PT ${formatQty(s.rolls)} roll` : n.rolls ? fmtUnits(n.by_unit) : "" }];
    }));
  }, [loc, pohonPt]);

  return (
    <div data-testid="location-putaway-view" className="view-container">
      <PageHeader icon={MapPin} title="Lokasi Rak" testId="lp-header"
        help={`Susunan alamat: ${[TERMS.site, TERMS.warehouse, TERMS.zone, TERMS.rack].join(", ")}. `
          + `${loc?.warehouse?.site ? `Gudang ini ada di ${loc.warehouse.site}. ` : ""}Tekan satu rak di denah untuk melihat rollnya, menaruh, atau memindahkannya. `
          + "Isinya barang semua PT di gudang ini, karena raknya dipakai bersama. Gudangnya dipilih di bilah atas."}
        actions={locScope?.restricted && locScope?.no_assignment ? <LocationScopeBadge scope={locScope} /> : null} />
      {!whId ? <DaftarGudangRak gudangIds={gudangIds} segar={segar} onPilih={pilihGudang || setPilihan} /> : (
        <>
          <PageTabs value={tab} onChange={setTab} testId="lp-tab" ariaLabel="Lokasi rak" tabs={[
            { key: "susunan", label: "Denah gudang" },
            { key: "stok", label: "Stok per rak" },
            { key: "pa", label: "Simpan antar gedung" },
            { key: "cuts", label: "Antrean potong" },
          ]} />
          {error && <ErrorNotice message={error} onRetry={() => muat({ quiet: false })} testId="lp-galat" />}
          {tab === "pa" ? <PutawayOrdersPanel whId={whId} selectedEntity={selectedEntity} />
            : tab === "cuts" ? <PendingCutsPanel whId={whId} />
            : tab === "stok" ? <StockTreePanel whId={whId} ownerOptions={owners} owner={pt} bins={bins} milikPt={milikPt} namaPt={namaPt} segar={segar} />
            : error && !loc ? null : (
              <SusunanGudang whId={whId} namaGudang={loc?.warehouse?.name} loc={loc} zones={zones} memuat={!loc} milikPt={milikPt} namaPt={namaPt}
                binOptions={binOptions} belum={angka.unassigned} yatim={angka.orphan} diRak={angka.binned} segar={segar} muat={muat}
                bolehUbah={isSup && bolehTaruh} bolehTaruh={bolehTaruh} bolehLewatBatas={isSup} bolehRiwayat={can(perms, "inventory", "view")} />
            )}
        </>
      )}
    </div>
  );
}
