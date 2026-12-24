/**
 * FASE G-9 — FinanceCasesView: **Pusat Kasus Keuangan** (Finance Exception Desk).
 *
 * Satu layar untuk uang yang "nyangkut": antrean kasus + ringkasan + wizard playbook.
 * Prinsip layar ini:
 *   · MENUNTUN — urutan antrean & kalimat playbook datang dari backend, bukan tebakan UI;
 *   · JUJUR — setiap penyelesaian menampilkan dokumen turunan yang benar-benar lahir;
 *   · TIDAK MEMAKSA — kasus tanpa alasan/bukti/persetujuan ditolak berikut arahannya.
 *
 * Akses: izin `finance_case` (admin/manager penuh; sales hanya melapor & memantau).
 *
 * G7-L4 — satu bilah saringan (cari · jenis · status · terlambat), empat kartu angka yang menyaring daftar, tabel selebar
 * layar; rincian kasus selalu jendela (dulu panel kanan yang kosong selama belum ada yang dipilih).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Briefcase, Plus, ScanSearch, AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import ErrorNotice from "../../../components/ErrorNotice";
import Button, { IconButton } from "../../../components/Button";
import DetailModal from "../../../components/DetailModal";
import FilterSelect from "../../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import SearchInput from "../../../components/SearchInput";
import { PageHeader } from "../../../components/ListPageParts";
import { formatCurrency } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm } from "../../../services/confirmService";
import CaseInboxTable from "./CaseInboxTable";
import CaseDetailPanel from "./CaseDetailPanel";
import CasePlaybookWizard from "./CasePlaybookWizard";
import CaseCreateModal from "./CaseCreateModal";
import { STATUS_FILTERS, humanAge } from "./caseApi";
import { caseNumberFromText } from "./caseDeepLink";
import { can } from "../../../config/roles";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";

export default function FinanceCasesView({ currentUser, selectedEntity, entities = [],
  focusCase = null, onFocusCaseConsumed }) {
  const [cases, setCases] = useState([]);
  const [stats, setStats] = useState(null);
  const [playbooks, setPlaybooks] = useState([]);
  const [reasons, setReasons] = useState([]);
  const [policy, setPolicy] = useState(null);
  const [customers, setCustomers] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [active, setActive] = useState(null);
  const [wizard, setWizard] = useState(null);
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [msgKind, setMsgKind] = useState("success");
  const [fStatus, setFStatus] = useState("");
  const [fType, setFType] = useState("");
  const [fOverdue, setFOverdue] = useState(false);
  const [cari, setCari] = useState("");
  const scanIntent = useIntentKey("fc-pindai");   // PK-12 — satu niat pindai = satu Idempotency-Key
  const canResolve = can(currentUser?.permissions, "finance_case", "resolve");
  // Uji peran kustom 18 Nov (agen A) — [Kasus baru] & [Pindai temuan] = `finance_case.create` di server; daftar pelanggan,
  // rekening, dan pemasok hanya dimuat bila izinnya dipegang (dulu satu 403 `/customers` mengosongkan playbook, alasan,
  // dan kebijakan sekaligus → layar Kasus rusak untuk peran kustom tanpa modul Pelanggan). Tanpa data izin = boleh.
  const perms = currentUser?.permissions;
  const boleh = (res, act) => !perms || can(perms, res, act);
  const canCreate = boleh("finance_case", "create");

  const notify = (m, kind = "success") => {
    setMsg(m); setMsgKind(kind);
    setTimeout(() => setMsg(""), kind === "warning" ? 12000 : 6000);
  };
  /**
   * KN-G9-ERR-SILENT — penolakan backend WAJIB terbaca pengguna.
   * Semua error dinormalkan ke KALIMAT di sini, supaya tidak ada lagi objek axios
   * mentah yang masuk ke `<ErrorNotice message>` (lihat utils/apiError.js).
   */
  const fail = useCallback((e) => setErr(apiErrorText(e)), []);

  const loadRefs = useCallback(async () => {
    const ok = (res, act) => !perms || can(perms, res, act);
    try {
      const kosong = Promise.resolve({ data: [] });
      const [pb, rs, pol, cust, acc] = await Promise.all([
        axios.get(`${API}/finance-cases/playbooks`),
        axios.get(`${API}/finance-cases/reasons`),
        axios.get(`${API}/finance-cases/policy`),
        ok("customer", "view") ? axios.get(`${API}/customers`).catch(() => ({ data: [] })) : kosong,
        ok("cash", "view") ? axios.get(`${API}/bank-accounts`).catch(() => ({ data: [] })) : kosong,
      ]);
      setPlaybooks(Array.isArray(pb.data) ? pb.data : []);
      setReasons(Array.isArray(rs.data) ? rs.data : []);
      setPolicy(pol.data || null);
      const list = (d) => (Array.isArray(d) ? d : (d?.items || []));
      setCustomers(list(cust.data));
      setAccounts(list(acc.data));
    } catch (e) { fail(e); }
    /**
     * AUDIT PERAN (2026-08-15) — SATU daftar opsional tidak boleh mematikan layar.
     * Daftar supplier hanya dipakai pemilih lawan-transaksi untuk kasus bertipe
     * supplier. Dulu ia ikut di dalam `Promise.all` di atas, sehingga SATU 403
     * (peran `finance` belum punya `supplier.view` waktu itu) menggagalkan seluruh
     * blok: playbook, alasan, kebijakan, pelanggan, DAN rekening ikut kosong, lalu
     * layar utama Kasus Keuangan — menu resmi peran ini — disambut bilah merah.
     * Izinnya sekarang sudah diberikan (permissions_config.py), dan pemisahan ini
     * memastikan kelas cacat itu tak bisa lahir lagi dari daftar opsional lain.
     */
    if (!ok("supplier", "view")) { setSuppliers([]); return; }
    try {
      const sup = await axios.get(`${API}/suppliers`);
      setSuppliers(Array.isArray(sup.data) ? sup.data : (sup.data?.items || []));
    } catch { setSuppliers([]); }
  }, [fail, perms]);

  const loadData = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const [ls, st] = await Promise.all([
        axios.get(`${API}/finance-cases`, {
          params: {
            ...(fStatus ? { status: fStatus } : {}),
            ...(fType ? { case_type: fType } : {}),
            ...(fOverdue ? { overdue_only: true } : {}),
          },
        }),
        axios.get(`${API}/finance-cases/stats`),
      ]);
      const rows = Array.isArray(ls.data) ? ls.data : [];
      setCases(rows);
      setStats(st.data || null);
      setActive((cur) => (cur ? rows.find((r) => r.id === cur.id) || cur : null));
    } catch (e) { fail(e); } finally { setLoading(false); }
  }, [fStatus, fType, fOverdue, fail]);

  const bersihkan = () => { setFStatus(""); setFType(""); setFOverdue(false); setCari(""); };

  useEffect(() => { loadRefs(); }, [loadRefs, selectedEntity]);
  useEffect(() => { loadData(); }, [loadData, selectedEntity]);

  /**
   * US8 — deep-link dari **Rekonsiliasi Bank → Dana Titipan**. Petugas menekan
   * "Buka kasus" di layar titipan, lalu MENDARAT langsung pada kasusnya di sini
   * (tidak disuruh mencari menunya sendiri).
   *
   * KENAPA MENGAMBIL ULANG DARI SERVER, bukan mencari di `cases` yang sedang tampil:
   * daftar bisa (a) belum selesai dimuat saat deep-link tiba — dulu ini membuat layar
   * salah berkata "kasus tidak ada di daftar ini" padahal barisnya terpampang; atau
   * (b) tersaring/terpotong halaman. Mengambil `GET /finance-cases/{id}` (atau
   * mencocokkan nomor lewat daftar tanpa filter) membuat hasilnya PASTI, bukan lomba
   * waktu antar-render.
   */
  useEffect(() => {
    if (!focusCase?.nonce) return;
    const { caseId, number, note, noteKind } = focusCase;
    if (!caseId && !number) { onFocusCaseConsumed?.(); return; }
    let alive = true;
    (async () => {
      try {
        let hit = null;
        if (caseId) {
          const r = await axios.get(`${API}/finance-cases/${caseId}`);
          hit = r.data || null;
        } else {
          const r = await axios.get(`${API}/finance-cases`);
          hit = (Array.isArray(r.data) ? r.data : []).find((c) => c.number === number) || null;
        }
        if (!alive) return;
        if (hit) {
          // Filter dibersihkan supaya kasus tujuan tidak tersaring keluar dari tabel.
          bersihkan();
          setActive(hit);
          setErr("");
          notify(note || `Kasus ${hit.number} dibuka — lanjutkan dari jendela ini.`,
            noteKind || "success");
        } else {
          setErr(`Kasus ${number || "yang diminta"} tidak bisa dibuka — mungkin milik PT `
            + `lain atau sudah dihapus.`);
        }
      } catch (e) {
        if (alive) fail(e);
      } finally {
        if (alive) onFocusCaseConsumed?.();
      }
    })();
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusCase?.nonce]);

  async function runScan() {
    // G1-16 — pemindaian membuat kasus baru & menaikkan kasus lama ke atasan → konfirmasi dulu.
    if (!(await askConfirm({
      title: "Pindai temuan sekarang?",
      message: "Sistem membuat kasus baru dari titipan dana & dugaan bayar dobel, dan menaikkan kasus yang "
        + "melewati batas ke atasan. Kasus yang sudah ada tidak digandakan.",
      confirmLabel: "Pindai",
    }))) return;
    setBusy("scan"); setErr("");
    try {
      const r = await scanIntent.send({ aksi: "scan" }, (k) => moneyPost(`${API}/finance-cases/scan`, {}, k));
      const d = r.data || {};
      notify(d.enabled === false
        ? d.note
        : `Pemindaian selesai: ${d.holding_cases} kasus dari titipan dana, `
          + `${d.duplicate_cases} kasus dugaan bayar dobel, ${d.escalated} dinaikkan ke atasan `
          + `(${d.skipped} dilewati karena sudah ada kasusnya).`);
      await loadData();
    } catch (e) { fail(e); } finally { setBusy(""); }
  }

  // Satu saringan jenis: daftar jenis baku + hitungan "belum selesai / semua" dari ringkasan server.
  const typeOptions = useMemo(() => {
    const hitung = Object.fromEntries((stats?.by_type || []).map((t) => [t.case_type, t]));
    const kode = [...new Set([...playbooks.map((p) => p.code), ...Object.keys(hitung)])];
    return kode.map((k) => {
      const t = hitung[k];
      const label = t?.label || playbooks.find((p) => p.code === k)?.label || k;
      return { key: k, testId: `case-chip-${k}`, label: t ? `${label} (${t.open} terbuka dari ${t.total})` : label };
    });
  }, [playbooks, stats]);
  const kata = cari.trim().toLowerCase();
  const tampil = useMemo(() => (kata ? cases.filter((c) => [c.number, c.case_type_label, c.title, c.assignee, c.source?.label,
    c.customer_name, c.supplier_name].filter(Boolean).join(" ").toLowerCase().includes(kata)) : cases), [cases, kata]);
  const filterOn = !!(fStatus || fType || fOverdue || kata);
  const terbuka = (stats?.open || 0) + (stats?.in_progress || 0);
  // Kartu = saringan cepat: ditekan lagi = kembali ke semua.
  const kartu = (status, telat = false) => ({ active: fOverdue === telat && fStatus === status,
    onClick: () => { const sama = fOverdue === telat && fStatus === status; setFStatus(sama ? "" : status); setFOverdue(!sama && telat); } });
  const detailProps = active ? {
    caseData: active, reasons, canResolve,
    onClose: () => setActive(null),
    onChanged: async (updated) => { setActive(updated); await loadData(); },
    onOpenWizard: (c) => setWizard(c),
    onError: fail, onNotify: notify,
  } : null;

  return (
    <div className="view-container" data-testid="finance-cases-view">
      <PageHeader icon={Briefcase} title="Pusat Kasus Keuangan" testId="case-head"
        subtitle="Uang yang tersangkut: salah transfer, bayar dobel, giro ditolak, dana tak dikenal."
        actions={(
          <>
            {canCreate && <Button icon={ScanSearch} sibuk={busy === "scan"} testId="case-scan" onClick={runScan}>Pindai temuan</Button>}
            {canCreate && <Button jenis="utama" icon={Plus} testId="case-new" onClick={() => setCreating(true)}>Kasus baru</Button>}
          </>
        )} />

      {err && <ErrorNotice message={err} onRetry={loadData} onDismiss={() => setErr("")}
        onAction={caseNumberFromText(err)
          ? () => {
            const n = caseNumberFromText(err);
            const hit = cases.find((c) => c.number === n);
            setErr("");
            if (hit) { setActive(hit); } else { bersihkan(); }
          }
          : undefined}
        actionLabel={caseNumberFromText(err) ? `Buka ${caseNumberFromText(err)}` : ""}
        testId="case-error" />}
      {msg && (
        <div className={`notice-bar ${msgKind} !mb-0`} data-testid="case-notice">
          {msgKind === "warning" ? <AlertTriangle size={14} /> : <CheckCircle2 size={14} />}
          {" "}{msg}
        </div>
      )}

      {stats && (
        <MetricRow testId="case-stats" items={[
          { label: "Kasus baru", value: stats.open, hint: `${stats.in_progress} sedang ditangani`, testId: "case-stat-open", ...kartu("open") },
          { label: "Lewat batas waktu", value: stats.overdue, tone: "var(--kn-danger-text)", testId: "case-stat-overdue",
            hint: stats.overdue ? "perlu tindakan hari ini" : "semua masih dalam batas waktu", ...kartu("", true) },
          { label: "Nilai belum selesai", value: formatCurrency(stats.money_at_stake), testId: "case-stat-money",
            hint: terbuka > 0 ? `tertua ${humanAge(stats.oldest_age_hours)}` : "tidak ada kasus terbuka" },
          { label: "Sudah selesai", value: stats.resolved, hint: `${stats.rejected} ditutup tanpa tindakan`,
            testId: "case-stat-resolved", ...kartu("resolved") },
        ]} />
      )}

      <div>
        <ListToolbar testId="case-filter-bar"
          count={<span data-testid="case-filter-count">{loading && !cases.length ? "Memuat…" : `${tampil.length} kasus`}</span>}
          actions={<IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="case-refresh" onClick={loadData} />}>
          <SearchInput value={cari} onChange={setCari} testId="case-inbox-search" placeholder="Cari nomor, jenis, atau pihak" />
          <FilterSelect testId="case-type-chips" ariaLabel="Saring jenis kasus" clearable value={fType || null}
            onChange={(k) => setFType(k || "")} options={typeOptions} />
          <FilterSelect testId="case-filter-status" ariaLabel="Saring status kasus" value={fStatus || "all"}
            onChange={(k) => setFStatus(k === "all" ? "" : k)}
            options={STATUS_FILTERS.map((o) => ({
              key: o.value || "all", label: o.label,
              count: stats ? (o.value ? stats.by_status?.[o.value] ?? 0 : stats.total ?? cases.length) : undefined,
            }))} />
          <label className="inline-flex items-center gap-1.5 whitespace-nowrap text-fs-13 text-kn-text">
            <input type="checkbox" data-testid="case-filter-overdue" checked={fOverdue} onChange={(e) => setFOverdue(e.target.checked)} />
            Terlambat saja
          </label>
        </ListToolbar>
        <CaseInboxTable cases={tampil} loading={loading && !cases.length} activeId={active?.id} onOpen={setActive}
          filtered={filterOn} onReset={bersihkan} />
      </div>

      {active && (
        <DetailModal open onClose={() => setActive(null)} size="lg" label={`Kasus ${active.number || ""}`}
          testId="case-detail-modal">
          <CaseDetailPanel key={active.id} {...detailProps} />
        </DetailModal>
      )}

      {wizard && policy && (
        <CasePlaybookWizard caseData={wizard} reasons={reasons} entities={entities}
          customers={customers} suppliers={suppliers} accounts={accounts} policy={policy}
          onClose={() => setWizard(null)}
          onDone={async (updated) => {
            setWizard(null);
            setActive(updated);
            // PK-25 — jurnal penyelesaian gagal: kasus tetap terbuka, penyelesaian dilanjutkan dari Posting Gagal.
            if (updated.gl_status === "failed") {
              notify(`${updated.number} — penyelesaian tersimpan, tetapi jurnalnya gagal: `
                + `${updated.gl_error || "galat tidak diketahui"}. Perbaiki penyebabnya lalu ulangi dari Posting Gagal.`,
              "warning");
            } else {
              notify(`${updated.number} — ${updated.status === "resolved"
                ? "kasus selesai" : "langkah dijalankan"}: `
                + `${(updated.documents || []).length} dokumen turunan lahir.`);
            }
            await loadData();
          }}
          onError={fail} />
      )}

      {creating && (
        <CaseCreateModal playbooks={playbooks} customers={customers} suppliers={suppliers}
          onClose={() => setCreating(false)}
          onCreated={async (c) => {
            setCreating(false);
            setActive(c);
            notify(`Kasus ${c.number} dibuat. Batas waktu ${c.sla_hours} jam.`);
            await loadData();
          }}
          onError={fail} />
      )}
    </div>
  );
}
