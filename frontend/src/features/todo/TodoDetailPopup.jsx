// Jendela satu tugas (G4-E, G8-B): isi, daftar periksa, dokumennya, aksi menurut peran di tugas itu (pelaksana, tim, pemberi), dan
// obrolannya. Wewenang akhir di server; tombol hanya mengikuti siapa pelaksana/pemberi dan izin `task.assign`.
import { useCallback, useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import { useAppNav } from "../../context/AppNavContext";
import { useLive } from "../../hooks/useLive";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDate } from "../../utils/formatters";
import DocLink from "../documents/preview/DocLink";
import Obrolan from "../kerja/Obrolan";
import { docLinkTarget } from "../sales_admin/workDeskApi";
import { aksiTugas, centangButir, daftarOrang, PRIORITAS, rincianTugas, STATUS_TUGAS } from "./todoApi";

const DITUTUP_SISTEM = "Ditutup sistem";   // = `todo_service.DITUTUP_SISTEM`
const siapa = (t) => {
  const pelaksana = t.assignee_name || t.tim_nama || "Belum ada yang mengerjakan";
  if (t.source === "otomatis") return `${pelaksana} · otomatis: ${t.aturan_label || "dari dokumen"}`;
  return t.assignee_id === t.created_by_id ? pelaksana : `${pelaksana} · dari ${t.created_by_name || "—"}`;
};

export default function TodoDetailPopup({ tugasId, currentUser, bolehMenugaskan, onClose, onChanged, onUbah }) {
  const [t, setT] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [orang, setOrang] = useState(null);   // null = pilihan "serahkan" belum dibuka
  const [alih, setAlih] = useState("");
  const nav = useAppNav();
  const uid = currentUser?.id;

  const muat = useCallback(() => rincianTugas(tugasId).then((j) => { setT(j); setErr(""); })
    .catch((e) => setErr(apiErrorText(e, "Tugas gagal dimuat."))), [tugasId]);
  useEffect(() => { muat(); }, [muat]);
  useLive(["todo"], muat, { ids: [tugasId], anyEntity: true });

  async function jalan(kirim, sukses) {
    setBusy(true); setErr("");
    try { const j = await kirim(); setT(j); sukses?.(); onChanged?.(j); }
    catch (e) { setErr(apiErrorText(e, "Aksi belum bisa diproses.")); } finally { setBusy(false); }
  }
  const aksi = (nama, body, sukses) => jalan(() => aksiTugas(tugasId, nama, body), sukses);
  async function denganAlasan(nama, judul, label) {
    const alasan = await askReason({ title: judul, reasonLabel: label, reasonMinLength: 3, confirmLabel: "Lanjut", testId: `todo-${nama}-reason` });
    if (alasan) await aksi(nama, { alasan });
  }
  async function mulaiSerah() {
    try { setOrang((await daftarOrang(tugasId)).items || []); } catch (e) { setErr(apiErrorText(e, "Daftar orang gagal dimuat.")); }
  }

  const st = t ? STATUS_TUGAS[t.status] || STATUS_TUGAS.terbuka : null;
  const pelaksana = t && t.assignee_id === uid;
  const pemberi = t && t.created_by_id === uid;
  const terbuka = t?.status === "terbuka";
  const aktif = terbuka || t?.status === "menunggu_periksa";
  const ditolak = terbuka && t.jawaban === "ditolak";
  const ditanya = pelaksana && terbuka && t.jawaban === "menunggu";
  const kerja = t?.kerjakan || t?.doc_ref;
  const tujuan = kerja?.id ? docLinkTarget({ ref_type: kerja.type, ref_id: kerja.id, number: t.doc_ref?.number || "" }) : null;
  const bisaBuka = tujuan && nav.canOpen(tujuan.view);
  const mengerjakan = (pelaksana || t?.boleh_ambil) && terbuka;

  const lain = t ? [
    bolehMenugaskan && aktif && { key: "serah", label: ditolak || t.penerima_nonaktif ? "Serahkan ke orang lain" : "Teruskan ke orang lain", testId: "todo-act-serah", onClick: mulaiSerah },
    pemberi && aktif && onUbah && { key: "ubah", label: "Ubah isi tugas", testId: "todo-act-ubah", onClick: () => onUbah(t) },
    pelaksana && terbuka && t.tim_izin && { key: "lepas", label: "Kembalikan ke tim", testId: "todo-act-lepas", onClick: () => aksi("lepas") },
    (pelaksana || pemberi) && !aktif && t.source !== "otomatis" && { key: "buka", label: "Buka lagi", testId: "todo-act-buka", onClick: () => aksi("buka-lagi") },
    pemberi && aktif && { key: "batal", label: "Batalkan tugas", bahaya: true, testId: "todo-act-batal", onClick: () => denganAlasan("batal", "Batalkan tugas", "Alasan pembatalan") },
  ].filter(Boolean) : [];

  const footer = t && (
    <>
      {lain.length > 0 && <RowMenu teks="Lainnya" label="Aksi lain untuk tugas ini" testId="todo-act-lain" items={lain} />}
      {ditanya && <Button disabled={busy} testId="todo-act-tolak" onClick={() => denganAlasan("tolak", "Tolak tugas ini?", "Alasan menolak")}>Tolak</Button>}
      {ditanya && <Button jenis={t.selesai_otomatis ? "utama" : "biasa"} disabled={busy} testId="todo-act-terima" onClick={() => aksi("terima")}>Terima</Button>}
      {t.boleh_ambil && <Button jenis="utama" sibuk={busy} testId="todo-act-ambil" onClick={() => aksi("ambil")}>Saya kerjakan</Button>}
      {mengerjakan && t.selesai_otomatis && bisaBuka && !t.boleh_ambil && !ditanya && (
        <Button jenis="utama" icon={ExternalLink} testId="todo-act-kerjakan" onClick={() => { onClose?.(); nav.openDocument(tujuan); }}>Kerjakan</Button>
      )}
      {pelaksana && terbuka && !t.selesai_otomatis && (
        <Button jenis="utama" sibuk={busy} testId="todo-act-selesai" onClick={() => aksi("selesai")}>Tandai selesai</Button>
      )}
      {pemberi && t.status === "menunggu_periksa" && (
        <>
          <Button disabled={busy} testId="todo-act-kembalikan" onClick={() => denganAlasan("kembalikan", "Kembalikan tugas", "Yang perlu diperbaiki")}>Kembalikan</Button>
          <Button jenis="utama" sibuk={busy} testId="todo-act-setujui" onClick={() => aksi("setujui")}>Setujui selesai</Button>
        </>
      )}
    </>
  );

  return (
    <DetailPopup open onClose={onClose} testId="todo-detail" title={t?.title || "Tugas"} subtitle={t ? siapa(t) : ""}
      badges={t ? <StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId="todo-detail-status" /> : null} footer={footer}>
      <ErrorNotice message={err} onRetry={t ? undefined : muat} onDismiss={() => setErr("")} testId="todo-detail-error" />
      {!t ? (!err && <p className="py-6 text-center text-fs-13 text-kn-text-2" role="status">Memuat tugas…</p>) : (
        <div className="grid gap-4">
          {ditolak && <div className="notice-bar warning" data-testid="todo-detail-ditolak"><span>Ditolak {t.ditolak_oleh || t.assignee_name}: {t.alasan_tolak}</span></div>}
          {t.penerima_nonaktif && (
            <div className="notice-bar warning" data-testid="todo-detail-nonaktif"><span>{t.assignee_name} sudah tidak aktif.{bolehMenugaskan ? " Serahkan tugas ini ke orang lain." : ""}</span></div>
          )}
          {orang !== null && aktif && (
            <div className="flex flex-wrap items-end gap-2" data-testid="todo-alih">
              <div className="min-w-[200px] flex-1 text-fs-12 font-semibold">Serahkan ke
                <KNSelect data-testid="todo-alih-pilih" aria-label="Serahkan ke" className="field mt-1" value={alih} placeholder={orang.length ? "Pilih orang" : "Tidak ada orang lain yang boleh mengerjakannya"}
                  options={orang.map((o) => ({ value: o.id, label: o.name }))} onValueChange={(v) => setAlih(v || "")} />
              </div>
              <Button disabled={busy || !alih} testId="todo-alih-simpan"
                onClick={() => aksi("tugaskan", { assignee_id: alih }, () => { setAlih(""); setOrang(null); })}>Serahkan</Button>
            </div>
          )}
          <dl className="grid grid-cols-2 gap-3 text-fs-14 sm:grid-cols-3">
            <div><dt className="text-fs-12 text-kn-text-2">Tenggat</dt>
              <dd data-testid="todo-detail-due" className={t.lewat_tenggat ? "text-kn-danger-text" : ""}>
                {t.due_date ? formatDate(t.due_date) : "Tanpa tenggat"}{t.lewat_tenggat ? " · lewat" : ""}</dd></div>
            <div><dt className="text-fs-12 text-kn-text-2">Prioritas</dt><dd>{PRIORITAS.find((p) => p.value === t.priority)?.label || t.priority}</dd></div>
            {t.doc_ref?.id && (
              <div><dt className="text-fs-12 text-kn-text-2">Dokumen</dt>
                <dd><DocLink docType={t.doc_ref.type} docId={t.doc_ref.id} number={t.doc_ref.number || "Dokumen"} link={bisaBuka ? tujuan : undefined}
                  perms={currentUser?.permissions} className="max-sm:min-h-[44px]" testId="todo-detail-dokumen" /></dd></div>
            )}
          </dl>
          {t.note && <p className="whitespace-pre-wrap text-fs-14" data-testid="todo-detail-note">{t.note}</p>}
          {t.selesai_otomatis && aktif && <p className="text-fs-13 text-kn-text-2" data-testid="todo-detail-otomatis">Tugas ini selesai sendiri begitu pekerjaan di dokumennya selesai.</p>}
          {t.perlu_periksa && aktif && <p className="text-fs-13 text-kn-text-2">Hasil diperiksa pemberi tugas sebelum dianggap selesai.</p>}
          {t.status === "selesai" && t.done_at && (
            <p className="text-fs-13 text-kn-text-2" data-testid="todo-detail-ditutup">{t.done_by === DITUTUP_SISTEM ? DITUTUP_SISTEM : `Diselesaikan ${t.done_by || t.assignee_name}`} {formatDate(t.done_at)}.</p>
          )}
          {!aktif && (t.alasan_batal || t.alasan_selesai) && <p className="text-fs-13 text-kn-text-2">{t.alasan_batal || t.alasan_selesai}</p>}
          {t.periksa_total > 0 && (
            <div data-testid="todo-periksa">
              <h4 className="text-fs-14 font-semibold">Daftar periksa ({t.periksa_selesai} dari {t.periksa_total})</h4>
              <ul className="mt-1">
                {t.daftar_periksa.map((b) => (
                  <li key={b.id}>
                    <label className="flex min-h-[32px] items-center gap-2 text-fs-14 max-sm:min-h-[44px]">
                      <input type="checkbox" checked={b.selesai} disabled={busy || !aktif || !(pelaksana || pemberi)} data-testid={`todo-periksa-${b.id}`}
                        onChange={(e) => { const v = e.target.checked; jalan(() => centangButir(tugasId, b.id, v)); }} />
                      <span className={b.selesai ? "text-kn-text-2 line-through" : ""}>{b.teks}</span>
                    </label>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Obrolan tipe="tugas" id={tugasId} bolehTulis={t.status !== "batal"} />
        </div>
      )}
    </DetailPopup>
  );
}
