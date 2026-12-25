/**
 * ProspekRincian — satu prospek utuh (G6-D): kontak, nilai, sales, tahap, tindak lanjut berikutnya, riwayat tahap (beserta alasan
 * gagal), kunjungan, dan semua catatannya. Dipakai layar komputer (CRM › Prospek) dan HP.
 */
import { useCallback, useEffect, useState } from "react";
import { CalendarClock, Pencil, UserPlus } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import useDomainEnums from "../../hooks/useDomainEnums";
import { askConfirm } from "../../services/confirmService";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, formatDateTime } from "../../utils/formatters";
import { VisitOutcomePill } from "../hr/VisitResultFields";
import Obrolan from "../kerja/Obrolan";
import KunjunganRincian from "../kunjungan/KunjunganRincian";
import { TindakLanjutBaru, TindakLanjutDialog, KeadaanTindakLanjut } from "../kunjungan/TindakLanjut";
import LeadConvertDialog from "./LeadConvertDialog";
import { ProspekForm, ProspekGagal, pindahTahap } from "./ProspekForm";

const SALURAN = { phone: "Telepon", email: "Email", whatsapp: "WhatsApp", meeting: "Pertemuan", visit: "Kunjungan", chat: "Obrolan", sms: "SMS", other: "Catatan" };
export const nadaTahap = { new: "info", qualified: "info", proposal: "special", won: "success", lost: "danger" };

function Bagian({ judul, kosong, aksi, children, testId }) {
  return (
    <section className="border-t border-kn-divider pt-3" data-testid={testId}>
      <div className="flex flex-wrap items-center justify-between gap-2"><h4 className="text-fs-14 font-semibold">{judul}</h4>{aksi}</div>
      {kosong ? <p className="py-2 text-fs-13 text-kn-text-2">{kosong}</p> : children}
    </section>
  );
}

export default function ProspekRincian({ id, userId, sales = [], bolehTulis = true, touch = false, onClose, onBerubah, onPesan }) {
  const [d, setD] = useState(null);
  const [galatMuat, setGalatMuat] = useState("");
  const [galat, setGalat] = useState("");
  const [buka, setBuka] = useState(null);      // ubah | gagal | konversi | lanjut | {f} | {v}
  const { options, labelOf } = useDomainEnums();
  const muat = useCallback(async () => {
    setGalatMuat("");
    try { setD((await axios.get(`${API}/crm/leads/${id}`)).data); } catch (e) { setGalatMuat(apiErrorText(e, "Prospek gagal dimuat.")); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);
  const l = d?.lead;
  const segar = (pesan) => { setBuka(null); if (pesan) onPesan?.(pesan); onBerubah?.(); muat(); };
  const tahap = async (stage) => {
    setGalat("");
    try { if (await pindahTahap(l, stage, () => setBuka("gagal"))) segar(""); } catch (e) { setGalat(apiErrorText(e, "Tahap belum berubah.")); }
  };
  const hapus = async () => {
    if (!(await askConfirm({ title: `Hapus prospek ${l.name}?`, message: "Prospek beserta riwayat tahapnya dihapus. Bila hanya gagal, pilih tahap Kalah supaya alasannya tersimpan.",
      confirmLabel: "Hapus prospek", danger: true, testId: "lead-delete-confirm" }))) return;
    setGalat("");
    try { await axios.delete(`${API}/crm/leads/${id}`); onPesan?.("Prospek dihapus."); onBerubah?.(); onClose(); } catch (e) { setGalat(apiErrorText(e, "Prospek belum terhapus.")); }
  };
  const baris = [l?.company, l?.phone, l?.email].filter(Boolean).join(" · ");
  return (
    <>
      <DetailPopup open onClose={onClose} testId="prospek-rincian" maxWidth="max-w-3xl" title={l?.name || "Prospek"} subtitle={baris}
        badges={l && <><StatusBadge tone={nadaTahap[l.stage] || "neutral"} label={labelOf("lead_stage", l.stage)} />{l.silent && <StatusBadge tone="warning" label={`Diam ${l.silent_days} hari`} />}</>}
        footer={l && bolehTulis && (
          <>
            <Button jenis="bahaya" onClick={hapus} testId="prospek-hapus">Hapus</Button>
            <Button icon={Pencil} onClick={() => setBuka("ubah")} testId="prospek-ubah">Ubah</Button>
            {!l.customer_id && <Button jenis="utama" icon={UserPlus} onClick={() => setBuka("konversi")} testId="prospek-jadikan">Jadikan pelanggan</Button>}
          </>
        )}>
        <ErrorNotice message={galatMuat} onRetry={muat} testId="prospek-rincian-muat" />
        <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="prospek-rincian-galat" />
        {!d && !galatMuat && <p className="text-fs-13 text-kn-text-2">Memuat prospek…</p>}
        {l && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div><p className="text-fs-12 text-kn-text-2">Nilai perkiraan</p><p className="text-fs-14 font-semibold tabular-nums">{l.est_value ? formatCurrency(l.est_value) : "Belum diisi"}</p></div>
              <div><p className="text-fs-12 text-kn-text-2">Asal</p><p className="text-fs-14">{labelOf("lead_source", l.source)}</p></div>
              <div><p className="text-fs-12 text-kn-text-2">Sales</p><p className="text-fs-14">{l.owner_name || "—"}</p></div>
              <div><p className="text-fs-12 text-kn-text-2">Dicatat</p><p className="text-fs-14">{formatDate(l.created_at)}</p></div>
            </div>
            {bolehTulis && !l.customer_id && (
              <label className="grid max-w-xs gap-1"><span className="field-label">Tahap</span>
                <KNSelect className="field" value={l.stage} onValueChange={tahap} options={options("lead_stage")} aria-label="Tahap prospek" data-testid="prospek-tahap" /></label>
            )}
            {l.notes && <p className="whitespace-pre-line text-fs-13">{l.notes}</p>}
            <Bagian judul="Tindak lanjut" testId="prospek-lanjut" kosong={!d.follow_ups.length && "Belum ada tindak lanjut yang menunggu."}
              aksi={bolehTulis && <Button kecil icon={CalendarClock} onClick={() => setBuka("lanjut")} testId="prospek-lanjut-baru">Catat tindak lanjut</Button>}>
              <ul className="divide-y divide-kn-divider">
                {d.follow_ups.map((f) => (
                  <li key={f.id}>
                    <button type="button" disabled={!bolehTulis} className="kn-row-button py-1.5 text-fs-13" onClick={() => setBuka({ f })} data-testid={`prospek-lanjut-${f.id}`}>
                      <span className="flex flex-wrap items-center gap-2"><span className="tabular-nums">{formatDate(f.date)}</span><span className="min-w-0 flex-1">{f.note}</span><KeadaanTindakLanjut f={f} /></span>
                    </button>
                  </li>
                ))}
              </ul>
            </Bagian>
            <Bagian judul="Riwayat tahap" testId="prospek-riwayat">
              <ol className="divide-y divide-kn-divider">
                {[...d.stage_history].reverse().map((r, i) => (
                  <li key={`${r.at}${i}`} className="py-2 text-fs-13">
                    <p><b>{labelOf("lead_stage", r.to)}</b>{r.from ? <span className="text-kn-text-2"> dari {labelOf("lead_stage", r.from)}</span> : null}</p>
                    {(r.reason || r.note) && <p>{[r.reason && labelOf("lead_lost_reason", r.reason), r.note].filter(Boolean).join(": ")}</p>}
                    <p className="text-fs-12 text-kn-text-2">{formatDateTime(r.at)}{r.by ? ` oleh ${r.by}` : ""}</p>
                  </li>
                ))}
              </ol>
            </Bagian>
            {d.visits.length > 0 && (
              <Bagian judul="Kunjungan" testId="prospek-kunjungan">
                <ul className="divide-y divide-kn-divider">
                  {d.visits.map((v) => (
                    <li key={v.id}>
                      <button type="button" className="kn-row-button py-1.5 text-fs-13" onClick={() => setBuka({ v: v.id })}>
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="tabular-nums">{formatDate(v.date)}</span><span className="min-w-0 flex-1 truncate">{v.employee_name}</span>
                          {v.status === "done" ? <VisitOutcomePill visit={v} /> : <StatusBadge tone="info" label="Sedang berjalan" />}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </Bagian>
            )}
            {d.interactions.length > 0 && (
              <Bagian judul="Catatan" testId="prospek-catatan">
                <ul className="divide-y divide-kn-divider">
                  {d.interactions.map((x) => (
                    <li key={x.id} className="py-2 text-fs-13">
                      <p className="whitespace-pre-line">{x.notes || x.subject}</p>
                      {x.follow_up_done_note && <p>Hasil: {x.follow_up_done_note}</p>}
                      <p className="text-fs-12 text-kn-text-2">{SALURAN[x.channel] || "Catatan"}, {formatDateTime(x.occurred_at)}{x.created_by ? ` oleh ${x.created_by}` : ""}</p>
                    </li>
                  ))}
                </ul>
              </Bagian>
            )}
            <div className="border-t border-kn-divider pt-3"><Obrolan tipe="lead" id={l.id} judul="Obrolan prospek ini" /></div>
          </div>
        )}
      </DetailPopup>
      {buka === "ubah" && <ProspekForm lead={l} sales={sales} onClose={() => setBuka(null)} onSaved={segar} />}
      {buka === "gagal" && <ProspekGagal lead={l} onClose={() => setBuka(null)} onSaved={segar} />}
      {buka === "lanjut" && <TindakLanjutBaru untuk={{ lead_id: l.id, nama: l.name }} onClose={() => setBuka(null)} onSaved={() => segar("")} />}
      {buka?.f && <TindakLanjutDialog f={buka.f} onClose={() => setBuka(null)} onSaved={() => segar("")} />}
      {buka?.v && <KunjunganRincian id={buka.v} userId={userId} onClose={() => setBuka(null)} />}
      <LeadConvertDialog touch={touch} lead={buka === "konversi" ? l : null} onClose={() => setBuka(null)} onDone={(_id, nama) => segar(`"${nama}" sudah menjadi pelanggan. Semua catatan dan kunjungannya ikut terbawa.`)} />
    </>
  );
}
