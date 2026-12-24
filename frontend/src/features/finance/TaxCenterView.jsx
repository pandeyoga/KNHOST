/**
 * TaxCenterView (EPIC 7) — Pusat Pajak: PPN (SPT Masa) + PPh (configurable).
 * Akses admin/manager (permission `accounting`). ENTITY-AWARE:
 *  - PKP/non-PKP mengikuti konfigurasi entitas (business_entities.default_tax_mode).
 *    Entitas non-PKP → PPN TIDAK berlaku (rekap ditandai jelas).
 *  - PPh butir CONFIGURABLE — FASE G-0: form konfigurasinya DIHAPUS dari sini dan
 *    pindah ke Pusat Pengaturan (satu sumber kebenaran). Tab "Konfigurasi" kini
 *    hanya mengantar ke kartu setting yang tepat.
 * Sumber: GET /api/tax/summary · POST/DELETE /api/tax/pph-records.
 *
 * Fase 3 · P4 (D-20) — layar UTAMA rekap/posisi PPN. "Rincian Pajak Masukan per Pemasok" (tabel yang sama dengan
 * Faktur Masukan) → kartu tautan ke `input-tax` dengan masa pajak yang sama; angka PPN Masukan per faktur hanya di
 * satu tabel. Preset `{ tab, period }` dibaca dari tautan (mis. baris "Posisi PPN" di Faktur Masukan).
 * L-03: pop-up Rekam DPP PPh (`fixed inset-0`) → FormModal.
 * PK-40 (SL-13, FY-16): lencana masa "Sudah/Belum dilaporkan" + tombol Tandai Sudah Dilaporkan / Buka Masa Pajak
 * (`GET/POST /api/tax/periods…`, izin `accounting.manage`, satu PT); kartu PPN menampilkan angka buku besar + selisih;
 * baris PPh 21 = dasar bruto kena pajak + beda dengan buku besar.
 * G1-B (TAX-S, 14-RB-04): tab ketiga "Setor pajak" (`features/finance/tax/TaxRemittancePanel.jsx`, izin
 * `tax_remittance.view`) memakai masa yang sama dengan pemilih masa di kepala. Tab tampil menurut izinnya; tanpa
 * `accounting.view` rekap `/tax/summary` tidak dibaca dan pilihan masa = 13 bulan terakhir.
 * G7-L5: satu bilah (masa, PT, keadaan masa, aturan pajak) untuk semua tab; peringatan selisih dengan buku besar tampil utuh
 * dan sama di ketiga tab (`PeringatanSelisih`). Kartu "Konfigurasi Pajak" jadi menu "Aturan pajak".
 */
import { apiErrorText } from "../../utils/apiError";
import MoneyInput from "../../components/MoneyInput";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import { PageHeader } from "../../components/ListPageParts";
import { openConfig } from "../settings/config/configDeepLink";
import { useCallback, useEffect, useState } from "react";
import {
  Receipt, Wallet, TrendingUp, TrendingDown, Plus, Trash2, AlertTriangle, ScrollText, FileText, CheckCircle2, Clock, HandCoins,
} from "lucide-react";
import TaxRemittancePanel from "./tax/TaxRemittancePanel";
import { recentMonths } from "../hr/payrollUtils";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import axios, { API } from "../../services/apiClient";
import { formatCurrency } from "../../utils/formatters";
import { can } from "../../config/roles";
import FormModal from "../../components/FormModal";
import LinkCard from "../../components/LinkCard";
import useViewPreset from "../../hooks/useViewPreset";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyDelete, moneyPost } from "../../utils/moneyRequest";
import { confirmMoney, rupiahText } from "../../utils/moneyConfirm";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import { askConfirm, askReason } from "../../services/confirmService";
import { formatDate, todayWib } from "../../utils/formatters";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
function fmtPeriod(p) {
  if (!p || p.length !== 7) return p || "—";
  const [y, m] = p.split("-");
  return `${MONTHS[(parseInt(m, 10) || 1) - 1]} ${y}`;
}
/** Aturan pajak di Pengaturan — tiap butir membuka kartu pengaturannya. */
const ATURAN_PAJAK = [
  ["tax.ppn_rate", "Tarif PPN"], ["tax.ppn_mode", "Cara hitung PPN"], ["tax.dpp_nilai_lain", "DPP nilai lain 11/12"],
  ["tax.efaktur_enabled", "Terbitkan e-Faktur"], ["tax.pph_items", "Daftar butir PPh"], ["tax.setor_pajak_jenis", "Jenis setor pajak"],
  ["tax.setor_pajak_kata_kas_manual", "Kata setor pajak yang ditolak di kas manual"],
];
const BASIS_LABEL = { payroll: "Otomatis dari gaji", omzet: "Otomatis dari omzet", manual: "Manual" };
const persen = (n) => `${String(n).replace(".", ",")}%`;
/** SSOT-13 — tarif butir manual = tarif saat dasarnya dicatat (bisa lebih dari satu); belum ada catatan = tarif sekarang. */
const tarifPph = (it) => (it.basis === "payroll" ? "Tarif efektif" : it.tarif_rekaman?.length ? it.tarif_rekaman.map(persen).join(" dan ") : persen(it.rate));
const BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
  "November", "Desember"];
/** PK-40 — "2026-10" → "Oktober 2026" (teks konfirmasi). */
function fullPeriod(p) {
  if (!p || p.length !== 7) return p || "—";
  return `${BULAN[(parseInt(p.slice(5), 10) || 1) - 1]} ${p.slice(0, 4)}`;
}

// G1-B (TAX-S) — tab ketiga "Setor pajak" (dokumen setor PPN/PPh 23/PPh 4(2); izin `tax_remittance.view`). Tab PPN & PPh
// membaca rekap `/tax/summary` (izin `accounting.view`); tab tampil menurut izinnya masing-masing.
const TABS = [
  { key: "ppn", label: "PPN (SPT Masa)", icon: Receipt, izin: ["accounting", "view"] },
  { key: "pph", label: "PPh", icon: ScrollText, izin: ["accounting", "view"] },
  { key: "setor", label: "Setor pajak", icon: HandCoins, izin: ["tax_remittance", "view"] },
];

export default function TaxCenterView({ currentUser, selectedEntity }) {
  // G1-B — tab menurut izin; pemegang izin setor pajak saja (tanpa `accounting.view`) langsung ke tab Setor pajak.
  // Tanpa izin keduanya: tab PPN & PPh seperti sebelum unit ini (server yang menolak, pesannya tampil).
  const berizin = TABS.filter((t) => can(currentUser?.permissions, t.izin[0], t.izin[1]));
  const tabs = berizin.length ? berizin : TABS.filter((t) => t.izin[0] === "accounting");
  const canSummary = tabs.some((t) => t.izin[0] === "accounting");
  const preset = useViewPreset("cs-pajak", (p) => {
    if (tabs.some((t) => t.key === p.tab)) setTab(p.tab);
    if (p.period) setPeriod(p.period);
  });
  const [tab, setTab] = useState(() => (tabs.some((t) => t.key === preset?.tab) ? preset.tab : (tabs[0]?.key || "ppn")));
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [period, setPeriod] = useState(() => preset?.period || "");
  const [recordFor, setRecordFor] = useState(null); // pph item cfg → open modal
  // PK-40 — keadaan masa pajak (dilaporkan/terkunci) per masa untuk PT terpilih.
  const [masa, setMasa] = useState([]);
  const [lockBusy, setLockBusy] = useState(false);
  const [lockErr, setLockErr] = useState("");

  const canManage = can(currentUser?.permissions, "accounting", "manage");   // Sisir gerbang peran (2026-10-20) — POST/DELETE /tax/pph-records
  const entSpecific = selectedEntity && selectedEntity !== "all";

  const load = useCallback(async (p) => {
    if (!canSummary) {   // G1-B — tanpa `accounting.view` rekap tidak dibaca; masa bawaan = bulan lalu (masa setor)
      if (!p) setPeriod(recentMonths(2)[1]);
      setLoading(false);
      return;
    }
    setLoading(true);
    const ent = entSpecific ? selectedEntity : "all";
    try {
      const r = await axios.get(`${API}/tax/summary`, { params: { entity_id: ent, ...(p ? { period: p } : {}) } });
      setData(r.data || null);
      if (!p && r.data?.period) setPeriod(r.data.period);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data pajak."));
    } finally {
      setLoading(false);
    }
  }, [selectedEntity, entSpecific, canSummary]);

  useEffect(() => { load(period); }, [period, selectedEntity]); // eslint-disable-line react-hooks/exhaustive-deps

  const loadMasa = useCallback(async () => {
    if (!canSummary) { setMasa([]); return; }
    try {
      const r = await axios.get(`${API}/tax/periods`, { params: { entity_id: entSpecific ? selectedEntity : "all" } });
      setMasa(Array.isArray(r.data) ? r.data : []);
    } catch { setMasa([]); }
  }, [selectedEntity, entSpecific, canSummary]);
  useEffect(() => { loadMasa(); }, [loadMasa]);

  const ent = data?.entity || {};
  const cfg = data?.config || {};
  const isPkp = !!cfg.is_pkp;
  const ppn = data?.ppn || {};
  const pph = data?.pph || {};
  // G1-B — tanpa rekap (hanya izin setor pajak) pilihan masa = 13 bulan terakhir.
  const periodOpts = (canSummary ? (data?.periods || []) : recentMonths(13)).map((p) => ({ value: p, label: fmtPeriod(p) }));
  // Masa dari tautan yang belum ada di daftar server tetap bisa dipilih (tidak tampil kosong).
  if (period && !periodOpts.some((o) => o.value === period)) periodOpts.unshift({ value: period, label: fmtPeriod(period) });
  const lockInfo = masa.find((m) => m.period === period) || null;
  const masaBerakhir = !!period && period < todayWib().slice(0, 7);

  // PK-40 — konfirmasi menyebut masa, PT, dan angka rekap yang akan dipotret (02_STANDAR §3.4 N5).
  const tandaiDilaporkan = async () => {
    const kel = ppn?.keluaran?.ppn || 0;
    const mas = ppn?.masukan?.ppn || 0;
    const net = ppn?.net_ppn || 0;
    const posisi = net < 0 ? "lebih bayar" : "kurang bayar";
    const ok = await askConfirm({
      title: "Tandai Sudah Dilaporkan", testId: "tax-lock-confirm", confirmLabel: "Tandai Sudah Dilaporkan",
      message: `Tandai masa ${fullPeriod(period)} ${ent.name || ""} sudah dilaporkan? PPN keluaran ${rupiahText(kel)}, `
        + `PPN masukan ${rupiahText(mas)}, ${posisi} ${rupiahText(Math.abs(net))}. Sesudah ini faktur dan rekaman PPh `
        + "masa ini tidak bisa diubah.",
    });
    if (!ok) return;
    setLockBusy(true); setLockErr("");
    try {
      await axios.post(`${API}/tax/periods/${period}/lock`, { entity_id: selectedEntity, note: "" });
      await loadMasa();
    } catch (e) { setLockErr(apiErrorText(e, "Gagal menandai masa pajak.")); } finally { setLockBusy(false); }
  };
  const bukaMasa = async () => {
    const alasan = await askReason({
      title: "Buka Masa Pajak", testId: "tax-unlock-confirm", confirmLabel: "Buka Masa Pajak", danger: true,
      reasonLabel: "Alasan membuka masa pajak",
      message: `Masa ${fullPeriod(period)} ${ent.name || ""} dibuka lagi: faktur dan rekaman PPh masa ini bisa diubah `
        + "sampai ditandai dilaporkan lagi.",
    });
    if (alasan === null) return;
    setLockBusy(true); setLockErr("");
    try {
      await axios.post(`${API}/tax/periods/${period}/unlock`, { entity_id: selectedEntity, reason: alasan });
      await loadMasa();
    } catch (e) { setLockErr(apiErrorText(e, "Gagal membuka masa pajak.")); } finally { setLockBusy(false); }
  };

  return (
    <div data-testid="tax-center-view">
      <PageHeader title="Pajak (PPN & PPh)" testId="tax-center-title"
        help="Rekap PPN dan PPh satu masa pajak, dibandingkan dengan buku besar, lalu disetor. Tarif dan jenis pajak diatur di Pengaturan (menu Aturan pajak)." />
      <PageTabs testId="tax-tabs" tabTestId={(k) => `tax-tab-${k}`} value={tab} onChange={setTab} ariaLabel="Bagian pajak" tabs={tabs} />
      <ListToolbar testId="tax-masa-bar" actions={canManage && (
        <>
          <RowMenu teks="Aturan pajak" label="Aturan pajak di Pengaturan" testId="tax-config-redirect"
            items={ATURAN_PAJAK.map(([key, label]) => ({ key, label, onClick: () => openConfig({ key, group: "pajak" }), testId: `tax-config-redirect-key-${key}` }))} />
          <MasaActions info={lockInfo} entSpecific={entSpecific} masaBerakhir={masaBerakhir} period={period}
            busy={lockBusy} onLock={tandaiDilaporkan} onUnlock={bukaMasa} />
        </>
      )}>
        <KNSelect data-testid="tax-center-period" value={period} onValueChange={setPeriod} aria-label="Masa pajak"
          options={periodOpts} className="field !w-auto min-w-[130px]" placeholder="Masa pajak" />
        <MasaBadge info={lockInfo} />
        <EntityBadge entity={ent} isPkp={isPkp} />
      </ListToolbar>

      <ErrorNotice message={error} onRetry={() => load(period)} onDismiss={() => setError("")} testId="tax-center-error" />
      <ErrorNotice message={lockErr} onDismiss={() => setLockErr("")} testId="tax-lock-error" />

      {loading ? (
        <EmptyState kind="loading" what="data pajak" testId="tax-center-loading" />
      ) : (
        <>
          <PeringatanSelisih ppn={isPkp ? ppn : null} pph={pph} />
          {tab === "ppn" && <PpnTab ppn={ppn} isPkp={isPkp} entity={ent} period={period} />}
          {tab === "pph" && (
            <PphTab pph={pph} entSpecific={entSpecific} canManage={canManage}
              onRecord={(item) => setRecordFor(item)} onReload={() => load(period)}
              entityId={selectedEntity} period={period} />
          )}
          {tab === "setor" && <TaxRemittancePanel period={period} />}
        </>
      )}

      {recordFor && (
        <PphRecordModal item={recordFor} entityId={selectedEntity} period={period}
          onClose={() => setRecordFor(null)} onSaved={() => { setRecordFor(null); load(period); }} />
      )}
    </div>
  );
}

/** Beda rekap pajak dengan buku besar — satu peringatan, utuh, sama di semua tab. Tidak tampil bila tidak ada beda. */
function PeringatanSelisih({ ppn, pph }) {
  const { canOpen, go } = useAppNav() || {};
  const baris = [
    ppn && { key: "keluaran", label: "PPN keluaran", rekap: ppn.keluaran?.ppn, gl: ppn.keluaran?.gl_ppn, selisih: ppn.keluaran?.selisih, rekapLabel: "faktur" },
    ppn && { key: "masukan", label: "PPN masukan", rekap: ppn.masukan?.ppn, gl: ppn.masukan?.gl_ppn, selisih: ppn.masukan?.selisih, rekapLabel: "faktur" },
    ...(pph?.items || []).map((it) => ({ key: it.code, label: it.name, rekap: it.amount, gl: it.gl_amount, selisih: it.selisih, rekapLabel: "rekap" })),
  ].filter((b) => b && Math.abs(Number(b.selisih || 0)) >= 0.01);
  if (!baris.length) return null;
  return (
    <div className="notice-bar warning mb-3 !items-start" data-testid="tax-selisih">
      <AlertTriangle size={16} className="mt-0.5" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <b>Belum cocok dengan buku besar.</b> {ppn?.selisih_note}
        <ul className="mt-1 space-y-0.5">
          {baris.map((b) => (
            <li key={b.key} data-testid={`tax-selisih-${b.key}`} className="tabular-nums">
              {b.label}: {b.rekapLabel} {formatCurrency(b.rekap)}{b.gl === undefined ? "" : `, buku besar ${formatCurrency(b.gl)}`}, <b>selisih {formatCurrency(b.selisih)}</b>
            </li>
          ))}
        </ul>
      </div>
      {ppn && canOpen?.("tax-output-recon") && (
        <Button kecil className="!ml-auto shrink-0" onClick={() => go("tax-output-recon")} testId="tax-selisih-cocokkan">Cari sebabnya</Button>
      )}
    </div>
  );
}

/* PK-40 — lencana keadaan masa pajak (sudah/belum ditandai dilaporkan). */
function MasaBadge({ info }) {
  const locked = !!info?.locked;
  const hint = locked && info?.reported_by ? `oleh ${info.reported_by}, ${formatDate(info.reported_at)}` : undefined;
  return (
    <span data-testid="tax-masa-badge" title={hint}
      className={`status-pill inline-flex items-center gap-1 ${locked ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-neutral-soft text-kn-text-2"}`}>
      {/* KN_37 §1.3 — status = ikon + teks + warna, tidak pernah warna saja. */}
      {locked ? <CheckCircle2 size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
      {locked ? "Sudah dilaporkan" : "Belum dilaporkan"}
    </span>
  );
}

/* PK-40 — Tandai Sudah Dilaporkan / Buka Masa Pajak (pemegang `accounting.manage`, satu PT). */
function MasaActions({ info, entSpecific, masaBerakhir, period, busy, onLock, onUnlock }) {
  if (entSpecific && info?.locked) {
    return (
      <button type="button" data-testid="tax-unlock-btn" className="secondary-button"
        disabled={busy} onClick={onUnlock}>Buka Masa Pajak</button>
    );
  }
  const hint = !entSpecific ? "Pilih satu PT untuk menandai masa pajak"
    : !masaBerakhir ? `Masa ${fmtPeriod(period)} belum berakhir` : undefined;
  // Alasan tombol mati ditulis di samping tombol (bukan hanya tooltip): tooltip tidak terbaca di layar sentuh dan
  // tombol mati tanpa keterangan membuat pengguna menebak (cek visual 14 Nov).
  return (
    <>
      {hint ? <span className="text-fs-12 text-kn-text-2" data-testid="tax-lock-hint">{hint}</span> : null}
      <button type="button" data-testid="tax-lock-btn" className="primary-button"
        disabled={busy || !!hint} title={hint} onClick={onLock}>Tandai Sudah Dilaporkan</button>
    </>
  );
}

function EntityBadge({ entity, isPkp }) {
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-1.5 text-fs-13 text-kn-text-2" data-testid="tax-entity-badge">
      <b className="text-kn-text">{entity?.name || "Semua PT"}</b>
      <span data-testid="tax-pkp-badge">{isPkp ? "PKP" : "Bukan PKP"}</span>
      {entity?.npwp ? <span className="tabular-nums">· NPWP {entity.npwp}</span> : null}
    </span>
  );
}

/* ─────────────────────────── PPN Tab ─────────────────────────── */
function PpnTab({ ppn, isPkp, entity, period }) {
  const keluaran = ppn?.keluaran || {};
  const masukan = ppn?.masukan || {};
  const net = ppn?.net_ppn || 0;
  const bySupplier = ppn?.masukan_by_supplier || [];

  if (!isPkp) {
    return (
      <EmptyState testId="tax-ppn-nonpkp" title={`${entity?.name || "PT ini"} bukan PKP.`}
        text="PT ini tidak memungut PPN dan tidak menerbitkan faktur pajak. Statusnya diubah di data PT bila sudah dikukuhkan PKP." />
    );
  }

  return (
    <div data-testid="tax-ppn-tab">
      <div className="mb-3"><MetricRow testId="tax-kpi" items={[
        { label: "PPN keluaran", value: formatCurrency(keluaran.ppn), icon: TrendingUp, testId: "tax-kpi-keluaran",
          hint: `${keluaran.count || 0} faktur` },
        { label: "PPN masukan", value: formatCurrency(masukan.ppn), icon: TrendingDown, testId: "tax-kpi-masukan",
          hint: `${masukan.count || 0} faktur` },
        { label: ppn?.position_label || "PPN nihil", value: formatCurrency(Math.abs(net)), icon: Wallet, testId: "tax-kpi-net",
          hint: "PPN keluaran dikurangi PPN masukan" },
      ]} /></div>
      <p className="text-fs-13 text-kn-text-2" data-testid="tax-ppn-ket">Angka di atas dari faktur pajak masa ini. Tab Setor pajak memakai saldo akun hutang PPN di buku besar, jadi angkanya bisa berbeda.</p>
      <div className="mt-3">
        <ResponsiveTable testId="tax-ppn-table" rowKey="key" cardFields={5}
          rows={[
            { key: "keluaran", label: "PPN keluaran", ...keluaran },
            { key: "masukan", label: "PPN masukan", ...masukan },
          ]}
          columns={[
            { key: "label", header: `Masa ${fmtPeriod(period)}`, mobile: "title", render: (r) => <b>{r.label}</b> },
            { key: "count", header: "Faktur", align: "right", render: (r) => String(r.count || 0) },
            { key: "dpp", header: "DPP", align: "right", render: (r) => formatCurrency(r.dpp) },
            { key: "ppn", header: "PPN menurut faktur", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.ppn)}</b> },
            { key: "gl_ppn", header: "PPN menurut buku besar", align: "right",
              render: (r) => (r.gl_ppn === undefined ? "—" : <span data-testid={`tax-kpi-${r.key}-gl`}>{formatCurrency(r.gl_ppn)}</span>) },
            { key: "selisih", header: "Selisih", align: "right",
              render: (r) => (Math.abs(Number(r.selisih || 0)) >= 0.01
                ? <b className="text-kn-warning-text" title={ppn?.selisih_note} data-testid={`tax-kpi-${r.key}-gl-selisih`}>{formatCurrency(r.selisih)}</b> : formatCurrency(0)) },
          ]} />
      </div>
      {/* D-20 — rincian per pemasok/faktur hanya di Faktur Masukan (masa pajak sama). */}
      <div className="mt-3">
        <LinkCard testId="tax-masukan-link" icon={FileText} view="input-tax" preset={{ period }}
          what={`Rincian Pajak Masukan ${fmtPeriod(period)}`} where="Pajak › Faktur Masukan" label="Lihat faktur"
          count={bySupplier.length ? `${bySupplier.length} pemasok` : undefined}
          summary={bySupplier.length ? `${masukan.count || 0} faktur` : "Belum ada faktur pajak masukan pada masa ini"} />
      </div>
    </div>
  );
}

/* ─────────────────────────── PPh Tab ─────────────────────────── */
const sumberPph = (it) => String(it.source || "").replace(/(\d+) payroll run \(PPh21 aktual\/TER\)/, "$1 proses gaji terjurnal (tarif efektif)");

function PphTab({ pph, entSpecific, canManage, onRecord, entityId, period, onReload }) {
  const items = pph?.items || [];
  const columns = [
    { key: "name", header: "Butir PPh", mobile: "title", lebar: 320, render: (it) => <b title={sumberPph(it)}>{it.name}</b> },
    { key: "basis", header: "Asal angka", mobile: "subtitle",
      render: (it) => <span data-testid={`tax-pph-basis-${it.code}`}>{BASIS_LABEL[it.basis] || it.basis}{it.basis === "payroll" ? ", bruto kena pajak" : ""}</span> },
    { key: "rate", header: "Tarif", align: "right", render: tarifPph },
    { key: "dpp", header: "Dasar", align: "right",
      render: (it) => formatCurrency(it.dpp) },
    { key: "amount", header: "PPh terutang", align: "right", mobile: "amount", render: (it) => <b>{formatCurrency(it.amount)}</b> },
    { key: "selisih", header: "Beda dengan buku besar", align: "right",
      render: (it) => (Math.abs(Number(it.selisih || 0)) >= 0.01
        ? <b className="text-kn-warning-text" data-testid={`tax-pph-gl-${it.code}`}>{formatCurrency(it.selisih)}</b> : "—") },
  ];
  return (
    <div data-testid="tax-pph-tab" className="space-y-3">
      <ResponsiveTable testId="tax-pph-table" rows={items} rowKey="code" rowTestId={(it) => `tax-pph-row-${it.code}`} columns={columns}
        empty={<EmptyState testId="tax-pph-empty" title="Belum ada butir PPh yang dipakai." text="Butir PPh dinyalakan dari menu Aturan pajak di atas." />}
        actions={canManage ? (it) => (it.editable ? (
          <Button kecil icon={Plus} disabled={!entSpecific} onClick={() => onRecord(it)} testId={`tax-pph-record-${it.code}`}
            title={entSpecific ? "Catat dasar pajaknya" : "Pilih satu PT dulu (kanan atas)"}>Catat dasar</Button>
        ) : null) : undefined}
        footer={items.length > 0 && (
          <div className="flex items-center justify-between gap-3 px-3 py-2 text-fs-13">
            <span className="text-kn-text-2">PPh 21 diambil dari proses gaji yang sudah terjurnal; butir manual dicatat dasarnya.</span>
            <span className="whitespace-nowrap">Total PPh <b className="tabular-nums" data-testid="tax-pph-total">{formatCurrency(pph?.total)}</b></span>
          </div>
        )} />
      {pph?.dibekukan && (
        <p className="text-fs-13 text-kn-text-2" data-testid="tax-pph-beku">
          Masa ini sudah ditandai dilaporkan, jadi angka PPh-nya tetap seperti saat dilaporkan.
          {pph.hitungan_kini != null && ` Dihitung lagi dengan data dan aturan sekarang hasilnya ${rupiahText(pph.hitungan_kini)}. Buka masa ini bila laporannya perlu dibetulkan.`}
        </p>
      )}
      {items.filter((it) => it.keterangan).map((it) => (
        <p key={it.code} className="text-fs-13 text-kn-text-2" data-testid={`tax-pph-ket-${it.code}`}><b>{it.name}:</b> {it.keterangan}</p>
      ))}
      {!entSpecific && (
        <p className="text-fs-13 text-kn-warning-text" data-testid="tax-pph-allhint">Pilih satu PT dulu (kanan atas) untuk mencatat dasar PPh.</p>
      )}
      <ManualRecordsList entityId={entityId} period={period} canManage={canManage} entSpecific={entSpecific} onReload={onReload} />
    </div>
  );
}

function ManualRecordsList({ entityId, period, canManage, entSpecific, onReload }) {
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(false);
  const [delErr, setDelErr] = useState("");
  const { entities } = useEntityScope();
  // PK-12 — hapus rekaman PPh ber-Idempotency-Key.
  const delIntent = useIntentKey("pphd");
  const entSpec = entSpecific;
  const fetchRows = useCallback(async () => {
    if (!entSpec || !period) { setRows([]); return; }
    try {
      const r = await axios.get(`${API}/tax/pph-records`, { params: { entity_id: entityId, period } });
      setRows(r.data || []);
    } catch { setRows([]); }
  }, [entityId, period, entSpec]);
  useEffect(() => { fetchRows(); }, [fetchRows]);

  // PK-13 (FY-17) — hapus rekaman bertanya dulu (PPh terhitung & PT); galat hapus DITAMPILKAN, tidak ditelan.
  const del = async (r) => {
    const ok = await confirmMoney({
      title: `Hapus rekaman ${r.name}?`,
      effect: `Rekaman DPP masa ${fmtPeriod(period)} dihapus dari rekap pajak.`,
      amount: r.amount, entityId, entities,
      confirmLabel: "Hapus Rekaman", danger: true, testId: "pph-delete-confirm",
    });
    if (!ok) return;
    setBusy(true); setDelErr("");
    try {
      await delIntent.send({ id: r.id, aksi: "delete" }, (k) => moneyDelete(`${API}/tax/pph-records/${r.id}`, k));
      await fetchRows(); onReload && onReload();
    }
    catch (e) { setDelErr(apiErrorText(e, "Gagal menghapus rekaman PPh.")); } finally { setBusy(false); }
  };

  if (!entSpec || rows.length === 0) return null;
  return (
    <section data-testid="tax-pph-records">
      <h3 className="mb-1.5 text-fs-14 font-bold">Dasar PPh yang dicatat manual, masa {fmtPeriod(period)}</h3>
      <ErrorNotice message={delErr} onDismiss={() => setDelErr("")} testId="tax-pph-rec-error" />
      <ResponsiveTable testId="tax-pph-rec-table" rows={rows} rowTestId={(r) => `tax-pph-rec-${r.id}`}
        columns={[
          { key: "name", header: "Butir PPh", mobile: "title" },
          { key: "note", header: "Keterangan", mobile: "subtitle" },
          { key: "dpp", header: "Dasar", align: "right", render: (r) => formatCurrency(r.dpp) },
          { key: "rate", header: "Tarif", align: "right", render: (r) => persen(r.rate) },
          { key: "amount", header: "PPh", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.amount)}</b> },
        ]}
        actions={canManage ? (r) => (
          <Button kecil icon={Trash2} disabled={busy} onClick={() => del(r)} testId={`tax-pph-rec-del-${r.id}`}>Hapus</Button>
        ) : undefined} />
    </section>
  );
}

function PphRecordModal({ item, entityId, period, onClose, onSaved }) {
  const [dpp, setDpp] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  // PK-12 — rekam PPh ber-Idempotency-Key (kirim ulang isi sama tidak membuat rekaman kedua).
  const intent = useIntentKey("pph");
  const amount = (parseFloat(dpp) || 0) * (item.rate || 0) / 100;

  const save = async () => {
    setSaving(true); setErr("");
    try {
      const body = {
        entity_id: entityId, period, code: item.code, name: item.name,
        rate: item.rate, dpp: parseFloat(dpp) || 0, note,
      };
      await intent.send(body, (k) => moneyPost(`${API}/tax/pph-records`, body, k));
      onSaved();
    } catch (e) {
      setErr(apiErrorText(e, "Gagal menyimpan rekaman."));
    } finally { setSaving(false); }
  };

  // Fase 3 · P4 (L-03) — `div fixed inset-0` buatan sendiri → FormModal baku (Esc/klik latar lewat cangkang).
  return (
    <FormModal open onClose={onClose} size="sm" icon={Plus} testId="tax-pph-modal"
      title={`Catat dasar ${item.name}`} subtitle={`Masa ${fmtPeriod(period)}, tarif ${persen(item.rate)}`}
      onSubmit={save} submitLabel={saving ? "Menyimpan…" : "Simpan"} submitTestId="tax-pph-modal-save"
      busy={saving} submitDisabled={!(parseFloat(dpp) > 0)} error={err}>
      <div className="grid gap-3">
        <label className="grid gap-1">
          <span className="field-label">Dasar pengenaan pajak (DPP)</span>
          <MoneyInput testId="tax-pph-modal-dpp" className="field" value={dpp} placeholder="mis. 10000000" onChange={(v) => setDpp(v)} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Keterangan (boleh kosong)</span>
          <input data-testid="tax-pph-modal-note" className="field" placeholder="mis. Sewa gudang" value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        <div className="flex items-center justify-between rounded-md bg-kn-action-soft px-3 py-2 text-fs-13">
          <span className="text-kn-text-2">PPh terutang</span>
          <b className="tabular-nums text-kn-action" data-testid="tax-pph-modal-amount">{formatCurrency(amount)}</b>
        </div>
      </div>
    </FormModal>
  );
}
