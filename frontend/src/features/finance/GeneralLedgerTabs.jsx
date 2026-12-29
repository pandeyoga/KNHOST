/**
 * GeneralLedgerTabs — tab "Neraca Saldo" & "Buku Besar" layar Jurnal & Buku Besar.
 * Fase 3 · P4 — diekstrak apa adanya dari GeneralLedger.jsx supaya berkas utama di bawah batas 500 baris
 * (GeneralLedger mendapat DesktopOnlyNotice L-04 kelas C). Perilaku tidak berubah.
 * PK-16 — banner PT dipasang SEKALI di GeneralLedger (di atas KPI, berlaku untuk kedua tab ini). Gagal memuat →
 * data dikosongkan dan area angka tidak menulis "belum ada saldo/mutasi" (galatnya di bilah galat induk + Coba lagi).
 * PK-43 (UX-13) — Buku Besar berentang (**Dari** dan **Sampai**, `start` dan `as_of` server): bila Dari diisi, baris pertama
 * **Saldo awal** dan mutasi urut tanggal (lama → baru) dengan saldo berjalan dari saldo awal. Tiap baris mutasi membuka
 * rincian jurnalnya (yang bisa membuka dokumen sumbernya).
 * MN-T3 (bagian E) — Neraca Saldo ber-tanggal **Per tanggal** (`as_of`); klik baris akun → preset
 * `{tab: "ledger", code, end: tanggal neraca saldo}` (buku besar akun itu sampai tanggal itu). Mode Semua PT → petunjuk
 * "Pilih satu PT untuk menelusuri angka ini." (baris total tidak bisa diklik).
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "../../components/KNDatePicker";
import DateRangeFilter from "../../components/DateRangeFilter";
import EmptyState from "../../components/EmptyState";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import JournalDetailModal from "./JournalDetailModal";
import { TraceNotice, traceDecision } from "./traceLedger";
import useJournalActions from "./useJournalActions";

const fmtDate = (iso) => formatDate(iso);

// ─── NERACA SALDO TAB ────────────────────────────────────────────────────────
// 18 Nov — "per tanggal" bawaan = hari ini WIB (tanggal buku server). Dulu tanggal zona PERANGKAT: perangkat ber-zona
// UTC pukul 00.00–07.00 WIB membuka Neraca Saldo per KEMARIN (jurnal hari ini tidak ikut).
const todayLocal = () => todayWib();

export function TrialBalanceTab({ refreshKey, onError, onDrill, selectedEntity, initialAsOf = "" }) {
  const [tb, setTb] = useState(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [asOf, setAsOf] = useState(initialAsOf || todayLocal());
  const [notice, setNotice] = useState("");
  const drill = (code) => {
    const d = traceDecision({ code, range: { end: asOf }, selectedEntity });
    if (!d) return;
    if (d.notice) { setNotice(d.notice); return; }
    setNotice("");
    onDrill(d.preset);
  };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/gl/trial-balance`, { params: asOf ? { as_of: asOf } : {} });
      setTb(res.data || null);
      setFailed(false);
    } catch (e) {
      onError(apiErrorText(e, "Gagal memuat neraca saldo."));
      setTb(null);   // PK-16 (RP-04) — tidak ada angka dari permintaan sebelumnya
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, [onError, asOf]);

  useEffect(() => { load(); }, [load, refreshKey]);

  const rows = tb?.rows || [];
  return (
    <div data-testid="gl-trial">
      <ListToolbar testId="gl-trial-asof-bar" count={tb ? `${rows.length} akun` : ""}>
        <span className="text-fs-13 text-kn-text-2">Per tanggal</span>
        <KNDatePicker data-testid="gl-trial-asof" value={asOf} onChange={(v) => setAsOf(v || todayLocal())} clearable={false} className="w-[176px]" />
      </ListToolbar>
      <TraceNotice notice={notice} onDismiss={() => setNotice("")} testId="gl-trial-trace-notice" />
      {failed ? null : (
        <ResponsiveTable halaman={false} testId="gl-trial-table" rows={rows} rowKey="code" loading={loading} what="neraca saldo" onRowClick={(r) => drill(r.code)}
          rowTestId={(r) => `gl-trial-row-${r.code}`}
          empty={<EmptyState testId="gl-trial-empty" title="Belum ada saldo per tanggal ini." text="Saldo muncul sesudah ada jurnal terposting." />}
          columns={[
            { key: "code", header: "Kode", mobile: "subtitle", render: (r) => <b className="tabular-nums text-kn-action">{r.code}</b> },
            { key: "name", header: "Nama akun", mobile: "title", lebar: 380 },
            { key: "type_label", header: "Jenis" },
            { key: "debit_balance", header: "Debit", align: "right", render: (r) => (r.debit_balance > 0 ? formatCurrency(r.debit_balance) : "—") },
            { key: "credit_balance", header: "Kredit", align: "right", render: (r) => (r.credit_balance > 0 ? formatCurrency(r.credit_balance) : "—") },
          ]}
          footer={rows.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 px-3 py-2.5 text-fs-13">
              <span className={tb.balanced ? "text-kn-success-text" : "text-kn-danger-text"}>{tb.balanced ? "Seimbang" : "Tidak seimbang"}. Klik akun untuk melihat buku besarnya.</span>
              <span className="tabular-nums">Total debit <b data-testid="gl-trial-total-debit">{formatCurrency(tb.total_debit)}</b>
                <span className="mx-3" />Total kredit <b data-testid="gl-trial-total-credit">{formatCurrency(tb.total_credit)}</b></span>
            </div>
          )} />
      )}
    </div>
  );
}

// ─── BUKU BESAR TAB ──────────────────────────────────────────────────────────
export function LedgerTab({ accounts, refreshKey, code, setCode, onError, range = { start: "", end: "" }, setRange,
  entities = [], selectedEntity, sourceMeta, onChanged, onOpenDocument }) {
  const [ledger, setLedger] = useState(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [entry, setEntry] = useState(null);
  const [opening, setOpening] = useState("");
  const { voidEntry, reverseEntry, bolehBatal } = useJournalActions(() => { setEntry(null); onChanged?.(); });
  const start = range?.start || "";
  const end = range?.end || "";

  const postableOptions = useMemo(
    () => accounts.filter((a) => a.is_postable).map((a) => ({ value: a.code, label: `${a.code} — ${a.name}` })),
    [accounts]);

  const load = useCallback(async (c) => {
    if (!c) { setLedger(null); return; }
    setLoading(true);
    try {
      const params = {};
      if (start) params.start = start;
      if (end) params.as_of = end;
      const res = await axios.get(`${API}/gl/accounts/${c}/ledger`, { params });
      setLedger(res.data || null);
      setFailed(false);
    } catch (e) {
      onError(apiErrorText(e, "Gagal memuat buku besar."));
      setLedger(null);
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, [onError, start, end]);

  useEffect(() => { if (code) load(code); }, [code, load, refreshKey]);

  const openEntry = async (l) => {
    setOpening(l.entry_id);
    try {
      const res = await axios.get(`${API}/gl/journal/${l.entry_id}`);
      setEntry(res.data || null);
    } catch (e) {
      onError(apiErrorText(e, "Rincian jurnal gagal dimuat."));
    } finally { setOpening(""); }
  };

  // Dengan "Dari": urut tanggal lama → baru (baris pertama saldo awal); tanpa: terbaru dulu (seperti sebelumnya).
  const lines = useMemo(() => {
    const ls = ledger?.lines || [];
    return start ? [...ls].reverse() : ls;
  }, [ledger, start]);
  const hasOpening = Boolean(start && ledger && ledger.opening_balance !== undefined);
  // Saldo awal = baris pertama tabel (bukan mutasi: tidak bisa dibuka).
  const rows = [...(hasOpening ? [{ awal: true, date: start, description: "Saldo awal", running_balance: ledger.opening_balance }] : []), ...lines];

  return (
    <div data-testid="gl-ledger">
      <ListToolbar testId="gl-ledger-bilah" count={ledger ? (
        <span data-testid="gl-ledger-balance">
          {hasOpening && <>Saldo awal <b className="tabular-nums text-kn-text">{formatCurrency(ledger.opening_balance)}</b> · </>}
          Saldo akhir <b className="tabular-nums text-kn-text">{formatCurrency(ledger.balance)}</b>
        </span>
      ) : ""}>
        <KNSelect data-testid="gl-ledger-account" aria-label="Akun" className="field !w-[320px] max-w-full" value={code || ""} onValueChange={setCode}
          placeholder="Pilih akun" options={postableOptions} searchable />
        <DateRangeFilter start={start} end={end} onChange={(r) => setRange?.(r)} startTestId="gl-ledger-start" endTestId="gl-ledger-end" />
      </ListToolbar>
      {!code ? (
        <EmptyState testId="gl-ledger-prompt" title="Pilih akun dulu." text="Mutasi dan saldonya tampil sesudah akun dipilih." />
      ) : failed ? null : (
        <ResponsiveTable testId="gl-ledger-table" rows={rows} loading={loading} what="mutasi akun"
          rowKey={(l, i) => (l.awal ? "awal" : `${l.entry_id}-${i}`)} rowTestId={(l) => (l.awal ? "gl-ledger-opening" : `gl-ledger-row-${l.number}`)}
          rowClassName={(l) => (l.awal ? "bg-kn-neutral-soft font-bold" : opening === l.entry_id ? "opacity-60" : "")}
          onRowClick={(l) => { if (!l.awal && !opening) openEntry(l); }}
          empty={<EmptyState testId="gl-ledger-empty" title={start || end ? "Tidak ada mutasi pada rentang ini." : "Belum ada mutasi pada akun ini."} />}
          columns={[
            { key: "date", header: "Tanggal", mobile: "subtitle", render: (l) => fmtDate(l.date) },
            { key: "number", header: "Nomor jurnal", render: (l) => (l.awal ? "—" : <b className="text-kn-action">{l.number}</b>) },
            { key: "description", header: "Keterangan", mobile: "title", lebar: 400 },
            { key: "debit", header: "Debit", align: "right", render: (l) => (l.debit > 0 ? formatCurrency(l.debit) : "—") },
            { key: "credit", header: "Kredit", align: "right", render: (l) => (l.credit > 0 ? formatCurrency(l.credit) : "—") },
            { key: "running_balance", header: "Saldo", align: "right", mobile: "amount", render: (l) => <b>{formatCurrency(l.running_balance)}</b> },
          ]}
          footer={hasOpening && (ledger.lines || []).length === 0 && (
            <p className="px-3 py-3 text-center text-fs-13 text-kn-text-2" data-testid="gl-ledger-empty">Tidak ada mutasi pada rentang ini.</p>
          )} />
      )}
      {entry && <JournalDetailModal je={entry} sourceMeta={sourceMeta} entities={entities} selectedEntity={selectedEntity}
        onClose={() => setEntry(null)} onVoid={bolehBatal ? voidEntry : undefined} onReverse={bolehBatal ? reverseEntry : undefined} onOpenDocument={onOpenDocument} />}
    </div>
  );
}
