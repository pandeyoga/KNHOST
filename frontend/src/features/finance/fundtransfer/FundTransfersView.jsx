/**
 * FundTransfersView — Kas & Bank bagian 1 (Tugas 6) · Keuangan › Kas & Bank › Pindah Dana (view `fund-transfers`).
 *
 * Templat daftar (`04_POLA_UI` §2.A): judul satu baris (+ ?) · bilah daftar (cari · Status ▾ · jumlah · + Pindah dana) ·
 * tabel nomor, tanggal, dari, ke, nominal, biaya, status · aksi baris di kolom kanan · halaman + Unduh. Klik baris = rincian.
 * G7-L4 — dana dalam perjalanan yang lewat rencana tibanya ditandai "Tersangkut n hari" (`hariTersangkut`).
 * Nomor = `DocLink` → pratinjau dokumen (registri `fund_transfer`, kaki: Jejak + Buka layar penuh).
 *
 * Sumber: `GET /api/fund-transfers` (berhalaman; baris menunggu membawa `kontrol` untuk pengguna — tombol Setujui
 * nonaktif dengan alasan tertulis bila ia pembuatnya). Aksi (izin, bukan peran — `fundTransferShared.aksiPindahDana`):
 * buat & Terima `cash.create`, Batal `cash.delete`, Setujui `cash.approve`. Satu pop-up per aksi: buat = `FormModal`
 * (`FundTransferForm`), Terima = `FormModal` bertanggal, Setujui = `askConfirm` (nominal & PT, N5), Batal = `askReason`
 * (≥ 5 huruf; "Teruskan pembatalan" yang terhenti = `askConfirm` dengan alasan yang sudah tercatat). Semua kirim
 * lewat `moneyPost` + `useIntentKey` (N4). Galat aksi tampil di bilah galat layar / di pop-up.
 * Tautan masuk: antrean persetujuan & butir tutup buku (preset `{status}`), Posting Gagal & Jejak (`focusDoc`
 * `fund_transfer` → pratinjau dokumennya).
 */
import { useMemo, useState } from "react";
import { ArrowDownLeft, ArrowRightLeft, Plus } from "lucide-react";
import { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import EntityGatedButton from "../../../components/EntityGatedButton";
import FilterSelect from "../../../components/FilterSelect";
import FocusNotice from "../../../components/FocusNotice";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
import { useAppNav } from "../../../context/AppNavContext";
import { useEntityScope } from "../../../context/EntityScopeContext";
import useFocusDoc from "../../../hooks/useFocusDoc";
import useIntentKey from "../../../hooks/useIntentKey";
import { usePagedList } from "../../../hooks/usePagedList";
import useViewPreset from "../../../hooks/useViewPreset";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { entityShortById } from "../../../utils/entityLabel";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";
import DocLink from "../../documents/preview/DocLink";
import { Angka } from "../tabelUang";
import FundTransferForm from "./FundTransferForm";
import { ALASAN_MIN, PILIHAN_STATUS, aksiPindahDana, hariTersangkut, statusPindahDana } from "./fundTransferShared";

export const TEKS_BANTU = "Pindah Dana mencatat uang yang pindah antar dua rekening PT yang sama: setor tunai ke bank, "
  + "isi kas kecil, atau pindah antar bank. Kas keluar rekening asal dan kas masuk rekening tujuan tercatat berpasangan; "
  + "biaya transfer dibebankan ke rekening asal. Bila uang tiba belakangan, dokumen berstatus Dalam perjalanan sampai "
  + "dicatat Terima. Pindah dana antar-PT dicatat lewat menu Antar-PT.";

const CSV = [
  { key: "number", header: "Nomor" },
  { key: "tanggal_kirim", header: "Tanggal kirim", type: "date" },
  { key: "rekening_asal", header: "Dari" },
  { key: "rekening_tujuan", header: "Ke" },
  { key: "nominal", header: "Nominal", type: "num" },
  { key: "biaya", header: "Biaya transfer", type: "num" },
  { header: "Status", get: (d) => statusPindahDana(d.status).label },
  { key: "catatan", header: "Catatan" },
];

export default function FundTransfersView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const perms = currentUser?.permissions;
  const nav = useAppNav();
  const { entities = [] } = useEntityScope() || {};
  const scoped = Boolean(selectedEntity) && selectedEntity !== "all";
  const pt = entityShortById(entities, selectedEntity, "PT ini");
  const [status, setStatus] = useState("");
  const [cari, setCari] = useState("");
  const [buat, setBuat] = useState(false);
  const [terima, setTerima] = useState(null);   // dokumen yang sedang dicatat Terima
  const [rinciId, setRinciId] = useState("");
  const [err, setErr] = useState("");
  const [sibukId, setSibukId] = useState("");
  const intent = useIntentKey("pdna");

  useViewPreset("fund-transfers", (p) => { if (p.status !== undefined) setStatus(p.status || ""); });
  const params = useMemo(() => ({ ...(scoped ? { entity_id: selectedEntity } : {}), ...(status ? { status } : {}) }),
    [scoped, selectedEntity, status]);
  const paged = usePagedList("/fund-transfers", { pageSize: 25, params, search: cari });
  const rows = paged.items || [];
  const rinci = rows.find((d) => d.id === rinciId) || null;

  const fokus = useFocusDoc(focusDoc, "fund_transfer", (id, fd) => {
    setStatus("");
    if (fd.number) setCari(fd.number);
    nav.openDocPreview({ docType: "fund_transfer", docId: id, ...(fd.number ? { number: fd.number } : {}) });
    return true;
  }, onClearFocus);

  /** Satu aksi dokumen → "" bila berhasil, kalimat galat bila ditolak. Galat aksi dari pop-up tampil di pop-up itu. */
  async function kirim(d, aksi, body, pesan, { diPopup = false } = {}) {
    setSibukId(d.id);
    setErr("");
    try {
      const r = await intent.send({ id: d.id, aksi, ...body }, (k) => moneyPost(`${API}/fund-transfers/${d.id}/${aksi}`, body, k));
      notifySuccess(pesan(r.data || d));
      await paged.refresh();
      return "";
    } catch (e) {
      const teks = apiErrorText(e, "Pindah Dana belum bisa diproses.");
      if (!diPopup) setErr(teks);
      await paged.refresh();
      return teks;
    } finally { setSibukId(""); }
  }

  async function setujui(d) {
    const ok = await askConfirm({
      title: `Setujui Pindah Dana ${d.number}?`, confirmLabel: "Setujui", testId: "ft-approve-confirm",
      message: `${formatCurrency(d.nominal)} dari ${d.rekening_asal} ke ${d.rekening_tujuan} (${entityShortById(entities, d.entity_id, pt)})`
        + `${Number(d.biaya) > 0 ? `, biaya transfer ${formatCurrency(d.biaya)}` : ""}. `
        + (d.dua_tahap ? "Kas keluar rekening asal tercatat; dana dalam perjalanan sampai dicatat Terima."
          : "Kas keluar dan kas masuk langsung tercatat."),
    });
    if (ok) await kirim(d, "approve", {}, (x) => `Pindah Dana ${x.number} disetujui — ${statusPindahDana(x.status).label.toLowerCase()}.`);
  }

  async function batal(d) {
    const ringkas = `${formatCurrency(d.nominal)} dari ${d.rekening_asal} ke ${d.rekening_tujuan}. `;
    if (d.status === "batal") {
      // Tinjauan akhir Minor 8 — meneruskan pembatalan yang terhenti memakai alasan yang sudah tercatat (server
      // mengabaikan alasan baru), jadi cukup konfirmasi yang menyebut alasan itu.
      const ok = await askConfirm({
        title: `Teruskan pembatalan ${d.number}?`, danger: true, confirmLabel: "Teruskan", testId: "ft-cancel-resume",
        message: `${ringkas}Kas dokumen ini yang belum dibalik dibalik sekarang dengan alasan yang sudah tercatat: `
          + `"${d.alasan_batal || "—"}".`,
      });
      if (ok) await kirim(d, "cancel", { alasan: d.alasan_batal || "Teruskan pembatalan" }, (x) => `Pembatalan ${x.number} diteruskan.`);
      return;
    }
    const alasan = await askReason({
      title: `Batalkan Pindah Dana ${d.number}?`, danger: true,
      message: ringkas
        + (d.status === "menunggu_persetujuan" && !Object.keys(d.kas_ids || {}).length
          ? "Kasnya belum terbit, jadi dokumen cukup ditandai batal."
          : "Semua kas dokumen ini dibalik dengan jurnal pembalik; ditolak bila salah satunya sudah dicocokkan dengan "
            + "mutasi bank (lepas dulu di Rekonsiliasi)."),
      reasonLabel: "Alasan pembatalan", reasonMinLength: ALASAN_MIN, confirmLabel: "Batalkan",
      testId: "ft-cancel-reason",
    });
    if (alasan === null || alasan === undefined) return;
    await kirim(d, "cancel", { alasan }, (x) => `Pindah Dana ${x.number} dibatalkan.`);
  }

  return (
    <div className="space-y-3" data-testid="fund-transfers-view">
      <PageHeader icon={ArrowRightLeft} title="Pindah Dana" help={TEKS_BANTU} testId="ft-header" />
      <EntityScopeBanner testId="ft-scope" />
      <FocusNotice {...fokus} testId="ft-focus-notice" />
      <ErrorNotice message={rinci ? "" : err} onDismiss={() => setErr("")} testId="ft-error" />
      <ListToolbar testId="ft-toolbar"
        count={paged.total > 0 ? <span data-testid="ft-count">{paged.total} dokumen</span> : null}
        actions={can(perms, "cash", "create") ? (
          <EntityGatedButton selectedEntity={selectedEntity} what="mencatat Pindah Dana" data-testid="ft-create"
            className="primary-button whitespace-nowrap" onClick={() => setBuat(true)}>
            <Plus size={16} aria-hidden="true" /> Pindah dana
          </EntityGatedButton>
        ) : null}>
        <SearchInput testId="ft-search" placeholder="Cari nomor, rekening, atau catatan" value={cari} onChange={setCari} />
        <FilterSelect testId="ft-status" ariaLabel="Status" value={status} onChange={setStatus}
          options={PILIHAN_STATUS.map((o) => ({ key: o.value, label: o.label }))} />
      </ListToolbar>

      <ResponsiveTable testId="ft-table" rows={rows} rowTestId={(d) => `ft-row-${d.id}`} what="Pindah Dana" onRowClick={(d) => setRinciId(d.id)}
        activeKey={rinciId || undefined} loading={paged.loading && rows.length === 0} error={paged.error || ""} onRetry={paged.refresh}
        filtered={Boolean(cari.trim() || status)} onReset={() => { setCari(""); setStatus(""); }}
        empty={cari.trim() || status ? "Tidak ada Pindah Dana yang cocok dengan saringan." : "Belum ada Pindah Dana."}
        columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (d) => (
            <DocLink docType="fund_transfer" docId={d.id} number={d.number} entityId={d.entity_id} perms={perms}
              className="font-semibold" testId={`ft-open-${d.id}`} />) },
          !scoped && { key: "entity_id", header: "PT", render: (d) => entityShortById(entities, d.entity_id, "–") },
          { key: "tanggal_kirim", header: "Tanggal", mobile: "subtitle", render: (d) => formatDate(d.tanggal_kirim) },
          { key: "rekening_asal", header: "Dari rekening", lebar: 180 },
          { key: "rekening_tujuan", header: "Ke rekening", lebar: 180 },
          { key: "nominal", header: "Nominal (Rp)", align: "right", mobile: "amount", render: (d) => <Angka v={d.nominal} tebal /> },
          { key: "biaya", header: "Biaya (Rp)", align: "right", render: (d) => <Angka v={d.biaya} /> },
          { key: "status", header: "Status", mobile: "badge", render: (d) => <StatusDana d={d} testId={`ft-status-${d.id}`} /> },
        ]}
        actions={(d) => <BarisAksi d={d} aksi={aksiPindahDana(d, perms)} mati={sibukId === d.id} onSetujui={() => setujui(d)}
          onTerima={() => setTerima(d)} onBatal={() => batal(d)} />}
        footer={!paged.error && paged.total > 0 ? (
          <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
            loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="ft-pager" label="dokumen"
            exportConfig={{ columns: CSV, rows, fetchAll: paged.fetchAll, filename: "pindah-dana" }}
            exportSpec={{ dataset: "fund_transfers", label: "pindah-dana", search: cari,
              filters: [["status", "eq", status]], sort: [{ key: "tanggal_kirim", dir: "desc" }] }} />) : null} />

      {rinci && (
        <DetailPopup open onClose={() => setRinciId("")} error={err} onDismissError={() => setErr("")} testId="ft-detail" title={`Pindah dana ${rinci.number || ""}`}
          subtitle={`${rinci.rekening_asal} ke ${rinci.rekening_tujuan}`} badges={<StatusDana d={rinci} />}
          footer={(
            <BarisAksi d={rinci} rincian aksi={aksiPindahDana(rinci, perms)} mati={sibukId === rinci.id} onSetujui={() => setujui(rinci)}
              onTerima={() => { setRinciId(""); setTerima(rinci); }} onBatal={() => batal(rinci)} />)}>
          <RincianDana d={rinci} pt={entityShortById(entities, rinci.entity_id, pt)} aksi={aksiPindahDana(rinci, perms)} />
        </DetailPopup>
      )}

      <FundTransferForm open={buat && scoped} onClose={() => setBuat(false)} entityId={scoped ? selectedEntity : ""}
        entityLabel={pt} onSaved={async (doc) => {
          setBuat(false);
          notifySuccess(`Pindah Dana ${doc?.number || ""} dicatat — ${statusPindahDana(doc?.status).label.toLowerCase()}.`);
          await paged.refresh();
        }} />
      {terima && (
        <TerimaModal key={terima.id} doc={terima} onClose={() => setTerima(null)}
          onTerima={async (d, tanggal) => {
            const salah = await kirim(d, "receive", { tanggal },
              (x) => `Dana Pindah Dana ${x.number} diterima ${x.rekening_tujuan}.`, { diPopup: true });
            if (!salah) setTerima(null);
            return salah;
          }} />
      )}
    </div>
  );
}

/** Status dokumen; dana yang lewat rencana tibanya ditandai "Tersangkut n hari" (tetap berstatus dalam perjalanan). */
function StatusDana({ d, testId }) {
  const st = statusPindahDana(d.status);
  const lama = hariTersangkut(d);
  return lama > 0
    ? <StatusBadge status={d.status} label={`Tersangkut ${lama} hari`} title={`${st.label}; seharusnya tiba ${formatDate(d.tanggal_terima)}`} tone="danger" icon="alert" testId={testId} />
    : <StatusBadge status={d.status} label={st.label} tone={st.tone} icon={st.icon} testId={testId} />;
}

function RincianDana({ d, pt, aksi }) {
  const alasan = [aksi.setujui, aksi.terima, aksi.batal].map((a) => a?.alasan).find(Boolean) || aksi.catatan;
  const lama = hariTersangkut(d);
  const isi = [["PT", pt], ["Tanggal kirim", formatDate(d.tanggal_kirim)],
    d.dua_tahap && [d.tanggal_diterima ? "Diterima" : "Rencana tiba", formatDate(d.tanggal_diterima || d.tanggal_terima)],
    ["Nominal", formatCurrency(d.nominal)], ["Biaya transfer", formatCurrency(d.biaya || 0)],
    d.jenis_label && ["Jenis", d.jenis_label], d.created_by && ["Dibuat oleh", d.created_by], ["Catatan", d.catatan || "–"]].filter(Boolean);
  return (
    <div className="grid gap-3">
      {lama > 0 && (
        <p className="notice-bar danger" data-testid={`ft-stuck-${d.id}`}>
          Uang seharusnya tiba {formatDate(d.tanggal_terima)}, sudah lewat {lama} hari. Cek mutasi rekening tujuan, lalu tekan Terima atau Batal.</p>)}
      <dl className="grid gap-3 text-fs-14 sm:grid-cols-3">
        {isi.map(([l, v]) => <div key={l} className="min-w-0"><dt className="text-fs-13 text-kn-text-2">{l}</dt><dd className="break-words font-semibold">{v}</dd></div>)}
      </dl>
      {d.terbit_error && d.status === "menunggu_persetujuan" && (
        <p className="text-fs-13 text-kn-danger-text" data-testid={`ft-publish-error-${d.id}`}>Kas belum terbit: {d.terbit_error}</p>)}
      {d.batal_tertunda && d.batal_gl_error && <p className="text-fs-13 text-kn-danger-text">{d.batal_gl_error}</p>}
      {alasan && <p className="text-fs-13 text-kn-text-2" data-testid={`ft-action-note-${d.id}`}>{alasan}</p>}
    </div>
  );
}

/** Tombol satu dokumen: di baris (kecil) dan di kaki rincian. Tombol mati: alasannya tertulis di rincian. */
function BarisAksi({ d, aksi, mati, rincian = false, onSetujui, onTerima, onBatal }) {
  const id = (n) => `ft-${rincian ? "rinci-" : ""}${n}-${d.id}`;
  const prop = (a) => ({ kecil: !rincian, disabled: mati || Boolean(a.alasan), title: a.alasan || undefined });
  return (
    <>
      {aksi.batal && <Button {...prop(aksi.batal)} jenis={rincian ? "bahaya" : "teks"} testId={id("cancel")} onClick={onBatal}>{aksi.batal.label}</Button>}
      {aksi.setujui && <Button {...prop(aksi.setujui)} jenis={rincian ? "utama" : "biasa"} testId={id("approve")} onClick={onSetujui}>{aksi.setujui.label}</Button>}
      {aksi.terima && <Button {...prop(aksi.terima)} jenis={rincian ? "utama" : "biasa"} testId={id("receive")} onClick={onTerima}>{aksi.terima.label}</Button>}
    </>
  );
}

/** Satu pop-up "Terima dana": tanggal uang masuk rekening tujuan (bawaan = rencana, tidak sebelum tanggal kirim). */
function TerimaModal({ doc, onClose, onTerima }) {
  const [tanggal, setTanggal] = useState(doc.tanggal_terima || "");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <FormModal open onClose={onClose} title={`Terima Pindah Dana ${doc.number}`} icon={ArrowDownLeft} size="sm" testId="ft-receive-form"
      subtitle={`${formatCurrency(doc.nominal)} masuk ${doc.rekening_tujuan}`} submitLabel="Catat diterima"
      submitTestId="ft-receive-submit" busy={busy} error={err} submitDisabled={!tanggal}
      onSubmit={async () => {
        if (tanggal < doc.tanggal_kirim) { setErr("Tanggal terima tidak boleh sebelum tanggal kirim."); return; }
        setBusy(true);
        setErr((await onTerima(doc, tanggal)) || "");
        setBusy(false);
      }}>
      <div className="grid gap-2">
        <label className="field-label">Tanggal dana masuk <span className="req">*</span></label>
        <KNDatePicker data-testid="ft-receive-date" value={tanggal} min={doc.tanggal_kirim} clearable={false} onChange={setTanggal} />
        <p className="text-fs-13 text-kn-text-2">
          Dikirim {formatDate(doc.tanggal_kirim)} dari {doc.rekening_asal}. Kas masuk {doc.rekening_tujuan} dicatat pada tanggal ini.
        </p>
      </div>
    </FormModal>
  );
}
