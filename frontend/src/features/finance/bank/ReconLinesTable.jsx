/**
 * FASE G-8 — ReconLinesTable: daftar mutasi bank dengan SKOR + ALASANNYA, usulan
 * 1-klik, gabung N:1 (beberapa mutasi → satu transaksi buku), titipan dana, dan
 * abaikan/lepas.
 *
 * Prinsip layar ini: pengguna harus tahu KENAPA sistem menganggap sesuatu cocok.
 * Karena itu skor selalu ditampilkan bersama daftar alasan berpoin (di jendela rincian).
 *
 * G7-L4 — dua sisi berdampingan: mutasi bank (tanggal, keterangan, masuk, keluar) dan catatan di buku; satu tindakan per
 * baris (`recon-aksi-{id}`). Semua tombol yang disebut di bawah ini ada di jendela rincian (`recon-line-detail`, klik baris,
 * isinya `RincianMutasi`); cara menulis status dan sisi buku ada di `mutasiTampil`.
 *
 * Fase 4 · R2 (L-03) — pop-up "Gabung ke 1 transaksi" `.modal-card` buatan sendiri → `FormModal` baku (layar penuh
 * di HP). Testid tetap (`recon-group-modal`, `recon-group-cand-*`, `recon-group-error`).
 *
 * PM-T3 — mutasi yang memuat kode bayar pesanan (`pay_code_hits`) diberi lencana "Kode bayar {kode}"; bila pesanan itu
 * belum punya kwitansi yang menunggu dicocokkan, tombol **Catat sebagai kwitansi** (MN-T3: semua mutasi masuk belum cocok; `onRecordReceipt`) membuka
 * form kwitansi terisi. Lencana & tombol ada di sel Keterangan (kolom Tindakan tidak melebar).
 *
 * F1 (kwitansi otomatis dari mutasi) — penanda `f1` baris: kartu → alasan berkalimat di sel Keterangan
 * (`recon-f1-reason-{id}`); kwitansi dibatalkan → tanda "tidak diproses otomatis lagi" (`recon-f1-voided-{id}`); kwitansi
 * otomatis jalur B/C (`match_type` `auto_receipt`) → lencana "Kwitansi otomatis" (`recon-f1-auto-{id}`), kwitansi dicatat
 * dari mutasi → "Kwitansi dari mutasi". "Batalkan kwitansi" (`recon-f1-void-{id}`, `onVoidReceipt` — pemanggil hanya
 * memberikannya kepada pemegang `ar_receipt.void` + `cash.create`) untuk kwitansi yang LAHIR dari mutasi (R8).
 *
 * G3-E1 (RB-1) — tombol **Catat dari mutasi** (`recon-catat-{id}`, `onCatat` — pemanggil hanya memberikannya kepada
 * pemegang izin pencatat) membuka pop-up jenis (`CatatMutasiModal`). Baris berpengajuan di atas batas orang kedua
 * (`ajuan_catat`) menampilkan pengajuannya + Setujui/Tolak (`canApprove` = `bank_line.approve`) dan Batalkan pengajuan
 * (pengaju, `userId`). Baris yang dicatat sebagai dokumen (`match_type` `dokumen`: Pindah Dana, Setor pajak, setoran gaji)
 * menampilkan dokumennya + **Batalkan pencatatan** (alasan wajib; jurnal balik, baris kembali belum cocok). Pintasan
 * Catat biaya/bunga bank hanya bagi `canBook` (`bank_line.post`; bawaan = `canEdit` untuk pemanggil lama).
 * Tinjauan akhir G3 (U-I3) — pengajuan yang Setujui-nya sudah melahirkan kas (jurnal gagal, `kas_tertinggal`): Tolak dan
 * Batalkan pengajuan tidak ditawarkan (server menolak); kalimat mengarahkan ke Setujui lagi / Posting Gagal, dan
 * **Batalkan pencatatan** (`recon-ajuan-kas-batal-{id}`, jurnal balik) tersedia bagi pencatat (`onCatat`).
 *
 * G5-C (BK-1, tambahan pemilik 1: "harus ada juga di rekonsiliasi") — baris tercocok / dicatat dari mutasi punya tombol
 * **Bukti kas** (`recon-bukti-{id}`, `cash_voucher.view`) → `BuktiKasModal` untuk kas baris itu: buka/cetak bukti yang ada,
 * atau buat untuk kas yang belum berbukti (`cash_voucher.create`).
 */
import { useEffect, useMemo, useState } from "react";
import { Layers } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import Button from "../../../components/Button";
import DetailModal from "../../../components/DetailModal";
import ErrorNotice from "../../../components/ErrorNotice";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import FormModal from "../../../components/FormModal";
import useIsMobile from "../../../hooks/useIsMobile";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm } from "../../../services/confirmService";
import ReconPayablePicker, { jenisBayar } from "./ReconPayablePicker";   // MN-T3 — pilih dokumen, bayar lewat satu form Bayar pemasok
import { can } from "../../../config/roles";
import { confirmMoney } from "../../../utils/moneyConfirm";   // pelatihan 18 Nov — `02` N5 (aksi uang berkonfirmasi)
import { useEntityScope } from "../../../context/EntityScopeContext";
import { reasonMoney } from "../../../utils/moneyConfirm";
import { askReason } from "../../../services/confirmService";
import BuktiKasModal from "../buktikas/BuktiKasModal";   // G5-C (BK-1)
import { Angka, useHalaman } from "../tabelUang";
import RincianMutasi from "./RincianMutasi";
import { STATUS_MUTASI, sisiBuku, tertahanMutasi } from "./mutasiTampil";

const NADA = { perhatian: "text-kn-warning-text", redup: "text-kn-text-2" };
const CSV = [
  { header: "Tanggal", type: "date", get: (l) => l.stmt_date }, { header: "Keterangan", get: (l) => l.description }, { header: "Pihak", get: (l) => l.counterparty },
  { header: "Referensi", get: (l) => l.ref }, { header: "Masuk", type: "num", get: (l) => (l.direction === "in" ? l.amount : 0) },
  { header: "Keluar", type: "num", get: (l) => (l.direction === "in" ? 0 : l.amount) },
  { header: "Status", get: (l) => (STATUS_MUTASI[l.status] || STATUS_MUTASI.unmatched).label },
  { header: "Catatan di buku", get: (l) => (l.matched_txns || []).map((t) => t.number).join(", ") || sisiBuku(l).teks },
];

export default function ReconLinesTable({ lines, busy, onAction, onOpenMatch, onReload,
  onError, onNotify, onRecordReceipt = null, recordBlockReason = "", perms = {}, canEdit = true, onVoidReceipt = null,
  onCatat = null, canBook = null, canApprove = false, userId = "", cari = "", loading = false, disaring = false, onReset }) {
  const bolehCatatLangsung = canBook === null ? canEdit : canBook;   // G3-E1 — pintasan biaya/bunga = `bank_line.post`
  // Uji peran kustom 18 Nov (agen A) — cocokkan/lepas/abaikan/titipkan/biaya & bunga bank = `cash.create` di server
  // (routers/bank_reconciliation.py). Pemegang lihat saja (`canEdit=false`) tidak lagi melihat tombol yang pasti 403.
  // MN-T3 — "Bayar pemasok" dari mutasi keluar hanya bagi pemegang izin bayar dokumennya. Perbaikan G4 (I-3) — tagihan
  // per jenis: izin tagihan usaha ATAU tagihan biaya (`jenisBayar`, sama dengan pemilihnya).
  const canPaySupplier = (can(perms, "contra_bon", "pay") && can(perms, "contra_bon", "view"))
    || jenisBayar(perms).length > 0;
  const kata = String(cari || "").trim().toLowerCase();
  const rows = useMemo(() => (lines || []).filter((l) => !kata
    || `${l.description || ""} ${l.counterparty || ""} ${l.ref || ""} ${l.amount || ""} ${formatCurrency(l.amount)} ${(l.matched_txns || []).map((t) => t.number).join(" ")}`
      .toLowerCase().includes(kata)), [lines, kata]);
  const h = useHalaman(rows, { pageSize: 25 });
  const hp = useIsMobile();
  // Jendela rincian mengikuti baris terbaru dari server; barisnya hilang dari daftar (saringan) → jendela tertutup.
  const [bukaId, setBukaId] = useState("");
  const buka = (lines || []).find((l) => l.id === bukaId) || null;
  useEffect(() => { if (bukaId && !loading && !buka) setBukaId(""); }, [bukaId, loading, buka]);
  const [picked, setPicked] = useState([]);
  const [groupTxn, setGroupTxn] = useState(null);   // { candidates, total }
  // FASE G-7 US8 — baris dana KELUAR bisa langsung melunasi satu kontrabon.
  const [cbLine, setCbLine] = useState(null);
  // INV-UI-03 — modal WAJIB menampilkan penolakannya sendiri: bilah error layar
  // induk berada di belakang lapisan modal ini, jadi tak terlihat pengguna.
  const [mErr, setMErr] = useState("");
  // G5-C (BK-1) — bukti kas baris tercocok (izin `cash_voucher.view`; buat/batal diperiksa di pop-up & server).
  const lihatBukti = can(perms, "cash_voucher", "view");
  const [buktiLine, setBuktiLine] = useState("");

  const selectable = useMemo(
    () => (lines || []).filter((l) => l.status === "unmatched"), [lines]);
  const pickedLines = useMemo(
    () => selectable.filter((l) => picked.includes(l.id)), [selectable, picked]);
  const pickedTotal = useMemo(
    () => pickedLines.reduce((a, l) => a + Number(l.amount || 0), 0), [pickedLines]);

  function toggle(id) {
    setPicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
  }

  async function openGroup() {
    setMErr("");
    try {
      const first = pickedLines[0];
      // Uji rekonsiliasi R5 (18 Nov) — kandidat `group` dinilai terhadap TOTAL mutasi terpilih (dulu terhadap nominal
      // mutasi pertama saja, sehingga transaksi yang menampung semua bagiannya tidak pernah tampil).
      const r = await axios.get(`${API}/bank-reconciliation/lines/${first.id}/candidates`,
        { params: { limit: 25, mode: "group", total: pickedTotal } });
      setGroupTxn({ candidates: r.data?.candidates || [], total: pickedTotal });
    } catch (e) { setMErr(apiErrorText(e)); onError?.(e); }
  }

  async function doGroup(txnId) {
    try {
      const r = await axios.post(`${API}/bank-reconciliation/match-group`,
        { line_ids: pickedLines.map((l) => l.id), txn_id: txnId });
      onNotify(`${r.data.lines} mutasi digabung ke transaksi ${r.data.txn_number} `
        + `(${formatCurrency(r.data.allocated_total)}).`);
      setPicked([]); setGroupTxn(null);
      await onReload();
    } catch (e) { setMErr(apiErrorText(e)); onError?.(e); }
  }

  // Pelatihan 18 Nov (`02_STANDAR` N5) — tiga tombol baris yang MELAHIRKAN kas + jurnal baru (biaya bank, bunga bank,
  // titipkan) dulu langsung memposting sekali klik. Kini bertanya dulu dengan nominal, PT, dan jurnal yang terbit.
  const { entities = [] } = useEntityScope() || {};
  const JURNAL_BARIS = {
    charge: {
      title: "Catat biaya bank?", confirmLabel: "Catat biaya bank", action: "book-charge", body: { kind: "charge" },
      effect: (l) => `Mutasi keluar "${l.description || "tanpa keterangan"}" dibukukan sebagai biaya administrasi bank: `
        + "kas keluar dari rekening ini dan jurnal Dr Beban Adm Bank / Cr Bank.",
      done: "Biaya bank dibukukan (Dr Beban Adm Bank / Cr Bank).",
    },
    interest: {
      title: "Catat bunga bank?", confirmLabel: "Catat bunga bank", action: "book-charge", body: { kind: "interest" },
      effect: (l) => `Mutasi masuk "${l.description || "tanpa keterangan"}" dibukukan sebagai bunga · jasa giro: `
        + "kas masuk ke rekening ini dan jurnal Dr Bank / Cr Pendapatan Bunga.",
      done: "Bunga · jasa giro dibukukan (Dr Bank / Cr Pendapatan Bunga).",
    },
    holding: {
      title: "Titipkan dana ini?", confirmLabel: "Titipkan dana", action: "holding", body: { note: "" },
      effect: (l) => `Dana masuk "${l.description || "tanpa keterangan"}" belum diketahui pengirimnya: dicatat sebagai `
        + "titipan dana (kas masuk dan jurnal Dr Bank / Cr Titipan) sampai dialokasikan.",
      done: "Dana dititipkan (jurnal Dr Bank / Cr Titipan terbit).",
    },
  };
  async function jurnalBaris(l, jenis) {
    const j = JURNAL_BARIS[jenis];
    const ok = await confirmMoney({ title: j.title, effect: j.effect(l), amount: l.amount, entityId: l.entity_id,
      entities, confirmLabel: j.confirmLabel, testId: `recon-${jenis}-confirm` });
    if (!ok) return;
    // G3-E1 (tinjauan putaran 1, Minor 3) — biaya bank di atas batas orang kedua hanya DIAJUKAN: pesan dari server.
    await onAction(l.id, j.action, j.body, j.action === "book-charge"
      ? (res) => (res?.hasil === "diajukan" && res?.pesan ? res.pesan : j.done) : j.done);
  }

  // G3-E1 — pengajuan "catat dari mutasi" di atas batas orang kedua, dan batal pencatatan jenis dokumen.
  async function setujuiAjuan(l) {
    const aj = l.ajuan_catat || {};
    const ok = await confirmMoney({ title: "Setujui pencatatan dari mutasi?", amount: aj.nominal, entityId: l.entity_id,
      entities, confirmLabel: "Setujui & catat", testId: "recon-ajuan-setujui-confirm",
      effect: `${aj.label || "Pencatatan"} ${aj.account_code || ""} yang diajukan ${aj.diajukan_oleh || ""} dicatat: kas `
        + "keluar dari rekening ini, jurnalnya terbit, dan mutasi tertaut." });
    if (ok) await onAction(l.id, "catat/setujui", {}, `${aj.label || "Pencatatan"} disetujui dan dicatat.`);
  }
  async function tolakAjuan(l) {
    const reason = await askReason({ title: "Tolak pengajuan pencatatan?", reasonLabel: "Alasan menolak",
      message: `${l.ajuan_catat?.label || "Pengajuan"} ${formatCurrency(l.ajuan_catat?.nominal)} ditolak; mutasi kembali `
        + "perlu keputusan.", reasonRequired: true, reasonMinLength: 5, confirmLabel: "Tolak", danger: true,
      testId: "recon-ajuan-tolak-reason" });
    if (reason !== null && reason !== undefined) await onAction(l.id, "catat/tolak", { reason }, "Pengajuan ditolak.");
  }
  async function batalAjuan(l) {
    const ok = await askConfirm({ title: "Batalkan pengajuan ini?", confirmLabel: "Batalkan pengajuan",
      message: "Pengajuan dicabut tanpa kas dan jurnal; mutasi kembali perlu keputusan.", testId: "recon-ajuan-batal-confirm" });
    if (ok) await onAction(l.id, "catat/batal-ajuan", {}, "Pengajuan dibatalkan.");
  }
  async function batalKasAjuan(l) {   // tinjauan akhir G3 (U-I3)
    const kt = l.kas_tertinggal || {};
    const reason = await reasonMoney({ title: `Batalkan kas ${kt.number || ""}?`, amount: l.amount, entityId: l.entity_id,
      entities, confirmLabel: "Batalkan pencatatan", danger: true, reasonLabel: "Alasan membatalkan",
      testId: "recon-ajuan-kas-batal-reason",
      effect: `Kas ${kt.number || ""} dari persetujuan dibatalkan (jurnal pembalik terbit). Pengajuannya tetap menunggu: `
        + "sesudah itu bisa ditolak, dibatalkan, atau disetujui lagi." });
    if (reason !== null && reason !== undefined) {
      await onAction(l.id, "catat/batal", { reason }, `Kas ${kt.number || ""} dibatalkan; pengajuan masih menunggu.`);
    }
  }
  async function batalCatat(l) {
    const dm = l.dari_mutasi || {};
    const reason = await reasonMoney({ title: `Batalkan ${dm.label || "pencatatan"} ${dm.doc_number || ""}?`,
      amount: l.amount, entityId: l.entity_id, entities, confirmLabel: "Batalkan pencatatan", danger: true,
      reasonLabel: "Alasan membatalkan", testId: "recon-catat-batal-reason",
      effect: `Tautan mutasi dilepas dan ${dm.label || "dokumennya"} ${dm.doc_number || ""} dibatalkan (jurnal pembalik `
        + "terbit). Mutasi kembali perlu keputusan." });
    if (reason !== null && reason !== undefined) {
      await onAction(l.id, "catat/batal", { reason }, `${dm.label || "Pencatatan"} ${dm.doc_number || ""} dibatalkan.`);
    }
  }

  async function acceptSuggestion(line, sug) {
    await onAction(line.id, "match", { txn_id: sug.id },
      `Mutasi ditautkan ke ${sug.number} (skor ${Number(sug.score).toFixed(0)}).`);
  }

  async function lepas(l) {
    // Uji adversarial 18 Nov (O3, N5): melepas baris biaya/bunga bank MEMBATALKAN kas & jurnalnya (pembalik terbit), jadi bertanya dulu.
    const kasBank = ["charge", "interest"].includes(l.match_type) || !!l.charge?.cash_txn_id;
    if (kasBank && !(await askConfirm({
      title: `Lepas dan batalkan pencatatan ${(l.charge?.label || "biaya/bunga bank").toLowerCase()}?`,
      message: `Baris ${formatCurrency(l.amount)} kembali ke antrean; transaksi kas `
        + `${l.charge?.cash_number || ""} dan jurnalnya dibatalkan (jurnal pembalik terbit).`,
      confirmLabel: "Lepas & batalkan", danger: true,
    }))) return;
    await onAction(l.id, "unmatch", {}, kasBank ? `Tautan dilepas; kas & jurnal ${(l.charge?.label || "biaya/bunga bank").toLowerCase()} dibatalkan.`
      : "Tautan dilepas.");
  }

  // Tindakan yang membuka form lain menutup rincian dulu (satu jendela pada satu waktu).
  const pindah = (fn) => (fn ? (...a) => { setBukaId(""); fn(...a); } : null);
  const aksi = {
    terima: acceptSuggestion, jurnal: jurnalBaris, lepas, setujuiAjuan, tolakAjuan, batalAjuan, batalKasAjuan, batalCatat,
    abaikan: (l) => onAction(l.id, "ignore", { note: "" }, "Baris diabaikan."),
    batalAbaikan: (l) => onAction(l.id, "unignore", {}, "Baris dikembalikan ke antrean."),
    cocokkan: pindah(onOpenMatch), kwitansi: pindah(onRecordReceipt), catat: pindah(onCatat),
    bayarPemasok: pindah(setCbLine), bukti: pindah((l) => setBuktiLine(l.id)), batalKwitansi: onVoidReceipt,
  };
  const izin = { canEdit, canApprove, canPaySupplier, bolehCatatLangsung, lihatBukti };
  /** Satu tindakan per baris: usulan diterima, pengajuan ditinjau, atau dicocokkan. Selebihnya di jendela rincian. */
  const utama = (l) => {
    if (l.status !== "unmatched") return null;
    const s = (l.suggestions || [])[0];
    if (canEdit && !tertahanMutasi(l)) {
      return s ? <Button kecil testId={`recon-aksi-${l.id}`} disabled={busy === l.id + "match"} onClick={() => acceptSuggestion(l, s)}>Terima usulan</Button>
        : <Button kecil testId={`recon-aksi-${l.id}`} onClick={() => onOpenMatch(l)}>Cocokkan</Button>;
    }
    return tertahanMutasi(l) ? <Button kecil testId={`recon-aksi-${l.id}`} onClick={() => setBukaId(l.id)}>Tinjau</Button> : null;
  };

  return (
    <>
      {pickedLines.length >= 2 && (
        <div className="notice-bar info mb-2 flex-wrap" data-testid="recon-group-bar">
          <span className="min-w-0 flex-1"><b>{pickedLines.length} mutasi</b> dipilih, jumlah <b className="tabular-nums">{formatCurrency(pickedTotal)}</b>.
            Bisa digabung ke satu transaksi di buku.</span>
          <Button kecil testId="recon-group-clear" onClick={() => setPicked([])}>Bersihkan</Button>
          <Button kecil jenis="utama" testId="recon-group-open" onClick={openGroup}>Gabung ke satu transaksi</Button>
        </div>
      )}
      {mErr && !groupTxn && <ErrorNotice message={mErr} onDismiss={() => setMErr("")} testId="recon-group-open-error" />}

      {/* Kiri = mutasi bank (tanggal, keterangan, masuk, keluar); kanan = catatan di buku dan statusnya. */}
      <ResponsiveTable testId="recon-lines-table" rows={h.pageRows} rowTestId={(l) => `recon-line-${l.id}`} what="mutasi bank" loading={loading && !(lines || []).length}
        onRowClick={(l) => setBukaId(l.id)} activeKey={bukaId || undefined} filtered={Boolean(kata) || disaring} onReset={onReset}
        empty={kata || disaring ? "Tidak ada mutasi yang cocok dengan saringan ini."
          : canEdit ? "Belum ada mutasi untuk rekening ini. Masukkan rekening koran lewat Impor mutasi bank." : "Belum ada mutasi untuk rekening ini."}
        columns={[
          canEdit && { key: "pilih", header: <span className="sr-only">Pilih</span>, mobile: "hidden", render: (l) => (l.status === "unmatched" && !tertahanMutasi(l) ? (
            <input type="checkbox" data-testid={`recon-pick-${l.id}`} aria-label={`Pilih mutasi ${l.description || ""}`} checked={picked.includes(l.id)}
              onClick={(e) => e.stopPropagation()} onChange={() => toggle(l.id)} />) : " ") },
          { key: "stmt_date", header: "Tanggal", mobile: "subtitle", render: (l) => formatDate(l.stmt_date) },
          { key: "description", header: "Mutasi bank", mobile: "title", lebar: 290 },
          ...(hp ? [{ key: "amount", header: "Nominal (Rp)", align: "right", mobile: "amount", render: (l) => (
            <span className="tabular-nums">{l.direction === "in" ? "+" : "−"}<Angka v={l.amount} nada={l.direction === "in" ? "beres" : ""} tebal /></span>) }] : [
            { key: "masuk", header: "Masuk (Rp)", align: "right", render: (l) => (l.direction === "in" ? <Angka v={l.amount} nada="beres" tebal /> : "–") },
            { key: "keluar", header: "Keluar (Rp)", align: "right", render: (l) => (l.direction === "in" ? "–" : <Angka v={l.amount} tebal />) }]),
          { key: "buku", header: "Catatan di buku", mobileLabel: "Catatan di buku", lebar: 230, render: (l) => {
            const b = sisiBuku(l);
            return b.teks ? <span className={NADA[b.nada] || ""} title={b.teks}>{b.teks}</span> : "–";
          } },
          { key: "status", header: "Status", mobile: "badge", render: (l) => {
            const st = STATUS_MUTASI[l.status] || STATUS_MUTASI.unmatched;
            return <StatusBadge status={l.status} tone={st.tone} icon={st.icon} label={st.label} testId={`recon-status-${l.id}`} />;
          } },
        ]}
        actions={utama}
        footer={rows.length > 0 ? <PaginationBar {...h.bar} testId="recon-pager" label="mutasi" exportConfig={{ columns: CSV, ...h.unduh, filename: "mutasi-bank" }} /> : null} />

      {buka && (
        <DetailModal onClose={() => setBukaId("")} label="Rincian mutasi bank" testId="recon-line-detail">
          <div className="section-card">
            <div className="section-head"><h2>Rincian mutasi bank</h2>
              <button type="button" className="icon-button ml-auto" aria-label="Tutup" data-testid="recon-line-detail-close" onClick={() => setBukaId("")}>×</button></div>
            <div className="section-body">
              <RincianMutasi l={buka} busy={busy} izin={izin} aksi={aksi} userId={userId} recordBlockReason={recordBlockReason} />
            </div>
          </div>
        </DetailModal>
      )}

      {groupTxn && (
        <FormModal open onClose={() => setGroupTxn(null)} icon={Layers}
          title={`Gabung ${pickedLines.length} mutasi ke satu transaksi buku`}
          subtitle={(
            <>
              Total mutasi terpilih <b>{formatCurrency(groupTxn.total)}</b> — pilih transaksi buku
              yang nilainya mencukupi.
            </>
          )}
          testId="recon-group-modal">
          {mErr && (
            <ErrorNotice message={mErr} onDismiss={() => setMErr("")}
              testId="recon-group-error" />
          )}
          <div className="rounded border border-kn-divider sm:max-h-[320px] sm:overflow-auto">
            {groupTxn.candidates.length === 0 ? (
              <div className="p-4 text-center text-fs-12 text-kn-text-2">
                Tidak ada transaksi buku yang cocok arah & rentang tanggalnya.
              </div>
            ) : groupTxn.candidates.map((t) => (
              <button type="button" key={t.id} data-testid={`recon-group-cand-${t.id}`}
                className="flex w-full flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-kn-divider px-3 py-2 text-left hover:bg-kn-neutral-soft"
                disabled={Number(t.outstanding) + 0.01 < groupTxn.total}
                onClick={() => doGroup(t.id)}>
                <span className="min-w-0 text-fs-12">
                  <b>{t.number}</b> · {formatDate(t.txn_date)}{" "}
                  <span className="text-kn-text-2">{t.description || ""}</span>
                  {/* Uji rekonsiliasi R5 — alasan teratas (mis. "Sisa transaksi pas sama dengan total mutasi terpilih"). */}
                  {(t.explain || []).length > 0 && (
                    <span className="block text-fs-12 text-kn-text-2">
                      {t.explain.map((e) => `${e.label} (+${Number(e.points).toFixed(0)})`).join(" · ")}
                    </span>
                  )}
                </span>
                <span className="text-fs-12 font-semibold whitespace-nowrap">
                  sisa {formatCurrency(t.outstanding)}
                  {t.score !== undefined && <span className="ml-2 text-fs-12 text-kn-text-2">skor {Number(t.score).toFixed(0)}</span>}
                </span>
              </button>
            ))}
          </div>
        </FormModal>
      )}
      {buktiLine && (
        <BuktiKasModal lineId={buktiLine} currentUser={{ id: userId, permissions: perms }}
          onClose={() => setBuktiLine("")} onChanged={() => onReload?.()} />
      )}
      {cbLine && (
        <ReconPayablePicker line={cbLine} perms={perms} onClose={() => setCbLine(null)}
          onDone={(note) => { setCbLine(null); onNotify(note); onReload?.(); }}
          onError={onError} />
      )}
    </>
  );
}
