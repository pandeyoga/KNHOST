/**
 * PengeluaranKasKecilView (G5-C KK-1, O7-1/O7-2/O7-6) — Keuangan › Kas & Bank › Kas Kecil › chip **Pengeluaran**: belanja
 * kecil langsung dari rekening Kas Kecil, berkategori (master kategori yang sama dengan LPJ), langsung terjurnal Dr beban
 * kategori / Cr kas kecil. Tanpa menu baru (O7-1).
 *
 * Alur: **Catat pengeluaran** (pop-up baku `FormModal`) menyimpan DRAF (`POST /api/kas-kecil/pengeluaran`, ber-Idempotency-
 * Key) → rincian: unggah bukti → **Catat** (`POST …/{id}/catat`: kas keluar + jurnal). Nominal di atas batas lokasi rekening
 * (O7-2, `kontrol.pengeluaran_kas_kecil.batas_nominal`, bawaan Rp 1.000.000) atau jumlah orang "2" → tombolnya **Ajukan**:
 * pengeluaran menunggu orang kedua (**Setujui** / **Tolak** beralasan; pengaju tidak bisa memutus sendiri). Kas yang sudah
 * dicatat dibalik dengan **Anulir** beralasan (jurnal balik, kas batal) — kasnya tidak dianulir dari Transaksi Kas.
 *
 * Izin (bukan nama peran): lihat `petty_expense.view` · catat/ubah draf/bukti `create` (hanya pembuat draf) · setujui/tolak
 * `approve` · batal pengajuan orang lain & anulir `void`. Daftar: `GET /api/kas-kecil/pengeluaran?status&q&page&page_size`
 * (+ `status_counts`). Rincian selalu dibaca ulang dari `GET …/{id}` (kas, jurnal, bukti kas) sesudah setiap aksi.
 * `statusAwal` = preset navigasi (Pusat Persetujuan → "Menunggu persetujuan").
 */
import { useCallback, useEffect, useState } from "react";
import { Ban, CheckCircle2, FolderOpen, Pencil, Plus, ReceiptText, RefreshCw, RotateCcw, Send, XCircle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import KNPager from "../../components/KNPager";
import { SearchBox } from "../../components/ListControls";
import DetailModal from "../../components/DetailModal";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "../../components/MoneyInput";
import CashAccountField, { cashAccountBlocked } from "../../components/CashAccountField";
import EntityBadge from "../../components/EntityBadge";
import EntityGatedButton, { EntityGateNote } from "../../components/EntityGatedButton";
import { BudgetCheckNotice } from "../../components/BudgetCheckNotice";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPatch, moneyPost } from "../../utils/moneyRequest";
import { confirmMoney, reasonMoney, rupiahText } from "../../utils/moneyConfirm";
import { askReason } from "../../services/confirmService";
import { entityShortById } from "../../utils/entityLabel";
import { can } from "../../config/roles";
import BuktiKasModal from "../finance/buktikas/BuktiKasModal";   // G5-C (BK-1) — bukti kas kas yang terbit
import { DokumenStatus, KasTerbit, LampiranBagian, Meta, PE_STATUS, butuhOrangKedua, opsiKategori, useKategori } from "./kasKecilDokumenParts";

export const PE_PAGE_SIZE = 25;
const URUT_STATUS = ["draf", "menunggu_persetujuan", "dicatat", "ditolak", "dibatalkan", "dianulir"];
const DASAR = `${API}/kas-kecil/pengeluaran`;
export const TEKS_KOSONG_PE = "Belum ada pengeluaran kas kecil.";

/** Kalimat catatan form/rincian tentang orang kedua (sebelum dikirim; server yang memutuskan). */
export function catatanOrangKedua(aturan, nominal) {
  if (!aturan) return "";
  if (String(aturan.min_orang || "").trim() === "2") {
    return "Semua pengeluaran kas kecil PT ini menunggu persetujuan orang kedua sebelum kas keluar dari buku.";
  }
  const batas = Number(aturan.batas_orang_kedua) || 0;
  if (batas <= 0) return "";
  return butuhOrangKedua(aturan, nominal)
    ? `Di atas ${rupiahText(batas)} untuk lokasi rekening ini — pengeluaran menunggu persetujuan orang kedua.`
    : `Sampai ${rupiahText(batas)} langsung dicatat; di atasnya menunggu persetujuan orang kedua.`;
}

const sama = (doc, user) => !!doc?.pengaju?.id && doc.pengaju.id === user?.id;

export default function PengeluaranKasKecilView({ currentUser, selectedEntity = "all", entities = [], statusAwal = "" }) {
  const perms = currentUser?.permissions || {};
  const canCreate = can(perms, "petty_expense", "create");
  const [status, setStatus] = useState(statusAwal || "");
  const [q, setQ] = useState("");
  const [qDebounced, setQDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [rincian, setRincian] = useState(null);
  const [form, setForm] = useState(null);   // { record? }

  useEffect(() => { setStatus(statusAwal || ""); setPage(1); }, [statusAwal]);
  useEffect(() => { const t = setTimeout(() => setQDebounced(q.trim()), 300); return () => clearTimeout(t); }, [q]);

  const load = useCallback(async () => {
    setState("loading");
    try {
      const params = { page, page_size: PE_PAGE_SIZE };
      if (status) params.status = status;
      if (qDebounced) params.q = qDebounced;
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const r = await axios.get(DASAR, { params });
      setData(r.data || null); setError(""); setState("ready");
    } catch (e) {
      setError(apiErrorText(e, "Daftar pengeluaran kas kecil tidak bisa dimuat.")); setState("error");
    }
  }, [page, status, qDebounced, selectedEntity]);
  useEffect(() => { load(); }, [load]);

  function flash(msg) { setToast(msg); setTimeout(() => setToast(""), 4000); }
  const buka = useCallback(async (id) => {
    try { setRincian((await axios.get(`${DASAR}/${id}`)).data); }
    catch (e) { flash(apiErrorText(e, "Rincian pengeluaran tidak bisa dimuat.")); }
  }, []);

  const counts = data?.status_counts || {};
  const semua = URUT_STATUS.reduce((s, k) => s + (Number(counts[k]) || 0), 0);
  const rows = data?.items || [];
  const showEntity = selectedEntity === "all";
  const kosong = qDebounced ? `Tidak ada pengeluaran yang cocok dengan “${qDebounced}”.`
    : status ? `Tidak ada pengeluaran berstatus ${PE_STATUS[status]?.label || status}.` : TEKS_KOSONG_PE;

  return (
    <div className="grid gap-3" data-testid="pe-view">
      {toast && <div className="notice-bar success" data-testid="pe-toast"><span>{toast}</span><button type="button" onClick={() => setToast("")} aria-label="Tutup">×</button></div>}
      <section className="section-card">
        <div className="section-head">
          <div className="flex min-w-0 items-center gap-2">
            <ReceiptText size={15} aria-hidden="true" className="text-kn-action" />
            <h2 data-testid="pe-title">Pengeluaran kas kecil</h2>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" data-testid="pe-refresh" className="icon-button" onClick={load} aria-label="Muat ulang">
              <RefreshCw size={14} className={state === "loading" ? "animate-spin" : ""} /></button>
            {canCreate && (
              <EntityGatedButton selectedEntity={selectedEntity} what="mencatat pengeluaran" hint={false}
                aria-describedby="pe-create-scope-note" data-testid="pe-create-btn"
                className="primary-button btn-sm whitespace-nowrap" onClick={() => setForm({})}>
                <Plus size={14} aria-hidden="true" /> Catat pengeluaran</EntityGatedButton>
            )}
          </div>
        </div>
        <div className="section-body grid gap-3">
          {canCreate && <EntityGateNote selectedEntity={selectedEntity} what="mencatat pengeluaran" testId="pe-create-scope-note" />}
          <SearchBox value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder="Cari nomor, uraian, kategori, pengaju…"
            testId="pe-search" />
          <FilterSelect testId="pe-status" ariaLabel="Status pengeluaran" value={status || "all"}
            onChange={(k) => { setStatus(k === "all" ? "" : k); setPage(1); }}
            options={[{ key: "all", label: "Semua", count: data ? semua : undefined },
              ...URUT_STATUS.map((k) => ({ key: k, label: PE_STATUS[k].label, count: data ? Number(counts[k]) || 0 : undefined }))]} />
        </div>
      </section>

      {state === "error" && <ErrorNotice testId="pe-error" message={error} onRetry={load} />}
      {state !== "error" && (
        <section className="section-card" data-testid="pe-list">
          <ResponsiveTable testId="pe-table" rows={rows} rowKey="id" rowTestId={(r) => `pe-row-${r.id}`}
            loading={state === "loading" && !data} empty={<span data-testid="pe-empty">{kosong}</span>}
            onRowClick={(r) => buka(r.id)} stickyActions
            columns={[
              { key: "number", header: "Nomor", mobile: "title", render: (r) => (
                <span className="block min-w-0">
                  <span className="block whitespace-nowrap font-bold text-kn-action">{r.number}</span>
                  <span className="block whitespace-nowrap text-fs-12 text-kn-text-2">{formatDate(r.tanggal) || "—"}</span>
                  {showEntity && r.entity_id && <span className="mt-0.5 block"><EntityBadge entityId={r.entity_id} /></span>}
                </span>) },
              { key: "uraian", header: "Uraian · Kategori", mobile: "field", render: (r) => (
                <span className="block min-w-0">
                  <span className="block max-w-[220px] truncate font-semibold text-kn-text" title={r.uraian}>{r.uraian || "—"}</span>
                  <span className="block max-w-[220px] truncate text-fs-12 text-kn-text-2">
                    {r.category_label || r.category || "—"}{r.pengaju?.name ? ` · ${r.pengaju.name}` : ""}</span>
                </span>) },
              { key: "amount", header: "Jumlah", align: "right", mobile: "field", priority: 1,
                render: (r) => <span className="tabular-nums font-semibold whitespace-nowrap">{formatCurrency(r.amount)}</span> },
              { key: "status", header: "Status", mobile: "badge", render: (r) => (
                <span className="block">
                  <DokumenStatus status={r.status} map={PE_STATUS} testId={`pe-row-status-${r.id}`} />
                  {r.cash_number && <span className="mt-0.5 block whitespace-nowrap text-fs-12 text-kn-text-2">{r.cash_number}</span>}
                </span>) },
            ]}
            actions={(r) => (
              <button type="button" data-testid={`pe-open-${r.id}`} className="secondary-button btn-sm whitespace-nowrap"
                onClick={() => buka(r.id)}><FolderOpen size={13} aria-hidden="true" /> Buka</button>
            )}
            footer={data && data.total > 0 ? (
              <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-fs-12 text-kn-text-2">
                <span data-testid="pe-total">{data.total} pengeluaran</span>
                <KNPager page={page} pageSize={PE_PAGE_SIZE} total={data.total} onChange={setPage} testId="pe-pager" />
              </div>
            ) : null}
          />
        </section>
      )}

      {rincian && (
        <DetailModal framed size="lg" label={`Rincian ${rincian.number || "pengeluaran"}`} testId="pe-detail-modal"
          onClose={() => { setRincian(null); load(); }}>
          <PengeluaranDetail doc={rincian} currentUser={currentUser} entities={entities} flash={flash}
            onReload={() => buka(rincian.id)} onEdit={(rec) => setForm({ record: rec })} />
        </DetailModal>
      )}
      {form && (
        <PengeluaranForm record={form.record || null} selectedEntity={selectedEntity} onCancel={() => setForm(null)}
          onSaved={(rec, isEdit) => {
            setForm(null);
            flash(isEdit ? `${rec.number} diperbarui.` : `${rec.number} disimpan sebagai draf — lampirkan bukti lalu Catat.`);
            buka(rec.id); load();
          }} />
      )}
    </div>
  );
}

/** Pop-up baku isian draf pengeluaran (buat / ubah draf). */
export function PengeluaranForm({ record = null, selectedEntity, onCancel, onSaved }) {
  const isEdit = !!record;
  const entityId = isEdit ? record.entity_id : selectedEntity;
  const kat = useKategori(true, entityId);
  const [tanggal, setTanggal] = useState(record?.tanggal || todayWib());
  const [accountId, setAccountId] = useState(record?.account_id || "");
  const [accState, setAccState] = useState("memuat");
  const [category, setCategory] = useState(record?.category || "");
  const [uraian, setUraian] = useState(record?.uraian || "");
  const [amount, setAmount] = useState(record?.amount ?? "");
  const [pihak, setPihak] = useState(record?.pihak || "");
  const [ppn, setPpn] = useState(record?.ppn_termasuk || "");
  const [aturan, setAturan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey(isEdit ? "pee" : "pe");

  useEffect(() => {
    if (!entityId || entityId === "all") return undefined;
    let hidup = true;
    axios.get(`${DASAR}/aturan`, { params: { entity_id: entityId, ...(accountId ? { account_id: accountId } : {}) } })
      .then((r) => { if (hidup) setAturan(r.data || null); })
      .catch(() => { if (hidup) setAturan(null); });   // catatan form saja; keputusan tetap di server
    return () => { hidup = false; };
  }, [entityId, accountId]);

  const opsi = opsiKategori(kat.items);
  const catatan = catatanOrangKedua(aturan, amount);
  async function submit() {
    setErr("");
    if (!category) { setErr("Pilih kategori pengeluaran."); return; }
    if (!uraian.trim()) { setErr("Tulis uraian pengeluaran."); return; }
    if (!(Number(amount) > 0)) { setErr("Nominal pengeluaran harus lebih dari nol."); return; }
    const body = { tanggal, account_id: accountId, category, uraian: uraian.trim(), amount: Number(amount),
      pihak: pihak.trim(), ppn_termasuk: Number(ppn) || 0 };
    setBusy(true);
    try {
      const res = await intent.send({ id: record?.id || "", ...body }, (k) => (isEdit
        ? moneyPatch(`${DASAR}/${record.id}`, body, k) : moneyPost(DASAR, body, k)));
      onSaved(res.data, isEdit);
    } catch (e) { setErr(apiErrorText(e, "Pengeluaran gagal disimpan.")); } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onCancel} size="md" icon={ReceiptText} testId="pe-form"
      title={isEdit ? `Ubah ${record.number}` : "Catat pengeluaran kas kecil"}
      subtitle="Belanja kecil langsung dari rekening Kas Kecil. Disimpan sebagai draf dulu; kas keluar saat dicatat."
      busy={busy} error={err} submitLabel={isEdit ? "Simpan perubahan" : "Simpan draf"} submitTestId="pe-form-submit"
      submitDisabled={cashAccountBlocked(accState, accountId) || kat.state === "galat"} onSubmit={submit}>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Tanggal</label>
          <KNDatePicker data-testid="pe-form-date" value={tanggal} onChange={setTanggal} clearable={false} />
        </div>
        <CashAccountField entityId={entityId} cashType="kas_kecil" value={accountId} onChange={setAccountId}
          onState={setAccState} label="Rekening kas kecil" testId="pe-form-account" />
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Kategori</label>
          <KNSelect data-testid="pe-form-category" className="field" value={category} onValueChange={setCategory}
            options={opsi} placeholder={kat.state === "memuat" ? "Memuat kategori…" : "Pilih kategori"} />
          {kat.state === "galat" && <p className="text-fs-12 text-kn-danger-text" data-testid="pe-form-category-error">{kat.error}</p>}
        </div>
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Nominal</label>
          <MoneyInput value={amount} onChange={setAmount} testId="pe-form-amount" />
        </div>
        <div className="grid gap-1.5 sm:col-span-2">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Uraian</label>
          <input className="field" data-testid="pe-form-uraian" value={uraian} maxLength={300}
            onChange={(e) => setUraian(e.target.value)} placeholder="mis. Bensin antar sample ke pelanggan" />
        </div>
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Dibayar ke (opsional)</label>
          <input className="field" data-testid="pe-form-pihak" value={pihak} maxLength={120}
            onChange={(e) => setPihak(e.target.value)} placeholder="mis. SPBU Jl. Sudirman" />
        </div>
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">PPN di nota (opsional)</label>
          <MoneyInput value={ppn} onChange={setPpn} testId="pe-form-ppn" />
          <p className="text-fs-12 text-kn-text-2">Ditandai saja; nominal penuh tetap dicatat sebagai beban.</p>
        </div>
      </div>
      {catatan && <p className="mt-3 text-fs-12 text-kn-text-2" data-testid="pe-form-note">{catatan}</p>}
      {aturan?.lampiran === "selalu" && (
        <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="pe-form-lampiran-note">Bukti wajib dilampirkan sebelum dicatat.</p>)}
    </FormModal>
  );
}

/** Rincian satu pengeluaran + aksi menurut status & izin. */
export function PengeluaranDetail({ doc, currentUser, entities = [], flash, onReload, onEdit }) {
  const perms = currentUser?.permissions || {};
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [aturan, setAturan] = useState(null);
  const [bukti, setBukti] = useState(false);
  const intents = { catat: useIntentKey("pec"), approve: useIntentKey("pea"), reject: useIntentKey("per"),
    batal: useIntentKey("peb"), anulir: useIntentKey("pev") };
  const pengaju = sama(doc, currentUser);
  const isDraf = doc.status === "draf";
  const menunggu = doc.status === "menunggu_persetujuan";
  const canCreate = can(perms, "petty_expense", "create");
  const canApprove = can(perms, "petty_expense", "approve");
  const canVoid = can(perms, "petty_expense", "void");
  const dasar = `${DASAR}/${doc.id}`;

  useEffect(() => {
    if (!isDraf) return undefined;
    let hidup = true;
    axios.get(`${DASAR}/aturan`, { params: { entity_id: doc.entity_id, account_id: doc.account_id } })
      .then((r) => { if (hidup) setAturan(r.data || null); })
      .catch(() => { if (hidup) setAturan(null); });   // label tombol saja; keputusan tetap di server
    return () => { hidup = false; };
  }, [isDraf, doc.entity_id, doc.account_id]);
  const dua = butuhOrangKedua(aturan, doc.amount);
  const wajibBukti = aturan?.lampiran === "selalu" || (aturan?.lampiran === "di_atas_batas" && dua);
  const rekening = doc.account_name || "rekening kas kecil";

  async function act(aksi, body, pesan) {
    setBusy(true); setErr("");
    try {
      const res = await intents[aksi].send({ id: doc.id, aksi, ...(body || {}) },
        (k) => moneyPost(`${dasar}/${aksi}`, body || {}, k));
      flash?.(typeof pesan === "function" ? pesan(res.data) : pesan);
      await onReload?.();
    } catch (e) { setErr(apiErrorText(e, "Aksi gagal.")); } finally { setBusy(false); }
  }

  async function catat() {
    const ok = await confirmMoney({
      title: dua ? `Ajukan ${doc.number} ke orang kedua?` : `Catat ${doc.number}?`,
      effect: dua ? "Nominal di atas batas lokasi rekening ini — pengeluaran menunggu persetujuan orang kedua; kas belum keluar."
        : `Kas keluar dari ${rekening} dan beban ${doc.category_label || doc.category} dijurnal.`,
      amount: doc.amount, entityId: doc.entity_id, entities, confirmLabel: dua ? "Ajukan" : "Catat", testId: "pe-catat-confirm",
    });
    if (!ok) return;
    await act("catat", {}, (d) => (d?.status === "menunggu_persetujuan"
      ? `${doc.number} diajukan — menunggu persetujuan orang kedua.` : `${doc.number} dicatat: kas keluar ${rupiahText(doc.amount)}.`));
  }
  async function setujui() {
    const ok = await confirmMoney({ title: `Setujui ${doc.number}?`,
      effect: `Kas keluar dari ${rekening} atas nama ${doc.pengaju?.name || "pengaju"} dan beban dijurnal.`,
      amount: doc.amount, entityId: doc.entity_id, entities, confirmLabel: "Setujui", testId: "pe-approve-confirm" });
    if (ok) await act("approve", {}, `${doc.number} disetujui dan dicatat.`);
  }
  async function tolak() {
    const alasan = await askReason({ title: `Tolak ${doc.number}?`, danger: true, reasonLabel: "Alasan penolakan",
      confirmLabel: "Tolak", testId: "pe-reject-reason" });
    if (alasan !== null) await act("reject", { alasan }, `${doc.number} ditolak.`);
  }
  async function batal() {
    const alasan = await askReason({ title: `Batalkan ${doc.number}?`, danger: true, reasonRequired: false,
      reasonLabel: "Alasan (opsional)", confirmLabel: "Batalkan", testId: "pe-batal-reason",
      message: "Draf atau pengajuan ini tidak diteruskan; tidak ada kas yang keluar." });
    if (alasan !== null) await act("batal", { alasan }, `${doc.number} dibatalkan.`);
  }
  async function anulir() {
    const alasan = await reasonMoney({ title: `Anulir ${doc.number}?`, danger: true, confirmLabel: "Anulir",
      effect: "Jurnal pengeluaran dibalik dan kasnya dibatalkan (saldo kas kecil kembali).",
      amount: doc.amount, entityId: doc.entity_id, entities, testId: "pe-anulir-reason", reasonLabel: "Alasan anulir" });
    if (alasan !== null) await act("anulir", { alasan }, `${doc.number} dianulir.`);
  }

  const bolehBatal = (isDraf || menunggu) && (pengaju ? canCreate : canVoid);
  const alasanTampil = doc.status === "ditolak" ? doc.alasan_tolak : doc.status === "dibatalkan" ? doc.alasan_batal
    : doc.status === "dianulir" ? doc.alasan_anulir : "";
  return (
    <div className="grid gap-4" data-testid="pe-detail">
      <section className="section-card">
        <div className="section-head">
          <div className="flex min-w-0 items-center gap-2">
            <ReceiptText size={15} aria-hidden="true" className="text-kn-action" />
            <h2 data-testid="pe-detail-number">{doc.number}</h2>
            <DokumenStatus status={doc.status} map={PE_STATUS} testId="pe-detail-status" />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {isDraf && pengaju && canCreate && onEdit && (
              <button type="button" data-testid="pe-edit-btn" className="secondary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={() => onEdit(doc)}><Pencil size={13} aria-hidden="true" /> Ubah</button>)}
            {isDraf && pengaju && canCreate && (
              <button type="button" data-testid="pe-catat-btn" className="primary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={catat}>{dua ? <Send size={13} aria-hidden="true" /> : <CheckCircle2 size={13} aria-hidden="true" />}
                {dua ? " Ajukan" : " Catat"}</button>)}
            {menunggu && canApprove && !pengaju && (
              <button type="button" data-testid="pe-approve-btn" className="primary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={setujui}><CheckCircle2 size={13} aria-hidden="true" /> Setujui</button>)}
            {menunggu && canApprove && !pengaju && (
              <button type="button" data-testid="pe-reject-btn" className="danger-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={tolak}><XCircle size={13} aria-hidden="true" /> Tolak</button>)}
            {bolehBatal && (
              <button type="button" data-testid="pe-batal-btn" className="secondary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={batal}><Ban size={13} aria-hidden="true" /> Batalkan</button>)}
            {doc.status === "dicatat" && canVoid && (
              <button type="button" data-testid="pe-anulir-btn" className="danger-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={anulir}><RotateCcw size={13} aria-hidden="true" /> Anulir</button>)}
          </div>
        </div>
        {err && <div className="notice-bar danger mx-3 mb-3" data-testid="pe-detail-error"><span>{err}</span><button type="button" onClick={() => setErr("")} aria-label="Tutup">×</button></div>}
        <div className="section-body grid gap-4">
          {isDraf && !pengaju && (
            <p className="text-fs-12 text-kn-text-2" data-testid="pe-draf-bukan-pengaju">
              Draf ini dicatat oleh pembuatnya ({doc.pengaju?.name || "pembuatnya"}).</p>)}
          {menunggu && canApprove && pengaju && (
            <p className="text-fs-12 text-kn-text-2" data-testid="pe-tunggu-orang-lain">
              Pengajuan Anda sendiri — disetujui atau ditolak oleh orang lain.</p>)}
          {menunggu && doc.terbit_error && (
            <p className="text-fs-12 text-kn-danger-text" data-testid="pe-terbit-error">Kas belum terbit: {doc.terbit_error}</p>)}
          {/* G5-C R2 (N5) — pengaturan "Pengeluaran melebihi saldo kas kecil" = Boleh, dengan peringatan */}
          {doc.saldo_peringatan && (
            <p className="text-fs-12 text-kn-warning-text" data-testid="pe-saldo-peringatan">{doc.saldo_peringatan}</p>)}
          {alasanTampil && <p className="text-fs-12 text-kn-text" data-testid="pe-alasan"><b>Alasan:</b> {alasanTampil}</p>}
          <BudgetCheckNotice check={doc.budget_check} testId="pe-budget-check" />
          <div className="grid gap-2 sm:grid-cols-2">
            <Meta k="Tanggal" v={formatDate(doc.tanggal) || "—"} />
            <Meta k="PT" v={entityShortById(entities, doc.entity_id)} />
            <Meta k="Rekening" v={rekening} testId="pe-detail-account" />
            <Meta k="Kategori" v={`${doc.category_label || doc.category || "—"}${doc.account_code ? ` · akun ${doc.account_code}` : ""}`}
              testId="pe-detail-category" />
            <Meta k="Uraian" v={doc.uraian || "—"} />
            <Meta k="Dibayar ke" v={doc.pihak || "—"} />
            <Meta k="Nominal" v={formatCurrency(doc.amount)} testId="pe-detail-amount" />
            {Number(doc.ppn_termasuk) > 0 && <Meta k="PPN di nota" v={`${formatCurrency(doc.ppn_termasuk)} (ditandai, ikut beban)`} testId="pe-detail-ppn" />}
            <Meta k="Pengaju" v={doc.pengaju?.name || "—"} />
            {doc.disetujui_oleh && <Meta k="Disetujui" v={doc.disetujui_oleh} />}
          </div>
          {isDraf && catatanOrangKedua(aturan, doc.amount) && (
            <p className="text-fs-12 text-kn-text-2" data-testid="pe-detail-note">{catatanOrangKedua(aturan, doc.amount)}</p>)}
          <KasTerbit kas={doc.kas} testId="pe-kas">
            {can(perms, "cash_voucher", "view") && (
              <button type="button" data-testid="pe-kas-bukti-btn" className="secondary-button btn-sm whitespace-nowrap"
                onClick={() => setBukti(true)}>Bukti kas</button>)}
          </KasTerbit>
          {bukti && doc.kas?.id && (
            <BuktiKasModal cashId={doc.kas.id} currentUser={currentUser} entities={entities}
              onClose={() => { setBukti(false); onReload?.(); }} />)}
          <LampiranBagian dasar={dasar} lampiran={doc.lampiran || []} bolehUbah={isDraf && pengaju && canCreate}
            wajib={wajibBukti} onChanged={onReload} flash={flash} testId="pe-lampiran" />
        </div>
      </section>
    </div>
  );
}

