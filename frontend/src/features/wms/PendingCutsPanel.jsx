/**
 * PendingCutsPanel (WM-02) — antrean potong: reservasi panjang di roll induk yang belum
 * dipotong fisik. Konfirmasi potong (panjang aktual + waste) melahirkan roll anak tanpa tag.
 */
import { useEffect, useState } from "react";
import { Scissors, Printer } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { printCutChildLabels } from "../../utils/rollLabels";
import DecimalInput from "../../components/DecimalInput";
import { parseDecimal } from "../../utils/decimalInput";
import { askConfirm } from "../../services/confirmService";
import { formatQty } from "../../utils/formatters";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import { RFID_TOPICS, useRfidLive } from "../rfid/useRfidLive";   // DS-T17 — data seketika
import { PrintRfidButton } from "../rfid/PrintRfidDialog";   // Paket B — label RFID roll anak hasil potong
import { CetakUlangButton } from "../rfid/CetakUlangDialog";   // G1-B — centang roll lalu cetak ulang

const nf = new Intl.NumberFormat("id-ID");

export default function PendingCutsPanel({ whId }) {
  const [items, setItems] = useState([]);
  const [form, setForm] = useState({});
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastChild, setLastChild] = useState(null);

  // DS-T17 — `{quiet}` (sinyal `rfid`/`inventory`): tanpa pesan galat; daftar lama tetap bila muat ulang diam gagal.
  const load = async (opts) => {
    try {
      const r = await axios.get(`${API}/inventory/pending-cuts`);
      setItems((r.data.items || []).filter((i) => !whId || i.warehouse_id === whId));
    } catch (e) { if (!(opts && opts.quiet === true)) setMsg(e?.response?.data?.detail || "Gagal memuat antrean potong"); }
  };
  useEffect(() => { load(); }, [whId]); // eslint-disable-line react-hooks/exhaustive-deps

  // UAT 24 Okt (audit UI tahap 2) — "Konfirmasi Potong" dulu langsung POST (52 tombol, tanpa dialog); isian tanpa label
  // dengan desimal titik. Kini DecimalInput (koma) berlabel + konfirmasi ringkas.
  const num = (v) => { const n = parseDecimal(String(v ?? "")); return Number.isNaN(n) ? null : n; };
  const cut = async (it) => {
    const f = form[it.reservation_id] || {};
    const actual = f.actual !== undefined && f.actual !== "" ? num(f.actual) : null;
    const waste = f.waste !== undefined && f.waste !== "" ? (num(f.waste) || 0) : 0;
    const len = actual ?? it.qty;
    if (!(await askConfirm({
      title: `Potong ${it.roll_no} ${formatQty(len)} ${it.unit || ""}?`.replace(/\s+\?$/, "?"),
      message: `Roll anak ${formatQty(len)} ${it.unit || ""} dibuat dari ${it.roll_no}${it.order_number ? ` untuk ${it.order_number}` : ""}`
        + `${waste ? `; susut terbuang ${formatQty(waste)} ${it.unit || ""}` : ""}. Potong fisik tidak bisa dibatalkan.`,
      confirmLabel: "Konfirmasi potong",
    }))) return;
    setBusy(true);
    try {
      const r = await axios.post(`${API}/inventory/rolls/${it.roll_id}/reservations/${it.reservation_id}/cut`, {
        actual_length: actual,
        waste,
        waste_reason: (f.waste_reason || "").trim(),   // FIX-3b (K-B2b-06) — wajib bila susut > batas setelan
      });
      setMsg(`Potong tercatat — roll anak ${r.data.child.roll_no} (${formatQty(r.data.child.length_remaining)} ${r.data.child.unit || it.unit || ""}). Pasang tag/label baru lalu verifikasi sebelum muat.`);
      setLastChild(r.data.child);
      await load();
      await loadKids();
    } catch (e) { setMsg(e?.response?.data?.detail || "Gagal konfirmasi potong"); } finally { setBusy(false); }
  };

  const set = (id, k, v) => setForm((s) => ({ ...s, [id]: { ...(s[id] || {}), [k]: v } }));
  const [kids, setKids] = useState([]);
  const [scan, setScan] = useState({});
  const loadKids = async () => {
    try {
      const r = await axios.get(`${API}/inventory/cut-children-unverified`);
      setKids((r.data.items || []).filter((i) => !whId || i.warehouse_id === whId));
    } catch (_) { /* panel utama sudah menampilkan galat */ }
  };
  useEffect(() => { loadKids(); }, [whId]); // eslint-disable-line react-hooks/exhaustive-deps
  // Review M-10 — sumber dokumen = `cut:<roll induk>` (roll anak induk itu); job RFID terakhir SEMUA tombol layar ini
  // dimuat dalam SATU kueri `source_in` (dulu satu permintaan per baris anak).
  const cutSource = (k) => (k.parent_roll_id ? `cut:${k.parent_roll_id}` : "");
  const parents = [...new Set(kids.map(cutSource).filter(Boolean))];
  const allSource = parents.length === 1 ? parents[0] : "";
  const [lastJobs, setLastJobs] = useState({ bySource: {}, byRoll: {} });
  const srcKey = parents.join(",");
  const loadLastJobs = async () => {
    if (!srcKey) { setLastJobs({ bySource: {}, byRoll: {} }); return; }
    try {
      const r = await axios.get(`${API}/rfid/print-jobs`, { params: { kind: "rfid_tag", source_in: srcKey, limit: 100 } });
      // Review ulang N-5 — per SUMBER (tombol "semua") dan per ROLL anak (job terbaru yang memuat roll itu, bukan job
      // saudara satu induk). Daftar job membawa `items.roll_id` (proyeksi hanya membuang ZPL/hasil).
      const m = { bySource: {}, byRoll: {} };
      (r.data.jobs || []).forEach((j) => {   // terbaru dulu
        if (!m.bySource[j.source]) m.bySource[j.source] = j;
        (j.items || []).forEach((it) => { if (it.roll_id && !m.byRoll[it.roll_id]) m.byRoll[it.roll_id] = j; });
      });
      setLastJobs(m);
    } catch (_) { /* tautan job terakhir hanya pelengkap */ }
  };
  useEffect(() => { loadLastJobs(); }, [srcKey]); // eslint-disable-line react-hooks/exhaustive-deps
  // DS-T17 — data seketika. Ulasan akhir I1 — `pending-cuts` memindai semua gudang (pemuat berat): jarak minimum 5 dtk.
  useRfidLive(RFID_TOPICS.pendingCuts, (o) => Promise.all([load(o), loadKids()]), { minIntervalMs: LIVE_HEAVY_MIN_MS });
  const verify = async (k) => {
    setBusy(true);
    try {
      await axios.post(`${API}/inventory/rolls/${k.id}/verify-identity`, { scanned_code: scan[k.id] || "" });
      setMsg(`Identitas ${k.roll_no} terverifikasi lewat label — siap dimuat.`);
      await loadKids();
    } catch (e) { setMsg(e?.response?.data?.detail || "Verifikasi label gagal"); } finally { setBusy(false); }
  };

  return (
    <section className="section-card" data-testid="pending-cuts-panel">
      <div className="section-head"><h2 className="text-[13px] font-bold flex items-center gap-1.5">
        <Scissors size={15} className="text-[#0058CC]" /> Antrean Potong Roll ({items.length})</h2></div>
      <div className="section-body space-y-2">
        {msg && <div data-testid="pending-cuts-msg" className="flex flex-wrap items-center gap-2 rounded-lg bg-[#F7FAFF] px-3 py-2 text-[12px] font-semibold">
          <span className="flex-1">{msg}</span>
          {lastChild && (
            <button data-testid="cut-print-label-btn" onClick={() => printCutChildLabels([lastChild])}
              className="inline-flex items-center gap-1 rounded-lg bg-[#0058CC] px-3 py-1.5 text-[11px] font-semibold text-white">
              <Printer size={13} /> Cetak Label {lastChild.roll_no} (QR + Barcode)</button>)}
        </div>}
        {items.length === 0 && <p className="text-[12px] text-[#8E8E93]" data-testid="pending-cuts-empty">Tidak ada reservasi yang menunggu dipotong.</p>}
        {items.map((it) => (
          <div key={it.reservation_id} data-testid={`pending-cut-${it.reservation_id}`}
            className="flex flex-wrap items-end gap-2 rounded-lg border border-[#DCE6F5] p-2 text-[12px]">
            <span className="flex-1 min-w-[200px] self-center font-semibold">{it.roll_no} · pesan {nf.format(it.qty)} {it.unit} dari {nf.format(it.parent_length)} {it.unit}{it.order_number ? <span className="font-normal text-[#6B6B73]" data-testid={`pending-cut-so-${it.reservation_id}`}> · untuk {it.order_number}</span> : null}</span>
            <label className="grid gap-0.5">
              <span className="text-[10.5px] font-semibold text-[#6B6B73]">Panjang aktual <span className="font-normal">(opsional)</span></span>
              <DecimalInput data-testid={`pending-cut-actual-${it.reservation_id}`} className="field w-32" suffix={it.unit || ""}
                placeholder={formatQty(it.qty)} value={(form[it.reservation_id] || {}).actual ?? ""}
                onChange={(v) => set(it.reservation_id, "actual", v)} />
            </label>
            <label className="grid gap-0.5">
              <span className="text-[10.5px] font-semibold text-[#6B6B73]" title="Sisa terbuang saat memotong — dicatat sebagai susut">Susut terbuang</span>
              <DecimalInput data-testid={`pending-cut-waste-${it.reservation_id}`} className="field w-28" suffix={it.unit || ""}
                placeholder="0" value={(form[it.reservation_id] || {}).waste ?? ""}
                onChange={(v) => set(it.reservation_id, "waste", v)} />
            </label>
            {Number(num((form[it.reservation_id] || {}).waste) || 0) > 0 && (
              <label className="grid gap-0.5">
                <span className="text-[10.5px] font-semibold text-[#6B6B73]" title="Susut dijurnal sebagai penghapusan persediaan; di atas batas setelan wajib beralasan">Alasan susut (bila di atas batas)</span>
                <input data-testid={`pending-cut-waste-reason-${it.reservation_id}`} className="field w-56"
                  placeholder="mis. ujung kain sobek" value={(form[it.reservation_id] || {}).waste_reason ?? ""}
                  onChange={(e) => set(it.reservation_id, "waste_reason", e.target.value)} />
              </label>
            )}
            <button data-testid={`pending-cut-confirm-${it.reservation_id}`} disabled={busy} onClick={() => cut(it)}
              className="primary-button">
              Konfirmasi Potong
            </button>
          </div>
        ))}
        <div className="flex items-center gap-2 pt-3">
          <h3 className="flex-1 text-[12px] font-bold" data-testid="unverified-kids-title">
            Roll anak menunggu verifikasi identitas ({kids.length})</h3>
          {kids.length > 1 && <PrintRfidButton source={allSource} rollIds={kids.map((k) => k.id)} testId="cut-print-rfid-all"
            lastJob={allSource ? lastJobs.bySource[allSource] || null : null} onCreated={loadLastJobs}
            label={`Label RFID semua (${kids.length})`} className="inline-flex items-center gap-1 rounded-lg border border-[#DCE6F5] px-2.5 py-1 text-[11px] font-semibold"
            title="Cetak label RFID — roll anak hasil potong" />}
          {kids.length > 1 && (
            <button data-testid="label-print-all-btn" onClick={() => printCutChildLabels(kids)}
              className="inline-flex items-center gap-1 rounded-lg border border-[#DCE6F5] px-2.5 py-1 text-[11px] font-semibold">
              <Printer size={12} /> Cetak semua label</button>)}
          <CetakUlangButton rolls={kids.map((k) => ({ ...k, qty: k.length_remaining }))} judulDokumen="Roll hasil potong" testId="cut-cetak-ulang" ikon={12} />
        </div>
        <p className="text-[11px] text-[#6B7280]">Gudang dengan RFID: cetak tag & selesaikan sesi verifikasi. Tanpa RFID: pindai label/QR roll (berisi nomor roll).</p>
        {kids.map((k) => (
          <div key={k.id} data-testid={`unverified-kid-${k.id}`}
            className="flex flex-wrap items-center gap-2 rounded-lg border border-[#F5D0A9] p-2 text-[12px]">
            <span className="flex-1 font-semibold">{k.roll_no} · {nf.format(k.length_remaining)} {k.unit}
              {k.product_name && <span className="ml-1 font-normal text-[#6B7280]">· {k.product_name} · dari {k.parent_roll_no || "-"}</span>}</span>
            <button data-testid={`label-print-btn-${k.id}`} onClick={() => printCutChildLabels([k])}
              className="inline-flex items-center gap-1 rounded-lg border border-[#DCE6F5] px-2.5 py-1.5 text-[11px] font-semibold">
              <Printer size={12} /> Cetak Label</button>
            <PrintRfidButton source={cutSource(k)} rollIds={[k.id]} testId={`cut-print-rfid-${k.id}`} label="Label RFID"
              lastJob={lastJobs.byRoll[k.id] || null} onCreated={loadLastJobs}
              className="inline-flex items-center gap-1 rounded-lg border border-[#DCE6F5] px-2.5 py-1.5 text-[11px] font-semibold"
              title={`Cetak label RFID — potong ${k.roll_no}`} />
            <input data-testid={`label-scan-input-${k.id}`} className="field w-44" placeholder="scan label / ketik no. roll"
              value={scan[k.id] || ""} onChange={(e) => setScan((s) => ({ ...s, [k.id]: e.target.value }))}
              onKeyDown={(e) => { if (e.key === "Enter") verify(k); }} />
            <button data-testid={`label-verify-btn-${k.id}`} disabled={busy || !scan[k.id]} onClick={() => verify(k)}
              className="rounded-lg bg-[#15803D] px-3 py-1.5 text-[11px] font-semibold text-white disabled:opacity-40">
              Verifikasi Label</button>
          </div>
        ))}
      </div>
    </section>
  );
}
