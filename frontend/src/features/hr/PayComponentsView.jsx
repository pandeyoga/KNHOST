/**
 * PayComponentsView — PY-T1 (K-37, K-40) · SDM › Penggajian › Komponen Gaji: daftar baris yang bisa muncul di slip gaji PT ini.
 *
 * Komponen bawaan tidak bisa dihapus atau diganti jenisnya. PY-T3 — tanda Dasar BPJS, Dasar lembur, dan Diprorata dipakai
 * hitungan gaji (dasar iuran BPJS, upah sejam lembur, prorata masuk/keluar & upah sehari potongan absensi). Komponen baru
 * bisa berhitung masukan (nilainya dari layar Masukan Bulanan), per hari hadir (nilai × hari hadir), atau persen gaji pokok;
 * potongan absensi bawaan (tidak hadir, cuti tanpa gaji, terlambat) mengikuti Pengaturan › SDM.
 * Sumber: GET/POST/PATCH /api/hr/payroll/components (ubah = `hr.manage_payroll`).
 *
 * G7-L5 — masukan bulanan dipisah ke tab sendiri (`PayInputsView`); klik baris = rincian komponen.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Layers, Plus, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import DecimalInput from "../../components/DecimalInput";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { parseDecimal } from "../../utils/decimalInput";
import { entityFullById } from "../../utils/entityLabel";
import { canCurrent } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { DaftarFakta } from "./hrShared";
import { alasanTambahKomponen, CALC_BARU, CALC_LABEL, galatKomponen, KIND_LABEL, RATE_CALCS, RUN_TYPE_LABEL, tandaKomponen, teksNilai, TEKS_SEMUA_PT } from "./payComponentUtils";

const KOSONG_KOMPONEN = { code: "", name: "", kind: "pendapatan", calc: "masukan", rate: "", account_code: "", taxable: true, allowed_run_types: ["regular", "susulan"],
  in_bpjs_base: false, in_overtime_base: false, prorate: false, sort: 300, is_active: true };
const TEKS_TANDA = "Dasar BPJS = ikut dasar iuran BPJS. Dasar lembur = ikut dasar upah sejam lembur. Diprorata = dibagi menurut pengaturan “Gaji karyawan masuk/keluar tengah bulan” dan ikut upah sehari untuk potongan absensi.";
const StatusKomponen = ({ c }) => (c.is_active !== false ? <StatusBadge tone="success" icon="check" label="Aktif" /> : <StatusBadge tone="neutral" icon="pause" label="Nonaktif" />);

export default function PayComponentsView() {
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const canManage = canCurrent("hr", "manage_payroll");
  const pt = entityFullById(entities, selectedEntity, "PT ini");
  const [comps, setComps] = useState([]);
  const [compState, setCompState] = useState("loading");
  const [compErr, setCompErr] = useState("");
  const [cari, setCari] = useState("");
  const [jenis, setJenis] = useState("");
  const [msg, setMsg] = useState("");
  const [detail, setDetail] = useState(null);
  const [compForm, setCompForm] = useState(null);   // null = tertutup; {…, id?} = buat / ubah
  const [busy, setBusy] = useState("");
  const [formErr, setFormErr] = useState("");

  const loadComps = useCallback(async () => {
    if (!canWrite) { setComps([]); setCompState("ready"); return; }
    setCompState("loading");
    try {
      const r = await axios.get(`${API}/hr/payroll/components`);
      setComps(Array.isArray(r.data?.items) ? r.data.items : []); setCompErr(""); setCompState("ready");
    } catch (e) { setCompErr(apiErrorText(e) || ""); setCompState("error"); }
  }, [canWrite]);
  useEffect(() => { loadComps(); }, [loadComps, selectedEntity]);

  const bukaKomponen = (c = null) => {
    setFormErr("");
    setCompForm(c ? { ...KOSONG_KOMPONEN, ...c } : { ...KOSONG_KOMPONEN });
  };
  const ubahKomp = (patch) => setCompForm((f) => ({ ...f, ...patch }));
  const toggleRunType = (rt) => setCompForm((f) => {
    const cur = f.allowed_run_types || [];
    return { ...f, allowed_run_types: cur.includes(rt) ? cur.filter((x) => x !== rt) : [...cur, rt] };
  });
  async function simpanKomponen() {
    const f = compForm;
    const g = f.id ? (String(f.name || "").trim() ? "" : "Isi nama komponen.") : galatKomponen(f);
    if (g) { setFormErr(g); return; }
    setBusy("komponen");
    try {
      if (f.id) {
        const body = f.system ? { name: f.name, sort: Number(f.sort) || 0, in_bpjs_base: f.in_bpjs_base, in_overtime_base: f.in_overtime_base, prorate: f.prorate,
          ...(f.kind === "pendapatan" && f.bucket !== "commission" ? { account_code: f.account_code || "" } : {}) }
          : { name: f.name, sort: Number(f.sort) || 0, account_code: f.account_code || "", taxable: !!f.taxable, is_active: !!f.is_active,
            allowed_run_types: f.allowed_run_types, in_bpjs_base: f.in_bpjs_base, in_overtime_base: f.in_overtime_base, prorate: f.prorate,
            ...(RATE_CALCS.includes(f.calc) ? { rate: parseDecimal(f.rate) } : {}) };
        await axios.patch(`${API}/hr/payroll/components/${f.id}`, body);
        setMsg(`Komponen ${f.code} diperbarui.`);
      } else {
        const rateCalc = RATE_CALCS.includes(f.calc);
        const body = { code: f.code, name: f.name, kind: f.kind, calc: f.calc || "masukan", account_code: f.account_code || "",
          taxable: f.kind === "pendapatan" ? !!f.taxable : false, allowed_run_types: rateCalc ? ["regular"] : f.allowed_run_types,
          sort: Number(f.sort) || 300, in_bpjs_base: f.in_bpjs_base, in_overtime_base: f.in_overtime_base, prorate: f.prorate,
          ...(rateCalc ? { rate: parseDecimal(f.rate) } : {}) };
        await axios.post(`${API}/hr/payroll/components`, body);
        setMsg(`Komponen ${f.code} ditambahkan.`);
      }
      setCompForm(null); await loadComps();
    } catch (e) { setFormErr(apiErrorText(e) || "Komponen gagal disimpan."); }
    finally { setBusy(""); }
  }

  const alasan = alasanTambahKomponen({ canWrite, canManage });
  const rows = useMemo(() => {
    const k = cari.trim().toLowerCase();
    return comps.filter((c) => (!jenis || c.kind === jenis) && (!k || [c.code, c.name].some((v) => String(v || "").toLowerCase().includes(k))));
  }, [comps, cari, jenis]);
  const f = compForm;

  return (
    <div data-testid="paycomp-view">
      <EntityScopeBanner testId="paycomp-scope" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="paycomp-msg" />
      <ListToolbar testId="paycomp-bilah" count={canWrite && compState === "ready" ? `${rows.length} komponen` : null} actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="paycomp-refresh" onClick={loadComps} />
          <Button jenis="utama" icon={Plus} testId="paycomp-add" disabled={!!alasan} title={alasan || undefined} onClick={() => bukaKomponen()}>Tambah komponen</Button>
        </>
      )}>
        <SearchInput testId="paycomp-search" value={cari} onChange={setCari} placeholder="Cari kode atau nama" />
        <FilterSelect testId="paycomp-kind" ariaLabel="Jenis" value={jenis} onChange={(v) => setJenis(v || "")}
          options={[{ key: "", label: "Semua jenis", count: comps.length }, ...Object.entries(KIND_LABEL).map(([key, label]) => ({ key, label, count: comps.filter((c) => c.kind === key).length }))]} />
        <HelpTip testId="paycomp-unused-note" label="Arti tanda komponen" text={`Komponen bawaan tidak bisa dihapus atau diganti jenisnya. ${TEKS_TANDA}`} />
      </ListToolbar>
      {alasan && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="paycomp-add-why">{alasan}</p>}
      {!canWrite ? (
        <p className="text-fs-14 text-kn-text-2" data-testid="paycomp-all-pt">Komponen gaji diatur per PT. {TEKS_SEMUA_PT} di pemilih PT (kanan atas) untuk melihatnya.</p>
      ) : (
        <ResponsiveTable testId="paycomp-table" rows={rows} loading={compState === "loading"} what="komponen gaji" rowTestId={(c) => `paycomp-row-${c.code}`} onRowClick={setDetail}
          error={compState === "error" ? `Komponen gaji tidak bisa dimuat. ${compErr}`.trim() : ""} onRetry={loadComps}
          filtered={Boolean(cari || jenis)} onReset={() => { setCari(""); setJenis(""); }} empty={cari || jenis ? "Tidak ada komponen yang cocok." : "Belum ada komponen gaji."}
          columns={[
            { key: "name", header: "Nama di slip", mobile: "title", lebar: 200, render: (c) => <b className="text-kn-action">{c.name}</b> },
            { key: "kind", header: "Jenis", mobile: "subtitle", render: (c) => KIND_LABEL[c.kind] || "—" },
            { key: "calc", header: "Cara hitung", mobile: "field", render: (c) => <span data-testid={teksNilai(c) ? `paycomp-rate-${c.code}` : undefined}>{teksNilai(c) || CALC_LABEL[c.calc] || "—"}</span> },
            { key: "taxable", header: "Kena pajak", mobile: "field", render: (c) => (c.taxable ? "Ya" : "Tidak") },
            { key: "tanda", header: "Ikut dasar", mobile: "field", mobileWrap: true, priority: 1, lebar: 180, render: (c) => <span data-testid={`paycomp-flags-${c.code}`}>{tandaKomponen(c)}</span> },
            { key: "account_code", header: "Akun", priority: 2, render: (c) => c.account_code || "Bawaan" },
            { key: "is_active", header: "Status", mobile: "badge", render: (c) => <StatusKomponen c={c} /> },
          ]}
          actions={canManage ? (c) => <Button kecil testId={`paycomp-edit-${c.code}`} onClick={() => bukaKomponen(c)}>Ubah</Button> : null} />
      )}

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="paycomp-detail" maxWidth="max-w-xl" title={detail?.name || "Komponen gaji"} subtitle={detail ? `${detail.code}${detail.system ? ", komponen bawaan" : ""}` : ""}
        badges={detail && <StatusKomponen c={detail} />}
        actions={detail && canManage && <Button kecil testId="paycomp-detail-edit" onClick={() => { const c = detail; setDetail(null); bukaKomponen(c); }}>Ubah</Button>}>
        {detail && (
          <DaftarFakta rows={[
            { label: "Jenis", value: KIND_LABEL[detail.kind] },
            { label: "Cara hitung", value: CALC_LABEL[detail.calc] },
            teksNilai(detail) && { label: "Nilai", value: teksNilai(detail) },
            { label: "Kena pajak", value: detail.taxable ? "Ya, masuk bruto PPh 21" : "Tidak" },
            { label: "Dasar BPJS", value: detail.in_bpjs_base ? "Ya" : "Tidak" },
            { label: "Dasar lembur", value: detail.in_overtime_base ? "Ya" : "Tidak" },
            { label: "Diprorata", value: detail.prorate ? "Ya" : "Tidak" },
            { label: "Akun", value: detail.account_code || "Akun bawaan" },
            { label: "Dimuat di proses", value: (detail.allowed_run_types || []).map((k) => RUN_TYPE_LABEL[k] || k).join(", ") },
            { label: "Urutan di slip", value: detail.sort },
          ]} />
        )}
      </DetailPopup>

      <FormModal open={!!f} onClose={() => setCompForm(null)} title={f?.id ? `Ubah komponen ${f.code}` : "Tambah komponen gaji"} subtitle={pt} icon={Layers}
        testId="paycomp-form" onSubmit={simpanKomponen} submitLabel="Simpan komponen" busy={busy === "komponen"} error={formErr}>
        {f && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div><label className="field-label">Kode <span className="req">*</span></label>
              <input data-testid="paycomp-form-code" className="field font-mono" value={f.code} disabled={!!f.id} onChange={(e) => ubahKomp({ code: e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, "") })} placeholder="Contoh: BONUS" /></div>
            <div><label className="field-label">Nama di slip <span className="req">*</span></label>
              <input data-testid="paycomp-form-name" className="field" value={f.name} onChange={(e) => ubahKomp({ name: e.target.value })} placeholder="Contoh: Bonus kinerja" /></div>
            <div><label className="field-label">Jenis <span className="req">*</span></label>
              <KNSelect data-testid="paycomp-form-kind" value={f.kind} className="field" disabled={!!f.id}
                onValueChange={(v) => ubahKomp({ kind: v, taxable: v === "pendapatan" })}
                options={[{ value: "pendapatan", label: "Pendapatan" }, { value: "potongan", label: "Potongan" }, ...(f.id && f.kind === "tanggungan_perusahaan" ? [{ value: "tanggungan_perusahaan", label: "Tanggungan perusahaan" }] : [])]} />
              <p className="text-fs-13 text-kn-text-2 mt-1">{f.id ? "Jenis tidak bisa diubah." : "Pendapatan atau potongan slip."}</p></div>
            {!f.id ? (
              <div><label className="field-label">Cara hitung <span className="req">*</span></label>
                <KNSelect data-testid="paycomp-form-calc" value={f.calc || "masukan"} className="field" onValueChange={(v) => ubahKomp({ calc: v })} options={CALC_BARU} /></div>
            ) : (
              <div><span className="field-label">Cara hitung</span><p className="text-fs-13" data-testid="paycomp-form-calc-text">{CALC_LABEL[f.calc] || "—"}</p></div>
            )}
            {RATE_CALCS.includes(f.calc) && (
              <div><label className="field-label">{f.calc === "per_hari_hadir" ? "Nilai per hari hadir (Rp)" : "Persen dari gaji pokok (%)"} <span className="req">*</span></label>
                {f.calc === "per_hari_hadir"
                  ? <MoneyInput testId="paycomp-form-rate" value={f.rate ?? ""} onChange={(rate) => ubahKomp({ rate })} placeholder="Contoh: 25.000" />
                  : <DecimalInput data-testid="paycomp-form-rate" value={f.rate ?? ""} onChange={(rate) => ubahKomp({ rate })} placeholder="Contoh: 1" />}
                <p className="text-fs-13 text-kn-text-2 mt-1">{f.calc === "per_hari_hadir" ? "Dikalikan hari hadir di absensi bulan itu. Hanya proses reguler." : "Dikalikan gaji pokok slip bulan itu. Hanya proses reguler."}</p></div>
            )}
            <div><label className="field-label">Akun{f.kind === "potongan" && f.calc !== "undang_undang" ? <span className="req"> *</span> : ""}</label>
              <input data-testid="paycomp-form-account" className="field font-mono" value={f.account_code || ""} disabled={f.calc === "undang_undang" || f.bucket === "commission"}
                onChange={(e) => ubahKomp({ account_code: e.target.value.trim() })} placeholder={f.kind === "potongan" ? "Akun yang dikredit, mis. 1-1400" : "Kosong = akun beban gaji bawaan"} />
              <p className="text-fs-13 text-kn-text-2 mt-1">{f.calc === "undang_undang" || f.bucket === "commission" ? "Komponen ini memakai akun bawaannya." : "Kode akun aktif di bagan akun PT ini."}</p></div>
            {f.kind === "pendapatan" && !f.system && (
              <label className="flex items-center gap-2 text-fs-13"><input type="checkbox" data-testid="paycomp-form-taxable" checked={!!f.taxable} onChange={(e) => ubahKomp({ taxable: e.target.checked })} /> Kena pajak (masuk bruto PPh 21)</label>
            )}
            {!f.system && !RATE_CALCS.includes(f.calc) && (
              <fieldset className="sm:col-span-2"><legend className="field-label">Dimuat di proses gaji <span className="req">*</span></legend>
                <div className="flex flex-wrap gap-4 text-fs-13">
                  {Object.entries(RUN_TYPE_LABEL).map(([k, lbl]) => (
                    <label key={k} className="flex items-center gap-2"><input type="checkbox" data-testid={`paycomp-form-rt-${k}`} checked={(f.allowed_run_types || []).includes(k)} onChange={() => toggleRunType(k)} /> {lbl}</label>
                  ))}
                </div></fieldset>
            )}
            {f.id && !f.system && (
              <label className="flex items-center gap-2 text-fs-13"><input type="checkbox" data-testid="paycomp-form-active" checked={f.is_active !== false} onChange={(e) => ubahKomp({ is_active: e.target.checked })} /> Aktif</label>
            )}
            <div><label className="field-label">Urutan di slip</label>
              <input data-testid="paycomp-form-sort" className="field" inputMode="numeric" value={f.sort ?? ""} onChange={(e) => ubahKomp({ sort: e.target.value.replace(/[^\d]/g, "") })} /></div>
            <fieldset className="sm:col-span-2"><legend className="field-label">Tanda</legend>
              <div className="flex flex-wrap gap-4 text-fs-13">
                <label className="flex items-center gap-2"><input type="checkbox" checked={!!f.in_bpjs_base} onChange={(e) => ubahKomp({ in_bpjs_base: e.target.checked })} /> Dasar BPJS</label>
                <label className="flex items-center gap-2"><input type="checkbox" checked={!!f.in_overtime_base} onChange={(e) => ubahKomp({ in_overtime_base: e.target.checked })} /> Dasar lembur</label>
                <label className="flex items-center gap-2"><input type="checkbox" checked={!!f.prorate} onChange={(e) => ubahKomp({ prorate: e.target.checked })} /> Diprorata</label>
              </div></fieldset>
          </div>
        )}
      </FormModal>
    </div>
  );
}
