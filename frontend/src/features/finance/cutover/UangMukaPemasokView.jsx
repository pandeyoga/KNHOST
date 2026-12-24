/**
 * UangMukaPemasokView — Kas & Bank bagian 4 (Tugas 4b) · Pengaturan › Keuangan & Pajak › Uang Muka Pemasok (view
 * `uang-muka-pemasok`; G7-L4 — dulu di Kas & Bank; dibuka juga dari Kas Kecil › Uang muka terbuka, antrean persetujuan,
 * dan Posting Gagal). Letak & komponen mengikuti alat pindah saldo Kas & Bank 1 (`AkunPerRekeningView`).
 *
 * Alat pindah saldo uang muka pemasok per PT ke akun uang muka pemasok sendiri (spesifikasi §5.4, §7.9.1–§7.9.2):
 * pratinjau tanpa tulisan (`GET /api/uang-muka-pemasok/pindah/{PT}/pratinjau`) — buku pembantu per pemasok, keterangan
 * kartu pemasok, saldo akun sekarang & sesudah disetujui, baris jurnal; penahan berkalimat (dengan tombol ke layar tempat
 * menyelesaikannya); tombol **Siapkan** (`askConfirm` berisi total & PT; nonaktif dengan alasan tertulis bila PT sudah
 * pindah, usulan masih hidup, atau ada penahan); usulan PT itu dengan **Setujui** (pop-up `SetujuiModal`: angka dihitung
 * ulang, sidik yang dilihat dikirim; nonaktif beralasan untuk penyiap — kontrol dua orang server) / **Tolak**
 * (`askReason`) / **Lanjutkan** (usulan yang terhenti, mis. jurnal susulan gagal), tautan jurnal + riwayat usulan.
 * Semua rute `accounting.manage` (izin, bukan peran); tanpa izin itu layar hanya memberi tahu. Satu PT: mode "Semua PT"
 * menampilkan petunjuk memilih PT. Muat bertumpuk (ganti PT cepat): hanya jawaban permintaan terakhir yang dipakai.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, HandCoins, RefreshCw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import ErrorNotice from "../../../components/ErrorNotice";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import { ListToolbar, PageHeader } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
import { useAppNav } from "../../../context/AppNavContext";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { entityShortById } from "../../../utils/entityLabel";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import JournalDetailModal from "../JournalDetailModal";
import { sourceLabel } from "../glSourceLabels";
import { TabelJurnal } from "./PindahSaldoTables";
import { DaftarUsulan, KeteranganKartu, RiwayatUsulan, SetujuiModal, TabelAkun, TabelPemasok } from "./PindahUangMukaParts";
import { ALASAN_MIN } from "./cutoverShared";
import { alasanTidakBisaSiapkan, kalimatSesudahPindah, nominalUsulan, selisihSesudahPindah, tombolPenahan,
  usulanTampil } from "./uangMukaPemasokShared";

export const TEKS_BANTU = "Sebelum uang muka pemasok dipisah dari uang muka karyawan, saldonya dipindah dari akun 1-1400 "
  + "ke akun Uang Muka Pemasok PT. Pratinjau di bawah tidak menulis apa pun. Siapkan membekukan angkanya; orang lain "
  + "menyetujuinya — angka dihitung ulang saat itu, jurnalnya bertanggal hari persetujuan, lalu semua uang muka pemasok PT "
  + "memakai akunnya sendiri. Sekali per PT.";
const rp = (v) => formatCurrency(Number(v) || 0);

export default function UangMukaPemasokView({ currentUser, selectedEntity }) {
  const perms = currentUser?.permissions;
  const canManage = can(perms, "accounting", "manage");
  const canJournal = can(perms, "accounting", "view");
  const { go, canOpen } = useAppNav();
  const { entities = [] } = useEntityScope() || {};
  const scoped = Boolean(selectedEntity) && selectedEntity !== "all";
  const [pv, setPv] = useState(null);
  // Nama pendek PT dari daftar PT pengguna; bila belum termuat, nama dari pratinjau server (`short_name` yang sama).
  const pt = entityShortById(entities, selectedEntity, pv?.pt || "PT ini");
  const [state, setState] = useState("memuat");   // memuat | siap | galat
  const [err, setErr] = useState("");
  const [aksiErr, setAksiErr] = useState("");
  const [setujui, setSetujui] = useState(null);
  const [jurnal, setJurnal] = useState(null);
  const [sibuk, setSibuk] = useState("");
  const muatKe = useRef(0);   // nomor permintaan muat terakhir (jawaban permintaan lama dibuang)

  const load = useCallback(async () => {
    if (!scoped || !canManage) return;
    const ke = ++muatKe.current;
    setState("memuat");
    try {
      const r = await axios.get(`${API}/uang-muka-pemasok/pindah/${selectedEntity}/pratinjau`);
      if (ke !== muatKe.current) return;
      setPv(r.data || null);
      setErr("");
      setState("siap");
    } catch (e) {
      if (ke !== muatKe.current) return;
      setPv(null);
      setErr(apiErrorText(e, "Pindah saldo uang muka pemasok belum bisa dimuat."));
      setState("galat");
    }
  }, [scoped, canManage, selectedEntity]);
  useEffect(() => { setPv(null); }, [selectedEntity]);   // angka PT sebelumnya tidak ditampilkan dengan label PT baru
  useEffect(() => { load(); }, [load]);

  async function siapkan() {
    const ok = await askConfirm({
      title: "Siapkan pindah saldo uang muka pemasok?", confirmLabel: "Siapkan usulan", testId: "pum-prepare-confirm",
      message: `Uang muka pemasok ${rp(pv.total)} di ${pt} (${(pv.baris || []).length} pemasok) akan dipindah dari akun `
        + `${pv.akun_1_1400} ke akun ${pv.akun_pemasok}. Usulan ini baru berlaku sesudah disetujui orang lain; angkanya `
        + "dihitung ulang saat disetujui dan jurnalnya bertanggal hari persetujuan." });
    if (!ok) return;
    setSibuk("siapkan");
    setAksiErr("");
    try {
      const r = await axios.post(`${API}/uang-muka-pemasok/pindah/${selectedEntity}/siapkan`);
      notifySuccess(`Usulan ${r.data?.label || "pindah saldo"} disiapkan — menunggu persetujuan orang lain.`);
    } catch (e) {
      setAksiErr(apiErrorText(e, "Pindah saldo uang muka pemasok belum bisa disiapkan."));
    } finally {
      setSibuk("");
      await load();
    }
  }

  async function tolak(u) {
    const alasan = await askReason({
      title: `Tolak ${u.label}?`, danger: true, reasonLabel: "Alasan penolakan", reasonMinLength: ALASAN_MIN,
      message: `Usulan pindah saldo uang muka pemasok ${rp(u.total)} di ${pt} ditolak. Saldo tidak dipindah dan uang muka `
        + `pemasok ${pt} tetap di akun ${u.akun_1_1400 || "1-1400"}; usulan baru bisa disiapkan lagi.`,
      confirmLabel: "Tolak usulan", testId: "pum-reject-reason" });
    if (alasan === null || alasan === undefined) return;
    await kirimAksi(u, "tolak", { alasan }, `Usulan ${u.label} ditolak.`);
  }

  async function lanjutkan(u) {
    const ok = await askConfirm({ title: `Lanjutkan ${u.label}?`, confirmLabel: "Lanjutkan", testId: "pum-resume-confirm",
      message: `Persetujuan pindah saldo uang muka pemasok ${pt} terhenti di tengah. Lanjutkan dari langkah terakhir yang tersimpan.` });
    if (ok) await kirimAksi(u, "setujui", { sidik: "" }, `Pindah saldo uang muka pemasok ${pt} dilanjutkan.`);
  }

  async function kirimAksi(u, aksi, body, pesan) {
    setSibuk(u.id);
    setAksiErr("");
    try {
      await axios.post(`${API}/uang-muka-pemasok/pindah/${u.id}/${aksi}`, body);
      notifySuccess(pesan);
    } catch (e) {
      setAksiErr(apiErrorText(e, "Usulan pindah saldo uang muka pemasok belum bisa diproses."));
    } finally {
      setSibuk("");
      await load();
    }
  }

  async function bukaJurnal(id) {
    setAksiErr("");
    try { setJurnal((await axios.get(`${API}/gl/journal/${id}`)).data); }
    catch (e) { setAksiErr(apiErrorText(e, "Jurnal pindah saldo belum bisa dimuat.")); }
  }

  const header = <PageHeader icon={HandCoins} title="Uang Muka Pemasok" help={TEKS_BANTU} testId="pum-header" />;
  if (!canManage) {
    return (
      <div className="space-y-3" data-testid="uang-muka-pemasok-view">
        {header}
        <p className="section-card section-pad text-fs-13 text-kn-text-2" data-testid="pum-no-access">
          Anda belum punya akses untuk memindah saldo uang muka pemasok. Minta Admin menambahkan akses &apos;Akuntansi&apos;
          tingkat kelola.
        </p>
      </div>
    );
  }
  if (!scoped) {
    return (
      <div className="space-y-3" data-testid="uang-muka-pemasok-view">
        {header}
        <p className="section-card section-pad text-fs-13 text-kn-text-2" data-testid="pum-pick-entity">
          Pilih satu PT di kanan atas untuk melihat pindah saldo uang muka pemasok.
        </p>
      </div>
    );
  }

  const alasan = alasanTidakBisaSiapkan(pv, { canManage });
  const u = usulanTampil(pv);
  const penahan = pv?.penahan || [];
  return (
    <div className="space-y-3" data-testid="uang-muka-pemasok-view">
      {header}
      <EntityScopeBanner testId="pum-scope" />
      <ErrorNotice message={aksiErr} onDismiss={() => setAksiErr("")} testId="pum-action-error" />
      <ListToolbar testId="pum-toolbar"
        count={pv ? (
          <span className="whitespace-normal" data-testid="pum-mode">
            {pv.aktif ? `${pt} memakai akun uang muka pemasok ${pv.akun_pemasok} sejak ${formatDate(pv.aktif_sejak)}`
                + (u?.status === "disetujui" ? ` · dipindah ${rp(nominalUsulan(u))}${u.journal_number ? ` (jurnal ${u.journal_number})` : ""}` : "")
              : `${pt} belum memisah uang muka pemasok · akan dipindah ${rp(pv.total)}`}
          </span>) : null}
        actions={(
          <div className="flex flex-wrap items-center gap-2">
            {alasan && state === "siap" && <span className="text-fs-12 text-kn-text-2" data-testid="pum-prepare-why">{alasan}</span>}
            <button type="button" className="icon-button" aria-label="Muat ulang" title="Muat ulang" data-testid="pum-refresh"
              onClick={load}><RefreshCw size={14} className={state === "memuat" ? "animate-spin" : ""} /></button>
            <button type="button" className="primary-button whitespace-nowrap" data-testid="pum-prepare"
              disabled={Boolean(alasan) || state !== "siap" || Boolean(sibuk)} onClick={siapkan}>Siapkan pindah saldo</button>
          </div>
        )} />

      {state === "galat" ? (
        <ErrorNotice message={err} onRetry={load} testId="pum-error" />
      ) : state === "memuat" && !pv ? (
        <p className="section-card section-pad text-fs-13 text-kn-text-2" role="status" data-testid="pum-loading">Menghitung pratinjau…</p>
      ) : pv ? (
        <>
          {!pv.aktif && penahan.length > 0 && (
            <Penahan penahan={penahan} langkah={pv.usulan?.status === "menunggu" ? "disetujui" : "disiapkan"} go={go} canOpen={canOpen} />
          )}
          {!pv.aktif && (pv.peringatan || []).length > 0 && (
            // Tinjauan akhir M11 — peringatan server (tidak menahan): reklas membuat 1-1400 PT negatif / di bawah daftar
            // uang muka karyawan terbuka. Kalimat server ditampilkan utuh.
            <div className="notice-bar warning text-fs-13" data-testid="pum-warnings">
              <ul className="grid gap-0.5">
                {pv.peringatan.map((w, i) => <li key={`${w.jenis}-${i}`} data-testid={`pum-warning-${i}`}>{w.kalimat}</li>)}
              </ul>
            </div>
          )}
          {pv.aktif && u?.status === "memproses" && (
            <div className="notice-bar warning text-fs-13" data-testid="pum-active-unfinished">
              <span>Pindah saldo uang muka pemasok {pt} belum selesai — lanjutkan dari usulan di bawah atau ulangi di
                Keuangan › Posting Gagal; selisih di bawah hilang sesudah jurnal susulannya terbit.</span>
            </div>
          )}
          {pv.aktif && u?.status !== "memproses" && (Math.abs(selisihSesudahPindah(pv)) >= 0.005 ? (
            <div className="notice-bar warning text-fs-13" data-testid="pum-active-check">
              <span>{kalimatSesudahPindah(pv)}</span></div>
          ) : (
            // Keadaan cocok = status (lencana + kalimat), bukan bilah sukses permanen — 04_POLA_UI.md §4.
            <p className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-text-2" data-testid="pum-active-ok">
              <span className="status-done">Cocok</span><span data-testid="pum-active-check">{kalimatSesudahPindah(pv)}</span>
            </p>
          ))}
          <Bagian judul={pv.aktif ? "Buku pembantu uang muka pemasok" : "Uang muka pemasok yang dipindah"} testId="pum-sec-suppliers">
            <TabelPemasok baris={pv.baris || []} total={pv.total} perms={perms} />
            <KeteranganKartu info={pv.advance_balance_info || []} />
          </Bagian>
          <Bagian judul="Akun uang muka" testId="pum-sec-accounts"><TabelAkun pv={pv} /></Bagian>
          {!pv.aktif && <Bagian judul="Jurnal yang akan dibuat" testId="pum-sec-journal"><TabelJurnal pv={pv} /></Bagian>}
        </>
      ) : null}

      <Bagian judul="Usulan pindah saldo" testId="pum-sec-proposal">
        <DaftarUsulan u={u} sibuk={sibuk} canJournal={canJournal} onSetujui={setSetujui} onTolak={tolak}
          onLanjutkan={lanjutkan} onJurnal={bukaJurnal} />
        <RiwayatUsulan u={u} />
      </Bagian>

      {setujui && (
        <SetujuiModal key={setujui.id} usulan={setujui} entityId={selectedEntity} pt={pt} perms={perms}
          onClose={() => setSetujui(null)}
          onDone={async (hasil) => {
            setSetujui(null);
            // Jurnal reklas dan/atau susulan (uang muka yang terjurnal di sela hitung dan penanda PT); total 0 → tanpa jurnal.
            const nomor = [hasil?.journal_number, hasil?.susulan_journal_number].filter(Boolean).join(", ");
            notifySuccess(`Pindah saldo uang muka pemasok ${pt} disetujui${nomor ? ` — jurnal ${nomor}`
              : " tanpa jurnal (tidak ada saldo yang dipindah)"}.`);
            await load();
          }} />
      )}
      {jurnal && (
        <JournalDetailModal je={jurnal} sourceMeta={(c) => ({ label: sourceLabel(c), tone: "bg-kn-neutral-soft text-kn-text-2" })}
          entities={entities} selectedEntity={selectedEntity} onClose={() => setJurnal(null)} />
      )}
    </div>
  );
}

/** Penahan berkalimat (server, §7.9.2) + tombol ke layar yang menyelesaikannya (hanya layar yang bisa dibuka). */
function Penahan({ penahan, langkah, go, canOpen }) {
  const tombol = tombolPenahan(penahan).filter((t) => canOpen(t.view));
  return (
    <div className="notice-bar warning text-fs-13" data-testid="pum-holds">
      <div className="grid gap-1">
        <span>Pindah saldo belum bisa {langkah} sampai hal berikut selesai:</span>
        <ul className="grid gap-0.5">
          {penahan.map((p, i) => (
            <li key={`${p.jenis}-${i}`} data-testid={`pum-hold-${i}`}>{p.kalimat}</li>
          ))}
        </ul>
        {tombol.length > 0 && (
          <span className="flex flex-wrap gap-3">
            {tombol.map((t) => (
              <button key={t.view} type="button" className="link-button" data-testid={`pum-open-${t.view}`} onClick={() => go(t.view)}>
                {t.label} <ExternalLink size={12} aria-hidden="true" className="inline" />
              </button>
            ))}
          </span>
        )}
      </div>
    </div>
  );
}

function Bagian({ judul, testId, children }) {
  return (
    <div className="section-card" data-testid={testId}>
      <div className="section-head"><h2>{judul}</h2></div>
      <div className="section-body grid gap-2">{children}</div>
    </div>
  );
}
