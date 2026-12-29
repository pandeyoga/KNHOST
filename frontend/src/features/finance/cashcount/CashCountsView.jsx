/**
 * CashCountsView — Kas & Bank bagian 3 (Tugas 4b) · Keuangan › Kas & Bank › **Opname Kas** (view `cash-counts`, tab
 * TERSEMBUNYI — hub tetap 6 tab tampak; bilah tab menyorot Rekening & Saldo). Spesifikasi §5.3, §5.4.
 *
 * Templat daftar (`04_POLA_UI` §2.A): judul satu baris (+ ?) · bilah daftar (cari · Status ▾ · Perlakuan ▾ · Rekening ▾ ·
 * jumlah · + Hitung) · tabel nomor, dihitung, rekening, saldo buku, uang fisik, selisih, status · aksi baris di kolom
 * kanan · halaman + Unduh CSV. Klik baris = rincian (G7-L4: perlakuan, alasan, dan keterangan yang dulu bertumpuk di baris). Nomor = `DocLink` → pratinjau dokumen (registri `cash_count`, kaki: Jejak + Buka layar
 * penuh). Saringan Perlakuan "Piutang karyawan" = daftar piutang karyawan dari opname (§7.8.6; parameter server
 * `perlakuan`, ikut ke unduhan).
 *
 * Sumber: `GET /api/cash-counts` (berhalaman; baris membawa `kontrol` untuk pengguna) dan `GET /api/bank-accounts`
 * (pilihan saringan rekening = rekening tunai). Aksi (izin, bukan peran — `cashCountShared.aksiOpname`): Hitung
 * `cash.create` (pop-up `CashCountForm`), Setujui `cash.approve` (pop-up `CashCountApproveModal`: perlakuan + karyawan),
 * Tolak `cash.approve` (`askReason` ≥ 5 huruf) — keduanya nonaktif bagi penghitung dengan kalimat server; Batal opname
 * disetujui `cash.approve` (`askReason` ≥ 5 huruf → `POST …/batal`; kas penyesuaian dibalik; bukan penghitungnya;
 * kalimat hasil memakai `hitung_ulang` server — rekening perlu dihitung ulang). G2-fix putaran 5 (N3): opname batal yang
 * pembaliknya belum tuntas (`batal_tertunda`) → "Teruskan pembatalan" (`askConfirm` → `POST …/batal` dengan alasan
 * batal yang tercatat), keterangan baris menyebut Posting Gagal bila jurnal pembaliknya gagal.
 * Semua kirim lewat `moneyPost` + `useIntentKey`.
 * Tautan masuk: Pusat Persetujuan (preset `{status}`), kartu rekening Rekening & Saldo (preset `{hitung, account_id}` →
 * pop-up Hitung terisi), pratinjau "Buka layar penuh" (preset `{status, account_id, sorot}`), notifikasi & Jejak
 * (`focusDoc` `cash_count` → pratinjau), Meja Keuangan "Buka layar penuh" (`focusDoc` `bank_account` → saringan rekening).
 */
import { useEffect, useMemo, useState } from "react";
import { Calculator, Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import FocusNotice from "../../../components/FocusNotice";
import FilterSelect from "../../../components/FilterSelect";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
import { useAppNav } from "../../../context/AppNavContext";
import { useEntityScope } from "../../../context/EntityScopeContext";
import useFocusDoc, { gulirKe } from "../../../hooks/useFocusDoc";
import useIntentKey from "../../../hooks/useIntentKey";
import { usePagedList } from "../../../hooks/usePagedList";
import useViewPreset from "../../../hooks/useViewPreset";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { entityShortById } from "../../../utils/entityLabel";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency, formatDate, formatDateTime } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";
import DocLink from "../../documents/preview/DocLink";
import { Angka } from "../tabelUang";
import CashCountApproveModal from "./CashCountApproveModal";
import PiutangKurangKas from "./PiutangKurangKas";   // PP-41
import CashCountForm from "./CashCountForm";
import {
  ALASAN_MIN, PILIHAN_PERLAKUAN, PILIHAN_STATUS, TEKS_BANTU, aksiOpname, jenisKas, ketBatalTertunda, labelRekeningTunai,
  pesanBatal, pesanBatalTuntas, pesanTeruskanBatal, rekeningTunai, selisihNada, selisihTeks, statusOpname,
} from "./cashCountShared";

const CSV = [
  { key: "number", header: "Nomor" },
  { key: "dihitung_pada", header: "Dihitung", type: "date" },
  { key: "account_name", header: "Rekening" },
  { header: "Jenis kas", get: (d) => jenisKas(d) },
  { key: "saldo_buku", header: "Saldo buku", type: "num" },
  { key: "jumlah_fisik", header: "Uang fisik", type: "num" },
  { key: "selisih", header: "Selisih", type: "num" },
  { header: "Status", get: (d) => statusOpname(d.status).label },
  { key: "perlakuan_label", header: "Perlakuan" },
  { key: "karyawan_nama", header: "Karyawan" },
  { header: "Penghitung", get: (d) => d.penghitung?.name || d.created_by || "" },
  { key: "catatan", header: "Catatan" },
];

const keOpsi = (list) => list.map((o) => ({ key: o.value, label: o.label }));

export default function CashCountsView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const perms = currentUser?.permissions;
  const nav = useAppNav();
  const { entities = [] } = useEntityScope() || {};
  const scoped = Boolean(selectedEntity) && selectedEntity !== "all";
  const [status, setStatus] = useState("");
  const [perlakuan, setPerlakuan] = useState("");   // "" | selisih_kas | piutang_karyawan (§7.8.6)
  const [rekeningId, setRekeningId] = useState("");
  const [cari, setCari] = useState("");
  const [sorot, setSorot] = useState("");
  const [hitung, setHitung] = useState(null);      // { accountId } — pop-up Hitung terbuka
  const [setujui, setSetujui] = useState(null);    // opname yang sedang disetujui
  const [rekening, setRekening] = useState([]);
  const [rinciId, setRinciId] = useState("");
  const [err, setErr] = useState("");
  const [sibukId, setSibukId] = useState("");
  const intent = useIntentKey("opka");

  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/bank-accounts`, { params: scoped ? { entity_id: selectedEntity } : {} })
      .then((r) => { if (hidup) setRekening(rekeningTunai(r.data)); })
      .catch(() => { if (hidup) setRekening([]); });
    return () => { hidup = false; };
  }, [scoped, selectedEntity]);

  useViewPreset("cash-counts", (p) => {
    if (p.status !== undefined) setStatus(p.status || "");
    if (p.perlakuan !== undefined) setPerlakuan(p.perlakuan || "");
    if (p.account_id !== undefined) setRekeningId(p.account_id || "");
    if (p.sorot) { setSorot(p.sorot); gulirKe(`opk-row-${p.sorot}`, 600); }
    if (p.hitung && can(perms, "cash", "create")) setHitung({ accountId: p.hitung });
  });

  const params = useMemo(() => ({
    ...(scoped ? { entity_id: selectedEntity } : {}), ...(status ? { status } : {}), ...(perlakuan ? { perlakuan } : {}),
    ...(rekeningId ? { account_id: rekeningId } : {}),
  }), [scoped, selectedEntity, status, perlakuan, rekeningId]);
  const paged = usePagedList("/cash-counts", { pageSize: 25, params, search: cari });
  const rows = paged.items || [];
  const rinci = rows.find((d) => d.id === rinciId) || null;
  const tersaring = Boolean(cari.trim() || status || perlakuan || rekeningId);

  const fokus = useFocusDoc(focusDoc, ["cash_count", "bank_account"], (id, fd) => {
    if (fd.focus_type === "bank_account") {   // Meja Keuangan "Buka layar penuh": riwayat opname rekening itu
      setStatus("");
      setRekeningId(id);
      return true;
    }
    setSorot(id);
    nav.openDocPreview({ docType: "cash_count", docId: id, ...(fd.number ? { number: fd.number } : {}) });
    return true;
  }, onClearFocus);

  const opsiRekening = useMemo(() => [{ value: "", label: "Semua rekening tunai" },
    ...rekening.map((a) => ({ value: a.id, label: `${labelRekeningTunai(a, scoped ? "" : entityShortById(entities, a.entity_id, ""))}`
      + `${a.is_active === false ? " · nonaktif" : ""}` }))], [rekening, scoped, entities]);

  /** Satu aksi opname → "" bila berhasil, kalimat galat bila ditolak. Galat aksi dari pop-up tampil di pop-up itu. */
  async function kirim(d, aksi, body, pesan, { diPopup = false } = {}) {
    setSibukId(d.id);
    setErr("");
    try {
      const r = await intent.send({ id: d.id, aksi, ...body }, (k) => moneyPost(`${API}/cash-counts/${d.id}/${aksi}`, body, k));
      notifySuccess(pesan(r.data || d));
      await paged.refresh();
      return "";
    } catch (e) {
      const teks = apiErrorText(e, "Opname kas belum bisa diproses.");
      if (!diPopup) setErr(teks);
      await paged.refresh();
      return teks;
    } finally { setSibukId(""); }
  }

  async function tolak(d) {
    const alasan = await askReason({
      title: `Tolak opname ${d.number}?`, danger: true,
      message: `${selisihTeks(d)} di ${d.account_name}. Tidak ada kas atau jurnal yang dicatat; penghitung menghitung ulang `
        + "rekening ini (opname baru).",
      reasonLabel: "Alasan penolakan", reasonMinLength: ALASAN_MIN, confirmLabel: "Tolak", testId: "opk-reject-reason",
    });
    if (alasan === null || alasan === undefined) return;
    await kirim(d, "reject", { alasan }, (x) => `Opname ${x.number} ditolak — rekening ${x.account_name} perlu dihitung ulang.`);
  }

  /** Batal opname disetujui — jalan balik putusan yang keliru (tinjauan akhir, butir terbuka): kas penyesuaian dibalik. */
  async function batal(d) {
    const alasan = await askReason({
      title: `Batalkan opname ${d.number}?`, danger: true, message: pesanBatal(d),
      reasonLabel: "Alasan pembatalan", reasonMinLength: ALASAN_MIN, confirmLabel: "Batalkan opname",
      testId: "opk-cancel-reason",
    });
    if (alasan === null || alasan === undefined) return;
    await kirim(d, "batal", { alasan }, pesanBatalTuntas(d));
  }

  /** G2-fix putaran 5 (N3) — teruskan pembatalan yang pembaliknya belum tuntas: `POST …/batal` yang sama (server
   *  meneruskan tanpa menulis ulang putusan), alasan = alasan batal yang tercatat. */
  async function teruskan(d) {
    const ya = await askConfirm({
      title: `Teruskan pembatalan opname ${d.number}?`, danger: true, message: pesanTeruskanBatal(d),
      confirmLabel: "Teruskan pembatalan", testId: "opk-continue-cancel-confirm",
    });
    if (!ya) return;
    await kirim(d, "batal", { alasan: d.alasan_batal || "teruskan pembatalan opname" }, pesanBatalTuntas(d));
  }

  return (
    <div className="space-y-3" data-testid="cash-counts-view">
      <PageHeader icon={Calculator} title="Opname Kas" help={TEKS_BANTU} testId="opk-header" />
      <EntityScopeBanner testId="opk-scope" />
      <FocusNotice {...fokus} testId="opk-focus-notice" />
      <ErrorNotice message={rinci ? "" : err} onDismiss={() => setErr("")} testId="opk-error" />
      <ListToolbar testId="opk-toolbar"
        count={paged.total > 0 ? <span data-testid="opk-count">{paged.total} opname</span> : null}
        actions={can(perms, "cash", "create") ? (
          <Button jenis="utama" icon={Plus} testId="opk-create" onClick={() => setHitung({ accountId: rekeningId })}>Hitung kas</Button>
        ) : null}>
        <SearchInput testId="opk-search" placeholder="Cari nomor, rekening, penghitung, karyawan" value={cari} onChange={setCari} />
        <FilterSelect testId="opk-status" ariaLabel="Status" value={status} onChange={setStatus} options={keOpsi(PILIHAN_STATUS)} />
        <FilterSelect testId="opk-treatment" ariaLabel="Perlakuan" value={perlakuan} onChange={setPerlakuan} options={keOpsi(PILIHAN_PERLAKUAN)} />
        <FilterSelect testId="opk-account" ariaLabel="Rekening" value={rekeningId} onChange={setRekeningId} options={keOpsi(opsiRekening)} />
      </ListToolbar>

      <ResponsiveTable testId="opk-table" rows={rows} rowTestId={(d) => `opk-row-${d.id}`} what="opname kas" activeKey={rinciId || sorot || undefined}
        onRowClick={(d) => setRinciId(d.id)} loading={paged.loading && rows.length === 0} error={paged.error || ""} onRetry={paged.refresh}
        filtered={tersaring} onReset={() => { setCari(""); setStatus(""); setPerlakuan(""); setRekeningId(""); }}
        empty={tersaring ? "Tidak ada opname yang cocok dengan saringan." : "Belum ada opname kas."}
        columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (d) => (
            <DocLink docType="cash_count" docId={d.id} number={d.number} entityId={d.entity_id} perms={perms}
              className="font-semibold" testId={`opk-open-${d.id}`} />) },
          !scoped && { key: "entity_id", header: "PT", render: (d) => entityShortById(entities, d.entity_id, "–") },
          { key: "dihitung_pada", header: "Dihitung", mobile: "subtitle", render: (d) => formatDate(d.dihitung_pada) || "–" },
          { key: "account_name", header: "Rekening", lebar: 210 },
          { key: "saldo_buku", header: "Saldo buku (Rp)", align: "right", render: (d) => <Angka v={d.saldo_buku} /> },
          { key: "jumlah_fisik", header: "Uang fisik (Rp)", align: "right", render: (d) => <Angka v={d.jumlah_fisik} /> },
          { key: "selisih", header: "Selisih", align: "right", mobile: "amount", render: (d) => (
            <span className={`tabular-nums font-semibold ${selisihNada(d)}`} data-testid={`opk-diff-${d.id}`}>{selisihTeks(d)}</span>) },
          { key: "status", header: "Status", mobile: "badge", render: (d) => <StatusOpname d={d} testId={`opk-status-${d.id}`} /> },
        ]}
        actions={(d) => <BarisAksi d={d} aksi={aksiOpname(d, perms, currentUser)} mati={sibukId === d.id}
          onSetujui={() => setSetujui(d)} onTolak={() => tolak(d)} onBatal={() => batal(d)} onTeruskan={() => teruskan(d)} />}
        footer={!paged.error && paged.total > 0 ? (
          <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
            loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="opk-pager" label="opname"
            exportConfig={{ columns: CSV, rows, fetchAll: paged.fetchAll, filename: "opname-kas" }}
            exportSpec={{ dataset: "cash_counts", label: "opname-kas", search: cari,
              filters: [["status", "eq", status], ["perlakuan", "eq", perlakuan], ["account_id", "eq", rekeningId]],
              sort: [{ key: "dihitung_pada", dir: "desc" }] }} />) : null} />

      {rinci && (
        <DetailPopup open onClose={() => setRinciId("")} error={err} onDismissError={() => setErr("")} testId="opk-detail" title={`Opname ${rinci.number || ""}`} subtitle={`${rinci.account_name} · ${jenisKas(rinci)}`}
          badges={<StatusOpname d={rinci} />}
          footer={<BarisAksi d={rinci} rincian aksi={aksiOpname(rinci, perms, currentUser)} mati={sibukId === rinci.id}
            onSetujui={() => { setRinciId(""); setSetujui(rinci); }} onTolak={() => tolak(rinci)} onBatal={() => batal(rinci)} onTeruskan={() => teruskan(rinci)} />}>
          <RincianOpname d={rinci} aksi={aksiOpname(rinci, perms, currentUser)} pt={entityShortById(entities, rinci.entity_id, "–")} />
          <PiutangKurangKas d={rinci} bolehTerima={can(perms, "cash", "approve")} onSesudah={(kabar) => { notifySuccess(kabar); paged.refresh(); }} />
        </DetailPopup>
      )}

      {hitung && (
        <CashCountForm open onClose={() => setHitung(null)} entityId={scoped ? selectedEntity : ""}
          accountId={hitung.accountId || ""} onSaved={() => paged.refresh()} />
      )}
      {setujui && (
        <CashCountApproveModal key={setujui.id} doc={setujui} onClose={() => setSetujui(null)}
          onSetujui={async (d, body) => {
            const salah = await kirim(d, "approve", body, (x) => `Selisih opname ${x.number} disetujui`
              + `${x.cash_number ? ` — kas penyesuaian ${x.cash_number} tercatat` : ""}.`, { diPopup: true });
            if (!salah) setSetujui(null);
            return salah;
          }} />
      )}
    </div>
  );
}

function StatusOpname({ d, testId }) {
  const st = statusOpname(d.status);
  return <StatusBadge status={d.status} label={st.label} tone={st.tone} icon={st.icon} testId={testId} />;
}

/** Rincian satu opname: angka, siapa yang menghitung, perlakuan, lalu keterangan yang menahan atau menjelaskannya. */
function RincianOpname({ d, aksi, pt }) {
  // Kalimat alasan tiap tombol nonaktif, tanpa kembar (sedang diproses = satu kalimat untuk semua tombol).
  const alasan = [...new Set([aksi.setujui, aksi.tolak, aksi.batal, aksi.teruskan].map((a) => a?.alasan).filter(Boolean))];
  const menunggu = d.status === "menunggu_persetujuan";
  const isi = [["PT", pt], ["Dihitung", d.dihitung_pada ? formatDateTime(d.dihitung_pada) : "–"], ["Penghitung", d.penghitung?.name || d.created_by || "–"],
    ["Saldo buku", formatCurrency(d.saldo_buku)], ["Uang fisik", formatCurrency(d.jumlah_fisik)], ["Selisih", <span className={selisihNada(d)}>{selisihTeks(d)}</span>],
    d.perlakuan_label && ["Perlakuan", <span data-testid={`opk-treatment-${d.id}`}>{d.perlakuan_label}{d.karyawan_nama ? ` · ${d.karyawan_nama}` : ""}</span>],
    d.status === "ditolak" && d.alasan_tolak && ["Alasan ditolak", d.alasan_tolak],
    d.status === "batal" && d.alasan_batal && ["Alasan batal", <span data-testid={`opk-cancel-note-${d.id}`}>{d.alasan_batal}</span>],
    ["Catatan", d.catatan || "–"]].filter(Boolean);
  const ket = [
    // G2-fix putaran 5 (N3) — pembalik belum tuntas: menahan opname lain di rekening ini.
    ketBatalTertunda(d) && ["cancel-pending", "text-kn-warning-text", ketBatalTertunda(d)],
    menunggu && d.terbit_error && ["publish-error", "text-kn-danger-text", `Kas belum terbit: ${d.terbit_error}`],
    // G2-fix putaran 3 — keterangan (bukan kegagalan): mengapa tidak dibukukan sendiri.
    menunggu && d.alasan_menunggu && ["wait-note", "text-kn-text-2", d.alasan_menunggu],
    menunggu && d.potret_basi && ["stale", "text-kn-warning-text", d.potret_basi],
  ].filter(Boolean);
  return (
    <div className="grid gap-3">
      <dl className="grid gap-3 text-fs-14 sm:grid-cols-3">
        {isi.map(([l, v]) => <div key={l} className="min-w-0"><dt className="text-fs-13 text-kn-text-2">{l}</dt><dd className="break-words font-semibold">{v}</dd></div>)}
      </dl>
      {ket.map(([id, nada, teks]) => <p key={id} className={`text-fs-13 ${nada}`} data-testid={`opk-${id}-${d.id}`}>{teks}</p>)}
      {alasan.length > 0 && (
        <div className="grid gap-1 text-fs-13 text-kn-text-2" data-testid={`opk-action-note-${d.id}`}>{alasan.map((t) => <p key={t}>{t}</p>)}</div>)}
    </div>
  );
}

/** Tombol satu opname: di baris (kecil) dan di kaki rincian. Tombol mati: alasannya tertulis di rincian. */
function BarisAksi({ d, aksi, mati, rincian = false, onSetujui, onTolak, onBatal, onTeruskan }) {
  const id = (n) => `opk-${rincian ? "rinci-" : ""}${n}-${d.id}`;
  const prop = (a) => ({ kecil: !rincian, disabled: mati || Boolean(a.alasan), title: a.alasan || undefined });
  return (
    <>
      {aksi.batal && <Button {...prop(aksi.batal)} jenis={rincian ? "bahaya" : "teks"} testId={id("cancel")} onClick={onBatal}>{aksi.batal.label}</Button>}
      {aksi.tolak && <Button {...prop(aksi.tolak)} jenis={rincian ? "bahaya" : "teks"} testId={id("reject")} onClick={onTolak}>{aksi.tolak.label}</Button>}
      {aksi.setujui && <Button {...prop(aksi.setujui)} jenis={rincian ? "utama" : "biasa"} testId={id("approve")} onClick={onSetujui}>{aksi.setujui.label}</Button>}
      {aksi.teruskan && <Button {...prop(aksi.teruskan)} jenis={rincian ? "utama" : "biasa"} testId={id("continue-cancel")} onClick={onTeruskan}>{aksi.teruskan.label}</Button>}
    </>
  );
}
