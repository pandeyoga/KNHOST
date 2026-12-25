import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";
import { canCurrent } from "../../config/roles";

const TREAT = { bs: "Masuk stok BS", dispose: "Dibuang" };

// CUT-01/04/05 — pratinjau & proses pecah roll cutloss setelah QC, lalu SJ potongan baik.
export default function CutlossSplitPanel({ ret, c, onDone }) {
  const [pv, setPv] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const split = c.split || {};
  const can = canCurrent("sales_return", "split_cutloss");
  const call = async (fn) => { setBusy(true); setErr(""); try { await fn(); } catch (e) { setErr(apiErrorText(e)); } finally { setBusy(false); } };
  const preview = () => call(async () => setPv((await axios.get(`${API}/sales-returns/${ret.id}/cutloss/${c.id}/split-preview`)).data));
  const run = () => call(async () => { await axios.post(`${API}/sales-returns/${ret.id}/cutloss/${c.id}/split`); setPv(null); onDone(); });
  const sj = () => call(async () => { await axios.post(`${API}/sales-returns/${ret.id}/cutloss/${c.id}/return-shipment`); onDone(); });
  return (
    <div className="space-y-1" data-testid={`cutloss-split-${c.id}`}>
      {c.treatment && <p data-testid={`cutloss-treatment-badge-${c.id}`}>{TREAT[c.treatment]}</p>}
      {split.status === "done" ? (
        <div data-testid={`cutloss-split-done-${c.id}`}>
          <p>Dipecah: {split.summary}</p>
          <p className="text-fs-12 text-kn-text-2">{split.pieces.map((p) => p.roll_no).join(", ")}</p>
          {split.shipment_no ? <p data-testid={`cutloss-sj-${c.id}`} className="text-kn-success-text">Surat jalan {split.shipment_no}</p>
            : can && split.pieces.some((p) => p.kind === "good") && <Button kecil sibuk={busy} testId={`cutloss-sj-button-${c.id}`} onClick={sj}>Buat surat jalan potongan baik</Button>}
        </div>
      ) : c.roll_id && can && (
        <>
          {!pv && <Button kecil sibuk={busy} testId={`cutloss-preview-${c.id}`} onClick={preview}>Lihat potongannya</Button>}
          {pv && <div className="space-y-1.5" data-testid={`cutloss-preview-box-${c.id}`}>
            <p>{pv.roll_no}: {pv.summary}</p>
            <div className="flex gap-1" aria-hidden="true">{pv.pieces.map((p, i) => (
              <span key={i} style={{ flexGrow: p.qty }} className={`h-2 rounded ${p.kind === "good" ? "bg-kn-success-solid" : p.treatment === "bs" ? "bg-kn-warning-text" : "bg-kn-danger"}`} title={`${p.from}–${p.to}: ${p.label}`} />))}</div>
            <span className="flex flex-wrap gap-2">
              <Button kecil onClick={() => setPv(null)} testId={`cutloss-split-cancel-${c.id}`}>Batal</Button>
              <Button kecil sibuk={busy} testId={`cutloss-split-confirm-${c.id}`} onClick={run}>Potong rollnya</Button>
            </span>
          </div>}
        </>
      )}
      <ErrorNotice message={err} testId={`cutloss-split-error-${c.id}`} />
    </div>
  );
}
