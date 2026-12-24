/**
 * FASE G-8 — BankReconciliationView: Rekonsiliasi Bank (parser multi-bank, skor
 * berbobot, split 1:N & N:1, aturan pembelajaran, titipan dana belum teridentifikasi).
 *
 * Akses: izin `cash` (admin/manager). Sumber data: /api/bank-reconciliation/*.
 * Layar ini TIDAK mengubah jurnal terposting; satu-satunya jalur yang menerbitkan
 * jurnal baru adalah TITIPAN DANA & alokasinya (karena di situ ada uang nyata).
 *
 * Fase 4 · R2 — L-02: kepala halaman (ikon + h2 langsung di latar) → `PageHeader`; tab & isi dalam `.section-card`.
 * L-01: tab buatan sendiri → `PageTabs` (`recon-tab-*` tetap); saringan status (tab bertingkat ke-3) →
 * `FilterChips` (`recon-filter-status-*` tetap); jumlah baris di posisi tetap (tidak melompat saat "Bersihkan filter"
 * muncul). L-03: panel impor yang diselipkan → pop-up `ReconImportPanel` (FormModal).
 * PK-21 — dibuka dari Rekening & Saldo dengan preset `{ bank_account_id }` → rekening itu terpilih. Lepas-cocok yang
 * dijawab 409 (baris baru saja dilepas/diubah proses lain) → pesan tampil sebagai galat biasa dan daftar dimuat ulang.
 * PM-T3 — kandidat = kas rekening ini saja (kas lama tanpa rekening hanya bila rekening ini satu-satunya PT untuk
 * jenisnya). Mutasi berkode bayar tanpa kwitansi → "Catat kwitansi dari mutasi ini" (izin `ar_receipt.create`):
 * form kwitansi terisi (pelanggan, pesanan, nominal, rekening mutasi, referensi); sesudah tersimpan mutasi ditautkan ke
 * kas kwitansi itu sehingga kwitansinya langsung "Terverifikasi bank".
 * MN-T3 — tombol itu kini "Catat sebagai kwitansi" di TIAP mutasi masuk belum cocok (satu form `ReceivePaymentModal`,
 * `bankLineId` → form yang menautkan); mutasi keluar → "Bayar pemasok" (`ReconPayablePicker` → `PaySupplierModal`).
 * F1 (kwitansi otomatis dari mutasi) — form itu kini menyimpan lewat SATU permintaan atomik (`receiptFromLine`); baris
 * berkode yang tidak cocok sempurna menampilkan alasan kartunya; kwitansi yang LAHIR dari mutasi (otomatis atau dicatat
 * dari mutasi, R8) berlencana dan bisa dibatalkan pemegang `ar_receipt.void` (+ `cash.create`): alasan wajib →
 * `voidLineReceipt` (lepas tautan + batal kwitansi, satu permintaan); peringatan pesanan yang sudah dilepas ke gudang
 * tampil menempel. Pesan "Cocokkan otomatis" & impor menyebut jumlah kwitansi otomatis dan yang perlu dicek.
 */
import KNDatePicker from "@/components/KNDatePicker";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Landmark, Loader2, RefreshCw, Upload, Wand2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";
import { KNSelect } from "../../components/KNSelect";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import PageTabs from "../../components/PageTabs";
import Button, { IconButton } from "../../components/Button";
import OkNotice from "../../components/OkNotice";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import { formatCurrency, formatDate } from "../../utils/formatters";
import ReconImportPanel from "./bank/ReconImportPanel";
import ReconLinesTable from "./bank/ReconLinesTable";
import ReconMatchModal from "./bank/ReconMatchModal";
import ReconHoldingPanel from "./bank/ReconHoldingPanel";
import CatatMutasiModal from "./bank/CatatMutasiModal";   // G3-E1 — catat dari mutasi (jenis → jurnal → tertaut)
import ReconPayablePicker from "./bank/ReconPayablePicker";   // G4 (I-3) — Catat dari mutasi › Tagihan biaya → Bayar pemasok
import DesktopOnlyNotice from "../../components/DesktopOnlyNotice";
import useIntentKey from "../../hooks/useIntentKey";
import useViewPreset from "../../hooks/useViewPreset";
import { moneyPost } from "../../utils/moneyRequest";
import ReceivePaymentModal from "./payments/ReceivePaymentModal";   // MN-T3 — satu form terima pembayaran
import { can } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { askConfirm, askReason } from "../../services/confirmService";
import { ALASAN_BATAL_MIN, ringkasF1, voidLineReceipt } from "./bank/bankLineReceiptApi";

const TABS = [
  { id: "lines", label: "Mutasi & Pencocokan" },
  { id: "holding", label: "Dana Titipan" },
];
const TEKS_BANTU = "Masukkan mutasi rekening koran bank apa pun, lalu cocokkan dengan transaksi kas di buku. Mencocokkan hanya menautkan "
  + "mutasi ke transaksi kas dan tidak mengubah jurnal. Jurnal baru terbit hanya bila Anda menitipkan dana, mengalokasikan titipan, atau "
  + "memakai Catat dari mutasi. Kartu mengikuti rentang tanggal yang dipilih.";

// Status baris mutasi (SSOT status ada di backend: unmatched|matched|ignored|holding).
const STATUS_FILTERS = [
  { value: "", label: "Semua status" },
  { value: "unmatched", label: "Perlu keputusan" },
  { value: "matched", label: "Tercocok" },
  { value: "holding", label: "Dititipkan" },
  { value: "ignored", label: "Diabaikan" },
];

/** M38 — asal mutasi rekening: unggahan pengguna (berkas/tempel, terakhir oleh siapa) atau data contoh/lama. */
function StatementSource({ st }) {
  if (!st || !Number(st.lines || 0)) return null;
  const src = st.sources || {};
  const user = Number(st.user_lines || 0);
  const other = Number(st.lines || 0) - user;
  const last = st.last_import;
  const tgl = (iso) => formatDate(iso);
  return (
    <span className={user ? "" : "text-kn-warning-text"} data-testid="recon-statement-source">
      {user > 0 && last
        ? `Impor terakhir: ${last.source === "berkas" ? (last.file || "berkas") : "tempel baris"}${last.by ? ` oleh ${last.by}` : ""}${last.at ? `, ${tgl(last.at)}` : ""}`
        : null}
      {other > 0 && (
        <span data-testid="recon-statement-source-other">
          {user > 0 && last ? " · " : ""}
          {Number(src.contoh || 0) > 0 || (!user && !st.ever_user_import)
            ? `${other} baris data contoh — bukan unggahan Anda`
            : `${other} baris tanpa catatan asal (impor lama)`}
        </span>
      )}
    </span>
  );
}

export default function BankReconciliationView({ user = null }) {
  const [accounts, setAccounts] = useState([]);
  // PM-T3 — kwitansi dari mutasi berkode bayar: { line, hit }.
  const [receiptFor, setReceiptFor] = useState(null);
  const { canWrite, writeBlockHint } = useEntityScope();
  const canRecordReceipt = can(user?.permissions || {}, "ar_receipt", "create");
  // Uji peran kustom 18 Nov (agen A) — impor, cocokkan, lepas, abaikan, titipkan, biaya/bunga bank = `cash.create`
  // (routers/bank_reconciliation.py). Dulu tampil untuk pemegang lihat saja lalu 403. Tanpa data izin (uji lama) = boleh;
  // server tetap menegakkan (pola ChartOfAccounts `bolehUbah`).
  const canEditCash = !user?.permissions || can(user.permissions, "cash", "create");
  // F1 §5.6 — batal kwitansi dari mutasi = aturan batal kwitansi yang ada (`ar_receipt.void`) + `cash.create` (server).
  const canVoidLineReceipt = canEditCash && can(user?.permissions || {}, "ar_receipt", "void");
  const voidIntent = useIntentKey("brvoidrc");
  // G3-E1 (RB-1) — "Catat dari mutasi": tombol bagi pemegang salah satu izin pencatat (`bank_line.post` untuk biaya,
  // bunga, prive; `cash.create` untuk dokumen Pindah Dana/Setor pajak/setoran gaji — server memeriksa izin per jenis).
  const permsUser = user?.permissions || {};
  const canCatat = !user?.permissions || can(permsUser, "bank_line", "post") || can(permsUser, "cash", "create");
  const canBookLine = !user?.permissions || can(permsUser, "bank_line", "post");
  const canApproveLine = can(permsUser, "bank_line", "approve");
  const [catatFor, setCatatFor] = useState(null);
  const [bayarFor, setBayarFor] = useState(null);   // G4 (I-3) — { line, ledger }: pemilih Bayar pemasok dari Catat dari mutasi
  const [warn, setWarn] = useState("");   // peringatan sesudah batal (pesanan sudah dilepas ke gudang) — menempel
  const [acctId, setAcctId] = useState("");
  useViewPreset("bank-reconciliation", (p) => { if (p?.bank_account_id) setAcctId(p.bank_account_id); });   // PK-21
  const [tab, setTab] = useState("lines");
  const [lines, setLines] = useState([]);
  const [summary, setSummary] = useState(null);
  const [holding, setHolding] = useState(null);
  const [rules, setRules] = useState([]);
  const [formats, setFormats] = useState([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  // PK-12 — aksi baris mutasi ber-Idempotency-Key, satu kunci per jenis aksi (biaya/bunga bank, titipan, cocokkan, …).
  const lineIntents = {
    match: useIntentKey("brmatch"), unmatch: useIntentKey("brunmatch"), ignore: useIntentKey("brignore"),
    unignore: useIntentKey("brunignore"), holding: useIntentKey("brhold"), "book-charge": useIntentKey("brcharge"),
    "holding/cancel": useIntentKey("brholdc"), other: useIntentKey("brline"),
  };
  const [msg, setMsg] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [matchFor, setMatchFor] = useState(null);
  // Penutupan FASE G-8 — rekening koran nyata bisa ratusan baris per bulan. Backend sudah
  // menerima filter status & periode sejak awal, tetapi layar belum memakainya sehingga
  // pengguna harus memindai semuanya dengan mata. Filter ini juga dipakai ringkasan supaya
  // angka kartu selalu bercerita tentang periode yang sedang dilihat.
  const [fStatus, setFStatus] = useState("");
  const [cari, setCari] = useState("");
  const [fStart, setFStart] = useState("");
  const [fEnd, setFEnd] = useState("");

  // Uji adversarial 18 Nov (O8): timer pesan sebelumnya dulu menghapus pesan berikutnya — kini satu timer, 8 detik.
  const msgTimer = useRef(null);
  const notify = (m) => {
    setMsg(m);
    if (msgTimer.current) clearTimeout(msgTimer.current);
    msgTimer.current = setTimeout(() => setMsg(""), 8000);
  };
  // KN-G9-ERR-SILENT — semua penolakan backend dinormalkan ke KALIMAT sebelum
  // ditampilkan, supaya tidak ada objek axios mentah yang masuk ke <ErrorNotice>.
  const fail = (e) => setErr(apiErrorText(e));

  const loadAccounts = useCallback(async () => {
    try {
      const r = await axios.get(`${API}/bank-accounts`);
      const list = Array.isArray(r.data) ? r.data : (r.data?.items || []);
      setAccounts(list);
      setAcctId((cur) => cur || (list[0]?.id ?? ""));
    } catch (e) { fail(e); }
  }, []);

  const loadData = useCallback(async () => {
    if (!acctId) return;
    setLoading(true); setErr("");
    try {
      const period = { ...(fStart ? { start: fStart } : {}), ...(fEnd ? { end: fEnd } : {}) };
      const [ln, sm, hd, rl, fm] = await Promise.all([
        axios.get(`${API}/bank-reconciliation/lines`,
          { params: { bank_account_id: acctId, ...period,
            ...(fStatus ? { status: fStatus } : {}) } }),
        axios.get(`${API}/bank-reconciliation/summary`,
          { params: { bank_account_id: acctId, ...period } }),
        axios.get(`${API}/bank-reconciliation/holding`, { params: { bank_account_id: acctId } }),
        axios.get(`${API}/bank-reconciliation/rules`, { params: { bank_account_id: acctId } }),
        axios.get(`${API}/bank-reconciliation/formats`),
      ]);
      setLines(Array.isArray(ln.data) ? ln.data : []);
      setSummary(sm.data);
      setHolding(hd.data);
      setRules(Array.isArray(rl.data) ? rl.data : []);
      setFormats(Array.isArray(fm.data) ? fm.data : []);
    } catch (e) { fail(e); }
    finally { setLoading(false); }
  }, [acctId, fStatus, fStart, fEnd]);

  useEffect(() => { loadAccounts(); }, [loadAccounts]);
  useEffect(() => { loadData(); }, [loadData]);

  async function doAutoMatch() {
    // M38 (pemilik 16 Nov) — mutasi yang tidak pernah diunggah pengguna (data contoh/lama) tidak dicocokkan diam-diam.
    const st = summary?.statement || {};
    if (Number(st.lines || 0) > 0 && !Number(st.user_lines || 0) && !st.ever_user_import) {
      const ok = await askConfirm({
        title: "Mutasi ini bukan unggahan Anda",
        message: "Belum pernah ada mutasi bank yang diunggah ke rekening ini — baris yang tampil adalah data contoh/lama. "
          + "Pencocokan sungguhan butuh mutasi dari rekening koran (Impor mutasi bank). Tetap cocokkan baris contoh ini?",
        confirmLabel: "Tetap cocokkan", testId: "recon-auto-match-sample-confirm",
      });
      if (!ok) return;
    }
    setBusy("auto"); setErr("");
    try {
      const r = await axios.post(`${API}/bank-reconciliation/auto-match`,
        { bank_account_id: acctId });
      const d = r.data || {};
      notify(`Pencocokan otomatis: ${d.matched} tertaut (skor ≥ ${d.auto_min}), `
        + `${d.suggested} usulan (skor ≥ ${d.suggest_min}), ${d.unmatched_lines} baris tersisa.${ringkasF1(d)}`);
      await loadData();
    } catch (e) { fail(e); } finally { setBusy(""); }
  }

  async function lineAction(lineId, action, body, successMsg) {
    setBusy(lineId + action); setErr("");
    try {
      const b = body || {};
      const intent = lineIntents[action] || lineIntents.other;
      const r = await intent.send({ id: lineId, aksi: action, ...b },
        (k) => moneyPost(`${API}/bank-reconciliation/lines/${lineId}/${action}`, b, k));
      // G3-E1 (tinjauan putaran 1, Minor 3) — pesan bisa bergantung jawaban server (mis. biaya bank di atas batas =
      // "diajukan", bukan "dibukukan").
      notify((typeof successMsg === "function" ? successMsg(r?.data || {}) : successMsg) || "Perubahan tersimpan.");
      setMatchFor(null);
      await loadData();
      return true;
    } catch (e) {
      // PK-21 — keadaan baris berubah di server (mis. lepas-cocok kalah klaim): muat ulang dulu, lalu tampilkan pesannya.
      if (e?.response?.status === 409) await loadData();
      fail(e);
      return false;
    } finally { setBusy(""); }
  }

  /** F1 §5.6 — "Batalkan kwitansi dari mutasi": alasan wajib → lepas tautan + batal kwitansi (satu permintaan). */
  async function voidReceipt(line) {
    const no = (line.matched_txns || []).map((t) => t.number).filter(Boolean).join(", ");
    const reason = await askReason({
      title: "Batalkan kwitansi dari mutasi ini?", danger: true, reasonLabel: "Alasan membatalkan",
      message: `Kwitansi yang lahir dari mutasi ${formatDate(line.stmt_date)} ${formatCurrency(line.amount)}`
        + `${no ? ` (kas ${no})` : ""} dibatalkan dan tautannya dilepas; mutasi kembali "Perlu keputusan" dan tidak `
        + "diproses otomatis lagi. Bila pesanannya sudah dilepas ke gudang, barang tidak ditahan otomatis.",
      reasonMinLength: ALASAN_BATAL_MIN, confirmLabel: "Batalkan kwitansi", testId: "recon-f1-void-reason",
    });
    if (reason === null) return false;
    setBusy(line.id + "void-receipt"); setErr(""); setWarn("");
    try {
      const out = await voidIntent.send({ id: line.id, reason }, (k) => voidLineReceipt(line.id, reason, k));
      notify(`Kwitansi ${out?.receipt?.number || ""} dibatalkan; mutasi kembali perlu keputusan.`);
      if (out?.peringatan) setWarn(out.peringatan);
      await loadData();
      return true;
    } catch (e) {
      if (e?.response?.status === 409) await loadData();
      fail(e);
      return false;
    } finally { setBusy(""); }
  }

  const suggestedRules = useMemo(
    () => rules.filter((r) => r.status === "suggested").length, [rules]);
  // UAT 24 Okt (audit UI tahap 2) — G1-18: akun nonaktif dulu tercampur tanpa tanda (dua "TEST_Bank Updated" kembar).
  // Aktif dulu, nonaktif diberi label & ditaruh paling bawah; nomor rekening membedakan nama kembar.
  const acctOptions = useMemo(
    () => [...accounts]
      .sort((a, b) => Number(a.is_active === false) - Number(b.is_active === false))
      .map((a) => ({
        value: a.id,
        label: [a.name || a.bank_name || a.id, a.account_number].filter(Boolean).join(" · ")
          + (a.is_active === false ? " (nonaktif)" : ""),
      })),
    [accounts]);
  const filterOn = !!(fStatus || fStart || fEnd);
  const bersihkan = () => { setFStatus(""); setFStart(""); setFEnd(""); setCari(""); };
  const kartuStatus = (k) => ({ active: tab === "lines" && fStatus === k, onClick: () => { setTab("lines"); setFStatus(fStatus === k ? "" : k); } });
  // Audit UI 24 Okt (062): sebelum ada mutasi diimpor, "Selisih rekening vs buku" dulu
  // menampilkan −(seluruh saldo buku) berwarna merah — menyesatkan. Tanpa mutasi rekening,
  // selisih belum bisa dihitung → tampil "—" netral dengan petunjuk impor.
  const noStatement = !!summary && !Number(summary.statement?.lines || 0);

  return (
    <div className="view-container" data-testid="bank-reconciliation-view">
      {/* Fase 3 · P4 (L-04 kelas C) — rekonsiliasi = pekerjaan akuntansi: pemberitahuan desktop di HP. */}
      <DesktopOnlyNotice testId="recon-desktop-notice" what="Rekonsiliasi Bank" />
      <PageHeader icon={Landmark} title="Rekonsiliasi Bank" testId="recon-head" help={TEKS_BANTU} />

      {err && <ErrorNotice message={err} onRetry={loadData} onDismiss={() => setErr("")}
        testId="recon-error" />}
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="recon-notice" />
      {warn && (
        <div className="notice-bar warning !mb-0 flex items-start gap-2" data-testid="recon-f1-warning" role="alert">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 flex-1 break-words">{warn}</span>
          <button type="button" className="link-button shrink-0" data-testid="recon-f1-warning-close"
            onClick={() => setWarn("")}>Tutup</button>
        </div>
      )}

      {/* Kartu hitungan = saringan cepat daftar mutasi (klik lagi = semua). Mutasi & buku bersih ditulis satu baris di bawahnya. */}
      {summary && (<>
        <MetricRow testId="recon-summary" items={[
          { label: "Perlu keputusan", value: <span data-testid="recon-unmatched">{summary.unmatched_lines}</span>, tone: summary.unmatched_lines ? "var(--kn-warning-text)" : undefined,
            hint: `${summary.suggested || 0} punya usulan`, testId: "recon-card-unmatched", ...kartuStatus("unmatched") },
          { label: "Tercocok", value: <span data-testid="recon-matched">{summary.matched}</span>, testId: "recon-card-matched", ...kartuStatus("matched") },
          { label: "Dana titipan", value: <span data-testid="recon-holding-balance">{formatCurrency(summary.holding?.balance || 0)}</span>,
            hint: `${summary.holding?.count || 0} baris${summary.holding?.needs_action ? `, ${summary.holding.needs_action} perlu tindakan` : ""}`,
            testId: "recon-card-holding", active: tab === "holding", onClick: () => setTab(tab === "holding" ? "lines" : "holding") },
          { label: "Selisih rekening dan buku", value: <span data-testid="recon-difference">{noStatement ? "—" : formatCurrency(summary.difference)}</span>,
            tone: noStatement ? undefined : Math.abs(summary.difference) < 0.5 ? "var(--kn-success-text)" : "var(--kn-danger-text)",
            hint: noStatement ? <span data-testid="recon-difference-hint">dihitung setelah mutasi rekening diimpor</span>
              : summary.fully_reconciled ? "terekonsiliasi penuh" : undefined },
        ]} />
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-fs-13 text-kn-text-2" data-testid="recon-basis">
          <span>Mutasi bank bersih <b className="tabular-nums text-kn-text">{noStatement ? "—" : formatCurrency(summary.statement.net)}</b>
            {noStatement ? ", belum ada mutasi diimpor" : `, ${summary.statement.lines} baris`}</span>
          {/* K-02 (26 Okt) — kolam "buku" di sini ikut memuat transaksi kas TANPA rekening berjenis kas sama, jadi bisa lebih banyak
              dari jumlah transaksi di Rekening & Saldo. Disebut terang. */}
          <span data-testid="recon-unmatched-book">Buku bersih <b className="tabular-nums text-kn-text">{formatCurrency(summary.book.net)}</b>,{" "}
            {summary.unmatched_book_txns} transaksi belum tertaut
            {summary.book_includes_unlinked ? " · termasuk kas lama tanpa rekening (rekening tunggal PT ini)" : ""}</span>
          <StatementSource st={summary.statement} />
        </p>
      </>)}

      <div className="flex flex-wrap items-end justify-between gap-2">
        <PageTabs testId="recon-tabs" ariaLabel="Rekonsiliasi bank" className="min-w-0" value={tab} onChange={setTab}
          tabs={TABS.map((t) => ({
            key: t.id, label: t.label, testId: `recon-tab-${t.id}`,
            count: t.id === "holding" && holding?.needs_action ? holding.needs_action : undefined,
          }))} />
        <p className="text-fs-13 text-kn-text-2" data-testid="recon-rules-moved">
          <a className="font-semibold text-kn-action underline" href="?view=bank-recon-rules" data-testid="recon-rules-link">Aturan & format bank</a>
          {suggestedRules ? ` ${suggestedRules} usulan menunggu` : ""}
        </p>
      </div>

      <ListToolbar testId="recon-filter-bar" count={tab !== "lines" ? "" : loading ? "Memuat…" : `${lines.length} mutasi`} actions={(<>
        <IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="recon-refresh" onClick={loadData} />
        {/* Fase 4 · R2 (L-03) — impor = pop-up. */}
        {canEditCash && tab === "lines" && <Button icon={Upload} testId="recon-import-toggle" onClick={() => setShowImport(true)}>Impor mutasi bank</Button>}
        {/* M38 (pemilik 16 Nov) — pencocokan butuh mutasi bank; tanpa itu tombol nonaktif + alasan. */}
        {canEditCash && tab === "lines" && (
          <Button jenis="utama" icon={Wand2} testId="recon-auto-match" disabled={busy === "auto" || !acctId || noStatement} sibuk={busy === "auto"} onClick={doAutoMatch}
            title={noStatement ? "Impor mutasi bank dulu — pencocokan membandingkan mutasi bank dengan catatan kas." : undefined}
            aria-describedby={noStatement ? "recon-auto-match-reason" : undefined}>Cocokkan otomatis</Button>)}
      </>)}>
        <div className="w-full sm:w-[250px]">
          <KNSelect data-testid="recon-account-select" value={acctId} aria-label="Rekening"
            onValueChange={setAcctId} options={acctOptions} placeholder="Pilih rekening" />
        </div>
        {tab === "lines" && (<>
          <SearchInput testId="recon-lines-search" placeholder="Cari keterangan, pihak, atau nominal" value={cari} onChange={setCari} />
          <FilterSelect ariaLabel="Status mutasi" testId="recon-filter-status"
            value={fStatus || "all"} onChange={(k) => setFStatus(k === "all" ? "" : k)}
            options={STATUS_FILTERS.map((o) => ({ key: o.value || "all", label: o.label }))} />
          <KNDatePicker data-testid="recon-filter-start" placeholder="Dari tanggal" value={fStart} onChange={setFStart} />
          <KNDatePicker data-testid="recon-filter-end" placeholder="Sampai tanggal" min={fStart} value={fEnd} onChange={setFEnd} />
          {filterOn && <Button jenis="teks" testId="recon-filter-clear" onClick={bersihkan}>Bersihkan</Button>}
        </>)}
      </ListToolbar>
      {canEditCash && noStatement && (
        <p id="recon-auto-match-reason" className="text-fs-13 text-kn-text-2" data-testid="recon-auto-match-reason">Impor mutasi bank dulu.</p>
      )}

      {tab === "lines" && (
        <ReconLinesTable lines={lines} busy={busy} onAction={lineAction} cari={cari} loading={loading} disaring={filterOn} onReset={bersihkan}
          onOpenMatch={(l) => setMatchFor(l)} onReload={loadData} onError={fail}
          onNotify={notify} onRecordReceipt={canRecordReceipt ? (line, hit) => setReceiptFor({ line, hit }) : null}
          onVoidReceipt={canVoidLineReceipt ? voidReceipt : null}
          onCatat={canCatat ? (l) => setCatatFor(l) : null} canBook={canBookLine} canApprove={canApproveLine}
          userId={user?.id || ""}
          recordBlockReason={canWrite ? "" : writeBlockHint} perms={user?.permissions || {}} canEdit={canEditCash} />
      )}

          {tab === "holding" && (
            <ReconHoldingPanel holding={holding} busy={busy} canEdit={canEditCash}
              onAction={lineAction} onReload={loadData} onError={fail} onNotify={notify} />
          )}

      {showImport && (
        <ReconImportPanel accountId={acctId} formats={formats} onClose={() => setShowImport(false)}
          onDone={async (info) => { setShowImport(false); notify(info); await loadData(); }} />
      )}

      {receiptFor && (
        /* MN-T3 — "Catat sebagai kwitansi": satu form Terima pembayaran dengan `bankLineId`. F1 — form menyimpan lewat SATU
           permintaan atomik (kwitansi + tautan mutasi → terverifikasi bank). Tanpa kode bayar → langkah Pilih pelanggan. */
        <ReceivePaymentModal customerId={receiptFor.hit?.customer_id || ""} customerName={receiptFor.hit?.customer_name || ""}
          preselectOrderId={receiptFor.hit?.order_id} testId="recon-receipt-modal" bankLineId={receiptFor.line.id}
          amountHint={receiptFor.line.amount}
          preset={{ accountId: receiptFor.line.bank_account_id, reference: receiptFor.line.ref || receiptFor.hit?.code || "",
            date: receiptFor.line.stmt_date, reason: receiptFor.line.f1?.status === "kartu" ? receiptFor.line.f1?.alasan || "" : "" }}
          onClose={() => setReceiptFor(null)} onError={() => {}}
          onDone={async (pesan) => { setReceiptFor(null); notify(pesan); await loadData(); }} />
      )}

      {catatFor && (
        <CatatMutasiModal line={catatFor} onClose={() => setCatatFor(null)} onError={() => {}}
          onDone={async (m) => { setCatatFor(null); notify(m); await loadData(); }}
          onBayarPemasok={(l, ledger) => { setCatatFor(null); setBayarFor({ line: { ...catatFor, ...l }, ledger }); }} />
      )}

      {bayarFor && (
        /* Perbaikan G4 (I-3) — "Catat dari mutasi › Tagihan biaya": pilih tagihan biaya PT mutasi lalu satu form Bayar
           pemasok ber-`bankLineId` (kas lahir + baris tertaut). */
        <ReconPayablePicker line={bayarFor.line} ledger={bayarFor.ledger} perms={permsUser} onError={fail}
          onClose={() => setBayarFor(null)}
          onDone={async (m) => { setBayarFor(null); notify(m); await loadData(); }} />
      )}

      {matchFor && (
        <ReconMatchModal line={matchFor} onClose={() => setMatchFor(null)}
          onDone={async (m) => { setMatchFor(null); notify(m); await loadData(); }}
          onError={fail} />
      )}

    </div>
  );
}
