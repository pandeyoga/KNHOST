/**
 * PostingFailuresView — Panel Posting Gagal (P03 lanjutan · PK-18).
 * Semua dokumen yang jurnalnya gagal tercatat (jenisnya dari registri server `services/posting_registry.py`) + ulang.
 * Sumber: GET /api/finance/posting-failures?kind&page&page_size&q · POST /api/finance/posting-failures/{kind}/{id}/retry
 *
 * PK-18 (UX-04) — tiga keadaan dibedakan: memuat · galat (kotak merah + Coba lagi, TANPA teks kosong) · kosong (hanya
 * sesudah muat berhasil). Halaman & hitungan dari server (`02` D4/L4); nomor dokumen = tautan ke dokumennya (`02` L8).
 * G7-T — baris `terhenti` (proses mati di tengah jalan) tidak berbunyi "gagal": tombolnya "Lanjutkan", warnanya tenang.
 * G7-T putaran 2 — baris `dobel`: uang yang sama sudah tercatat di dokumen lain, jadi menunggu orang (Lanjutkan / Batalkan).
 * G7-L5 — tiap baris punya tombol "Buka dokumen" (yang harus diperbaiki) dan "Ulang posting"; klik baris = galat lengkapnya.
 */
import { useCallback, useEffect, useState } from "react";
import { ExternalLink, Play, RefreshCw, RotateCcw, X } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import KNPager from "../../components/KNPager";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDateTime } from "../../utils/formatters";
import { useAppNav } from "../../context/AppNavContext";
import { canCurrent } from "../../config/roles";
import { angkaRp } from "./ReportTable";
import SubledgerCheckPanel from "./SubledgerCheckPanel";

const PAGE_SIZE = 50;
export const KETERANGAN = "Dokumen yang jurnalnya gagal tercatat: perbaiki penyebabnya di dokumennya, lalu tekan “Ulang posting”. "
  + "Dokumen yang prosesnya terhenti di tengah jalan: tekan “Lanjutkan”, langkah yang sudah tercatat tidak diulang.";
export const TEKS_KOSONG = "Tidak ada dokumen dengan jurnal gagal. Semua posting tercatat.";
export const TEKS_GALAT = "Daftar posting gagal tidak bisa dimuat.";
const ALASAN_TANPA_IZIN = "Ulang posting butuh akses kelola Akuntansi.";
const lanjut = (it) => it.terhenti || it.dobel;   // tombolnya "Lanjutkan", bukan "Ulang posting"
const warnaSebab = (it) => (lanjut(it) ? "text-kn-text-2" : "text-kn-danger-text");   // G7-T — terhenti bukan kesalahan pengguna

export default function PostingFailuresView() {
  const { openDocument } = useAppNav();
  const [data, setData] = useState({ items: [], counts: {}, labels: {}, total: 0 });
  const [state, setState] = useState("loading");   // loading | error | ready
  const [loadErr, setLoadErr] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [gagal, setGagal] = useState("");
  const [rinci, setRinci] = useState(null);
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [qDebounced, setQDebounced] = useState("");
  const canRetry = canCurrent("accounting", "manage");

  useEffect(() => {
    const t = setTimeout(() => setQDebounced(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  const load = useCallback(async () => {
    setState("loading");
    try {
      const r = await axios.get(`${API}/finance/posting-failures`,
        { params: { kind: kind || undefined, page, page_size: PAGE_SIZE, q: qDebounced || undefined } });
      setData(r.data || {});
      setLoadErr("");
      setState("ready");
    } catch (e) {
      setLoadErr(apiErrorText(e) || "");
      setState("error");
    }
  }, [kind, page, qDebounced]);
  useEffect(() => { load(); }, [load]);

  const pilihJenis = (k) => { setKind(k === "all" ? "" : k); setPage(1); };

  const retry = async (it) => {
    // G1-16 — Ulang Posting menerbitkan jurnal nyata → konfirmasi yang menyebut dokumen & nilai.
    // G7-T — proses yang terhenti dilanjutkan dari langkah terakhirnya (server menolak bila ternyata masih berjalan).
    if (!(await askConfirm(it.dobel ? {
      title: `Catat juga ${it.number}?`,
      message: `${it.error} Kalau dilanjutkan, ${formatCurrency(Number(it.amount) || 0)} ini tercatat sebagai uang yang berbeda.`,
      confirmLabel: "Lanjutkan",
    } : it.terhenti ? {
      title: `Lanjutkan ${it.number}?`,
      message: `${it.kind_label || "Proses"} senilai ${formatCurrency(Number(it.amount) || 0)} terhenti sebelum selesai. `
        + "Langkah yang belum sempat berjalan akan dituntaskan. Yang sudah tercatat tidak dicatat dua kali.",
      confirmLabel: "Lanjutkan",
    } : {
      title: `Ulang posting ${it.number}?`,
      message: `${it.kind_label || "Dokumen"} senilai ${formatCurrency(Number(it.amount) || 0)} akan dicoba diposting ulang ke buku besar. `
        + "Pastikan penyebab galatnya sudah diperbaiki.",
      confirmLabel: "Ulang posting",
    }))) return;
    setBusy(it.id); setMsg(""); setGagal(""); setRinci(null);
    try {
      const r = await axios.post(`${API}/finance/posting-failures/${it.kind}/${encodeURIComponent(it.id)}/retry`);
      const st = r.data?.gl_status;
      setMsg(`${it.number}: ${lanjut(it) ? "proses dilanjutkan." : st === "posted" ? "jurnal terbit." : st === "not_required" ? "tidak memerlukan jurnal." : "status jurnal diperbarui."}`);
      await load();
      window.dispatchEvent(new CustomEvent("kn-posting-failures-changed"));
    } catch (e) { setGagal(`${it.number}: ${apiErrorText(e) || (lanjut(it) ? "belum bisa dilanjutkan" : "ulang posting gagal")}`); } finally { setBusy(""); }
  };

  const batalkan = async (it) => {
    if (!(await askConfirm({
      title: `Batalkan ${it.number}?`,
      message: it.pesan_batal || `${it.kind_label || "Proses"} senilai ${formatCurrency(Number(it.amount) || 0)} tidak diteruskan. `
        + "Yang sempat tercatat dari proses ini dibatalkan. Dokumen lain tidak berubah.",
      confirmLabel: "Batalkan proses", danger: true,
    }))) return;
    setBusy(it.id); setMsg(""); setGagal(""); setRinci(null);
    try {
      await axios.post(`${API}/finance/posting-failures/${it.kind}/${encodeURIComponent(it.id)}/batalkan`);
      setMsg(`${it.number}: proses dibatalkan.`);
      window.dispatchEvent(new CustomEvent("kn-posting-failures-changed"));
    } catch (e) { setGagal(`${it.number}: ${apiErrorText(e) || "belum bisa dibatalkan"}`); } finally { setBusy(""); }
    await load();
  };

  const counts = data.counts || {};
  const labels = data.labels || {};
  const totalSemua = Object.values(counts).reduce((a, b) => a + (Number(b) || 0), 0);
  const chips = [{ key: "all", label: "Semua", count: totalSemua },
    ...Object.entries(labels).map(([k, label]) => ({ key: k, label, count: counts[k] || 0,
      hidden: !(counts[k] > 0) && kind !== k }))];
  const rows = data.items || [];

  const bukaDokumen = (it) => openDocument({ ...it.link, number: it.number });
  const aksi = (it, akhiran = "") => (
    <span className="inline-flex flex-wrap gap-1.5">
      {it.link?.view && <Button kecil icon={ExternalLink} testId={`pf-open-${it.id}${akhiran}`} onClick={() => bukaDokumen(it)}>Buka dokumen</Button>}
      {it.bisa_batal && <Button kecil icon={X} testId={`pf-batal-${it.id}${akhiran}`} disabled={busy === it.id || !canRetry} onClick={() => batalkan(it)}
        title={canRetry ? undefined : ALASAN_TANPA_IZIN}>Batalkan</Button>}
      <Button kecil icon={lanjut(it) ? Play : RotateCcw} testId={`pf-retry-${it.id}${akhiran}`} disabled={busy === it.id || !canRetry} onClick={() => retry(it)}
        title={canRetry ? undefined : ALASAN_TANPA_IZIN}>{busy === it.id ? "Memproses…" : lanjut(it) ? "Lanjutkan" : "Ulang posting"}</Button>
    </span>
  );

  return (
    <div data-testid="posting-failures-view">
      <ListToolbar testId="pf-toolbar" count={state === "ready" ? <span data-testid="pf-total">{data.total || 0} dokumen perlu ditindaklanjuti</span> : null}
        actions={<IconButton icon={RefreshCw} label="Muat ulang" testId="pf-refresh" onClick={load} />}>
        <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder="Cari nomor dokumen" testId="pf-search" />
        <FilterSelect testId="pf-filter" value={kind || "all"} onChange={(k) => pilihJenis(k || "all")} options={chips} ariaLabel="Jenis dokumen" />
      </ListToolbar>
      <p className="mb-3 text-fs-13 text-kn-text-2" data-testid="pf-keterangan">{KETERANGAN}</p>
      {!canRetry && <p className="mb-3 text-fs-13 text-kn-text-2" data-testid="pf-no-manage">{ALASAN_TANPA_IZIN}</p>}
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="pf-msg" />
      <ErrorNotice message={gagal} onDismiss={() => setGagal("")} testId="pf-retry-error" />
      {state === "error" && <ErrorNotice testId="pf-error" message={`${TEKS_GALAT} ${loadErr}`.trim()} onRetry={load} />}
      {state !== "error" && (
        <ResponsiveTable testId="pf-table" rows={state === "ready" ? rows : []} loading={state === "loading"} what="daftar posting gagal"
          rowKey={(it) => `${it.kind}-${it.id}`} rowTestId={(it) => `pf-row-${it.id}`} onRowClick={setRinci} activeKey={rinci ? `${rinci.kind}-${rinci.id}` : undefined}
          empty={<p className="py-4 text-center" data-testid="pf-empty">{qDebounced ? `Tidak ada dokumen bernomor “${qDebounced}” dengan jurnal gagal.` : TEKS_KOSONG}</p>}
          footer={<KNPager page={page} pageSize={PAGE_SIZE} total={data.total || 0} onChange={setPage} testId="pf-pager" />}
          columns={[
            { key: "number", header: "Nomor", mobile: "title", render: (it) => <b>{it.number}</b> },
            { key: "kind_label", header: "Jenis", mobile: "subtitle" },
            { key: "entity_id", header: "PT", priority: 2, render: (it) => (it.entity_id ? <EntityBadge entityId={it.entity_id} /> : "—") },
            { key: "amount", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (it) => angkaRp(Number(it.amount)) },
            { key: "error", header: "Yang harus diperbaiki", lebar: 360, mobileWrap: true, priority: 1, render: (it) => <span className={warnaSebab(it)} title={it.error}>{it.error || "—"}</span> },
          ]}
          actions={(it) => aksi(it)} />
      )}
      {rinci && (
        <DetailPopup open onClose={() => setRinci(null)} testId="pf-detail" title={rinci.number} subtitle={rinci.kind_label}
          badges={rinci.dobel ? <StatusBadge tone="warning" icon="clock" label="Menunggu keputusan" /> : rinci.terhenti ? <StatusBadge tone="neutral" icon="clock" label="Terhenti" /> : <StatusBadge tone="danger" icon="x" label="Jurnal gagal" />}
          footer={<div className="flex justify-end">{aksi(rinci, "-rinci")}</div>}>
          <dl className="grid gap-3 text-fs-13">
            <div><dt className="text-kn-text-2">{lanjut(rinci) ? "Yang harus dilakukan" : "Yang harus diperbaiki"}</dt><dd className={`font-semibold ${warnaSebab(rinci)}`}>{rinci.error || "Penyebab tidak tercatat"}</dd></div>
            <div><dt className="text-kn-text-2">Nilai</dt><dd className="font-semibold">{formatCurrency(Number(rinci.amount) || 0)}</dd></div>
            {rinci.failed_at && <div><dt className="text-kn-text-2">{lanjut(rinci) ? "Terhenti pada" : "Gagal pada"}</dt><dd className="font-semibold">{formatDateTime(rinci.failed_at)}</dd></div>}
          </dl>
        </DetailPopup>
      )}

      {/* G6-D T8 (E8) — cek harian buku pembantu: saldo akun vs rincian per pihak (izin lihat akuntansi, sama dengan layar ini). */}
      <div className="mt-6"><SubledgerCheckPanel /></div>
    </div>
  );
}
