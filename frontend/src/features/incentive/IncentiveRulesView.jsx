/**
 * IncentiveRulesView — SDM › Kinerja & Insentif › **Aturan Insentif** (view `incentive-rules`; G7-L5, dulu bagian bawah layar
 * Target & Aturan `incentive-setup`, izinnya sama).
 *
 * Per PT: **Komponen insentif** (daftar, isian baku) · **Definisi angka** (satu baris per pilihan Pusat Pengaturan, berversi) ·
 * **Pencocokan angka** (omzet dan buku besar, pencairan dan kas masuk; daftar penyebab selisih) · **Kesiapan beralih ke Lembar
 * Insentif** (KM-T4: hanya memeriksa; sakelarnya di Pusat Pengaturan, titik henti H5) · tautan ke Skema & Tarif (KA-9).
 *
 * Sumber: GET/POST/PATCH /api/incentive/components · GET /api/incentive/definitions/current · GET
 * /api/incentive/reconciliation?period · POST /api/incentive/facts/rebuild · GET /api/incentive/switch-readiness.
 * Lihat = `incentive.view`; ubah = `incentive.configure`. Mode "Semua PT" hanya baca, alasannya tertulis (L4).
 */
import { useCallback, useEffect, useState } from "react";
import { Layers, Plus, RefreshCw, Settings2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import LinkCard from "../../components/LinkCard";
import { HelpTip, ListToolbar } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, formatPeriod, todayWib } from "../../utils/formatters";
import { entityFullById } from "../../utils/entityLabel";
import { canCurrent } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { openConfig } from "../settings/config/configDeepLink";
import { MODE_KEDUANYA, MODE_LEMBAR } from "./incentiveModes";
import { TEKS_SEMUA_PT, alasanTidakBisaAtur, pilihanPeriode } from "./IncentiveSetupView";

export const KOSONG_KOMPONEN = "Belum ada komponen. Tambahkan mis. Insentif Bulanan.";
export const TEKS_PENCOCOKAN_SEMUA_PT = "Pencocokan angka dihitung per PT. Pilih satu PT di pemilih PT (kanan atas).";
const BASIS = [{ value: "month", label: "Bulanan" }, { value: "quarter", label: "Triwulanan" },
  { value: "year", label: "Tahunan" }, { value: "free", label: "Bebas" }];
const KOLOM = [{ value: "omzet", label: "Omzet" }, { value: "pencairan", label: "Pencairan" }, { value: "harga", label: "Kualitas harga" }];

/** Bulan tanpa omzet, kwitansi, dan kas masuk — tampil satu kalimat, bukan deretan Rp 0. */
export function kosongBulan(rec) {
  const om = rec?.omzet || {};
  const pc = rec?.pencairan || {};
  return !om.pesanan && [om.fakta, om.buku, pc.dialokasikan, pc.belum_dialokasikan, pc.kwitansi, pc.kas]
    .every((v) => Math.abs(Number(v) || 0) < 0.5);
}

/** Satu pencocokan: judul + status, lalu dua sampai empat angka yang dibandingkan dan penyebab selisihnya. */
function Cocokan({ testId, judul, ok, selisih, statusId, angka, children }) {
  return (
    <div className="kn-aturan-butir" data-testid={testId}>
      <div className="kn-aturan-baris">
        <span className="kn-aturan-nama font-bold">{judul}</span>
        <StatusBadge testId={statusId} tone={ok ? "success" : "danger"} icon={ok ? "check" : "alert"} label={ok ? "Cocok" : `Selisih ${formatCurrency(Math.abs(Number(selisih) || 0))}`} />
      </div>
      <div className="kn-aturan-isi">
        <dl className="grid grid-cols-2 gap-3 text-fs-13 sm:grid-cols-4">
          {angka.map(([label, value, id]) => <div key={id}><dt className="text-kn-text-2">{label}</dt><dd className="font-semibold tabular-nums" data-testid={id}>{formatCurrency(value)}</dd></div>)}
        </dl>
        {children}
      </div>
    </div>
  );
}

function DaftarPenyebab({ rows, total, render, testId }) {
  if (!rows || rows.length === 0) return null;
  return (
    <div className="mt-2" data-testid={testId}>
      <p className="text-fs-13 font-semibold text-kn-text">Penyebab selisih</p>
      <ul className="mt-1 space-y-1 text-fs-13 text-kn-text-2">
        {rows.slice(0, 10).map((r, i) => <li key={i} className="break-words">{render(r)}</li>)}
      </ul>
      {total > Math.min(rows.length, 10) && <p className="text-fs-13 text-kn-text-2 mt-1">dan {total - Math.min(rows.length, 10)} lainnya.</p>}
    </div>
  );
}

// ── Komponen insentif ─────────────────────────────────────────────────────────────────────────────────────
const KOSONG_FORM = { code: "", name: "", basis_period_type: "month", columns: ["omzet", "pencairan"], taxable: true, is_active: true };

function BagianKomponen({ canWrite, canConfigure, entity, pt }) {
  const [items, setItems] = useState([]);
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(KOSONG_FORM);
  const [editId, setEditId] = useState("");
  const [busy, setBusy] = useState(false);
  const [formErr, setFormErr] = useState("");
  const load = useCallback(async () => {
    setState("loading");
    try { const r = await axios.get(`${API}/incentive/components`); setItems(r.data?.items || []); setErr(""); setState("ready"); }
    catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, []);
  useEffect(() => { load(); }, [load, entity]);
  const alasan = alasanTidakBisaAtur({ canWrite, canConfigure });
  const buka = (c) => {
    setEditId(c ? c.id : ""); setFormErr("");
    setForm(c ? { code: c.code, name: c.name, basis_period_type: c.basis_period_type, columns: c.columns || [], taxable: c.taxable !== false, is_active: c.is_active !== false } : KOSONG_FORM);
    setOpen(true);
  };
  const ubah = (patch) => setForm((f) => ({ ...f, ...patch }));
  const togKolom = (v) => ubah({ columns: form.columns.includes(v) ? form.columns.filter((x) => x !== v) : [...form.columns, v] });
  const simpan = async () => {
    if (!form.code.trim() || !form.name.trim()) { setFormErr("Isi kode dan nama komponen."); return; }
    if (!form.columns.length) { setFormErr("Pilih minimal satu angka yang ditampilkan."); return; }
    setBusy(true);
    try {
      if (editId) await axios.patch(`${API}/incentive/components/${editId}`, form);
      else await axios.post(`${API}/incentive/components`, form);
      setOpen(false); await load();
    } catch (e) { setFormErr(apiErrorText(e) || "Komponen gagal disimpan."); } finally { setBusy(false); }
  };
  return (
    <section className="mb-5" data-testid="ins-comp">
      <ListToolbar testId="ins-comp-bilah" actions={(
        <>
          {alasan && <span className="text-fs-12 text-kn-text-2" data-testid="ins-comp-why">{alasan === TEKS_SEMUA_PT ? "Pilih satu PT untuk menambah komponen." : alasan}</span>}
          <Button jenis="utama" icon={Plus} testId="ins-comp-add" disabled={!!alasan} onClick={() => buka(null)}>Tambah komponen</Button>
        </>
      )}>
        <h2 className="kn-aturan-judul !mb-0 flex items-center gap-1.5">Komponen insentif
          <HelpTip label="Komponen insentif" text={`Jenis insentif yang dipakai ${pt}, mis. insentif bulanan atau triwulanan. Nominalnya diputuskan di lembar insentif, bukan di sini.`} /></h2>
      </ListToolbar>
      {state === "error" ? (
        <ErrorNotice testId="ins-comp-error" message={`Komponen tidak bisa dimuat. ${err}`.trim()} onRetry={load} />
      ) : (
        <ResponsiveTable testId="ins-comp-table" rows={state === "ready" ? items : []} loading={state === "loading"} what="komponen" rowTestId={(c) => `ins-comp-row-${c.code}`}
          empty={<EmptyState compact testId="ins-comp-empty" title={KOSONG_KOMPONEN} />}
          columns={[
            { key: "code", header: "Kode", mobile: "subtitle" },
            { key: "name", header: "Nama", mobile: "title", render: (c) => <b>{c.name}</b> },
            { key: "basis_label", header: "Periode dasar" },
            { key: "columns_label", header: "Angka yang ditampilkan", render: (c) => (c.columns_label || []).join(", ") },
            { key: "is_active", header: "Status", mobile: "badge", render: (c) => (
              <StatusBadge testId={`ins-comp-active-${c.code}`} tone={c.is_active ? "success" : "neutral"} icon={c.is_active ? "check" : "ban"} label={c.is_active ? "Aktif" : "Nonaktif"} />) },
          ]}
          actions={(c) => <Button kecil testId={`ins-comp-edit-${c.code}`} disabled={!!alasan} onClick={() => buka(c)}>Ubah</Button>} />
      )}
      <FormModal open={open} onClose={() => setOpen(false)} title={editId ? "Ubah komponen insentif" : "Tambah komponen insentif"} subtitle={pt}
        icon={Layers} testId="ins-comp-form" onSubmit={simpan} submitLabel="Simpan komponen" busy={busy} error={formErr}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div><label className="field-label">Kode <span className="req">*</span></label>
            <input data-testid="ins-comp-form-code" className="field font-mono" value={form.code} maxLength={24}
              onChange={(e) => ubah({ code: e.target.value.toUpperCase() })} placeholder="Contoh: IB" />
            <p className="text-fs-12 text-kn-text-2 mt-1">Huruf besar, angka, garis bawah, atau tanda hubung. Unik di {pt}.</p></div>
          <div><label className="field-label">Nama <span className="req">*</span></label>
            <input data-testid="ins-comp-form-name" className="field" value={form.name} onChange={(e) => ubah({ name: e.target.value })} placeholder="Contoh: Insentif Bulanan" /></div>
          <div><label className="field-label">Periode dasar <span className="req">*</span></label>
            <KNSelect data-testid="ins-comp-form-basis" value={form.basis_period_type} className="field" options={BASIS} onValueChange={(v) => ubah({ basis_period_type: v })} /></div>
          <div><span className="field-label">Angka yang ditampilkan <span className="req">*</span></span>
            <div className="flex flex-wrap gap-3 pt-1">
              {KOLOM.map((k) => (
                <label key={k.value} className="flex items-center gap-1 text-fs-13">
                  <input type="checkbox" data-testid={`ins-comp-form-col-${k.value}`} checked={form.columns.includes(k.value)} onChange={() => togKolom(k.value)} />{k.label}</label>))}
            </div></div>
          <label className="flex items-center gap-2 text-fs-13"><input type="checkbox" data-testid="ins-comp-form-taxable" checked={form.taxable} onChange={(e) => ubah({ taxable: e.target.checked })} />Kena pajak (masuk penghasilan bruto PPh 21)</label>
          <label className="flex items-center gap-2 text-fs-13"><input type="checkbox" data-testid="ins-comp-form-active" checked={form.is_active} onChange={(e) => ubah({ is_active: e.target.checked })} />Aktif</label>
        </div>
      </FormModal>
    </section>
  );
}

// ── Definisi angka & pencocokan ───────────────────────────────────────────────────────────────────────────
function BagianDefinisi({ canWrite, canConfigure, entity, pt }) {
  const [def, setDef] = useState(null);
  const [defState, setDefState] = useState("loading");
  const [defErr, setDefErr] = useState("");
  const [bulan, setBulan] = useState(String(todayWib()).slice(0, 7));
  const [rec, setRec] = useState(null);
  const [recState, setRecState] = useState("loading");
  const [recErr, setRecErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const loadDef = useCallback(async () => {
    setDefState("loading");
    try { const r = await axios.get(`${API}/incentive/definitions/current`); setDef(r.data); setDefErr(""); setDefState("ready"); }
    catch (e) { setDefErr(apiErrorText(e) || ""); setDefState("error"); }
  }, []);
  const loadRec = useCallback(async () => {
    setRecState("loading");
    try { const r = await axios.get(`${API}/incentive/reconciliation`, { params: { period: bulan } }); setRec(r.data); setRecErr(""); setRecState("ready"); }
    catch (e) { setRecErr(apiErrorText(e) || ""); setRecState("error"); }
  }, [bulan]);
  useEffect(() => { loadDef(); }, [loadDef, entity]);
  useEffect(() => { loadRec(); }, [loadRec, entity]);
  const alasan = alasanTidakBisaAtur({ canWrite, canConfigure });
  const bangunUlang = async () => {
    const ok = await askConfirm({ title: `Bangun ulang angka insentif sejak ${formatPeriod(bulan)}?`,
      message: `Fakta omzet dan pencairan ${pt} dihitung ulang dari pesanan, surat jalan, nota kredit, dan kwitansi sejak awal ${formatPeriod(bulan)}. Dokumen sumber tidak berubah.`,
      confirmLabel: "Bangun ulang" });
    if (!ok) return;
    setBusy(true); setMsg("");
    try {
      const r = await axios.post(`${API}/incentive/facts/rebuild`, { date_from: `${bulan}-01` });
      setMsg(`Dibangun ulang: ${r.data?.rows_shipment || 0} baris omzet, ${r.data?.rows_collection || 0} baris pencairan.`);
      await loadRec();
    } catch (e) { setRecErr(apiErrorText(e) || "Bangun ulang gagal."); setRecState("error"); } finally { setBusy(false); }
  };
  const om = rec?.omzet;
  const pc = rec?.pencairan;
  return (
    <>
      <section className="mb-5" data-testid="ins-def">
        <h2 className="kn-aturan-judul">Definisi angka</h2>
        {defState === "loading" ? (
          <p className="text-fs-13 text-kn-text-2" role="status" data-testid="ins-def-loading">Memuat definisi…</p>
        ) : defState === "error" ? (
          <ErrorNotice testId="ins-def-error" message={`Definisi angka tidak bisa dimuat. ${defErr}`.trim()} onRetry={loadDef} />
        ) : def?.all_pt ? (
          <p className="text-fs-13 text-kn-text-2" data-testid="ins-def-all">Definisi angka berlaku per PT. Pilih satu PT di pemilih PT (kanan atas).</p>
        ) : (
          <>
            <div className="kn-aturan" data-testid="ins-def-list">
              {(def?.items || []).map((i) => (
                <div key={i.field} className="kn-aturan-butir"><div className="kn-aturan-baris">
                  <span className="kn-aturan-nama">{i.label}</span>
                  <span className="kn-aturan-nilai" data-testid={`ins-def-${i.field}`}>{i.value_label}</span>
                  {canConfigure && <button type="button" className="link-button kn-aturan-ubah" aria-label={`Ubah ${i.label}`} data-testid={`ins-def-ubah-${i.field}`}
                    onClick={() => openConfig({ key: `insentif.${i.field}` })}>Ubah</button>}
                </div></div>))}
            </div>
            <p className="mt-2 flex flex-wrap items-center gap-3 text-fs-13 text-kn-text-2">
              <span data-testid="ins-def-version">Berlaku sejak {formatDate(def?.effective_from)} (versi {def?.version})</span>
              {canConfigure && <Button jenis="teks" icon={Settings2} testId="ins-def-open-config" onClick={() => openConfig({ key: "insentif.dasar_omzet" })}>Buka di Pusat Pengaturan</Button>}
            </p>
          </>
        )}
      </section>

      <section className="mb-5" data-testid="ins-rec">
        <ListToolbar testId="ins-rec-bilah" actions={(
          <>
            {alasan && <span className="text-fs-12 text-kn-text-2" data-testid="ins-rec-why">{alasan === TEKS_SEMUA_PT ? "Pilih satu PT untuk menghitung ulang." : alasan}</span>}
            <IconButton icon={RefreshCw} label="Muat ulang" testId="ins-rec-refresh" onClick={loadRec} />
            <Button testId="ins-rec-rebuild" disabled={!!alasan || busy} onClick={bangunUlang}>Hitung ulang angka</Button>
          </>
        )}>
          <h2 className="kn-aturan-judul !mb-0 flex items-center gap-1.5">Pencocokan angka
            <HelpTip label="Pencocokan angka" text="Omzet sales harus sama dengan pendapatan di buku besar, dan pencairan ditambah uang yang belum dialokasikan harus sama dengan kas masuk dari kwitansi." /></h2>
          <FilterSelect testId="ins-rec-month" ariaLabel="Bulan" value={bulan} options={pilihanPeriode("month", bulan).map((o) => ({ key: o.value, label: o.label }))} onChange={setBulan} />
        </ListToolbar>
        <OkNotice message={msg} onDismiss={() => setMsg("")} testId="ins-rec-msg" />
        {recState === "loading" ? (
          <p className="text-fs-13 text-kn-text-2" role="status" data-testid="ins-rec-loading">Mencocokkan angka…</p>
        ) : recState === "error" ? (
          <ErrorNotice testId="ins-rec-error" message={`Pencocokan tidak bisa dihitung. ${recErr}`.trim()} onRetry={loadRec} />
        ) : rec?.all_pt ? (
          <p className="text-fs-13 text-kn-text-2" data-testid="ins-rec-all">{TEKS_PENCOCOKAN_SEMUA_PT}</p>
        ) : kosongBulan(rec) ? (
          <p className="text-fs-13 text-kn-text-2" data-testid="ins-rec-empty">Belum ada omzet, kwitansi, atau kas masuk di {pt} pada {formatPeriod(bulan)}.</p>
        ) : (
          <div className="kn-aturan">
            <Cocokan testId="ins-rec-omzet" judul="Omzet dan buku besar" ok={om?.ok} selisih={om?.selisih} statusId="ins-rec-omzet-status"
              angka={[["Omzet terkirim (semua sales)", om?.fakta, "ins-rec-omzet-fakta"], ["Pendapatan di buku besar", om?.buku, "ins-rec-omzet-buku"]]}>
              <DaftarPenyebab rows={om?.penyebab} total={om?.jumlah_penyebab} testId="ins-rec-omzet-sebab"
                render={(r) => <><b>{r.so_number || "Pesanan tanpa nomor"}</b>: {r.sebab} (selisih {formatCurrency(Math.abs(r.selisih))})</>} />
            </Cocokan>
            <Cocokan testId="ins-rec-pencairan" judul="Pencairan dan kas masuk" ok={pc?.ok} selisih={Math.abs(Number(pc?.selisih) || 0) >= 1 ? pc?.selisih : pc?.selisih_kas}
              statusId="ins-rec-pencairan-status" angka={[["Dialokasikan ke pesanan", pc?.dialokasikan, "ins-rec-pc-alokasi"], ["Kas belum dialokasikan", pc?.belum_dialokasikan, "ins-rec-pc-belum"],
                ["Kwitansi", pc?.kwitansi, "ins-rec-pc-kwitansi"], ["Kas masuk", pc?.kas, "ins-rec-pc-kas"]]}>
              <DaftarPenyebab rows={pc?.penyebab} total={pc?.jumlah_penyebab} testId="ins-rec-pencairan-sebab"
                render={(r) => <><b>{r.receipt_number || "Tanpa kwitansi"}</b>: {r.sebab}</>} />
            </Cocokan>
          </div>
        )}
      </section>
    </>
  );
}

/** KM-T4 / KA-9 — kalimat ringkas kartu Kesiapan menurut sakelar PT (konstanta mode `incentiveModes.js`). */
export function ringkasanKesiapan(mode, siap) {
  if (mode === MODE_LEMBAR) return "PT ini sudah memakai Lembar Insentif.";
  if (mode === MODE_KEDUANYA) return "PT ini sudah memakai Lembar Insentif bersama komisi otomatis (keduanya dibayar).";
  return siap ? "Semua butir siap. Pemilik bisa mengalihkan PT ini di Pusat Pengaturan."
    : "Selesaikan butir yang belum siap sebelum PT ini dialihkan.";
}

/** KM-T4 — butir kesiapan beralih: ikon + teks + warna. */
export function ButirKesiapan({ c }) {
  return (
    <li className="flex items-start gap-2 text-fs-13" data-testid={`ins-ready-${c.code}`} data-ok={c.ok ? "1" : "0"}>
      <StatusBadge tone={c.ok ? "success" : "warning"} icon={c.ok ? "check" : "clock"} label={c.ok ? "Siap" : "Belum"} />
      <span>{c.text}</span>
    </li>
  );
}

function BagianKesiapan({ canWrite, canConfigure, entity }) {
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    if (!canWrite) { setState("all"); return; }
    setState("loading");
    try { const r = await axios.get(`${API}/incentive/switch-readiness`); setData(r.data); setErr(""); setState("ready"); }
    catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, [canWrite]);
  useEffect(() => { if (canConfigure) load(); }, [load, entity, canConfigure]);
  if (!canConfigure) return null;
  const siap = (data?.checks || []).every((c) => c.ok);
  return (
    <section className="mb-5" data-testid="ins-ready">
      <h2 className="kn-aturan-judul">Kesiapan beralih ke Lembar Insentif</h2>
      {state === "all" ? (
        <p className="text-fs-13 text-kn-text-2" data-testid="ins-ready-all">Kesiapan dihitung per PT. Pilih satu PT di pemilih PT (kanan atas).</p>
      ) : state === "loading" ? (
        <p className="text-fs-13 text-kn-text-2" role="status" data-testid="ins-ready-loading">Memeriksa kesiapan…</p>
      ) : state === "error" ? (
        <ErrorNotice testId="ins-ready-error" message={`Kesiapan tidak bisa diperiksa. ${err}`.trim()} onRetry={load} />
      ) : (
        <div className="space-y-2">
          <p className="text-fs-13" data-testid="ins-ready-mode">Cara insentif sales masuk penggajian di PT ini: <b>{data?.mode_label}</b></p>
          <ul className="space-y-1.5" data-testid="ins-ready-list">{(data?.checks || []).map((c) => <ButirKesiapan key={c.code} c={c} />)}</ul>
          <p className="flex flex-wrap items-center gap-3 text-fs-13 text-kn-text-2">
            <span data-testid="ins-ready-summary">{ringkasanKesiapan(data?.mode, siap)}</span>
            <Button jenis="teks" icon={Settings2} testId="ins-ready-open-config" onClick={() => openConfig({ key: "hr.payroll_commission_mode" })}>Ubah di Pusat Pengaturan</Button>
          </p>
        </div>
      )}
    </section>
  );
}

// ── KA-9 — tautan ke tab Skema & Tarif (dulu bagian "Komisi otomatis (cara lama)") ───────────────────────────────────
function TautanSkema() {
  return (
    <LinkCard testId="ins-scheme-link" what="Sumber insentif, tarif komisi, pengali, dan akrual komisi"
      where="SDM › Kinerja & Insentif › Skema & Tarif" view="incentive-scheme" hideWhenDenied />
  );
}

export default function IncentiveRulesView() {
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const canConfigure = canCurrent("incentive", "configure");
  const pt = entityFullById(entities, selectedEntity, "PT ini");
  const props = { canWrite, canConfigure, entity: selectedEntity, pt };
  return (
    <div data-testid="incentive-rules-view">
      <EntityScopeBanner testId="ins-rules-scope" />
      <BagianKomponen {...props} />
      <BagianDefinisi {...props} />
      <BagianKesiapan {...props} />
      <TautanSkema />
    </div>
  );
}
