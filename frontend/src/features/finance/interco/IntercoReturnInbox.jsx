import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import { DispositionActionBar, TabelNasibRoll } from "../../sales/ReturnDispositionPanel";
import Button from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import LoadingLine from "../../../components/LoadingLine";
import ErrorNotice from "../../../components/ErrorNotice";
import EmptyState from "../../../components/EmptyState";
import { Kotak } from "../../../components/Kotak";
import ListToolbar from "../../../components/ListToolbar";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import { perluTugasGudang } from "./intercoApi";

const errText = (e) => e.response?.data?.detail?.message || e.response?.data?.detail || e.message;
const ST = { draft: ["Menunggu diterima", "warning"], approved: ["Diterima, menunggu barang", "info"] };
const TUGAS = { completed: "selesai", cancelled: "dibatalkan", rejected: "ditolak" };
const KOLOM_MASUK = [
  { key: "number", header: "Nomor", render: (r) => <><b>{r.number}</b><span className="block text-fs-12 font-normal text-kn-text-2">Pasangan {r.counterpart_number}</span></> },
  { key: "dari", header: "Dari", mobile: "subtitle", render: (r) => `${r.buyer_entity_name}, ${formatDate(r.doc_date)}` },
  { key: "barang", header: "Barang", wrap: true, mobileWrap: true, render: (r) => (r.items || []).map((i) => `${i.product_name || i.sku} ${formatQty(i.quantity)} ${i.unit}`).join(", ") },
  { key: "alasan", header: "Alasan", wrap: true, mobileWrap: true, render: (r) => [r.reason, r.source_sales_return_number && `kasus ${r.source_sales_return_number}`,
    r.warehouse_transfer_code && `tugas gudang ${r.warehouse_transfer_code} ${TUGAS[r.warehouse_transfer_status] || "berjalan"}`].filter(Boolean).join(", ") },
  { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (r) => formatCurrency(r.grand_total || 0) },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge tone={(ST[r.status] || [])[1] || "neutral"} label={(ST[r.status] || ["Lainnya"])[0]} /> },
];

function IncomingList({ rows, canAct, onDone }) {
  const [msg, setMsg] = useState("");
  // PK-12 — terima retur (jurnal pembalik) / tugas gudang: satu niat = satu Idempotency-Key; tombol baris mati
  // selama menunggu jawaban.
  const [busy, setBusy] = useState("");
  const acceptIntent = useIntentKey("icr-terima");
  const taskIntent = useIntentKey("icr-tugas");
  const act = async (r, path) => {
    if (busy) return;
    setMsg(""); setBusy(r.id);
    const intent = path === "approve" ? acceptIntent : taskIntent;
    try {
      await intent.send({ id: r.id, aksi: path, note: "" },
        (k) => moneyPost(`${API}/interco/returns/${r.id}/${path}`, { note: "" }, k));
      onDone();
    }
    catch (e) { setMsg(errText(e)); }
    finally { setBusy(""); }
  };
  return (
    <div className="space-y-2">
      <ErrorNotice message={msg} onDismiss={() => setMsg("")} testId="ic-inbox-msg" />
      <ResponsiveTable testId="ic-inbox-incoming" what="retur antar-PT" empty="Tidak ada retur antar-PT yang menunggu diterima." rows={rows} rowTestId={(r) => `ic-inbox-incoming-${r.id}`} columns={KOLOM_MASUK}
        actions={canAct ? (r) => {
          if (r.status === "draft") return <Button kecil jenis="utama" sibuk={busy === r.id} testId={`ic-inbox-accept-${r.id}`} onClick={() => act(r, "approve")}>Terima retur</Button>;
          if (perluTugasGudang(r)) return <Button kecil sibuk={busy === r.id} testId={`ic-inbox-task-${r.id}`} onClick={() => act(r, "warehouse-task")}>Buat tugas gudang</Button>;
          return null;
        } : undefined} />
    </div>
  );
}

function CaseCard({ c, canAct, onDone }) {
  const [sel, setSel] = useState([]);
  const [photos, setPhotos] = useState(c.photos || []);
  const imgs = photos.filter((a) => (a.content_type || "").startsWith("image/"));
  const toggle = (id) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  return (
    <div className="border-t border-kn-divider pt-3 first:border-0 first:pt-0" data-testid={`ic-inbox-case-${c.return_id}`}>
      <p className="mb-2 text-fs-14 font-semibold">Kasus {c.return_number}, batas retur ke pemasok {c.supplier_window_days} hari sejak terima</p>
      <TabelNasibRoll testId={`ic-inbox-rolls-${c.return_id}`} rows={c.rows} sel={sel} onToggle={(r) => toggle(r.roll_id)} />
      {canAct && sel.length > 0 && (
        <DispositionActionBar returnId={c.return_id} imgs={imgs} stage="supplier_pending" sel={sel} rows={c.rows}
          onDone={() => { setSel([]); onDone(); }} onPhoto={() => axios.get(`${API}/return-dispositions/inbox`)
            .then((x) => setPhotos((x.data.cases.find((k) => k.return_id === c.return_id) || {}).photos || photos))} />
      )}
    </div>
  );
}

// LN-093 — meja PT pemasok (CST): terima retur internal wajib + putuskan nasib roll tanpa akses ke PT pengembali.
export default function IntercoReturnInbox({ entityId, canAct }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  // 23 Okt — dulu kosong total selama memuat, dan galat muat DITELAN jadi daftar kosong ("tidak ada retur")
  // sehingga PT pemasok mengira tak ada yang perlu diputus.
  const load = useCallback(() => {
    setErr("");
    axios.get(`${API}/return-dispositions/inbox`, { params: entityId ? { entity_id: entityId } : {} })
      .then((r) => setData(r.data)).catch((e) => { setErr(e); setData((d) => d || { incoming: [], cases: [], counts: {} }); });
  }, [entityId]);
  useEffect(() => { load(); }, [load]);
  if (!data) return <LoadingLine text="Memuat retur internal…" testId="ic-inbox-loading" />;
  return (
    <div className="space-y-4" data-testid="ic-return-inbox">
      {err && <ErrorNotice message={err} onRetry={load} testId="ic-inbox-error" />}
      <div>
        <ListToolbar judul="Retur antar-PT masuk, wajib diterima" count={`${data.counts.incoming || 0} retur`} />
        <IncomingList rows={data.incoming} canAct={canAct} onDone={load} />
      </div>
      <Kotak judul={`Roll menunggu keputusan (${data.counts.rolls || 0})`}>
        {!data.cases.length && <EmptyState testId="ic-inbox-cases-empty" title="Tidak ada roll yang menunggu keputusan." text="Roll retur antar-PT yang perlu disimpan, diretur ke pemasok, atau dibuang tampil di sini." />}
        <div className="space-y-3">{data.cases.map((c) => <CaseCard key={c.return_id} c={c} canAct={canAct} onDone={load} />)}</div>
      </Kotak>
    </div>
  );
}
