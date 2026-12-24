/**
 * JournalProposalsPanel — KF-T6 (GL-06): jurnal manual yang menunggu orang kedua (Buku Besar › Jurnal).
 *
 * Bila aturan "Jurnal manual" di Pengaturan › Persetujuan › Kontrol dua orang = "Harus dua orang" (atau nilainya di atas
 * batas nominal), jurnal manual tersimpan sebagai USULAN (`/api/gl/journal-proposals`) dan baru diposting setelah orang
 * lain yang berwenang menyetujuinya. Pengusul tidak bisa menyetujui usulannya sendiri (server menolak 403).
 *
 *  · `JournalProposalBanner` — pita "{n} jurnal manual menunggu orang kedua" + tombol buka saringan.
 *  · `JournalProposalsPanel` — daftar berhalaman dengan tombol Setujui (konfirmasi nominal + PT) dan Tolak (alasan).
 *    G6-A (VB-3) — daftar juga memuat DRAF yang lahir dari templat jurnal berulang (label "Berulang · <bulan>", tombol
 *    Ubah → `PATCH /api/gl/journal-proposals/{id}`: tanggal, keterangan, nilai baris). Draf disetujui lewat tombol yang
 *    sama; pembuat templat & pengubah draf menjadi pembanding orang kedua (server).
 */
import { useEffect, useState } from "react";
import { Clock, Pencil, XCircle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import Button from "../../components/Button";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import { usePagedList } from "../../hooks/usePagedList";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPatch, moneyPost } from "../../utils/moneyRequest";
import apiErrorText from "../../utils/apiError";
import { labelBerulang, totalJurnal } from "./recurring/recurringShared";
import { confirmMoney, reasonMoney } from "../../utils/moneyConfirm";
import { formatCurrency, formatDate, formatDateTime } from "../../utils/formatters";

/** Kolom CSV layar (INV-UI-07); Excel lewat Pusat Export dataset `journal_proposals`. */
const PROPOSAL_CSV_COLUMNS = [
  { header: "Tanggal jurnal", get: (p) => p?.payload?.date || "" },
  { header: "Keterangan", get: (p) => p?.payload?.description || "" },
  { key: "total_debit", header: "Nilai", type: "num" },
  { key: "proposed_by", header: "Diajukan oleh" },
  { key: "proposed_at", header: "Tanggal diajukan", type: "date" },
];

export function JournalProposalBanner({ refreshKey, onOpen }) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    let alive = true;
    axios.get(`${API}/gl/journal-proposals`, { params: { status: "pending", page: 1, page_size: 1 } })
      .then((r) => { if (alive) setCount(Number(r.data?.total || 0)); })
      .catch(() => { if (alive) setCount(0); });   // pita hanya petunjuk; daftar lengkap punya galatnya sendiri
    return () => { alive = false; };
  }, [refreshKey]);
  if (!count) return null;
  return (
    <div className="notice-bar warning mb-2 flex items-center gap-2" data-testid="gl-proposal-banner">
      <Clock size={14} /> <span>{count} jurnal manual menunggu orang kedua</span>
      <button type="button" className="link-button ml-auto" onClick={onOpen}
        data-testid="gl-proposal-banner-open">Lihat</button>
    </div>
  );
}

export default function JournalProposalsPanel({ refreshKey, entities = [], onChanged, onNotice }) {
  const paged = usePagedList("/gl/journal-proposals", { params: { status: "pending,draft" }, pageSize: 20 });
  const [ubah, setUbah] = useState(null);   // G6-A — draf berulang yang sedang diubah
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState("");
  const approveIntent = useIntentKey("jpa");
  const rejectIntent = useIntentKey("jpr");
  useEffect(() => { paged.refresh(); }, [refreshKey]); // eslint-disable-line

  const label = (p) => p?.payload?.description || "Jurnal manual";
  const approve = async (p) => {
    if (!(await confirmMoney({
      title: `Setujui jurnal manual “${label(p)}”?`,
      effect: `Jurnal diposting ke buku besar dengan pengusul ${p.proposed_by || "—"} dan Anda sebagai penyetuju.`,
      amount: p.total_debit, entityId: p.entity_id, entities, confirmLabel: "Setujui & Posting",
      testId: "jprop-approve-confirm",
    }))) return;
    setBusy(p.id); setError(null);
    try {
      const r = await approveIntent.send({ id: p.id, aksi: "approve" },
        (k) => moneyPost(`${API}/gl/journal-proposals/${p.id}/approve`, undefined, k));
      onNotice && onNotice(`Jurnal ${r?.data?.journal_number || ""} diposting.`.replace("  ", " "));
      paged.refresh(); onChanged && onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  };
  const reject = async (p) => {
    const reason = await reasonMoney({
      title: `Tolak jurnal manual “${label(p)}”?`, effect: "Usulan ditolak; tidak ada jurnal yang diposting.",
      amount: p.total_debit, entityId: p.entity_id, entities, confirmLabel: "Tolak", danger: true,
      reasonLabel: "Alasan penolakan", testId: "jprop-reject-confirm",
    });
    if (reason === null) return;
    setBusy(p.id); setError(null);
    try {
      const body = { reason };
      await rejectIntent.send({ id: p.id, ...body },
        (k) => moneyPost(`${API}/gl/journal-proposals/${p.id}/reject`, body, k));
      onNotice && onNotice("Usulan jurnal ditolak.");
      paged.refresh(); onChanged && onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  };

  return (
    <div data-testid="gl-proposals">
      <JournalDraftModal draft={ubah} onClose={() => setUbah(null)}
        onSaved={() => { setUbah(null); onNotice && onNotice("Draf jurnal diubah — setujui untuk memposting."); paged.refresh(); }} />
      {error ? <ErrorNotice message={error} onDismiss={() => setError(null)} testId="gl-proposals-error" /> : null}
      <ResponsiveTable testId="gl-proposals-table" rows={paged.items} loading={paged.loading} error={paged.error} onRetry={paged.refresh}
        what="usulan jurnal" rowTestId={(p) => `gl-proposal-row-${p.id}`} empty="Tidak ada jurnal manual yang menunggu persetujuan."
        columns={[
          { key: "date", header: "Tanggal", mobile: "subtitle", render: (p) => formatDate(p.payload?.date) },
          { key: "label", header: "Keterangan", mobile: "title", lebar: 340, render: (p) => <span title={label(p)}>{label(p)}</span> },
          { key: "asal", header: "Asal", render: (p) => (p.status === "draft"
            ? <span data-testid={`gl-proposal-draf-${p.id}`}>Draf · {labelBerulang(p)}{p.nominal_mode === "perkiraan" ? " · sesuaikan nominal" : ""}</span> : "Diajukan manual") },
          { key: "proposed_by", header: "Diajukan oleh", render: (p) => <span title={formatDateTime(p.proposed_at)}>{p.proposed_by || "—"}, {formatDate(p.proposed_at)}</span> },
          { key: "total_debit", header: "Nilai", align: "right", mobile: "amount", render: (p) => <b>{formatCurrency(p.total_debit)}</b> },
        ]}
        actions={(p) => (
          <>
            <Button kecil onClick={() => approve(p)} disabled={!!busy} testId={`gl-proposal-approve-${p.id}`}>Setujui</Button>
            <RowMenu label={`Aksi lain ${label(p)}`} testId={`gl-proposal-menu-${p.id}`} items={[
              p.status === "draft" && { key: "ubah", label: "Ubah draf", icon: Pencil, disabled: !!busy, onClick: () => setUbah(p), testId: `gl-proposal-edit-${p.id}` },
              { key: "tolak", label: "Tolak", icon: XCircle, bahaya: true, disabled: !!busy, onClick: () => reject(p), testId: `gl-proposal-reject-${p.id}` },
            ]} />
          </>
        )}
        footer={paged.items.length > 0 && (
          <PaginationBar {...propHalaman(paged)} testId="gl-proposals-pager" label="usulan"
            exportConfig={{ columns: PROPOSAL_CSV_COLUMNS, rows: paged.items, fetchAll: paged.fetchAll,
              filename: "usulan-jurnal-manual" }}
            exportSpec={{ dataset: "journal_proposals", label: "usulan-jurnal-manual",
              filters: [["status", "in", ["pending", "draft"]]], sort: [{ key: "proposed_at", dir: "desc" }] }} />
        )} />
    </div>
  );
}


/** G6-A (VB-3) — ubah draf usulan jurnal berulang: tanggal, keterangan, nilai debit/kredit per baris (akun tetap; ganti
 *  akun lewat templatnya). Server memeriksa ulang aturan jurnal manual. */
export function JournalDraftModal({ draft, onClose, onSaved }) {
  const [form, setForm] = useState({ date: "", description: "", lines: [] });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const niat = useIntentKey("jpd");
  useEffect(() => {
    if (!draft) return;
    setErr("");
    setForm({ date: draft.payload?.date || "", description: draft.payload?.description || "",
      lines: (draft.payload?.lines || []).map((l) => ({ ...l, debit: String(l.debit || ""), credit: String(l.credit || "") })) });
  }, [draft]);
  const t = totalJurnal(form.lines);
  const setBaris = (i, k, v) => setForm((f) => ({ ...f, lines: f.lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)) }));
  async function simpan() {
    if (!t.seimbang) { setErr("Total debit harus sama dengan total kredit dan lebih dari 0."); return; }
    const body = { date: form.date, description: form.description, lines: form.lines.map((l) => ({
      account_code: l.account_code, debit: Number(l.debit) || 0, credit: Number(l.credit) || 0, description: l.description || "" })) };
    setBusy(true); setErr("");
    try {
      await niat.send(body, (k) => moneyPatch(`${API}/gl/journal-proposals/${draft.id}`, body, k));
      onSaved?.();
    } catch (e) { setErr(apiErrorText(e, "Draf jurnal belum bisa diubah.")); } finally { setBusy(false); }
  }
  return (
    <FormModal open={!!draft} onClose={onClose} title="Ubah draf jurnal berulang" icon={Pencil} size="lg"
      testId="gl-draft-form" onSubmit={simpan} busy={busy} error={err} submitLabel="Simpan draf" submitTestId="gl-draft-save"
      subtitle="Draf belum terposting. Sesudah disimpan, setujui dari daftar usulan.">
      <div className="grid gap-3 sm:grid-cols-2 text-fs-12">
        <label className="block"><span className="mb-1 block font-semibold text-kn-text-2">Tanggal jurnal</span>
          <input type="date" className="field" data-testid="gl-draft-date" value={form.date}
            onChange={(e) => setForm((f) => ({ ...f, date: e.target.value }))} /></label>
        <label className="block"><span className="mb-1 block font-semibold text-kn-text-2">Keterangan</span>
          <input className="field" data-testid="gl-draft-desc" value={form.description}
            onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))} /></label>
      </div>
      <table className="mt-3 w-full text-fs-12" data-testid="gl-draft-lines">
        <thead><tr className="text-left text-kn-text-2"><th>Akun</th><th className="text-right">Debit</th><th className="text-right">Kredit</th></tr></thead>
        <tbody>
          {form.lines.map((l, i) => (
            <tr key={i}><td>{l.account_code} {l.account_name || ""}</td>
              <td><input className="field text-right tabular-nums" inputMode="decimal" data-testid={`gl-draft-debit-${i}`}
                value={l.debit} onChange={(e) => setBaris(i, "debit", e.target.value)} /></td>
              <td><input className="field text-right tabular-nums" inputMode="decimal" data-testid={`gl-draft-credit-${i}`}
                value={l.credit} onChange={(e) => setBaris(i, "credit", e.target.value)} /></td></tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-fs-12" data-testid="gl-draft-total">Debit {formatCurrency(t.debit)} · Kredit {formatCurrency(t.credit)}
        {!t.seimbang && <span className="ml-2 text-kn-danger-text">belum seimbang</span>}</p>
    </FormModal>
  );
}
