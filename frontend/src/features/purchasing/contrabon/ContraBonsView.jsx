/**
 * FASE G-7 — **KONTRABON** (siklus tukar faktur supplier).
 *
 * Masalah nyata yang diselesaikan layar ini: supplier tekstil tidak ditagih per surat
 * jalan. Mereka datang sekali per siklus membawa setumpuk faktur, lalu terjadi ritual
 * *tukar faktur*. Sebelum fase ini sistem hanya bisa membayar PER faktur (12 faktur =
 * 12 transaksi kas), tidak bisa menjawab “GR mana yang belum ditagih?”, dan seluruh
 * potongan (retur beli, uang muka, denda, selisih 3-way) hidup di luar sistem.
 *
 * Tiga tab = tiga pertanyaan lapangan:
 *   1. Daftar Kontrabon      — “siklus mana yang sedang jalan & sudah sampai mana?”
 *   2. GR Belum Ditagih      — “barang mana yang sudah masuk tapi belum ditagih?”
 *   3. Jadwal Tukar Faktur   — “supplier mana yang datang hari apa, siap berapa?”
 *
 * Fase 4 · R2 — L-02: kepala halaman (ikon + h2 langsung di latar, "Muat ulang" sebelum tombol utama) →
 * `PageHeader` (tombol utama paling kanan); tab & isi dalam `.section-card`. L-01: pil biru buatan sendiri →
 * `PageTabs` (`cb-tab-*` tetap); saringan status (tab tingkat ke-3) → `FilterChips` (`cb-filter-status-*` tetap);
 * jumlah baris di posisi tetap.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  RefreshCw, Receipt, Plus, AlertTriangle, CheckCircle2, FilterX, Search,
} from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import ErrorNotice from "../../../components/ErrorNotice";
import EntityGatedButton from "../../../components/EntityGatedButton";   // PK-42 (UX-05)
import FocusNotice from "../../../components/FocusNotice";
import useFocusDoc from "../../../hooks/useFocusDoc";
import { KNSelect } from "../../../components/KNSelect";
import FilterSelect from "../../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import PageTabs from "../../../components/PageTabs";
import { PageHeader } from "../../../components/ListPageParts";
import { formatCurrency } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm } from "../../../services/confirmService";
import { entityShortById } from "../../../utils/entityLabel";
import ContraBonListTable from "./ContraBonListTable";
import ContraBonDetailPanel from "./ContraBonDetailPanel";
import ContraBonCreateWizard from "./ContraBonCreateWizard";
import UnbilledReceiptsTab from "./UnbilledReceiptsTab";
import ExchangeSchedulesTab from "./ExchangeSchedulesTab";
import ExchangeScheduleModal from "./ExchangeScheduleModal";
import { STATUS_FILTERS } from "./contraBonApi";
import { can } from "../../../config/roles";

const TABS = [
  { id: "list", label: "Daftar Kontrabon" },
  { id: "unbilled", label: "GR Belum Ditagih" },
  { id: "schedules", label: "Jadwal Tukar Faktur" },
];

/** PK-17 (IA-09) — nilai kontrabon hanya untuk pemegang `vendor_bill.view`; server mengirim `null` bagi yang lain. */
const moneyOrDash = (v) => (v === null || v === undefined ? "—" : formatCurrency(v));

export default function ContraBonsView({ currentUser, selectedEntity, entities = [], focusDoc, onClearFocus, onOpenDocument }) {
  // PK-17 — tanpa izin lihat tagihan pemasok, tab "Daftar Kontrabon" (isinya nominal) tidak ditampilkan.
  const canSeeValue = can(currentUser?.permissions, "vendor_bill", "view");
  const tabs = useMemo(() => (canSeeValue ? TABS : TABS.filter((t) => t.id !== "list")), [canSeeValue]);
  const [tab, setTab] = useState(canSeeValue ? "list" : "unbilled");
  const [meta, setMeta] = useState(null);
  const [summary, setSummary] = useState(null);
  const [rows, setRows] = useState([]);
  const [counts, setCounts] = useState({});
  const [unbilled, setUnbilled] = useState(null);
  const [schedules, setSchedules] = useState(null);
  const [suppliers, setSuppliers] = useState([]);
  const [active, setActive] = useState(null);
  const [wizard, setWizard] = useState(null);        // {presetSupplierId} | null
  const [exchangeRow, setExchangeRow] = useState(null);
  const [fStatus, setFStatus] = useState("");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [msgKind, setMsgKind] = useState("success");
  const canWrite = can(currentUser?.permissions, "contra_bon", "create");   // Sisir lanjutan gerbang peran (2026-10-21) — buat kontrabon (POST /contra-bons)
  const canUpdate = can(currentUser?.permissions, "contra_bon", "update");   // jadwal tukar faktur & pengingat
  // PK-12 — jalur `/contra-bons` berkunci: pengingat manual dikirim dengan satu Idempotency-Key per niat.
  const reminderIntent = useIntentKey("cbrem");

  /**
   * Bilah konfirmasi. Pengatur waktu DISIMPAN lalu dibatalkan sebelum pesan baru:
   * tanpa ini, pengatur waktu pesan LAMA ikut menghapus pesan BARU (terukur saat uji
   * layar ini: konfirmasi "Jadwal tukar faktur … disimpan" hanya tampil ±0,5 detik
   * karena timer pesan sebelumnya jatuh tempo). Akibatnya petugas menekan Simpan,
   * datanya benar-benar tersimpan, tetapi layar seperti tidak menjawab apa pun.
   */
  const msgTimer = useRef(null);
  const notify = useCallback((m, kind = "success") => {
    if (msgTimer.current) clearTimeout(msgTimer.current);
    setMsg(m); setMsgKind(kind);
    msgTimer.current = setTimeout(() => setMsg(""), kind === "warning" ? 14000 : 9000);
  }, []);
  useEffect(() => () => { if (msgTimer.current) clearTimeout(msgTimer.current); }, []);

  /** Semua penolakan backend dinormalkan jadi KALIMAT (INV-UI-03 / KN-G9-ERR-SILENT). */
  const fail = useCallback((e) => setErr(apiErrorText(e)), []);

  const loadRefs = useCallback(async () => {
    try {
      const m = await axios.get(`${API}/contra-bons/meta`);
      setMeta(m.data || null);
    } catch (e) { fail(e); }
    /**
     * Daftar supplier HANYA dipakai wizard "Kontrabon baru", jadi ia diambil terpisah
     * dan kegagalannya TIDAK boleh memerahkan layar. Peran Gudang sengaja tidak punya
     * izin `supplier.view` (mereka hanya memantau kontrabon & GR belum ditagih), dan
     * dulu panggilan ini membuat bilah merah "Permission ditolak: supplier.view"
     * menyambut mereka di layar yang justru memang boleh mereka buka.
     */
    if (!canWrite) return;
    try {
      // G4-C R1 (T2d) — kontrabon juga untuk tagihan biaya pemasok non-produk: minta semua jenis (bawaan server = produk).
      const s = await axios.get(`${API}/suppliers`, { params: { jenis: "semua" } });
      setSuppliers(Array.isArray(s.data) ? s.data : (s.data?.items || []));
    } catch { /* wizard tidak tersedia bagi peran ini — bukan kegagalan layar */ }
  }, [fail, canWrite]);

  const loadList = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const [ls, sm, ct] = await Promise.all([
        axios.get(`${API}/contra-bons`, {
          params: { ...(fStatus ? { status: fStatus } : {}), ...(q ? { q } : {}) },
        }),
        axios.get(`${API}/contra-bons/summary`),
        axios.get(`${API}/contra-bons/status-counts`),
      ]);
      const list = Array.isArray(ls.data) ? ls.data : [];
      setRows(list);
      setSummary(sm.data || null);
      setCounts(ct.data || {});
      // Panel detail selalu mengikuti data terbaru dari server.
      setActive((cur) => (cur ? list.find((r) => r.id === cur.id) || cur : null));
    } catch (e) { fail(e); } finally { setLoading(false); }
  }, [fStatus, q, fail]);

  const loadUnbilled = useCallback(async () => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/contra-bons/unbilled-receipts`);
      setUnbilled(r.data || null);
    } catch (e) { fail(e); } finally { setLoading(false); }
  }, [fail]);

  const loadSchedules = useCallback(async () => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/contra-bons/exchange-schedules`);
      setSchedules(r.data || null);
    } catch (e) { fail(e); } finally { setLoading(false); }
  }, [fail]);

  useEffect(() => { loadRefs(); }, [loadRefs, selectedEntity]);
  useEffect(() => { loadList(); }, [loadList, selectedEntity]);
  useEffect(() => { if (tab === "unbilled") loadUnbilled(); }, [tab, loadUnbilled, selectedEntity]);
  useEffect(() => { if (tab === "schedules") loadSchedules(); }, [tab, loadSchedules, selectedEntity]);

  const refreshAll = useCallback(async () => {
    await loadList();
    if (tab === "unbilled") await loadUnbilled();
    if (tab === "schedules") await loadSchedules();
  }, [tab, loadList, loadUnbilled, loadSchedules]);

  async function runReminder() {
    // UAT 24 Okt (audit UI tahap 2) — G1-16: mengirim notifikasi ke finance & manajer → konfirmasi dulu.
    if (!(await askConfirm({
      title: "Jalankan pengingat tukar faktur sekarang?",
      message: "Notifikasi jadwal tukar faktur (H-n) & kontrabon yang menunggu terlalu lama dikirim ke Finance "
        + "dan Manajer sekarang, tanpa menunggu jadwal harian 07:30 WIB.",
      confirmLabel: "Kirim Pengingat",
    }))) return;
    setBusy("reminder"); setErr("");
    try {
      const r = await reminderIntent.send({ aksi: "run-reminder" },
        (k) => moneyPost(`${API}/contra-bons/run-reminder`, {}, k));
      const n = (r.data || {}).notifications || 0;
      notify(n
        ? `Pengingat dijalankan: ${n} notifikasi terbit (jadwal tukar faktur H-n & kontrabon `
          + "yang menunggu terlalu lama)."
        : "Pengingat dijalankan — tidak ada yang perlu diingatkan hari ini (atau sudah "
          + "diingatkan sebelumnya hari ini).");
      await loadSchedules();
    } catch (e) { fail(e); } finally { setBusy(""); }
  }

  const openCreate = (supplierId = "") => {
    if (!canWrite) {
      setErr("Peran Anda tidak berwenang membuat kontrabon — hubungi Keuangan atau Manajer.");
      return;
    }
    setWizard({ presetSupplierId: supplierId });
  };

  const statusOptions = useMemo(() => STATUS_FILTERS, []);
  // Hitungan per status (server `status-counts`); "Semua" = total bila dikirim, bila tidak dijumlah dari per status.
  const statusCount = (v) => (v ? counts[v] || 0 : counts.all ?? Object.entries(counts)
    .filter(([k]) => k !== "total").reduce((acc, [, n]) => acc + (Number(n) || 0), 0));
  const filterOn = !!(fStatus || q);
  // PK-44 (IA-04) — tautan dokumen membuka rincian kontrabon ber-id itu (tab Daftar).
  const fokus = useFocusDoc(focusDoc, "contra_bon", async (id) => {
    const r = await axios.get(`${API}/contra-bons/${id}`);
    setTab("list");
    setActive(r.data);
  }, onClearFocus);

  return (
    <div className="view-container" data-testid="contra-bons-view">
      <PageHeader icon={Receipt} title="Kontrabon · Tukar Faktur Supplier" testId="cb-head"
        subtitle={"Banyak faktur satu supplier digabung jadi SATU tanda terima dan SATU pembayaran. Potongan retur "
          + "beli, uang muka, denda, dan selisih 3-way ikut masuk sistem — tidak lagi dihitung di kertas."}
        actions={(
          <>
            <button type="button" className="secondary-button" data-testid="cb-refresh" onClick={refreshAll}>
              <RefreshCw size={14} className={loading ? "spin" : ""} /> Muat ulang
            </button>
            {canWrite && (
              <EntityGatedButton selectedEntity={selectedEntity} what="membuat kontrabon" className="primary-button"
                data-testid="cb-new" onClick={() => openCreate("")}>
                <Plus size={14} /> Kontrabon baru
              </EntityGatedButton>
            )}
          </>
        )} />

      {err && <ErrorNotice message={err} onRetry={refreshAll} onDismiss={() => setErr("")}
        testId="cb-error" />}
      <FocusNotice {...fokus} testId="cb-focus-notice" />
      {msg && (
        <div className={`notice-bar ${msgKind} !mb-0`} data-testid="cb-notice">
          {msgKind === "warning" ? <AlertTriangle size={14} /> : <CheckCircle2 size={14} />}
          {" "}{msg}
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6"
          data-testid="cb-summary">
          <div className="stat-card">
            <p className="stat-label">Menunggu tindakan</p>
            <p className="stat-value text-[#B26A00]" data-testid="cb-kpi-waiting">
              {summary.waiting_count}
            </p>
            <p className="text-[11px] text-[#8E8E93]">
              {moneyOrDash(summary.waiting_value)} diajukan / terverifikasi
            </p>
          </div>
          <div className="stat-card">
            <p className="stat-label">Dijadwalkan bayar</p>
            <p className="stat-value text-[#0F6B52]" data-testid="cb-kpi-scheduled">
              {summary.scheduled_count}
            </p>
            <p className="text-[11px] text-[#8E8E93] tabular-nums">{moneyOrDash(summary.scheduled_value)}</p>
          </div>
          <div className={`stat-card ${summary.due_soon_count ? "ring-1 ring-[#FFE0B2]" : ""}`}>
            <p className="stat-label">Jatuh tempo ≤ 7 hari</p>
            <p className="stat-value text-[#0058CC]" data-testid="cb-kpi-duesoon">
              {summary.due_soon_count}
            </p>
            <p className="text-[11px] text-[#8E8E93] tabular-nums">{moneyOrDash(summary.due_soon_value)}</p>
          </div>
          <div className={`stat-card ${summary.disputed_count ? "ring-1 ring-[#F3C9C7]" : ""}`}>
            <p className="stat-label">Sengketa</p>
            <p className={`stat-value ${summary.disputed_count ? "text-[#C0392B]" : "text-[#1B7F4B]"}`}
              data-testid="cb-kpi-disputed">{summary.disputed_count}</p>
            <p className="text-[11px] text-[#8E8E93] tabular-nums">{moneyOrDash(summary.disputed_value)}</p>
          </div>
          <div className={`stat-card ${summary.overdue_count ? "ring-1 ring-[#F3C9C7]" : ""}`}>
            <p className="stat-label">Lewat batas waktu</p>
            <p className={`stat-value ${summary.overdue_count ? "text-[#C0392B]" : "text-[#1B7F4B]"}`}
              data-testid="cb-kpi-overdue">{summary.overdue_count}</p>
            <p className="text-[11px] text-[#8E8E93]">batas {summary.sla_days} hari</p>
          </div>
          <button className="stat-card text-left" data-testid="cb-kpi-unbilled"
            onClick={() => setTab("unbilled")}>
            <p className="stat-label">GR belum ditagih</p>
            <p className="stat-value text-[#8C4A00]" data-testid="cb-kpi-unbilled-value">
              {moneyOrDash(summary.unbilled_gr_value)}
            </p>
            <p className="text-[11px] text-[#8E8E93]">
              {summary.unbilled_gr_po_count} PO
              {summary.unbilled_gr_overdue ? ` · ${summary.unbilled_gr_overdue} tertunggak` : ""}
            </p>
          </button>
        </div>
      )}

      <div className="section-card">
        <div className="section-head flex-wrap gap-2">
          <PageTabs testId="cb-tabs" ariaLabel="Kontrabon" className="min-w-0" value={tab} onChange={setTab}
            tabs={tabs.map((t) => ({ key: t.id, label: t.label, testId: `cb-tab-${t.id}` }))} />
        </div>
        <div className="section-body">
          {tab === "list" && canSeeValue && (
            <>
              <div className="mb-3 grid grid-cols-1 gap-2 rounded-lg border border-[#E5E5EA] bg-[#FAFBFC] px-3 py-2"
                data-testid="cb-filter-bar">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="text-[11px] font-semibold text-[#6B6B73]">Status</span>
                  <FilterSelect ariaLabel="Saring status kontrabon" className="min-w-0" testId="cb-filter-status"
                    value={fStatus || "all"} onChange={(k) => setFStatus(k === "all" ? "" : k)}
                    options={statusOptions.map((o) => ({ key: o.value || "all", label: o.label, count: statusCount(o.value) }))} />
                </div>
                <div className="flex flex-wrap items-end gap-3">
                  <div className="w-full sm:w-[260px]">
                    <label className="mb-1 block text-[11px] font-semibold text-[#6B6B73]">
                      Cari nomor / supplier
                    </label>
                    <div className="relative">
                      <Search size={13} className="absolute left-2 top-1/2 -translate-y-1/2 text-[#9A9BA3]" />
                      <input data-testid="cb-filter-q" className="input-field w-full pl-7" value={q}
                        onChange={(e) => setQ(e.target.value)} placeholder="KSC/CB-00001 atau Solo Weave" />
                    </div>
                  </div>
                  {filterOn && (
                    <button type="button" className="secondary-button" data-testid="cb-filter-clear"
                      onClick={() => { setFStatus(""); setQ(""); }}>
                      <FilterX size={14} /> Bersihkan filter
                    </button>
                  )}
                  <span className="ml-auto self-center text-[11px] text-[#6B6B73]" data-testid="cb-filter-count">
                    {loading ? "Memuat…" : `${rows.length} kontrabon ditampilkan`}
                  </span>
                </div>
              </div>

              {/* UI/UX 2026-06 — tabel full-width saat detail belum dipilih (audit: sel wrap karena tabel dipaksa ½ lebar) */}
              <div className={active ? "grid grid-cols-1 gap-4 xl:grid-cols-2" : "grid grid-cols-1 gap-4"}>
                <ContraBonListTable rows={rows} loading={loading} activeId={active?.id} perms={currentUser?.permissions}
                  onOpen={setActive} />
                {active && (
                  <ContraBonDetailPanel cb={active} meta={meta} currentUser={currentUser}
                    entityLabel={entityShortById(entities, active.entity_id, "")}
                    onClose={() => setActive(null)}
                    onChanged={async (updated) => { setActive(updated); await loadList(); }}
                    onError={fail} onNotify={notify} onOpenDocument={onOpenDocument} />
                )}
              </div>
            </>
          )}

          {tab === "unbilled" && (
            <UnbilledReceiptsTab data={unbilled} loading={loading} canWrite={canWrite}
              onCreateFor={(sid) => openCreate(sid)} />
          )}

          {tab === "schedules" && (
            <ExchangeSchedulesTab data={schedules} loading={loading} busy={busy} canWrite={canUpdate}
              onEdit={(row) => setExchangeRow(row)} onCreateFor={(sid) => openCreate(sid)}
              onRunReminder={runReminder} />
          )}
        </div>
      </div>

      <p className="flex items-start gap-1 text-[11px] text-[#9A9BA3]">
        <AlertTriangle size={11} className="mt-[2px] shrink-0" />
        Satu faktur hanya boleh berada di satu kontrabon berjalan, dan satu nota debit / uang muka
        hanya boleh dipotong sekali — sistem menolak bila dilanggar. Toleransi 3-way, ambang
        persetujuan, dan jadwal pengingat diatur di Pengaturan → Kontrabon.
      </p>

      {wizard && (
        <ContraBonCreateWizard suppliers={suppliers} presetSupplierId={wizard.presetSupplierId}
          selectedEntity={selectedEntity} onClose={() => setWizard(null)}
          onCreated={async (cb, failed = []) => {
            setWizard(null);
            if (canSeeValue) setTab("list");
            setActive(cb);
            const ded = (cb.deductions || []).length;
            notify(`Kontrabon ${cb.number} terbit — ${(cb.bills || []).length} faktur digabung`
              + (ded ? `, ${ded} potongan langsung menempel` : "")
              + `, nilai bersih ${formatCurrency((cb.totals || {}).net_payable)}.`);
            // Potongan/pengajuan yang DITOLAK backend tidak boleh hilang tanpa jejak:
            // kontrabonnya sudah terbit, jadi pengguna harus tahu bagian mana yang gagal.
            if (failed.length) {
              setErr(`Kontrabon ${cb.number} sudah terbit, tetapi ${failed.length} langkah `
                + `lanjutan ditolak: ${failed.join(" · ")}`);
            }
            await loadList();
          }}
          onError={fail} />
      )}

      {exchangeRow && meta && (
        <ExchangeScheduleModal row={exchangeRow} meta={meta} onClose={() => setExchangeRow(null)}
          onSaved={async (res) => {
            setExchangeRow(null);
            notify(`Jadwal tukar faktur ${res.supplier_name} disimpan: ${res.schedule_label}`
              + (res.next_exchange_date ? ` · berikutnya ${res.next_exchange_date}.` : "."));
            await loadSchedules();
          }}
          onError={fail} />
      )}
    </div>
  );
}
