/**
 * Simpan antar gedung: perintah simpan yang berjalan, roll yang siap dibuatkan perintah, dan draf otomatis.
 * Barang tiba dicatat per muatan; roll yang tidak terbaca ditandai bermasalah dan diputuskan di rincian perintah.
 */
import { useEffect, useState } from "react";
import { ScanLine, Send } from "lucide-react";
import Button from "../../components/Button";
import DocNumber, { docEntityId } from "../../components/DocNumber";   // FIX-8 (UI-58): nomor dokumen satu skema tampilan
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { freshClass, liveLimit, useFreshIds, useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9
import axios, { API } from "../../services/apiClient";
import { askReason } from "../../services/confirmService";
import { rememberDocEntities } from "../../services/docEntityRegistry";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatDateShort, formatQty } from "../../utils/formatters";
import ListLimitNote from "./ListLimitNote";   // FIX-5 (LST-01)
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import PutawayDraftsPanel from "./PutawayDraftsPanel";
import LabelRollDialog from "./putaway/LabelRollDialog";
import PutawayOrderDetail from "./putaway/PutawayOrderDetail";
import { ARRIVAL_STATUSES, countBy, groupKey, pendingCount, statusOf, tripMessage } from "./putawayUtils";
import SaringanPt from "../../components/SaringanPt";

// G3 D4-PA-03: total per satuan; meter/kg/yard tidak pernah dijumlah jadi satu angka
const qtyLabel = (o) => {
  const byUnit = { ...(o.qty_by_unit || {}) };
  if (!Object.keys(byUnit).length) (o.items || []).forEach((i) => { const u = i.unit || "meter"; byUnit[u] = (byUnit[u] || 0) + (i.qty || 0); });
  const teks = Object.entries(byUnit).map(([u, v]) => `${formatQty(v)} ${u}`).join(" + ");
  return teks || `${formatQty(o.total_qty)} meter`;
};

export default function PutawayOrdersPanel({ whId, selectedEntity }) {
  const [suggest, setSuggest] = useState(null);
  const [orders, setOrders] = useState([]);
  const [destByGroup, setDestByGroup] = useState({});
  const [bukaId, setBukaId] = useState(null);
  const [pindai, setPindai] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Sebelum data datang = "Memuat", bukan "Belum ada"; 403 = tanpa akses (FIX-8).
  const [listState, setListState] = useState({ loading: true, error: null });

  // FIX-5 (B3b LST-01): SEMUA perintah berjalan (`status=live`, ≤ 500) + riwayat 100 terbaru dengan jumlah sungguhan.
  const [histMeta, setHistMeta] = useState(null);
  const [moreBusy, setMoreBusy] = useState(false);
  const merge = (a, b) => {
    const seen = new Set(a.map((o) => o.id));
    return [...a, ...b.filter((o) => !seen.has(o.id))]
      .sort((x, y) => String(y.created_at || "").localeCompare(String(x.created_at || "")));
  };
  // DS-T9 — `{quiet}` (sinyal seketika): galat aksi yang tampil tidak dihapus, riwayat "Muat berikutnya" tetap (limit =
  // yang sudah dimuat), gagal diam tidak menampilkan galat, PA baru disorot. Tanpa argumen = muat biasa.
  const loadTurn = useLoadTurn();
  const { freshIds, markFrom } = useFreshIds();
  const load = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) setError("");
    const wh = whId ? { warehouse_id: whId } : {};
    try {
      const [s, live, o] = await Promise.all([
        whId ? axios.get(`${API}/putaway-orders/suggest`, { params: { from_warehouse_id: whId } }) : Promise.resolve({ data: null }),
        axios.get(`${API}/putaway-orders`, { params: { ...wh, status: "live", limit: 500 } }),
        axios.get(`${API}/putaway-orders`, { params: { ...wh, limit: 100, ...(turn.quiet ? liveLimit(histMeta?.shown, 100) : {}) } }),
      ]);
      if (!turn.current()) return;
      const next = rememberDocEntities(merge(live.data.orders || [], o.data.orders || []));   // FIX-1 — PA lintas PT: aksi atas nama PT PA
      if (turn.quiet) markFrom(orders, next);
      setSuggest(s.data);
      setOrders(next);
      setHistMeta(o.data.total !== undefined ? { total: o.data.total, truncated: !!o.data.truncated,
        shown: (o.data.orders || []).length, skip: 0 } : null);
      setListState({ loading: false, error: null });
    } catch (e) {
      if (!turn.current() || turn.quiet) return;
      setListState({ loading: false, error: e });
    } finally { turn.end(); }
  };
  useLive(LIVE_TOPICS_WMS.putaway, (o) => load(o), { anyEntity: true });   // daftar lintas PT
  const loadMore = async () => {
    if (!histMeta) return;
    setMoreBusy(true);
    try {
      const o = await axios.get(`${API}/putaway-orders`, { params: { ...(whId ? { warehouse_id: whId } : {}), limit: 100,
        skip: histMeta.shown } });
      setOrders((prev) => merge(prev, rememberDocEntities(o.data.orders || [])));
      setHistMeta({ total: o.data.total, truncated: !!o.data.truncated, shown: histMeta.shown + (o.data.orders || []).length, skip: 0 });
    } catch (e) { setError(apiErrorText(e)); } finally { setMoreBusy(false); }
  };
  useEffect(() => { load(); setBukaId(null); }, [whId, selectedEntity]); // eslint-disable-line

  const jalan = async (fn, gagal, tutup) => {
    setBusy(true); setError("");
    try {
      const teks = await fn();
      if (teks) notifySuccess("Tersimpan", teks);
      if (tutup) setBukaId(null);
      await load({ quiet: true });
      return true;
    } catch (e) { setError(apiErrorText(e, gagal)); return false; } finally { setBusy(false); }
  };
  const url = (id, langkah) => `${API}/putaway-orders/${id}/${langkah}`;

  const createPA = (group) => {
    const to = destByGroup[groupKey(group)] || group.candidates?.[0]?.warehouse_id;
    if (!to) { setError("Pilih gudang tujuan dulu."); return; }
    jalan(async () => {
      const r = await axios.post(`${API}/putaway-orders`, { from_warehouse_id: whId, to_warehouse_id: to, roll_ids: group.rolls.map((x) => x.id) });
      return `${r.data.pa_number} dibuat ke ${r.data.to_warehouse_name}, ${r.data.item_count} roll.`;
    }, "Gagal membuat perintah simpan");
  };

  const aksi = {
    dispatch: (id) => jalan(async () => { await axios.post(url(id, "dispatch")); return "Barang dikirim ke gudang tujuan."; }, "Gagal mengirim", true),
    // FIX-3a (K-B3b-09): simulasi dikirim sebagai penanda; server yang menentukan roll & menandai hasilnya.
    confirm: (pa, epcs, manualReason, simulated = false) => jalan(async () => {
      const body = manualReason ? { manual_all: true, reason: manualReason } : (simulated ? { simulated: true } : { scanned_epcs: epcs || [] });
      const d = (await axios.post(url(pa.id, "confirm-arrival"), body)).data;
      return d.btg_number
        ? `${d.arrived_count} roll tiba${d.exception_count ? `, ${d.exception_count} roll bermasalah` : ""}. Bukti ${d.btg_number}.`
        : "Semua roll ditandai bermasalah. Cek ulang rollnya.";
    }, "Gagal mencatat barang tiba", true),
    // PREP-C: satu muatan tiba; yang terbaca tiba, sisanya TETAP menunggu.
    trip: async (pa, epcs) => {
      if (!epcs.length) { setError("Pindai atau tempel paling sedikit satu kode roll."); return false; }
      let selesai = false;
      const ok = await jalan(async () => {
        const r = await axios.post(url(pa.id, "arrival-trips"), { epcs, client_trip_id: `ui-${Date.now()}` });
        selesai = !ARRIVAL_STATUSES.includes(r.data.status);
        return tripMessage(r.data);
      }, "Gagal mencatat muatan");
      if (ok && selesai) setBukaId(null);
      return ok;
    },
    closeRest: async (pa, action) => {
      const kembali = action === "return_transit";
      const why = await askReason({
        title: kembali ? "Kembalikan roll yang belum tiba?" : "Tandai roll yang belum tiba bermasalah?",
        message: `${pendingCount(pa)} roll belum tiba. Perintah ini ditutup sesudah keputusan ini.`,
        confirmLabel: "Tutup perintah", reasonMinLength: 10, testId: "pa-close-dialog",   // server: MIN_CLOSE_REASON = 10
      });
      if (why?.trim()) await jalan(async () => { await axios.post(url(pa.id, "close"), { action, reason: why.trim() }); return "Perintah ditutup."; }, "Gagal menutup perintah", true);
    },
    resolve: async (pa, rollIds, action) => {
      // FIX-3a (K-14): alasan wajib ≥ 5 huruf, ditegakkan server.
      const terima = action === "accept";
      const why = await askReason({
        title: terima ? "Terima roll ini?" : "Kembalikan roll ini ke gudang asal?", message: "Tulis hasil cek ulangnya. Alasan ini tercatat di perintah.",
        confirmLabel: terima ? "Terima" : "Kembalikan", reasonMinLength: 5, testId: "pa-exc-dialog",
      });
      if (why?.trim()) await jalan(async () => {
        await axios.post(url(pa.id, "resolve-exception"), { roll_ids: rollIds, action, reason: why.trim() });
        return terima ? "Roll masuk ke gudang tujuan." : "Roll kembali ke gudang asal.";
      }, "Gagal menyimpan keputusan");
    },
  };

  const active = orders.filter((o) => !["draft", "cancelled"].includes(o.status));   // draf tampil di bagian draf
  const buka = active.find((o) => o.id === bukaId);
  const groups = suggest?.groups || [];
  const tujuan = (g) => destByGroup[groupKey(g)] || g.candidates?.[0]?.warehouse_id || "";
  const nomor = (g) => groups.indexOf(g);
  const bukaPerintah = (o) => { setError(""); setBukaId(o.id); };

  return (
    <div className="space-y-5" data-testid="pa-panel">
      {error && !buka && <ErrorNotice message={error} onDismiss={() => setError("")} testId="pa-error" />}

      <section className="space-y-2">
        <ListToolbar testId="pa-bilah" count={`${formatQty(active.length)} perintah`}
          actions={(
            <>
              {whId && <Button icon={ScanLine} testId="pa-label-open" onClick={() => setPindai(true)}>Pindai label roll</Button>}
              <ExportMenu dataset="putaway_orders" label="perintah-simpan-rak" scope="work" testId="pa-export"
                filters={[["status", "ne", "draft"], ["status", "ne", "cancelled"],
                  whId && { op: "or", items: [["from_warehouse_id", "eq", whId], ["to_warehouse_id", "eq", whId]] }]}
                sort={[{ key: "created_at", dir: "desc" }]} />
            </>
          )}>
          <h3 className="text-fs-14 font-bold">Perintah simpan antar gedung</h3>
          <SaringanPt />
        </ListToolbar>
        <ResponsiveTable testId="pa-list" rows={active} rowTestId={(o) => `pa-row-${o.id}`} rowClassName={(o) => freshClass(freshIds, o.id)}
          what="perintah simpan" loading={listState.loading} error={listState.error} onRetry={load} empty="Belum ada perintah simpan antar gedung."
          onRowClick={bukaPerintah} activeKey={bukaId}
          actions={(o) => (o.status === "open"
            ? <Button kecil icon={Send} testId={`pa-dispatch-${o.id}`} disabled={busy} onClick={() => aksi.dispatch(o.id)}>Kirim</Button>
            : ARRIVAL_STATUSES.includes(o.status)
              ? <Button kecil testId={`pa-confirm-${o.id}`} onClick={() => bukaPerintah(o)}>Barang tiba</Button> : null)}
          columns={[
            { key: "pa_number", header: "Nomor", render: (o) => <DocNumber number={o.pa_number} entityId={docEntityId(o)} testId={`pa-number-${o.id}`} /> },
            { key: "pt", header: "PT", render: (o) => o.work_entity_id && <span data-testid={`pa-pt-${o.id}`}><EntityBadge entityId={o.work_entity_id} /></span> },
            { key: "rute", header: "Dari dan ke", mobile: "subtitle", lebar: 320, render: (o) => `${o.from_warehouse_name || ""} → ${o.to_warehouse_name || ""}` },
            { key: "rolls", header: "Roll", align: "right", render: (o) => formatQty(o.item_count) },
            { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (o) => <span data-testid={`pa-qty-${o.id}`}>{qtyLabel(o)}</span> },
            { key: "sisa", header: "Belum tiba", align: "right", render: (o) => (ARRIVAL_STATUSES.includes(o.status)
              ? <span data-testid={`pa-trips-${o.id}`}>{pendingCount(o)} roll</span> : null) },
            { key: "status", header: "Status", mobile: "badge", render: (o) => {
              const [tone, label] = statusOf(o);
              const masalah = countBy(o.items, "exception");
              return <StatusBadge status={o.status} tone={masalah ? "warning" : tone} label={masalah ? `${masalah} roll bermasalah` : label} testId={`pa-status-${o.id}`} />;
            } },
            { key: "created_at", header: "Dibuat", priority: 9, render: (o) => formatDateShort(o.created_at) },
          ]}
          footer={<ListLimitNote meta={histMeta} noun="riwayat perintah" onMore={loadMore} loading={moreBusy}
            hint="semua perintah yang masih berjalan sudah tampil." testId="pa-list-limit" />} />
      </section>

      {whId && (
        <section className="space-y-2">
          <ListToolbar judul={<span>Siap dibuatkan perintah dari {suggest?.warehouse_from?.name || "gudang ini"} ({formatQty(suggest?.ready_count ?? 0)} roll)</span>} />
          <ResponsiveTable testId="pa-suggest" rows={groups} rowKey={groupKey} rowTestId={(g) => `pa-group-${nomor(g)}`} what="roll siap simpan" loading={listState.loading}
            empty="Tidak ada roll yang siap. Roll harus punya tag yang sudah dicek atau label yang sudah dipindai."
            actions={(g) => <Button kecil testId={`pa-create-${nomor(g)}`} disabled={busy || !(g.candidates || []).length} onClick={() => createPA(g)}>Buat perintah</Button>}
            columns={[
              { key: "category", header: "Kategori", render: (g) => <b>{g.category || "Tanpa kategori"}</b> },
              { key: "grade", header: "Grade", mobile: "badge", render: (g) => g.grade || "A" },
              { key: "rolls", header: "Roll", mobile: "subtitle", lebar: 260, render: (g) => `${g.rolls.length} roll: ${g.rolls.map((r) => r.roll_no).join(", ")}` },
              { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (g) => `${formatQty(g.qty)} ${g.unit || g.rolls[0]?.unit || "meter"}` },
              { key: "tujuan", header: "Gudang tujuan", mobileWrap: true, wrap: true, render: (g) => ((g.candidates || []).length ? (
                <KNSelect data-testid={`pa-dest-${nomor(g)}`} value={tujuan(g)} aria-label="Gudang tujuan" className="field min-w-[200px]"
                  onValueChange={(v) => setDestByGroup((d) => ({ ...d, [groupKey(g)]: v }))}
                  options={g.candidates.map((c) => ({ value: c.warehouse_id, label: `${c.warehouse_name}${c.same_site ? " (lokasi sama)" : ""}` }))} />
              ) : <span className="text-kn-danger-text">Tidak ada gudang yang aturannya cocok. Atur di Data gudang.</span>) },
            ]} />
        </section>
      )}

      <PutawayDraftsPanel drafts={orders.filter((o) => o.status === "draft")} whId={whId} onChanged={load} />

      {buka && <PutawayOrderDetail key={buka.id} order={buka} qty={qtyLabel(buka)} busy={busy} error={error} aksi={aksi} onClose={() => { setBukaId(null); setError(""); }} />}
      {pindai && <LabelRollDialog whId={whId} onClose={() => setPindai(false)} onDone={() => load({ quiet: true })} />}
    </div>
  );
}
