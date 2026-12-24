/**
 * KotakKerjaView (G8-B) — "Kotak Kerja": SATU daftar pekerjaan untuk setiap orang (view `my-desk`; menu lama "Tugas Saya" menuju
 * ke sini).
 *
 * Giliran saya = tugas + dokumen yang menunggu + ringkasan meja peran; Tim saya = tugas orang lain yang berjalan (`task.view_team`);
 * Saya minta = yang saya berikan dan sedang ditunggu; Selesai. Kanal, Berulang (`task.template_manage`), dan Pantau (Pelacak SO,
 * `order.view`) hanya untuk pemegang izinnya. Pekerjaan hilang dari Giliran saya hanya bila pekerjaannya selesai, bukan karena
 * notifikasinya dibaca. Aksi dan dialog baris memakai `RoleDesk`.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import PageTabs from "../../components/PageTabs";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { usePageHelp } from "../../context/PageHelpContext";
import useFocusDoc from "../../hooks/useFocusDoc";
import { useLive } from "../../hooks/useLive";
import { notifySuccess } from "../../utils/feedback";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import RoleDesk from "../desks/RoleDesk";
import { permsOf } from "../desks/deskPerms";
import { markDeskReturn, pageStateKey, readDeskState, useDeskScrollRestore, writeDeskState } from "../desks/deskSession";
import TemplatTugas from "../todo/TemplatTugas";
import TodoDetailPopup from "../todo/TodoDetailPopup";
import TodoFormModal from "../todo/TodoFormModal";
import DaftarPekerjaan from "./DaftarPekerjaan";
import DaftarTugas from "./DaftarTugas";
import KanalPanel from "./KanalPanel";
import { kotakKerja } from "./kerjaApi";
import { jumlahAntrean } from "./kotakBaris";

const KUNCI = pageStateKey("me");
const TOPIK = ["todo", "approvals", "wms", "sales-orders", "sales-returns", "special-orders", "inspections", "rnd", "design-requests"];
const BANTUAN = "Semua yang menunggu Anda: tugas dari orang lain, tugas yang dibuat otomatis dari dokumen, dan dokumen yang sampai ke giliran "
  + "Anda. Tugas otomatis selesai sendiri begitu pekerjaan di dokumennya selesai. Menandai notifikasi terbaca tidak menghapus pekerjaan di sini.";

/** Isi layar; dipisah supaya data & aksinya datang dari satu `RoleDesk`. */
function Isi({ meja, tab, setTab, currentUser, selectedEntity, fokusKanal, onBukaTugas, tugasId, onTutupTugas }) {
  const { data, queues, loading, reload, tracker, segarkanPelacak } = meja;
  const perms = permsOf(currentUser);
  const { go } = useAppNav();
  const [buat, setBuat] = useState(false);
  const [ubah, setUbah] = useState(null);
  const [tutupCatatan, setTutupCatatan] = useState(false);
  const punyaTugas = can(perms, "task", "view");
  const bolehTim = can(perms, "task", "view_team");
  const bolehMenugaskan = can(perms, "task", "assign");
  const bolehBuat = can(perms, "task", "create") || bolehMenugaskan;

  const giliran = queues.filter((q) => q.tab === "giliran");
  const minta = queues.filter((q) => q.tab === "minta");
  const tabs = [
    { key: "giliran", label: "Giliran saya", count: jumlahAntrean(giliran) },
    punyaTugas && bolehTim && { key: "tim", label: "Tim saya" },
    { key: "minta", label: "Saya minta" },
    punyaTugas && { key: "selesai", label: "Selesai" },
    punyaTugas && { key: "kanal", label: "Kanal" },
    can(perms, "task", "template_manage") && { key: "berulang", label: "Berulang" },
    tracker && { key: "pantau", label: "Pantau pesanan" },
  ].filter(Boolean);
  const aktif = tabs.some((t) => t.key === tab) ? tab : "giliran";

  const muatUlang = useRef(null);
  muatUlang.current = () => { reload({ quiet: true }); segarkanPelacak(); };
  useEffect(() => {
    const f = () => muatUlang.current();
    window.addEventListener(MUAT_ULANG_EVENT, f);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, f);
  }, []);
  useLive(TOPIK, () => reload({ quiet: true }), { minIntervalMs: 10000 });
  useDeskScrollRestore("me", !loading);
  usePageHelp(BANTUAN, "kotak-kerja");

  const tombolBuat = punyaTugas && bolehBuat ? <Button jenis="utama" icon={Plus} testId="todo-buat" onClick={() => setBuat(true)}>Buat tugas</Button> : null;
  const catatan = data?.catatan || [];
  // Meja peran yang lama dihitung menyusul: daftarnya tampil dulu, lalu diganti yang lengkap.
  const menyusul = !!data?.meja_menyusul;
  useEffect(() => { if (menyusul) reload({ quiet: true }); }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="view-container" data-testid="kotak-kerja">
      <PageTabs testId="kotak-tabs" ariaLabel="Kelompok pekerjaan" tabs={tabs} value={aktif} onChange={setTab} />
      {catatan.length > 0 && !tutupCatatan && <ErrorNotice message={catatan.join(" ")} onRetry={reload} onDismiss={() => setTutupCatatan(true)} testId="kotak-catatan" />}
      {menyusul && aktif === "giliran" && !giliran.some((q) => q.id.startsWith("meja:")) && (
        <p className="mb-2 text-fs-13 text-kn-text-2" role="status" data-testid="kotak-meja-menyusul">Antrean meja kerja Anda sedang dimuat.</p>
      )}
      {(aktif === "giliran" || aktif === "minta") && (
        <DaftarPekerjaan key={aktif} tab={aktif} currentUser={currentUser} aksi={tombolBuat} onBukaTugas={onBukaTugas}
          onBukaMeja={(view) => { markDeskReturn("me"); go(view); }}
          meja={{ ...meja, queues: aktif === "minta" ? minta : giliran, loading: loading || (aktif === "minta" && !data?.minta) }} />
      )}
      {(aktif === "tim" || aktif === "selesai") && <DaftarTugas key={aktif} tampil={aktif} selectedEntity={selectedEntity} onBuka={onBukaTugas} aksi={tombolBuat} />}
      {aktif === "berulang" && <TemplatTugas selectedEntity={selectedEntity} />}
      {aktif === "kanal" && <KanalPanel selectedEntity={selectedEntity} fokus={fokusKanal} />}
      {aktif === "pantau" && tracker}

      {(buat || ubah) && <TodoFormModal tugas={ubah} bolehMenugaskan={bolehMenugaskan} bolehDokumen={can(perms, "document", "view")}
        onClose={() => { setBuat(false); setUbah(null); }}
        onDone={(t) => { setBuat(false); setUbah(null); notifySuccess(ubah ? "Tugas diubah." : "Tugas dibuat."); reload({ quiet: true }); onBukaTugas(t.id); }} />}
      {tugasId && !ubah && <TodoDetailPopup key={tugasId} tugasId={tugasId} currentUser={currentUser} bolehMenugaskan={bolehMenugaskan}
        onClose={onTutupTugas} onUbah={setUbah} onChanged={() => reload({ quiet: true })} />}
    </div>
  );
}

export default function KotakKerjaView({ currentUser, selectedEntity, onOpenDocument, focusDoc, onClearFocus }) {
  const [tab, setTabLokal] = useState(() => readDeskState(KUNCI).tab || "giliran");
  const setTab = useCallback((t) => { setTabLokal(t); writeDeskState(KUNCI, { tab: t }); }, []);
  const [tugasId, setTugasId] = useState("");
  const [fokusKanal, setFokusKanal] = useState("");
  useFocusDoc(focusDoc, ["todo_task", "kerja_kanal"], (id, f) => {
    if (f.focus_type === "kerja_kanal") { setFokusKanal(id); setTab("kanal"); } else setTugasId(id);
    return true;
  }, onClearFocus);

  // "Saya minta" baru dimuat saat tabnya dibuka; sesudah itu ikut diperbarui bersama Giliran saya.
  const perluMinta = useRef(false);
  if (tab === "minta") perluMinta.current = true;
  const denganMinta = perluMinta.current;
  const menyusul = useRef(false);
  const muat = useCallback(async (params) => {
    const lengkap = menyusul.current;
    menyusul.current = false;
    const [g, m] = await Promise.all([kotakKerja({ ...params, tab: "giliran", ...(lengkap ? { tunggu_meja: true } : {}) }),
      denganMinta ? kotakKerja({ ...params, tab: "minta" }) : null]);
    menyusul.current = !!g.meja_menyusul;
    const beri = (j, nama) => (j?.queues || []).map((q) => ({ ...q, tab: nama }));
    return { queues: [...beri(g, "giliran"), ...beri(m, "minta")], minta: !!m, catatan: g.catatan || [], meja_menyusul: !!g.meja_menyusul };
  }, [denganMinta]);

  return (
    <RoleDesk desk="me" currentUser={currentUser} selectedEntity={selectedEntity} onOpenDocument={onOpenDocument} muat={muat}
      gambar={(meja) => (
        <Isi meja={meja} tab={tab} setTab={setTab} currentUser={currentUser} selectedEntity={selectedEntity} fokusKanal={fokusKanal}
          tugasId={tugasId} onBukaTugas={setTugasId} onTutupTugas={() => setTugasId("")} />
      )} />
  );
}
