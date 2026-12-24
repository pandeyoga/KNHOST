import { useEffect, useMemo, useState } from "react";
import { useEscapeClose } from "../../../utils/escapeLayers";
import { AlertTriangle, BellRing, CheckCircle2, PhoneCall, Trophy, X } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import { formatCurrency, isMasked, sumMoney, todayWib } from "../../../utils/formatters";
import { markReminded, TEKS_CO_SALES } from "../../crm/collectionMark";   // satu jalur tandai-diingatkan
import { PromiseFields, promiseError } from "../../crm/promiseUi";   // CR-T5 — janji bayar wajib bertanggal & bernominal
import MyIncentiveCard, { bulanIni } from "../../incentive/MyIncentiveCard";   // KM-T5
import { MODE_TANPA_MESIN } from "../../incentive/incentiveModes";   // KA-9 — satu tempat konstanta mode

const fmtDate = (s) => (s ? new Date(s).toLocaleDateString("id-ID", { day: "2-digit", month: "short", year: "2-digit" }) : "-");
const thisMonth = () => todayWib().slice(0, 7);   // bulan berjalan WIB (dulu potongan ISO UTC)
const errOf = (e, fb) => { const d = e?.response?.data?.detail; return (typeof d === "string" ? d : d?.message) || fb; };
const OUTCOMES = [{ value: "contacted", label: "Dihubungi" }, { value: "promised", label: "Dijanjikan bayar" },
  { value: "paid", label: "Sudah bayar" }, { value: "no_response", label: "Tak respon" }, { value: "escalated", label: "Eskalasi" }];

/** Penagihan & Target versi HP: pengingat tagih (tandai/follow-up) + kartu "Capaian & Insentif Saya" (KM-T5), peringkat
 *  saya, dan — hanya di PT yang masih memakai komisi otomatis — rincian komisi & riwayatnya. */
export default function MobileCollectionTargets({ selectedEntity, initialTab = "collection" }) {
  const [tab, setTab] = useState(initialTab);
  return (
    <div className="space-y-2 p-3" data-testid="m-collect-targets">
      <div className="grid grid-cols-2 gap-1 rounded-xl bg-[#F2F3F5] p-1">
        {[["collection", "Penagihan"], ["targets", "Target & Insentif"]].map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} data-testid={`m-ct-tab-${k}`}
            className={`rounded-lg py-2 text-[12.5px] font-semibold ${tab === k ? "bg-white text-[#0058CC] shadow-sm" : "text-[#6B6B73]"}`}>{l}</button>
        ))}
      </div>
      {tab === "collection" ? <Collection selectedEntity={selectedEntity} /> : <Targets selectedEntity={selectedEntity} />}
    </div>
  );
}

function Kpi({ label, value, tone = "", testId }) {
  // KM-T5 — huruf ≥ 12 px di HP 390 px (dulu 9,5 px); nominal tidak patah (pecah hanya di antara kata).
  return (
    <div className="m-card p-2.5" data-testid={testId}>
      <p className="text-fs-12 font-semibold uppercase tracking-wide text-kn-text-2">{label}</p>
      <p className={`text-fs-13 font-bold tabular-nums ${tone}`}>{value}</p>
    </div>
  );
}

function Collection({ selectedEntity }) {
  const [rows, setRows] = useState(null);
  const [mode, setMode] = useState("all");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState("");
  const [fu, setFu] = useState(null);
  const load = () => {
    const params = { days_ahead: 60 };
    if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
    axios.get(`${API}/collection-reminders`, { params }).then((r) => setRows(Array.isArray(r.data) ? r.data : []))
      .catch((e) => { setRows([]); setMsg({ ok: false, text: errOf(e, "Gagal memuat pengingat tagih.") }); });
  };
  useEffect(load, [selectedEntity]); // eslint-disable-line react-hooks/exhaustive-deps
  const list = useMemo(() => (mode === "overdue" ? (rows || []).filter((r) => r.overdue) : rows || []), [rows, mode]);
  const t = useMemo(() => ({
    // Tinjauan G3 (susulan 2, M36 d) — sisa per pesanan tersamar → KPI "Rp ••••", bukan "Rp 0" dari NaN.
    ar: sumMoney((rows || []).map((r) => r.outstanding)),
    overdue: sumMoney((rows || []).filter((r) => r.overdue).map((r) => r.outstanding)),
    need: (rows || []).filter((r) => (r.overdue || r.due_soon) && !r.reminded).length,
  }), [rows]);
  const mark = async (r) => {
    setBusy(r.order_id); setMsg(null);
    try {
      await markReminded(r);
      setMsg({ ok: true, text: `${r.customer_name} ditandai sudah diingatkan.` }); load();
    } catch (e) { setMsg({ ok: false, text: errOf(e, "Gagal menandai.") }); } finally { setBusy(""); }
  };
  return (
    <div className="space-y-2" data-testid="m-collection">
      <div className="grid grid-cols-3 gap-1.5">
        <Kpi label="Tagihan ≤ 60 hr" value={formatCurrency(t.ar)} testId="m-collection-total" />
        <Kpi label="Lewat tempo" value={formatCurrency(t.overdue)} tone="text-[#C0392B]" testId="m-collection-overdue" />
        <Kpi label="Perlu diingatkan" value={t.need} tone={t.need ? "text-[#B45309]" : ""} testId="m-collection-need" />
      </div>
      {/* UAT 24 Okt (audit UI HP) — angka ini sengaja BUKAN total piutang Beranda: daftar tagih hanya memuat pesanan
          yang sudah ber-Surat Jalan (punya jatuh tempo, keputusan Q-05a) dan jatuh tempo ≤ 60 hari. */}
      <p className="text-[11px] m-muted" data-testid="m-collection-scope">
        Hanya pesanan yang sudah dikirim (ber-Surat Jalan) dengan jatuh tempo ≤ 60 hari. Total piutang pelanggan ada di Beranda.
      </p>
      <div className="flex gap-1.5">
        {[["all", "Semua aktif"], ["overdue", "Lewat tempo"]].map(([k, l]) => (
          <button key={k} onClick={() => setMode(k)} data-testid={`m-collection-mode-${k}`}
            className={`rounded-full border px-3 py-1.5 text-[11.5px] font-semibold ${mode === k ? "border-[#0058CC] bg-[#0058CC] text-white" : "border-[#E5E5EA] bg-white"}`}>{l}</button>
        ))}
      </div>
      {msg && <div className={`notice-bar ${msg.ok ? "success" : "danger"} text-xs`} data-testid="m-collection-msg">{msg.text}</div>}
      {rows === null && <p className="p-6 text-center text-sm m-muted">Memuat…</p>}
      {rows && !list.length && <p className="p-6 text-center text-sm m-muted" data-testid="m-collection-empty">Tidak ada tagihan {mode === "overdue" ? "lewat tempo" : "aktif"}.</p>}
      {list.map((r) => (
        <div key={r.order_id} className="m-card p-3" data-testid={`m-collection-row-${r.order_id}`}>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="truncate text-[13px] font-bold">{r.customer_name}</p>
              <p className="text-[11px] m-muted">{r.order_number} · jatuh tempo {fmtDate(r.due_date)}</p>
              {r.via_own_order && <span className="mt-0.5 inline-block rounded bg-[#EEF4FF] px-1.5 text-[9.5px] font-semibold text-[#0058CC]" data-testid={`m-collection-own-${r.order_id}`}>Pesanan Anda · pelanggan sales lain</span>}
              {r.peran_tagih === "co_sales" && <p className="mt-0.5 text-fs-12 text-kn-text-2" data-testid={`m-collection-cosales-${r.order_id}`}>{TEKS_CO_SALES}</p>}
            </div>
            <div className="text-right">
              <p className="text-[13px] font-bold tabular-nums">{formatCurrency(r.outstanding)}</p>
              {r.overdue
                ? <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-[#C0392B]"><AlertTriangle size={10} /> telat {r.days_late} hari</span>
                : <span className="text-[10.5px] m-muted">{Math.abs(r.days_late)} hari lagi</span>}
            </div>
          </div>
          {r.peran_tagih !== "co_sales" && <div className="mt-2 flex gap-2">
            {r.reminded
              ? <span className="flex flex-1 items-center justify-center gap-1 rounded-lg bg-[#E6F6EC] py-2 text-[11.5px] font-semibold text-[#1B7F4B]" data-testid={`m-collection-reminded-${r.order_id}`}><CheckCircle2 size={13} /> Sudah diingatkan</span>
              : <button className="flex flex-1 items-center justify-center gap-1 rounded-lg border border-[#B45309] py-2 text-[11.5px] font-semibold text-[#B45309]" disabled={busy === r.order_id} onClick={() => mark(r)} data-testid={`m-collection-mark-${r.order_id}`}><BellRing size={13} /> {busy === r.order_id ? "…" : "Tandai diingatkan"}</button>}
            <button className="flex flex-1 items-center justify-center gap-1 rounded-lg border border-[#0058CC] py-2 text-[11.5px] font-semibold text-[#0058CC]" onClick={() => setFu(r)} data-testid={`m-collection-followup-${r.order_id}`}><PhoneCall size={13} /> Catat hasil</button>
          </div>}
        </div>
      ))}
      {fu && <FollowupSheet row={fu} onClose={() => setFu(null)} onDone={(m) => { setFu(null); setMsg({ ok: true, text: m }); load(); }} />}
    </div>
  );
}

function FollowupSheet({ row, onClose, onDone }) {
  const [note, setNote] = useState("");
  const [outcome, setOutcome] = useState("contacted");
  // sisa tersamar ("••••") tidak diisikan ke nominal janji — isian kosong, pengguna mengetik nominal yang dijanjikan
  const [janji, setJanji] = useState({ date: "", amount: row.outstanding && !isMasked(row.outstanding) ? String(row.outstanding) : "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    const salah = outcome === "promised" ? promiseError(janji.date, janji.amount) : "";
    if (salah) { setErr(salah); return; }
    setBusy(true); setErr("");
    const extra = outcome === "promised" ? { promise_date: janji.date, promise_amount: Number(janji.amount) } : {};
    try {
      await axios.post(`${API}/customers/${row.customer_id}/followups`, { customer_id: row.customer_id, order_id: row.order_id, note, outcome, ...extra });
      onDone(`Follow-up untuk ${row.customer_name} dicatat.`);
    } catch (e) { setErr(errOf(e, "Gagal menyimpan.")); setBusy(false); }
  };
  useEscapeClose(true, onClose, busy);   // Esc / tombol Kembali HP menutup lembar ini, bukan aplikasinya
  return (
    <div className="m-sheet-wrap" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }} data-testid="m-collection-fu-sheet">
      <div className="m-sheet">
        <div className="m-sheet-grip" />
        <div className="flex items-center justify-between px-4 pb-2">
          <p className="text-[14px] font-bold">Hasil follow-up · {row.customer_name}</p>
          <button onClick={onClose} aria-label="Tutup"><X size={18} /></button>
        </div>
        <div className="m-sheet-scroll space-y-2 px-4">
          <p className="text-[11px] m-muted">{row.order_number} · {formatCurrency(row.outstanding)}{row.overdue ? ` · telat ${row.days_late} hari` : ""}</p>
          <KNSelect value={outcome} onValueChange={setOutcome} options={OUTCOMES} data-testid="m-collection-fu-outcome" />
          {outcome === "promised" && (
            <PromiseFields touch date={janji.date} amount={janji.amount} testIdPrefix="m-collection-fu-promise"
              onDate={(v) => setJanji((j) => ({ ...j, date: v || "" }))} onAmount={(v) => setJanji((j) => ({ ...j, amount: v }))} />
          )}
          <textarea className="w-full rounded-xl border border-[#E5E5EA] p-2.5 text-sm" rows={3} placeholder="Hasil kontak penagihan…" value={note} onChange={(e) => setNote(e.target.value)} data-testid="m-collection-fu-note" />
          {err && <p className="text-[11px] text-[#C62828]" data-testid="m-collection-fu-error">{err}</p>}
          <button className="primary-button w-full justify-center py-3" disabled={busy || !note.trim()} onClick={go} data-testid="m-collection-fu-submit">{busy ? "Menyimpan…" : "Simpan"}</button>
        </div>
      </div>
    </div>
  );
}

function Targets({ selectedEntity }) {
  // KM-T5 — satu pemilih bulan (di kartu); kartu melapor sakelar PT (`mode`). Komisi otomatis (`/sales/commission`) hanya
  // dipanggil untuk PT yang belum beralih ke Lembar Insentif — PT bermode `sheet`/`off` menolaknya (409).
  const [period, setPeriod] = useState(bulanIni());
  const [kartu, setKartu] = useState(null);
  const [rank, setRank] = useState(null);
  // G2-B (N1-a) — kartu tahunan hanya Capaian (komisi otomatis per bulan)
  const otomatis = !!kartu && !MODE_TANPA_MESIN.includes(kartu.mode) && kartu.period_type !== "year";
  useEffect(() => {
    const entity_id = selectedEntity && selectedEntity !== "all" ? selectedEntity : undefined;
    axios.get(`${API}/sales/my-rank`, { params: { period, entity_id } }).then((r) => setRank(r.data)).catch(() => setRank(null));
  }, [period, selectedEntity]);
  return (
    <div className="space-y-2" data-testid="m-targets">
      <MyIncentiveCard variant="mobile" period={period} onPeriodChange={setPeriod} onLoaded={setKartu} testId="m-targets-card" />
      <div className="m-card flex items-center gap-3 p-3" data-testid="m-targets-rank">
        <Trophy size={22} className="text-kn-warning-text" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="text-fs-12 font-semibold uppercase text-kn-text-2">Peringkat saya</p>
          <p className="text-fs-14 font-bold" data-testid="m-targets-rank-value">
            {/* tinjauan G3 (putaran terakhir) — penjualan tersamar: peringkat tetap tampil, nominal "Rp ••••" */}
            {rank && rank.rank && isMasked(rank.total_sales) ? `#${rank.rank} dari ${rank.total} sales · penjualan Rp ••••`
              : rank && rank.rank && Number(rank.total_sales) > 0 ? `#${rank.rank} dari ${rank.total} sales` : "Belum ada penjualan periode ini"}</p>
        </div>
      </div>
      {otomatis && <KomisiOtomatis period={period} selectedEntity={selectedEntity} capaian={kartu.achievement || {}} />}
    </div>
  );
}

/** G2-B (N1-a, D-05) — meter "Pencapaian target penagihan" memakai SATU angka capaian: Capaian kartu "Capaian & Insentif
 *  Saya" (uang masuk ÷ target pencairan), bukan `achievement_pct` KPI mesin. */
export function capaianPenagihan(capaian) {
  const a = capaian || {};
  const pct = a.pct_pencairan === null || a.pct_pencairan === undefined ? 0 : Number(a.pct_pencairan);
  return { pct, uang: Number(a.uang_masuk || 0), target: Number(a.target_collection || 0) };
}

function KomisiOtomatis({ period, selectedEntity, capaian }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setData(null); setErr("");
    const entity_id = selectedEntity && selectedEntity !== "all" ? selectedEntity : undefined;
    Promise.all([
      axios.get(`${API}/sales/commission`, { params: { period, entity_id } }),
      axios.get(`${API}/sales/commission-history`, { params: { period_type: "month", anchor: period, count: 6, entity_id } }),
    ]).then(([c, h]) => setData({ c: c.data, h: Array.isArray(h.data) ? h.data : [] }))
      .catch((e) => setErr(errOf(e, "Gagal memuat komisi otomatis.")));
  }, [period, selectedEntity]);
  const c = data?.c || {};
  const k = c.kpi || {};
  const cap = capaianPenagihan(capaian);
  const pct = Math.max(0, Math.min(100, cap.pct));
  const maxH = Math.max(1, ...(data?.h || []).map((x) => Number(x.base_amount ?? x.total_sales ?? 0)));
  return (
    <div className="space-y-2" data-testid="m-targets-auto">
      {err && <div className="notice-bar danger text-xs" data-testid="m-targets-error">{err}</div>}
      {!data && !err && <p className="p-6 text-center text-sm m-muted">Memuat…</p>}
      {data && (<>
        <div className="m-card p-3" data-testid="m-targets-progress">
          <div className="flex items-end justify-between">
            <div><p className="text-fs-12 font-semibold uppercase text-kn-text-2">Pencapaian target penagihan</p>
              <p className="text-fs-20 font-bold tabular-nums" data-testid="m-targets-pct">{cap.pct.toFixed(1)}%</p></div>
            <p className="text-right text-fs-12 m-muted"><span className="whitespace-nowrap">{formatCurrency(cap.uang)}</span><br />dari <span className="whitespace-nowrap">{formatCurrency(cap.target)}</span></p>
          </div>
          <div className="mt-2 h-2 rounded-full bg-kn-neutral-soft"><div className="h-2 rounded-full bg-kn-action" style={{ width: `${pct}%` }} /></div>
          {!cap.target && <p className="mt-1 text-fs-12 text-kn-warning-text">Target periode ini belum diatur manajer.</p>}
        </div>
        {c.penerima && c.penerima.dibayar === false && (
          <div className="notice-bar warning text-fs-12" data-testid="m-targets-not-paid">
            Komisi ini tidak dibayar lewat gaji PT ini: {c.penerima.pesan}
          </div>
        )}
        <div className="grid grid-cols-2 gap-1.5">
          <Kpi label={c.penerima && c.penerima.dibayar === false ? "Komisi (tidak dibayar)" : "Komisi (perkiraan)"}
            value={formatCurrency(c.total_incentive || 0)}
            tone={c.penerima && c.penerima.dibayar === false ? "text-kn-text-2" : "text-kn-success-text"} testId="m-targets-incentive" />
          <Kpi label="Proyeksi akhir bulan" value={formatCurrency(c.projection_full || 0)} testId="m-targets-projection" />
          <Kpi label="Penjualan" value={formatCurrency(k.total_sales || 0)} testId="m-targets-sales" />
          <Kpi label="Tertagih" value={`${formatCurrency(k.total_collected || 0)} · ${Number(k.collection_rate || 0).toFixed(0)}%`} testId="m-targets-collected" />
          <Kpi label="Piutang" value={formatCurrency(k.ar_outstanding || 0)} testId="m-targets-ar" />
          <Kpi label="Lewat tempo" value={formatCurrency(k.overdue_amount || 0)} tone="text-kn-danger-text" testId="m-targets-overdue" />
        </div>
        {(c.breakdown || []).length > 0 && (
          <div className="m-card p-3" data-testid="m-targets-breakdown">
            <p className="mb-1 text-fs-12 font-semibold uppercase text-kn-text-2">Rincian komisi</p>
            {c.breakdown.slice(0, 8).map((b, i) => (
              <p key={i} className="flex justify-between gap-2 text-fs-13"><span className="truncate">{b.name || b.category || b.sku || "-"}</span>
                <span className="shrink-0 whitespace-nowrap tabular-nums">{formatCurrency(b.commission ?? b.amount ?? 0)}</span></p>
            ))}
          </div>
        )}
        {data.h.length > 0 && (
          <div className="m-card p-3" data-testid="m-targets-history">
            <p className="mb-2 text-fs-12 font-semibold uppercase text-kn-text-2">6 bulan terakhir</p>
            <div className="flex h-24 items-end gap-1.5">
              {data.h.map((x, i) => {
                const v = Number(x.base_amount ?? x.total_sales ?? 0);
                return (
                  <div key={i} className="flex flex-1 flex-col items-center gap-1">
                    <div className="w-full rounded-t bg-kn-action" style={{ height: `${Math.max(3, (v / maxH) * 80)}px`, opacity: i === data.h.length - 1 ? 1 : 0.45 }} title={formatCurrency(v)} />
                    <span className="text-fs-12 m-muted">{String(x.period || x.label || "").slice(5) || i + 1}</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </>)}
    </div>
  );
}
