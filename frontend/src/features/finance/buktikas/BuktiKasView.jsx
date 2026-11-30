/**
 * BuktiKasView (G5-C BK-1, O7-3/O7-4) — bagian **Bukti kas** di Kas & Bank › Transaksi Kas (`CashManagementView`; tanpa
 * menu sendiri): daftar Bukti Kas Keluar / Masuk PT (`GET /api/bukti-kas?jenis&q&page&page_size`), buka → `BuktiKasModal`
 * (cetak lewat registri, batal), dan **Gabung transaksi** (`GabungBuktiModal`): Finance memilih rekening + arah, mencentang
 * transaksi kas yang belum berbukti (`GET /api/bukti-kas/calon`) → satu bukti gabungan (`POST /api/bukti-kas`, ber-
 * Idempotency-Key). Bawaan tetap per transaksi (tombol "Bukti kas" di baris Transaksi Kas, O7-3).
 *
 * Izin: bagian tampil untuk `cash_voucher.view`; Gabung untuk `cash_voucher.create` (pemanggil yang memasang bagian ini).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { FileStack, FolderOpen, Layers, RefreshCw } from "lucide-react";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import KNPager from "../../../components/KNPager";
import { SearchBox } from "../../../components/ListControls";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import StatusBadge from "../../../components/StatusBadge";
import EntityBadge from "../../../components/EntityBadge";
import EntityGatedButton from "../../../components/EntityGatedButton";
import CashAccountField, { cashAccountBlocked } from "../../../components/CashAccountField";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import BuktiKasModal from "./BuktiKasModal";
import { JENIS_BUKTI, STATUS_BUKTI, buatBukti, calonBukti, daftarBukti, izinBukti, modeBukti } from "./buktiKasApi";

export const BUKTI_PAGE_SIZE = 25;
export const TEKS_KOSONG_BUKTI = "Belum ada bukti kas. Buat dari tombol Bukti kas di baris transaksi, atau gabungkan beberapa transaksi.";
const ARAH = [{ value: "out", label: "Keluar (BKK)" }, { value: "in", label: "Masuk (BKM)" }];

export default function BuktiKasView({ currentUser, selectedEntity = "all", entities = [], refreshKey = 0, onChanged }) {
  const izin = izinBukti(currentUser?.permissions);
  const [jenis, setJenis] = useState("");
  const [q, setQ] = useState("");
  const [qDebounced, setQDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [buka, setBuka] = useState("");
  const [gabung, setGabung] = useState(false);

  useEffect(() => { const t = setTimeout(() => setQDebounced(q.trim()), 300); return () => clearTimeout(t); }, [q]);
  const load = useCallback(async () => {
    setState("loading");
    try {
      const params = { page, page_size: BUKTI_PAGE_SIZE };
      if (jenis) params.jenis = jenis;
      if (qDebounced) params.q = qDebounced;
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      setData(await daftarBukti(params)); setError(""); setState("ready");
    } catch (e) { setError(apiErrorText(e, "Daftar bukti kas tidak bisa dimuat.")); setState("error"); }
  }, [page, jenis, qDebounced, selectedEntity]);
  useEffect(() => { load(); }, [load, refreshKey]);

  const rows = data?.items || [];
  const kosong = qDebounced ? `Tidak ada bukti kas yang cocok dengan “${qDebounced}”.` : TEKS_KOSONG_BUKTI;
  return (
    <section className="section-card" data-testid="bukti-kas-section">
      <div className="section-head">
        <div className="flex min-w-0 items-center gap-2">
          <FileStack size={15} aria-hidden="true" className="text-kn-action" />
          <h2 data-testid="bukti-kas-section-title">Bukti kas</h2>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" data-testid="bukti-kas-refresh" className="icon-button" onClick={load} aria-label="Muat ulang">
            <RefreshCw size={14} className={state === "loading" ? "animate-spin" : ""} /></button>
          {izin.buat && (
            <EntityGatedButton selectedEntity={selectedEntity} what="menggabung transaksi ke satu bukti kas" hint={false}
              data-testid="bukti-kas-gabung-btn" className="secondary-button btn-sm whitespace-nowrap" onClick={() => setGabung(true)}>
              <Layers size={13} aria-hidden="true" /> Gabung transaksi</EntityGatedButton>)}
        </div>
      </div>
      <div className="section-body grid gap-3">
        <SearchBox value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder="Cari nomor bukti, nomor transaksi, uraian…"
          testId="bukti-kas-search" />
        <FilterSelect testId="bukti-kas-jenis" ariaLabel="Jenis bukti kas" value={jenis || "all"}
          onChange={(k) => { setJenis(k === "all" ? "" : k); setPage(1); }}
          options={[{ key: "all", label: "Semua" }, { key: "bkk", label: JENIS_BUKTI.bkk.judul }, { key: "bkm", label: JENIS_BUKTI.bkm.judul }]} />
        {state === "error" ? <ErrorNotice testId="bukti-kas-list-error" message={error} onRetry={load} /> : (
          <ResponsiveTable testId="bukti-kas-table" rows={rows} rowKey="id" rowTestId={(r) => `bukti-kas-row-${r.id}`}
            loading={state === "loading" && !data} empty={<span data-testid="bukti-kas-list-empty">{kosong}</span>}
            onRowClick={(r) => setBuka(r.id)} stickyActions
            columns={[
              { key: "number", header: "Nomor", mobile: "title", render: (r) => (
                <span className="block min-w-0">
                  <span className="block whitespace-nowrap font-bold text-kn-action">{r.number}</span>
                  <span className="block whitespace-nowrap text-fs-12 text-kn-text-2">{formatDate(r.tanggal) || "—"} · {JENIS_BUKTI[r.jenis]?.label || ""}</span>
                  {selectedEntity === "all" && r.entity_id && <span className="mt-0.5 block"><EntityBadge entityId={r.entity_id} /></span>}
                </span>) },
              { key: "account", header: "Rekening · Isi", mobile: "field", render: (r) => (
                <span className="block min-w-0">
                  <span className="block max-w-[200px] truncate font-semibold text-kn-text">{r.account_name || "—"}</span>
                  <span className="block text-fs-12 text-kn-text-2" data-testid={`bukti-kas-row-mode-${r.id}`}>{modeBukti(r)}</span>
                </span>) },
              { key: "total", header: "Total", align: "right", mobile: "field", priority: 1,
                render: (r) => <span className="tabular-nums font-semibold whitespace-nowrap">{formatCurrency(r.total)}</span> },
              { key: "status", header: "Status", mobile: "badge", render: (r) => {
                const st = STATUS_BUKTI[r.status] || { label: r.status_label || r.status, tone: "neutral", icon: "circle" };
                return <StatusBadge status={r.status} label={st.label} tone={st.tone} icon={st.icon} testId={`bukti-kas-row-status-${r.id}`} />;
              } },
            ]}
            actions={(r) => (
              <button type="button" data-testid={`bukti-kas-open-${r.id}`} className="secondary-button btn-sm whitespace-nowrap"
                onClick={() => setBuka(r.id)}><FolderOpen size={13} aria-hidden="true" /> Buka</button>)}
            footer={data && data.total > 0 ? (
              <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-fs-12 text-kn-text-2">
                <span data-testid="bukti-kas-total">{data.total} bukti kas</span>
                <KNPager page={page} pageSize={BUKTI_PAGE_SIZE} total={data.total} onChange={setPage} testId="bukti-kas-pager" />
              </div>
            ) : null}
          />)}
      </div>
      {buka && (
        <BuktiKasModal voucherId={buka} currentUser={currentUser} entities={entities}
          onClose={() => { setBuka(""); load(); }} onChanged={onChanged} />)}
      {gabung && (
        <GabungBuktiModal selectedEntity={selectedEntity} onClose={() => setGabung(false)}
          onDone={(doc) => { setGabung(false); setBuka(doc.id); load(); onChanged?.(); }} />)}
    </section>
  );
}

/** Pop-up baku "Gabung transaksi ke satu bukti kas": rekening + arah → centang transaksi kas yang belum berbukti. */
export function GabungBuktiModal({ selectedEntity, onClose, onDone }) {
  const [accountId, setAccountId] = useState("");
  const [accState, setAccState] = useState("memuat");
  const [arah, setArah] = useState("out");
  const [calon, setCalon] = useState(null);   // null = belum dimuat
  const [calonErr, setCalonErr] = useState("");
  const [pilih, setPilih] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("bkvg");

  useEffect(() => {
    setPilih([]); setCalon(null); setCalonErr("");
    if (!accountId) return undefined;
    let hidup = true;
    calonBukti({ account_id: accountId, direction: arah, entity_id: selectedEntity })
      .then((r) => { if (hidup) setCalon(r?.items || []); })
      .catch((e) => { if (hidup) setCalonErr(apiErrorText(e, "Transaksi kas tidak bisa dimuat.")); });
    return () => { hidup = false; };
  }, [accountId, arah, selectedEntity]);

  const total = useMemo(() => (calon || []).filter((k) => pilih.includes(k.cash_id))
    .reduce((s, k) => s + (Number(k.amount) || 0), 0), [calon, pilih]);
  const toggle = (id) => setPilih((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  async function submit() {
    setErr("");
    if (pilih.length < 2) { setErr("Pilih minimal dua transaksi kas untuk digabung (satu transaksi: pakai tombol Bukti kas di barisnya)."); return; }
    setBusy(true);
    try { onDone(await buatBukti(intent, pilih)); }
    catch (e) { setErr(apiErrorText(e, "Bukti kas gabungan gagal dibuat.")); } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} size="md" icon={Layers} testId="bukti-kas-gabung"
      title="Gabung transaksi ke satu bukti kas"
      subtitle="Transaksi dari rekening dan arah yang sama, yang belum punya bukti kas."
      busy={busy} error={err} submitLabel={pilih.length ? `Buat bukti (${pilih.length} transaksi)` : "Buat bukti"}
      submitTestId="bukti-kas-gabung-submit" submitDisabled={cashAccountBlocked(accState, accountId) || pilih.length < 2}
      onSubmit={submit}>
      <div className="grid gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <CashAccountField entityId={selectedEntity} value={accountId} onChange={setAccountId} onState={setAccState}
            testId="bukti-kas-gabung-account" />
          <div className="grid gap-1.5">
            <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Arah</label>
            <KNSelect data-testid="bukti-kas-gabung-arah" className="field" value={arah} onValueChange={setArah} options={ARAH} />
          </div>
        </div>
        {calonErr && <p className="text-fs-12 text-kn-danger-text" data-testid="bukti-kas-gabung-error">{calonErr}</p>}
        {accountId && calon === null && !calonErr && <p className="text-fs-12 text-kn-text-2">Memuat transaksi kas…</p>}
        {calon && !calon.length && (
          <p className="text-fs-12 text-kn-text-2" data-testid="bukti-kas-gabung-kosong">
            Semua transaksi kas rekening dan arah ini sudah punya bukti kas.</p>)}
        {calon && calon.length > 0 && (
          <ul className="grid gap-1.5" data-testid="bukti-kas-gabung-list">
            {calon.map((k) => (
              <li key={k.cash_id}>
                <label className="flex cursor-pointer items-center gap-2 rounded-md border border-kn-divider px-2 py-1.5 text-fs-13">
                  <input type="checkbox" data-testid={`bukti-kas-gabung-cek-${k.cash_id}`} checked={pilih.includes(k.cash_id)}
                    onChange={() => toggle(k.cash_id)} />
                  <span className="min-w-0 flex-1">
                    <span className="block font-mono font-semibold text-kn-text">{k.number}</span>
                    <span className="block truncate text-fs-12 text-kn-text-2">{formatDate(k.txn_date)} · {k.description || k.ref_label || "—"}</span>
                  </span>
                  <span className="tabular-nums font-semibold">{formatCurrency(k.amount)}</span>
                </label>
              </li>
            ))}
          </ul>)}
        {pilih.length > 0 && (
          <p className="text-right text-fs-13 font-bold text-kn-text" data-testid="bukti-kas-gabung-total">
            {pilih.length} transaksi · Total {formatCurrency(total)}</p>)}
      </div>
    </FormModal>
  );
}
