import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import axios, { API } from "../../services/apiClient";
import { rememberDocEntities } from "../../services/docEntityRegistry";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import { entityShortFromCtx } from "../../utils/entityLabel";
import { apiErrorText } from "../../utils/apiError";
import RollCountPanel from "./RollCountPanel";
import OpnamePerPt, { AdjustmentLine, CatatanOpname } from "./OpnamePerPt";   // G3-A — hasil satu sesi per PT
import { useEntityScope } from "../../context/EntityScopeContext";
import BinSelect from "../../components/BinSelect";
import { can } from "../../config/roles";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana status baku
import { formatDate, formatDateTime, formatQty } from "../../utils/formatters";   // FIX-8 (G-OUT-01) — tanggal/waktu WIB
import ListLimitNote, { metaFromHeaders } from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import { freshClass, liveLimit, useFreshIds, useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9
import { LIVE_TOPICS_WMS } from "../wms/liveWmsTopics";
import ProductSelect from "../../components/ProductSelect";
import Button from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringanPt from "../../components/SaringanPt";
import SearchInput from "../../components/SearchInput";
import { askReason } from "../../services/confirmService";
import { parseDecimal } from "../../utils/decimalInput";
import { notifySuccess } from "../../utils/feedback";
import { statusLabel } from "../../utils/statusVocab";

const storedPerms = () => { try { return JSON.parse(localStorage.getItem("kn_user") || "null")?.permissions; } catch { return null; } };

// FIX-8 (KN_37 §8) — label status opname dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah "cycle_count",
// istilah sama persis); lencana = StatusBadge (dulu kelas Tailwind per status, tanpa ikon).
const sudahHitung = (it) => it.actual_qty !== null && it.actual_qty !== undefined;
/** Nama opname. Yang tidak diberi nama dicatat server sebagai "Count 20261101-0800"; di layar ditulis dengan tanggalnya. */
export const namaSesi = (x) => (!x?.name || /^Count \d{8}-\d{4}$/.test(x.name) ? `Opname ${formatDate(x?.created_at)}` : x.name);

export default function CycleCount({ token, warehouses, userRole, focusSessionId = "", onFocusConsumed }) {
  const { lingkupGudang, saringPt } = useEntityScope() || {};
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedSession, setSelectedSession] = useState(null);
  const [view, setView] = useState("list"); // list | create | detail
  const [form, setForm] = useState({ warehouse_id: "", name: "", notes: "" });
  const [addItem, setAddItem] = useState({ product_id: "", bin_id: "", notes: "" });
  const [actualQty, setActualQty] = useState({});
  const [approveReason, setApproveReason] = useState("");
  const [zeroCostReason, setZeroCostReason] = useState("");
  const [err, setErr] = useState("");
  const [loadErr, setLoadErr] = useState(null);   // galat muat daftar tampil di dalam tabel
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");

  const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };

  const [listMeta, setListMeta] = useState(null);   // FIX-7 — jumlah sungguhan (header server)
  const [moreBusy, setMoreBusy] = useState(false);
  // DS-T9 — `{quiet}` (sinyal): hanya DAFTAR sesi dimuat ulang diam; rincian terbuka (isian Qty aktual) tidak pernah.
  const loadTurn = useLoadTurn(); const { freshIds, markFrom } = useFreshIds();
  const loadSessions = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) setLoading(true);
    try {
      const lim = turn.quiet ? liveLimit(sessions.length, 100) : {};   // server: bawaan 100
      const res = await axios.get(`${API}/cycle-count/sessions`, { headers, ...(lim.limit ? { params: lim } : {}) });
      if (!turn.current()) return;
      // FIX-1 (K-B1-02) — sesi opname lintas PT di gedung lokasi kerja: detail/aksi atas nama PT sesi.
      const rows = Array.isArray(res.data) ? res.data : [];
      if (turn.quiet) markFrom(sessions, rows);
      setSessions(rememberDocEntities(rows));
      setListMeta(metaFromHeaders(res, rows.length));
      setLoadErr(null);
    } catch (e) {
      if (turn.current() && !turn.quiet) setLoadErr(e);
    } finally {
      if (turn.end()) setLoading(false);
    }
  };
  useLive(LIVE_TOPICS_WMS.cycleCount, (o) => loadSessions(o), { anyEntity: true });   // daftar lintas PT
  // FIX-7 (B3b LST-01) — dulu 100 sesi terbaru tanpa tanda; kini "Muat berikutnya" dari server.
  const loadMoreSessions = async () => {
    setMoreBusy(true);
    try {
      const res = await axios.get(`${API}/cycle-count/sessions`, { headers, params: { skip: sessions.length } });
      const seen = new Set(sessions.map((s) => s.id));
      const next = [...sessions, ...rememberDocEntities(Array.isArray(res.data) ? res.data : []).filter((s) => !seen.has(s.id))];
      setSessions(next);
      const m = metaFromHeaders(res, next.length);
      setListMeta(m ? { ...m, shown: next.length, skip: 0 } : null);
    } catch (e) { setErr(apiErrorText(e, "Opname berikutnya gagal dimuat.")); } finally { setMoreBusy(false); }
  };

  const loadSession = async (id) => {
    const res = await axios.get(`${API}/cycle-count/sessions/${id}`, { headers });
    const data = res.data;
    setSelectedSession(data);
    // Initialize actualQty from existing counted items
    const aq = {};
    (data.items || []).forEach(item => {
      if (item.actual_qty !== null && item.actual_qty !== undefined) {
        aq[item.id] = item.actual_qty;
      }
    });
    setActualQty(aq);
  };

  useEffect(() => { loadSessions(); }, [saringPt]);

  // Deep-link dari Meja Admin Gudang ("Setujui") → sesi opname langsung terbuka.
  useEffect(() => {
    if (!focusSessionId) return;
    loadSession(focusSessionId).then(() => setView("detail")).catch(() => {}).finally(() => onFocusConsumed?.());
  }, [focusSessionId]); // eslint-disable-line

  const createSession = async () => {
    if (!form.warehouse_id) { setErr("Pilih gudangnya dulu."); return; }
    setErr("");
    let data;
    try {
      const res = await axios.post(`${API}/cycle-count/sessions`, form, { headers });
      data = res.data;
    } catch (e) {
      setErr(apiErrorText(e, "Opname belum terbuat.")); return;
    }
    notifySuccess("Opname dibuat");
    await loadSessions();
    await loadSession(data.id);
    setView("detail");
    setForm({ warehouse_id: "", name: "", notes: "" });
  };

  const addItemToSession = async () => {
    if (!selectedSession) return;
    if (!addItem.product_id) { setErr("Pilih barangnya dulu."); return; }
    try {
      await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/items`, addItem, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Barang belum ditambahkan.")); return;
    }
    await loadSession(selectedSession.id);
    setAddItem({ product_id: "", bin_id: "", notes: "" });
    notifySuccess("Barang ditambahkan");
  };

  const updateActualQty = async (itemId) => {
    if (actualQty[itemId] === undefined || Number.isNaN(parseDecimal(actualQty[itemId]))) return;
    try {
      await axios.patch(`${API}/cycle-count/sessions/${selectedSession.id}/items/${itemId}`,
        { actual_qty: parseDecimal(actualQty[itemId]), notes: "" }, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Hitungan belum tersimpan.")); return;
    }
    await loadSession(selectedSession.id);
    notifySuccess("Hitungan tersimpan");
  };

  const submitSession = async () => {
    try {
      await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/submit`, null, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Opname belum terkirim.")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    notifySuccess("Opname terkirim", "Menunggu disetujui.");
  };

  const approveSession = async () => {
    let hasil;
    try {
      hasil = await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/approve`,
        // FIX-3a (FRM-09 #10) — tanpa alasan bawaan teks tetap; bila diisi server menuntut ≥ 5 huruf (K-14).
        { reason: approveReason.trim(), zero_cost_reason: zeroCostReason.trim() }, { headers });
    } catch (e) {
      await loadSession(selectedSession.id).catch(() => {});   // G3-A — sebagian bisa sudah disesuaikan
      setErr(apiErrorText(e, "Opname belum disetujui.")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    const { recount, message } = hasil?.data || {};   // G3-A — opname per roll: yang belum selesai disebut di sini juga
    notifySuccess(recount?.length ? "Sebagian perlu dihitung ulang" : "Opname disetujui", recount?.length ? message : ["Stok dan jurnal selisihnya sudah dicatat.", message].filter(Boolean).join(" "));
  };

  const rejectSession = async () => {
    const alasan = await askReason({ title: "Tolak hasil opname ini?", message: "Stok tidak berubah. Opnamenya bisa dihitung ulang sesudah ditolak.",
      reasonLabel: "Alasan penolakan", confirmLabel: "Tolak", danger: true, testId: "cc-reject-confirm" });
    if (alasan === null) return;
    try {
      await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/reject`,
        { reason: alasan }, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Opname belum ditolak.")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    notifySuccess("Opname ditolak");
  };

  const uncountedItems = (selectedSession?.items || []).filter(i => i.status !== "counted");
  const canSubmit = selectedSession?.status === "open" && uncountedItems.length === 0 &&
    ((selectedSession?.items || []).length > 0 || (selectedSession?.roll_count?.scans || []).length > 0);   // G3-A — per roll juga, sama dengan HP
  const canApprove = can(storedPerms(), "inventory", "approve_count") && selectedSession?.status === "submitted";   // Sisir lanjutan gerbang peran (2026-10-21)
  const canReopen = can(storedPerms(), "inventory", "approve_count") && ["submitted", "rejected"].includes(selectedSession?.status);

  // P18 INV-03 — stok bergerak sejak dihitung → buka ulang; item yang berubah wajib dihitung lagi.
  const reopenSession = async () => {
    let res;
    try {
      res = await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/reopen`, null, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Opname belum bisa dibuka lagi.")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    const n = (res.data?.recount_items || []).length;
    notifySuccess("Opname dibuka lagi", n ? `${n} barang perlu dihitung ulang.` : "Tidak ada stok yang bergerak.");
  };

  const pilihanStatus = [{ key: "", label: "Semua status", count: sessions.length },
    ...[...new Set(sessions.map((x) => x.status))].map((k) => ({ key: k, label: statusLabel(k, "cycle_count"), count: sessions.filter((x) => x.status === k).length }))];
  const kata = cari.trim().toLowerCase();
  const tampil = sessions.filter((x) => (!status || x.status === status) && (!kata || `${namaSesi(x)} ${x.warehouse_name} ${x.created_by || ""}`.toLowerCase().includes(kata)));
  const saring = Boolean(kata || status);
  const sesi = selectedSession;
  const items = sesi?.items || [];
  const buka = sesi?.status === "open";
  const perRoll = Boolean(sesi?.roll_count);

  return (
    <section data-testid="cycle-count-panel">
      <ListToolbar testId="cc-bilah" actions={(
        <>
          <ExportMenu dataset="cycle_count_sessions" label="sesi-opname" scope="work" testId="cc-export"
            filters={[["mode", "ne", "registration"]]} sort={[{ key: "created_at", dir: "desc" }]} />
          <Button jenis="utama" icon={Plus} testId="new-cycle-count-button" onClick={() => { setView("create"); setErr(""); }}>Buat opname</Button>
        </>
      )}>
        <SearchInput testId="cc-cari" value={cari} onChange={setCari} placeholder="Cari opname atau gudang" />
        <SaringanPt />
        <FilterSelect testId="cc-status" ariaLabel="Status opname" value={status} onChange={setStatus} options={pilihanStatus} />
      </ListToolbar>
      {err && view === "list" && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="cycle-count-error" />}
      <ResponsiveTable testId="cc-sessions" rows={tampil} rowKey="id" rowTestId={(x) => `cycle-count-session-${x.id}`} what="opname"
        loading={loading && !sessions.length} error={loadErr} onRetry={loadSessions} filtered={saring} onReset={() => { setCari(""); setStatus(""); }}
        empty="Belum ada opname. Buat opname untuk mulai menghitung." activeKey={sesi?.id} rowClassName={(x) => freshClass(freshIds, x.id)}
        onRowClick={(x) => { setErr(""); loadSession(x.id).then(() => setView("detail")).catch((e) => setErr(apiErrorText(e, "Opname ini belum bisa dibuka."))); }}
        columns={[
          { key: "name", header: "Opname", mobile: "title", lebar: 260, render: (x) => (
            <span className="flex min-w-0 items-center gap-2"><b className="truncate">{namaSesi(x)}</b>{!lingkupGudang && x.work_entity_id && <EntityBadge entityId={x.work_entity_id} />}</span>) },
          { key: "warehouse_name", header: "Gudang", mobile: "subtitle" },
          { key: "hitung", header: "Dihitung", align: "right", render: (x) => ((x.roll_mode ?? !!x.roll_count)
            ? `${formatQty(x.scan_count ?? (x.roll_count?.scans || []).length)} roll` : `${formatQty(x.item_count ?? (x.items || []).length)} barang`) },
          { key: "created_by", header: "Dibuat oleh" },
          { key: "created_at", header: "Tanggal", render: (x) => formatDate(x.created_at) },
          { key: "status", header: "Status", mobile: "badge", render: (x) => <StatusBadge status={x.status} domain="cycle_count" /> },
        ]} />
      <ListLimitNote meta={listMeta} noun="opname" onMore={loadMoreSessions} loading={moreBusy} testId="cycle-count-limit" />

      {view === "detail" && sesi && (
        <DetailPopup open onClose={() => { setView("list"); setSelectedSession(null); setErr(""); }} testId="cc-detail" maxWidth="max-w-5xl"
          title={namaSesi(sesi)} subtitle={[sesi.warehouse_name, sesi.created_by, formatDateTime(sesi.created_at)].filter(Boolean).join(", ")}
          badges={<StatusBadge status={sesi.status} domain="cycle_count" testId="cc-detail-status" />}
          footer={(canSubmit || canApprove || canReopen) ? (
            <>
              {canApprove && <Button jenis="bahaya" testId="cc-reject-button" onClick={rejectSession}>Tolak</Button>}
              {canReopen && <Button testId="cc-reopen-button" onClick={reopenSession}>Hitung ulang</Button>}
              {canApprove && <Button jenis="utama" testId="cc-approve-button" onClick={approveSession}>Setujui</Button>}
              {buka && canSubmit && <Button jenis="utama" testId="cc-submit-button" onClick={submitSession}>Kirim untuk disetujui</Button>}
            </>
          ) : null}>
          <div className="grid gap-5 text-fs-14">
            <ErrorNotice message={err} onDismiss={() => setErr("")} testId="cycle-count-error" />
            <DocumentActionsBar docType="cycle_count" sourceId={sesi.id} entityId={sesi.entity_id} number={sesi.number || namaSesi(sesi)}
              label="Laporan opname" esignable={false} autoCheckSignature={false} currentUser={{ role: userRole }} />
            {sesi.notes && <p>{sesi.notes}</p>}
            <CatatanOpname session={sesi} testId="cc-catatan" onBuka={(x) => loadSession(x.id).catch((e) => setErr(apiErrorText(e, "Opname lanjutannya belum bisa dibuka.")))} />

            {(buka || perRoll) && !items.length && (
              <RollCountPanel key={sesi.id} session={sesi} canApprove={can(storedPerms(), "inventory", "approve_count")}
                onChanged={() => { loadSession(sesi.id); loadSessions(); }} />
            )}

            {!perRoll && (
              <section className="grid gap-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h4 className="font-bold">Hitung per barang</h4>
                  <span className="text-kn-text-2" data-testid="cc-ringkas">{[
                    `${formatQty(items.length)} barang`, uncountedItems.length > 0 && `${uncountedItems.length} belum dihitung`,
                    !buka && `${(sesi.discrepancies || []).length} selisih`].filter(Boolean).join(", ")}</span>
                </div>
                {buka && (
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="min-w-[200px] flex-1 max-sm:flex-none max-sm:basis-full">
                      <ProductSelect compact triggerTestId="cc-add-product-select" value={addItem.product_id} label="Pilih barang"
                        onSelect={(p) => setAddItem({ ...addItem, product_id: p.id })} />
                    </div>
                    {/* FIX-3a (B3b INP-02) — rak dari struktur gudang (terikat id), bukan teks bebas */}
                    <BinSelect data-testid="cc-add-bin-select" warehouseId={sesi.warehouse_id} value={addItem.bin_id}
                      onChange={(v) => setAddItem({ ...addItem, bin_id: v })} emptyLabel="Seluruh gudang" className="field min-w-[180px] flex-1 max-sm:!flex-none max-sm:!w-full" />
                    <Button icon={Plus} testId="cc-add-item-button" disabled={!addItem.product_id} onClick={addItemToSession}>Tambah barang</Button>
                  </div>
                )}
                <ResponsiveTable testId="cc-items" rows={items} rowKey="id" rowTestId={(it) => `cc-item-${it.id}`} cardFields={8}
                  empty={buka ? "Belum ada barang. Tambahkan barang, atau hitung per roll di atas." : "Tidak ada barang di opname ini."}
                  columns={[
                    { key: "product_name", header: "Barang", mobile: "title", lebar: 230, render: (it) => <span title={it.sku} className="max-lg:whitespace-normal">{it.product_name || it.sku}</span> },
                    { key: "tempat", header: "Rak, pemilik", mobile: "subtitle", render: (it) => [it.bin_id ? it.bin_code || "rak tanpa kode" : "Seluruh gudang", it.owner_entity_id && entityShortFromCtx(it.owner_entity_id)].filter(Boolean).join(", ") },
                    { key: "expected_qty", header: "Di sistem", align: "right", render: (it) => formatQty(it.expected_qty) },
                    { key: "actual_qty", header: "Dihitung", align: "right", mobileWrap: buka, render: (it) => (buka && !it.adjustment ? (   // G3-A — yang stoknya sudah disesuaikan tidak dihitung lagi
                      <span className="inline-flex items-center justify-end gap-1">
                        <DecimalInput className="field !w-24 text-right" min={0} value={actualQty[it.id] ?? ""} aria-label={`Jumlah dihitung ${it.product_name || it.sku}`}
                          onChange={(v) => setActualQty({ ...actualQty, [it.id]: v })} data-testid={`cc-actual-qty-${it.id}`} />
                        <Button kecil testId={`cc-save-qty-${it.id}`} disabled={actualQty[it.id] === undefined || actualQty[it.id] === ""} onClick={() => updateActualQty(it.id)}>Simpan</Button>
                      </span>) : sudahHitung(it) ? formatQty(it.actual_qty) : "") },
                    { key: "selisih", header: "Selisih", align: "right", mobile: "amount", render: (it) => {
                      if (it.status !== "counted" || !sudahHitung(it)) return <span className="text-kn-text-2">Belum dihitung</span>;
                      const beda = it.actual_qty - it.expected_qty;
                      return Math.abs(beda) < 0.001 ? <span className="text-kn-success-text">Cocok</span>
                        : <b className={beda > 0 ? "text-kn-action" : "text-kn-danger-text"}>{beda > 0 ? "+" : ""}{formatQty(beda)}</b>;
                    } },
                    items.some((it) => it.adjustment) ? { key: "adjustment", header: "Penyesuaian stok", wrap: true, mobileWrap: true, lebar: 260, render: (it) => (it.adjustment ? <AdjustmentLine adj={it.adjustment} itemId={it.id} /> : "") } : null,
                  ].filter(Boolean)} />
              </section>
            )}
            {!perRoll && <OpnamePerPt rows={sesi.per_pt} testId="cc-per-pt" />}
            {(sesi.exceptions || []).length > 0 && (
              <p data-testid="cc-exceptions" className="text-kn-warning-text">{sesi.exceptions.length} baris belum sepenuhnya diterapkan ke stok. Lihat kolom Penyesuaian stok, lalu tangani satu per satu.</p>
            )}
            {canApprove && (
              <section className="grid grid-cols-1 gap-3 border-t border-kn-divider pt-4 sm:grid-cols-2">
                <label className="grid gap-1"><span className="text-fs-13 font-semibold">Alasan persetujuan, boleh kosong</span>
                  <input value={approveReason} onChange={(e) => setApproveReason(e.target.value)} className="field" data-testid="cc-approve-reason-input" /></label>
                <label className="grid gap-1"><span className="text-fs-13 font-semibold">Alasan biaya nol, bila barang lebih belum punya harga pokok</span>
                  <input value={zeroCostReason} onChange={(e) => setZeroCostReason(e.target.value)} className="field" data-testid="cc-zero-cost-reason-input" /></label>
              </section>
            )}
          </div>
        </DetailPopup>
      )}

      <FormModal open={view === "create"} onClose={() => { setView("list"); setErr(""); }} title="Buat opname"
        testId="cc-create-modal" onSubmit={createSession} submitLabel="Buat opname"
        submitTestId="cc-create-session-button" error={view === "create" ? err : ""} submitDisabled={!form.warehouse_id}>
        <div className="grid gap-3">
          <label className="grid gap-1"><span className="text-fs-13 font-semibold">Gudang yang dihitung *</span>
            <KNSelect data-testid="cc-warehouse-select" className="field" value={form.warehouse_id} placeholder="Pilih gudang"
              onValueChange={(v) => setForm({ ...form, warehouse_id: v })}
              options={warehouses.map((w) => ({ value: w.id, label: [w.name, w.city].filter(Boolean).join(", ") }))} /></label>
          <label className="grid gap-1"><span className="text-fs-13 font-semibold">Nama, boleh kosong</span>
            <input placeholder="Contoh: Opname akhir bulan" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="field" data-testid="cc-session-name-input" /></label>
          <label className="grid gap-1"><span className="text-fs-13 font-semibold">Catatan, boleh kosong</span>
            <textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="field" rows={2} data-testid="cc-session-notes-input" /></label>
        </div>
      </FormModal>
    </section>
  );
}
