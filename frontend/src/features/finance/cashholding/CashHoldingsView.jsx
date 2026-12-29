/**
 * CashHoldingsView — PM-T4 (PM-06, K-36) · Keuangan › Kas & Bank › Titipan Sales.
 *
 * Tunai yang diterima sales di lapangan (bila PT memilih `pembayaran.sales_terima_tunai = titipan`) tercatat sebagai
 * titipan di tangan sales sampai setorannya diterima di sini.
 *
 * G7-L4 — satu daftar (dulu dua tabel yang menampilkan uang sales yang sama dua kali): baris SETORAN yang menunggu diterima,
 * lalu baris per orang untuk titipan yang BELUM diajukan setorannya (`belum_diajukan` server). Klik baris = rincian orang
 * itu: setorannya yang menunggu dan kwitansi titipannya. Sumbernya tetap dua:
 *   · "Setoran menunggu diterima" — GET /api/cash-deposits (bawaan `diajukan`); tombol **Terima setoran** (pop-up
 *     "Masuk ke rekening" + konfirmasi yang menyebut nominal, PT, rekening, dan penyetor — `02` N5) dan **Tolak**
 *     (alasan wajib). POST /api/cash-deposits/{id}/receive | /reject (`cash_holding.approve`), kunci idempotensi `02` N4.
 *   · "Titipan belum disetor" — GET /api/cash-holdings (ringkasan `holders` per orang + rincian berhalaman), saringan
 *     "Lewat tenggat" dan kotak cari.
 * Mode "Semua PT": tombol mati dengan alasan tertulis di sampingnya. Memuat / galat / kosong dibedakan (`02` L4).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { HandCoins, Loader2, RefreshCw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import BatalkanUang from "../../../components/BatalkanUang";   // PP-41
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import DocLink from "../../documents/preview/DocLink";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import FormModal from "../../../components/FormModal";
import OkNotice from "../../../components/OkNotice";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../../components/ListPageParts";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason, cashAccountLabel } from "../../../components/CashAccountField";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate, sumMoney } from "../../../utils/formatters";
import { entityShortById } from "../../../utils/entityLabel";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import { canCurrent } from "../../../config/roles";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { Angka, useHalaman } from "../tabelUang";
import {
  OVERDUE_LOOK, TEKS_SEMUA_PT, TEKS_SETORAN_SENDIRI, TEKS_TANPA_IZIN_TERIMA, ageText, cashHoldingStatus,
} from "./cashHoldingShared";
import StatusBadge from "../../../components/StatusBadge";

const PAGE_SIZE = 20;
const SETORAN_SEKALI = 200;   // setoran menunggu diterima dimuat sekaligus; jumlahnya dari server
const TEKS_BANTU = "Uang tunai yang diterima sales di lapangan dicatat sebagai titipan sampai disetor. Terima setoran sesudah uangnya "
  + "dihitung: kas masuk ke rekening yang dipilih dan titipan penyetor berkurang.";
const TAHAP = [{ key: "", label: "Semua" }, { key: "setoran", label: "Setoran menunggu diterima" },
  { key: "dipegang", label: "Belum disetor" }, { key: "lewat", label: "Lewat tenggat" }];
const CSV = [
  { header: "Nomor", get: (r) => r.nomor }, { header: "Sales", get: (r) => r.nama }, { header: "Status", get: (r) => (r.jenis === "setoran" ? "Setoran menunggu diterima" : "Belum disetor") },
  { header: "Sejak", type: "date", get: (r) => r.sejak }, { header: "Jumlah", type: "num", get: (r) => r.jumlah }, { header: "Catatan", get: (r) => r.catatan },
];

function StatusPill({ status, testId }) {
  const st = cashHoldingStatus(status);
  return <StatusBadge testId={testId} tone={st.tone} icon={st.ikon} label={st.label} />;
}

function OverduePill({ testId }) {
  return <StatusBadge testId={testId} tone="danger" icon="alert" label={OVERDUE_LOOK.label} />;
}

/** Dua jawaban server → satu daftar: setoran yang menunggu, lalu sisa titipan per orang yang belum diajukan setorannya. */
export function barisTitipan(deps, holders, tahap = "") {
  const telat = new Set((holders || []).filter((g) => g.overdue_count > 0).map((g) => g.holder_user_id));
  const setoran = (deps || []).map((d) => ({
    id: `s-${d.id}`, jenis: "setoran", nomor: d.number, holder_user_id: d.holder_user_id, nama: d.holder_name || "—", jumlah: d.amount,
    sejak: d.created_at, catatan: d.note || "", status: "diajukan", telat: false, asal: d,
  }));
  const adaSetoran = new Set(setoran.map((r) => r.holder_user_id));
  const dipegang = (holders || []).map((g) => ({
    id: `p-${g.holder_user_id}`, jenis: "dipegang", nomor: `${g.belum_diajukan_count ?? g.count} kwitansi`, holder_user_id: g.holder_user_id,
    nama: g.holder_name || "—", jumlah: g.belum_diajukan ?? g.held_total, sejak: g.belum_diajukan_sejak || g.oldest_received_at,
    catatan: "", status: "dipegang", telat: g.overdue_count > 0, asal: g,
  })).filter((r) => r.jumlah > 0 || !adaSetoran.has(r.holder_user_id));
  const semua = [...setoran, ...dipegang];
  // Orang yang seluruh titipannya sudah diajukan tidak punya baris sendiri; tanda lewat tenggatnya menempel di setorannya.
  const punyaBaris = new Set(dipegang.map((r) => r.holder_user_id));
  semua.forEach((r) => { if (r.jenis === "setoran" && telat.has(r.holder_user_id) && !punyaBaris.has(r.holder_user_id)) r.telat = true; });
  return semua.filter((r) => !tahap || (tahap === "lewat" ? r.telat : r.jenis === tahap));
}

/** Alasan tombol Terima/Tolak mati (ditulis, bukan tooltip); "" = boleh. */
export function alasanTidakBisaTerima({ canWrite, canApprove }) {
  if (!canWrite) return TEKS_SEMUA_PT;
  if (!canApprove) return TEKS_TANPA_IZIN_TERIMA;
  return "";
}

export default function CashHoldingsView({ currentUser = null }) {
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const canApprove = canCurrent("cash_holding", "approve");
  const myId = currentUser?.id || "";
  const pt = entityShortById(entities, selectedEntity, "PT ini");
  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}),
    [selectedEntity]);

  const [tahap, setTahap] = useState("");
  const [search, setSearch] = useState("");
  const [buka, setBuka] = useState(null);   // { holder_user_id, nama } — rincian satu orang

  // ── Setoran menunggu diterima ──
  const [deps, setDeps] = useState({ items: [], total: 0, amount_total: 0 });
  const [depState, setDepState] = useState("loading");
  const [depErr, setDepErr] = useState("");
  const loadDeps = useCallback(async () => {
    setDepState("loading");
    try {
      const r = await axios.get(`${API}/cash-deposits`, { params: { ...params, status: "diajukan", page: 1, page_size: SETORAN_SEKALI,
        ...(search.trim() ? { q: search.trim() } : {}) } });
      setDeps(r.data || { items: [], total: 0 }); setDepErr(""); setDepState("ready");
    } catch (e) { setDepErr(apiErrorText(e) || ""); setDepState("error"); }
  }, [params, search]);

  // ── Titipan yang masih dipegang sales (ringkasan per orang; kwitansinya dimuat saat barisnya dibuka) ──
  const [hold, setHold] = useState({ items: [], total: 0, holders: [] });
  const [holdState, setHoldState] = useState("loading");
  const [holdErr, setHoldErr] = useState("");
  const loadHold = useCallback(async () => {
    setHoldState("loading");
    try {
      const r = await axios.get(`${API}/cash-holdings`, { params: { ...params, page: 1, page_size: PAGE_SIZE,
        ...(search.trim() ? { q: search.trim() } : {}) } });
      setHold(r.data || { items: [], total: 0, holders: [] }); setHoldErr(""); setHoldState("ready");
    } catch (e) { setHoldErr(apiErrorText(e) || ""); setHoldState("error"); }
  }, [params, search]);

  useEffect(() => { loadDeps(); }, [loadDeps]);
  useEffect(() => { loadHold(); }, [loadHold]);
  useEffect(() => { setBuka(null); }, [selectedEntity]);
  const [muatKe, setMuatKe] = useState(0);
  const muatUlang = () => { loadDeps(); loadHold(); setMuatKe((n) => n + 1); };

  // ── Terima / tolak ──
  const [target, setTarget] = useState(null);
  const [acc, setAcc] = useState("");
  const [accState, setAccState] = useState("");
  const [accRow, setAccRow] = useState(null);
  const [busy, setBusy] = useState(false);
  const [formErr, setFormErr] = useState("");
  const [msg, setMsg] = useState("");
  const [actErr, setActErr] = useState("");
  const intent = useIntentKey("setoran");
  const alasan = alasanTidakBisaTerima({ canWrite, canApprove });

  const bukaTerima = (d) => { setBuka(null); setTarget(d); setAcc(""); setAccRow(null); setFormErr(""); };
  const terima = async () => {
    if (!target) return;
    const nominal = formatCurrency(target.amount);
    const rek = accRow ? cashAccountLabel(accRow) : "rekening terpilih";
    const ok = await askConfirm({
      title: `Terima setoran ${nominal}?`,
      message: `Setoran ${target.number} dari ${target.holder_name || "penyetor"} untuk ${pt}, masuk ke ${rek}. `
        + "Kas masuk dan jurnalnya dibuat; titipan penyetor berkurang.",
      confirmLabel: "Ya, terima setoran",
      testId: "cth-receive-confirm",
    });
    if (!ok) return;
    setBusy(true); setFormErr("");
    try {
      const body = { account_id: acc };
      const r = await intent.send({ id: target.id, ...body },
        (k) => moneyPost(`${API}/cash-deposits/${target.id}/receive`, body, k));
      const d = r.data || {};
      setTarget(null);
      setMsg(d.gl_status === "failed"
        ? `Setoran ${d.number || ""} diterima, tetapi jurnal kasnya gagal — ulangi dari Posting Gagal.`
        : `Setoran ${d.number || ""} (${nominal}) diterima ke ${rek}.`);
      muatUlang();
    } catch (e) {
      setFormErr(apiErrorText(e, "Setoran gagal diterima."));
    } finally { setBusy(false); }
  };
  const tolak = async (d) => {
    const reason = await askReason({
      title: `Tolak setoran ${d.number}?`,
      message: `Setoran ${formatCurrency(d.amount)} dari ${d.holder_name || "penyetor"} (${pt}) ditolak. Titipannya tetap `
        + "tercatat di tangan penyetor.",
      reasonLabel: "Alasan penolakan",
      reasonPlaceholder: "Contoh: uang belum diserahkan / nominal tidak sama",
      confirmLabel: "Tolak setoran",
      danger: true,
      testId: "cth-reject-confirm",
    });
    if (reason === null) return;
    setActErr("");
    try {
      const body = { reason };
      await intent.send({ id: d.id, ...body }, (k) => moneyPost(`${API}/cash-deposits/${d.id}/reject`, body, k));
      setMsg(`Setoran ${d.number} ditolak.`);
      muatUlang();
    } catch (e) { setActErr(apiErrorText(e, "Setoran gagal ditolak.")); }
  };

  const semua = useMemo(() => barisTitipan(deps.items, hold.holders), [deps, hold]);
  const rows = useMemo(() => barisTitipan(deps.items, hold.holders, tahap), [deps, hold, tahap]);
  const h = useHalaman(rows, { pageSize: 25 });
  const dipegang = semua.filter((r) => r.jenis === "dipegang");
  const lewat = semua.filter((r) => r.telat);
  const memuat = (depState === "loading" || holdState === "loading") && semua.length === 0;
  const galat = [depState === "error" && `Setoran tidak bisa dimuat. ${depErr}`, holdState === "error" && `Titipan tidak bisa dimuat. ${holdErr}`]
    .filter(Boolean).join(" ").trim();
  const kartu = (k) => ({ active: tahap === k, onClick: () => setTahap(tahap === k ? "" : k) });
  const milikSendiri = (d) => Boolean(myId) && d.holder_user_id === myId;
  /** Terima (dan Tolak) satu setoran. Tombol mati selalu punya alasan tertulis: di atas daftar atau di sampingnya. */
  const tombolSetoran = (d, { tolakJuga = false } = {}) => (
    <>
      {milikSendiri(d) && tolakJuga && <span className="text-fs-13 text-kn-text-2">{TEKS_SETORAN_SENDIRI}</span>}
      <Button kecil jenis={tolakJuga ? "utama" : "biasa"} disabled={Boolean(alasan) || milikSendiri(d)} title={milikSendiri(d) ? TEKS_SETORAN_SENDIRI : undefined}
        testId={tolakJuga ? `cth-rinci-receive-${d.id}` : `cth-receive-${d.id}`} onClick={() => bukaTerima(d)}>Terima setoran</Button>
      <Button kecil jenis={tolakJuga ? "bahaya" : "teks"} disabled={Boolean(alasan)} testId={tolakJuga ? `cth-rinci-reject-${d.id}` : `cth-reject-${d.id}`} onClick={() => tolak(d)}>Tolak</Button>
    </>
  );

  return (
    <div className="grid gap-3" data-testid="cth-view">
      <PageHeader testId="cth-header" title="Titipan Sales" help={TEKS_BANTU} />
      <EntityScopeBanner testId="cth-scope" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="cth-msg" />
      <ErrorNotice message={buka ? "" : actErr} onDismiss={() => setActErr("")} testId="cth-action-error" />

      <MetricRow testId="cth-kpis" items={[
        { label: "Setoran menunggu diterima", value: formatCurrency(deps.amount_total || 0), testId: "cth-kpi-setoran",
          hint: <span data-testid="cth-deposits-count">{deps.total || 0} setoran</span>, ...kartu("setoran") },
        { label: "Belum disetor", value: formatCurrency(sumMoney(dipegang.map((r) => r.jumlah))), testId: "cth-kpi-dipegang",
          hint: <span data-testid="cth-holdings-count">{dipegang.length} orang</span>, ...kartu("dipegang") },
        { label: "Lewat tenggat", value: `${lewat.length} orang`, testId: "cth-kpi-lewat", tone: lewat.length ? "var(--kn-danger-text)" : undefined, ...kartu("lewat") },
      ]} />

      <ListToolbar testId="cth-toolbar" count={`${rows.length} baris`}
        actions={<IconButton icon={memuat ? Loader2 : RefreshCw} label="Muat ulang" testId="cth-refresh" onClick={muatUlang} />}>
        <SearchInput testId="cth-search" placeholder="Cari sales, nomor, kwitansi, atau pelanggan" value={search} onChange={setSearch} />
        <FilterSelect testId="cth-tahap" ariaLabel="Tahap" value={tahap} onChange={setTahap} options={TAHAP} />
      </ListToolbar>
      {alasan && deps.total > 0 && <p className="text-fs-13 text-kn-text-2" data-testid="cth-receive-why">{alasan}</p>}

      <ResponsiveTable testId="cth-table" rows={h.pageRows} loading={memuat} error={galat} onRetry={muatUlang} what="titipan"
        rowTestId={(r) => (r.jenis === "setoran" ? `cth-deposit-row-${r.asal.id}` : `cth-holder-row-${r.holder_user_id}`)}
        onRowClick={(r) => setBuka({ holder_user_id: r.holder_user_id, nama: r.nama })}
        filtered={Boolean(search.trim() || tahap)} onReset={() => { setSearch(""); setTahap(""); }}
        empty={tahap === "lewat" ? "Tidak ada titipan tunai yang lewat tenggat." : search.trim() || tahap ? "Tidak ada titipan yang cocok dengan saringan ini."
          : "Tidak ada titipan tunai."}
        columns={[
          { key: "nama", header: "Sales", mobile: "title", lebar: 200 },
          { key: "nomor", header: "Setoran / kwitansi", mobile: "subtitle" },
          { key: "sejak", header: "Sejak", render: (r) => formatDate(r.sejak) },
          { key: "umur", header: "Umur", mobileLabel: "Umur", render: (r) => ageText(r.sejak) },
          { key: "catatan", header: "Catatan", lebar: 200, mobile: "hidden", render: (r) => r.catatan || "–" },
          { key: "jumlah", header: "Jumlah (Rp)", align: "right", mobile: "amount", render: (r) => <Angka v={r.jumlah} tebal /> },
          { key: "status", header: "Status", mobile: "badge", render: (r) => (r.telat
            ? <OverduePill testId={`cth-holder-overdue-${r.holder_user_id}`} /> : <StatusPill status={r.status} />) },
        ]}
        actions={(r) => (r.jenis === "setoran" ? tombolSetoran(r.asal) : (
          <Button kecil jenis="teks" testId={`cth-holder-open-${r.holder_user_id}`} onClick={() => setBuka({ holder_user_id: r.holder_user_id, nama: r.nama })}>Lihat kwitansi</Button>))}
        footer={rows.length > 0 ? <PaginationBar {...h.bar} testId="cth-pager" label="baris" exportConfig={{ columns: CSV, ...h.unduh, filename: "titipan-sales" }} /> : null} />
      {deps.total > (deps.items || []).length && (
        <p className="text-fs-13 text-kn-text-2" data-testid="cth-deposits-more">Menampilkan {(deps.items || []).length} dari {deps.total} setoran. Cari nama sales untuk mempersempit.</p>)}

      {buka && (
        <RincianSales key={`${buka.holder_user_id}-${muatKe}`} sales={buka} params={params} perms={currentUser?.permissions} onClose={() => setBuka(null)} error={actErr} onDismissError={() => setActErr("")}
          setoran={(deps.items || []).filter((d) => d.holder_user_id === buka.holder_user_id)} tombolSetoran={tombolSetoran} alasan={alasan}
          onBerubah={(kabar) => { setMsg(kabar); muatUlang(); }} />
      )}

      <FormModal open={Boolean(target)} onClose={() => setTarget(null)} title={`Terima setoran ${target?.number || ""}`}
        subtitle={pt} icon={HandCoins} testId="cth-receive-form" onSubmit={terima} submitLabel="Terima setoran"
        busy={busy} submitDisabled={cashAccountBlocked(accState, acc)} error={formErr}>
        {target && (
          <div className="space-y-3">
            <dl className="grid grid-cols-2 gap-2 text-fs-14">
              <div><dt className="text-kn-text-2">Penyetor</dt><dd className="font-semibold" data-testid="cth-receive-holder">{target.holder_name || "—"}</dd></div>
              <div><dt className="text-kn-text-2">Jumlah</dt><dd className="font-bold tabular-nums" data-testid="cth-receive-amount">{formatCurrency(target.amount)}</dd></div>
            </dl>
            <CashAccountField entityId={selectedEntity} value={acc} onChange={setAcc} onState={setAccState} onAccount={setAccRow}
              label="Masuk ke rekening" testId="cth-receive-account" />
            {cashAccountBlocked(accState, acc) && (
              <p className="text-fs-13 text-kn-danger-text" data-testid="cth-receive-account-why">{cashAccountBlockReason(accState)}</p>
            )}
          </div>
        )}
      </FormModal>
    </div>
  );
}

/** Rincian satu orang: setorannya yang menunggu diterima, lalu kwitansi tunai yang membentuk titipannya. */
function RincianSales({ sales, params, perms, setoran, tombolSetoran, alasan, onBerubah, onClose, error, onDismissError }) {
  const [data, setData] = useState({ state: "loading", items: [], total: 0, error: "" });
  const [page, setPage] = useState(1);
  const muat = useCallback(async () => {
    setData((d) => ({ ...d, state: "loading" }));
    try {
      const r = await axios.get(`${API}/cash-holdings`, { params: { ...params, holder_user_id: sales.holder_user_id, page, page_size: PAGE_SIZE } });
      setData({ state: "ready", items: r.data?.items || [], total: r.data?.total || 0, error: "" });
    } catch (e) { setData({ state: "error", items: [], total: 0, error: apiErrorText(e, "Kwitansi titipan tidak bisa dimuat.") }); }
  }, [params, sales.holder_user_id, page]);
  useEffect(() => { muat(); }, [muat]);
  // PP-41 — setoran yang sudah diterima: salah rekening atau nominal dibatalkan dari sini, lalu uangnya tercatat dipegang salesnya lagi.
  const [diterima, setDiterima] = useState([]);
  const [galatTerima, setGalatTerima] = useState("");
  const muatDiterima = useCallback(() => axios.get(`${API}/cash-deposits`, { params: { ...params, holder_user_id: sales.holder_user_id, status: "diterima", page: 1, page_size: 10 } })
    .then((r) => { setDiterima(r.data?.items || []); setGalatTerima(""); }).catch((e) => setGalatTerima(apiErrorText(e, "Setoran yang sudah diterima belum bisa dimuat."))), [params, sales.holder_user_id]);
  useEffect(() => { muatDiterima(); }, [muatDiterima]);
  // Unduhan = semua kwitansi orang ini, bukan hanya halaman yang tampil.
  const semua = async () => {
    const out = [];
    for (let hal = 1, total = 1; out.length < total; hal += 1) {
      const { data: d } = await axios.get(`${API}/cash-holdings`, { params: { ...params, holder_user_id: sales.holder_user_id, page: hal, page_size: 200 } });
      if (!d?.items?.length) break;
      out.push(...d.items); total = d.total || 0;
    }
    return out;
  };
  return (
    <DetailPopup open onClose={onClose} error={error} onDismissError={onDismissError} testId="cth-detail" title={sales.nama} subtitle="Titipan tunai sales">
      <div className="grid gap-4">
        {setoran.map((d) => (
          <section key={d.id} className="rounded-xl border border-kn-divider p-3" data-testid={`cth-rinci-setoran-${d.id}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="min-w-0 text-fs-14">Setoran <b>{d.number}</b> · <b className="tabular-nums">{formatCurrency(d.amount)}</b>
                <span className="text-fs-13 text-kn-text-2"> · diajukan {formatDate(d.created_at)}</span></p>
              <span className="flex flex-wrap items-center gap-2">{tombolSetoran(d, { tolakJuga: true })}</span>
            </div>
            {d.note && <p className="mt-1 break-words text-fs-13 text-kn-text-2">Catatan: {d.note}</p>}
            {alasan && <p className="mt-1 text-fs-13 text-kn-text-2">{alasan}</p>}
          </section>
        ))}
        <ErrorNotice message={galatTerima} onRetry={muatDiterima} testId="cth-diterima-galat" />
        {diterima.length > 0 && (
          <section data-testid="cth-rinci-diterima">
            <h3 className="mb-1 text-fs-14 font-semibold">{diterima.length === 10 ? "10 setoran terakhir yang sudah diterima" : "Setoran yang sudah diterima"}</h3>
            {diterima.map((d) => (
              <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-kn-row py-2 text-fs-14" data-testid={`cth-diterima-${d.id}`}>
                <span className="min-w-0">{d.number} · <b className="tabular-nums">{formatCurrency(d.amount)}</b>
                  <span className="text-fs-13 text-kn-text-2"> · diterima {formatDate(d.received_at || d.updated_at)}</span></span>
                <BatalkanUang jenis="terima_setoran" docId={d.id} label="Batalkan penerimaan" onDone={() => onBerubah?.(`Penerimaan ${d.number} dibatalkan. Uangnya kembali tercatat dipegang ${sales.nama}.`)} />
              </div>
            ))}
          </section>
        )}
        <ResponsiveTable testId="cth-holdings-table" rows={data.items} loading={data.state === "loading" && !data.items.length} error={data.error} onRetry={muat}
          rowTestId={(x) => `cth-holding-row-${x.id}`} what="kwitansi" empty="Tidak ada kwitansi tunai yang belum disetor."
          columns={[
            { key: "receipt_number", header: "Kwitansi", mobile: "title", render: (x) => (
              <DocLink docType="ar_receipt" docId={x.receipt_id} number={x.receipt_number} entityId={x.entity_id} perms={perms} testId={`cth-holding-kwitansi-${x.id}`} />) },
            { key: "number", header: "No. titipan", mobile: "subtitle" },
            { key: "customer_name", header: "Pelanggan", lebar: 180 },
            { key: "received_at", header: "Diterima", render: (x) => formatDate(x.received_at) },
            { key: "amount", header: "Jumlah (Rp)", align: "right", render: (x) => <Angka v={x.amount} /> },
            { key: "outstanding", header: "Belum disetor (Rp)", align: "right", mobile: "amount", render: (x) => <Angka v={x.outstanding} tebal /> },
            { key: "status", header: "Status", mobile: "badge", render: (x) => (x.overdue
              ? <OverduePill testId={`cth-holding-overdue-${x.id}`} /> : <StatusPill status={x.status} testId={`cth-holding-status-${x.id}`} />) },
          ]}
          footer={data.total > PAGE_SIZE ? <PaginationBar page={page} pageSize={PAGE_SIZE} total={data.total} hasMore={page * PAGE_SIZE < data.total}
            loading={data.state === "loading"} onPrev={() => setPage((p) => Math.max(1, p - 1))} onNext={() => setPage((p) => p + 1)}
            testId="cth-holdings-pager" label="kwitansi" exportConfig={{ rows: data.items, filename: "titipan-kwitansi", columns: [
              { key: "receipt_number", header: "Kwitansi" }, { key: "number", header: "No. titipan" }, { key: "customer_name", header: "Pelanggan" },
              { key: "received_at", header: "Diterima", type: "date" }, { key: "amount", header: "Jumlah", type: "num" },
              { key: "outstanding", header: "Belum disetor", type: "num" }],
              fetchAll: semua }} /> : null} />
      </div>
    </DetailPopup>
  );
}
