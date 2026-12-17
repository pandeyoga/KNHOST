import { useEffect, useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import axios, { API } from "../../../../services/apiClient";
import { apiErrorText } from "../../../../utils/apiError";
import MobileTokoPicker from "../MobileTokoPicker";
import QrCameraScan from "./QrCameraScan";
import FilterChips from "../../../../components/FilterChips";
import KNSelect from "../../../../components/KNSelect";
import PrecheckRollCard from "./PrecheckRollCard";
import PrecheckResult from "./PrecheckResult";
import { estBatasText, rollIssues } from "./qc2Text";

/** Pemeriksaan awal retur di HP (spec §5.5(1)): toko → tempat → alasan → pindai roll → kartu roll → ajukan.
 *  Foto disimpan lokal; retur dibuat per pesanan, foto diunggah per roll, lalu tiap retur diajukan.
 *  Gagal di tengah = keadaan dipertahankan, ulang melanjutkan dari retur yang sudah terbuat. */
export default function MobileReturnPrecheck({ meta: metaProp = null, entityId = "", onBack, onDone }) {
  const [meta, setMeta] = useState(metaProp);
  const [cust, setCust] = useState(null);
  const [place, setPlace] = useState("toko");
  const [whs, setWhs] = useState([]);
  const [wh, setWh] = useState("");
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");
  const [rolls, setRolls] = useState([]);
  const [scanMsg, setScanMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [created, setCreated] = useState(null);   // retur yang sudah lahir (bertahan antar percobaan)
  const [result, setResult] = useState(null);
  const upDone = useRef(new Set());
  const subDone = useRef(new Set());
  useEffect(() => { if (!meta) axios.get(`${API}/sales-returns-precheck/meta`).then((r) => setMeta(r.data)).catch((e) => setErr(apiErrorText(e))); }, [meta]);
  useEffect(() => {
    if (place === "gudang" && !whs.length) axios.get(`${API}/warehouses`).then((r) => setWhs(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => {});
  }, [place, whs.length]);
  const foto = meta?.foto_min ?? 0;
  const locked = !!created;

  const scan = async (code, cara) => {
    if (!cust || locked) return;
    setScanMsg(null);
    try {
      const { data } = await axios.get(`${API}/sales-returns-precheck/lookup`, { params: { code, customer_id: cust.id } });
      if (rolls.some((r) => r.roll_id === data.roll_id)) { setScanMsg({ ok: false, text: `Roll ${data.roll_no} sudah dipindai.` }); return; }
      setRolls((rs) => [...rs, { ...data, scan_method: cara, hangtag_ok: true, label_ok: true, cut: false, est: "", photos: [] }]);
      setScanMsg({ ok: true, text: `Roll ${data.roll_no} ditambahkan.` });
    } catch (e) { setScanMsg({ ok: false, text: apiErrorText(e, "Roll tidak bisa dicari.") }); }
  };
  const ubah = (id, patch) => setRolls((rs) => rs.map((r) => (r.roll_id === id ? { ...r, ...patch } : r)));
  const masalah = rolls.flatMap((r) => [...rollIssues(r, foto).map((k) => `Roll ${r.roll_no}: ${k}`), ...(estBatasText(r) ? [estBatasText(r)] : [])]);
  const siap = !!cust && !!reason && rolls.length > 0 && !masalah.length && (place === "toko" || !!wh) && !busy;

  const ajukan = async () => {
    setBusy(true); setErr("");
    try {
      let made = created;
      if (!made) {
        const body = { customer_id: cust.id, place, warehouse_id: place === "gudang" ? wh : "", complaint_code: reason, notes,
          rolls: rolls.map((r) => ({ roll_id: r.roll_id, scan_method: r.scan_method, hangtag_ok: r.hangtag_ok, label_ok: r.label_ok, cut: r.cut, est_length: r.cut ? Number(r.est) : null })) };
        made = (await axios.post(`${API}/sales-returns-precheck`, body)).data.returns;
        setCreated(made);
      }
      for (const ret of made) {
        for (const no of ret.roll_nos || []) {
          const roll = rolls.find((r) => r.roll_no === no);
          for (let i = 0; i < (roll?.photos || []).length; i += 1) {
            const key = `${ret.id}:${roll.roll_id}:${i}`;
            if (upDone.current.has(key)) continue;
            const fd = new FormData(); fd.append("file", roll.photos[i]); fd.append("roll_id", roll.roll_id);
            await axios.post(`${API}/sales-returns/${ret.id}/attachments`, fd);
            upDone.current.add(key);
          }
        }
        if (!subDone.current.has(ret.id)) { await axios.post(`${API}/sales-returns/${ret.id}/submit`); subDone.current.add(ret.id); }
      }
      setResult(made);
    } catch (e) { setErr(apiErrorText(e, "Pemeriksaan awal gagal dikirim.")); } finally { setBusy(false); }
  };

  if (result) return <PrecheckResult returns={result} place={place} warehouseId={wh} onDone={onDone} />;
  return (
    <div className="space-y-2 p-3" data-testid="m-rqc-precheck">
      <button type="button" className="m-subpage-back" onClick={onBack} data-testid="m-rqc-back"><ArrowLeft size={17} /> Retur</button>
      <div className="m-card space-y-2 p-3">
        <p className="text-[13px] font-bold">1. Toko dan tempat pemeriksaan</p>
        {locked ? <p className="text-[12.5px]" data-testid="m-rqc-cust">{cust?.name}</p>
          : <MobileTokoPicker entityId={entityId} value={cust} onPick={(c) => { setCust(c); setRolls([]); }} onClear={() => { setCust(null); setRolls([]); }} testId="m-rqc-toko" />}
        <FilterChips testId="m-rqc-place" ariaLabel="Tempat pemeriksaan" value={place} onChange={setPlace}
          options={[["toko", "Di toko"], ["gudang", "Di gudang terdekat"]].map(([key, label]) => ({ key, label, disabled: locked }))} />
        {place === "gudang" && (
          <KNSelect className="field w-full" value={wh} disabled={locked} onValueChange={(v) => setWh(v || "")} data-testid="m-rqc-warehouse"
            placeholder="Pilih gudang…" options={[{ value: "", label: "Pilih gudang…" }, ...whs.map((w) => ({ value: w.id, label: w.name }))]} />
        )}
        <KNSelect className="field w-full" value={reason} disabled={locked} onValueChange={(v) => setReason(v || "")} data-testid="m-rqc-reason"
          placeholder="Alasan retur…" options={[{ value: "", label: "Alasan retur…" }, ...(meta?.alasan || []).map((a) => (
            { value: a.value, label: `${a.label} · Ongkir ditanggung ${a.ongkir_ditanggung === "pelanggan" ? "pelanggan" : "KN"}` }))]} />
        <textarea className="form-input w-full" rows={2} placeholder="Catatan (boleh kosong)" value={notes} disabled={locked} onChange={(e) => setNotes(e.target.value)} data-testid="m-rqc-notes" />
      </div>
      <div className="m-card space-y-2 p-3">
        <p className="text-[13px] font-bold">2. Pindai roll yang dikembalikan</p>
        {!cust && <p className="text-[11.5px] m-muted" data-testid="m-rqc-scan-hint">Pilih toko dulu.</p>}
        <QrCameraScan onCode={scan} disabled={!cust || locked} />
        {scanMsg && <p className={`text-[12px] ${scanMsg.ok ? "text-[#1B7F4B]" : "text-[#A8221A]"}`} data-testid="m-rqc-scan-msg">{scanMsg.text}</p>}
      </div>
      {rolls.map((r) => <PrecheckRollCard key={r.roll_id} roll={r} locked={locked} onChange={(p) => ubah(r.roll_id, p)} onRemove={() => setRolls((rs) => rs.filter((x) => x.roll_id !== r.roll_id))} />)}
      {rolls.length > 0 && masalah.length > 0 && (
        <ul className="m-card list-disc space-y-0.5 p-3 pl-6 text-[12px] text-[#A8221A]" data-testid="m-rqc-issues">{masalah.map((m) => <li key={m}>{m}</li>)}</ul>
      )}
      {err && <div className="notice-bar danger text-xs" data-testid="m-rqc-error">{err}</div>}
      <button type="button" className="primary-button w-full py-3" disabled={!siap} onClick={ajukan} data-testid="m-rqc-submit">{busy ? "Mengirim…" : locked ? "Lanjutkan pengiriman" : "Ajukan"}</button>
    </div>
  );
}
