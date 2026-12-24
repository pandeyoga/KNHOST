import { useEffect, useState } from "react";
import {
  Plus, ClipboardList, CheckCircle2, XCircle, ArrowRight,
  Package, AlertTriangle, Clock, RefreshCw
} from "lucide-react";
import { StatusPill } from "../../components/CoreWidgets";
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
import BinSelect from "../../components/BinSelect";
import { can } from "../../config/roles";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana status baku
import EmptyState from "../../components/EmptyState";   // FIX-8 — memuat ≠ kosong
import { formatDate, formatDateTime } from "../../utils/formatters";   // FIX-8 (G-OUT-01) — tanggal/waktu WIB
import ListLimitNote, { metaFromHeaders } from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import { freshClass, liveLimit, useFreshIds, useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9
import { LIVE_TOPICS_WMS } from "../wms/liveWmsTopics";

const storedPerms = () => { try { return JSON.parse(localStorage.getItem("kn_user") || "null")?.permissions; } catch { return null; } };

// FIX-8 (KN_37 §8) — label status opname dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah "cycle_count",
// istilah sama persis); lencana = StatusBadge (dulu kelas Tailwind per status, tanpa ikon).
const fmt = new Intl.NumberFormat("id-ID");

export default function CycleCount({ token, warehouses, products, userRole, focusSessionId = "", onFocusConsumed }) {
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedSession, setSelectedSession] = useState(null);
  const [view, setView] = useState("list"); // list | create | detail
  const [form, setForm] = useState({ warehouse_id: "", name: "", notes: "" });
  const [addItem, setAddItem] = useState({ product_id: "", bin_id: "", notes: "" });
  const [actualQty, setActualQty] = useState({});
  const [approveReason, setApproveReason] = useState("");
  const [zeroCostReason, setZeroCostReason] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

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
    } catch (e) {
      if (turn.current() && !turn.quiet) setErr("Gagal memuat sesi");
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
    } catch (e) { setErr(apiErrorText(e, "Gagal memuat sesi berikutnya")); } finally { setMoreBusy(false); }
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

  useEffect(() => { loadSessions(); }, []);

  // Deep-link dari Meja Admin Gudang ("Setujui") → sesi opname langsung terbuka.
  useEffect(() => {
    if (!focusSessionId) return;
    loadSession(focusSessionId).catch(() => {}).finally(() => onFocusConsumed?.());
  }, [focusSessionId]); // eslint-disable-line

  const createSession = async () => {
    if (!form.warehouse_id) { setErr("Pilih gudang"); return; }
    setErr("");
    let data;
    try {
      const res = await axios.post(`${API}/cycle-count/sessions`, form, { headers });
      data = res.data;
    } catch (e) {
      setErr(apiErrorText(e, "Gagal membuat sesi")); return;
    }
    setMsg("Sesi cycle count berhasil dibuat");
    await loadSessions();
    await loadSession(data.id);
    setView("detail");
    setForm({ warehouse_id: "", name: "", notes: "" });
  };

  const addItemToSession = async () => {
    if (!selectedSession) return;
    if (!addItem.product_id) { setErr("Pilih produk dulu"); return; }
    try {
      await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/items`, addItem, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Gagal tambah item")); return;
    }
    await loadSession(selectedSession.id);
    setAddItem({ product_id: "", bin_id: "", notes: "" });
    setMsg("Item ditambahkan");
  };

  const updateActualQty = async (itemId) => {
    if (actualQty[itemId] === undefined) return;
    try {
      await axios.patch(`${API}/cycle-count/sessions/${selectedSession.id}/items/${itemId}`,
        { actual_qty: Number(actualQty[itemId]), notes: "" }, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Gagal update")); return;
    }
    await loadSession(selectedSession.id);
    setMsg("Qty aktual tersimpan");
  };

  const submitSession = async () => {
    try {
      await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/submit`, null, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Gagal submit")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    setMsg("Sesi disubmit ke manager untuk review");
  };

  const approveSession = async () => {
    try {
      await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/approve`,
        // FIX-3a (FRM-09 #10) — tanpa alasan bawaan teks tetap; bila diisi server menuntut ≥ 5 huruf (K-14).
        { reason: approveReason.trim(), zero_cost_reason: zeroCostReason.trim() }, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Gagal approve")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    setMsg("Cycle count disetujui — stok & jurnal selisih telah dibuat");
  };

  const rejectSession = async () => {
    if ((rejectReason.match(/\p{L}/gu) || []).length < 5) { setErr("Alasan penolakan wajib diisi (minimal 5 huruf)"); return; }
    try {
      await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/reject`,
        { reason: rejectReason }, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Gagal reject")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    setMsg("Cycle count ditolak");
  };

  const uncountedItems = (selectedSession?.items || []).filter(i => i.status !== "counted");
  const canSubmit = selectedSession?.status === "open" &&
    (selectedSession?.items || []).length > 0 && uncountedItems.length === 0;
  const canApprove = can(storedPerms(), "inventory", "approve_count") && selectedSession?.status === "submitted";   // Sisir lanjutan gerbang peran (2026-10-21)
  const canReopen = can(storedPerms(), "inventory", "approve_count") && ["submitted", "rejected"].includes(selectedSession?.status);

  // P18 INV-03 — stok bergerak sejak dihitung → buka ulang; item yang berubah wajib dihitung lagi.
  const reopenSession = async () => {
    let res;
    try {
      res = await axios.post(`${API}/cycle-count/sessions/${selectedSession.id}/reopen`, null, { headers });
    } catch (e) {
      setErr(apiErrorText(e, "Gagal membuka ulang sesi")); return;
    }
    await loadSession(selectedSession.id);
    await loadSessions();
    const n = (res.data?.recount_items || []).length;
    setMsg(n ? `Sesi dibuka ulang — ${n} item wajib dihitung ulang` : "Sesi dibuka ulang — tidak ada stok yang bergerak");
  };

  return (
    <section data-testid="cycle-count-panel" className="section-card">
      <div className="section-head">
        <div className="flex items-center gap-3 min-w-0">
          <span className="kicker">Persediaan</span>
          <h2>Cycle Count / Stock Opname</h2>
        </div>
        <div className="flex items-center gap-2">
          <ExportMenu dataset="cycle_count_sessions" label="sesi-opname" scope="work" testId="cc-export"
            filters={[["mode", "ne", "registration"]]} sort={[{ key: "created_at", dir: "desc" }]} />
          <button onClick={() => { setView("create"); setErr(""); setMsg(""); }} className="primary-button" data-testid="new-cycle-count-button">
            <Plus size={13} /> Buat Sesi
          </button>
          <button onClick={() => { loadSessions(); setMsg(""); }} className="secondary-button" data-testid="refresh-cycle-count-button">
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      {err && view !== "create" && <div className="mx-4 mb-2"><ErrorNotice message={err} onRetry={loadSessions} onDismiss={() => setErr("")} testId="cycle-count-error" /></div>}
      {msg && <div className="mx-4 mb-2 rounded-md bg-green-50 border border-green-200 p-2 text-[12px] text-green-700">{msg}</div>}

      <div className="section-body">
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-[280px_1fr]">
          {/* Sessions List */}
          <div className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-3">
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-[13px] font-bold">Sesi Count</h3>
              <span className="text-[11px] text-[#6B6B73]">{sessions.length} sesi</span>
            </div>
            <div className="grid gap-1.5 max-h-80 overflow-auto">
              {sessions.length === 0 && (
                <EmptyState kind={loading ? "loading" : "empty"} what="sesi opname" title={loading ? undefined : "Belum ada sesi. Buat sesi baru."} compact testId="cc-sessions-state" />
              )}
              {sessions.map(s => (
                <button key={s.id} data-testid={`cycle-count-session-${s.id}`}
                  className={`rounded-lg border p-2.5 text-left transition-all hover:shadow-sm ${
                    selectedSession?.id === s.id ? "border-[#007AFF] bg-white" : "border-[#EFF0F2] bg-white hover:border-[#C7C7CC]"
                  } ${freshClass(freshIds, s.id)}`}
                  onClick={() => { loadSession(s.id); setView("detail"); setErr(""); setMsg(""); }}>
                  <div className="flex items-center justify-between">
                    <span className="text-[12px] font-bold truncate">{s.name}{s.work_entity_id && <span className="ml-1.5"><EntityBadge entityId={s.work_entity_id} /></span>}</span>
                    <StatusBadge status={s.status} domain="cycle_count" />
                  </div>
                  <p className="text-[11px] text-[#6B6B73] mt-0.5">{s.warehouse_name}</p>
                  <p className="text-[10.5px] text-[#8E8E93]">{(s.roll_mode ?? !!s.roll_count) ? `${s.scan_count ?? (s.roll_count?.scans || []).length} roll discan` : `${s.item_count ?? (s.items || []).length} item`} • {formatDate(s.created_at)}</p>
                </button>
              ))}
            </div>
            <ListLimitNote meta={listMeta} noun="sesi" onMore={loadMoreSessions} loading={moreBusy} testId="cycle-count-limit" />
          </div>

          {/* Main panel */}
          <div>
            {view === "detail" && selectedSession && (
              <div className="grid gap-3">
                {/* Session header */}
                <div className="rounded-md border border-[#EFF0F2] bg-white p-3">
                  <div className="flex items-start justify-between">
                    <div>
                      <h3 className="text-[14px] font-bold">{selectedSession.name}</h3>
                      <p className="text-[12px] text-[#6B6B73]">{selectedSession.warehouse_name} • {selectedSession.created_by} • {formatDateTime(selectedSession.created_at)}</p>
                    </div>
                    <StatusBadge status={selectedSession.status} domain="cycle_count" size="md" testId="cc-detail-status" />
                  </div>
                  {selectedSession.notes && <p className="text-[12px] text-[#3C3C43] mt-1.5">{selectedSession.notes}</p>}
                  {/* Dokumen — Laporan Stock Opname (Pratinjau · Unduh PDF · Kirim WA) */}
                  <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-[#F0F1F3] pt-2.5">
                    <span className="text-[11px] font-semibold uppercase tracking-wide text-[#8E8E93]">Dokumen</span>
                    <DocumentActionsBar
                      docType="cycle_count"
                      sourceId={selectedSession.id}
                      entityId={selectedSession.entity_id}
                      number={selectedSession.number || selectedSession.name}
                      label="Laporan Stock Opname"
                      esignable={false}
                      autoCheckSignature={false}
                      currentUser={{ role: userRole }}
                    />
                  </div>
                </div>

                {(selectedSession.status === "open" || selectedSession.roll_count) && !(selectedSession.items || []).length && (
                  <RollCountPanel key={selectedSession.id} session={selectedSession} canApprove={can(storedPerms(), "inventory", "approve_count")} products={products}
                    onChanged={() => { loadSession(selectedSession.id); loadSessions(); }} />
                )}

                {/* Add item (only if open) */}
                {selectedSession.status === "open" && !selectedSession.roll_count && (
                  <div className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-3">
                    <h3 className="text-[13px] font-bold mb-2">Tambah Produk ke Count</h3>
                    <div className="flex gap-2 flex-wrap">
                      <KNSelect
                        data-testid="cc-add-product-select"
                        className="field flex-1 min-w-32"
                        value={addItem.product_id}
                        onValueChange={v => setAddItem({...addItem, product_id: v})}
                        placeholder="Pilih Produk"
                        options={products.map(p => ({ value: p.id, label: `${p.sku} — ${p.name}` }))}
                      />
                      {/* FIX-3a (B3b INP-02) — bin dari struktur gudang sesi (terikat id), bukan teks bebas */}
                      <BinSelect data-testid="cc-add-bin-select" warehouseId={selectedSession.warehouse_id} value={addItem.bin_id}
                        onChange={(v) => setAddItem({ ...addItem, bin_id: v })} emptyLabel="Seluruh gudang (tanpa bin)"
                        className="field flex-1 min-w-32" />
                      <button onClick={addItemToSession} className="primary-button" data-testid="cc-add-item-button">
                        <Plus size={13} /> Tambah
                      </button>
                    </div>
                  </div>
                )}

                {/* Items table */}
                {!selectedSession.roll_count && <div className="rounded-md border border-[#EFF0F2] bg-white p-3">
                  <div className="flex items-center justify-between mb-2">
                    <h3 className="text-[13px] font-bold">Item Count ({(selectedSession.items || []).length})</h3>
                    {uncountedItems.length > 0 && (
                      <span className="text-[11px] text-amber-600 flex items-center gap-1">
                        <AlertTriangle size={11} /> {uncountedItems.length} belum dihitung
                      </span>
                    )}
                  </div>
                  <div className="grid gap-2">
                    {(selectedSession.items || []).length === 0 && (
                      <p className="text-[12px] text-[#8E8E93] py-4 text-center">Belum ada item. Tambah produk di atas.</p>
                    )}
                    {(selectedSession.items || []).map((item) => (
                      <div key={item.id} data-testid={`cc-item-${item.id}`}
                        className={`rounded-lg border p-2.5 ${
                          item.status === "counted" ? "border-green-200 bg-green-50" : "border-[#EFF0F2] bg-[#FAFBFC]"
                        }`}>
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-[12px] font-semibold">{item.product_name}</p>
                            <p className="text-[11px] text-[#6B6B73]">{item.sku}{item.bin_id ? ` • Bin: ${item.bin_code || "tanpa kode"}` : ""}{item.owner_entity_id ? ` • Pemilik: ${entityShortFromCtx(item.owner_entity_id)}` : ""}</p>
                          </div>
                          <div className="flex items-center gap-2 flex-shrink-0">
                            <div className="text-right">
                              <p className="text-[10.5px] text-[#8E8E93]">Expected</p>
                              <p className="text-[13px] font-bold">{fmt.format(item.expected_qty)}</p>
                            </div>
                            {selectedSession.status === "open" ? (
                              <div className="flex items-center gap-1.5">
                                <input type="number" min="0" step="any" className="field !w-20 text-right" placeholder="Actual"
                                  value={actualQty[item.id] ?? ""}
                                  onChange={e => setActualQty({...actualQty, [item.id]: e.target.value})}
                                  data-testid={`cc-actual-qty-${item.id}`} />
                                <button onClick={() => updateActualQty(item.id)} className="secondary-button"
                                  data-testid={`cc-save-qty-${item.id}`}>
                                  <CheckCircle2 size={13} />
                                </button>
                              </div>
                            ) : (
                              <div className="text-right">
                                <p className="text-[10.5px] text-[#8E8E93]">Actual</p>
                                <p className={`text-[13px] font-bold ${
                                  item.actual_qty > item.expected_qty ? "text-green-700"
                                    : item.actual_qty < item.expected_qty ? "text-red-600"
                                    : ""
                                }`}>{item.actual_qty !== null && item.actual_qty !== undefined ? fmt.format(item.actual_qty) : "—"}</p>
                              </div>
                            )}
                          </div>
                        </div>
                        {item.status === "counted" && item.actual_qty !== null && (
                          <div className={`mt-1.5 text-[11px] font-semibold ${
                            Math.abs(item.actual_qty - item.expected_qty) < 0.001 ? "text-green-700"
                              : item.actual_qty > item.expected_qty ? "text-blue-700" : "text-red-600"
                          }`}>
                            Selisih: {item.actual_qty - item.expected_qty > 0 ? "+" : ""}{fmt.format(item.actual_qty - item.expected_qty)} unit
                          </div>
                        )}
                        <AdjustmentLine adj={item.adjustment} itemId={item.id} />
                      </div>
                    ))}
                  </div>
                </div>}

                {/* Discrepancies (for submitted/approved) */}
                {selectedSession.status !== "open" && (selectedSession.discrepancies || []).length > 0 && (
                  <div className="rounded-md border border-amber-200 bg-amber-50 p-3">
                    <h3 className="text-[13px] font-bold text-amber-800 mb-2">
                      Selisih ({selectedSession.discrepancies.length} item)
                    </h3>
                    <div className="grid gap-1.5">
                      {selectedSession.discrepancies.map(d => (
                        <div key={d.item_id} className="flex items-center justify-between text-[12px]">
                          <span className="font-semibold">{d.product_name} <span className="text-[#6B6B73] font-normal">{d.sku}</span></span>
                          <span className="font-bold">
                            Expected: {fmt.format(d.expected_qty)} → Actual: {fmt.format(d.actual_qty)}
                            <span className={`ml-2 ${
                              d.difference > 0 ? "text-blue-700" : "text-red-700"
                            }`}>
                              ({d.difference > 0 ? "+" : ""}{fmt.format(d.difference)})
                            </span>
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {(selectedSession.exceptions || []).length > 0 && (
                  <p data-testid="cc-exceptions" className="rounded-md border border-orange-200 bg-orange-50 p-2.5 text-[12px] font-semibold text-orange-800">
                    {selectedSession.exceptions.length} baris belum sepenuhnya diterapkan — tindak lanjuti manual (lihat "belum terterapkan" per item).
                  </p>)}
                {/* Actions */}
                <div className="flex gap-2 flex-wrap">
                  {selectedSession.status === "open" && canSubmit && (
                    <button onClick={submitSession} className="primary-button" data-testid="cc-submit-button">
                      <ArrowRight size={13} /> Kirim ke Manajer
                    </button>
                  )}
                  {canApprove && (
                    <>
                      <input placeholder="Alasan persetujuan…" value={approveReason}
                        onChange={e => setApproveReason(e.target.value)}
                        className="field flex-1 min-w-32" data-testid="cc-approve-reason-input" />
                      <input placeholder="Alasan biaya nol (bila surplus tanpa HPP acuan)" value={zeroCostReason}
                        onChange={e => setZeroCostReason(e.target.value)}
                        className="field flex-1 min-w-32" data-testid="cc-zero-cost-reason-input" />
                      <button onClick={approveSession} className="primary-button !bg-green-600 !border-green-600 hover:!bg-green-700" data-testid="cc-approve-button">
                        <CheckCircle2 size={13} /> Setujui
                      </button>
                      <input placeholder="Alasan penolakan (wajib)..." value={rejectReason}
                        onChange={e => setRejectReason(e.target.value)}
                        className="field flex-1 min-w-32" data-testid="cc-reject-reason-input" />
                      <button onClick={rejectSession} className="secondary-button !border-red-300 !text-red-700" data-testid="cc-reject-button">
                        <XCircle size={13} /> Reject
                      </button>
                    </>
                  )}
                  {canReopen && (
                    <button onClick={reopenSession} className="secondary-button" data-testid="cc-reopen-button">
                      Hitung ulang
                    </button>
                  )}
                </div>
              </div>
            )}

            {view === "list" && sessions.length === 0 && !loading && (
              <div className="rounded-md border border-dashed border-[#C7C7CC] p-8 text-center">
                <ClipboardList size={32} className="mx-auto text-[#C7C7CC] mb-2" />
                <p className="text-[13px] text-[#6B6B73]">Belum ada sesi stock opname.</p>
                <p className="text-[12px] text-[#8E8E93]">Klik "Buat Sesi" untuk memulai stock opname.</p>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Fase 3 · P5 (L-03) — form "Buat Sesi" dulu diselipkan di panel kanan (di HP terdorong ke bawah daftar
          sesi); kini pop-up baku. Isian sama. */}
      <FormModal open={view === "create"} onClose={() => { setView("list"); setErr(""); }} title="Buat Sesi Stock Opname Baru"
        subtitle="Pilih gudang yang dihitung; produk/roll ditambahkan sesudah sesi dibuat" icon={ClipboardList}
        testId="cc-create-modal" onSubmit={createSession} submitLabel="Buat Sesi"
        submitTestId="cc-create-session-button" error={view === "create" ? err : ""} submitDisabled={!form.warehouse_id}>
        <div className="grid gap-2">
          <KNSelect
            data-testid="cc-warehouse-select"
            className="field"
            value={form.warehouse_id}
            onValueChange={v => setForm({...form, warehouse_id: v})}
            placeholder="Pilih Gudang"
            options={warehouses.map(w => ({ value: w.id, label: `${w.name} — ${w.city}` }))}
          />
          <input placeholder="Nama sesi (opsional)" value={form.name} onChange={e => setForm({...form, name: e.target.value})} className="field" data-testid="cc-session-name-input" />
          <textarea placeholder="Catatan (opsional)" value={form.notes} onChange={e => setForm({...form, notes: e.target.value})} className="field" rows={2} data-testid="cc-session-notes-input" />
        </div>
      </FormModal>
    </section>
  );
}


const rp = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });

function AdjustmentLine({ adj, itemId }) {
  if (!adj) return null;
  const ok = adj.status === "applied";
  return (
    <div data-testid={`cc-adj-${itemId}`}
      className={`mt-1.5 rounded border px-2 py-1 text-[11px] ${ok ? "border-green-200 bg-white text-green-800" : "border-orange-300 bg-orange-50 text-orange-800"}`}>
      Diminta {fmt.format(adj.requested)} · diterapkan {fmt.format(adj.applied)}
      {!ok && <b> · belum terterapkan {fmt.format(adj.unresolved)}</b>}
      {" · "}nilai Rp {rp.format(Math.abs(adj.value || 0))}
      {adj.cost_basis && adj.unit_cost !== undefined && <span> (HPP {fmt.format(adj.unit_cost)}/unit · {adj.cost_basis})</span>}
      {adj.journal_id ? <span data-testid={`cc-adj-journal-${itemId}`}> · jurnal tercatat</span>
        : <span> · tanpa jurnal ({adj.tanpa_jurnal ? "mode adaptasi" : "nilai 0"})</span>}
      {adj.zero_cost_reason && <span> · alasan biaya nol: {adj.zero_cost_reason}</span>}
    </div>
  );
}
