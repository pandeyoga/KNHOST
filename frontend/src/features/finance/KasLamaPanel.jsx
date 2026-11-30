/**
 * KasLamaPanel (G4-B T4, keputusan pemilik B5) — Kas & Bank › Rekening & Saldo: kas lama TANPA rekening di PT yang sudah
 * punya dua rekening sejenis tidak ikut rekening mana pun, jadi opname & isi ulang jenis itu tertahan. Panel ini
 * menampilkan keadaan itu per jenis kas (jumlah, bersih, kalimat penahan) dan — bagi pemegang kelola rekening
 * (`cash.configure`) — pop-up "Tetapkan rekening": Finance memilih rekeningnya; server hanya menautkan kas itu ke rekening
 * terpilih (tanpa jurnal, buku besar tetap). Kas yang tertahan karena PT sudah memakai akun per rekening ditulis apa
 * adanya (butuh keputusan jurnal pindah akun).
 *
 * Props: `{ entityId, canConfigure, reloadKey, onDone(msg) }` — `entityId` satu PT (kosong / "all" → tidak menggambar apa
 * pun; penetapan per PT). Sumber: `GET /bank-accounts/kas-lama`, `POST /bank-accounts/kas-lama/tetapkan`
 * (`backend/routers/bank.py`).
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Link2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import FormModal from "../../components/FormModal";
import ErrorNotice from "../../components/ErrorNotice";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency } from "../../utils/formatters";

/** Kalimat ringkas satu jenis kas yang ambigu (dipakai layar & uji). */
export const kalimatKasLama = (it) =>
  `${it.jumlah} kas lama ${it.label} tanpa rekening (bersih ${formatCurrency(it.bersih)}) belum ikut rekening mana pun.`;

function TetapkanModal({ entityId, item, onClose, onSaved }) {
  const pilihan = item.rekening || [];
  const [rekening, setRekening] = useState(pilihan.length === 1 ? pilihan[0].id : "");
  const [catatan, setCatatan] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const intent = useIntentKey("kaslama");
  const dipilih = pilihan.find((r) => r.id === rekening);
  const bisa = item.dapat_ditetapkan || { jumlah: 0, bersih: 0 };

  const simpan = async () => {
    if (!rekening || busy) return;
    setBusy(true); setError("");
    const body = { entity_id: entityId, cash_type: item.cash_type, account_id: rekening,
      ...(catatan.trim() ? { catatan: catatan.trim() } : {}) };
    try {
      const r = await intent.send(body, (k) => moneyPost(`${API}/bank-accounts/kas-lama/tetapkan`, body, k));
      onSaved(r.data?.pesan || "Kas lama ditetapkan.");
    } catch (e) {
      setError(apiErrorText(e, "Kas lama belum bisa ditetapkan."));
    } finally { setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} title={`Tetapkan rekening kas lama — ${item.label}`} icon={Link2} size="md"
      testId="kas-lama-modal" busy={busy} error={error} onSubmit={simpan} submitLabel="Tetapkan rekening"
      submitDisabled={!rekening} submitTestId="kas-lama-submit">
      <div className="space-y-3">
        <p className="text-fs-13 text-kn-text">
          {bisa.jumlah} kas lama tanpa rekening (bersih <b className="tabular-nums">{formatCurrency(bisa.bersih)}</b>) akan
          dicatat milik rekening yang dipilih. Saldo rekening itu bertambah sebesar nilai bersih tadi; buku besar tidak berubah
          (tanpa jurnal).
        </p>
        <fieldset className="space-y-1.5" data-testid="kas-lama-pilihan">
          <legend className="field-label">Rekening {item.label} *</legend>
          {pilihan.map((r) => (
            <label key={r.id} className="flex items-center gap-2 text-fs-13 text-kn-text">
              <input type="radio" name="kas-lama-rekening" value={r.id} checked={rekening === r.id}
                data-testid={`kas-lama-rek-${r.id}`} onChange={() => setRekening(r.id)} />
              {r.name}
            </label>
          ))}
        </fieldset>
        <div>
          <label className="field-label" htmlFor="kas-lama-catatan">Catatan (opsional)</label>
          <input id="kas-lama-catatan" className="field" data-testid="kas-lama-catatan" value={catatan} maxLength={300}
            onChange={(e) => setCatatan(e.target.value)} placeholder="Mis. kas lama ini milik kas kecil gudang" />
        </div>
        {item.tertahan?.jumlah > 0 && (
          <p className="text-fs-12 text-kn-warning-text" data-testid="kas-lama-modal-tertahan">{item.alasan_tertahan}</p>
        )}
        {dipilih && (
          <p className="text-fs-12 text-kn-text-2" data-testid="kas-lama-ringkas">
            Rekening terpilih: {dipilih.name}. Sesudah ditetapkan, opname dan isi ulang {item.label} bisa dijalankan lagi.
          </p>
        )}
      </div>
    </FormModal>
  );
}

export default function KasLamaPanel({ entityId, canConfigure = false, reloadKey = 0, onDone }) {
  const scoped = Boolean(entityId) && entityId !== "all";
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  const [buka, setBuka] = useState(null);   // butir yang sedang ditetapkan

  const load = useCallback(async () => {
    if (!scoped) { setItems([]); return; }
    try {
      const r = await axios.get(`${API}/bank-accounts/kas-lama`, { params: { entity_id: entityId } });
      setItems(Array.isArray(r.data?.items) ? r.data.items : []);
      setError("");
    } catch (e) {
      setItems([]);
      setError(e?.response?.status === 403 ? "" : apiErrorText(e, "Keadaan kas lama tidak bisa dimuat."));
    }
  }, [entityId, scoped]);
  useEffect(() => { load(); }, [load, reloadKey]);

  if (!scoped || (!items.length && !error)) return null;
  return (
    <div className="mb-3 space-y-2" data-testid="kas-lama-panel">
      <ErrorNotice message={error} onRetry={load} testId="kas-lama-error" />
      {items.map((it) => (
        <div key={it.cash_type} className="notice-bar warning flex-wrap" role="status" data-testid={`kas-lama-${it.cash_type}`}>
          <AlertTriangle size={14} aria-hidden="true" />
          <span className="flex-1">
            {kalimatKasLama(it)} Opname dan isi ulang {it.label} PT ini tertahan sampai rekeningnya ditetapkan.
            {it.tertahan?.jumlah > 0 && <span className="block" data-testid={`kas-lama-${it.cash_type}-tertahan`}>{it.alasan_tertahan}</span>}
          </span>
          {canConfigure && it.dapat_ditetapkan?.jumlah > 0 && (
            <button type="button" className="secondary-button btn-sm" data-testid={`kas-lama-${it.cash_type}-tetapkan`}
              onClick={() => setBuka(it)}>Tetapkan rekening</button>
          )}
        </div>
      ))}
      {buka && (
        <TetapkanModal entityId={entityId} item={buka} onClose={() => setBuka(null)}
          onSaved={async (msg) => { setBuka(null); await load(); onDone?.(msg); }} />
      )}
    </div>
  );
}
