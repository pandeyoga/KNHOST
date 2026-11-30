// G4-E (N5-1) — rincian satu tugas: isi, status, komentar, dan aksi menurut peran di tugas itu (pelaksana / pemberi). Wewenang
// akhir di server; tombol hanya mengikuti siapa pelaksana/pemberi dan izin `task.assign`.
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDate, formatDateTime } from "../../utils/formatters";
import DocLink from "../documents/preview/DocLink";
import { aksiTugas, daftarOrang, rincianTugas, STATUS_TUGAS } from "./todoApi";
import KNSelect from "../../components/KNSelect";

export default function TodoDetailPopup({ tugasId, currentUser, bolehMenugaskan, onChanged }) {
  const [t, setT] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [teks, setTeks] = useState("");
  const [orang, setOrang] = useState([]);
  const [alih, setAlih] = useState("");
  const uid = currentUser?.id;

  useEffect(() => {
    let hidup = true;
    rincianTugas(tugasId).then((j) => { if (hidup) setT(j); })
      .catch((e) => { if (hidup) setErr(apiErrorText(e, "Tugas gagal dimuat.")); });
    return () => { hidup = false; };
  }, [tugasId]);
  useEffect(() => {
    if (!bolehMenugaskan) return undefined;
    let hidup = true;
    daftarOrang().then((j) => { if (hidup) setOrang(j.items || []); }).catch((e) => { if (hidup) setErr(apiErrorText(e, "Daftar orang gagal dimuat.")); });
    return () => { hidup = false; };
  }, [bolehMenugaskan]);

  async function jalan(aksi, body, sukses) {
    setBusy(true); setErr("");
    try {
      const j = await aksiTugas(tugasId, aksi, body);
      setT(j); sukses?.(); onChanged?.(j);
    } catch (e) { setErr(apiErrorText(e, "Aksi belum bisa diproses.")); } finally { setBusy(false); }
  }
  async function denganAlasan(aksi, judul, label) {
    const alasan = await askReason({ title: judul, reasonLabel: label, reasonMinLength: 3, confirmLabel: "Lanjut", testId: `todo-${aksi}-reason` });
    if (alasan === null || alasan === undefined) return;
    await jalan(aksi, { alasan });
  }

  const pelaksana = t && t.assignee_id === uid;
  const pemberi = t && t.created_by_id === uid;
  const aktif = t && (t.status === "terbuka" || t.status === "menunggu_periksa");
  const st = t ? STATUS_TUGAS[t.status] || STATUS_TUGAS.terbuka : null;

  return (
    <div data-testid="todo-detail" className="grid gap-3">
      <div className="pr-6">
        <h3 className="flex flex-wrap items-center gap-2 text-fs-14 font-bold" data-testid="todo-detail-title">
          <span>{t ? t.title : "Tugas"}</span>
          {t && <StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId="todo-detail-status" />}
        </h3>
        {t && <p className="text-fs-12 text-kn-text-2">{`${t.assignee_name || "—"} · dari ${t.created_by_name || "—"}`}</p>}
      </div>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="todo-detail-error" />
      {!t ? (!err && <p className="flex items-center gap-2 text-fs-12 text-kn-text-2"><Loader2 size={14} className="spin" /> Memuat…</p>) : (
        <div className="grid gap-3">
          <dl className="grid grid-cols-2 gap-2 text-fs-13">
            <div><dt className="text-fs-12 text-kn-text-2">Tenggat</dt>
              <dd data-testid="todo-detail-due">{t.due_date ? formatDate(t.due_date) : "Tanpa tenggat"}
                {t.lewat_tenggat && <span className="ml-1 text-kn-danger-text"> · lewat tenggat</span>}</dd></div>
            <div><dt className="text-fs-12 text-kn-text-2">Prioritas</dt><dd>{t.priority}</dd></div>
            {t.doc_ref?.id && (
              <div className="col-span-2"><dt className="text-fs-12 text-kn-text-2">Dokumen terkait</dt>
                <dd><DocLink docType={t.doc_ref.type} docId={t.doc_ref.id} number={t.doc_ref.number || "Dokumen"}
                  perms={currentUser?.permissions} /></dd></div>
            )}
            {t.perlu_periksa && <p className="col-span-2 text-fs-12 text-kn-text-2">Hasil diperiksa pemberi tugas sebelum dianggap selesai.</p>}
          </dl>
          {t.note && <p className="whitespace-pre-wrap text-fs-13" data-testid="todo-detail-note">{t.note}</p>}

          <div className="flex flex-wrap gap-2" data-testid="todo-detail-actions">
            {pelaksana && t.status === "terbuka" && (
              <button type="button" className="primary-button" disabled={busy} data-testid="todo-act-selesai"
                onClick={() => jalan("selesai")}>Tandai selesai</button>
            )}
            {pemberi && t.status === "menunggu_periksa" && (
              <>
                <button type="button" className="primary-button" disabled={busy} data-testid="todo-act-setujui"
                  onClick={() => jalan("setujui")}>Setujui selesai</button>
                <button type="button" className="secondary-button" disabled={busy} data-testid="todo-act-kembalikan"
                  onClick={() => denganAlasan("kembalikan", "Kembalikan tugas", "Yang perlu diperbaiki")}>Kembalikan</button>
              </>
            )}
            {(pelaksana || pemberi) && (t.status === "selesai" || t.status === "batal") && (
              <button type="button" className="secondary-button" disabled={busy} data-testid="todo-act-buka"
                onClick={() => jalan("buka-lagi")}>Buka lagi</button>
            )}
            {pemberi && aktif && (
              <button type="button" className="secondary-button" disabled={busy} data-testid="todo-act-batal"
                onClick={() => denganAlasan("batal", "Batalkan tugas", "Alasan pembatalan")}>Batalkan</button>
            )}
          </div>

          {bolehMenugaskan && aktif && (
            <div className="flex flex-wrap items-end gap-2" data-testid="todo-alih">
              <div className="min-w-[200px] flex-1 text-fs-12 font-semibold">Tugaskan ulang ke
                <KNSelect data-testid="todo-alih-pilih" aria-label="Tugaskan ulang ke" className="field mt-1" value={alih}
                  options={[{ value: "", label: "Pilih orang" }, ...orang.map((o) => ({ value: o.id, label: o.name }))]}
                  onValueChange={(v) => setAlih(v || "")} />
              </div>
              <button type="button" className="secondary-button" disabled={busy || !alih} data-testid="todo-alih-simpan"
                onClick={() => jalan("tugaskan", { assignee_id: alih }, () => setAlih(""))}>Tugaskan</button>
            </div>
          )}

          <section data-testid="todo-komentar">
            <h4 className="mb-1 text-fs-13 font-bold">Komentar ({t.jumlah_komentar})</h4>
            <ul className="grid gap-1.5">
              {(t.comments || []).map((k) => (
                <li key={k.id} className="rounded-lg bg-kn-surface-2 p-2 text-fs-13" data-testid={`todo-komentar-${k.id}`}>
                  <p className="text-fs-12 text-kn-text-2">{k.by_name} · {formatDateTime(k.at)}</p>
                  <p className="whitespace-pre-wrap">{k.text}</p>
                </li>
              ))}
            </ul>
            {t.status !== "batal" && (
              <div className="mt-2 flex gap-2">
                <input className="field flex-1" maxLength={1000} data-testid="todo-komentar-isi" value={teks}
                  onChange={(e) => setTeks(e.target.value)} placeholder="Tulis komentar…" />
                <button type="button" className="secondary-button" disabled={busy || !teks.trim()} data-testid="todo-komentar-kirim"
                  onClick={() => jalan("komentar", { text: teks.trim() }, () => setTeks(""))}>Kirim</button>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
