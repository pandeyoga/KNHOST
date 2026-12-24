/**
 * GrIrView — PK-28 (IV-03) · Keuangan › Hutang › GR/IR (Diterima Belum Ditagih).
 * Sisa akun GR/IR per PO (dari buku besar) beserta umurnya, dan kliring sisa yang tidak akan tertagih.
 * MP-T4b (K-82) — juga baris per SPK makloon: jasa yang hasilnya sudah diterima tetapi faktur mitranya belum dicocokkan
 * (penyelesaiannya "Cocokkan faktur" di rincian SPK, bukan kliring).
 * Sumber: GET /api/finance/gr-ir?status&bucket&q&page&page_size · POST /api/finance/gr-ir/{po_id}/clear
 *
 * Satu PT saja (mode "Semua PT" = petunjuk pilih PT). Tiga keadaan dibedakan: memuat · galat (kotak merah + Coba lagi)
 * · kosong. Kaki tabel mencocokkan total sisa per PO dengan saldo akun GR/IR di buku besar; selisihnya (jurnal yang
 * tidak terhubung ke PO) ditulis merah. Tombol Kliring hanya untuk baris yang boleh dikliring dan pemegang
 * `accounting.manage`; dialognya menyebut nominal, PO, dan PT, dan menuntut alasan (`02` N5).
 *
 * G7-L4 — satu baris per dokumen, kolom umur selalu terlihat; angka rinci dan alasan "belum bisa dikliring" pindah ke
 * jendela rincian baris itu (dulu kalimat yang sama berulang di kolom Aksi).
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EntityRequiredNotice from "../../components/EntityRequiredNotice";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency } from "../../utils/formatters";
import { entityFullById } from "../../utils/entityLabel";
import { moneyPost } from "../../utils/moneyRequest";
import useIntentKey from "../../hooks/useIntentKey";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import { canCurrent } from "../../config/roles";
import StatusBadge from "../../components/StatusBadge";
import { Angka, KakiTotal } from "../finance/tabelUang";

const PAGE_SIZE = 50;
export const TEKS_KOSONG = "Semua barang yang diterima sudah ditagih.";
export const TEKS_GALAT = "Daftar barang belum ditagih tidak bisa dimuat.";
export const TEKS_SEMUA_PT = "Pilih satu PT untuk melihat barang yang belum ditagih.";
export const KETERANGAN = "Barang yang sudah diterima tetapi belum ditagih pemasok (per PO) dan jasa makloon yang "
  + "faktur mitranya belum dicocokkan (per SPK), dari saldo akun GR/IR di buku besar. Sisa PO yang tidak akan tertagih "
  + "dikliring ke akun selisih harga pembelian.";
const TANPA_IZIN = "Kliring butuh akses kelola Akuntansi.";
const AKUN_BELUM = "Akun “Selisih harga pembelian” belum diatur untuk PT ini: selisih harga faktur tetap di akun ini dan "
  + "kliring belum bisa dilakukan. Isi di Pengaturan › Keuangan & Pajak › Pemetaan Akun.";
// G2-D (4a) — judul umur dari server (`bucket_labels`, batas `ap.aging_buckets` PT); cadangan = judul batas bawaan.
const UMUR_BAWAAN = [
  { key: "0-30", label: "0–30 hari" }, { key: "31-60", label: "31–60 hari" },
  { key: "61-90", label: "61–90 hari" }, { key: ">90", label: "Lebih dari 90 hari" },
];
export const pilihanUmur = (labels) => [{ key: "", label: "Semua" },
  ...(Array.isArray(labels) && labels.length ? labels : UMUR_BAWAAN)];
const CSV = [
  { header: "PO / SPK", get: (it) => it.doc_number || it.po_number }, { key: "supplier_name", header: "Pemasok / mitra" },
  { key: "po_status_label", header: "Status" }, { key: "received_value", header: "Nilai diterima", type: "num" },
  { key: "billed_value", header: "Sudah ditagih", type: "num" }, { key: "returned_value", header: "Diretur atau klaim", type: "num" },
  { key: "cleared_value", header: "Dikliring", type: "num" }, { key: "balance", header: "Sisa", type: "num" }, { key: "age_days", header: "Umur (hari)", type: "int" },
];
const BOLEH_KLIRING = ["completed", "closed_short", "cancelled"];

/** Status PO: ikon + teks + warna (label dari server, kode mentah tidak tampil). */
const NADA_PO = { completed: { tone: "success", icon: "check" }, cancelled: { tone: "neutral", icon: "x" }, closed_short: { tone: "neutral", icon: "ban" },
  receiving: { tone: "warning", icon: "clock" }, partial: { tone: "warning", icon: "clock" }, pending: { tone: "warning", icon: "clock" },
  approved: { tone: "warning", icon: "clock" } };
const StatusDok = ({ it }) => (it.kind === "makloon"
  ? <StatusBadge tone="info" label={it.po_status_label} testId={`grir-mko-status-${it.doc_id}`} />
  : <StatusBadge status={it.po_status} {...(NADA_PO[it.po_status] || { tone: "neutral" })} testId="grir-po-status"
      label={it.po_status_label ? it.po_status_label.charAt(0).toUpperCase() + it.po_status_label.slice(1) : "—"} />);
const kunci = (it) => (it.kind === "makloon" ? `mko-${it.doc_id}` : it.po_id);   // MP-T4b — baris SPK makloon
const nomorDok = (it) => it.doc_number || it.po_number;
const Butir = ({ label, children }) => (
  <div><p className="text-fs-12 text-kn-text-2">{label}</p><div className="text-fs-14 text-kn-text">{children}</div></div>
);

/** Alasan baris tidak bisa dikliring (ditulis di kolom aksi, bukan tooltip — daftar periksa layar butir 4). */
export function alasanTidakKliring(it, mappingReady) {
  if (Math.abs(Number(it.balance) || 0) <= 0.005) return "Sisa sudah nol";
  if (it.kind === "makloon") return it.action_hint || "Selesaikan di rincian SPK";
  if (!BOLEH_KLIRING.includes(it.po_status)) return "PO masih berjalan";
  if (it.open_bill_number) return `Faktur ${it.open_bill_number} belum diposting`;
  if (!mappingReady) return "Akun selisih belum diatur";
  return "";
}

export default function GrIrView() {
  const { openDocument } = useAppNav();
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const [data, setData] = useState({ items: [], total: 0 });
  const [state, setState] = useState("loading");   // loading | error | ready
  const [loadErr, setLoadErr] = useState("");
  const [bucket, setBucket] = useState("");
  const [showZero, setShowZero] = useState(false);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [qDebounced, setQDebounced] = useState("");
  const [busy, setBusy] = useState("");
  const [buka, setBuka] = useState(null);       // baris yang rinciannya terbuka
  const [msg, setMsg] = useState("");
  const intent = useIntentKey("grir");
  const canClear = canCurrent("accounting", "manage");

  useEffect(() => {
    const t = setTimeout(() => setQDebounced(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  const load = useCallback(async () => {
    if (!canWrite) return;
    setState("loading");
    try {
      const r = await axios.get(`${API}/finance/gr-ir`, { params: {
        status: showZero ? "semua" : "terbuka", bucket: bucket || undefined, q: qDebounced || undefined,
        page, page_size: PAGE_SIZE } });
      setData(r.data || {});
      setLoadErr("");
      setState("ready");
    } catch (e) {
      setLoadErr(apiErrorText(e) || "");
      setState("error");
    }
  }, [canWrite, showZero, bucket, qDebounced, page]);
  useEffect(() => { load(); }, [load, selectedEntity]);

  // Unduh: semua baris sesuai saringan, halaman demi halaman (batas server per halaman).
  const ambilSemua = async () => {
    const semua = [];
    for (let p = 1; p <= 100; p += 1) {
      const r = await axios.get(`${API}/finance/gr-ir`, { params: { // eslint-disable-line no-await-in-loop
        status: showZero ? "semua" : "terbuka", bucket: bucket || undefined, q: qDebounced || undefined, page: p, page_size: PAGE_SIZE } });
      semua.push(...(r.data?.items || []));
      if (semua.length >= (r.data?.total || 0) || !(r.data?.items || []).length) break;
    }
    return semua;
  };

  const clear = async (it) => {
    const nominal = formatCurrency(Math.abs(Number(it.balance) || 0));
    const pt = entityFullById(entities, data.entity_id || selectedEntity);
    const alasan = await askReason({
      title: "Kliring sisa GR/IR?",
      message: `Sisa GR/IR ${nominal} pada PO ${it.po_number} (${pt}) akan dipindahkan ke akun selisih harga pembelian. `
        + "Tindakan ini menerbitkan jurnal.",
      reasonLabel: "Alasan", confirmLabel: "Kliring", cancelLabel: "Batal",
    });
    if (alasan === null) return;
    setBusy(it.po_id); setBuka(null);
    try {
      const body = { reason: alasan };
      const r = await intent.send(body, (k) => moneyPost(`${API}/finance/gr-ir/${encodeURIComponent(it.po_id)}/clear`, body, k));
      const st = r.data?.clearing?.gl_status;
      setMsg(st === "posted" ? `${it.po_number}: sisa GR/IR ${nominal} dikliring, jurnal terbit.`
        : `${it.po_number}: kliring tercatat, tetapi jurnalnya gagal — ulang dari Tutup Buku › Posting Gagal.`);
      await load();
      window.dispatchEvent(new CustomEvent("kn-posting-failures-changed"));
    } catch (e) {
      setMsg(`${it.po_number}: ${apiErrorText(e) || "kliring gagal"}`);
    } finally { setBusy(""); }
  };

  if (!canWrite) {
    return (
      <div className="space-y-4" data-testid="grir-view">
        <EntityRequiredNotice what="daftar barang belum ditagih" reason={TEKS_SEMUA_PT} when testId="grir-entity-required" />
      </div>
    );
  }

  const rows = data.items || [];
  const unlinked = Number(data.unlinked_balance) || 0;
  const filtered = Boolean(bucket || qDebounced);
  const kliring = (it) => (it.can_clear && canClear ? (
    <Button kecil testId={`grir-clear-${it.po_id}`} sibuk={busy === it.po_id} onClick={() => clear(it)}>Kliring</Button>) : null);
  const spkBuka = buka?.kind === "makloon";
  const alasanBuka = buka ? alasanTidakKliring(buka, data.mapping_ready) : "";
  return (
    <div data-testid="grir-view">
      {state !== "loading" && data.mapping_ready === false && (
        <div data-testid="grir-mapping-missing" className="notice-bar warning mb-2">
          <AlertTriangle size={14} aria-hidden="true" /><span className="text-fs-13">{AKUN_BELUM}</span></div>
      )}
      {msg && <div data-testid="grir-msg" className="notice-bar warning mb-2" role="status"><span className="text-fs-13">{msg}</span></div>}
      {!canClear && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="grir-no-manage">{TANPA_IZIN}</p>}

      <ListToolbar testId="grir-toolbar" count={<span data-testid="grir-count">{data.total || 0} dokumen</span>} actions={
        <IconButton icon={state === "loading" ? Loader2 : RefreshCw} label="Muat ulang" testId="grir-refresh" onClick={load} />}>
        <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder="Cari nomor PO, SPK, pemasok, atau mitra" testId="grir-search" />
        <FilterSelect testId="grir-umur" value={bucket || "semua"} ariaLabel="Umur"
          onChange={(k) => { setBucket(k === "semua" ? "" : k || ""); setPage(1); }}
          options={pilihanUmur(data.bucket_labels).map((u) => ({ key: u.key || "semua", label: u.key ? u.label : "Semua umur" }))} />
        <label className="inline-flex items-center gap-2 whitespace-nowrap text-fs-13 text-kn-text">
          <input type="checkbox" role="switch" className="h-4 w-4" data-testid="grir-show-zero" checked={showZero}
            onChange={(e) => { setShowZero(e.target.checked); setPage(1); }} />
          Tampilkan yang sudah nol
        </label>
        <HelpTip testId="grir-keterangan" text={KETERANGAN} />
      </ListToolbar>

      <ResponsiveTable testId="grir" rows={rows} rowKey={kunci} rowTestId={(it) => `grir-row-${kunci(it)}`} loading={state === "loading" && !rows.length}
        error={state === "error" ? `${TEKS_GALAT} ${loadErr}`.trim() : null} onRetry={load} what="barang belum ditagih" onRowClick={setBuka}
        activeKey={buka ? kunci(buka) : undefined} filtered={filtered} onReset={() => { setBucket(""); setQ(""); setPage(1); }}
        empty={filtered ? "Tidak ada yang cocok dengan saringan ini." : TEKS_KOSONG} cardFields={2}
        columns={[
          { key: "doc", header: "PO / SPK", mobile: "subtitle", render: (it) => (it.link?.view ? (
            <button type="button" className="link-button !inline !px-0 !text-[length:inherit] text-left font-semibold" data-testid={`grir-open-${kunci(it)}`}
              onClick={(e) => { e.stopPropagation(); openDocument({ ...it.link, number: nomorDok(it) }); }}>{nomorDok(it)}</button>
          ) : nomorDok(it)) },
          { key: "supplier_name", header: "Pemasok / mitra", mobile: "title", lebar: 240 },
          { key: "po_status", header: "Status", mobile: "badge", render: (it) => <StatusDok it={it} /> },
          { key: "age_days", header: "Umur (hari)", align: "right", mobileLabel: "Umur", render: (it) => it.age_days },
          { key: "received_value", header: "Diterima (Rp)", align: "right", priority: 2, render: (it) => <Angka v={it.received_value} /> },
          { key: "billed_value", header: "Ditagih (Rp)", align: "right", priority: 3, render: (it) => <Angka v={it.billed_value} /> },
          { key: "balance", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (it) => <Angka v={it.balance} tebal testId={`grir-balance-${kunci(it)}`} /> },
        ]}
        actions={rows.some((it) => it.can_clear) && canClear ? kliring : undefined}
        footer={rows.length > 0 ? (<>
          <KakiTotal testId="grir-footer" label="Cocokkan" butir={[
            { label: "Sisa semua dokumen", nilai: data.total_balance, testId: "grir-total" },
            filtered && { label: "Yang tampil", nilai: data.filtered_balance },
            { label: "Saldo di buku besar", nilai: data.ledger_balance, testId: "grir-ledger" },
          ]} />
          {Math.abs(unlinked) > 0.005 && (
            <p className="px-3 pb-2 text-fs-13 text-kn-danger-text" data-testid="grir-unlinked">
              {formatCurrency(unlinked)} berasal dari jurnal yang tidak terhubung ke PO atau SPK makloon.</p>
          )}
          <PaginationBar page={page} pageSize={PAGE_SIZE} total={data.total || 0} loading={state === "loading"} label="dokumen" testId="grir-pager"
            hasMore={page * PAGE_SIZE < (data.total || 0)} onPrev={() => setPage((p) => Math.max(1, p - 1))} onNext={() => setPage((p) => p + 1)}
            exportConfig={{ columns: CSV, rows, fetchAll: ambilSemua, filename: "barang-diterima-belum-ditagih" }} />
        </>) : null} />

      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} title={nomorDok(buka)} subtitle={buka.supplier_name || ""} testId="grir-detail"
          badges={<StatusDok it={buka} />} footer={kliring(buka)}>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Butir label="Nilai diterima">{formatCurrency(buka.received_value)}</Butir>
            <Butir label="Sudah ditagih">{formatCurrency(buka.billed_value)}</Butir>
            <Butir label="Diretur atau klaim">{formatCurrency(buka.returned_value)}</Butir>
            <Butir label="Dikliring">{formatCurrency(buka.cleared_value)}</Butir>
            <Butir label="Sisa"><b>{formatCurrency(buka.balance)}</b></Butir>
            <Butir label="Umur">{buka.age_days} hari</Butir>
          </div>
          {spkBuka && (buka.awaiting_bills || []).length > 0 && (
            <p className="mt-3 text-fs-13" data-testid={`grir-awaiting-${buka.doc_id}`}>menunggu faktur: {buka.awaiting_bills.join(", ")}</p>
          )}
          {Number(buka.unposted_variance) !== 0 && (
            <p className="mt-3 text-fs-13" data-testid={`grir-variance-${buka.po_id}`}>termasuk selisih harga {formatCurrency(buka.unposted_variance)}</p>
          )}
          {!(buka.can_clear && canClear) && (canClear || spkBuka) && alasanBuka && (
            <p className="notice-bar mt-3 text-fs-13" data-testid={`grir-why-${kunci(buka)}`}>{alasanBuka}</p>
          )}
        </DetailPopup>
      )}
    </div>
  );
}
