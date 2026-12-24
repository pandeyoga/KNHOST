import { useEffect, useMemo, useState } from "react";
import { Plus, UserPlus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency } from "../../../utils/formatters";
import LeadConvertDialog from "../../crm/LeadConvertDialog";
import { KabarTerakhir, lanjutTeks } from "../../crm/LeadsPipeline";
import { ProspekForm, ProspekGagal, pindahTahap } from "../../crm/ProspekForm";
import ProspekRincian from "../../crm/ProspekRincian";

/**
 * Prospek versi HP: kartu per tahap, geser tahap, catat prospek baru, ubah jadi pelanggan. Form, alasan gagal, dan rincian
 * (riwayat tahap, tindak lanjut, kunjungan) memakai komponen yang sama dengan layar komputer (G6-D). Tahap & asal prospek
 * dari server (enum `lead_stage` / `lead_source`).
 */
export default function MobileLeads({ user }) {
  const [rows, setRows] = useState(null);
  const [galat, setGalat] = useState("");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState("");
  const [dialog, setDialog] = useState(null);     // null | "baru" | {konversi} | {gagal} | {id}
  const [semua, setSemua] = useState(false);      // tampilkan juga prospek yang sudah selesai (menang/kalah)
  const { items, options } = useDomainEnums();
  const tahap = items("lead_stage");
  const load = () => axios.get(`${API}/crm/leads`).then((r) => { setGalat(""); setRows(Array.isArray(r.data) ? r.data : r.data.items || []); })
    .catch((e) => { setRows((x) => x || []); setGalat(apiErrorText(e, "Prospek gagal dimuat.")); });
  useEffect(() => { load(); }, []);
  const beres = (text) => { setDialog(null); if (text) setMsg({ ok: true, text }); load(); };
  const move = async (l, stage) => {
    setBusy(l.id); setMsg(null);
    try { if (await pindahTahap(l, stage, (x) => setDialog({ gagal: x }))) load(); }
    catch (e) { setMsg({ ok: false, text: apiErrorText(e, "Tahap belum berubah.") }); } finally { setBusy(""); }
  };
  // Tahap lama yang tidak dikenal masuk kelompok pertama (sama dengan server) supaya prospeknya tidak hilang.
  const kelompok = useMemo(() => tahap.map((t, i) => ({
    ...t, rows: (rows || []).filter((l) => l.stage === t.value || (i === 0 && !tahap.some((x) => x.value === l.stage))),
  })), [rows, tahap]);
  const tampil = kelompok.filter((k) => k.rows.length && (semua || !k.closed));
  const jumlahSelesai = kelompok.filter((k) => k.closed).reduce((n, k) => n + k.rows.length, 0);
  return (
    <>
      <div className="space-y-2" data-testid="m-leads">
        <Button jenis="utama" icon={Plus} className="w-full justify-center" onClick={() => setDialog("baru")} testId="m-lead-new">Catat prospek baru</Button>
        <ErrorNotice message={galat} onRetry={load} testId="m-leads-error" />
        {msg && <div className={`notice-bar ${msg.ok ? "success" : "danger"}`} role="status" data-testid="m-leads-msg">{msg.text}</div>}
        {rows === null && <p className="text-fs-13 text-kn-text-2" data-testid="m-leads-loading">Memuat prospek…</p>}
        {rows && !galat && tampil.length === 0 && <p className="text-fs-13 text-kn-text-2" data-testid="m-leads-empty">Belum ada prospek aktif. Catat calon pelanggan yang baru Anda temui.</p>}
        {tampil.map((k) => (
          <div key={k.value} data-testid={`m-leads-stage-${k.value}`}>
            <p className="px-1 pt-1 text-fs-13 font-semibold text-kn-text-2">{k.label} ({k.rows.length})</p>
            {k.rows.map((l) => (
              <div key={l.id} className="m-card mt-1 p-3" data-testid={`m-lead-${l.id}`}>
                <button type="button" className="kn-row-button" onClick={() => setDialog({ id: l.id })} data-testid={`m-lead-buka-${l.id}`}>
                  <span className="flex items-start justify-between gap-2">
                    <span className="min-w-0 truncate text-fs-14 font-semibold">{l.name}</span>
                    {l.est_value ? <span className="shrink-0 text-fs-14 tabular-nums">{formatCurrency(l.est_value)}</span> : null}
                  </span>
                  <span className="block text-fs-13 text-kn-text-2">{[l.company, l.phone].filter(Boolean).join(", ") || "Belum ada nomor HP"}</span>
                  {lanjutTeks(l) && <span className="block text-fs-13">Tindak lanjut {lanjutTeks(l)}</span>}
                  {l.silent && <span className="mt-1 block"><KabarTerakhir l={l} /></span>}
                </button>
                <div className="mt-2 flex items-center gap-2">
                  <KNSelect className="field field-touch flex-1" value={l.stage || "new"} disabled={busy === l.id} onValueChange={(v) => move(l, v)}
                    options={options("lead_stage")} aria-label={`Tahap ${l.name}`} data-testid={`m-lead-stage-${l.id}`} />
                  {l.customer_id
                    ? <span className="text-fs-12 font-semibold text-kn-success-text" data-testid={`m-lead-done-${l.id}`}>Sudah jadi pelanggan</span>
                    : <Button icon={UserPlus} disabled={busy === l.id} onClick={() => setDialog({ konversi: l })} testId={`m-lead-convert-${l.id}`}>Jadi pelanggan</Button>}
                </div>
              </div>
            ))}
          </div>))}
        {jumlahSelesai > 0 && (
          <Button className="w-full justify-center" onClick={() => setSemua((v) => !v)} testId="m-leads-toggle-closed">
            {semua ? "Sembunyikan prospek yang selesai" : `Tampilkan prospek yang selesai (${jumlahSelesai})`}
          </Button>
        )}
      </div>
      {dialog === "baru" && <ProspekForm onClose={() => setDialog(null)} onSaved={beres} />}
      {dialog?.gagal && <ProspekGagal lead={dialog.gagal} onClose={() => setDialog(null)} onSaved={beres} />}
      {dialog?.id && <ProspekRincian touch id={dialog.id} userId={user?.id} onClose={() => setDialog(null)} onBerubah={load} onPesan={(text) => setMsg({ ok: true, text })} />}
      <LeadConvertDialog touch lead={dialog?.konversi || null} onClose={() => setDialog(null)}
        onDone={(_id, nama) => beres(`"${nama}" sudah menjadi pelanggan. Catatan dan kunjungannya ikut terbawa. Alamat jalan bisa dilengkapi di menu Pelanggan.`)} />
    </>
  );
}
