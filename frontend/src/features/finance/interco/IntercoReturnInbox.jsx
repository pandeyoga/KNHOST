import { useCallback, useEffect, useState } from "react";
import { Inbox, Check, Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency } from "../../../utils/formatters";
import { DispositionRow, DispositionActionBar } from "../../sales/ReturnDispositionPanel";
import LoadingLine from "../../../components/LoadingLine";
import ErrorNotice from "../../../components/ErrorNotice";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";

const errText = (e) => e.response?.data?.detail?.message || e.response?.data?.detail || e.message;
const ST = { draft: "Menunggu diterima", approved: "Diterima · tunggu barang" };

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
  if (!rows.length) return <p className="text-fs-12 text-kn-text-2" data-testid="ic-inbox-incoming-empty">Tidak ada retur internal yang menunggu diterima.</p>;
  return (
    <div className="space-y-2">
      {rows.map((r) => (
        <div key={r.id} className="rounded-lg border border-kn-divider bg-white p-3 text-fs-12" data-testid={`ic-inbox-incoming-${r.id}`}>
          <div className="flex flex-wrap items-center gap-2">
            <b className="font-mono">{r.number}</b>
            <span className="text-kn-text-2">dari {r.buyer_entity_name} · kembar {r.counterpart_number} · {r.doc_date}</span>
            <span className="rounded-full bg-kn-warning-soft px-2 py-0.5 font-semibold text-kn-warning-text">{ST[r.status] || r.status}</span>
            <span className="rounded-full bg-kn-action-soft px-2 py-0.5 text-kn-action">Wajib diterima</span>
            <b className="ml-auto">{formatCurrency(r.grand_total || 0)}</b>
          </div>
          <p className="mt-1 text-kn-neutral">{(r.items || []).map((i) => `${i.product_name || i.sku} ${i.quantity} ${i.unit}`).join(" · ")}</p>
          <p className="text-kn-text-2">Alasan: {r.reason}{r.source_sales_return_number ? ` · kasus ${r.source_sales_return_number}` : ""}
            {r.warehouse_transfer_code ? ` · tugas gudang ${r.warehouse_transfer_code} (${r.warehouse_transfer_status})` : ""}</p>
          {canAct && (
            <div className="mt-2 flex flex-wrap gap-2">
              {r.status === "draft" && <button type="button" data-testid={`ic-inbox-accept-${r.id}`} onClick={() => act(r, "approve")}
                disabled={busy === r.id} className="primary-button btn-sm"><Check size={12} /> Terima retur</button>}
              {r.status === "approved" && !r.warehouse_transfer_code && <button type="button" data-testid={`ic-inbox-task-${r.id}`} onClick={() => act(r, "warehouse-task")}
                disabled={busy === r.id} className="secondary-button btn-sm"><Truck size={12} /> Terbitkan tugas gudang</button>}
            </div>
          )}
        </div>
      ))}
      {msg && <p className="text-fs-12 text-kn-danger-text" data-testid="ic-inbox-msg">{msg}</p>}
    </div>
  );
}

function CaseCard({ c, canAct, onDone }) {
  const [sel, setSel] = useState([]);
  const [photos, setPhotos] = useState(c.photos || []);
  const imgs = photos.filter((a) => (a.content_type || "").startsWith("image/"));
  const toggle = (id) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  return (
    <div className="rounded-lg border border-kn-divider bg-white p-3" data-testid={`ic-inbox-case-${c.return_id}`}>
      <p className="mb-1 text-fs-12 font-semibold">Kasus {c.return_number} · batas retur supplier {c.supplier_window_days} hari dari terima</p>
      <div className="overflow-x-auto">
        <table className="w-full text-fs-12"><tbody className="divide-y divide-kn-divider">
          {c.rows.map((r) => <DispositionRow key={r.roll_id} r={r} checked={sel.includes(r.roll_id)} onToggle={() => toggle(r.roll_id)} />)}
        </tbody></table>
      </div>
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
    // G1-32 — tab Retur Masuk dibungkus kartu seperti tab lain (dulu teks lepas di latar halaman).
    <div className="section-card"><div className="section-body space-y-4" data-testid="ic-return-inbox">
      {err && <ErrorNotice message={err} onRetry={load} testId="ic-inbox-error" />}
      <div>
        <h3 className="mb-2 inline-flex items-center gap-1.5 text-fs-13 font-semibold"><Inbox size={15} /> Retur internal masuk ({data.counts.incoming || 0})</h3>
        <IncomingList rows={data.incoming} canAct={canAct} onDone={load} />
      </div>
      <div>
        <h3 className="mb-2 text-fs-13 font-semibold">Roll menunggu keputusan ({data.counts.rolls || 0})</h3>
        {!data.cases.length && <p className="text-fs-12 text-kn-text-2" data-testid="ic-inbox-cases-empty">Tidak ada roll yang menunggu keputusan simpan / retur supplier / buang BS.</p>}
        <div className="space-y-3">{data.cases.map((c) => <CaseCard key={c.return_id} c={c} canAct={canAct} onDone={load} />)}</div>
      </div>
    </div></div>
  );
}
