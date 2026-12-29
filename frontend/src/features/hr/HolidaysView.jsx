/**
 * HolidaysView — PY-T3 (PY-07, K-39) · Pengaturan › SDM › Kalender Libur.
 *
 * Hari libur per PT per tahun (`hr_holidays`). Dipakai penghitung gaji: jenis hari lembur (hari libur = pengali hari
 * libur) dan hitungan hari kerja untuk prorata dan potongan. Sistem TIDAK mengisinya sendiri — tanggal libur nasional
 * dan cuti bersama berasal dari keputusan resmi.
 *
 * Sumber: GET /api/hr/holidays?year= (`hr.view`) · POST /api/hr/holidays · DELETE /api/hr/holidays/{id}
 * (`hr.manage_attendance`; 409 tanggal kembar dan saat "Semua PT").
 * G7-L6 — satu hari libur bisa disimpan untuk beberapa PT sekaligus (`entity_ids`); PT yang sudah punya tanggal itu
 * dilewati dan disebut. Tampilan "Semua PT" menggabungkan libur yang sama jadi satu baris berisi daftar PT-nya.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Building2, Flag, Plus, Trash2, Users } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { HelpTip } from "../../components/ListPageParts";
import useListSearch from "../../hooks/useListSearch";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDate, todayWib } from "../../utils/formatters";
import { entityFullById } from "../../utils/entityLabel";
import { canCurrent } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import Rincian from "../settings/Rincian";

export const KETERANGAN = "Isi dari keputusan resmi libur nasional dan cuti bersama. Sistem tidak mengisinya sendiri.";
export const KOSONG = "Belum ada hari libur untuk tahun ini.";
/** Jenis hari libur: ikon + teks + warna (bukan warna saja). */
export const JENIS = {
  nasional: { label: "Nasional", tone: "info", Icon: Flag },
  cuti_bersama: { label: "Cuti bersama", tone: "warning", Icon: Users },
  perusahaan: { label: "Perusahaan", tone: "neutral", Icon: Building2 },
};
export const JENIS_OPTS = Object.entries(JENIS).map(([value, v]) => ({ value, label: v.label }));

/** Alasan tombol "Tambah hari libur" mati (ditulis di samping tombol). */
export function alasanTambahLibur({ canWrite, canManage }) {
  if (!canWrite) return "Pilih satu PT dulu untuk menambah hari libur.";
  if (!canManage) return "Mengubah kalender libur butuh izin mengatur absensi.";
  return "";
}

/** Galat isian hari libur; "" = siap kirim. */
export function galatLibur(f) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(f?.date || ""))) return "Pilih tanggal.";
  if (!String(f?.name || "").trim()) return "Isi nama hari libur.";
  if (!JENIS[f?.kind]) return "Pilih jenis hari libur.";
  if (Array.isArray(f?.pts) && !f.pts.length) return "Pilih paling sedikit satu PT.";
  return "";
}

export function JenisLibur({ kind, testId }) {
  const j = JENIS[kind] || JENIS.perusahaan;
  return <StatusBadge tone={j.tone} icon={j.Icon} label={j.label} testId={testId} />;
}

const HARI = ["Minggu", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"];
/** Nama hari dari tanggal polos YYYY-MM-DD (tidak bergeser oleh zona waktu peramban). */
export const namaHari = (iso) => HARI[new Date(`${String(iso).slice(0, 10)}T00:00:00Z`).getUTCDay()] || "";

/** Libur yang sama (tanggal, nama, jenis) di beberapa PT → satu baris berisi semua barisnya. */
export function gabungLibur(rows) {
  const m = new Map();
  (rows || []).forEach((r) => {
    const k = [r.date, String(r.name || "").trim().toLowerCase(), r.kind].join("|");
    if (m.has(k)) m.get(k).semua.push(r); else m.set(k, { ...r, semua: [r] });
  });
  return [...m.values()];
}

export default function HolidaysView() {
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const canManage = canCurrent("hr", "manage_attendance");
  const thisYear = Number(String(todayWib()).slice(0, 4)) || new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [jenis, setJenis] = useState("");
  const [rows, setRows] = useState([]);
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const [actErr, setActErr] = useState("");
  const [msg, setMsg] = useState("");
  const [form, setForm] = useState(null);
  const [formErr, setFormErr] = useState("");
  const [busy, setBusy] = useState("");
  const [buka, setBuka] = useState(null);
  const pt = entityFullById(entities, selectedEntity, "PT ini");
  const namaPt = (id) => entityFullById(entities, id, "PT lain");
  const alasan = alasanTambahLibur({ canWrite, canManage });
  const yearOpts = [thisYear - 1, thisYear, thisYear + 1].map((y) => ({ key: String(y), label: String(y) }));
  const pilihanPt = (entities || []).filter((e) => e && e.id && e.id !== "all" && !["inactive", "archived"].includes(e.status));

  const load = useCallback(async () => {
    setState("loading");
    try {
      const r = await axios.get(`${API}/hr/holidays`, { params: { year } });
      setRows(Array.isArray(r.data?.rows) ? r.data.rows : []); setErr(""); setState("ready");
    } catch (e) { setErr(apiErrorText(e, "Kalender libur tidak bisa dimuat.")); setState("error"); }
  }, [year]);
  useEffect(() => { load(); }, [load, selectedEntity]);

  const baris = useMemo(() => gabungLibur(rows).filter((r) => !jenis || r.kind === jenis), [rows, jenis]);
  const { q, setQ, shown, pageRows, pager } = useListSearch(baris, (r) => [r.name, formatDate(r.date), namaHari(r.date), JENIS[r.kind]?.label], { testId: "hr-holidays", pageSize: 25 });

  function tambah() { setFormErr(""); setForm({ date: "", name: "", kind: "nasional", pts: selectedEntity && selectedEntity !== "all" ? [selectedEntity] : [] }); }
  const pilih = (id) => setForm((f) => ({ ...f, pts: f.pts.includes(id) ? f.pts.filter((x) => x !== id) : [...f.pts, id] }));
  async function kirim() {
    const banyak = pilihanPt.length > 1;
    const g = galatLibur(banyak ? form : { ...form, pts: undefined });
    if (g) { setFormErr(g); return; }
    setBusy("tambah"); setActErr("");
    try {
      const body = { date: form.date, name: String(form.name).trim(), kind: form.kind };
      const satu = !banyak || (form.pts.length === 1 && form.pts[0] === selectedEntity);
      const { data } = await axios.post(`${API}/hr/holidays`, satu ? body : { ...body, entity_ids: form.pts });
      const dibuat = (data?.dibuat || []).map((x) => namaPt(x.entity_id));
      const lewat = (data?.dilewati || []).map((x) => namaPt(x.entity_id));
      setForm(null);
      setMsg(`${body.name}, ${formatDate(body.date)}, ditambahkan untuk ${satu || !dibuat.length ? pt : dibuat.join(", ")}.${lewat.length ? ` ${lewat.join(", ")} dilewati karena sudah punya hari libur pada tanggal itu.` : ""}`);
      if (String(body.date).slice(0, 4) !== String(year)) setYear(Number(String(body.date).slice(0, 4)));
      else await load();
    } catch (e) { setFormErr(apiErrorText(e, "Hari libur gagal disimpan.")); }
    finally { setBusy(""); }
  }
  async function hapus(row) {
    const ok = await askConfirm({ title: "Hapus hari libur?", danger: true, confirmLabel: "Hapus",
      message: `Hapus ${formatDate(row.date)} (${row.name}) dari kalender libur ${entityFullById(entities, row.entity_id, pt)}? Proses gaji yang dihitung ulang sesudahnya memperlakukan tanggal itu sebagai hari biasa.` });
    if (!ok) return;
    setBusy(`hapus-${row.id}`); setActErr("");
    try {
      await axios.delete(`${API}/hr/holidays/${row.id}`);
      setBuka(null); setMsg(`Hari libur ${formatDate(row.date)} dihapus.`); await load();
    } catch (e) { setActErr(apiErrorText(e, "Hari libur gagal dihapus.")); }
    finally { setBusy(""); }
  }

  const aksi = canManage && canWrite;
  const tombolHapus = (r, di = "") => <Button kecil={!di} jenis={di ? "bahaya" : "teks"} icon={Trash2} testId={`hr-holidays-del-${r.id}${di}`} disabled={!!busy} onClick={() => hapus(r)}>Hapus</Button>;
  const kolom = [
    { key: "date", header: "Tanggal", mobile: "subtitle", render: (r) => formatDate(r.date) },
    { key: "hari", header: "Hari", mobile: "field", render: (r) => namaHari(r.date) },
    { key: "name", header: "Nama", mobile: "title", wrap: true, render: (r) => <span className="font-semibold">{r.name}</span> },
    { key: "kind", header: "Jenis", mobile: "badge", render: (r) => <JenisLibur kind={r.kind} testId={`hr-holidays-kind-${r.id}`} /> },
    ...(!canWrite ? [{ key: "pt", header: "PT", mobile: "field", wrap: true, render: (r) => (pilihanPt.length > 1 && r.semua.length >= pilihanPt.length ? "Semua PT" : r.semua.map((x) => namaPt(x.entity_id)).join(", ")) }] : []),
  ];
  return (
    <div data-testid="hr-holidays-view">
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="hr-holidays-msg" />
      <ErrorNotice message={buka ? "" : actErr} onDismiss={() => setActErr("")} testId="hr-holidays-action-error" />
      <ListToolbar testId="hr-holidays-bilah" count={state === "ready" ? `${shown.length} hari libur` : ""}
        actions={(
          <>
            {alasan ? <span className="text-fs-13 text-kn-text-2" data-testid="hr-holidays-add-why">{alasan}</span> : null}
            <Button jenis="utama" icon={Plus} testId="hr-holidays-add" disabled={!!alasan} onClick={tambah}>Tambah hari libur</Button>
          </>
        )}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari hari libur" testId="hr-holidays-search" />
        <FilterSelect testId="hr-holidays-year" ariaLabel="Tahun" value={String(year)} onChange={(v) => setYear(Number(v))} options={yearOpts} />
        <FilterSelect testId="hr-holidays-jenis" ariaLabel="Jenis" value={jenis} onChange={setJenis} options={[{ key: "", label: "Semua jenis" }, ...JENIS_OPTS.map((o) => ({ key: o.value, label: o.label }))]} />
        <HelpTip testId="hr-holidays-note" label="Tentang kalender libur" text={`${KETERANGAN} Dipakai hitungan gaji: lembur pada hari libur memakai pengali hari libur, dan hari libur tidak dihitung sebagai hari kerja untuk prorata dan potongan.`} />
      </ListToolbar>
      <ResponsiveTable testId="hr-holidays-table" rows={pageRows} columns={kolom} loading={state === "loading" && !rows.length} error={state === "error" ? err : ""} onRetry={load} what="hari libur"
        rowTestId={(r) => `hr-holidays-row-${r.id}`} onRowClick={setBuka} activeKey={buka?.id} actions={aksi ? (r) => tombolHapus(r) : undefined} footer={pager}
        filtered={!!(q.trim() || jenis)} onReset={() => { setQ(""); setJenis(""); }}
        empty={(q.trim() || jenis) ? null : <span data-testid="hr-holidays-empty">{KOSONG}</span>} />

      <DetailPopup open={!!buka} onClose={() => setBuka(null)} error={actErr} onDismissError={() => setActErr("")} title={buka?.name || ""} testId="hr-holidays-rincian" maxWidth="max-w-lg" badges={buka ? <JenisLibur kind={buka.kind} /> : null}
        footer={buka && aksi ? tombolHapus(buka, "-rincian") : null}>
        {buka ? <Rincian isi={[["Tanggal", `${namaHari(buka.date)}, ${formatDate(buka.date)}`], ["Berlaku di", buka.semua.map((x) => namaPt(x.entity_id)).join(", ")],
          buka.created_by ? ["Ditambahkan oleh", buka.created_by] : null]} /> : null}
      </DetailPopup>

      <FormModal open={!!form} onClose={() => setForm(null)} title="Tambah hari libur" size="md"
        testId="hr-holidays-form" onSubmit={kirim} submitLabel="Simpan" busy={busy === "tambah"} error={formErr}>
        {form && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="grid gap-1"><span className="form-label">Tanggal</span>
              <KNDatePicker data-testid="hr-holidays-form-date" value={form.date} onChange={(v) => setForm((f) => ({ ...f, date: v || "" }))} placeholder="Pilih tanggal" /></div>
            <div className="grid gap-1"><span className="form-label">Jenis</span>
              <KNSelect data-testid="hr-holidays-form-kind" value={form.kind} onValueChange={(v) => setForm((f) => ({ ...f, kind: v }))} className="field" options={JENIS_OPTS} /></div>
            <label className="grid gap-1 sm:col-span-2"><span className="form-label">Nama hari libur</span>
              <input data-testid="hr-holidays-form-name" className="field" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} placeholder="mis. Hari Raya Natal" maxLength={120} /></label>
            {pilihanPt.length > 1 ? (
              <fieldset className="sm:col-span-2" data-testid="hr-holidays-form-pt">
                <legend className="form-label mb-1 flex w-full items-center gap-2">Berlaku di
                  <Button jenis="teks" kecil testId="hr-holidays-form-pt-semua" onClick={() => setForm((f) => ({ ...f, pts: f.pts.length === pilihanPt.length ? [] : pilihanPt.map((e) => e.id) }))}>
                    {form.pts.length === pilihanPt.length ? "Kosongkan" : "Pilih semua PT"}</Button></legend>
                <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
                  {pilihanPt.map((e) => (
                    <label key={e.id} className="flex min-h-[40px] cursor-pointer items-center gap-2 text-fs-14">
                      <input type="checkbox" data-testid={`hr-holidays-form-pt-${e.id}`} checked={form.pts.includes(e.id)} onChange={() => pilih(e.id)} /> {namaPt(e.id)}
                    </label>
                  ))}
                </div>
              </fieldset>
            ) : null}
          </div>
        )}
      </FormModal>
    </div>
  );
}
