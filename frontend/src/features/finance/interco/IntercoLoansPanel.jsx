/**
 * IntercoLoansPanel — FASE E-7 (E7f) · **PINJAMAN UANG ANTAR-PT**.
 *
 * Jalur yang pemilik nyatakan memang terjadi: PT A menalangi PT B. Sebelum ini caranya
 * “transfer saja dari rekening”, lalu uangnya tercatat sebagai entah apa — utang-piutang
 * antar-PT tidak pernah cocok. Di sini satu peristiwa uang menghasilkan dokumen kembar,
 * mutasi kas di kedua buku, jurnal IC-AR ↔ IC-AP, dan eliminasi otomatis di konsolidasi.
 *
 * Bunga TIDAK diakru sistem (pemilik tidak memintanya) — kolom catatan bunga ada supaya
 * kesepakatannya terbaca, bukan supaya angkanya dikarang.
 *
 * Fase 3 · P4 (L-03) — pop-up Angsuran & Pinjaman baru (`.modal-card` buatan sendiri) → `FormModal` baku; galat
 * aksi angsuran kini juga tampil DI DALAM pop-up (bilah galat panel tertutup lapisan pop-up).
 */
import MoneyInput from "../../../components/MoneyInput";
import KNDatePicker from "@/components/KNDatePicker";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Banknote, Plus, RefreshCw, HandCoins } from "lucide-react";
import { openFinanceCase } from "../cases/caseDeepLink";
import axios, { API } from "../../../services/apiClient";
import HelpTip from "../../../components/HelpTip";
import KNSelect from "../../../components/KNSelect";
import ListToolbar from "../../../components/ListToolbar";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import BatalkanUang from "../../../components/BatalkanUang";   // PP-41
import Button, { IconButton } from "../../../components/Button";

const NADA_STATUS = { draft: "neutral", disbursed: "info", partially_repaid: "warning", repaid: "success", cancelled: "neutral" };

const apiText = (e, f = "Terjadi kesalahan.") => apiErrorText(e, f);

export default function IntercoLoansPanel({ entities = [], entityId = "", canWrite = false, focusId = "" }) {
  const [items, setItems] = useState([]);
  const [summary, setSummary] = useState({});
  const [meta, setMeta] = useState({ statuses: [] });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [repayFor, setRepayFor] = useState(null);
  const [repayAmt, setRepayAmt] = useState("");
  // PK-12 — satu Idempotency-Key per niat, satu instans per aksi: cairkan / batal / angsur (kirim ulang sesudah
  // koneksi putus tidak memindahkan kas dua kali).
  const disburseIntent = useIntentKey("icl-cair");
  const cancelIntent = useIntentKey("icl-batal");
  const repayIntent = useIntentKey("icl-angsur");
  const intents = { disburse: disburseIntent, cancel: cancelIntent, repay: repayIntent };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = entityId && entityId !== "all" ? { entity_id: entityId } : {};
      const res = await axios.get(`${API}/interco/loans`, { params });
      setItems(res.data?.items || []);
      setSummary(res.data?.summary || {});
      setErr("");
    } catch (e) { setErr(apiText(e, "Gagal memuat pinjaman antar-PT.")); }
    finally { setLoading(false); }
  }, [entityId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    axios.get(`${API}/interco/loans/meta`).then((r) => setMeta(r.data)).catch(() => {});
  }, []);

  const label = (s) => (meta.statuses || []).find((x) => x.id === s)?.label || s;
  // PK-25 — dokumen yang lahir dari kasus "pelanggan membayar ke PT yang salah" (label jenis dari server).
  const kindLabel = (k) => (meta.kinds || []).find((x) => x.id === k)?.label || "Titipan salah transfer";

  async function act(loan, path, body, okMsg) {
    setBusy(loan.id); setErr("");
    try {
      const isi = body || {};
      await intents[path].send({ id: loan.id, aksi: path, ...isi },
        (k) => moneyPost(`${API}/interco/loans/${loan.id}/${path}`, isi, k));
      setMsg(okMsg); setTimeout(() => setMsg(""), 5000);
      setRepayFor(null); setRepayAmt("");
      await load();
    } catch (e) {
      await load();   // G2-C — kalah dari orang lain: keadaan terbaru langsung tampil di belakang pesannya
      setErr(apiText(e));
    } finally { setBusy(""); }
  }
  const angsur = repayFor && (items.find((x) => x.id === repayFor.id) || repayFor);

  return (
    <div className="space-y-3" data-testid="interco-loans-panel">
      {err && <div className="notice-bar danger" data-testid="loan-error"><span>{err}</span><button onClick={() => setErr("")}>×</button></div>}
      {msg && <div className="notice-bar success" data-testid="loan-notice"><span>{msg}</span><button onClick={() => setMsg("")}>×</button></div>}

      <div className="grid gap-3 sm:grid-cols-3">
        <Kpi label="Dipinjamkan (belum kembali)" value={formatCurrency(summary.outstanding_lent || 0)} testid="loan-kpi-lent" />
        <Kpi label="Dipinjam (belum dibayar)" value={formatCurrency(summary.outstanding_borrowed || 0)} testid="loan-kpi-borrowed" />
        <Kpi label="Jumlah Dokumen" value={summary.total || 0} testid="loan-kpi-count" />
      </div>

      <div>
      <ListToolbar testId="loan-toolbar" judul={<>Pinjaman antar-PT <HelpTip label="Tentang pinjaman antar-PT"
        text="Saat dicairkan, uang benar-benar berpindah: kas keluar di PT pemberi dan kas masuk di PT penerima, dengan jurnal Piutang dan Utang Antar-Perusahaan di masing-masing buku. Saldonya diangsur, tidak saling dikurangkan, dan dieliminasi di Konsolidasi Grup. Bunga tidak dihitung sistem; tulis kesepakatannya di catatan bunga." /></>}
        count={`${summary.total || 0} pinjaman`} actions={<>
        <IconButton icon={RefreshCw} label="Muat ulang" onClick={load} testId="loan-refresh" />
        {canWrite && <Button jenis="utama" icon={Plus} testId="loan-create-btn" onClick={() => setShowCreate(true)}>Pinjaman baru</Button>}
      </>} />
      <ResponsiveTable testId="loan-table" rows={items} rowTestId={(l) => `loan-row-${l.id}`} loading={loading} activeKey={focusId || undefined}
        what="pinjaman antar-PT" empty={<span data-testid="loan-empty">Belum ada pinjaman antar-PT.</span>} stickyActions columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (l) => (
            <><b>{l.number}</b>{l.kind === "salah_transfer" && <StatusBadge className="ml-1" tone="special" icon="tag" label={kindLabel(l.kind)} testId={`loan-kind-${l.id}`} />}</>) },
          { key: "arah", header: "Arah", mobile: "subtitle", render: (l) => <>{l.role === "lender" ? "Memberi ke" : "Menerima dari"} <b>{l.role === "lender" ? l.borrower_entity_name : l.lender_entity_name}</b></> },
          { key: "purpose", header: "Tujuan", lebar: 300, mobileWrap: true, render: (l) => (l.kind === "salah_transfer" && l.origin?.id ? (
            <button type="button" className="kn-tautan text-left" data-testid={`loan-case-${l.id}`}
              onClick={() => openFinanceCase({ caseId: l.origin.id, number: l.origin.number })}>
              Kasus {l.origin.number || "keuangan"}: pelanggan membayar ke PT yang salah
            </button>) : l.purpose) },
          { key: "principal", header: "Pokok", align: "right", render: (l) => formatCurrency(l.principal) },
          { key: "outstanding", header: "Sisa", align: "right", mobile: "amount", render: (l) => <b>{formatCurrency(l.outstanding)}</b> },
          { key: "status", header: "Status", mobile: "badge", render: (l) => <StatusBadge tone={NADA_STATUS[l.status] || "neutral"} label={label(l.status)} testId={`loan-status-${l.id}`} /> },
        ]}
        actions={canWrite ? (l) => {
          if (l.status === "draft" && l.role === "lender") {
            return (
              <>
                <Button kecil icon={HandCoins} testId={`loan-disburse-${l.id}`} disabled={busy === l.id}
                  onClick={() => act(l, "disburse", {}, `${l.number} dicairkan. Kas berpindah dan jurnal terbit di kedua buku.`)}>Cairkan</Button>
                <Button kecil jenis="teks" testId={`loan-cancel-${l.id}`} disabled={busy === l.id}
                  onClick={() => act(l, "cancel", { reason: "dibatalkan sebelum dicairkan" }, `${l.number} dibatalkan.`)}>Batal</Button>
              </>);
          }
          const angsuran = (l.repayments || []).filter((r) => !r.voided);
          const terakhir = angsuran[angsuran.length - 1];
          const dibatalkan = (kabar) => { setMsg(kabar); setTimeout(() => setMsg(""), 5000); load(); };
          return (
            <>
              {["disbursed", "partially_repaid"].includes(l.status)
                && <Button kecil testId={`loan-repay-${l.id}`} onClick={() => { setRepayFor(l); setRepayAmt(String(l.outstanding || "")); }}>Angsur</Button>}
              {l.role === "lender" && terakhir && (   /* PP-41 — mundurnya berurutan: angsuran terakhir dulu, baru pencairannya */
                <BatalkanUang jenis="angsur_pinjaman" docId={l.id} butir={String(terakhir.seq)} label={`Batalkan angsuran #${terakhir.seq}`}
                  onDone={() => dibatalkan(`Angsuran #${terakhir.seq} ${l.number} dibatalkan.`)} />)}
              {l.role === "lender" && !terakhir && l.status === "disbursed" && l.kind !== "salah_transfer" && (
                <BatalkanUang jenis="cair_pinjaman" docId={l.id} label="Batalkan pencairan" onDone={() => dibatalkan(`Pencairan ${l.number} dibatalkan.`)} />)}
            </>);
        } : undefined} />
      </div>

      {showCreate && (
        <CreateLoanModal entities={entities} defaultEntity={entityId}
          onClose={() => setShowCreate(false)}
          onCreated={(res) => {
            setShowCreate(false);
            setMsg(`Pinjaman ${res.lender.number} ⇄ ${res.borrower.number} dibuat (draf). Tekan Cairkan bila uangnya sudah siap dipindah.`);
            setTimeout(() => setMsg(""), 7000);
            load();
          }} />
      )}

      {repayFor && (
        <FormModal open onClose={() => setRepayFor(null)} size="sm" icon={HandCoins} testId="loan-repay-modal"
          busy={busy === repayFor.id} title={`Angsuran ${repayFor.number}`}
          subtitle={`Sisa pinjaman ${formatCurrency(angsur.outstanding)}. Uang akan berpindah dari ${repayFor.borrower_entity_name} ke ${repayFor.lender_entity_name}, dan jurnalnya terbit di kedua buku.`}
          footer={(
            <div className="flex items-center justify-end gap-2">
              <Button onClick={() => setRepayFor(null)} disabled={busy === repayFor.id}>Batal</Button>
              <Button jenis="utama" testId="loan-repay-confirm" disabled={busy === repayFor.id || !(Number(repayAmt) > 0)} onClick={() => act(repayFor, "repay", { amount: Number(repayAmt), note: "", sisa_dilihat: angsur.outstanding },
                  `Angsuran ${formatCurrency(Number(repayAmt))} untuk ${repayFor.number} dicatat.`)}>
                Catat angsuran
              </Button>
            </div>
          )}>
          {err && <div className="notice-bar danger mb-2" data-testid="loan-repay-error"><span>{err}</span><button type="button" onClick={() => setErr("")}>×</button></div>}
          <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">Jumlah angsuran</label>
          <MoneyInput testId="loan-repay-amount" className="field" value={repayAmt} onChange={setRepayAmt} />
        </FormModal>
      )}
    </div>
  );
}

function Kpi({ label, value, testid }) {
  return (
    <div className="rounded-xl border border-kn-divider bg-white p-3" data-testid={testid}>
      <div className="text-fs-12 text-kn-text-2">{label}</div>
      <div className="mt-1 text-fs-20 font-bold tabular-nums text-kn-text">{value}</div>
    </div>
  );
}

function CreateLoanModal({ entities, defaultEntity, onClose, onCreated }) {
  const [lender, setLender] = useState(defaultEntity && defaultEntity !== "all" ? defaultEntity : "");
  const [borrower, setBorrower] = useState("");
  const [principal, setPrincipal] = useState("");
  const [purpose, setPurpose] = useState("");
  const [interestNote, setInterestNote] = useState("");
  const [returnDate, setReturnDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // PK-12 — satu niat pinjaman baru = satu Idempotency-Key.
  const intent = useIntentKey("icl-baru");

  const opts = useMemo(() => (entities || [])
    .filter((e) => (e.status || "active") === "active")
    .map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.id })), [entities]);

  async function submit() {
    if (!lender || !borrower) { setErr("Pilih badan usaha pemberi & penerima."); return; }
    if (lender === borrower) { setErr("Pemberi & penerima harus berbeda."); return; }
    if (!(Number(principal) > 0)) { setErr("Jumlah pinjaman harus lebih dari 0."); return; }
    if (purpose.trim().length < 5) { setErr("Tujuan pinjaman wajib diisi (minimal 5 huruf)."); return; }
    setBusy(true); setErr("");
    try {
      const body = {
        lender_entity_id: lender, borrower_entity_id: borrower,
        principal: Number(principal), purpose: purpose.trim(),
        interest_note: interestNote, agreed_return_date: returnDate,
      };
      const res = await intent.send(body, (k) => moneyPost(`${API}/interco/loans`, body, k));
      onCreated(res.data);
    } catch (e) { setErr(apiText(e, "Gagal membuat pinjaman.")); }
    finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} icon={Banknote} testId="loan-create-modal" busy={busy}
      title="Pinjaman Uang Antar-PT"
      footer={(
        <div className="flex items-center justify-end gap-2">
          <Button onClick={onClose} disabled={busy}>Batal</Button>
          <Button jenis="utama" testId="loan-create-submit" onClick={submit} disabled={busy || !lender || !borrower || lender === borrower || !(Number(principal) > 0) || purpose.trim().length < 5}>
            {busy ? "Menyimpan…" : "Simpan sebagai Draf"}
          </Button>
        </div>
      )}>
      <div className="space-y-3">
        {err && <div className="notice-bar danger" data-testid="loan-create-error"><span>{err}</span><button onClick={() => setErr("")}>×</button></div>}
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">PT Pemberi (piutang) *</label>
            {/* UAT 24 Okt (audit UI tahap 2) — G1-30: PT lawan tanpa PT yang sama; nominal MoneyInput. */}
            <KNSelect data-testid="loan-lender" className="field" value={lender}
              onValueChange={setLender} options={opts.filter((o) => o.value !== borrower)} placeholder="Pilih badan usaha…" />
          </div>
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">PT Penerima (utang) *</label>
            <KNSelect data-testid="loan-borrower" className="field" value={borrower}
              onValueChange={setBorrower} options={opts.filter((o) => o.value !== lender)} placeholder="Pilih badan usaha…" />
          </div>
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">Jumlah Pinjaman *</label>
            <MoneyInput testId="loan-principal" className="field" value={principal} onChange={setPrincipal} placeholder="0" />
          </div>
          <div>
            <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">Rencana Kembali</label>
            <KNDatePicker data-testid="loan-return-date" value={returnDate} onChange={setReturnDate} />
          </div>
        </div>
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">Tujuan Pinjaman *</label>
          <input data-testid="loan-purpose" className="field" value={purpose}
            onChange={(e) => setPurpose(e.target.value)}
            placeholder="mis. menutup kebutuhan modal kerja bulan ini" />
        </div>
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">
            Catatan Bunga / Biaya <span className="font-normal text-kn-text-2">(tidak dihitung sistem)</span>
          </label>
          <input data-testid="loan-interest-note" className="field" value={interestNote}
            onChange={(e) => setInterestNote(e.target.value)}
            placeholder="mis. tanpa bunga · atau 1%/bulan dibayar saat pelunasan" />
        </div>
      </div>
    </FormModal>
  );
}
