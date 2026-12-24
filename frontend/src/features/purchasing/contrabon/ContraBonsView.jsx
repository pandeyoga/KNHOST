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
 * G7-L4 — empat kartu angka yang menyaring daftar, satu bilah saringan, tabel selebar layar; rincian kontrabon selalu
 * jendela (dulu panel samping yang memotong tabel jadi setengah lebar).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RefreshCw, Receipt, Plus, AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import ErrorNotice from "../../../components/ErrorNotice";
import EntityGatedButton from "../../../components/EntityGatedButton";   // PK-42 (UX-05)
import FocusNotice from "../../../components/FocusNotice";
import useFocusDoc from "../../../hooks/useFocusDoc";
import { IconButton } from "../../../components/Button";
import DetailModal from "../../../components/DetailModal";
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import SearchInput from "../../../components/SearchInput";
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
  { id: "list", label: "Daftar kontrabon" },
  { id: "unbilled", label: "Barang belum ditagih" },
  { id: "schedules", label: "Jadwal tukar faktur" },
];

/** Saringan kartu "Menunggu tindakan" = diajukan + terverifikasi (definisi kartu itu di server). */
const PERLU = "perlu";
const STATUS_PERLU = ["submitted", "verified"];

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
          params: { ...(fStatus && fStatus !== PERLU ? { status: fStatus } : {}), ...(q ? { q } : {}) },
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
      message: "Notifikasi jadwal tukar faktur (beberapa hari sebelumnya) dan kontrabon yang menunggu terlalu lama dikirim ke Finance "
        + "dan Manajer sekarang, tanpa menunggu jadwal harian 07:30 WIB.",
      confirmLabel: "Kirim Pengingat",
    }))) return;
    setBusy("reminder"); setErr("");
    try {
      const r = await reminderIntent.send({ aksi: "run-reminder" },
        (k) => moneyPost(`${API}/contra-bons/run-reminder`, {}, k));
      const n = (r.data || {}).notifications || 0;
      notify(n
        ? `Pengingat dijalankan: ${n} pemberitahuan terbit (jadwal tukar faktur dan kontrabon `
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

  const statusOptions = useMemo(() => [STATUS_FILTERS[0], { value: PERLU, label: "Menunggu tindakan" }, ...STATUS_FILTERS.slice(1)], []);
  // Hitungan per status (server `status-counts`); "Semua" = total bila dikirim, bila tidak dijumlah dari per status.
  const statusCount = (v) => (v === PERLU ? STATUS_PERLU.reduce((n, x) => n + (counts[x] || 0), 0) : v ? counts[v] || 0 : counts.all ?? Object.entries(counts)
    .filter(([k]) => k !== "total").reduce((acc, [, n]) => acc + (Number(n) || 0), 0));
  const filterOn = !!(fStatus || q);
  const tampil = fStatus === PERLU ? rows.filter((r) => STATUS_PERLU.includes(r.status)) : rows;
  const kartu = (k) => ({ active: tab === "list" && fStatus === k,
    ...(canSeeValue ? { onClick: () => { const sama = tab === "list" && fStatus === k; setTab("list"); setFStatus(sama ? "" : k); } } : {}) });
  // PK-44 (IA-04) — tautan dokumen membuka rincian kontrabon ber-id itu (tab Daftar).
  const fokus = useFocusDoc(focusDoc, "contra_bon", async (id) => {
    const r = await axios.get(`${API}/contra-bons/${id}`);
    setTab("list");
    setActive(r.data);
  }, onClearFocus);

  return (
    <div className="view-container" data-testid="contra-bons-view">
      <PageHeader icon={Receipt} title="Kontrabon" testId="cb-head"
        subtitle={"Banyak faktur satu pemasok digabung jadi satu tanda terima dan satu pembayaran. Satu faktur hanya boleh berada "
          + "di satu kontrabon berjalan, dan satu nota debit atau uang muka hanya bisa dipotong sekali."}
        actions={(
          <>
            <IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="cb-refresh" onClick={refreshAll} />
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
        <MetricRow testId="cb-summary" items={[
          { label: "Menunggu tindakan", value: <span data-testid="cb-kpi-waiting">{summary.waiting_count}</span>,
            hint: <>{moneyOrDash(summary.waiting_value)}{summary.overdue_count ? <> · <span data-testid="cb-kpi-overdue" className="text-kn-danger-text">{summary.overdue_count} lewat batas {summary.sla_days} hari</span></> : ""}</>, ...kartu(PERLU) },
          { label: "Dijadwalkan bayar", value: <span data-testid="cb-kpi-scheduled">{summary.scheduled_count}</span>,
            hint: <>{moneyOrDash(summary.scheduled_value)}{summary.due_soon_count ? <> · <span data-testid="cb-kpi-duesoon">{summary.due_soon_count} jatuh tempo 7 hari ini</span></> : ""}</>,
            ...kartu("scheduled_payment") },
          { label: "Sengketa", value: <span data-testid="cb-kpi-disputed">{summary.disputed_count}</span>,
            tone: summary.disputed_count ? "var(--kn-danger-text)" : undefined, hint: moneyOrDash(summary.disputed_value), ...kartu("disputed") },
          { label: "Barang belum ditagih", value: <span data-testid="cb-kpi-unbilled-value">{moneyOrDash(summary.unbilled_gr_value)}</span>, testId: "cb-kpi-unbilled",
            hint: `${summary.unbilled_gr_po_count} pesanan pembelian${summary.unbilled_gr_overdue ? ` · ${summary.unbilled_gr_overdue} tertunggak` : ""}`,
            active: tab === "unbilled", onClick: () => setTab("unbilled") },
        ]} />
      )}

      <PageTabs testId="cb-tabs" ariaLabel="Kontrabon" className="min-w-0" value={tab} onChange={setTab}
        tabs={tabs.map((t) => ({ key: t.id, label: t.label, testId: `cb-tab-${t.id}` }))} />
      <div>
        {tab === "list" && canSeeValue && (
          <>
            <ListToolbar testId="cb-filter-bar"
              count={<span data-testid="cb-filter-count">{loading && !rows.length ? "Memuat…" : `${tampil.length} kontrabon`}</span>}>
              <SearchInput value={q} onChange={setQ} testId="cb-filter-q" placeholder="Cari nomor atau pemasok" />
              <FilterSelect ariaLabel="Saring status kontrabon" testId="cb-filter-status"
                value={fStatus || "all"} onChange={(k) => setFStatus(k === "all" ? "" : k)}
                options={statusOptions.map((o) => ({ key: o.value || "all", label: o.label, count: statusCount(o.value) }))} />
            </ListToolbar>
            <ContraBonListTable rows={tampil} loading={loading && !rows.length} activeId={active?.id} perms={currentUser?.permissions}
              onOpen={setActive} filtered={filterOn} onReset={() => { setFStatus(""); setQ(""); }} />
          </>
        )}

        {tab === "unbilled" && (
          <UnbilledReceiptsTab data={unbilled} loading={loading && !unbilled} canWrite={canWrite} />
        )}

        {tab === "schedules" && (
          <ExchangeSchedulesTab data={schedules} loading={loading && !schedules} busy={busy} canWrite={canUpdate}
            onEdit={(row) => setExchangeRow(row)} onCreateFor={(sid) => openCreate(sid)}
            onRunReminder={runReminder} />
        )}
      </div>

      {active && canSeeValue && (
        <DetailModal open onClose={() => setActive(null)} size="lg" label={`Kontrabon ${active.number || ""}`} testId="cb-detail-modal">
          <ContraBonDetailPanel cb={active} meta={meta} currentUser={currentUser}
            entityLabel={entityShortById(entities, active.entity_id, "")}
            onClose={() => setActive(null)}
            onChanged={async (updated) => { setActive(updated); await loadList(); }}
            onError={fail} onNotify={notify} onOpenDocument={onOpenDocument} />
        </DetailModal>
      )}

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
