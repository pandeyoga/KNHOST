/** Tugas — tugas yang diberikan ke akun ini: ketuk lingkarannya bila selesai, ketuk barisnya untuk rincian dan komentar. */
import { useEffect, useState } from "react";
import { Circle, CircleCheck, Clock, Plus } from "lucide-react";
import { askConfirm } from "../../../services/confirmService";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate } from "../../../utils/formatters";
import TodoDetailPopup from "../../todo/TodoDetailPopup";
import TodoFormModal from "../../todo/TodoFormModal";
import { aksiTugas } from "../../todo/todoApi";
import { ChipSaring, Keadaan, MuatLagi, Subhalaman, TombolBawah, useMuat } from "./bagian";

const TERBUKA = ["terbuka", "menunggu_periksa"];

export default function Tugas({ user, muatan, selesaiMuatan }) {
  const [tampil, setTampil] = useState("saya");
  const daftar = useMuat("/todo/tasks", { params: { tampil, status: TERBUKA.join(","), sort: "due_date" }, bertahap: 60, cara: "halaman", topik: ["todo"] });
  const [pilih, setPilih] = useState("");
  const [buat, setBuat] = useState(false);
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const perms = user?.permissions;
  const menugaskan = can(perms, "task", "assign");
  useEffect(() => { if (muatan?.ref?.id) { setPilih(muatan.ref.id); selesaiMuatan?.(); } }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (pilih) return <Subhalaman judul="Tugas" onTutup={() => { setPilih(""); daftar.muat({ quiet: true }); }} testId="hp-tugas-rinci"><div className="m-card p-3">
    <TodoDetailPopup tugasId={pilih} currentUser={user} bolehMenugaskan={menugaskan} onChanged={() => daftar.muat({ quiet: true })} /></div></Subhalaman>;
  const baris = daftar.baris.filter((t) => TERBUKA.includes(t.status));
  const selesai = async (t) => {
    if (!(await askConfirm({ title: "Tugas ini sudah selesai?", message: t.title, confirmLabel: "Sudah selesai" }))) return;
    setSibuk(t.id); setGalat("");
    try { await aksiTugas(t.id, "selesai"); notifySuccess(t.perlu_periksa ? "Diteruskan untuk diperiksa" : "Tugas selesai"); await daftar.muat({ quiet: true }); }
    catch (e) { setGalat(apiErrorText(e, "Belum tersimpan.")); } finally { setSibuk(""); }
  };
  return (
    <div className="space-y-3" data-testid="hp-tugas">
      <ChipSaring testId="hp-tugas-bagian" nilai={tampil} onPilih={setTampil} pilihan={[{ key: "saya", label: "Untuk saya" }, { key: "dibuat", label: "Yang saya beri" }]} />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-tugas-galat" />
      <Keadaan muat={daftar} apa="tugas" jumlah={baris.length} kosong={tampil === "saya" ? "Tidak ada tugas untuk Anda." : "Belum ada tugas yang Anda berikan."} testId="hp-tugas-daftar">
        <div className="m-card px-3">
          {baris.map((t) => {
            const bisa = t.assignee_id === user?.id && t.status === "terbuka"; const Ikon = t.status === "terbuka" ? (sibuk === t.id ? CircleCheck : Circle) : Clock;
            return (
              <div key={t.id} className={`m-list-row min-h-touch ${daftar.segar(t.id)}`} data-testid={`hp-tugas-${t.id}`}>
                <button type="button" className="icon-button btn-touch" disabled={!bisa || Boolean(sibuk)} onClick={() => selesai(t)} aria-label={`Tandai selesai: ${t.title}`} data-testid={`hp-tugas-selesai-${t.id}`}><Ikon size={24} aria-hidden="true" /></button>
                <button type="button" className="m-press min-h-touch min-w-0 flex-1 text-left" onClick={() => setPilih(t.id)} data-testid={`hp-tugas-buka-${t.id}`}>
                  <span className="block kn-hp-info font-semibold">{t.title}</span>
                  <span className="block kn-hp-support">{[t.due_date ? `Paling lambat ${formatDate(t.due_date)}` : "", tampil === "saya" ? t.created_by_name && `dari ${t.created_by_name}` : t.assignee_name].filter(Boolean).join(", ")}</span></button>
                {t.lewat_tenggat ? <StatusBadge tone="danger" label="Terlambat" /> : t.status === "menunggu_periksa" ? <StatusBadge tone="warning" label="Diperiksa" /> : null}
              </div>);
          })}
        </div>
        <MuatLagi muat={daftar} apa="tugas" testId="hp-tugas-lagi" />
      </Keadaan>
      {(can(perms, "task", "create") || menugaskan) && <TombolBawah testId="hp-tugas-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Plus} onClick={() => setBuat(true)} testId="hp-tugas-tambah">Buat tugas</Button></TombolBawah>}
      {buat && <TodoFormModal bolehMenugaskan={menugaskan} onClose={() => setBuat(false)} onDone={() => { setBuat(false); notifySuccess("Tugas dibuat"); daftar.muat({ quiet: true }); }} />}
    </div>
  );
}
