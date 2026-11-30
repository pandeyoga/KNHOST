/**
 * ReimbursementView (G5-C KK-1, O7-5) — Keuangan › Kas & Bank › Kas Kecil › chip **Reimbursement**: klaim karyawan yang
 * memakai uang sendiri TANPA uang muka (PD). Kategori = master yang sama dengan LPJ (O7-1).
 *
 * Alur: **Buat klaim** (pop-up baku: uang dikeluarkan oleh · baris tanggal/kategori/uraian/nominal · cara bayar · periode
 * slip gaji · catatan) → draf (`POST /api/kas-kecil/reimbursement`, ber-Idempotency-Key) → rincian: bukti → **Ajukan** →
 * **Setujui** (jurnal Dr beban kategori / Cr Hutang Reimburse) / **Tolak** beralasan → dibayar:
 *  · cara **Dibayar Finance** — **Bayar** (`POST …/{id}/bayar` `{account_id, tanggal}`): kas keluar melunasi hutang;
 *  · cara **Lewat slip gaji** — sesudah disetujui otomatis menjadi masukan gaji periode pilihan (status di rincian).
 * Klaim disetujui yang belum dibayar / masukan gajinya belum terpakai bisa **Anulir** beralasan (jurnal balik).
 *
 * Izin (bukan nama peran): lihat `reimbursement.view` (tanpa izin memutus/bayar/anulir server hanya mengirim klaim sendiri) ·
 * buat/ubah/ajukan `create` (pembuatnya) · setujui/tolak `approve` (bukan pengaju) · bayar `pay` · batal klaim orang lain &
 * anulir `void`. Saringan "Belum dibayar" = disetujui jalur Finance yang hutangnya terbuka. `statusAwal` = preset navigasi
 * (Pusat Persetujuan → "Diajukan").
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Ban, CheckCircle2, FolderOpen, HandCoins, HandHelping, Pencil, Plus, RefreshCw, RotateCcw, Send, Trash2, XCircle } from "lucide-react";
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
import KNMonthPicker, { formatPeriodId } from "@/components/KNMonthPicker";
import MoneyInput from "../../components/MoneyInput";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason, cashAccountLabel } from "../../components/CashAccountField";
import EntityBadge from "../../components/EntityBadge";
import EntityGatedButton, { EntityGateNote } from "../../components/EntityGatedButton";
import { BudgetCheckNotice } from "../../components/BudgetCheckNotice";
import { JournalStatusBar } from "../../components/JournalStatusBadge";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPatch, moneyPost } from "../../utils/moneyRequest";
import { confirmMoney, reasonMoney, rupiahText } from "../../utils/moneyConfirm";
import { askReason } from "../../services/confirmService";
import { entityFullById, entityShortById } from "../../utils/entityLabel";
import { can } from "../../config/roles";
import BuktiKasModal from "../finance/buktikas/BuktiKasModal";   // G5-C (BK-1) — bukti kas kas yang terbit
import { DokumenStatus, KasTerbit, LampiranBagian, Meta, RMB_STATUS, opsiKategori, useKategori } from "./kasKecilDokumenParts";

export const RMB_PAGE_SIZE = 25;
const URUT_STATUS = ["draf", "diajukan", "disetujui", "ditolak", "dibatalkan", "dianulir"];
const DASAR = `${API}/kas-kecil/reimbursement`;
export const CARA_LABEL = { finance: "Dibayar Finance", slip_gaji: "Lewat slip gaji" };
export const TEKS_KOSONG_RMB = "Belum ada klaim reimbursement.";
/** Nilai pilihan "uang dikeluarkan oleh = saya" (bukan "" — KNSelect menyembunyikan opsi kosong selama terpilih). */
export const OLEH_SAYA = "__saya__";
const JENIS_KAS = [{ value: "kas_kecil", label: "Kas Kecil (tunai)" }, { value: "kas_besar", label: "Bank (transfer)" }];

const sama = (doc, user) => !!doc?.pengaju?.id && doc.pengaju.id === user?.id;
/** G5-C R1 (T4 M1) — klaim lewat slip gaji yang masukan gajinya dibatalkan HR (rincian `gaji.status`): bisa dikirim ulang ke
 *  slip gaji (Setujui lagi) atau dibayar Finance. */
export const gajiDibatalkan = (r) => r?.status === "disetujui" && r?.cara_bayar === "slip_gaji"
  && r?.hutang?.status === "lewat_gaji" && r?.gaji?.status === "cancelled";
/** G5-C R2 (N4) — klaim slip yang kirimannya ke slip gaji belum pernah berhasil (hutang terbuka tanpa masukan, galat
 *  kiriman tercatat): sama dengan server `_boleh_alih_finance`. */
export const gajiGagalDikirim = (r) => r?.status === "disetujui" && r?.cara_bayar === "slip_gaji"
  && r?.hutang?.status === "open" && !r?.hutang?.pay_input_id && !!r?.hutang?.gaji_error
  && !(r?.gaji && r.gaji.status !== "cancelled");
/** G5-C R3 (R2-B1) — kiriman ke slip gaji terhenti sesudah masukan gajinya terbit (rincian `gaji.tersambung=false`,
 *  masukan masih hidup): Bayar Finance ditolak server; Kirim ulang menyambungkan klaim ke masukan itu. */
/** G5-C R3 (R2-n1) — Anulir yang jurnal pembaliknya gagal, atau tertinggal `pending` tanpa klaim dokumen (prosesnya
 *  terhenti): sama dengan saringan Posting Gagal jenis `reimbursement_claim_anulir`. */
export const pembalikTertinggal = (r) => r?.status === "dianulir"
  && (r?.anulir_gl_status === "failed" || (r?.anulir_gl_status === "pending" && !r?.saga_lock));
export const gajiBelumTersambung = (r) => r?.status === "disetujui" && r?.cara_bayar === "slip_gaji"
  && r?.hutang?.status === "open" && r?.gaji?.tersambung === false && r?.gaji?.status !== "cancelled";
/** Tombol "Bayar": klaim disetujui jalur Finance yang hutangnya terbuka, atau klaim slip yang tidak akan dilunasi gaji. */
export const bolehBayarKlaim = (r) => (r?.status === "disetujui" && r?.cara_bayar === "finance" && r?.hutang?.status === "open")
  || gajiDibatalkan(r) || gajiGagalDikirim(r);

export default function ReimbursementView({ currentUser, selectedEntity = "all", entities = [], statusAwal = "" }) {
  const perms = currentUser?.permissions || {};
  const canCreate = can(perms, "reimbursement", "create");
  const canPay = can(perms, "reimbursement", "pay");
  const [status, setStatus] = useState(statusAwal || "");
  const [q, setQ] = useState("");
  const [qDebounced, setQDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [rincian, setRincian] = useState(null);
  const [form, setForm] = useState(null);
  const [bayar, setBayar] = useState(null);

  useEffect(() => { setStatus(statusAwal || ""); setPage(1); }, [statusAwal]);
  useEffect(() => { const t = setTimeout(() => setQDebounced(q.trim()), 300); return () => clearTimeout(t); }, [q]);

  const load = useCallback(async () => {
    setState("loading");
    try {
      const params = { page, page_size: RMB_PAGE_SIZE };
      if (status) params.status = status;
      if (qDebounced) params.q = qDebounced;
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const r = await axios.get(DASAR, { params });
      setData(r.data || null); setError(""); setState("ready");
    } catch (e) {
      setError(apiErrorText(e, "Daftar klaim reimbursement tidak bisa dimuat.")); setState("error");
    }
  }, [page, status, qDebounced, selectedEntity]);
  useEffect(() => { load(); }, [load]);

  function flash(msg) { setToast(msg); setTimeout(() => setToast(""), 4000); }
  const buka = useCallback(async (id) => {
    try { setRincian((await axios.get(`${DASAR}/${id}`)).data); }
    catch (e) { flash(apiErrorText(e, "Rincian klaim tidak bisa dimuat.")); }
  }, []);

  const counts = data?.status_counts || {};
  const semua = URUT_STATUS.reduce((s, k) => s + (Number(counts[k]) || 0), 0);
  const rows = data?.items || [];
  const showEntity = selectedEntity === "all";
  const labelStatus = (k) => (k === "belum_dibayar" ? "Belum dibayar" : RMB_STATUS[k]?.label || k);
  const kosong = qDebounced ? `Tidak ada klaim yang cocok dengan “${qDebounced}”.`
    : status ? `Tidak ada klaim berstatus ${labelStatus(status)}.` : TEKS_KOSONG_RMB;

  return (
    <div className="grid gap-3" data-testid="rmb-view">
      {toast && <div className="notice-bar success" data-testid="rmb-toast"><span>{toast}</span><button type="button" onClick={() => setToast("")} aria-label="Tutup">×</button></div>}
      <section className="section-card">
        <div className="section-head">
          <div className="flex min-w-0 items-center gap-2">
            <HandHelping size={15} aria-hidden="true" className="text-kn-action" />
            <h2 data-testid="rmb-title">Klaim reimbursement</h2>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" data-testid="rmb-refresh" className="icon-button" onClick={load} aria-label="Muat ulang">
              <RefreshCw size={14} className={state === "loading" ? "animate-spin" : ""} /></button>
            {canCreate && (
              <EntityGatedButton selectedEntity={selectedEntity} what="membuat klaim" hint={false}
                aria-describedby="rmb-create-scope-note" data-testid="rmb-create-btn"
                className="primary-button btn-sm whitespace-nowrap" onClick={() => setForm({})}>
                <Plus size={14} aria-hidden="true" /> Buat klaim</EntityGatedButton>
            )}
          </div>
        </div>
        <div className="section-body grid gap-3">
          {canCreate && <EntityGateNote selectedEntity={selectedEntity} what="membuat klaim" testId="rmb-create-scope-note" />}
          <SearchBox value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder="Cari nomor, karyawan, uraian…"
            testId="rmb-search" />
          <FilterSelect testId="rmb-status" ariaLabel="Status klaim" value={status || "all"}
            onChange={(k) => { setStatus(k === "all" ? "" : k); setPage(1); }}
            options={[{ key: "all", label: "Semua", count: data ? semua : undefined },
              ...URUT_STATUS.map((k) => ({ key: k, label: RMB_STATUS[k].label, count: data ? Number(counts[k]) || 0 : undefined })),
              { key: "belum_dibayar", label: "Belum dibayar", count: data ? Number(counts.belum_dibayar) || 0 : undefined }]} />
        </div>
      </section>

      {state === "error" && <ErrorNotice testId="rmb-error" message={error} onRetry={load} />}
      {state !== "error" && (
        <section className="section-card" data-testid="rmb-list">
          <ResponsiveTable testId="rmb-table" rows={rows} rowKey="id" rowTestId={(r) => `rmb-row-${r.id}`}
            loading={state === "loading" && !data} empty={<span data-testid="rmb-empty">{kosong}</span>}
            onRowClick={(r) => buka(r.id)} stickyActions
            columns={[
              { key: "number", header: "Nomor", mobile: "title", render: (r) => (
                <span className="block min-w-0">
                  <span className="block whitespace-nowrap font-bold text-kn-action">{r.number}</span>
                  <span className="block whitespace-nowrap text-fs-12 text-kn-text-2">{formatDate(r.created_at) || "—"}</span>
                  {showEntity && r.entity_id && <span className="mt-0.5 block"><EntityBadge entityId={r.entity_id} /></span>}
                </span>) },
              { key: "karyawan", header: "Karyawan", mobile: "field", render: (r) => (
                <span className="block min-w-0">
                  <span className="block max-w-[200px] truncate font-semibold text-kn-text">{r.karyawan?.nama || "—"}</span>
                  <span className="block max-w-[200px] truncate text-fs-12 text-kn-text-2">{r.cara_bayar_label || CARA_LABEL[r.cara_bayar] || "—"}</span>
                </span>) },
              { key: "total", header: "Jumlah", align: "right", mobile: "field", priority: 1,
                render: (r) => <span className="tabular-nums font-semibold whitespace-nowrap">{formatCurrency(r.total)}</span> },
              { key: "status", header: "Status", mobile: "badge", render: (r) => (
                <span className="block">
                  <DokumenStatus status={r.status} map={RMB_STATUS} testId={`rmb-row-status-${r.id}`} />
                  {r.status === "disetujui" && r.hutang_label && (
                    <span className="mt-0.5 block whitespace-nowrap text-fs-12 text-kn-text-2" data-testid={`rmb-row-hutang-${r.id}`}>{r.hutang_label}</span>)}
                </span>) },
            ]}
            actions={(r) => (canPay && bolehBayarKlaim(r) ? (
              <button type="button" data-testid={`rmb-pay-${r.id}`} className="primary-button btn-sm whitespace-nowrap"
                onClick={() => setBayar(r)}><HandCoins size={13} aria-hidden="true" /> Bayar</button>
            ) : (
              <button type="button" data-testid={`rmb-open-${r.id}`} className="secondary-button btn-sm whitespace-nowrap"
                onClick={() => buka(r.id)}><FolderOpen size={13} aria-hidden="true" /> Buka</button>
            ))}
            footer={data && data.total > 0 ? (
              <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-fs-12 text-kn-text-2">
                <span data-testid="rmb-total">{data.total} klaim</span>
                <KNPager page={page} pageSize={RMB_PAGE_SIZE} total={data.total} onChange={setPage} testId="rmb-pager" />
              </div>
            ) : null}
          />
        </section>
      )}

      {rincian && (
        <DetailModal framed size="lg" label={`Rincian ${rincian.number || "klaim"}`} testId="rmb-detail-modal"
          onClose={() => { setRincian(null); load(); }}>
          <ReimbursementDetail doc={rincian} currentUser={currentUser} entities={entities} flash={flash}
            onReload={() => buka(rincian.id)} onEdit={(rec) => setForm({ record: rec })} onPay={(rec) => setBayar(rec)} />
        </DetailModal>
      )}
      {form && (
        <ReimbursementForm record={form.record || null} selectedEntity={selectedEntity} currentUser={currentUser}
          onCancel={() => setForm(null)}
          onSaved={(rec, isEdit) => {
            setForm(null);
            flash(isEdit ? `${rec.number} diperbarui.` : `${rec.number} disimpan sebagai draf — lampirkan bukti lalu Ajukan.`);
            buka(rec.id); load();
          }} />
      )}
      {bayar && (
        <BayarKlaimModal klaim={bayar} entities={entities} onClose={() => setBayar(null)}
          onDone={(hasil) => {
            // G5-fix I-2 — dibayar dari kas kecil melebihi saldo (pengaturan "Boleh, dengan peringatan"): kalimatnya ikut.
            const ingat = hasil?.hutang?.saldo_peringatan;
            flash(`Klaim ${bayar.number} dibayar ke ${bayar.karyawan?.nama || "karyawan"}.${ingat ? ` ${ingat}` : ""}`);
            const id = bayar.id;
            setBayar(null); load();
            if (rincian?.id === id) buka(id);
          }} />
      )}
    </div>
  );
}

const barisKosong = (kategori = "") => ({ tanggal: todayWib(), category: kategori, uraian: "", amount: "" });

/** Pop-up baku isian draf klaim (buat / ubah draf). */
export function ReimbursementForm({ record = null, selectedEntity, currentUser, onCancel, onSaved }) {
  const isEdit = !!record;
  const entityId = isEdit ? record.entity_id : selectedEntity;
  const kat = useKategori(true, entityId);
  const opsiKat = opsiKategori(kat.items);
  const tersimpan = record?.karyawan?.jenis === "karyawan" && record.karyawan.id ? record.karyawan : null;
  const [oleh, setOleh] = useState(tersimpan ? tersimpan.id : OLEH_SAYA);
  const [karyawan, setKaryawan] = useState(null);
  const [karyawanErr, setKaryawanErr] = useState("");
  const [lines, setLines] = useState(isEdit && (record.lines || []).length
    ? record.lines.map((l) => ({ tanggal: l.tanggal || todayWib(), category: l.category || "", uraian: l.uraian || "",
      amount: l.amount ?? "" }))
    : [barisKosong()]);
  const [cara, setCara] = useState(record?.cara_bayar || "finance");
  const [periode, setPeriode] = useState(record?.periode_gaji || todayWib().slice(0, 7));
  const [catatan, setCatatan] = useState(record?.catatan || "");
  const [aturan, setAturan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey(isEdit ? "rmbe" : "rmb");

  useEffect(() => {
    if (!entityId || entityId === "all") return undefined;
    let hidup = true;
    axios.get(`${DASAR}/aturan`, { params: { entity_id: entityId } })
      .then((r) => { if (hidup) setAturan(r.data || null); })
      .catch(() => { if (hidup) setAturan(null); });   // pilihan cara bayar tetap diperiksa server
    axios.get(`${DASAR}/karyawan`, { params: { entity_id: entityId } })
      .then((r) => { if (hidup) { setKaryawan(Array.isArray(r.data) ? r.data : []); setKaryawanErr(""); } })
      .catch((e) => { if (hidup) setKaryawanErr(`Daftar karyawan belum bisa dimuat: ${apiErrorText(e, "coba buka ulang form ini.")}`); });
    return () => { hidup = false; };
  }, [entityId]);
  // Kategori bawaan baris pertama = kategori aktif pertama PT (sekali, sesudah kategori dimuat).
  useEffect(() => {
    if (isEdit || !opsiKat.length) return;
    setLines((ls) => ls.map((l) => (l.category ? l : { ...l, category: opsiKat[0].value })));
  }, [isEdit, opsiKat.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const opsiOleh = useMemo(() => {
    const opsi = [{ value: OLEH_SAYA, label: `Saya sendiri (${currentUser?.name || "pembuat klaim"})` }];
    for (const k of karyawan || []) opsi.push({ value: k.id, label: k.code ? `${k.name} · ${k.code}` : k.name });
    if (tersimpan && !opsi.some((o) => o.value === tersimpan.id)) opsi.push({ value: tersimpan.id, label: tersimpan.nama || "Karyawan tersimpan" });
    return opsi;
  }, [karyawan, currentUser?.name, tersimpan]);
  const caraBoleh = aturan?.cara_bayar || ["finance", "slip_gaji"];
  const opsiCara = caraBoleh.map((c) => ({ value: c, label: CARA_LABEL[c] || c }));
  const total = lines.reduce((s, l) => s + (Number(l.amount) || 0), 0);

  const ubahBaris = (i, k, v) => setLines(lines.map((l, idx) => (idx === i ? { ...l, [k]: v } : l)));
  async function submit() {
    setErr("");
    const isi = lines.filter((l) => l.uraian.trim() || Number(l.amount) > 0);
    if (!isi.length) { setErr("Isi minimal satu baris pengeluaran."); return; }
    if (isi.some((l) => !l.category)) { setErr("Pilih kategori setiap baris pengeluaran."); return; }
    if (isi.some((l) => !(Number(l.amount) > 0))) { setErr("Nominal setiap baris pengeluaran harus lebih dari nol."); return; }
    if (isi.some((l) => !l.uraian.trim())) { setErr("Tulis uraian setiap baris pengeluaran."); return; }
    if (!caraBoleh.includes(cara)) { setErr("Cara bayar ini tidak dibuka untuk PT ini. Pilih cara bayar lain."); return; }
    const body = {
      karyawan: oleh === OLEH_SAYA ? { jenis: "pengguna" } : { jenis: "karyawan", id: oleh },
      lines: isi.map((l) => ({ tanggal: l.tanggal, category: l.category, uraian: l.uraian.trim(), amount: Number(l.amount) })),
      cara_bayar: cara, periode_gaji: cara === "slip_gaji" ? periode : "", catatan: catatan.trim(),
    };
    setBusy(true);
    try {
      const res = await intent.send({ id: record?.id || "", ...body }, (k) => (isEdit
        ? moneyPatch(`${DASAR}/${record.id}`, body, k) : moneyPost(DASAR, body, k)));
      onSaved(res.data, isEdit);
    } catch (e) { setErr(apiErrorText(e, "Klaim gagal disimpan.")); } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onCancel} size="lg" icon={HandHelping} testId="rmb-form"
      title={isEdit ? `Ubah ${record.number}` : "Klaim reimbursement"}
      subtitle="Uang pribadi karyawan yang dipakai untuk keperluan kantor, tanpa uang muka."
      busy={busy} error={err} submitLabel={isEdit ? "Simpan perubahan" : "Simpan draf"} submitTestId="rmb-form-submit"
      submitDisabled={kat.state === "galat"} onSubmit={submit}>
      <div className="grid gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="grid gap-1.5">
            <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Uang dikeluarkan oleh</label>
            <KNSelect data-testid="rmb-form-oleh" className="field" value={oleh} onValueChange={setOleh} options={opsiOleh} />
            {karyawanErr && <p className="text-fs-12 text-kn-danger-text" data-testid="rmb-form-oleh-error">{karyawanErr}</p>}
          </div>
          <div className="grid gap-1.5">
            <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Cara bayar</label>
            <KNSelect data-testid="rmb-form-cara" className="field" value={cara} onValueChange={setCara} options={opsiCara} />
          </div>
          {cara === "slip_gaji" && (
            <div className="grid gap-1.5">
              <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Periode slip gaji</label>
              <KNMonthPicker data-testid="rmb-form-periode" value={periode} onChange={setPeriode} />
              <p className="text-fs-12 text-kn-text-2">Sesudah disetujui, klaim masuk gaji periode ini.</p>
            </div>
          )}
        </div>
        {kat.state === "galat" && <p className="text-fs-12 text-kn-danger-text" data-testid="rmb-form-category-error">{kat.error}</p>}
        <div className="grid gap-2" data-testid="rmb-form-lines">
          {lines.map((l, i) => (
            <div key={i} className="grid items-end gap-2 rounded-md border border-kn-divider p-2 sm:grid-cols-[130px_170px_1fr_150px_auto]"
              data-testid={`rmb-form-line-${i}`}>
              <KNDatePicker data-testid={`rmb-form-line-date-${i}`} value={l.tanggal} onChange={(v) => ubahBaris(i, "tanggal", v)} clearable={false} />
              <KNSelect data-testid={`rmb-form-line-category-${i}`} className="field" value={l.category}
                onValueChange={(v) => ubahBaris(i, "category", v)} options={opsiKat} placeholder="Kategori" />
              <input className="field" data-testid={`rmb-form-line-uraian-${i}`} value={l.uraian} maxLength={300}
                placeholder="Uraian" onChange={(e) => ubahBaris(i, "uraian", e.target.value)} />
              <MoneyInput value={l.amount} onChange={(v) => ubahBaris(i, "amount", v)} testId={`rmb-form-line-amount-${i}`} showPreview={false} />
              <button type="button" className="icon-button" aria-label={`Hapus baris ${i + 1}`} data-testid={`rmb-form-line-hapus-${i}`}
                disabled={lines.length < 2} onClick={() => setLines(lines.filter((_, idx) => idx !== i))}><Trash2 size={14} /></button>
            </div>
          ))}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button type="button" className="secondary-button btn-sm" data-testid="rmb-form-line-tambah"
              onClick={() => setLines([...lines, barisKosong(opsiKat[0]?.value || "")])}><Plus size={13} aria-hidden="true" /> Tambah baris</button>
            <span className="text-fs-13 font-semibold text-kn-text" data-testid="rmb-form-total">Total {formatCurrency(total)}</span>
          </div>
        </div>
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Catatan (opsional)</label>
          <input className="field" data-testid="rmb-form-catatan" value={catatan} maxLength={500} onChange={(e) => setCatatan(e.target.value)} />
        </div>
        {aturan?.lampiran === "selalu" && (
          <p className="text-fs-12 text-kn-text-2" data-testid="rmb-form-lampiran-note">Bukti wajib dilampirkan sebelum diajukan.</p>)}
      </div>
    </FormModal>
  );
}

/** Pop-up baku "Bayar klaim" (jalur Finance): Jenis kas · Rekening · Tanggal + konfirmasi nominal, karyawan, rekening, PT. */
export function BayarKlaimModal({ klaim, entities = [], onClose, onDone }) {
  const [cashType, setCashType] = useState("kas_besar");
  const [accountId, setAccountId] = useState("");
  const [accState, setAccState] = useState("memuat");
  const [account, setAccount] = useState(null);
  const [tanggal, setTanggal] = useState(todayWib());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("rmbp");
  const blocked = cashAccountBlocked(accState, accountId);
  const nominal = klaim.hutang?.amount ?? klaim.total;
  const nama = klaim.karyawan?.nama || "karyawan";

  async function submit() {
    setErr("");
    const ok = await confirmMoney({
      title: `Bayar klaim ${klaim.number} ke ${nama}?`,
      effect: `Kas keluar dari ${account ? cashAccountLabel(account) : "rekening terpilih"} · ${entityFullById(entities, klaim.entity_id)} `
        + "melunasi hutang reimburse klaim ini.",
      amount: nominal, entityId: klaim.entity_id, entities, confirmLabel: "Bayar", testId: "rmb-pay-confirm",
    });
    if (!ok) return;
    const body = { account_id: accountId, tanggal };
    setBusy(true);
    try {
      const res = await intent.send({ id: klaim.id, ...body }, (k) => moneyPost(`${DASAR}/${klaim.id}/bayar`, body, k));
      onDone?.(res.data);
    } catch (e) { setErr(apiErrorText(e, "Pembayaran klaim gagal.")); } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} size="sm" icon={HandCoins} testId="rmb-pay-modal" title={`Bayar klaim ${klaim.number}`}
      subtitle={`Hutang reimburse ${rupiahText(nominal)} dibayar ke ${nama}.`} busy={busy} error={err} submitLabel="Bayar"
      submitTestId="rmb-pay-submit" submitDisabled={blocked} onSubmit={submit}>
      <div className="grid gap-3">
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Jenis kas</label>
          <KNSelect data-testid="rmb-pay-cashtype" className="field" value={cashType} onValueChange={setCashType} options={JENIS_KAS} />
        </div>
        <CashAccountField entityId={klaim.entity_id} cashType={cashType} value={accountId} onChange={setAccountId}
          onState={setAccState} onAccount={setAccount} testId="rmb-pay-account" />
        <div className="grid gap-1.5">
          <label className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">Tanggal</label>
          <KNDatePicker data-testid="rmb-pay-date" value={tanggal} onChange={setTanggal} clearable={false} />
        </div>
        {blocked && accState !== "kosong" && (
          <p className="text-fs-12 text-kn-text-2" data-testid="rmb-pay-reason">{cashAccountBlockReason(accState)}</p>)}
      </div>
    </FormModal>
  );
}

/** Rincian satu klaim + aksi menurut status & izin. */
export function ReimbursementDetail({ doc, currentUser, entities = [], flash, onReload, onEdit, onPay }) {
  const perms = currentUser?.permissions || {};
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [aturan, setAturan] = useState(null);
  const [bukti, setBukti] = useState(false);
  const intents = { ajukan: useIntentKey("rmbs"), approve: useIntentKey("rmba"), reject: useIntentKey("rmbr"),
    batal: useIntentKey("rmbb"), anulir: useIntentKey("rmbv") };
  const kat = useKategori(true, doc.entity_id);
  const katLabel = useMemo(() => Object.fromEntries(kat.items.map((c) => [c.code, c.label])), [kat.items]);
  const pengaju = sama(doc, currentUser);
  const isDraf = doc.status === "draf";
  const diajukan = doc.status === "diajukan";
  const disetujui = doc.status === "disetujui";
  const canCreate = can(perms, "reimbursement", "create");
  const canApprove = can(perms, "reimbursement", "approve");
  const canPay = can(perms, "reimbursement", "pay");
  const canVoid = can(perms, "reimbursement", "void");
  const h = doc.hutang || {};
  const dasar = `${DASAR}/${doc.id}`;
  const nama = doc.karyawan?.nama || "karyawan";

  useEffect(() => {
    if (!isDraf) return undefined;
    let hidup = true;
    axios.get(`${DASAR}/aturan`, { params: { entity_id: doc.entity_id } })
      .then((r) => { if (hidup) setAturan(r.data || null); })
      .catch(() => { if (hidup) setAturan(null); });   // kalimat bukti wajib saja; server yang menolak
    return () => { hidup = false; };
  }, [isDraf, doc.entity_id]);

  async function act(aksi, body, pesan) {
    setBusy(true); setErr("");
    try {
      const res = await intents[aksi].send({ id: doc.id, aksi, ...(body || {}) },
        (k) => moneyPost(`${dasar}/${aksi}`, body || {}, k));
      flash?.(typeof pesan === "function" ? pesan(res.data) : pesan);
      await onReload?.();
    } catch (e) { setErr(apiErrorText(e, "Aksi gagal.")); } finally { setBusy(false); }
  }
  async function setujui() {
    const ok = await confirmMoney({ title: `Setujui ${doc.number}?`,
      effect: doc.cara_bayar === "slip_gaji"
        ? `Beban dijurnal dan hutang reimburse ke ${nama} dibayar lewat slip gaji ${formatPeriodId(doc.periode_gaji)}.`
        : `Beban dijurnal dan hutang reimburse ke ${nama} menunggu dibayar Finance.`,
      amount: doc.total, entityId: doc.entity_id, entities, confirmLabel: "Setujui", testId: "rmb-approve-confirm" });
    if (ok) {
      await act("approve", {}, (d) => (d?.gl_status === "failed"
        ? `${doc.number} disetujui, tetapi jurnalnya gagal: ${d.gl_error || "lihat Posting Gagal"}. Ulangi dari Keuangan › Posting Gagal.`
        : `${doc.number} disetujui.`));
    }
  }
  async function tolak() {
    const alasan = await askReason({ title: `Tolak ${doc.number}?`, danger: true, reasonLabel: "Alasan penolakan",
      confirmLabel: "Tolak", testId: "rmb-reject-reason" });
    if (alasan !== null) await act("reject", { alasan }, `${doc.number} ditolak.`);
  }
  async function batal() {
    const alasan = await askReason({ title: `Batalkan ${doc.number}?`, danger: true, reasonRequired: false,
      reasonLabel: "Alasan (opsional)", confirmLabel: "Batalkan", testId: "rmb-batal-reason",
      message: "Klaim ini tidak diteruskan; tidak ada jurnal atau kas." });
    if (alasan !== null) await act("batal", { alasan }, `${doc.number} dibatalkan.`);
  }
  async function anulir() {
    const alasan = await reasonMoney({ title: `Anulir ${doc.number}?`, danger: true, confirmLabel: "Anulir",
      effect: h.status === "lewat_gaji" ? "Jurnal pengakuan dibalik dan masukan gajinya dibatalkan."
        : "Jurnal pengakuan dibalik; hutang reimburse klaim ini hilang.",
      amount: doc.total, entityId: doc.entity_id, entities, testId: "rmb-anulir-reason", reasonLabel: "Alasan anulir" });
    if (alasan !== null) {
      await act("anulir", { alasan }, (d) => (d?.anulir_gl_status === "failed"
        ? `${doc.number} dianulir, tetapi jurnal pembaliknya gagal: ${d.anulir_gl_error || "lihat Posting Gagal"}. Ulangi dari rincian ini atau Keuangan › Posting Gagal.`
        : `${doc.number} dianulir.`));
    }
  }

  const bolehBatal = (isDraf || diajukan) && (pengaju ? canCreate : canVoid);
  const bolehAnulir = disetujui && canVoid && ["open", "lewat_gaji"].includes(h.status);
  const alasanTampil = doc.status === "ditolak" ? doc.alasan_tolak : doc.status === "dibatalkan" ? doc.alasan_batal
    : doc.status === "dianulir" ? doc.alasan_anulir : "";
  return (
    <div className="grid gap-4" data-testid="rmb-detail">
      <section className="section-card">
        <div className="section-head">
          <div className="flex min-w-0 items-center gap-2">
            <HandHelping size={15} aria-hidden="true" className="text-kn-action" />
            <h2 data-testid="rmb-detail-number">{doc.number}</h2>
            <DokumenStatus status={doc.status} map={RMB_STATUS} testId="rmb-detail-status" />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {isDraf && pengaju && canCreate && onEdit && (
              <button type="button" data-testid="rmb-edit-btn" className="secondary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={() => onEdit(doc)}><Pencil size={13} aria-hidden="true" /> Ubah</button>)}
            {isDraf && pengaju && canCreate && (
              <button type="button" data-testid="rmb-ajukan-btn" className="primary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={() => act("ajukan", {}, `${doc.number} diajukan.`)}><Send size={13} aria-hidden="true" /> Ajukan</button>)}
            {diajukan && canApprove && !pengaju && (
              <button type="button" data-testid="rmb-approve-btn" className="primary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={setujui}><CheckCircle2 size={13} aria-hidden="true" /> Setujui</button>)}
            {diajukan && canApprove && !pengaju && (
              <button type="button" data-testid="rmb-reject-btn" className="danger-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={tolak}><XCircle size={13} aria-hidden="true" /> Tolak</button>)}
            {bolehBatal && (
              <button type="button" data-testid="rmb-batal-btn" className="secondary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={batal}><Ban size={13} aria-hidden="true" /> Batalkan</button>)}
            {canApprove && (gajiDibatalkan(doc) || gajiGagalDikirim(doc) || gajiBelumTersambung(doc)) && (
              <button type="button" data-testid="rmb-kirim-ulang-btn" className="secondary-button btn-sm whitespace-nowrap"
                disabled={busy} onClick={() => act("approve", {}, `${doc.number} dikirim ulang ke slip gaji.`)}>
                <Send size={13} aria-hidden="true" /> Kirim ulang ke slip gaji</button>)}
            {canPay && bolehBayarKlaim(doc) && onPay && (
              <button type="button" data-testid="rmb-bayar-btn" className="primary-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={() => onPay(doc)}><HandCoins size={13} aria-hidden="true" /> Bayar {rupiahText(h.amount)}</button>)}
            {bolehAnulir && (
              <button type="button" data-testid="rmb-anulir-btn" className="danger-button btn-sm whitespace-nowrap" disabled={busy}
                onClick={anulir}><RotateCcw size={13} aria-hidden="true" /> Anulir</button>)}
          </div>
        </div>
        {err && <div className="notice-bar danger mx-3 mb-3" data-testid="rmb-detail-error"><span>{err}</span><button type="button" onClick={() => setErr("")} aria-label="Tutup">×</button></div>}
        <div className="section-body grid gap-4">
          <JournalStatusBar doc={doc} testId="rmb-journal" />
          {diajukan && canApprove && pengaju && (
            <p className="text-fs-12 text-kn-text-2" data-testid="rmb-tunggu-orang-lain">Klaim Anda sendiri — diputus oleh orang lain.</p>)}
          {alasanTampil && <p className="text-fs-12 text-kn-text" data-testid="rmb-alasan"><b>Alasan:</b> {alasanTampil}</p>}
          <BudgetCheckNotice check={doc.budget_check} testId="rmb-budget-check" />
          {disetujui && h.status === "open" && doc.cara_bayar === "finance" && !canPay && (
            <p className="text-fs-12 text-kn-text-2" data-testid="rmb-tunggu-bayar">Menunggu dibayar pemegang izin bayar reimbursement.</p>)}
          {/* G5-fix I-2 — dibayar dari rekening kas kecil melebihi saldo buku (pengaturan "Boleh, dengan peringatan") */}
          {h.saldo_peringatan && (
            <p className="text-fs-12 text-kn-warning-text" data-testid="rmb-saldo-peringatan">{h.saldo_peringatan}</p>)}
          {doc.gaji && (
            <p className="text-fs-12 text-kn-text" data-testid="rmb-gaji">
              Slip gaji {formatPeriodId(doc.gaji.periode || doc.periode_gaji)}: {doc.gaji.status_label || "—"}
              {doc.gaji.run_number ? ` · ${doc.gaji.run_number}` : ""}</p>)}
          {h.gaji_error && <p className="text-fs-12 text-kn-danger-text" data-testid="rmb-gaji-error">{h.gaji_error}</p>}
          {/* G5-C R2 (N3) + R3 (R2-n1) — Anulir: masukan gaji sudah dibatalkan, jurnal pembaliknya gagal atau tertinggal
              (proses terhenti) → ulangi (tepat sekali). */}
          {pembalikTertinggal(doc) && (
            <div className="flex flex-wrap items-center gap-2" data-testid="rmb-pembalik-gagal">
              <p className="min-w-0 flex-1 text-fs-12 text-kn-danger-text">
                {doc.anulir_gl_status === "failed"
                  ? `Jurnal pembalik anulir gagal: ${doc.anulir_gl_error || "lihat Posting Gagal"}.`
                  : "Jurnal pembalik anulir belum terbit karena prosesnya terhenti."} Ulangi di sini atau dari Keuangan ›
                Posting Gagal.</p>
              {canVoid && (
                <button type="button" data-testid="rmb-ulang-pembalik-btn" className="secondary-button btn-sm whitespace-nowrap"
                  disabled={busy} onClick={() => act("anulir", { alasan: doc.alasan_anulir || "ulang jurnal pembalik" },
                    (d) => (d?.anulir_gl_status === "posted" ? `Jurnal pembalik ${doc.number} terbit.`
                      : `Jurnal pembalik ${doc.number} masih gagal.`))}>
                  <RotateCcw size={13} aria-hidden="true" /> Ulangi jurnal pembalik</button>)}
            </div>)}
          {gajiBelumTersambung(doc) && (
            <p className="text-fs-12 text-kn-warning-text" data-testid="rmb-gaji-belum-tersambung">
              Masukan gaji klaim ini sudah ada ({(doc.gaji.status_label || "").toLowerCase()}) tetapi belum tersambung karena
              prosesnya terhenti. Tekan Kirim ulang ke slip gaji untuk menyambungkannya. Selama masukan itu hidup, klaim ini
              tidak bisa dibayar Finance.</p>)}
          {gajiDibatalkan(doc) && (
            <p className="text-fs-12 text-kn-warning-text" data-testid="rmb-gaji-batal">
              Masukan gaji klaim ini dibatalkan, jadi hutangnya belum dilunasi gaji. Kirim ulang ke slip gaji, atau bayar lewat
              Finance.</p>)}
          <div className="grid gap-2 sm:grid-cols-2">
            <Meta k="Karyawan" v={nama} testId="rmb-detail-karyawan" />
            <Meta k="PT" v={entityShortById(entities, doc.entity_id)} />
            <Meta k="Cara bayar" v={`${doc.cara_bayar_label || CARA_LABEL[doc.cara_bayar] || "—"}${doc.cara_bayar === "slip_gaji" && doc.periode_gaji ? ` · ${formatPeriodId(doc.periode_gaji)}` : ""}`}
              testId="rmb-detail-cara" />
            <Meta k="Pengaju" v={doc.pengaju?.name || "—"} />
            {doc.journal_entry_number && <Meta k="Jurnal" v={doc.journal_entry_number} testId="rmb-detail-journal" />}
            {doc.disetujui_oleh && <Meta k="Disetujui" v={doc.disetujui_oleh} />}
            {disetujui && doc.hutang_label && <Meta k="Hutang reimburse" v={`${doc.hutang_label} · ${formatCurrency(h.amount)}`} testId="rmb-detail-hutang" />}
          </div>
          <div className="table-wrap">
            <table className="data-table" data-testid="rmb-detail-lines">
              <thead><tr><th>Tanggal</th><th>Kategori</th><th>Uraian</th><th className="text-right">Nominal</th></tr></thead>
              <tbody>
                {(doc.lines || []).map((l, i) => (
                  <tr key={i} data-testid={`rmb-detail-line-${i}`}>
                    <td className="whitespace-nowrap">{formatDate(l.tanggal) || "—"}</td>
                    <td>{l.category_label || katLabel[l.category] || l.category}</td>
                    <td>{l.uraian || "—"}</td>
                    <td className="text-right tabular-nums font-semibold">{formatCurrency(l.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-right text-fs-13 font-bold text-kn-text" data-testid="rmb-detail-total">Total {formatCurrency(doc.total)}</p>
          {doc.catatan && <p className="text-fs-12 text-kn-text"><b>Catatan:</b> {doc.catatan}</p>}
          <KasTerbit kas={doc.kas} judul="Kas bayar" testId="rmb-kas">
            {can(perms, "cash_voucher", "view") && (
              <button type="button" data-testid="rmb-kas-bukti-btn" className="secondary-button btn-sm whitespace-nowrap"
                onClick={() => setBukti(true)}>Bukti kas</button>)}
          </KasTerbit>
          {bukti && doc.kas?.id && (
            <BuktiKasModal cashId={doc.kas.id} currentUser={currentUser} entities={entities}
              onClose={() => { setBukti(false); onReload?.(); }} />)}
          <LampiranBagian dasar={dasar} lampiran={doc.lampiran || []} bolehUbah={isDraf && pengaju && canCreate}
            wajib={aturan?.lampiran === "selalu"} onChanged={onReload} flash={flash} testId="rmb-lampiran" />
        </div>
      </section>
    </div>
  );
}
