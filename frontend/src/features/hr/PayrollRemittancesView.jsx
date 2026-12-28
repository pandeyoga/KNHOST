/**
 * PayrollRemittancesView — PK-22 (FY-07) · PY-T4 (PY-11) · SDM › Penggajian › Setoran & Pajak.
 *
 * PY-T4 — tiga bagian: (1) "Gaji siap dibayar" (`PayrollPayPanel`, hanya pemegang `payroll.pay`: antrean, pop-up Bayar,
 * daftar transfer); (2) "Setoran BPJS dan PPh 21" (isi PK-22 + tombol Batalkan pada riwayat — alasan wajib, hanya
 * pemegang `payroll.void` — dan tautan "Rekap PPh 21 di Pusat Pajak"); (3) "Rekap setoran setahun" (pemilih tahun, 12 masa
 * per jenis: Masa · Kewajiban · Sudah disetor · Sisa). Finance membuka tab ini dengan `payroll.pay` saja (tanpa `hr.view`).
 *
 * G7-L5 — urutan layar: (1) "Belum disetor" paling atas (sisa per jenis dan masa dari tahun ini dan tahun lalu, masa tertua
 * dulu, tombol Catat setoran di barisnya); (2) Gaji siap dibayar; (3) setoran satu masa + riwayatnya; (4) rekap setahun.
 *
 * Hutang BPJS dan PPh 21 yang timbul saat gaji diposting turun lewat dokumen setoran: satu setoran = satu kas keluar
 * Dr hutang / Cr kas (rekening wajib). Sumber: GET /api/hr/payroll/remittances/outstanding?period · GET
 * /api/hr/payroll/remittances?period&kind&page&page_size · POST /api/hr/payroll/remittances (`payroll.pay`).
 *
 * Satu PT saja: mode "Semua PT" → kartu kewajiban diganti petunjuk dan tombol Catat Setoran mati dengan alasan
 * "Pilih satu PT dulu" tertulis di sampingnya. Keadaan memuat · galat (+ Coba lagi) · kosong dibedakan. Konfirmasi
 * menyebut nominal, jenis, masa, dan PT (`02` N5); kirim ulang memakai kunci yang sama (`02` N4).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { HandCoins, Plus, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import FormModal from "../../components/FormModal";
import KNPager from "../../components/KNPager";
import { ListToolbar } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "../../components/KNDatePicker";
import MoneyInput from "../../components/MoneyInput";   // pelatihan 18 Nov (F15) — nominal rupiah seragam + pratinjau
import { parseDecimal, teksBaku } from "../../utils/decimalInput";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../components/CashAccountField";
import { askConfirm, askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, formatPeriod, todayWib } from "../../utils/formatters";

// Pelatihan 18 Nov (uji variasi V7) — kewajiban/sisa/setoran PPh 21 bisa bersen (mis. Rp 33.883,50). `formatCurrency`
// membulatkan ke rupiah: kartu menulis "Sisa Rp 33.884" lalu nominal Rp 33.884 yang diketik ditolak "melebihi sisa
// kewajiban (Rp 33.884)". Di layar setoran nominal ditulis dengan sennya (bilangan bulat = sama dengan formatCurrency).
const rpSen = (n) => new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", minimumFractionDigits: 0,
  maximumFractionDigits: 2 }).format(Number(n) || 0);
import { entityFullById } from "../../utils/entityLabel";
import { moneyPost } from "../../utils/moneyRequest";
import useIntentKey from "../../hooks/useIntentKey";
import { canCurrent } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { useAppNav } from "../../context/AppNavContext";
import { DaftarFakta, JudulBagian } from "./hrShared";
import { curMonth, recentMonths } from "./payrollUtils";
import PayrollPayPanel from "./PayrollPayPanel";

const PAGE_SIZE = 20;
export const KIND_LABEL = { bpjs: "BPJS", pph21: "PPh 21" };
export const TEKS_SEMUA_PT = "Pilih satu PT dulu";
export const TEKS_TANPA_IZIN = "Mencatat setoran butuh izin membayar gaji.";
const JENIS = [{ key: "semua", label: "Semua jenis" }, { key: "bpjs", label: "BPJS" }, { key: "pph21", label: "PPh 21" }];
/** PY-T4 — status baris riwayat: ikon + teks + warna (label sama dengan server `STATUS_LABEL`). */
export function statusSetoran(d) {
  if (d.status === "void") return { tone: "neutral", icon: "ban", label: "Dibatalkan" };
  if (d.status === "voiding") return { tone: "warning", icon: "clock", label: "Sedang dibatalkan" };
  if (d.status === "done") return { tone: "success", icon: "check", label: "Tercatat" };
  if (d.gl_status === "failed") return { tone: "danger", icon: "x", label: "Jurnal gagal" };
  return { tone: "warning", icon: "clock", label: "Diproses" };
}
const tahunIni = () => Number(curMonth().slice(0, 4));

/** PY-T4 — rekap setahun: 12 masa per jenis (Masa · Kewajiban · Sudah disetor · Sisa). */
function RekapSetahun({ canWrite, refreshKey }) {
  const [tahun, setTahun] = useState(tahunIni());
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    if (!canWrite) { setData(null); setState("ready"); return; }
    setState("loading");
    try {
      const r = await axios.get(`${API}/hr/payroll/remittances/outstanding`, { params: { year: tahun } });
      setData(r.data || null); setErr(""); setState("ready");
    } catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, [canWrite, tahun]);
  useEffect(() => { load(); }, [load, refreshKey]);
  const opsi = [0, 1, 2].map((i) => ({ value: String(tahunIni() - i), label: String(tahunIni() - i) }));
  const kinds = Array.isArray(data?.kinds) ? data.kinds : [];
  return (
    <section data-testid="remit-year">
      <JudulBagian judul="Rekap setoran setahun">
        <span className="w-[120px]"><KNSelect data-testid="remit-year-pick" value={String(tahun)} className="field" onValueChange={(v) => setTahun(Number(v))} options={opsi} /></span>
      </JudulBagian>
      {!canWrite ? (
        <p className="text-fs-14 text-kn-text-2" data-testid="remit-year-all-pt">Rekap dihitung per PT. {TEKS_SEMUA_PT} di pemilih PT (kanan atas).</p>
      ) : state === "loading" ? (
        <p className="text-fs-14 text-kn-text-2" role="status" data-testid="remit-year-loading">Memuat rekap…</p>
      ) : state === "error" ? (
        <ErrorNotice testId="remit-year-error" message={`Rekap tidak bisa dimuat. ${err}`.trim()} onRetry={load} />
      ) : (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
          {kinds.map((k) => (
            <ResponsiveTable key={k.kind} testId={`remit-year-${k.kind}`} rows={k.rows || []} rowKey="period" rowTestId={(r) => `remit-year-${k.kind}-${r.period}`}
              columns={[
                { key: "period", header: `${k.label} · Masa`, mobile: "title", render: (r) => r.period_label || formatPeriod(r.period) },
                { key: "kewajiban", header: "Kewajiban", align: "right", mobile: "field", render: (r) => (r.kewajiban ? formatCurrency(r.kewajiban) : "—") },
                { key: "disetor", header: "Sudah disetor", align: "right", mobile: "field", render: (r) => (r.disetor ? formatCurrency(r.disetor) : "—") },
                { key: "sisa", header: "Sisa", align: "right", mobile: "amount", render: (r) => (r.kewajiban || r.disetor
                  ? <span className={r.sisa > 0.005 ? "font-semibold text-kn-warning-text" : ""}>{formatCurrency(r.sisa)}</span> : "—") },
              ]}
              footer={(
                <p className="flex flex-wrap justify-between gap-x-4 text-fs-14 font-bold tabular-nums" data-testid={`remit-year-total-${k.kind}`}>
                  <span>Jumlah {tahun}</span><span>Kewajiban {formatCurrency(k.total?.kewajiban)}</span><span>Disetor {formatCurrency(k.total?.disetor)}</span><span>Sisa {formatCurrency(k.total?.sisa)}</span>
                </p>)} />
          ))}
        </div>
      )}
    </section>
  );
}

/** Sisa kewajiban semua masa (tahun ini dan tahun lalu), masa tertua dulu. */
export function barisBelumDisetor(rekap) {
  return rekap.flatMap((d) => (Array.isArray(d?.kinds) ? d.kinds : []).flatMap((k) => (k.rows || [])
    .filter((r) => Number(r.sisa) > 0.005).map((r) => ({ ...r, kind: k.kind, id: `${k.kind}-${r.period}` }))))
    .sort((a, b) => (a.period === b.period ? a.kind.localeCompare(b.kind) : a.period.localeCompare(b.period)));
}

/** G7-L5 — bagian paling atas: setoran yang belum dibayar. */
function BelumDisetor({ rows, state, err, onRetry, alasan, onSetor }) {
  const total = rows.reduce((n, r) => n + Number(r.sisa || 0), 0);
  return (
    <section data-testid="remit-due">
      <JudulBagian judul="Belum disetor" testId="remit-title" bantuan="Hutang BPJS dan PPh 21 dari gaji yang sudah diposting dan belum disetor penuh, tahun ini dan tahun lalu. Setoran mengurangi hutangnya lewat kas keluar." />
      <ResponsiveTable testId="remit-due-table" rows={rows} loading={state === "loading"} what="kewajiban" rowTestId={(r) => `remit-due-${r.id}`}
          error={state === "error" ? `Kewajiban yang belum disetor tidak bisa dimuat. ${err}`.trim() : ""} onRetry={onRetry}
          empty={<p className="py-3 text-fs-14 text-kn-text-2" data-testid="remit-due-empty">Tidak ada BPJS atau PPh 21 yang menunggu disetor.</p>}
          columns={[
            { key: "kind", header: "Jenis", mobile: "title", render: (r) => <b>{KIND_LABEL[r.kind] || r.kind}</b> },
            { key: "period", header: "Masa", mobile: "subtitle", render: (r) => formatPeriod(r.period) },
            { key: "kewajiban", header: "Kewajiban", align: "right", mobile: "field", render: (r) => rpSen(r.kewajiban) },
            { key: "disetor", header: "Sudah disetor", align: "right", mobile: "field", render: (r) => rpSen(r.disetor) },
            { key: "sisa", header: "Sisa", align: "right", mobile: "amount", render: (r) => <b className="text-kn-warning-text">{rpSen(r.sisa)}</b> },
          ]}
          actions={(r) => <Button kecil testId={`remit-due-pay-${r.id}`} disabled={!!alasan} title={alasan || undefined} onClick={() => onSetor(r)}>Catat setoran</Button>}
          footer={rows.length > 0 ? <p className="text-fs-14 text-kn-text-2" data-testid="remit-due-total">{rows.length} setoran menunggu, jumlah sisa <b className="text-kn-text">{rpSen(total)}</b></p> : null} />
    </section>
  );
}

/** Alasan tombol Catat Setoran mati (ditulis di samping tombol — bukan tooltip). */
export function alasanTidakBisaSetor({ canWrite, canPay, sisaTotal = null }) {
  if (!canWrite) return TEKS_SEMUA_PT;
  if (!canPay) return TEKS_TANPA_IZIN;
  // Cek layar 15 Nov — tombol tidak aktif bila tidak ada yang bisa disetor (dulu aktif lalu ditolak saat simpan).
  if (sisaTotal != null && sisaTotal <= 0.005) return "Tidak ada sisa kewajiban untuk masa ini.";
  return "";
}

/** Galat isian form setoran (sebelum kirim); "" = siap dikirim. */
export function galatForm(f, sisa) {
  // Pelatihan 18 Nov (F15) — nominal dibaca seperti isian rupiah lain ("45.240,50" / "40864,5"); dulu `Number()` mentah:
  // koma desimal → NaN, dan isian lama membuang koma sehingga "40.864,5" tersimpan 40,8645.
  const n = parseDecimal(f.amount);
  if (!f.kind || !f.period) return "Pilih jenis dan masa.";
  if (!(n > 0)) return "Nominal harus lebih dari 0.";
  if (sisa != null && n > sisa + 0.005) return `Nominal melebihi sisa kewajiban (${rpSen(sisa)}).`;
  if (!f.paid_date) return "Isi tanggal setor.";
  return "";
}

function KartuKewajiban({ item, testId }) {
  const lunas = Math.abs(Number(item.sisa) || 0) <= 0.005;
  return (
    <div className="border-t border-kn-divider pt-3" data-testid={testId}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <h4 className="text-fs-14 font-bold text-kn-text">{item.label}</h4>
        {Number(item.kewajiban) > 0 && <StatusBadge tone={lunas ? "success" : "warning"} icon={lunas ? "check" : "clock"} label={lunas ? "Sudah disetor penuh" : "Masih ada sisa"} testId={`${testId}-status`} />}
      </div>
      <DaftarFakta rows={[
        { label: "Kewajiban", value: rpSen(item.kewajiban), testId: `${testId}-kewajiban` },
        { label: "Sudah disetor", value: rpSen(item.disetor), testId: `${testId}-disetor` },
        { label: "Sisa", value: <b>{rpSen(item.sisa)}</b>, testId: `${testId}-sisa` },
      ]} />
    </div>
  );
}

export default function PayrollRemittancesView() {
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const canPay = canCurrent("payroll", "pay");
  const canVoid = canCurrent("payroll", "void");
  const { canOpen, go } = useAppNav();
  const [refreshKey, setRefreshKey] = useState(0);
  const voidIntent = useIntentKey("batal-setor");
  const [aksiErr, setAksiErr] = useState("");
  const [period, setPeriod] = useState(curMonth());
  const [out, setOut] = useState(null);
  const [outState, setOutState] = useState("loading");   // loading | error | ready
  const [outErr, setOutErr] = useState("");
  const [list, setList] = useState({ items: [], total: 0 });
  const [listState, setListState] = useState("loading");
  const [listErr, setListErr] = useState("");
  const [kind, setKind] = useState("semua");
  const [page, setPage] = useState(1);
  const [detail, setDetail] = useState(null);
  const [rekap, setRekap] = useState([]);                // sisa tahun ini + tahun lalu → "Belum disetor"
  const [rekapState, setRekapState] = useState("loading");
  const [rekapErr, setRekapErr] = useState("");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({});
  const [acc, setAcc] = useState("");
  const [accState, setAccState] = useState("");
  const [busy, setBusy] = useState(false);
  const [formErr, setFormErr] = useState("");
  const [msg, setMsg] = useState("");
  const intent = useIntentKey("setor");
  const pt = entityFullById(entities, selectedEntity, "PT ini");

  const loadOut = useCallback(async () => {
    if (!canWrite) { setOut(null); setOutState("ready"); return; }
    setOutState("loading");
    try {
      const r = await axios.get(`${API}/hr/payroll/remittances/outstanding`, { params: { period } });
      setOut(r.data || null); setOutErr(""); setOutState("ready");
    } catch (e) { setOutErr(apiErrorText(e) || ""); setOutState("error"); }
  }, [canWrite, period]);
  const loadList = useCallback(async () => {
    setListState("loading");
    try {
      const r = await axios.get(`${API}/hr/payroll/remittances`, { params: {
        period, kind: kind === "semua" ? undefined : kind, page, page_size: PAGE_SIZE } });
      setList(r.data || { items: [], total: 0 }); setListErr(""); setListState("ready");
    } catch (e) { setListErr(apiErrorText(e) || ""); setListState("error"); }
  }, [period, kind, page]);
  const loadRekap = useCallback(async () => {
    if (!canWrite) { setRekap([]); setRekapState("ready"); return; }
    setRekapState("loading");
    try {
      const jawab = await Promise.all([tahunIni() - 1, tahunIni()].map((year) => axios.get(`${API}/hr/payroll/remittances/outstanding`, { params: { year } })));
      setRekap(jawab.map((r) => r.data || {})); setRekapErr(""); setRekapState("ready");
    } catch (e) { setRekapErr(apiErrorText(e) || ""); setRekapState("error"); }
  }, [canWrite]);
  const belum = useMemo(() => barisBelumDisetor(rekap), [rekap]);
  useEffect(() => { loadRekap(); }, [loadRekap, selectedEntity, refreshKey]);
  useEffect(() => { loadOut(); }, [loadOut, selectedEntity, refreshKey]);
  useEffect(() => { loadList(); }, [loadList, selectedEntity]);

  const sisaOf = (k) => (out && out[k] ? Number(out[k].sisa) || 0 : null);
  // Sisa menurut jenis dan masa: masa yang sedang dilihat, atau baris "Belum disetor" (null = tidak diketahui, server yang memeriksa).
  const sisaUntuk = (k, masa) => (masa === period ? sisaOf(k) : belum.find((r) => r.kind === k && r.period === masa)?.sisa ?? null);
  const buka = (k = "bpjs", masa = period) => {
    const sisa = sisaUntuk(k, masa);
    setForm({ kind: k, period: masa, amount: sisa > 0 ? teksBaku(sisa) : "", paid_date: todayWib(), cash_type: "kas_besar",
      reference: "", notes: "" });
    setAcc(""); setFormErr(""); setOpen(true);
  };
  const ubah = (patch) => setForm((f) => ({ ...f, ...patch }));

  const simpan = async () => {
    const g = galatForm(form, sisaUntuk(form.kind, form.period));
    if (g) { setFormErr(g); return; }
    const nominal = rpSen(parseDecimal(form.amount));
    const ok = await askConfirm({
      title: `Catat setoran ${KIND_LABEL[form.kind]} ${nominal}?`,
      message: `Setoran ${KIND_LABEL[form.kind]} masa ${formatPeriod(form.period)} sebesar ${nominal} untuk ${pt}. `
        + "Kas keluar dan jurnal (hutang berkurang, kas berkurang) dibuat.",
      confirmLabel: "Catat setoran",
      danger: true,
    });
    if (!ok) return;
    setBusy(true);
    try {
      const body = { kind: form.kind, period: form.period, amount: parseDecimal(form.amount), paid_date: form.paid_date,
        account_id: acc || "", cash_type: form.cash_type, reference: form.reference || "", notes: form.notes || "" };
      const r = await intent.send(body, (k) => moneyPost(`${API}/hr/payroll/remittances`, body, k));
      setOpen(false);
      setMsg(`Setoran ${r.data?.number || ""} tercatat: ${KIND_LABEL[form.kind]} ${nominal}.`);
      setRefreshKey((n) => n + 1);
      await Promise.all([loadOut(), loadList()]);
    } catch (e) {
      setFormErr(apiErrorText(e) || "Setoran gagal dicatat.");
      await loadOut();
    } finally { setBusy(false); }
  };

  // PY-T4 — batalkan setoran yang salah catat: alasan wajib; kas setoran dibatalkan, jurnalnya dibalik (tanggal setor).
  const batalkan = async (d) => {
    const nominal = rpSen(Number(d.amount));
    const reason = await askReason({
      title: `Batalkan setoran ${d.number}?`,
      description: `Setoran ${KIND_LABEL[d.kind] || ""} masa ${formatPeriod(d.period)} sebesar ${nominal} untuk ${pt}. `
        + `Kas setoran dibatalkan dan jurnalnya dibalik bertanggal ${formatDate(d.paid_date)}; hutang ${KIND_LABEL[d.kind] || ""} kembali menjadi sisa kewajiban.`,
      confirmLabel: "Batalkan setoran",
      reasonPlaceholder: "Contoh: nominal salah ketik, akan dicatat ulang",
      danger: true,
    });
    if (!reason) return;
    setBusy(true); setAksiErr("");
    try {
      const body = { reason };
      await voidIntent.send({ id: d.id, ...body }, (k) => moneyPost(`${API}/hr/payroll/remittances/${d.id}/void`, body, k));
      setMsg(`Setoran ${d.number} dibatalkan; jurnalnya dibalik.`);
      setRefreshKey((n) => n + 1);
      await loadList();
    } catch (e) { setMsg(""); setAksiErr(apiErrorText(e) || "Setoran gagal dibatalkan."); }
    finally { setBusy(false); }
  };

  const sisaTotal = out ? (sisaOf("bpjs") || 0) + (sisaOf("pph21") || 0) : null;
  const alasan = alasanTidakBisaSetor({ canWrite, canPay, sisaTotal });
  const alasanBaris = alasanTidakBisaSetor({ canWrite, canPay });
  // Masa dari baris "Belum disetor" bisa lebih tua daripada daftar bulan bawaan; tetap bisa dipilih di form.
  const monthOpts = [...new Set([...recentMonths(), ...belum.map((r) => r.period)])].map((m) => ({ value: m, label: formatPeriod(m) }));
  const rows = list.items || [];
  const blokRekening = cashAccountBlocked(accState, acc);
  const muatSemua = () => { loadList(); setRefreshKey((n) => n + 1); };
  const bisaBatal = (d) => canVoid && d.status === "done";

  return (
    <div className="space-y-6" data-testid="remit-view">
      <div>
        <EntityScopeBanner testId="remit-scope" />
        <OkNotice message={msg} onDismiss={() => setMsg("")} testId="remit-msg" />
        {!canWrite ? (
          <p className="text-fs-14 text-kn-text-2" data-testid="remit-all-pt">
            Kewajiban dan sisa setoran dihitung per PT. {TEKS_SEMUA_PT} di pemilih PT (kanan atas) untuk melihatnya.</p>
        ) : (
          <BelumDisetor rows={belum} state={rekapState} err={rekapErr} onRetry={loadRekap} alasan={alasanBaris} onSetor={(r) => buka(r.kind, r.period)} />
        )}
      </div>

      {canPay && <PayrollPayPanel />}

      <section>
        <JudulBagian judul="Setoran per masa" bantuan="Kewajiban satu masa gaji dan setoran yang sudah dicatat untuk masa itu.">
          {canOpen("cs-pajak") && <Button jenis="teks" kecil testId="remit-tax-link" onClick={() => go("cs-pajak")}>Rekap PPh 21 di Pusat Pajak</Button>}
        </JudulBagian>
        <ListToolbar testId="remit-bilah" count={listState === "ready" ? <span data-testid="remit-count">{list.total || 0} setoran</span> : null} actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="remit-refresh" onClick={muatSemua} />
            <Button jenis="utama" icon={Plus} testId="remit-create" disabled={!!alasan} title={alasan || undefined} onClick={() => buka("bpjs")}>Catat setoran</Button>
          </>
        )}>
          <FilterSelect testId="remit-period" value={period} ariaLabel="Masa gaji" onChange={(v) => { setPeriod(v || curMonth()); setPage(1); }} options={monthOpts.map((m) => ({ key: m.value, label: m.label }))} />
          <FilterSelect testId="remit-kind" value={kind} ariaLabel="Jenis setoran" onChange={(k) => { setKind(k || "semua"); setPage(1); }} options={JENIS} />
          {alasan && <span className="text-fs-13 text-kn-text-2" data-testid="remit-create-why">{alasan}</span>}
        </ListToolbar>
        

        {canWrite && (outState === "loading" ? (
          <p className="mb-3 text-fs-14 text-kn-text-2" data-testid="remit-out-loading" role="status">Memuat kewajiban…</p>
        ) : outState === "error" ? (
          <ErrorNotice testId="remit-out-error" message={`Kewajiban tidak bisa dimuat. ${outErr}`.trim()} onRetry={loadOut} />
        ) : out && out.runs === 0 ? (
          <div className="mb-3"><EmptyState compact testId="remit-no-run" title={`Belum ada gaji ${formatPeriod(period)} yang diposting di ${pt}.`} text="Kewajiban masa ini muncul sesudah gajinya diposting." /></div>
        ) : (
          <div className="mb-3 grid grid-cols-1 gap-3 md:grid-cols-2">
            {(out?.items || []).map((it) => <KartuKewajiban key={it.kind} item={it} testId={`remit-card-${it.kind}`} />)}
          </div>
        ))}

        {canVoid && !canWrite && rows.length > 0 && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="remit-void-why">Batalkan: {TEKS_SEMUA_PT}.</p>}
        <ErrorNotice testId="remit-void-error" message={aksiErr} onDismiss={() => setAksiErr("")} />
        <ResponsiveTable testId="remit-table" rows={rows} loading={listState === "loading"} what="riwayat setoran" rowTestId={(d) => `remit-row-${d.id}`} onRowClick={setDetail}
            error={listState === "error" ? `Riwayat setoran tidak bisa dimuat. ${listErr}`.trim() : ""} onRetry={loadList}
            empty={<p className="py-3 text-fs-14 text-kn-text-2" data-testid="remit-list-empty">
              {kind !== "semua" ? `Belum ada setoran ${KIND_LABEL[kind]} untuk masa ini.` : "Belum ada setoran untuk masa ini."}</p>}
            columns={[
              { key: "number", header: "Nomor", mobile: "subtitle", render: (d) => <b className="text-kn-action">{d.number}</b> },
              { key: "kind", header: "Jenis", mobile: "title", render: (d) => KIND_LABEL[d.kind] || "—" },
              { key: "paid_date", header: "Tanggal setor", mobile: "subtitle", render: (d) => formatDate(d.paid_date) },
              { key: "amount", header: "Nominal", align: "right", mobile: "amount", render: (d) => <b>{rpSen(d.amount)}</b> },
              { key: "reference", header: "Nomor bukti", mobile: "field", lebar: 180, render: (d) => d.reference || "—" },
              { key: "status", header: "Status", mobile: "badge", render: (d) => <StatusBadge {...statusSetoran(d)} testId={`remit-row-status-${d.id}`} /> },
            ]}
            actions={canVoid ? (d) => bisaBatal(d) && <Button kecil jenis="bahaya" testId={`remit-void-${d.id}`} disabled={busy || !canWrite} onClick={() => batalkan(d)}>Batalkan</Button> : null}
            footer={<KNPager page={page} pageSize={PAGE_SIZE} total={list.total || 0} onChange={setPage} testId="remit-pager" />} />
      </section>

      <RekapSetahun canWrite={canWrite} refreshKey={refreshKey} />

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="remit-detail" maxWidth="max-w-xl"
        title={detail ? `Setoran ${KIND_LABEL[detail.kind] || ""} ${formatPeriod(detail.period)}` : "Setoran"} subtitle={detail?.number || ""} badges={detail && <StatusBadge {...statusSetoran(detail)} />}>
        {detail && (
          <DaftarFakta rows={[
            { label: "Nominal", value: <b>{rpSen(detail.amount)}</b> },
            { label: "Tanggal setor", value: formatDate(detail.paid_date) },
            { label: "Nomor bukti", value: detail.reference },
            { label: "Nomor kas keluar", value: detail.cash_txn_number },
            { label: "Catatan", value: detail.notes },
            { label: "Dicatat oleh", value: detail.created_by },
            detail.void_reason && { label: "Alasan dibatalkan", value: `${detail.void_reason}${detail.void_journal_number ? ` (jurnal pembalik ${detail.void_journal_number})` : ""}` },
          ]} />
        )}
      </DetailPopup>

      <FormModal open={open} onClose={() => setOpen(false)} title="Catat setoran" subtitle={pt} icon={HandCoins}
        testId="remit-form" onSubmit={simpan} submitLabel="Catat setoran" busy={busy} submitDisabled={blokRekening}
        error={formErr}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div><label className="field-label">Jenis <span className="req">*</span></label>
            <KNSelect data-testid="remit-form-kind" value={form.kind} className="field"
              onValueChange={(v) => { const s = sisaUntuk(v, form.period); ubah({ kind: v, amount: s > 0 ? String(s) : form.amount }); }}
              options={[{ value: "bpjs", label: "BPJS" }, { value: "pph21", label: "PPh 21" }]} /></div>
          <div><label className="field-label">Masa <span className="req">*</span></label>
            <KNSelect data-testid="remit-form-period" value={form.period} className="field" onValueChange={(v) => ubah({ period: v })} options={monthOpts} /></div>
          <div><label className="field-label">Nominal (Rp) <span className="req">*</span></label>
            <MoneyInput testId="remit-form-amount" className="field" value={form.amount || ""} onChange={(v) => ubah({ amount: v })} />
            {sisaUntuk(form.kind, form.period) != null && <p className="mt-1 text-fs-13 text-kn-text-2">Sisa kewajiban: {rpSen(sisaUntuk(form.kind, form.period))}</p>}</div>
          <div><label className="field-label">Tanggal setor <span className="req">*</span></label>
            <KNDatePicker data-testid="remit-form-date" value={form.paid_date || ""} onChange={(v) => ubah({ paid_date: v })} clearable={false} />
            <p className="mt-1 text-fs-13 text-kn-text-2">Tanggal ini menjadi tanggal jurnal.</p></div>
          <div className="sm:col-span-2">
            <CashAccountField entityId={selectedEntity} cashType={form.cash_type} value={acc} onChange={setAcc} onState={setAccState} testId="remit-form-account" />
            {blokRekening && <p className="mt-1 text-fs-13 text-kn-danger-text" data-testid="remit-form-account-why">{cashAccountBlockReason(accState)}</p>}</div>
          <div><label className="field-label">Nomor bukti setor</label>
            <input data-testid="remit-form-ref" className="field" value={form.reference || ""} onChange={(e) => ubah({ reference: e.target.value })} placeholder="Contoh: NTPN / nomor bukti bank" /></div>
          <div><label className="field-label">Catatan</label>
            <input data-testid="remit-form-notes" className="field" value={form.notes || ""} onChange={(e) => ubah({ notes: e.target.value })} /></div>
        </div>
      </FormModal>
    </div>
  );
}
