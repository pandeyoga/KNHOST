import { useEffect, useMemo, useState } from "react";
import { Plus, ArrowLeft, UserPlus, Phone } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency } from "../../../utils/formatters";
import KNSelect from "../../../components/KNSelect";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { offlinePost } from "../../../utils/offlineQueue";
import LeadConvertDialog from "../../crm/LeadConvertDialog";
import { useSubpageBack } from "./subpageBack";

const errText = (e, fb) => { const d = e.response?.data?.detail; return (d && (d.message || (typeof d === "string" ? d : JSON.stringify(d)))) || fb; };

/**
 * Pipeline prospek versi HP: kartu per tahap, catat prospek baru, geser tahap, ubah jadi pelanggan.
 * G1-C — tahap & asal prospek dari server (enum `lead_stage` / `lead_source`), sama dengan papan di komputer; "Jadi
 * pelanggan" memakai dialog yang sama (nama toko, PIC, HP, kota).
 */
export default function MobileLeads() {
  const [rows, setRows] = useState(null);
  const [create, setCreate] = useState(false);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState("");
  const [konversi, setKonversi] = useState(null);
  const [semua, setSemua] = useState(false);     // tampilkan juga prospek yang sudah selesai (menang/kalah)
  const { items, options } = useDomainEnums();
  const tahap = items("lead_stage");
  const load = () => axios.get(`${API}/crm/leads`).then((r) => setRows(Array.isArray(r.data) ? r.data : r.data.items || []))
    .catch((e) => { setRows([]); setMsg({ ok: false, text: errText(e, "Gagal memuat prospek.") }); });
  useEffect(() => { load(); }, []);
  const move = async (l, stage) => {
    if (stage === l.stage) return;
    setBusy(l.id); setMsg(null);
    try { await axios.patch(`${API}/crm/leads/${l.id}`, { stage }); load(); }
    catch (e) { setMsg({ ok: false, text: errText(e, "Gagal mengubah tahap.") }); } finally { setBusy(""); }
  };
  const selesai = (_id, nama) => { setKonversi(null); setMsg({ ok: true, text: `"${nama}" sudah menjadi pelanggan. Alamat jalan bisa dilengkapi di menu Pelanggan.` }); load(); };
  // Tahap lama yang tidak dikenal masuk kelompok pertama (sama dengan papan server) supaya prospeknya tidak hilang.
  const kelompok = useMemo(() => tahap.map((t, i) => ({
    ...t, rows: (rows || []).filter((l) => l.stage === t.value || (i === 0 && !tahap.some((x) => x.value === l.stage))),
  })), [rows, tahap]);
  const tampil = kelompok.filter((k) => k.rows.length && (semua || !k.closed));
  const jumlahSelesai = kelompok.filter((k) => k.closed).reduce((n, k) => n + k.rows.length, 0);
  if (create) {
    return <MobileLeadCreate onBack={() => setCreate(false)} onDone={() => { setCreate(false); load(); }} />;
  }
  return (
    <div className="space-y-2 p-3" data-testid="m-leads">
      <button className="primary-button w-full py-3 flex items-center justify-center gap-2" onClick={() => setCreate(true)} data-testid="m-lead-new"><Plus size={16} /> Catat prospek baru</button>
      {msg && <div className={`notice-bar ${msg.ok ? "success" : "danger"} text-xs`} data-testid="m-leads-msg">{msg.text}</div>}
      {rows === null && <p className="text-xs m-muted" data-testid="m-leads-loading">Memuat prospek…</p>}
      {rows && tampil.length === 0 && <p className="text-xs m-muted" data-testid="m-leads-empty">Belum ada prospek aktif.</p>}
      {tampil.map((k) => (
        <div key={k.value} data-testid={`m-leads-stage-${k.value}`}>
          <p className="px-1 pt-1 text-fs-12 font-bold text-kn-text-2 uppercase tracking-wide">{k.label} · {k.rows.length}</p>
          {k.rows.map((l) => (
            <div key={l.id} className="m-card p-3 mt-1" data-testid={`m-lead-${l.id}`}>
              <p className="truncate text-[13px] font-bold">{l.name}</p>
              <p className="truncate text-[11px] m-muted">{l.company || "-"} · <Phone size={10} className="inline" /> {l.phone || "-"}{l.est_value ? ` · ${formatCurrency(l.est_value)}` : ""}</p>
              <div className="mt-2 flex gap-2">
                <KNSelect className="field min-h-[44px] flex-1" value={l.stage || "new"} disabled={busy === l.id} onValueChange={(v) => move(l, v)}
                  options={options("lead_stage")} aria-label={`Tahap ${l.name}`} data-testid={`m-lead-stage-${l.id}`} />
                {l.customer_id
                  ? <span className="self-center text-fs-12 font-semibold text-kn-success-text" data-testid={`m-lead-done-${l.id}`}>Sudah jadi pelanggan</span>
                  : <button className="primary-button min-h-[44px] px-3 flex items-center gap-1 text-xs" disabled={busy === l.id} onClick={() => setKonversi(l)} data-testid={`m-lead-convert-${l.id}`}><UserPlus size={13} /> Jadi pelanggan</button>}
              </div>
            </div>
          ))}
        </div>))}
      {jumlahSelesai > 0 && (
        <button className="secondary-button w-full min-h-[44px] justify-center text-xs" onClick={() => setSemua((v) => !v)} data-testid="m-leads-toggle-closed">
          {semua ? "Sembunyikan prospek yang selesai" : `Tampilkan prospek yang selesai (${jumlahSelesai})`}
        </button>
      )}
      <LeadConvertDialog lead={konversi} onClose={() => setKonversi(null)} onDone={selesai} />
    </div>
  );
}

function MobileLeadCreate({ onBack, onDone }) {
  const headerBack = useSubpageBack(onBack);   // satu tombol kembali (kepala subhalaman)
  const [f, setF] = useState({ name: "", company: "", phone: "", source: "walk_in", est_value: "", notes: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const { options } = useDomainEnums();
  const set = (k) => (e) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  const submit = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await offlinePost(`${API}/crm/leads`, { ...f, est_value: Number(f.est_value || 0), stage: "new" }, { label: `Prospek ${f.name}` });
      if (r.queued) { setMsg({ ok: true, text: "Offline — prospek tersimpan di HP, dikirim saat sinyal kembali." }); return; }
      setMsg({ ok: true, text: `Prospek ${f.name} tercatat.` }); setTimeout(onDone, 700);
    } catch (e) { setMsg({ ok: false, text: errText(e, "Gagal menyimpan prospek.") }); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-2 p-3" data-testid="m-lead-create">
      {!headerBack && <button className="m-subpage-back" onClick={onBack} data-testid="m-lead-back"><ArrowLeft size={17} /> Prospek</button>}
      <div className="m-card p-3 space-y-2">
        <input className="w-full rounded-xl border border-[#E5E5EA] p-2.5 text-[16px]" placeholder="Nama kontak *" value={f.name} onChange={set("name")} data-testid="m-lead-name" />
        <input className="w-full rounded-xl border border-[#E5E5EA] p-2.5 text-[16px]" placeholder="Toko / perusahaan" value={f.company} onChange={set("company")} data-testid="m-lead-company" />
        <input className="w-full rounded-xl border border-[#E5E5EA] p-2.5 text-[16px]" placeholder="Telepon / WhatsApp" inputMode="tel" value={f.phone} onChange={set("phone")} data-testid="m-lead-phone" />
        <KNSelect className="field min-h-[44px]" value={f.source} onValueChange={set("source")} options={options("lead_source")} aria-label="Asal prospek" data-testid="m-lead-source" />
        <input type="number" inputMode="decimal" className="w-full rounded-xl border border-[#E5E5EA] p-2.5 text-[16px]" placeholder="Perkiraan nilai (Rp)" value={f.est_value} onChange={set("est_value")} data-testid="m-lead-value" />
        <textarea className="w-full rounded-xl border border-[#E5E5EA] p-2.5 text-[16px]" rows={2} placeholder="Catatan (kebutuhan kain, jadwal follow-up)" value={f.notes} onChange={set("notes")} data-testid="m-lead-notes" />
        {msg && <div className={`notice-bar ${msg.ok ? "success" : "danger"} text-xs`} data-testid="m-lead-msg">{msg.text}</div>}
        <button className="primary-button w-full py-3" disabled={busy || !f.name.trim()} onClick={submit} data-testid="m-lead-submit">{busy ? "Menyimpan…" : "Simpan prospek"}</button>
      </div>
    </div>
  );
}
