/**
 * BuktiKasModal (G5-C BK-1, O7-3/O7-4) — pop-up baku (`DetailModal`) Bukti Kas Keluar / Masuk untuk SATU sasaran:
 *
 *  · `cashId`    — satu transaksi kas (tombol "Bukti kas" di baris Transaksi Kas, rincian jurnal kas, rincian pengeluaran
 *                  kas kecil / klaim): bukti aktif yang memuatnya, atau — belum ada — **Buat bukti kas** (per transaksi);
 *  · `lineId`    — satu baris mutasi Rekonsiliasi Bank yang tercocok / dicatat: bukti untuk kas-kasnya, dan **Buat bukti
 *                  kas** untuk kas yang belum berbukti (`POST /api/bukti-kas/mutasi/{id}`);
 *  · `voucherId` — satu bukti (daftar bagian Bukti kas).
 *
 * Tiap bukti: judul (Bukti Kas Keluar/Masuk), nomor, status, rekening, tanggal, total, daftar transaksi kas + akun lawan
 * (baris kas yang dibatalkan sesudah masuk bukti ditandai), cetak lewat registri PDF (`DocumentActionsBar` jenis
 * `cash_voucher_out|in`: naskah, kop, TTD per PT di Desainer PDF), dan **Batalkan bukti** beralasan (`cash_voucher.void`;
 * kasnya bebas untuk bukti baru). Bukti kas tidak menjurnal. Izin dari `currentUser.permissions` (bukan nama peran).
 */
import { useCallback, useEffect, useState } from "react";
import { Ban, FilePlus2, FileText } from "lucide-react";
import DetailModal from "../../../components/DetailModal";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import useIntentKey from "../../../hooks/useIntentKey";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { entityShortById } from "../../../utils/entityLabel";
import {
  JENIS_BUKTI, STATUS_BUKTI, batalBukti, buatBukti, buatBuktiMutasi, buktiUntukKas, buktiUntukMutasi, izinBukti, modeBukti,
  rincianBukti,
} from "./buktiKasApi";

export default function BuktiKasModal({ cashId = "", lineId = "", voucherId = "", currentUser, entities = [], onClose,
  onChanged }) {
  const izin = izinBukti(currentUser?.permissions);
  const [state, setState] = useState("memuat");   // memuat | siap | galat
  const [error, setError] = useState("");
  const [bukti, setBukti] = useState([]);
  const [belum, setBelum] = useState([]);           // kas tanpa bukti (sasaran kas / mutasi)
  const [busy, setBusy] = useState(false);
  const [aksiErr, setAksiErr] = useState("");
  const intentBuat = useIntentKey("bkv");
  const intentBatal = useIntentKey("bkvb");

  const load = useCallback(async () => {
    setState("memuat");
    try {
      if (voucherId) {
        setBukti([await rincianBukti(voucherId)]); setBelum([]);
      } else if (cashId) {
        const r = await buktiUntukKas(cashId);
        setBukti(r?.bukti?.id ? [await rincianBukti(r.bukti.id)] : []);
        setBelum(r?.bukti?.id ? [] : [cashId]);
      } else if (lineId) {
        const r = await buktiUntukMutasi(lineId);
        setBukti(await Promise.all((r?.bukti || []).map((b) => rincianBukti(b.id))));
        setBelum(r?.bisa_buat ? (r.kas_belum || []).map((k) => k.cash_id) : []);
      }
      setError(""); setState("siap");
    } catch (e) { setError(apiErrorText(e, "Bukti kas tidak bisa dimuat.")); setState("galat"); }
  }, [cashId, lineId, voucherId]);
  useEffect(() => { load(); }, [load]);

  async function buat() {
    setBusy(true); setAksiErr("");
    try {
      if (lineId) await buatBuktiMutasi(intentBuat, lineId);
      else await buatBukti(intentBuat, [cashId]);
      await load(); onChanged?.();
    } catch (e) { setAksiErr(apiErrorText(e, "Bukti kas gagal dibuat.")); } finally { setBusy(false); }
  }

  async function batal(doc) {
    const alasan = await askReason({ title: `Batalkan ${doc.judul || "bukti kas"} ${doc.number}?`, danger: true,
      reasonLabel: "Alasan pembatalan", confirmLabel: "Batalkan bukti", testId: "bukti-kas-batal-reason",
      message: "Transaksi kasnya tidak berubah dan bisa dibuatkan bukti baru (bernomor berikutnya)." });
    if (alasan === null) return;
    setBusy(true); setAksiErr("");
    try { await batalBukti(intentBatal, doc.id, alasan); await load(); onChanged?.(); }
    catch (e) { setAksiErr(apiErrorText(e, "Bukti kas gagal dibatalkan.")); } finally { setBusy(false); }
  }

  const judul = bukti.length === 1 ? `${bukti[0].judul} ${bukti[0].number}` : "Bukti kas";
  return (
    <DetailModal framed size="lg" label={judul} testId="bukti-kas-modal" onClose={onClose}>
      <div className="grid gap-3" data-testid="bukti-kas">
        <div className="flex flex-wrap items-center gap-2">
          <FileText size={15} aria-hidden="true" className="text-kn-action" />
          <h2 className="text-fs-16 font-bold text-kn-text" data-testid="bukti-kas-title">Bukti kas</h2>
          {belum.length > 0 && izin.buat && state === "siap" && (
            <button type="button" data-testid="bukti-kas-buat" className="primary-button btn-sm ml-auto whitespace-nowrap"
              disabled={busy} onClick={buat}><FilePlus2 size={13} aria-hidden="true" />
              {belum.length > 1 ? ` Buat bukti kas (${belum.length} transaksi)` : " Buat bukti kas"}</button>)}
        </div>
        {state === "galat" && <ErrorNotice testId="bukti-kas-error" message={error} onRetry={load} />}
        {aksiErr && <ErrorNotice testId="bukti-kas-aksi-error" message={aksiErr} onDismiss={() => setAksiErr("")} />}
        {state === "memuat" && <p className="text-fs-12 text-kn-text-2" data-testid="bukti-kas-memuat">Memuat bukti kas…</p>}
        {state === "siap" && !bukti.length && (
          <p className="text-fs-13 text-kn-text-2" data-testid="bukti-kas-kosong">
            {lineId && !belum.length ? "Mutasi ini belum punya transaksi kas untuk dibuatkan bukti."
              : izin.buat ? "Transaksi ini belum dibuatkan bukti kas. Buat sekarang untuk dicetak dan ditandatangani."
                : "Transaksi ini belum dibuatkan bukti kas. Pembuatannya oleh pemegang izin membuat bukti kas."}</p>)}
        {state === "siap" && bukti.map((d) => (
          <BuktiKasKartu key={d.id} doc={d} currentUser={currentUser} entities={entities} busy={busy}
            bolehBatal={izin.batal} onBatal={() => batal(d)} />
        ))}
      </div>
    </DetailModal>
  );
}

export function BuktiKasKartu({ doc, currentUser, entities = [], busy = false, bolehBatal = false, onBatal }) {
  const jenis = JENIS_BUKTI[doc.jenis] || { label: "", judul: doc.judul || "Bukti kas", docType: doc.doc_type };
  const st = STATUS_BUKTI[doc.status] || { label: doc.status_label || doc.status, tone: "neutral", icon: "circle" };
  const aktif = doc.status === "aktif";
  return (
    <section className="section-card" data-testid={`bukti-kas-${doc.id}`}>
      <div className="section-head">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <h3 className="text-fs-14 font-bold text-kn-text">{doc.judul || jenis.judul}</h3>
          <span className="font-mono text-fs-13 text-kn-text" data-testid={`bukti-kas-number-${doc.id}`}>{doc.number}</span>
          <StatusBadge status={doc.status} label={st.label} tone={st.tone} icon={st.icon} testId={`bukti-kas-status-${doc.id}`} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {aktif && (
            <DocumentActionsBar docType={doc.doc_type || jenis.docType} sourceId={doc.id} entityId={doc.entity_id}
              number={doc.number} label={doc.judul || jenis.judul} esignable={false} currentUser={currentUser} hideWhatsapp
              status={doc.status} />)}
          {aktif && bolehBatal && (
            <button type="button" data-testid={`bukti-kas-batal-${doc.id}`} className="secondary-button btn-sm whitespace-nowrap"
              disabled={busy} onClick={onBatal}><Ban size={13} aria-hidden="true" /> Batalkan bukti</button>)}
        </div>
      </div>
      <div className="section-body grid gap-3">
        {doc.ada_batal && (
          <p className="text-fs-12 text-kn-warning-text" data-testid={`bukti-kas-ada-batal-${doc.id}`}>
            Ada transaksi kas di bukti ini yang sudah dibatalkan. Batalkan bukti ini lalu buat ulang bila perlu dicetak lagi.</p>)}
        {!aktif && doc.alasan_batal && (
          <p className="text-fs-12 text-kn-text" data-testid={`bukti-kas-alasan-${doc.id}`}>
            <b>Dibatalkan{doc.dibatalkan_oleh ? ` oleh ${doc.dibatalkan_oleh}` : ""}:</b> {doc.alasan_batal}</p>)}
        <div className="grid gap-1 text-fs-12 sm:grid-cols-2">
          <span><span className="text-kn-text-2">Rekening </span><b>{doc.account_name || doc.account_code || "—"}</b></span>
          <span><span className="text-kn-text-2">PT </span><b>{entityShortById(entities, doc.entity_id)}</b></span>
          <span><span className="text-kn-text-2">Tanggal </span><b>{formatDate(doc.tanggal) || "—"}</b></span>
          <span data-testid={`bukti-kas-mode-${doc.id}`}><span className="text-kn-text-2">Isi </span><b>{modeBukti(doc)}</b></span>
          {doc.dibuat_oleh && <span><span className="text-kn-text-2">Dibuat oleh </span><b>{doc.dibuat_oleh}</b></span>}
        </div>
        <div className="table-wrap">
          <table className="data-table" data-testid={`bukti-kas-items-${doc.id}`}>
            <thead><tr><th>No. transaksi</th><th>Tanggal</th><th>Uraian</th><th>Akun lawan</th><th className="text-right">Nominal</th></tr></thead>
            <tbody>
              {(doc.items || []).map((it) => (
                <tr key={it.cash_id} data-testid={`bukti-kas-item-${it.cash_id}`}>
                  <td className="whitespace-nowrap font-mono">
                    {it.number}
                    {it.kas_batal && <span className="ml-1"><StatusBadge status="void" label="Batal" tone="danger" icon="ban" testId={`bukti-kas-item-batal-${it.cash_id}`} /></span>}
                  </td>
                  <td className="whitespace-nowrap">{formatDate(it.txn_date) || "—"}</td>
                  <td>{it.description || "—"}{it.ref_label ? <span className="block text-fs-12 text-kn-text-2">{it.ref_label}</span> : null}</td>
                  <td className="whitespace-nowrap">{(it.akun_lawan || []).map((a) => `${a.code}${a.name ? ` ${a.name}` : ""}`).join(", ") || "—"}</td>
                  <td className="text-right tabular-nums font-semibold">{formatCurrency(it.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-right text-fs-13 font-bold text-kn-text" data-testid={`bukti-kas-total-${doc.id}`}>Total {formatCurrency(doc.total)}</p>
      </div>
    </section>
  );
}
