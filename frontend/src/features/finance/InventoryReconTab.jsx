/**
 * InventoryReconTab (Gelombang 1 F-3) — rekonsiliasi buku besar persediaan vs nilai
 * fisik roll (subledger) per PT + posting saldo awal / true-up.
 * Diekstrak dari GeneralLedger.jsx (jaga batas ukuran file). Sumber: /api/gl/*.
 *
 * PK-29 (IV-05, IV-09, K-06) — status "sinkron" dari server (`reconciled` per baris dan tingkat atas = SEMUA PT
 * sinkron; banner menyebut PT yang belum sinkron dan total selisih mutlak); kolom Akun = akun persediaan yang dibaca
 * per PT (hasil pemetaan); lencana Sinkron / Tidak sinkron (ikon + teks + warna). Posting Saldo Awal hanya untuk PT
 * aktif yang tidak sinkron dan boleh di-true-up (`trueup_allowed`); bila tidak boleh, alasannya tertulis di samping
 * tombol. Dialog menyebut satu PT dan nominalnya.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import Button from "../../components/Button";
import { HelpTip } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { angkaRp } from "./ReportTable";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { askReason } from "@/services/confirmService";
import { originLabel, sourceLabel, ROLL_STATUS_LABELS } from "./glSourceLabels";
import { docStatusLabel } from "../../utils/docStatus";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import ZeroCostRollsSection from "./ZeroCostRollsSection";
import { isAllEntities } from "../../components/EntityGatedButton";

export const TEKS_PILIH_PT = "Pilih satu PT untuk memposting saldo awal.";
export const TEKS_SUDAH_SINKRON = "Persediaan PT ini sudah sinkron — tidak ada yang perlu disamakan.";
export const TEKS_PT_TIDAK_ADA = "PT aktif tidak ada di daftar rekonsiliasi.";

/** Tombol Posting Saldo Awal: aktif hanya bila PT aktif dipilih, barisnya tidak sinkron, dan `trueup_allowed`. */
export function trueupButtonState(selectedEntity, rows = []) {
  if (!selectedEntity || isAllEntities(selectedEntity)) return { enabled: false, reason: TEKS_PILIH_PT };
  const row = rows.find((r) => r.entity_id === selectedEntity);
  if (!row) return { enabled: false, reason: TEKS_PT_TIDAK_ADA };
  if (row.reconciled) return { enabled: false, reason: TEKS_SUDAH_SINKRON };
  if (!row.trueup_allowed) return { enabled: false, reason: row.trueup_blocked_reason || "" };
  return { enabled: true, reason: "" };
}

/** Teks banner dari angka server (`reconciled`, `rows_out_of_sync`, `total_abs_difference`). */
export function bannerText(data) {
  const rows = data?.rows || [];
  const tol = data?.rounding_tolerance ?? 1;
  if (data?.reconciled === false) {
    const nama = rows.filter((r) => r.reconciled === false).map((r) => r.entity_name).join(", ");
    return `${data.rows_out_of_sync} PT belum sinkron: ${nama}. Total selisih mutlak ${formatCurrency(data.total_abs_difference)}.`;
  }
  if ((data?.total_abs_difference || 0) > 0) {
    return `GL Persediaan sinkron dengan subledger roll — sisa ${formatCurrency(data.total_abs_difference)} hanya `
      + `pembulatan sen (di bawah ambang ${formatCurrency(tol)}).`;
  }
  return "GL Persediaan sinkron dengan subledger roll.";
}

/** `02` §3.4 N5 — dialog true-up menyebut satu PT dan nominalnya. */
export function trueupConfirmText(row) {
  return `GL Persediaan ${row.entity_name} akan disamakan dengan nilai fisik roll (${formatCurrency(row.difference)}), `
    + "dengan lawan akun Ekuitas Saldo Awal. Jurnalnya nyata dan masuk buku besar.";
}

/** G1-I — rincian saldo awal PERTAMA sebelum disimpan (PT yang pernah bermode adaptasi): nilai stok sekarang, saldo
 * buku sekarang menurut asal jurnalnya, dan selisih yang dicatat. `rinci` = `/gl/inventory-drift-explain` PT itu. */
export function RincianSaldoAwal({ row, rinci }) {
  const Baris = ({ nama, nilai, tebal = false, masuk = false, testId }) => (
    <span className={`flex justify-between gap-3 py-0.5 ${masuk ? "pl-3 text-fs-12" : ""} ${tebal ? "font-bold" : ""}`}
      data-testid={testId}>
      <span>{nama}</span><span className="tabular-nums">{formatCurrency(nilai)}</span>
    </span>);
  return (
    <span className="block" data-testid="recon-opening-detail">
      <span className="mb-2 block">{trueupConfirmText({ ...row, difference: rinci.difference })}</span>
      <Baris nama="Nilai stok sekarang" nilai={rinci.subledger_value} testId="recon-opening-stok" />
      <Baris nama="Saldo buku sekarang" nilai={rinci.gl_balance} testId="recon-opening-buku" />
      {(rinci.gl_by_source || []).filter((s) => s.net).map((s) => (
        <Baris key={s.source} masuk nama={s.source_label || sourceLabel(s.source)} nilai={s.net}
          testId={`recon-opening-sumber-${s.source}`} />))}
      <Baris tebal nama="Dicatat sebagai saldo awal" nilai={rinci.difference} testId="recon-opening-dicatat" />
    </span>
  );
}

/** Lencana per baris (ikon + teks + warna). */
function SyncStatus({ row }) {
  return <StatusBadge testId={`recon-sync-${row.entity_id}`} tone={row.reconciled ? "success" : "warning"} icon={row.reconciled ? "check" : "alert"}
    label={row.reconciled ? "Sinkron" : "Tidak sinkron"} />;
}

export default function InventoryReconTab({ refreshKey, onError, onNotice, onChanged,
                                           selectedEntity = "all", entities = [] }) {
  const [data, setData] = useState(null);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [posting, setPosting] = useState(false);
  // PK-12 — posting saldo awal / true-up memakai kunci idempotensi (kirim ulang tidak memposting dua kali).
  const openingIntent = useIntentKey("invob");
  const [explain, setExplain] = useState(null);
  const [explaining, setExplaining] = useState("");
  // "Tuduhan bisa diklik" (2026-06) — bukti dokumen dibuka DI LAYAR INI. Sebelum ini
  // dugaan penyebab hanya kalimat: ia menyebut "Roll RTN-00001 Rp 900.000" lalu
  // berhenti, dan orangnya masih harus mencari roll itu sendiri di layar lain.
  const [evidence, setEvidence] = useState(null);   // {key, kind, loading, error, data}

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/gl/inventory-reconciliation`);
      setData(res.data);
      // Riwayat true-up: yang menjelaskan SIAPA menyamakan apa & atas dasar apa.
      // Tanpa ini layar hanya bisa menjawab "sekarang selisih berapa" — pertanyaan
      // saat tutup buku justru "selisih tempo hari itu diapakan, dan kenapa".
      // DIFILTER PER BADAN USAHA (2026-06): riwayat dua buku yang tercampur di satu
      // daftar membuat orang mengira buku ini pernah di-true-up padahal itu buku lain.
      const params = { source: "inventory_opening" };
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const hist = await axios.get(`${API}/gl/journal`, { params });
      setHistory((hist.data || []).slice(0, 5));
    } catch (e) {
      onError(apiErrorText(e, "Gagal memuat rekonsiliasi persediaan."));
    } finally {
      setLoading(false);
    }
  }, [onError, selectedEntity]);

  const entityName = (id) => (entities.find((e) => e.id === id) || {}).name || id;

  /** Penjelas selisih — "di mana", bukan cuma "berapa". Tidak menerbitkan jurnal. */
  const loadExplain = async (entityId) => {
    if (explain?.entity_id === entityId) { setExplain(null); return; }
    setExplaining(entityId);
    try {
      const res = await axios.get(`${API}/gl/inventory-drift-explain`,
        { params: { entity_id: entityId } });
      setExplain(res.data);
    } catch (e) {
      onError(apiErrorText(e, "Gagal membaca penjelasan selisih."));
    } finally {
      setExplaining("");
    }
  };

  useEffect(() => { load(); }, [load, refreshKey]);

  /** Buka BUKTI satu tuduhan: roll, jurnal, atau buku besar akun 1-1300. */
  const openEvidence = async (suspect, idx) => {
    const ref = suspect?.ref || {};
    const key = `${suspect.kind}-${idx}`;
    if (!ref.kind) return;
    if (evidence?.key === key) { setEvidence(null); return; }
    setEvidence({ key, kind: ref.kind, loading: true, error: "", data: null, ref });
    try {
      let data = null;
      if (ref.kind === "roll") {
        const res = await axios.get(`${API}/inventory/rolls`,
          { params: { page: 1, page_size: 1, q: ref.q || ref.number } });
        data = (res.data?.items || [])[0] || null;
        // Riwayat NILAI roll ikut ditempelkan sebagai bukti (2026-06): tuduhan
        // "roll ini bernilai Rp 900.000" jauh lebih berguna bila disertai siapa yang
        // menaikkan nilainya dan atas dasar apa.
        if (data?.id) {
          // T1 DIBAYAR (2026-06c): galatnya dulu DITELAN, jadi blok riwayat tidak
          // pernah muncul tanpa satu pun pesan — kegagalan tampil sebagai kabar
          // baik (kelas regresi B5). Sekarang sebabnya ikut dilaporkan.
          try {
            const h = await axios.get(`${API}/inventory/rolls/${data.id}/cost-history`);
            data = { ...data, cost_history: (h.data?.history || []).slice(0, 3),
              cost_history_error: "" };
          } catch (e) {
            data = { ...data, cost_history: [],
              cost_history_error: apiErrorText(e, "Riwayat nilai (HPP) tidak bisa dibaca dengan izin Anda.") };
          }
        }
      } else if (ref.kind === "journal" && ref.id) {
        data = (await axios.get(`${API}/gl/journal/${ref.id}`)).data;
      } else if (ref.kind === "account") {
        const params = {};
        if (explain?.entity_id) params.entity_id = explain.entity_id;
        data = (await axios.get(`${API}/gl/accounts/${ref.id}/ledger`, { params })).data;
      }
      setEvidence({ key, kind: ref.kind, loading: false, error: data ? "" : "Dokumennya tidak bisa dibuka dari layar ini.", data, ref });
    } catch (e) {
      setEvidence({ key, kind: ref.kind, loading: false, data: null, ref,
        error: apiErrorText(e, "Gagal membuka dokumen buktinya.") });
    }
  };

  const postOpening = async (includeRounding = false) => {
    // Berdampak UANG + STOK: menerbitkan jurnal true-up terhadap ekuitas saldo awal — HANYA untuk PT aktif (PK-29).
    // `02` §3.4 N5 — dialog menyebut SATU PT dan nominalnya.
    if (!activeRow) return;
    const nama = activeRow.entity_name;
    let message = trueupConfirmText(activeRow);
    if (!includeRounding && activeRow.saldo_awal_pertama) {
      try {   // rincian wajib terbaca dulu: tanpa rincian, saldo awal pertama tidak dicatat
        const res = await axios.get(`${API}/gl/inventory-drift-explain`,
          { params: { entity_id: activeRow.entity_id } });
        message = <RincianSaldoAwal row={activeRow} rinci={res.data} />;
      } catch (e) {
        onError(apiErrorText(e, "Rincian saldo awal gagal dibaca. Coba lagi."));
        return;
      }
    }
    const reason = await askReason({
      title: includeRounding
        ? `Rapikan sisa pembulatan ${nama}?`
        : `Posting saldo awal persediaan ${nama}?`,
      message: includeRounding
        ? `Sisa pembulatan ${formatCurrency(activeRow.difference)} pada ${nama} akan dinolkan dengan jurnal kecil `
          + "terhadap Ekuitas Saldo Awal. Jurnalnya nyata dan masuk buku besar."
        : message,
      reasonLabel: "Alasan / dasar penyesuaian",
      reasonPlaceholder: includeRounding
        ? "Contoh: merapikan sisa pembulatan sen warisan jurnal lama"
        : "Contoh: impor stok awal gudang utama 1 November",
      confirmLabel: includeRounding ? "Rapikan Sisa" : "Posting True-Up",
      testId: "recon-post-confirm",
    });
    if (reason === null) return;
    setPosting(true);
    try {
      const params = includeRounding ? { reason, include_rounding: true } : { reason };
      const res = await openingIntent.send({ aksi: "inventory-opening-balance", pt: activeRow.entity_id, ...params },
        (k) => moneyPost(`${API}/gl/inventory-opening-balance`, null, k, { params }));
      const n = res.data?.count || 0;
      onNotice(n > 0 ? `Saldo awal diposting: ${n} jurnal (${(res.data.posted || []).map((p) => p.journal_number).join(", ")}).` : "Tidak ada selisih — GL sudah sinkron dengan subledger.");
      await load();
      onChanged();
    } catch (e) {
      onError(apiErrorText(e, "Gagal posting saldo awal persediaan."));
    } finally {
      setPosting(false);
    }
  };

  // Ambang "sinkron" datang dari SERVER (2026-06c, gap iterasi 256) — satu definisi untuk layar & penjelas selisih.
  const tol = data?.rounding_tolerance ?? 1;
  const rows = data?.rows || [];
  const activeRow = isAllEntities(selectedEntity) ? null : rows.find((r) => r.entity_id === selectedEntity) || null;
  const tombol = trueupButtonState(selectedEntity, rows);
  const bisaRapikan = Boolean(activeRow && activeRow.reconciled && activeRow.rounding_only && activeRow.trueup_allowed);
  if (loading) return <p className="text-fs-12 text-kn-text-2 py-6 text-center" data-testid="recon-loading">Memuat rekonsiliasi…</p>;

  return (
    <div data-testid="inventory-recon-tab">
      <div role="status" data-testid="recon-status-banner"
        className={`mb-2 flex items-start gap-2 rounded-md border px-3 py-2 text-fs-13 ${data?.reconciled === false
          ? "border-kn-divider bg-kn-warning-soft text-kn-warning-text" : "border-kn-divider bg-kn-success-soft text-kn-success-text"}`}>
        {data?.reconciled === false ? <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          : <CheckCircle2 size={14} className="mt-0.5 shrink-0" aria-hidden="true" />}
        <span>{bannerText(data)}</span>
      </div>
      {/* Bilah aksi sendiri (bukan di dalam banner): tombol + alasan mati yang TERTULIS di sampingnya. */}
      <div className="mb-3 flex flex-wrap items-center gap-2" data-testid="recon-actions">
        <Button jenis="utama" kecil testId="recon-post-opening" onClick={() => postOpening(false)} disabled={posting || !tombol.enabled}
          aria-describedby={tombol.enabled ? undefined : "recon-post-reason"}>
          {posting ? "Memposting…" : "Posting saldo awal"}
        </Button>
        {bisaRapikan && <Button kecil testId="recon-fix-rounding" onClick={() => postOpening(true)} disabled={posting}>Rapikan sisa pembulatan</Button>}
        {!tombol.enabled && (
          <span id="recon-post-reason" data-testid="recon-post-reason"
            className="inline-flex min-w-0 items-start gap-1 text-fs-12 text-kn-text-2">
            <Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{tombol.reason}</span>
          </span>
        )}
        <HelpTip label="Persediaan dan buku besar" testId="recon-help" text={<span data-testid="recon-footnote">{`Nilai fisik = sisa panjang roll × HPP per satuan untuk roll berstatus ${(data?.roll_statuses || Object.keys(ROLL_STATUS_LABELS)).map((s) => ROLL_STATUS_LABELS[s] || docStatusLabel(s)).join(", ")}. Saldo buku besar = jumlah akun persediaan PT itu (kolom Akun). Posting saldo awal menyamakan keduanya lewat Ekuitas Saldo Awal dan dipakai untuk pengisian saldo awal; selisih PT yang sudah bertransaksi ditelusuri lewat Jelaskan selisih lalu dikoreksi di dokumennya.`}</span>} />
      </div>
      <ResponsiveTable testId="recon-table" rows={rows} rowKey="entity_id" rowTestId={(r) => `recon-row-${r.entity_id}`}
        empty="Belum ada PT untuk direkonsiliasi."
        columns={[
          { key: "entity_name", header: "PT", mobile: "title", render: (r) => <b>{r.entity_name}</b> },
          { key: "akun", header: "Akun", mobile: "subtitle", render: (r) => <span data-testid={`recon-accounts-${r.entity_id}`}>{(r.inventory_accounts || []).join(", ")}</span> },
          { key: "subledger_value", header: "Nilai fisik (Rp)", align: "right", mobile: "field", render: (r) => angkaRp(r.subledger_value) },
          { key: "gl_balance", header: "Saldo buku besar (Rp)", align: "right", mobile: "field", render: (r) => angkaRp(r.gl_balance) },
          { key: "difference", header: "Selisih (Rp)", align: "right", mobile: "amount", render: (r) => (
            <span data-testid={`recon-diff-${r.entity_id}`} className={`font-bold ${r.reconciled ? "text-kn-success-text" : "text-kn-danger-text"}`}>
              {angkaRp(r.difference)}
              {r.rounding_only ? <span className="ml-1 text-fs-12 font-semibold text-kn-text-2" data-testid={`recon-rounding-${r.entity_id}`}>pembulatan</span> : null}
            </span>) },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <SyncStatus row={r} /> },
        ]}
        actions={(r) => (
          // G1-46 — tombol penjelas hanya untuk baris yang benar-benar berselisih.
          r.reconciled && explain?.entity_id !== r.entity_id
            ? <span className="text-fs-12 text-kn-text-2" data-testid={`recon-explain-none-${r.entity_id}`}>—</span>
            : <Button kecil testId={`recon-explain-${r.entity_id}`} onClick={() => loadExplain(r.entity_id)} disabled={explaining === r.entity_id}>
              {explaining === r.entity_id ? "Membaca…" : explain?.entity_id === r.entity_id ? "Tutup" : "Jelaskan selisih"}
            </Button>
        )} />
      {/* PENJELAS SELISIH (lanjutan INV-GL-DRIFT 2026-06) — memecah KEDUA sisi dari
          koleksi aslinya (roll `acquired.via` vs baris jurnal akun 1-1300), supaya
          true-up bukan lagi satu-satunya jawaban atas pertanyaan "kenapa". */}
      {explain && (
        <div className="mt-3 rounded-xl border border-kn-divider bg-kn-neutral-soft p-3"
          data-testid={`recon-explain-panel-${explain.entity_id}`}>
          <p className="mb-2 text-fs-12 font-bold text-kn-text">
            {explain.entity_name} — fisik {formatCurrency(explain.subledger_value)} vs GL{" "}
            {formatCurrency(explain.gl_balance)} · selisih{" "}
            <span className={Math.abs(explain.difference) > tol ? "text-kn-danger-text" : "text-kn-success-text"}>
              {formatCurrency(explain.difference)}
            </span>
          </p>
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <p className="mb-1 text-fs-13 font-bold text-kn-text">
                Nilai fisik menurut asal barang
              </p>
              <div className="grid gap-1" data-testid="recon-explain-physical">
                {(explain.physical_by_origin || []).map((o) => (
                  <div key={o.origin} className="flex items-center gap-2 text-fs-12"
                    data-testid={`recon-explain-origin-${o.origin}`}>
                    <span className="min-w-0 flex-1 truncate text-kn-text" title={o.origin}>{o.origin_label || originLabel(o.origin)}</span>
                    <span className="text-kn-text-2">{o.rolls} roll</span>
                    <span className="tabular-nums font-semibold">{formatCurrency(o.value)}</span>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <p className="mb-1 text-fs-13 font-bold text-kn-text">
                Mutasi akun persediaan ({(explain.inventory_accounts || []).join(", ")}) menurut sumber jurnal
              </p>
              <div className="grid gap-1" data-testid="recon-explain-gl">
                {(explain.gl_by_source || []).map((s) => (
                  <div key={s.source} className="flex items-center gap-2 text-fs-12"
                    data-testid={`recon-explain-source-${s.source}`}>
                    <span className="min-w-0 flex-1 truncate text-kn-text" title={s.source}>{s.source_label || sourceLabel(s.source)}</span>
                    <span className={`tabular-nums font-semibold ${s.net < 0 ? "text-kn-danger-text" : ""}`}>
                      {formatCurrency(s.net)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
          <div className="mt-3 border-t border-kn-divider pt-2">
            <p className="mb-1 text-fs-13 font-bold text-kn-text">
              Dugaan penyebab (fakta dari dokumennya, bukan tebakan)
            </p>
            {(explain.suspects || []).length === 0 ? (
              <p className="text-fs-12 text-kn-success-text" data-testid="recon-explain-suspects-empty">
                Tidak ada kejanggalan yang bisa ditunjuk — kedua sisi cocok per kategori.
              </p>
            ) : (
              <ul className="grid gap-1" data-testid="recon-explain-suspects">
                {(explain.suspects || []).map((s, i) => {
                  const key = `${s.kind}-${i}`;
                  const clickable = Boolean(s.ref?.kind);
                  const open = evidence?.key === key;
                  return (
                    <li key={key} className="text-fs-12"
                      data-testid={`recon-explain-suspect-${s.kind}`}>
                      {clickable ? (
                        <button type="button"
                          className="text-left"
                          onClick={() => openEvidence(s, i)}
                          data-testid={`recon-suspect-open-${s.kind}`}
                          title="Buka dokumen yang dituduh">
                          <span className="font-semibold text-kn-action underline decoration-dotted">
                            {s.label}
                          </span>
                          <span className="text-kn-text-2"> — {s.hint}</span>
                          <span className="ml-1 text-fs-12 font-semibold text-kn-action">
                            {open ? "· tutup bukti" : `· buka ${s.ref.number || s.ref.kind} →`}
                          </span>
                        </button>
                      ) : (
                        <>
                          <span className="font-semibold text-kn-text">{s.label}</span>
                          <span className="text-kn-text-2"> — {s.hint}</span>
                        </>
                      )}
                      {open && (
                        <div className="mt-1 rounded-lg border border-kn-divider bg-white p-2"
                          data-testid={`recon-suspect-evidence-${s.kind}`}>
                          {evidence.loading ? (
                            <span className="text-fs-12 text-kn-text-2">Membuka dokumennya…</span>
                          ) : evidence.error ? (
                            <span className="text-fs-12 text-kn-danger-text"
                              data-testid="recon-suspect-evidence-error">{evidence.error}</span>
                          ) : evidence.kind === "roll" ? (
                            <div className="grid gap-0.5 text-fs-12">
                              <p className="font-bold text-kn-text">
                                Roll {evidence.data.roll_no || evidence.data.id}
                                {evidence.data.lot ? ` · lot ${evidence.data.lot}` : ""}
                              </p>
                              <p className="text-kn-text">
                                {evidence.data.product_name || evidence.data.sku || "—"} ·{" "}
                                {evidence.data.warehouse_name || "gudang tak tercatat"} ·{" "}
                                sisa {evidence.data.length_remaining} {evidence.data.unit || ""}
                              </p>
                              <p className="text-kn-text">
                                HPP/unit {formatCurrency(evidence.data.unit_cost)} · nilai{" "}
                                <b>{formatCurrency((evidence.data.length_remaining || 0)
                                  * (evidence.data.unit_cost || evidence.data.base_unit_cost || 0))}</b>
                              </p>
                              <p className="text-kn-text-2">
                                Masuk lewat {(evidence.data.acquired || {}).via ? originLabel(evidence.data.acquired.via) : "—"} ·
                                dokumen {(evidence.data.acquired || {}).ref_id || "—"} ·
                                status {docStatusLabel(evidence.data.status)}
                              </p>
                              {evidence.data.cost_history_error ? (
                                <p className="mt-1 border-t border-kn-divider pt-1 text-fs-12 font-semibold text-kn-danger-text"
                                  data-testid="recon-suspect-cost-history-error">
                                  Riwayat nilai (HPP) tidak bisa dibaca:{" "}
                                  {evidence.data.cost_history_error}
                                </p>
                              ) : null}
                              {(evidence.data.cost_history || []).length > 0 && (
                                <div className="mt-1 border-t border-kn-divider pt-1"
                                  data-testid="recon-suspect-cost-history">
                                  <p className="text-fs-12 font-bold text-kn-text-2">
                                    Riwayat nilai (HPP)
                                  </p>
                                  {evidence.data.cost_history.map((h, hi) => (
                                    <p key={hi} className="text-fs-12 text-kn-text">
                                      {formatCurrency(h.old_unit_cost)} →{" "}
                                      {formatCurrency(h.new_unit_cost)} ·{" "}
                                      {h.reason_label || h.reason} · oleh {h.actor}
                                      {h.ref_number ? ` (${h.ref_number})` : ""}
                                    </p>
                                  ))}
                                </div>
                              )}
                            </div>
                          ) : evidence.kind === "journal" ? (
                            <div className="grid gap-0.5 text-fs-12">
                              <p className="font-bold text-kn-text">
                                Jurnal {evidence.data.number} · {formatDate(evidence.data.date)}
                              </p>
                              <p className="text-kn-text-2">{evidence.data.description}</p>
                              {(evidence.data.lines || []).map((l, li) => (
                                <p key={li} className="tabular-nums text-kn-text">
                                  {l.account_code} · D {formatCurrency(l.debit)} / K {formatCurrency(l.credit)}
                                </p>
                              ))}
                            </div>
                          ) : (
                            <div className="grid gap-0.5 text-fs-12">
                              <p className="font-bold text-kn-text">
                                Buku Besar {(evidence.data.account || {}).code} — saldo{" "}
                                {formatCurrency(evidence.data.balance)}
                              </p>
                              {(evidence.data.lines || []).slice(0, 5).map((m, mi) => (
                                <p key={mi} className="tabular-nums text-kn-text">
                                  {formatDate(m.date)} · {m.number || m.source_type || ""} ·
                                  D {formatCurrency(m.debit)} / K {formatCurrency(m.credit)}
                                </p>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      )}
      {/* Riwayat true-up (lanjutan INV-GL-DRIFT 2026-06) — alasan yang diketik di
          pop-up sekarang tersimpan di jurnalnya, jadi bisa dibaca di sini. */}
      <div className="mt-4" data-testid="recon-history">
        <h4 className="mb-1 text-fs-14 font-bold text-kn-text">
          Penyamaan terakhir ({history.length} jurnal){selectedEntity && selectedEntity !== "all" ? `, ${entityName(selectedEntity)}` : ", semua PT"}
        </h4>
        <ResponsiveTable testId="recon-history" rows={history} rowKey="id" rowTestId={(j) => `recon-history-${j.id}`}
          empty="Belum ada penyamaan saldo persediaan pada buku ini."
          columns={[
            { key: "number", header: "Nomor", mobile: "title", render: (j) => <b>{j.number}</b> },
            { key: "date", header: "Tanggal", mobile: "subtitle", render: (j) => formatDate(j.date) },
            ...((!selectedEntity || selectedEntity === "all") ? [{ key: "entity_id", header: "PT", mobile: "field",
              render: (j) => (j.entity_id ? <span data-testid={`recon-history-entity-${j.id}`}>{entityName(j.entity_id)}</span> : "—") }] : []),
            { key: "created_by", header: "Oleh", mobile: "field", render: (j) => j.created_by || "—" },
            { key: "reason", header: "Dasar", mobile: "field", mobileWrap: true, lebar: 420, render: (j) => (
              <span data-testid={`recon-history-reason-${j.id}`} className={j.reason ? "" : "text-kn-danger-text"} title={j.reason}>{j.reason || "tanpa dasar tercatat"}</span>) },
            { key: "total_debit", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (j) => <b>{angkaRp(j.total_debit)}</b> },
          ]} />
      </div>

      {/* PK-27 (IV-07) — roll berbiaya 0 (di gudang & sudah terkirim), di bawah riwayat true-up. */}
      <ZeroCostRollsSection refreshKey={refreshKey} />
    </div>
  );
}
