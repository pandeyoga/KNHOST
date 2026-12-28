import KNDatePicker from "@/components/KNDatePicker";
import apiErrorText from "../../utils/apiError";
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { CalendarDays, Plus } from "lucide-react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import { Kotak } from "../../components/Kotak";
import OkNotice from "../../components/OkNotice";
import PageTabs from "../../components/PageTabs";
import DecimalInput from "../../components/DecimalInput";
import EmptyState from "../../components/EmptyState";
import { formatDate } from "../../utils/formatters";
import { LEAVE_TYPE_LABEL, REQ_STATUS, wibToday, countWorkdays } from "./leaveUtils";
import LeaveRequestFields from "./LeaveRequestFields";
import { parseDecimal } from "../../utils/decimalInput";

// ESS — kartu Cuti & Lembur Saya (menggantikan placeholder H3 "Sisa Cuti").
// Fase 3 · P6 (L-03) — isian cuti = komponen yang SAMA dengan Cuti & Izin (HRD) (`LeaveRequestFields`);
// pilihan Cuti/Lembur di dalam pop-up = PageTabs baku (dulu dua tombol pil buatan sendiri).
export function MyLeaveCard() {
  const [data, setData] = useState(null);
  const [ot, setOt] = useState(null);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState("cuti");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  // form cuti
  const [type, setType] = useState("cuti_tahunan");
  const [from, setFrom] = useState(wibToday());
  const [to, setTo] = useState(wibToday());
  const [reason, setReason] = useState("");
  // form lembur
  const [otDate, setOtDate] = useState(wibToday());
  const [otHours, setOtHours] = useState("2");
  const [otReason, setOtReason] = useState("");

  useEffect(() => { load(); }, []); // eslint-disable-line
  async function load() {
    setLoading(true);
    try {
      const [a, b] = await Promise.all([
        axios.get(`${API}/hr/leave-requests/me`),
        axios.get(`${API}/hr/overtime/me`),
      ]);
      setData(a.data || null); setOt(b.data || null);
    } catch (_) { /* noop */ } finally { setLoading(false); }
  }

  function openModal() { setErr(""); setMsg(""); setTab("cuti"); setType("cuti_tahunan"); setFrom(wibToday()); setTo(wibToday()); setReason(""); setOtDate(wibToday()); setOtHours("2"); setOtReason(""); setOpen(true); }

  async function submitLeave() {
    const days = countWorkdays(from, to);
    if (days < 1) { setErr("Rentang harus mengandung minimal 1 hari kerja."); return; }
    setBusy(true); setErr("");
    try {
      await axios.post(`${API}/hr/leave-requests/me`, { leave_type: type, date_from: from, date_to: to, reason });
      setMsg("Pengajuan cuti terkirim, menunggu persetujuan."); await load();
      setTimeout(() => setOpen(false), 900);
    } catch (e) { setErr(apiErrorText(e, "Gagal mengajukan cuti.")); }
    finally { setBusy(false); }
  }
  async function submitOt() {
    const h = parseDecimal(otHours);
    if (!(h > 0 && h <= 12)) { setErr("Jam lembur harus > 0 dan ≤ 12."); return; }
    setBusy(true); setErr("");
    try {
      await axios.post(`${API}/hr/overtime/me`, { date: otDate, hours: h, reason: otReason });
      setMsg("Pengajuan lembur terkirim, menunggu persetujuan."); await load();
      setTimeout(() => setOpen(false), 900);
    } catch (e) { setErr(apiErrorText(e, "Gagal mengajukan lembur.")); }
    finally { setBusy(false); }
  }

  const bal = data?.balance;
  const leaves = data?.requests || [];
  const otReqs = ot?.requests || [];
  const history = [
    ...leaves.map((l) => ({ ...l, kind: "leave" })),
    ...otReqs.map((o) => ({ ...o, kind: "ot" })),
  ].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")).slice(0, 5);

  return (
    <Kotak judul="Cuti dan lembur saya" testId="ess-leave-card">
      {loading ? (
        <p className="py-3 text-fs-13 text-kn-text-2" data-testid="ess-leave-loading">Memuat…</p>
      ) : (
        <div data-testid="ess-leave-content">
          <div className="rounded-lg bg-kn-neutral-soft p-2.5">
            <p className="text-fs-12 text-kn-text-2">Sisa cuti tahun ini</p>
            <p className="text-fs-16 font-semibold tabular-nums" data-testid="ess-leave-balance">{bal ? `${bal.remaining} dari ${bal.entitlement} hari` : "—"}</p>
            {bal && <p className="text-fs-12 text-kn-text-2">Terpakai {bal.used} hari, menunggu persetujuan {bal.pending} hari</p>}
          </div>
          <Button icon={Plus} testId="ess-leave-request-button" onClick={openModal} className="mt-3 w-full justify-center">Ajukan cuti atau lembur</Button>
          {history.length === 0 ? (
            <EmptyState compact testId="ess-leave-history-empty" title="Belum ada pengajuan cuti atau lembur." />
          ) : (
            <ul className="mt-3 border-t border-kn-divider pt-1 text-fs-12" data-testid="ess-leave-history" aria-label="Pengajuan terakhir">
              {history.map((h) => {
                const s = REQ_STATUS[h.status] || REQ_STATUS.pending;
                return (
                  <li key={h.kind + h.id} className="flex items-center justify-between gap-2 py-1">
                    <span className="min-w-0 truncate">{h.kind === "ot" ? `Lembur ${h.hours} jam, ${formatDate(h.date)}` : `${LEAVE_TYPE_LABEL[h.leave_type] || h.leave_type}, ${formatDate(h.date_from)}`}</span>
                    <span className={`status-pill ${s.cls}`}>{s.label}</span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}

      {/* UAT 24 Okt (audit UI tahap 2) — G5-30: pop-up standar FormModal (×, deskripsi, kaki terpisah, penanda
          wajib) seperti versi admin; dulu `.modal-card` polos. */}
      <FormModal open={open} onClose={() => { if (!busy) setOpen(false); }} title="Ajukan cuti atau lembur"
        subtitle="Diajukan atas nama Anda; menunggu persetujuan atasan/HRD." icon={CalendarDays} size="sm"
        testId="ess-leave-modal" busy={busy} error={err}
        footer={(
          <div className="flex items-center justify-end gap-2">
            <Button onClick={() => setOpen(false)} disabled={busy}>Batal</Button>
            {tab === "cuti"
              ? <Button jenis="utama" testId="ess-leave-submit" onClick={submitLeave} sibuk={busy}>Ajukan cuti</Button>
              : <Button jenis="utama" testId="ess-ot-submit" onClick={submitOt} sibuk={busy}>Ajukan lembur</Button>}
          </div>
        )}>
            <PageTabs testId="ess-leave-modal-tabs" value={tab} onChange={(t) => { setTab(t); setErr(""); }} ariaLabel="Jenis pengajuan"
              tabs={[{ key: "cuti", label: "Cuti / Izin", testId: "ess-leave-modal-tab-cuti" }, { key: "lembur", label: "Lembur", testId: "ess-leave-modal-tab-lembur" }]} />
            <OkNotice message={msg} testId="ess-leave-modal-msg" />

            {tab === "cuti" ? (
              <LeaveRequestFields type={type} from={from} to={to} reason={reason} testPrefix="ess-leave"
                onChange={(k, v) => ({ type: setType, from: setFrom, to: setTo, reason: setReason })[k](v)} />
            ) : (
              <div className="grid gap-2.5">
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <div className="grid gap-1"><label className="field-label">Tanggal <span className="req">*</span></label>
                    <KNDatePicker data-testid="ess-ot-date" value={otDate} onChange={setOtDate} /></div>
                  <div className="grid gap-1"><label className="field-label">Jam (maks 12) <span className="req">*</span></label>
                    <DecimalInput data-testid="ess-ot-hours" min="0" max="12" className="form-input" value={otHours} onChange={(v) => setOtHours(v)} /></div>
                </div>
                <div className="grid gap-1"><label className="field-label">Alasan (opsional)</label>
                  <textarea data-testid="ess-ot-reason" className="form-input" rows="2" value={otReason} onChange={(e) => setOtReason(e.target.value)} placeholder="mis. menyelesaikan stok opname" /></div>
              </div>
            )}
      </FormModal>
    </Kotak>
  );
}
