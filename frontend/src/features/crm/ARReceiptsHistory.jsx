/**
 * ARReceiptsHistory (EPIC3B) — daftar penerimaan pembayaran terbaru.
 * GET /api/ar-receipts. Refresh saat `refreshKey` berubah.
 *
 * PK-42 (UX-12) — berhalaman di server (`usePagedList`, 25 per halaman, terbaru dulu, cari nomor / pelanggan) dengan
 * "Menampilkan a–b dari N penerimaan"; dulu semua dimuat lalu dipotong 25 baris di layar tanpa keterangan.
 * Standar UI (KN_37): tabel baku `data-table`, kolom aksi lekat di kanan, status = ikon + teks + warna.
 *
 * PK-44 (IA-04) — `focus = { id, number, nonce }` dari tautan dokumen (Jejak / Dokumen Terkait): kotak cari server diisi
 * nomornya (kwitansi di luar halaman termuat tetap ketemu tanpa memuat semua baris) dan barisnya disorot.
 *
 * PM-T3 — kolom "Rekening" (cara bayar + rekening penerima + tanda "Tidak sesuai instruksi") dan "No. referensi";
 * lencana status Tercatat · Terverifikasi bank · Tunai · Dianulir (ikon + teks + warna); saringan "Belum terverifikasi
 * lebih dari {N} hari" (`?bank_verified=false&older_than_days=` — batas dari `payment.hari_wajar_verifikasi_bank`).
 * PM-T4 — lencana "Titipan sales" untuk kwitansi tunai yang uangnya masih di tangan sales (belum masuk kas).
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Ban, Loader2, RefreshCw, Route } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import JournalStatusBadge from "../../components/JournalStatusBadge";   // PK-18 — jurnal kwitansi / pembaliknya
import PaginationBar from "../../components/PaginationBar";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { Angka } from "../finance/tabelUang";
import { usePagedList } from "../../hooks/usePagedList";
import { formatCurrency, isMasked } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { fmtDate } from "./crmUtils";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import { openTrace } from "../documents/trace/traceDeepLink";
import DocLink from "../documents/preview/DocLink";   // Meja gelombang 2 — kwitansi & pesanan teralokasi membuka rincian
import { can } from "../../config/roles";
// FASE G-3 — status selisih pembayaran per kwitansi (diputus / menunggu keputusan).
import { directionMeta, varianceKindMeta } from "../finance/payments/paymentApi";
import { askReason } from "@/services/confirmService";
import { gulirKe } from "../../hooks/useFocusDoc";
import { docStatusLabel } from "../../utils/docStatus";
import { usePaymentMethods } from "../../config/paymentMethods";

const PAGE_SIZE = 25;

/** PM-T3 — "{bank} {nomor}" rekening penerima dari potret kwitansi (rekening lama tanpa potret → "—"). */
export const receiptAccountText = (r) => {
  const a = r?.account_snapshot || {};
  const head = [a.bank_name, a.account_number].map((x) => String(x || "").trim()).filter(Boolean).join(" ");
  return head || String(a.name || "");
};

/**
 * PM-T3 — status kwitansi: Dianulir · Tunai (uang ke rekening kas, tidak menunggu mutasi bank) · Terverifikasi bank
 * (kas cocok penuh dengan mutasi rekening yang sama) · Tercatat (berdasarkan bukti pelanggan).
 */
export function receiptStatus(r, isCash = () => false) {
  if (r?.status === "void") return { key: "void", label: docStatusLabel("void"), tone: "neutral", icon: "ban" };
  // PM-T4 — tunai yang dicatat sebagai titipan di tangan sales (belum masuk kas sampai setorannya diterima).
  if (r?.cash_holding_id) return { key: "titipan", label: "Titipan sales", tone: "warning", icon: "clock" };
  // Tinjauan G3 (putaran terakhir) — nominal kwitansi tersamar ("••••") tetap kwitansi bernilai: label Tunai tidak hilang.
  if ((isMasked(r?.amount) || Number(r?.amount || 0) > 0) && isCash(r?.payment_method_code || r?.method)) {
    return { key: "cash", label: "Tunai", tone: "neutral", icon: "check" };
  }
  if (r?.bank_verified) return { key: "verified", label: "Terverifikasi bank", tone: "success", icon: "check" };
  return { key: "recorded", label: "Tercatat", tone: "info", icon: "clock" };
}

// Butir CSV di "Unduh ▾" = kolom yang terlihat di layar (INV-UI-07), kata yang sama dengan tabel.
const receiptCsvColumns = (labelOf, isCash) => [
  { key: "number", header: "No. kwitansi" },
  { key: "receipt_date", header: "Tanggal", type: "date" },
  { key: "customer_name", header: "Pelanggan" },
  { header: "Cara bayar", get: (r) => labelOf(r.payment_method_code || r.method) },
  { header: "Rekening", get: (r) => receiptAccountText(r) },
  { header: "No. referensi", get: (r) => r.reference_no || "" },
  { key: "amount", header: "Jumlah", type: "num" },
  { header: "Pesanan", get: (r) => (r.allocations || []).map((a) => a.order_number).join(", ") },
  { header: "Status", get: (r) => receiptStatus(r, isCash).label },
  { header: "Tidak sesuai instruksi", get: (r) => (r.instruction_mismatch ? `Ya, ${r.mismatch_note || ""}` : "") },
];

/** Nada lencana dari pasangan warna keputusan selisih (`var(--kn-<nada>-soft)`). */
const nadaLencana = ({ bg }) => {
  const n = /--kn-(\w+)-soft/.exec(bg || "")?.[1];
  return n === "action" ? "info" : n || "neutral";
};

export function VarianceCell({ v = {}, isVoid = false }) {
  if (!v.direction || v.direction === "none") return <span className="text-kn-text-2">—</span>;
  // S4 (pelatihan 18 Nov) — kwitansi dianulir: keputusan selisihnya ikut dibatalkan dan tidak ada yang perlu diputus.
  // Dulu tampil "Kurang Bayar · Perlu Diputus" (merah) pada kwitansi yang sudah batal.
  if (isVoid && !v.decision_kind) {
    return <span className="text-fs-12 text-kn-text-2" title="Kwitansi dianulir, keputusan selisihnya ikut dibatalkan">Ikut dianulir</span>;
  }
  if (v.decision_kind) {
    const km = varianceKindMeta(v.decision_kind);
    return <StatusBadge tone={nadaLencana(km)} icon="check" label={km.label} title={`${v.decision_number || ""} · ${v.reason_label || ""}`} />;
  }
  const dm = directionMeta(v.direction);
  return (
    <StatusBadge tone={nadaLencana(dm)} icon="alert" label={`${dm.label} · perlu diputus`}
      title="Menunggu keputusan di Keuangan → Rencana Bayar & Denda → Selisih Bayar" />
  );
}

export default function ARReceiptsHistory({ refreshKey, selectedEntity, currentUser, onChanged, focus = null }) {
  // FASE E-8 — membatalkan kwitansi (uang masuk yang sudah tercatat) tetap
  // wewenang manajer: Finance boleh MENCATAT, tidak boleh MENGHAPUS jejak uang.
  const canVoid = can(currentUser?.permissions || {}, "ar_receipt", "void");
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [voiding, setVoiding] = useState("");
  const [buka, setBuka] = useState("");   // id kwitansi yang rinciannya terbuka
  const [sorot, setSorot] = useState("");
  const pm = usePaymentMethods("masuk", selectedEntity);
  // PM-T3 — saringan "Belum terverifikasi lebih dari N hari" (N = pengaturan PT; server memakai nilai yang sama).
  const [unverified, setUnverified] = useState(false);
  const [batasHari, setBatasHari] = useState(null);
  useEffect(() => {
    let alive = true;
    const p = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
    axios.get(`${API}/settings/effective`, { params: p })
      .then((r) => { if (alive) setBatasHari(r.data?.payment?.hari_wajar_verifikasi_bank ?? null); })
      .catch(() => { if (alive) setBatasHari(null); });
    return () => { alive = false; };
  }, [selectedEntity]);
  useEffect(() => {
    if (!focus?.id) return;
    setSearch(focus.number || ""); setSorot(focus.id);
    gulirKe(`ar-history-row-${focus.id}`, 700);
  }, [focus?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps

  // PK-42 — PT dari kepala aplikasi; "Semua PT" = tanpa saringan (server memakai cakupan pengguna).
  const params = useMemo(() => ({
    ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}),
    ...(unverified ? { bank_verified: "false", older_than_days: "" } : {}),
  }), [selectedEntity, unverified]);
  const paged = usePagedList("/ar-receipts", { pageSize: PAGE_SIZE, params, search });
  const rows = paged.items;

  // Kwitansi baru dicatat di pop-up induk → muat ulang (pemuatan pertama sudah dijalankan hook).
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    paged.refresh();
  }, [refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps

  async function voidReceipt(r) {
    // Berdampak UANG: membalik pembayaran pada order + kas + deposit.
    const reason = await askReason({
      title: `Batalkan penerimaan ${r.number}?`,
      message: `Nominal ${formatCurrency(r.amount)} akan dibalik: pembayaran pada order, `
        + `catatan kas, dan deposit pelanggan dikoreksi kembali.`,
      reasonLabel: "Alasan pembatalan",
      reasonPlaceholder: "Contoh: transfer ditolak bank / salah pelanggan",
      confirmLabel: "Batalkan Penerimaan",
      danger: true,
      testId: "ar-void-confirm",
    });
    if (reason === null) return;
    setVoiding(r.id); setError("");
    try {
      await axios.post(`${API}/ar-receipts/${r.id}/void`, null, { params: { reason } });
      await paged.refresh();
      onChanged?.(`Penerimaan ${r.number} dibatalkan.`);
    } catch (e) {
      setError(apiErrorText(e, "Gagal membatalkan penerimaan."));
    } finally { setVoiding(""); }
  }

  const perms = currentUser?.permissions;
  const listError = paged.error;
  const rinci = rows.find((r) => r.id === buka) || null;
  const filtered = !!search.trim() || unverified;
  return (
    <section className="mt-4" data-testid="ar-receipts-history">
      <ErrorNotice message={rinci ? "" : error} onDismiss={() => setError("")} testId="ar-history-action-error" />
      <ListToolbar judul="Riwayat penerimaan" testId="ar-history-toolbar" count={paged.total > 0 ? `${paged.total} penerimaan` : ""} actions={
        <IconButton icon={paged.loading ? Loader2 : RefreshCw} label="Muat ulang" testId="ar-history-refresh" onClick={paged.refresh} />}>
        <SearchInput value={search} onChange={(v) => { setSearch(v); if (!v) setSorot(""); }} placeholder="Cari nomor kwitansi atau pelanggan" testId="ar-history-search" />
        <label className="inline-flex min-h-[36px] items-center gap-2 text-fs-13" data-testid="ar-history-unverified">
          <input type="checkbox" checked={unverified} onChange={(e) => setUnverified(e.target.checked)} data-testid="ar-history-unverified-toggle" />
          Belum terverifikasi lebih dari {batasHari ?? "batas wajar"}{batasHari != null ? " hari" : ""}
        </label>
      </ListToolbar>
      <ResponsiveTable testId="ar-history-table" rows={rows} rowTestId={(r) => `ar-history-row-${r.id}`} onRowClick={(r) => setBuka(r.id)}
        activeKey={buka} rowClassName={(r) => (r.id === sorot ? "row-focus" : "")} loading={paged.loading && rows.length === 0}
        error={listError} onRetry={paged.refresh} what="penerimaan" filtered={filtered} cardFields={2}
        onReset={() => { setSearch(""); setUnverified(false); setSorot(""); }}
        empty={search.trim() ? `Tidak ada penerimaan yang cocok dengan “${search.trim()}”.`
          : unverified ? "Semua kwitansi non-tunai masih dalam batas wajar menunggu mutasi bank." : "Belum ada pembayaran tercatat."}
        columns={[
          { key: "number", header: "Nomor", mobile: "subtitle", render: (r) => (
            <DocLink docType="ar_receipt" docId={r.id} number={r.number} entityId={r.entity_id} perms={perms} testId={`ar-history-number-${r.id}`} />) },
          { key: "receipt_date", header: "Tanggal", priority: 1, render: (r) => fmtDate(r.receipt_date) },
          { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 210 },
          { key: "account", header: "Rekening", priority: 2, lebar: 220, render: (r) => {
            const teks = [pm.labelOf(r.payment_method_code || r.method), receiptAccountText(r)].filter(Boolean).join(" · ");
            return <span data-testid={`ar-history-account-${r.id}`} title={teks}>{teks}</span>;
          } },
          { key: "reference_no", header: "No. referensi", priority: 4, lebar: 130,
            render: (r) => <span data-testid={`ar-history-ref-${r.id}`} title={r.reference_no}>{r.reference_no || "—"}</span> },
          { key: "allocs", header: "Pesanan", priority: 3, lebar: 180,
            render: (r) => <PesananKwitansi r={r} perms={perms} /> },
          { key: "amount", header: "Jumlah (Rp)", mobileLabel: "Jumlah", align: "right", mobile: "amount", render: (r) => (
            <span className={r.status === "void" ? "line-through" : ""}><Angka v={r.amount} tebal nada={r.status === "void" ? "redup" : ""} /></span>) },
          { key: "status", header: "Status", mobile: "badge", render: (r) => (<>
            <LencanaKwitansi r={r} isCash={pm.isCash} testId={`ar-history-status-${r.id}`} />
            {r.instruction_mismatch && <StatusBadge status="warning" label="Tidak sesuai instruksi" className="ml-1"
              testId={`ar-history-mismatch-${r.id}`} title={r.mismatch_note || ""} />}
          </>) },
        ]}
        footer={!listError && paged.total > 0 ? (
          <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
            loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="ar-history-pager" label="penerimaan"
            exportConfig={{ columns: receiptCsvColumns(pm.labelOf, pm.isCash), rows: rows, fetchAll: paged.fetchAll,
              filename: "riwayat-penerimaan" }}
            exportSpec={{ dataset: "ar_receipts", label: "riwayat-penerimaan", search, screenFilter: unverified ? "belum_cocok_bank" : "",
              sort: [{ key: "receipt_date", dir: "desc" }] }} />
        ) : null} />
      {rinci && (
        <DetailPopup open onClose={() => setBuka("")} error={error} onDismissError={() => setError("")} title={rinci.number} subtitle={rinci.customer_name} testId="ar-history-detail"
          badges={<LencanaKwitansi r={rinci} isCash={pm.isCash} />}>
          <RincianKwitansi r={rinci} pm={pm} perms={perms} currentUser={currentUser} canVoid={canVoid} voiding={voiding === rinci.id}
            onVoid={() => voidReceipt(rinci)} />
        </DetailPopup>
      )}
    </section>
  );
}

function LencanaKwitansi({ r, isCash, testId }) {
  const st = receiptStatus(r, isCash);
  return <StatusBadge status={st.key} label={st.label} tone={st.tone} icon={st.icon} testId={testId} />;
}

function PesananKwitansi({ r, perms }) {
  return (
    <span data-testid={`ar-history-allocs-${r.id}`}>
      {(r.allocations || []).length === 0 ? "—" : r.allocations.map((a, i) => (
        <span key={`${a.order_id || a.order_number}-${i}`}>
          {i > 0 && ", "}
          <DocLink docType="sales_order" docId={a.order_id} number={a.order_number} entityId={r.entity_id}
            perms={perms} testId={`ar-history-order-${r.id}-${a.order_id}`} />
        </span>
      ))}
    </span>
  );
}

const Butir = ({ label, children, testId }) => (
  <div data-testid={testId}><p className="text-fs-12 text-kn-text-2">{label}</p><div className="text-fs-14 text-kn-text">{children}</div></div>
);

/** Rincian satu kwitansi: rekening, alokasi, selisih, jurnal, lalu dokumen & pembatalan. */
function RincianKwitansi({ r, pm, perms, currentUser, canVoid, voiding, onVoid }) {
  const isVoid = r.status === "void";
  return (
    <div className="grid gap-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Butir label="Jumlah"><b className={`tabular-nums ${isVoid ? "line-through" : ""}`}>{formatCurrency(r.amount)}</b></Butir>
        <Butir label="Tanggal terima">{fmtDate(r.receipt_date)}</Butir>
        <Butir label="Cara bayar">{pm.labelOf(r.payment_method_code || r.method)}</Butir>
        <Butir label="Rekening penerima">{receiptAccountText(r) || "—"}</Butir>
        <Butir label="No. referensi">{r.reference_no || "—"}</Butir>
        <Butir label="Pesanan"><PesananKwitansi r={r} perms={perms} /></Butir>
        <Butir label="Selisih" testId={`ar-history-variance-${r.id}`}><VarianceCell v={r.variance} isVoid={isVoid} /></Butir>
        {/* PK-18 — kwitansi batal: status jurnal PEMBALIKNYA; selain itu jurnal penerimaannya */}
        <Butir label="Pembukuan">
          <JournalStatusBadge testId={`ar-history-journal-${r.id}`} status={isVoid ? r.void_gl_status : r.gl_status}
            error={isVoid ? r.void_gl_error : r.gl_error} journalEntryId={isVoid ? r.void_journal_entry_id : r.journal_entry_id} />
        </Butir>
      </div>
      {r.instruction_mismatch && (
        <p className="notice-bar warning text-fs-13"><span><b>Tidak sesuai instruksi bayar.</b> {r.mismatch_note || ""}</span></p>
      )}
      <div className="flex flex-wrap items-center justify-end gap-2">
        {canVoid && !isVoid && (
          <Button jenis="bahaya" icon={Ban} sibuk={voiding} testId={`ar-history-void-${r.id}`} onClick={onVoid}>Batalkan penerimaan</Button>
        )}
        {/* FASE G-4 — telusuri dari kwitansi ke SO → Surat Jalan → Faktur → Retur */}
        <Button icon={Route} testId={`ar-history-trace-${r.id}`} aria-label={`Jejak dokumen ${r.number}`}
          onClick={() => openTrace({ docType: "ar_receipt", docId: r.id, number: r.number })}>Jejak dokumen</Button>
        <DocumentActionsBar docType="ar_receipt" sourceId={r.id} entityId={r.entity_id} number={r.number} label="Kwitansi"
          esignable={!isVoid} autoCheckSignature={false} currentUser={currentUser} compact />
      </div>
    </div>
  );
}
