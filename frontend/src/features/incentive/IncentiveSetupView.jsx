/**
 * IncentiveSetupView — KM-T1 · SDM › Kinerja & Insentif › **Target Sales** (view `incentive-setup`).
 *
 * Target per sales, per jenis periode (bulan, triwulan, tahun; tiap jenis angka tersendiri), diisi langsung di tabel lalu
 * disimpan sekaligus. G7-L5 — komponen insentif, definisi angka, pencocokan, dan kesiapan beralih pindah ke tab **Aturan
 * Insentif** (`IncentiveRulesView`, view `incentive-rules`).
 *
 * Sumber: GET/PUT /api/incentive/targets · POST /api/incentive/targets/copy. Lihat = `incentive.view`; ubah =
 * `incentive.configure` (`can`, bukan nama peran). Mode "Semua PT" hanya baca: tombol simpan mati dan alasannya tertulis (L4).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Copy } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import MoneyInput from "../../components/MoneyInput";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDate, formatPeriod, todayWib } from "../../utils/formatters";
import { entityFullById } from "../../utils/entityLabel";
import { canCurrent } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";

export const TEKS_SEMUA_PT = "Pilih satu PT untuk mengatur target.";
export const TEKS_TANPA_IZIN = "Mengatur target dan komponen butuh akses Konfigurasi di modul Kinerja & Insentif.";
export const KETERANGAN_TARGET = "Target triwulan dan tahun adalah angka tersendiri, tidak dijumlah dari target bulanan.";
const JENIS = [{ value: "month", label: "Bulan" }, { value: "quarter", label: "Triwulan" }, { value: "year", label: "Tahun" }];
const ROMAWI = ["I", "II", "III", "IV"];

/** Alasan tombol ubah mati (ditulis di samping tombol — bukan tooltip). "" = boleh. */
export function alasanTidakBisaAtur({ canWrite, canConfigure }) {
  if (!canWrite) return TEKS_SEMUA_PT;
  if (!canConfigure) return TEKS_TANPA_IZIN;
  return "";
}

/** Label periode untuk manusia: "Oktober 2026" · "Triwulan IV 2026" · "Tahun buku 2026". */
export function labelPeriode(type, p) {
  if (!p) return "—";
  if (type === "quarter") { const q = Number(String(p).slice(-1)); return `Triwulan ${ROMAWI[q - 1] || q} ${String(p).slice(0, 4)}`; }
  if (type === "year") return `Tahun buku ${p}`;
  return formatPeriod(p);
}

/** Pilihan periode di sekitar periode berjalan `cur` (jenis `type`). */
export function pilihanPeriode(type, cur) {
  const y = Number(String(cur || todayWib()).slice(0, 4)) || new Date().getFullYear();
  const out = [];
  if (type === "quarter") {
    for (let yy = y - 1; yy <= y + 1; yy += 1) for (let q = 1; q <= 4; q += 1) out.push(`${yy}-Q${q}`);
  } else if (type === "year") {
    for (let yy = y - 2; yy <= y + 1; yy += 1) out.push(String(yy));
  } else {
    const m0 = Number(String(cur || todayWib()).slice(5, 7)) || 1;
    for (let k = -12; k <= 3; k += 1) {
      const idx = y * 12 + (m0 - 1) + k;
      out.push(`${Math.floor(idx / 12)}-${String((idx % 12) + 1).padStart(2, "0")}`);
    }
  }
  if (cur && !out.includes(cur)) out.push(cur);
  return out.sort().reverse().map((v) => ({ value: v, label: labelPeriode(type, v) }));
}

/** Bilangan bulat (jumlah orang): hanya angka yang diterima. */
const digit = (s) => String(s || "").replace(/[^\d]/g, "");

/** Baris tabel target = daftar sales PT ∪ target yang sudah tersimpan. */
export function barisTarget(roster, items) {
  const by = {};
  (items || []).forEach((t) => { by[t.sales_id] = t; });
  const rows = (roster || []).map((s) => ({ sales_id: s.id, sales_name: s.name, ...(by[s.id] || {}) }));
  (items || []).filter((t) => !(roster || []).some((s) => s.id === t.sales_id))
    .forEach((t) => rows.push({ ...t }));
  return rows.map((r) => ({
    sales_id: r.sales_id, sales_name: r.sales_name || "—", entity_id: r.entity_id || "",
    target_sales_amount: r.target_sales_amount == null ? "" : String(Math.round(Number(r.target_sales_amount))),
    target_collection_amount: r.target_collection_amount == null ? "" : String(Math.round(Number(r.target_collection_amount))),
    target_new_customers: r.target_new_customers == null ? "" : String(r.target_new_customers),
    notes: r.notes || "", saved: !!r.id, dirty: false,
  }));
}

// ── Bagian 1 — Target ────────────────────────────────────────────────────────────────────────────────────────────
export default function IncentiveSetupView() {
  const { canWrite, selectedEntity: entity, entities } = useEntityScope();
  const canConfigure = canCurrent("incentive", "configure");
  const pt = entityFullById(entities, entity, "PT ini");
  const [jenis, setJenis] = useState("month");
  const [periode, setPeriode] = useState("");
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const [rows, setRows] = useState([]);
  const [cari, setCari] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [saveErr, setSaveErr] = useState("");

  const load = useCallback(async () => {
    setState("loading");
    try {
      const r = await axios.get(`${API}/incentive/targets`, { params: { period_type: jenis, period: periode || undefined } });
      setData(r.data); setRows(barisTarget(r.data?.roster, r.data?.items)); setErr(""); setState("ready");
      if (!periode && r.data?.period) setPeriode(r.data.period);
    } catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, [jenis, periode]);
  useEffect(() => { load(); }, [load, entity]);

  const alasan = alasanTidakBisaAtur({ canWrite, canConfigure });
  const ubah = (sid, patch) => setRows((rs) => rs.map((r) => (r.sales_id === sid ? { ...r, ...patch, dirty: true } : r)));
  const tampil = useMemo(() => {
    const q = cari.trim().toLowerCase();
    return q ? rows.filter((r) => r.sales_name.toLowerCase().includes(q)) : rows;
  }, [rows, cari]);
  const kotor = rows.filter((r) => r.dirty);

  const simpan = async () => {
    setBusy(true); setSaveErr(""); setMsg("");
    let ok = 0;
    const gagal = [];
    for (const r of kotor) {
      try {
        await axios.put(`${API}/incentive/targets`, {
          sales_id: r.sales_id, period_type: data.period_type, period: data.period,
          target_sales_amount: Number(r.target_sales_amount || 0), target_collection_amount: Number(r.target_collection_amount || 0),
          target_new_customers: Number(r.target_new_customers || 0), notes: r.notes || "" });
        ok += 1;
      } catch (e) { gagal.push(`${r.sales_name}: ${apiErrorText(e) || "gagal disimpan"}`); }
    }
    setBusy(false);
    if (ok) setMsg(`${ok} target ${labelPeriode(data.period_type, data.period)} tersimpan untuk ${pt}.`);
    if (gagal.length) setSaveErr(gagal.join(" · "));
    await load();
  };
  const salin = async () => {
    const dari = labelPeriode(data.period_type, data.previous_period);
    const ke = labelPeriode(data.period_type, data.period);
    const ok = await askConfirm({ title: `Salin target ${dari} ke ${ke}?`,
      message: `Target ${dari} di ${pt} disalin ke ${ke}. Sales yang sudah punya target ${ke} dilewati.`, confirmLabel: "Salin target" });
    if (!ok) return;
    setBusy(true); setSaveErr(""); setMsg("");
    try {
      const r = await axios.post(`${API}/incentive/targets/copy`, { period_type: data.period_type, from_period: data.previous_period, to_period: data.period });
      setMsg(`${r.data?.copied || 0} target disalin dari ${dari}; ${r.data?.skipped || 0} dilewati karena sudah ada.`);
      await load();
    } catch (e) { setSaveErr(apiErrorText(e) || "Target gagal disalin."); } finally { setBusy(false); }
  };

  const isian = (r, f, id, label, uang) => (uang ? (
    <MoneyInput testId={`ins-target-${id}-${r.sales_id}`} className="field text-right !w-36" disabled={!!alasan} ribuan showPreview={false}
      value={r[f]} onChange={(v) => ubah(r.sales_id, { [f]: v })} aria-label={`${label} ${r.sales_name}`} />
  ) : (
    <input data-testid={`ins-target-${id}-${r.sales_id}`} className="field text-right tabular-nums !w-20" inputMode="numeric" disabled={!!alasan}
      value={r[f]} onChange={(e) => ubah(r.sales_id, { [f]: digit(e.target.value) })} aria-label={`${label} ${r.sales_name}`} />
  ));
  const siap = state === "ready";
  return (
    <div data-testid="incentive-setup-view">
      <EntityScopeBanner testId="ins-scope" />
      <ListToolbar testId="ins-target-actions" count={siap && rows.length > 0
        ? <span data-testid="ins-target-count">{tampil.length} dari {rows.length} sales, {rows.filter((r) => r.saved).length} sudah bertarget</span> : null}
        actions={(
          <>
            <Button icon={Copy} testId="ins-target-copy" disabled={!!alasan || busy || !siap} onClick={salin}>Salin dari periode sebelumnya</Button>
            <Button jenis="utama" testId="ins-target-save" disabled={!!alasan || busy || kotor.length === 0 || !siap} sibuk={busy} onClick={simpan}>
              {kotor.length ? `Simpan (${kotor.length})` : "Simpan"}</Button>
          </>
        )}>
        <FilterSelect testId="ins-target-type" ariaLabel="Jenis periode" value={jenis} options={JENIS.map((o) => ({ key: o.value, label: o.label }))} className="!min-w-[110px]"
          onChange={(v) => { setJenis(v); setPeriode(""); }} />
        <FilterSelect testId="ins-target-period" ariaLabel="Periode" value={periode} onChange={setPeriode}
          options={pilihanPeriode(jenis, periode || (data?.period_type === jenis ? data?.period : "")).map((o) => ({ key: o.value, label: o.label }))} />
        <SearchInput className="sm:!max-w-[200px]" testId="ins-target-search" placeholder="Cari sales" ariaLabel="Cari sales" value={cari} onChange={setCari} />
      </ListToolbar>
      <p className="mb-2 text-fs-13 text-kn-text-2">
        {data?.bounds && <span data-testid="ins-target-bounds">{formatDate(data.bounds.start)} sampai {formatDate(data.bounds.end)}. </span>}
        <span data-testid="ins-target-note">{KETERANGAN_TARGET}</span>{" "}
        {alasan ? <b data-testid="ins-target-why">{alasan}</b> : siap && (
          <span data-testid="ins-target-dirty">{kotor.length > 0 ? <b className="text-kn-warning-text">{kotor.length} baris belum disimpan.</b> : "Belum ada perubahan."}</span>)}
      </p>
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="ins-target-msg" />
      {saveErr && <ErrorNotice testId="ins-target-save-error" message={saveErr} />}
      {state === "error" ? (
        <ErrorNotice testId="ins-target-error" message={`Target tidak bisa dimuat. ${err}`.trim()} onRetry={load} />
      ) : (
        <ResponsiveTable testId="ins-target-table" rows={siap || rows.length ? tampil : []} loading={state === "loading"} what="target" rowKey={(r) => `${r.entity_id}:${r.sales_id}`}
          rowTestId={(r) => `ins-target-row-${r.sales_id}`} filtered={Boolean(cari.trim()) && rows.length > 0} onReset={() => setCari("")}
          empty={cari.trim() && rows.length ? "Tidak ada sales yang cocok." : data?.all_pt ? `Belum ada target ${labelPeriode(data.period_type, data.period)} di PT mana pun.` : `Belum ada sales di ${pt}.`}
          columns={[
            { key: "sales_name", header: "Sales", mobile: "title", render: (r) => <b>{r.sales_name}</b> },
            data?.all_pt && { key: "entity_id", header: "PT", mobile: "subtitle", render: (r) => entityFullById(entities, r.entity_id, "") },
            { key: "omzet", header: "Target omzet (Rp)", align: "right", render: (r) => isian(r, "target_sales_amount", "sales", "Target omzet", true) },
            { key: "pencairan", header: "Target pencairan (Rp)", align: "right", render: (r) => isian(r, "target_collection_amount", "coll", "Target pencairan", true) },
            { key: "baru", header: "Pelanggan baru", align: "right", render: (r) => isian(r, "target_new_customers", "new", "Target pelanggan baru", false) },
            { key: "notes", header: "Catatan", lebar: 320, render: (r) => (
              <input data-testid={`ins-target-notes-${r.sales_id}`} className="field w-full" disabled={!!alasan} value={r.notes}
                onChange={(e) => ubah(r.sales_id, { notes: e.target.value })} aria-label={`Catatan ${r.sales_name}`} />) },
          ]} />
      )}
    </div>
  );
}
