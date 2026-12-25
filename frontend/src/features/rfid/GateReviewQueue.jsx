/**
 * PREP-D2 — Antrean periksa admin gudang untuk gate V2 (AUD-MW-10, K-RFID-09/10). Tab di Monitor Gerbang.
 * Daftar lintasan kuning & merah + sesi dokumen yang ditutup dengan roll kurang, per gudang/gate, dengan saring
 * status/hasil/jenis. Klik baris → rincian (DetailModal) berisi bukti per roll dan tindakan.
 * Merah = pelanggaran (gate terkunci) · Kuning = perlu diperiksa, barang jalan, gate tidak terkunci.
 * PREP-H — muat ulang otomatis 30 dtk (berhenti saat tab tersembunyi, mundur saat galat) + jumlah transaksi gudang
 * gate yang masih menunggu / gagal (pekerja latar).
 */
import { useCallback, useEffect, useState } from "react";
import Button from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import DetailModal from "../../components/DetailModal";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import axios, { API } from "../../services/apiClient";
import { Pill, fmtTime } from "./rfidShared";
import GateReviewDetail from "./GateReviewDetail";
import usePolling from "./usePolling";
import { useLoadTurn } from "../../hooks/useLiveList";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika
import { CASE_KIND, CASE_STATUS, CASE_VERDICT, DIRECTION, VERDICT, codesText, errorText } from "./u300Labels";

const KINDS = [{ value: "", label: "Semua jenis" }, ...Object.entries(CASE_KIND).map(([value, label]) => ({ value, label }))];

export default function GateReviewQueue({ whId, devices = [] }) {
  const [rows, setRows] = useState([]);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");   // galat MUAT: dihapus muat yang berhasil (polling, sinyal)
  const [aksiError, setAksiError] = useState("");   // ulasan akhir I3 — "Muat lebih lama" gagal: sampai ditutup/diulang
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("open");
  const [verdict, setVerdict] = useState("");
  const [kind, setKind] = useState("");
  const [deviceId, setDeviceId] = useState("");
  const [openId, setOpenId] = useState(null);
  // FIX-7 (B3b LST-09) — kursor `next_before` dari server kini dipakai: "Muat lebih lama" menambah 100 kasus berikutnya
  // (dulu baris ke-101 dst. tak terjangkau tanpa tanda). Halaman pertama tetap dimuat ulang otomatis; kasus lama yang
  // sudah dimuat disimpan terpisah (`older`) sampai saringan berubah.
  const [nextBefore, setNextBefore] = useState(null);
  const [older, setOlder] = useState([]);
  const [olderNext, setOlderNext] = useState(null);
  const [olderBusy, setOlderBusy] = useState(false);
  const filterParams = useCallback(() => {
    const params = { status, limit: 100 };
    if (whId) params.warehouse_id = whId;
    if (verdict) params.verdict = verdict;
    if (kind) params.kind = kind;
    if (deviceId) params.device_id = deviceId;
    return params;
  }, [whId, status, verdict, kind, deviceId]);
  useEffect(() => { setOlder([]); setOlderNext(null); }, [filterParams]);
  // Fix ronde 1 — giliran muat: jawaban diam dengan saringan lama dibuang; spinner muat biasa tidak dipadamkan muat lain.
  const loadTurn = useLoadTurn();
  const load = useCallback(async (quiet = false) => {
    const turn = loadTurn({ quiet });
    if (!turn.quiet) setLoading(true);
    try {
      const params = { status, limit: 100 };
      if (whId) params.warehouse_id = whId;
      if (verdict) params.verdict = verdict;
      if (kind) params.kind = kind;
      if (deviceId) params.device_id = deviceId;
      const [r, s] = await Promise.all([
        axios.get(`${API}/rfid/v2/ops/reviews`, { params }),
        axios.get(`${API}/rfid/v2/ops/reviews/summary`, { params: whId ? { warehouse_id: whId } : {} }),
      ]);
      if (!turn.current()) return true;
      setRows(r.data.reviews || []); setSummary(s.data); setError("");
      setNextBefore(r.data.next_before || null);
      return true;
    } catch (e) {
      if (!turn.current()) return true;
      setError(errorText(e)); return false;
    } finally { if (turn.end()) setLoading(false); }
  }, [whId, status, verdict, kind, deviceId, loadTurn]);
  useEffect(() => { load(); }, [load]);
  usePolling(async () => { if (!(await load(true))) throw new Error("antrean"); },
    { intervalMs: 30000, maxMs: 120000, immediate: false, enabled: !openId }, [load]);
  // DS-T17 — sinyal `rfid` (lintasan final, kasus baru, aksi periksa): muat ulang diam; polling 30 dtk tetap jaring pengaman.
  useRfidLive(RFID_TOPICS.review, () => load(true));
  const loadOlder = async () => {
    const before = older.length ? olderNext : nextBefore;
    if (!before) return;
    setOlderBusy(true); setAksiError("");
    try {
      const r = await axios.get(`${API}/rfid/v2/ops/reviews`, { params: { ...filterParams(), before } });
      setOlder((prev) => [...prev, ...(r.data.reviews || [])]);
      setOlderNext(r.data.next_before || null);
    } catch (e) { setAksiError(errorText(e)); } finally { setOlderBusy(false); }
  };
  const shownIds = new Set(rows.map((c) => c.case_id));
  const allRows = [...rows, ...older.filter((c) => !shownIds.has(c.case_id))];
  const hasOlder = older.length ? !!olderNext : !!nextBefore;
  const txn = summary?.txn;
  const devOpts = [{ value: "", label: "Semua gerbang" }, ...devices.map((d) => ({ value: d.id, label: d.code || d.name }))];
  const disaring = !!(verdict || kind || deviceId || status !== "open");
  const kosongkan = () => { setStatus("open"); setVerdict(""); setKind(""); setDeviceId(""); };
  const sisa = (c) => (c.rolls || []).filter((x) => ["open", "rescan"].includes(x.state)).length;
  const saringan = "field w-full sm:w-auto";
  return (
    <section className="space-y-3" data-testid="gate-review-queue">
      <p className="text-fs-13 text-kn-text-2" data-testid="gate-review-summary">
        {summary ? `${summary.open ?? 0} belum selesai: ${summary.red ?? 0} merah, ${summary.review ?? 0} kuning. ` : ""}
        Kuning berarti barang boleh jalan. Roll yang cocok sudah dicatat, sisanya menunggu keputusan di sini.</p>
      {txn && (txn.pending + txn.processing + txn.error + txn.gave_up > 0) && (
        <p className="text-fs-13 text-kn-warning-text" data-testid="gate-review-txn">
          Catatan gudang dari gerbang: {txn.pending + txn.processing} sedang diproses, {txn.error} gagal dan diulang otomatis
          {txn.gave_up ? `, ${txn.gave_up} perlu ditekan "Ulangi transaksi"` : ""}.</p>
      )}
      <ListToolbar testId="gate-review-toolbar" count={loading ? "" : `${allRows.length}${hasOlder ? "+" : ""} kasus`}>
        <KNSelect data-testid="gate-review-status" aria-label="Status" value={status} onValueChange={setStatus} options={CASE_STATUS} className={saringan} />
        <KNSelect data-testid="gate-review-verdict-filter" aria-label="Hasil" value={verdict} onValueChange={setVerdict} options={CASE_VERDICT} className={saringan} />
        <KNSelect data-testid="gate-review-kind" aria-label="Jenis" value={kind} onValueChange={setKind} options={KINDS} className={saringan} />
        <KNSelect data-testid="gate-review-device" aria-label="Gerbang" value={deviceId} onValueChange={setDeviceId} options={devOpts} className={saringan} />
      </ListToolbar>
      {error && allRows.length > 0 && <ErrorNotice message={error} onRetry={() => load()} />}
      {aksiError && <ErrorNotice message={aksiError} onDismiss={() => setAksiError("")} testId="gate-review-action-error" />}
      <ResponsiveTable testId="gate-review-list" rows={allRows} rowKey="case_id" rowTestId={(c) => `gate-review-row-${c.case_id}`} what="antrean periksa" loading={loading && !allRows.length} error={allRows.length ? null : error} onRetry={() => load()}
        filtered={disaring} onReset={kosongkan} empty="Tidak ada lintasan yang perlu diperiksa." columns={[
          { key: "created_at", header: "Waktu", render: (c) => <>{fmtTime(c.created_at)}{c.simulated && <span className="block"><Pill color="purple">simulasi</Pill></span>}</> },
          { key: "device_name", header: "Gerbang", mobile: "title", render: (c) => <><b>{c.device_name || CASE_KIND[c.kind]}</b>
            <span className="block text-fs-12 text-kn-text-2">{[DIRECTION[c.direction], (c.sources || []).map((x) => x.display_ref).join(", ") || "tanpa dokumen"].filter(Boolean).join(", ")}</span></> },
          { key: "verdict", header: "Hasil", mobile: "badge", render: (c) => { const v = VERDICT[c.verdict] || VERDICT.UNKNOWN; return <><Pill color={v.color}>{v.short}</Pill>
            {c.latch_open && <span className="block text-fs-12 font-semibold text-kn-danger-text">gate terkunci</span>}
            {c.status !== "open" && <span className="block text-fs-12 text-kn-success-text">selesai</span>}</>; } },
          { key: "reason_codes", header: "Alasan", wrap: true, mobileWrap: true, lebar: 300, render: (c) => codesText(c.reason_codes) || null },
          { key: "sisa", header: "Roll perlu tindakan", align: "right", render: sisa },
        ]} actions={(c) => <Button kecil testId={`gate-review-open-${c.case_id}`} onClick={() => setOpenId(c.case_id)}>Periksa</Button>} />
      {hasOlder && !loading && (
        <div data-testid="gate-review-more" role="status" className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-text-2">
          <span>Menampilkan {allRows.length} kasus terbaru. Masih ada yang lebih lama.</span>
          <Button kecil sibuk={olderBusy} onClick={loadOlder} testId="gate-review-more-btn">Muat lebih lama</Button>
        </div>
      )}
      {openId && (
        <DetailModal open onClose={() => setOpenId(null)} size="xl" label="Rincian antrean periksa gerbang"
          testId="gate-review-modal" framed showClose={false}>
          <GateReviewDetail caseId={openId} onClose={() => setOpenId(null)} onChanged={() => load()} />
        </DetailModal>
      )}
    </section>
  );
}
