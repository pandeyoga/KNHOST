/**
 * PindahUangMukaParts — Kas & Bank bagian 4 (Tugas 4b): bagian layar Pindah saldo uang muka pemasok (spesifikasi §5.4),
 * pola `PindahSaldoTables` + `PindahSaldoModals` (Kas & Bank 1).
 *
 *  · `TabelPemasok` — buku pembantu uang muka pemasok per pemasok (lebih bayar kas · dipotong kontrabon terjurnal · dari
 *    kasus · dikembalikan pemasok · sisa) + jumlah; dipakai juga Kas Kecil › Uang muka terbuka (bentuk baris sama).
 *  · `KeteranganKartu` — pemasok yang saldo uang muka di kartunya (semua PT) berbeda dengan buku pembantu PT ini: kalimat
 *    server, hanya keterangan (§7.9.1).
 *  · `TabelAkun` — akun uang muka karyawan (1-1400) dan akun uang muka pemasok PT: saldo sekarang dan sesudah disetujui
 *    (PT belum pindah) atau saldo sekarang vs buku pembantu (PT sudah pindah).
 *  · `DaftarUsulan` — usulan hidup / terakhir PT itu: status, disiapkan, diputus, dipindah, jurnal (+ susulan), Setujui
 *    (nonaktif beralasan: kontrol dua orang server) / Tolak / Lanjutkan; `RiwayatUsulan` — jejak usulan.
 *  · `SetujuiModal` — orang kedua: pratinjau dimuat ULANG saat dibuka; Setujui nonaktif dengan kalimat bila usulan sudah
 *    diputus, ada penahan, atau angka berubah sejak disiapkan (server menolak hal yang sama, 409) → `POST …/{id}/setujui
 *    {sidik}` dengan sidik angka yang DILIHAT. Galat server tampil di dalam pop-up; 409 → angka dimuat ulang.
 */
import { useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import EmptyState from "../../../components/EmptyState";
import { SupplierCardLink } from "../cards/partyCards";
import { KakiTotal } from "../tabelUang";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate, formatDatesInText, formatDateTime } from "../../../utils/formatters";
import { TabelJurnal } from "./PindahSaldoTables";
import { statusUsulan } from "./cutoverShared";
import { KOLOM_PEMASOK, aksiJejak, alasanTidakBisaSetujui, nominalUsulan } from "./uangMukaPemasokShared";

const rp = (v) => formatCurrency(Number(v) || 0);
const ada = (v) => Math.abs(Number(v) || 0) >= 0.005;

export function TabelPemasok({ baris = [], total = 0, perms, testId = "pum-suppliers", kosong = "Tidak ada uang muka pemasok di PT ini." }) {
  if (!baris.length) return <EmptyState compact testId={`${testId}-empty`} title={kosong} />;
  // Kolom yang nol di semua baris tidak dipasang: tabelnya muat di layar dan kolom kosong tidak perlu dibaca.
  const kolom = KOLOM_PEMASOK.filter((k) => baris.some((r) => ada(r[k.key])));
  return (
    <ResponsiveTable testId={testId} rows={baris} rowKey={(r) => r.supplier_id || r.nama} rowTestId={(r) => `${testId}-row-${r.supplier_id}`} what="uang muka"
      columns={[
        { key: "nama", header: "Pemasok", mobile: "title", lebar: 220, render: (r) => (
          <SupplierCardLink id={r.supplier_id} name={r.nama} perms={perms} testId={`${testId}-name-${r.supplier_id}`} />) },
        ...kolom.map((k) => ({ key: k.key, header: k.label, align: "right", render: (r) => (
          <span className="tabular-nums">{ada(r[k.key]) ? `${k.tanda === "−" ? "−" : ""}${rp(r[k.key])}` : "—"}</span>) })),
        { key: "sisa", header: "Sisa uang muka", align: "right", mobile: "amount", render: (r) => (
          <span className={`font-semibold tabular-nums ${Number(r.sisa) < 0 ? "text-kn-warning-text" : ""}`}
            data-testid={`${testId}-sisa-${r.supplier_id}`}>{rp(r.sisa)}</span>) },
      ]}
      footer={<KakiTotal label={`Jumlah (${baris.length} pemasok)`} butir={[{ label: "Sisa uang muka", nilai: total, testId: `${testId}-total` }]} />} />
  );
}

export function KeteranganKartu({ info = [], testId = "pum-card-info" }) {
  if (!info.length) return null;
  return (
    <ul className="grid gap-0.5 text-fs-12 text-kn-text-2" data-testid={testId}>
      {info.map((x) => <li key={x.supplier_id} data-testid={`${testId}-${x.supplier_id}`}>{x.kalimat}</li>)}
    </ul>
  );
}

export function TabelAkun({ pv }) {
  const aktif = Boolean(pv?.aktif);
  const total = Number(pv?.total) || 0;
  const baris = [
    { akun: pv?.akun_1_1400, isi: aktif ? "Uang muka karyawan" : "Uang muka karyawan + pemasok", saldo: pv?.saldo_1_1400,
      sesudah: (Number(pv?.saldo_1_1400) || 0) - total },
    { akun: pv?.akun_pemasok, isi: "Uang muka pemasok", saldo: pv?.saldo_akun_pemasok, sesudah: (Number(pv?.saldo_akun_pemasok) || 0) + total },
  ].filter((b) => b.akun);
  return (
    <div>
      <ResponsiveTable testId="pum-accounts" rows={baris} rowKey="akun" rowTestId={(b) => `pum-account-${b.akun}`} what="akun" columns={[
        { key: "akun", header: "Akun", mobile: "title", render: (b) => <><span className="font-mono">{b.akun}</span> · {b.isi}</> },
        { key: "saldo", header: "Saldo sekarang", align: "right", render: (b) => <span className="tabular-nums">{rp(b.saldo)}</span> },
        !aktif && { key: "sesudah", header: "Sesudah disetujui", align: "right",
          render: (b) => <span className="tabular-nums" data-testid={`pum-account-after-${b.akun}`}>{rp(b.sesudah)}</span> },
      ]} />
      <p className="mt-1 text-fs-12 text-kn-text-2">
        {aktif ? `Akun ${pv.akun_1_1400} kini hanya uang muka karyawan (dan biaya dibayar dimuka).`
          : `Akun ${pv?.akun_1_1400} juga memuat uang muka karyawan dan biaya dibayar dimuka — yang dipindah hanya uang muka pemasok.`}
      </p>
    </div>
  );
}

function SelJurnal({ u, canJournal, onJurnal }) {
  const tautan = (id, nomor, testId) => (id && canJournal ? (
    <button type="button" className="kn-tautan font-mono" data-testid={testId} onClick={() => onJurnal(id)}>{nomor || "Lihat jurnal"}</button>
  ) : <span className="font-mono">{nomor || "—"}</span>);
  if (!u.journal_number && !u.susulan_journal_number) return <span>{u.status === "disetujui" ? "Tanpa jurnal (nol)" : "—"}</span>;
  return (
    <span className="grid gap-0.5">
      {(u.journal_entry_id || u.journal_number) && tautan(u.journal_entry_id, u.journal_number, `pum-proposal-journal-${u.id}`)}
      {(u.susulan_journal_entry_id || u.susulan_journal_number) && (
        <span className="text-fs-12">susulan {tautan(u.susulan_journal_entry_id, u.susulan_journal_number, `pum-proposal-susulan-${u.id}`)}</span>
      )}
    </span>
  );
}

export function DaftarUsulan({ u, sibuk, canJournal, onSetujui, onTolak, onLanjutkan, onJurnal }) {
  if (!u) return <EmptyState compact testId="pum-proposals-empty" title="Belum ada usulan pindah saldo uang muka pemasok untuk PT ini." />;
  const st = statusUsulan(u.status);
  const ditolak = u.kontrol?.ditolak ? (u.kontrol.pesan || "Rekan lain yang berwenang yang menyetujui.") : "";
  const mati = sibuk === u.id;
  const waktu = (oleh, pada) => <span title={pada ? formatDateTime(pada) : undefined}>{oleh || "—"}{pada ? ` · ${formatDate(pada)}` : ""}</span>;
  return (
    <ResponsiveTable testId="pum-proposals" rows={[u]} rowTestId={() => `pum-proposal-${u.id}`} what="usulan" columns={[
      { key: "label", header: "Usulan", mobile: "title", lebar: 260, render: () => <span className="font-semibold">{u.label}</span> },
      { key: "status", header: "Status", mobile: "badge", render: () => (
        <StatusBadge status={u.status} label={st.label} tone={st.tone} icon={st.icon} testId={`pum-proposal-status-${u.id}`} />) },
      (u.alasan_tolak || u.susulan_gl_status === "failed") && { key: "ket", header: "Keterangan", wrap: true, render: () => (
        <span className="whitespace-normal">{u.alasan_tolak}
          {u.susulan_gl_status === "failed" && (
            <span className="block text-kn-warning-text" data-testid={`pum-proposal-susulan-error-${u.id}`}>
              Jurnal susulan gagal{u.susulan_gl_error ? `: ${u.susulan_gl_error}` : ""}</span>
          )}</span>) },
      { key: "disiapkan", header: "Disiapkan", render: () => waktu(u.disiapkan_oleh, u.disiapkan_pada) },
      { key: "diputus", header: "Diputus", render: () => waktu(u.disetujui_oleh || u.ditolak_oleh, u.disetujui_pada || u.ditolak_pada) },
      { key: "dipindah", header: "Dipindah", align: "right", mobile: "amount",
        render: () => <span className="tabular-nums" data-testid={`pum-proposal-amount-${u.id}`}>{rp(nominalUsulan(u))}</span> },
      { key: "jurnal", header: "Jurnal", render: () => <SelJurnal u={u} canJournal={canJournal} onJurnal={onJurnal} /> },
    ]}
      actions={u.status === "menunggu" ? () => (
        <div className="flex flex-col items-end gap-1">
          <div className="flex flex-wrap justify-end gap-2">
            <Button kecil jenis="utama" testId={`pum-approve-${u.id}`} disabled={mati || Boolean(ditolak)} onClick={() => onSetujui(u)}>Setujui</Button>
            <Button kecil jenis="bahaya" testId={`pum-reject-${u.id}`} disabled={mati} onClick={() => onTolak(u)}>Tolak</Button>
          </div>
          {ditolak && <span className="max-w-[260px] whitespace-normal break-words text-left text-fs-12 text-kn-text-2" data-testid={`pum-approve-why-${u.id}`}>{ditolak}</span>}
        </div>
      ) : u.status === "memproses" ? () => (
        <Button kecil jenis="utama" testId={`pum-resume-${u.id}`} disabled={mati} onClick={() => onLanjutkan(u)}>Lanjutkan</Button>
      ) : undefined} />
  );
}

export function RiwayatUsulan({ u }) {
  const jejak = u?.jejak || [];
  if (!jejak.length) return null;
  return (
    <div className="grid gap-1" data-testid="pum-history">
      <span className="text-fs-12 font-semibold text-kn-text-2">Riwayat usulan</span>
      <ol className="grid gap-0.5 text-fs-12 text-kn-text">
        {jejak.map((j, i) => (
          <li key={i} data-testid={`pum-history-${i}`}>
            <b>{aksiJejak(j.aksi)}</b> · {j.oleh || "—"} · {formatDateTime(j.pada)}
            {j.catatan ? ` — ${formatDatesInText(j.catatan)}` : ""}
          </li>
        ))}
      </ol>
    </div>
  );
}

export function SetujuiModal({ usulan, entityId, pt, perms, onClose, onDone }) {
  const [pv, setPv] = useState(null);
  const [muat, setMuat] = useState("memuat");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  /** Muat ulang angka → "" bila berhasil, kalimat galat bila gagal (juga tampil di pop-up). */
  async function muatAngka() {
    setMuat("memuat");
    try {
      const r = await axios.get(`${API}/uang-muka-pemasok/pindah/${entityId}/pratinjau`);
      setPv(r.data || null);
      setMuat("siap");
      return "";
    } catch (e) {
      const teks = apiErrorText(e, "Angka uang muka pemasok belum bisa dimuat.");
      setPv(null);
      setMuat("galat");
      setErr(teks);
      return teks;
    }
  }
  useEffect(() => { muatAngka(); }, [usulan?.id, entityId]);   // dimuat ulang tiap usulan / PT dibuka

  const alasan = alasanTidakBisaSetujui(pv, usulan);

  async function setujui() {
    if (busy || !pv || alasan) return;
    setBusy(true);
    setErr("");
    try {
      const r = await axios.post(`${API}/uang-muka-pemasok/pindah/${usulan.id}/setujui`, { sidik: pv.sidik });
      onDone?.(r.data);
    } catch (e) {
      const teks = apiErrorText(e, "Pindah saldo uang muka pemasok belum bisa disetujui.");
      // 409 = angka/penahan/periode berubah: angka terbaru dimuat supaya kalimat penahannya tampil di pop-up.
      const galatMuat = e?.response?.status === 409 ? await muatAngka() : "";
      setErr(galatMuat ? `${teks} ${galatMuat}` : teks);   // galat muat ulang tidak tertimpa kalimat 409
    } finally { setBusy(false); }
  }

  const total = Number(pv?.total) || 0;
  return (
    <FormModal open onClose={onClose} title={`Setujui ${usulan.label || "pindah saldo uang muka pemasok"}`} icon={CheckCircle2}
      size="lg" testId="pum-approve-form" subtitle={`Disiapkan ${usulan.disiapkan_oleh || "—"} · angka terbaru dihitung ulang sekarang`}
      onSubmit={setujui} submitLabel="Setujui pindah saldo" submitTestId="pum-approve-submit" busy={busy} error={err}
      submitDisabled={muat !== "siap" || Boolean(alasan)}>
      {muat === "memuat" && <p className="text-fs-13 text-kn-text-2" role="status" data-testid="pum-approve-loading">Menghitung ulang…</p>}
      {pv && muat === "siap" && (
        <div className="grid gap-3">
          <p className="rounded-md border border-kn-divider px-3 py-2 text-fs-13 text-kn-text" data-testid="pum-approve-summary">
            <b className="tabular-nums" data-testid="pum-approve-total">{rp(total)}</b> uang muka pemasok {pt} dipindah dari
            akun {pv.akun_1_1400} ke akun {pv.akun_pemasok} (saat disiapkan {rp(usulan.total)}).
            {ada(total) ? " Jurnalnya bertanggal hari ini;" : " Tidak ada saldo yang dipindah, jadi tanpa jurnal;"} sesudah
            disetujui semua uang muka pemasok {pt} memakai akun {pv.akun_pemasok} dan langkah ini tidak bisa diulang.
          </p>
          {alasan && (
            <div className="notice-bar warning text-fs-13" data-testid="pum-approve-why"><span>{alasan}</span></div>
          )}
          <TabelPemasok baris={pv.baris || []} total={pv.total} perms={perms} testId="pum-approve-suppliers" />
          <TabelJurnal pv={pv} />
        </div>
      )}
    </FormModal>
  );
}
