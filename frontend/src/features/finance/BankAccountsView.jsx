/**
 * BankAccountsView (EPIC7-B) — Kas & Bank: multi-akun + ledger + status rekonsiliasi (baca-saja).
 * Akses admin/manager (permission "cash"). Sumber: /api/bank-accounts (+ /ledger).
 * PK-21 (SL-10) — status rekonsiliasi per transaksi hanya dari pencocokan mutasi bank: lencana baca-saja
 * (Terekonsiliasi / Sebagian / Belum); tombol tanda manual dihapus; pemegang `cash.create` mendapat tautan ke
 * Rekonsiliasi Bank dengan rekening ini terpilih.
 * PK-16 — banner PT di atas KPI (cakupan dari kepala aplikasi; /bank-accounts tidak mengirim `scope_meta`);
 * gagal memuat → kartu & posisi buku besar dikosongkan.
 * PM-T1 — rekening punya atas nama, peruntukan, cara bayar yang dilayani, bawaan penerimaan, dan tanda tampil di
 * dokumen pelanggan (form `BankAccountForm`, buat & ubah). Perubahan yang butuh orang kedua tampil di bagian
 * "Perubahan menunggu persetujuan" (`BankAccountChangesPanel`, tombol Setujui/Tolak untuk `cash.approve`).
 * Kas & Bank 1 (Tugas 6) — tiap kartu menulis "Akun buku besar" (kode + nama sub-akun rekening, hanya-baca; server
 * `gl_account_code` + `gl_account_name`) atau penanda "PT belum memakai akun per rekening" (`akun_per_rekening_aktif`);
 * pemegang `accounting.manage` mendapat tautan ke alat pindah saldo (Kas & Bank › Akun per rekening).
 * Kas & Bank 3 (Tugas 4a) — kartu menulis jenis kas (Kas kasir / Kas kecil / Kas besar), dana tetap, dan lokasi
 * (`RekeningKasParts`); kaki kartu memuat aksi per rekening di LUAR tombol kartu: "Isi ulang" (kas kecil berdana tetap,
 * `cash.create`) membuka pop-up `IsiUlangModal` di tempat — hasilnya pemberitahuan dengan nomor Pindah Dana.
 * G4-B T4 (keputusan pemilik B5) — `KasLamaPanel` di atas daftar: kas lama tanpa rekening di PT yang punya dua rekening
 * sejenis (opname & isi ulang jenis itu tertahan) + pop-up "Tetapkan rekening" untuk pemegang `cash.configure`.
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight, Landmark, ListChecks, Loader2, Pencil, Plus, RefreshCw, X } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import EntityGatedButton from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import EntityScopeBanner from "../../components/EntityScopeBanner";
import { formatCurrency, formatDate } from "../../utils/formatters";
import DetailModal from "../../components/DetailModal";
import Button, { IconButton } from "../../components/Button";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PageTabs from "../../components/PageTabs";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import AuditHistoryPanel from "../../components/AuditHistoryPanel";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityShortById } from "../../utils/entityLabel";
import { usePaymentMethods } from "../../config/paymentMethods";
import BankAccountForm from "./BankAccountForm";
import BankAccountChangesPanel from "./BankAccountChangesPanel";
import KasLamaPanel from "./KasLamaPanel";
// Kas & Bank 3 — kaki kartu `RekeningKartuAksi` memuat Isi ulang (4a) DAN Opname (4b, `cashcount/OpnameKartuAksi`).
import { pakaiDanaTetap } from "./jenisKas";
import { JenisKasPill, RekeningKartuAksi, RekeningKasInfo, tampilJenisKas } from "./RekeningKasParts";
import IsiUlangModal from "../pettycash/IsiUlangModal";
import { statusPindahDana } from "./fundtransfer/fundTransferShared";
import { Angka, KakiTotal, useHalaman } from "./tabelUang";

const JENIS = [{ key: "", label: "Semua jenis" }, { key: "bank", label: "Bank" }, { key: "cash", label: "Kas" }, { key: "belum", label: "Ada mutasi belum dicocokkan" }];
const tanpaPt = (a) => ["all", "", null, undefined].includes(a.entity_id);
const nomorBank = (a) => (a.account_type === "bank" ? [a.bank_name || "Bank", a.account_number].filter(Boolean).join(" · ") : "");
const CSV = [
  { header: "Rekening", get: (a) => a.name }, { header: "PT", get: (a) => a.pt }, { header: "Jenis", get: (a) => (a.account_type === "bank" ? "Bank" : "Kas") },
  { header: "Bank", get: (a) => a.bank_name }, { header: "Nomor rekening", get: (a) => a.account_number }, { header: "Atas nama", get: (a) => a.holder_name },
  { header: "Lokasi", get: (a) => a.location_name }, { header: "Masuk", type: "num", get: (a) => a.inflow }, { header: "Keluar", type: "num", get: (a) => a.outflow },
  { header: "Belum dicocokkan", type: "num", get: (a) => a.unreconciled_count }, { header: "Saldo", type: "num", get: (a) => a.balance },
];
const TEKS_BANTU = "Saldo tiap rekening = saldo awal ditambah mutasi yang tertaut ke rekening itu. Transaksi kas yang dicatat tanpa memilih rekening hanya terhitung di Transaksi Kas dan buku besar. Klik baris untuk melihat mutasi dan keterangan rekening.";

export default function BankAccountsView({ selectedEntity, currentUser }) {
  const canAudit = can(currentUser?.permissions, "audit", "view");
  const canConfigure = can(currentUser?.permissions, "cash", "configure");   // PK-17 — kelola rekening kas & bank
  const canMatch = can(currentUser?.permissions, "cash", "create");          // PK-21 — cocokkan mutasi bank
  const canApprove = can(currentUser?.permissions, "cash", "approve");       // PM-T1 — setujui perubahan rekening
  const canCutover = can(currentUser?.permissions, "accounting", "manage");  // Kas & Bank 1 — alat pindah saldo
  const { entities = [] } = useEntityScope() || {};
  const pm = usePaymentMethods("masuk");
  const [editing, setEditing] = useState(null);       // rekening yang sedang diubah (PM-T1)
  const [notice, setNotice] = useState("");
  const [changesKey, setChangesKey] = useState(0);
  const { go, canOpen } = useAppNav();
  const [detailTab, setDetailTab] = useState("ledger");
  const [accounts, setAccounts] = useState([]);
  const [cari, setCari] = useState("");
  const [jenis, setJenis] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [loadFailed, setLoadFailed] = useState(false);
  const [selected, setSelected] = useState(null);     // account id
  const [ledger, setLedger] = useState(null);
  const [ledgerLoading, setLedgerLoading] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [isiUlang, setIsiUlang] = useState(null);     // Kas & Bank 3 — rekening kas kecil yang sedang diisi ulang

  // Keputusan pemilik K-02 (26 Okt) — angka utama "Kas & Bank" = saldo buku besar akun kas+bank; kartu rekening =
  // rincian. Posisi buku besar dimuat terpisah: bila gagal (mis. izin), kartu rekening tetap tampil.
  const [position, setPosition] = useState(null);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const [res, pos] = await Promise.all([
        axios.get(`${API}/bank-accounts`, { params }),
        axios.get(`${API}/bank-accounts/position`, { params }).catch(() => ({ data: null })),
      ]);
      setAccounts(Array.isArray(res.data) ? res.data : []);
      setPosition(pos?.data && typeof pos.data.gl_total === "number" ? pos.data : null);
      setError("");
      setLoadFailed(false);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat akun kas/bank."));
      // PK-16 (RP-04) — saldo dari permintaan sebelumnya tidak boleh tertinggal di kartu/KPI.
      setAccounts([]);
      setPosition(null);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, [selectedEntity]);

  useEffect(() => { load(); }, [load]);

  const openLedger = useCallback(async (id, silent = false) => {
    setSelected(id);
    if (!silent) { setLedger(null); setLedgerLoading(true); setDetailTab("ledger"); }
    try {
      const res = await axios.get(`${API}/bank-accounts/${id}/ledger`);
      setLedger(res.data || null);
    } catch {
      if (!silent) setLedger(null);
    } finally {
      if (!silent) setLedgerLoading(false);
    }
  }, []);

  const closeForm = () => { setShowForm(false); setEditing(null); };
  // PM-T1 — 202 = perubahan butuh orang kedua: belum berlaku, tampil di "Perubahan menunggu persetujuan".
  const onFormSaved = async ({ pending }) => {
    const wasEdit = Boolean(editing);
    closeForm();
    setNotice(pending ? "Perubahan disimpan sebagai pengajuan dan berlaku setelah disetujui orang lain."
      : wasEdit ? "Perubahan rekening disimpan." : "Akun kas/bank ditambahkan.");
    setChangesKey((k) => k + 1);
    await load();
    if (wasEdit && selected) openLedger(selected, true);
  };

  // Kas & Bank 3 — isi ulang dana tetap tercatat (Pindah Dana bertanda isi ulang): selesai, atau menunggu orang kedua.
  const onIsiUlangSaved = async (doc) => {
    setIsiUlang(null);
    const menunggu = doc?.status === "menunggu_persetujuan";
    setNotice(`Isi ulang ${doc?.number || ""} dicatat — ${statusPindahDana(doc?.status).label.toLowerCase()}.`
      + (menunggu ? " Setujui di Kas & Bank › Pindah Dana." : ""));
    await load();
  };

  const summary = useMemo(() => {
    const total = accounts.reduce((s, a) => s + (a.balance || 0), 0);
    const bank = accounts.filter((a) => a.account_type === "bank").reduce((s, a) => s + (a.balance || 0), 0);
    const cash = accounts.filter((a) => a.account_type === "cash").reduce((s, a) => s + (a.balance || 0), 0);
    const unrec = accounts.reduce((s, a) => s + (a.unreconciled_count || 0), 0);
    return { total, bank, cash, unrec, count: accounts.length };
  }, [accounts]);

  const gap = position ? Math.round((position.gl_total - summary.total) * 100) / 100 : 0;
  // Kas & Bank 1 — satu PT dipilih: apakah PT itu sudah memakai akun buku besar per rekening (penanda + tautan alat).
  const scoped = Boolean(selectedEntity) && selectedEntity !== "all";
  const ptBelumAktif = scoped && accounts.length > 0 && accounts.some((a) => a.entity_id === selectedEntity && !a.akun_per_rekening_aktif);
  const bukaAlat = canCutover && scoped && canOpen("kas-per-rekening") ? () => go("kas-per-rekening") : null;
  const unlinked = position?.unlinked || { count: 0, net: 0 };

  // Satu baris per rekening, berurut PT (lintas PT) lalu nama. Saringan di layar: datanya sudah termuat utuh.
  const allPt = !scoped;
  const kata = cari.trim().toLowerCase();
  const rows = useMemo(() => accounts
    .filter((a) => (!jenis || (jenis === "belum" ? a.unreconciled_count > 0 : a.account_type === jenis))
      && (!kata || `${a.name || ""} ${a.bank_name || ""} ${a.account_number || ""} ${a.holder_name || ""} ${a.location_name || ""}`.toLowerCase().includes(kata)))
    .map((a) => ({ ...a, pt: entityShortById(entities, a.entity_id, "") }))
    .sort((a, b) => String(a.pt).localeCompare(String(b.pt), "id")), [accounts, entities, jenis, kata]);
  const h = useHalaman(rows, { pageSize: 25 });
  const jumlah = (list) => list.reduce((s, a) => s + (a.balance || 0), 0);
  const perPt = allPt ? [...new Set(rows.map((a) => a.pt).filter(Boolean))].map((pt) => ({ label: pt, nilai: jumlah(rows.filter((a) => a.pt === pt)) })) : [];
  const disaring = Boolean(kata || jenis);
  const akun = accounts.find((x) => x.id === selected);
  const bukaCocok = (preset) => go("bank-reconciliation", preset ? { preset } : undefined);
  const tutupRincian = () => { setSelected(null); setLedger(null); };

  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="bank-accounts-view">
      <PageHeader icon={Landmark} title={<span data-testid="bank-title">Rekening & Saldo</span>} help={TEKS_BANTU} testId="bank-header" />
      <EntityScopeBanner />
      {/* K-02 — angka utama: saldo buku besar akun kas & bank (= Dasbor Keuangan & Proyeksi Arus Kas). Saldo bank, kas, dan
          jumlah seluruh rekening ada di kaki tabel, tepat di bawah baris yang dijumlahkan. */}
      <MetricRow testId="bank-kpi" items={[
        { label: "Kas & Bank", value: <span data-testid="bank-kpi-gl-value">{position ? formatCurrency(position.gl_total) : "—"}</span>,
          hint: <span data-testid="bank-kpi-gl-sub">saldo buku besar</span>, testId: "bank-kpi-gl" },
        { label: "Mutasi belum dicocokkan", value: summary.unrec, icon: ListChecks, tone: "var(--kn-warning-text)", testId: "bank-kpi-unrec",
          hint: "klik untuk melihat rekeningnya", active: jenis === "belum", onClick: () => setJenis(jenis === "belum" ? "" : "belum") },
      ]} />
      {position && Math.abs(gap) >= 1 && (
        <p className="notice-bar warning mb-3 text-fs-13" data-testid="bank-gap-label">
          <span>Buku besar berselisih <b className="tabular-nums">{formatCurrency(gap)}</b> dari jumlah saldo rekening.
            {unlinked.count > 0
              ? <> {unlinked.count} transaksi kas belum tertaut ke rekening mana pun (bersih <b className="tabular-nums">{formatCurrency(unlinked.net)}</b>).</>
              : null}
            {" "}Sisanya, bila ada, berasal dari jurnal kas manual atau saldo awal buku besar.</span>
        </p>
      )}

      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="bank-notice" />
      <BankAccountChangesPanel entityParam={selectedEntity} canApprove={canApprove} reloadKey={changesKey}
        onDecided={async (msg) => { setNotice(msg); await load(); }} />
      {/* G4-B T4 (B5) — kas lama tanpa rekening di PT yang punya dua rekening sejenis: Finance memilih rekeningnya. */}
      <KasLamaPanel entityId={scoped ? selectedEntity : ""} canConfigure={canConfigure} reloadKey={changesKey}
        onDone={async (msg) => { setNotice(msg); setChangesKey((k) => k + 1); await load(); }} />
      <ErrorNotice message={loadFailed ? "" : error} onRetry={load} onDismiss={() => setError("")} testId="bank-error" />

      {/* Audit UI 24 Okt (060): form → FormModal standar. PM-T1 — satu form buat & ubah. */}
      <BankAccountForm open={showForm} account={editing} onClose={closeForm} onSaved={onFormSaved}
        entityId={selectedEntity && selectedEntity !== "all" ? selectedEntity : ""}
        rekeningPt={accounts.filter((x) => x.entity_id === (editing?.entity_id || selectedEntity))}
        entityLabel={entityShortById(entities, editing?.entity_id || selectedEntity, "")} />

      <ListToolbar testId="bank-toolbar" count={`${rows.length} rekening`} actions={(<>
        <IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="bank-refresh" onClick={load} />
        {canConfigure && (
          <EntityGatedButton selectedEntity={selectedEntity} what="menambah rekening" data-testid="bank-add-toggle"
            className="primary-button" onClick={() => { setEditing(null); setShowForm(true); }}>
            <Plus size={14} /> Rekening
          </EntityGatedButton>
        )}
      </>)}>
        <SearchInput testId="bank-accounts-search" placeholder="Cari nama, bank, atau nomor rekening" value={cari} onChange={setCari} />
        <FilterSelect testId="bank-type-filter" ariaLabel="Jenis rekening" value={jenis} onChange={(v) => setJenis(v || "")} options={JENIS} />
      </ListToolbar>
      {!loading && !loadFailed && (ptBelumAktif || bukaAlat) && (
        <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="bank-gl-mode">
          {ptBelumAktif ? "PT belum memakai akun per rekening: saldo kas semua rekening masih di akun kas bersama. " : ""}
          {bukaAlat && (
            <button type="button" className="link-button" data-testid="bank-gl-mode-link" onClick={bukaAlat}>
              {ptBelumAktif ? "Siapkan pindah saldo" : "Akun per rekening"}
            </button>
          )}
        </p>
      )}

      {/* PK-16 — gagal memuat: hanya galat + "Coba lagi", bukan "belum ada akun". */}
      <ResponsiveTable testId="bank-table" rows={h.pageRows} rowTestId={(a) => `bank-row-${a.id}`} loading={loading && !accounts.length}
        error={loadFailed ? error : null} onRetry={load} what="rekening" onRowClick={(a) => openLedger(a.id)}
        activeKey={selected} filtered={disaring} onReset={() => { setCari(""); setJenis(""); }} cardFields={3}
        rowClassName={(a) => (a.is_active === false ? "opacity-60" : "")}
        empty={disaring ? "Tidak ada rekening yang cocok dengan saringan ini." : canConfigure ? "Belum ada rekening. Tambahkan lewat tombol Rekening." : "Belum ada rekening."}
        columns={[
          { key: "name", header: "Rekening", mobile: "title", lebar: 220, render: (a) => (
            <span data-testid={`bank-card-${a.id}`} title={a.name}>
              <b className="font-semibold">{a.name}</b>{a.is_active === false ? " (nonaktif)" : ""}</span>) },
          allPt && { key: "pt", header: "PT", priority: 1, render: (a) => (tanpaPt(a) ? (
            // FASE E-7 (E7.4) — rekening tingkat grup sudah tidak sah lagi: ditandai terang supaya dipetakan.
            <StatusBadge status="warning" tone="warning" icon="alert" label="Belum milik PT" testId={`bank-group-flag-${a.id}`} />) : a.pt) },
          { key: "account_type", header: "Jenis", mobile: "badge", render: (a) => (a.account_type === "bank" && !tampilJenisKas(a)
            ? <StatusBadge status="bank" tone="neutral" icon="tag" label="Bank" /> : <JenisKasPill a={a} />) },
          { key: "account_number", header: "Nomor rekening", mobile: "subtitle", lebar: 200, render: (a) => nomorBank(a) || null },
          { key: "info", header: "Keterangan", lebar: 230, priority: 2, render: (a) => (a.location_id || pakaiDanaTetap(a) ? <RekeningKasInfo a={a} /> : "–") },
          { key: "unreconciled_count", header: "Belum dicocokkan", align: "right", priority: 1, render: (a) => (a.unreconciled_count > 0
            ? <span className="tabular-nums text-kn-warning-text">{a.unreconciled_count} mutasi</span> : "–") },
          { key: "balance", header: "Saldo (Rp)", align: "right", mobile: "amount", render: (a) => <Angka v={a.balance} tebal testId={`bank-balance-${a.id}`} /> },
        ]}
        /* Isi ulang (kas kecil berdana tetap) + Opname (rekening tunai): satu wadah per baris. */
        actions={(a) => <RekeningKartuAksi a={a} perms={currentUser?.permissions} onIsiUlang={setIsiUlang} />}
        footer={rows.length > 0 ? (<>
          <KakiTotal testId="bank-total" label={disaring ? `Yang tampil (${rows.length} rekening)` : "Jumlah saldo rekening"} butir={[
            ...perPt,
            { label: "Bank", nilai: jumlah(rows.filter((a) => a.account_type === "bank")), testId: "bank-kpi-bank" },
            { label: "Kas", nilai: jumlah(rows.filter((a) => a.account_type === "cash")), testId: "bank-kpi-cash" },
            { label: "Total", nilai: jumlah(rows), testId: "bank-kpi-total-value" }]} />
          <PaginationBar {...h.bar} testId="bank-pager" label="rekening" exportConfig={{ columns: CSV, ...h.unduh, filename: "rekening-kas-bank" }} />
        </>) : null} />

      {isiUlang && (
        <IsiUlangModal open accountId={isiUlang.id} accountName={isiUlang.name} onClose={() => setIsiUlang(null)}
          onSaved={onIsiUlangSaved} />
      )}

      {selected && (
        <DetailModal onClose={tutupRincian} label="Mutasi rekening bank" testId="bank-ledger-modal" framed showClose={false}>
          {/* UAT 24 Okt (audit UI tahap 2) — G1-04: kepala + tab + isi satu kartu. */}
          <LedgerPanel ledger={ledger} loading={ledgerLoading} akun={akun} caraBayar={pm} onClose={tutupRincian}
            onMatch={canMatch && canOpen("bank-reconciliation") ? () => bukaCocok({ bank_account_id: selected }) : null}
            onEdit={canConfigure && akun ? () => { setEditing(akun); setShowForm(true); } : null}
            tabs={canAudit ? (
              <PageTabs testId="bank-detail-tabs" value={detailTab} onChange={setDetailTab} tabs={[
                { key: "ledger", label: "Mutasi", testId: "bank-detail-tab-ledger" },
                { key: "history", label: "Riwayat Perubahan", testId: "bank-detail-tab-history" }]} />
            ) : null}>
            {detailTab === "history" && canAudit
              ? <AuditHistoryPanel entityType="bank_account" entityId={selected} testIdPrefix="bank-history" />
              : null}
          </LedgerPanel>
        </DetailModal>
      )}
    </div>
  );
}

/** Kas & Bank 1 (Tugas 6) — "Akun buku besar" kartu rekening (hanya-baca). PT belum aktif → penanda; akun yang sudah
 *  disiapkan (usulan pindah saldo) ditulis dengan keterangan "berlaku sesudah pindah saldo disetujui". */
export function AkunBukuBesar({ a }) {
  const kode = a?.gl_account_code || "";
  const akun = kode ? `${kode}${a.gl_account_name ? ` · ${a.gl_account_name}` : ""}` : "";
  if (a?.akun_per_rekening_aktif && akun) {
    return <p className="text-fs-12 text-kn-text-2 truncate" data-testid={`bank-gl-${a.id}`} title={akun}>Akun buku besar <b className="font-mono">{akun}</b></p>;
  }
  const teks = a?.akun_per_rekening_aktif ? "Akun buku besar belum ditautkan — kas rekening ini masih ke akun kas bersama"
    : "PT belum memakai akun per rekening";
  return (
    <p className="text-fs-12 text-kn-text-2" data-testid={`bank-gl-${a?.id}`}>
      {akun && !a?.akun_per_rekening_aktif
        ? <>Akun buku besar <b className="font-mono">{akun}</b> · berlaku sesudah pindah saldo disetujui</> : teks}
    </p>
  );
}

// PK-21 — lencana baca-saja; status diturunkan server dari angka pencocokan (`reconciled`, `reconciled_amount`).
function ReconBadge({ txn }) {
  const rec = Number(txn?.reconciled_amount || 0);
  const sebagian = !txn?.reconciled && rec > 0 && rec < Number(txn?.amount || 0);
  const [status, tone, label] = txn?.reconciled ? ["full", "success", "Terekonsiliasi"]
    : sebagian ? ["partial", "warning", `Sebagian ${formatCurrency(rec)}`] : ["none", "neutral", "Belum"];
  return (
    <span data-testid={`bank-recon-status-${txn?.id}`} data-status={status}
      title={sebagian ? `Sudah dicocokkan ${formatCurrency(rec)} dari ${formatCurrency(txn.amount)}` : undefined}>
      <StatusBadge status={status} tone={tone} icon={status === "full" ? "check" : "circle"} label={label} />
    </span>
  );
}

const Butir = ({ label, children }) => (children ? (
  <div className="min-w-0"><p className="text-fs-12 text-kn-text-2">{label}</p><div className="text-fs-14">{children}</div></div>) : null);

/** Keterangan rekening di jendela rincian: yang dulu ditulis di kartu (atas nama, bawaan penerimaan, akun buku besar, masuk/keluar). */
function KeteranganRekening({ a, pm }) {
  const bawaan = (a.default_receiving_methods || []).map(pm.labelOf).join(", ");
  return (
    <div className="mb-3 grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="bank-detail-info">
      <Butir label="Nomor rekening">{nomorBank(a)}</Butir>
      <Butir label="Atas nama">{a.holder_name && <span data-testid={`bank-holder-${a.id}`}>{a.holder_name}</span>}</Butir>
      <Butir label="Bawaan penerimaan">{bawaan && <span data-testid={`bank-default-${a.id}`}>{bawaan}</span>}</Butir>
      <Butir label="Masuk"><span className="tabular-nums">{formatCurrency(a.inflow)}</span></Butir>
      <Butir label="Keluar"><span className="tabular-nums">{formatCurrency(a.outflow)}</span></Butir>
      <Butir label="Transaksi">{a.txn_count ? `${a.txn_count} transaksi${a.unreconciled_count > 0 ? `, ${a.unreconciled_count} belum dicocokkan` : ""}` : ""}</Butir>
      <div className="col-span-2"><AkunBukuBesar a={a} /></div>
    </div>
  );
}

function LedgerPanel({ ledger, loading, akun = null, caraBayar, onClose, onMatch = null, onEdit = null, tabs = null, children = null }) {
  return (
    <div data-testid="bank-ledger">
      <div className="mb-3 flex flex-wrap items-start gap-2">
        <div className="min-w-0">
          <h2 className="text-fs-18 font-bold">{ledger?.name || akun?.name || "Rekening"}</h2>
          {ledger && <p className="text-fs-13 text-kn-text-2">Saldo <b className="tabular-nums">{formatCurrency(ledger.balance)}</b>, sudah dicocokkan <b className="tabular-nums">{formatCurrency(ledger.reconciled_balance)}</b></p>}
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2 max-sm:ml-0">
          {!children && onEdit && <Button kecil icon={Pencil} testId="bank-ledger-edit" onClick={onEdit}>Ubah rekening</Button>}
          {!children && onMatch && <Button kecil icon={ArrowRight} testId="bank-ledger-match-link" onClick={onMatch}>Cocokkan di Rekonsiliasi Bank</Button>}
          <IconButton icon={X} label="Tutup" testId="bank-ledger-close" onClick={onClose} />
        </div>
      </div>
      {tabs}
      <div>
        {children || (<>
          {akun && <KeteranganRekening a={akun} pm={caraBayar} />}
          <ResponsiveTable testId="bank-ledger-table" rows={ledger?.transactions || []} rowTestId={(t) => `bank-ledger-row-${t.id}`}
            loading={loading} what="mutasi" empty="Belum ada transaksi pada rekening ini." cardFields={3} columns={[
              { key: "txn_date", header: "Tanggal", mobile: "subtitle", render: (t) => formatDate(t.txn_date) },
              { key: "number", header: "Nomor", priority: 2 },
              { key: "description", header: "Keterangan", mobile: "title", lebar: 320 },
              { key: "masuk", header: "Masuk (Rp)", align: "right", priority: 1, render: (t) => (t.direction === "in" ? <Angka v={t.amount} nada="beres" /> : "–") },
              { key: "keluar", header: "Keluar (Rp)", align: "right", priority: 1, render: (t) => (t.direction === "out" ? <Angka v={t.amount} nada="bahaya" /> : "–") },
              { key: "running_balance", header: "Saldo (Rp)", align: "right", mobile: "amount", render: (t) => <Angka v={t.running_balance} tebal /> },
              { key: "recon", header: "Rekonsiliasi", mobile: "badge", render: (t) => <ReconBadge txn={t} /> },
            ]} />
        </>)}
      </div>
    </div>
  );
}
