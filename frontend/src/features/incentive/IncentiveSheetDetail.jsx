/**
 * IncentiveSheetDetail — KM-T3 · rincian satu **Lembar Insentif** (pop-up baku `DetailPopup`).
 *
 * Lembar = dokumen keputusan insentif satu PT untuk satu periode bayar. Nominal DIKETIK penyiap (tidak ada angka
 * usulan dari sistem); angka dasar tiap baris dipotret server saat baris dibuat dan tidak berubah sesudah lembar
 * disahkan. Bila data sumber berubah sesudah dipotret, baris menampilkan "Berubah sejak dipotret: …" — bahan baris
 * penyesuaian di lembar berikutnya, bukan perubahan otomatis.
 *
 * Tombol menurut status dan izin (`canCurrent`, bukan nama peran): Draf → Tambah baris · Tambah penyesuaian · Segarkan
 * angka dasar · Simpan nominal · Ajukan · Batalkan (`incentive.prepare`); Diajukan → Sahkan (boleh mengoreksi nominal
 * dengan catatan) · Kembalikan (`incentive.approve`); semua status → Ekspor Excel. Tombol mati selalu disertai alasan
 * tertulis. Sahkan meminta konfirmasi yang menyebut banyak baris, total, dan PT (N5); Kembalikan & Batalkan meminta
 * alasan. Semua tulisan lewat `moneyRequest` + `useIntentKey` (N4: klik ganda / kirim ulang = satu tulisan).
 *
 * Baris satu baris teks (`ResponsiveTable`; di HP menjadi kartu). Target rupiah, retur, realisasi harga, selisih potret, dan
 * hapus baris ada di jendela rincian baris (klik nama sales, atau klik barisnya saat lembar tidak sedang diisi).
 *
 * KM-T4 — sambungan ke gaji & buku besar menurut sakelar PT (`sheet.payroll` dari server): bilah "Jurnal" (lencana PK-18 +
 * "Lihat jurnal", L8) untuk lembar berjurnal; per baris "Dibayar lewat {nomor proses gaji}" sesudah gajinya diposting;
 * pita keterangan di PT yang belum dialihkan (lembar = keputusan saja); konfirmasi Sahkan di PT bermode Lembar Insentif
 * menyebut beban, tanggal jurnal, banyak baris, dan bulan gaji. Status antara "Sedang disahkan" → tombol "Lanjutkan
 * pengesahan" (pengesahan yang terhenti diteruskan server).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Ban, CheckCircle2, Download, Plus, RefreshCw, Send, Trash2, Undo2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import { ListToolbar } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { DaftarFakta } from "../hr/hrShared";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyDelete, moneyPatch, moneyPost } from "../../utils/moneyRequest";
import { askConfirm, askReason } from "../../services/confirmService";
import { canCurrent } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { JournalStatusBar } from "../../components/JournalStatusBadge";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityFullById } from "../../utils/entityLabel";
import { apiErrorText } from "../../utils/apiError";
import { docStatusLabel } from "../../utils/docStatus";
import { formatCurrency, formatDate, formatDateTime, formatDecimal, formatPeriod, todayWib } from "../../utils/formatters";
import { pilihanPeriode } from "./IncentiveSetupView";

// ── Pembantu bersama (dipakai juga daftar lembar dan tombol di Capaian) ─────────────────────────────────────────────
/** Label lokal status lembar (didahulukan sebelum peta bersama `docStatusLabel`). */
const LABEL_STATUS = { draft: "Draf", submitted: "Diajukan", approving: "Sedang disahkan", approved: "Disahkan", paid: "Dibayarkan",
  cancelled: "Dibatalkan" };
/** Status = ikon + teks + warna (KN_37 §8) memakai lencana baku. */
export const STATUS_LEMBAR = {
  draft: { tone: "neutral", icon: "draft" },
  submitted: { tone: "warning", icon: "clock" },
  approving: { tone: "warning", icon: "clock" },
  approved: { tone: "success", icon: "check" },
  paid: { tone: "info", icon: "check" },
  cancelled: { tone: "danger", icon: "x" },
};
export const STATUS_PILIHAN = ["draft", "submitted", "approved", "paid", "cancelled"];
export const labelStatusLembar = (s) => docStatusLabel(s, LABEL_STATUS);

export function StatusLembar({ status, testId }) {
  return <StatusBadge {...(STATUS_LEMBAR[status] || STATUS_LEMBAR.draft)} label={labelStatusLembar(status)} testId={testId} />;
}

/** Angka uang di sel tabel tanpa "Rp" (keterangan di atas tabel): 800000000 → "800.000.000"; kosong → "—". */
export const angka = (v) => (v === null || v === undefined || v === "" ? "—" : Math.round(Number(v)).toLocaleString("id-ID"));
/** Persen satu desimal berkoma: 86.2 → "86,2 %"; kosong → "—". */
export const persen = (v) => (v === null || v === undefined ? "—" : `${formatDecimal(v, 1, 1)} %`);
/** Isian nominal berpemisah ribuan; negatif hanya untuk baris penyesuaian. "" = kosong. */
export function tampilNominal(v) {
  if (v === "" || v === null || v === undefined || v === "-") return v === "-" ? "-" : "";
  const n = Number(v);
  if (Number.isNaN(n)) return "";
  return `${n < 0 ? "-" : ""}${Math.abs(Math.round(n)).toLocaleString("id-ID")}`;
}
export function bacaNominal(teks, bolehNegatif) {
  const s = String(teks || "").trim();
  const neg = bolehNegatif && s.startsWith("-");
  const d = s.replace(/[^\d]/g, "");
  if (!d) return neg ? "-" : "";
  return String((neg ? -1 : 1) * Number(d));
}

/** Konfirmasi Sahkan (N5): nomor, banyak baris, total, nama PT, dan akibatnya. */
export function teksKonfirmasiSahkan(sheet, pt, total) {
  const n = sheet?.totals?.lines ?? (sheet?.lines || []).length;
  return `Sahkan lembar ${sheet?.number || ""}? ${n} baris · total ${formatCurrency(total ?? sheet?.totals?.amount ?? 0)} · ${pt}. `
    + "Setelah disahkan, lembar tidak bisa diubah; koreksi dibuat sebagai penyesuaian di lembar berikutnya.";
}

/** KM-T4 — kalimat tambahan konfirmasi Sahkan di PT bermode Lembar Insentif (N5): beban, tanggal jurnal, baris, bulan gaji. */
export function teksSahkanGaji(payroll, total, lines) {
  if (!payroll?.sheet_mode) return "";
  const n = (lines || []).filter((x) => Number(x.amount || 0) !== 0).length;
  const tgl = payroll.journal_date ? formatDate(payroll.journal_date) : "akhir bulan periode dasarnya";
  return `Beban insentif ${formatCurrency(total)} dibukukan per ${tgl} dan ${n} baris masuk gaji ${formatPeriod(payroll.pay_period)}.`;
}

/** KM-T4 — pita keterangan lembar yang tidak masuk gaji (PT belum dialihkan / dialihkan sesudah lembar disahkan). "" = tidak ada. */
export function teksPitaGaji(sheet) {
  const p = sheet?.payroll;
  if (!p || sheet?.payroll_linked || sheet?.status === "cancelled") return "";
  if (p.sheet_mode) {
    return ["approved", "paid"].includes(sheet?.status)
      ? "Lembar ini disahkan sebelum PT beralih ke Lembar Insentif, jadi tercatat sebagai keputusan dan tidak masuk gaji."
      : "";
  }
  if (p.mode === "off") return "PT ini tidak membayar insentif lewat gaji. Lembar ini tercatat sebagai keputusan dan tidak masuk gaji.";
  return "PT ini masih memakai komisi otomatis. Lembar ini tercatat sebagai keputusan dan tidak masuk gaji.";
}

/** "Berubah sejak dipotret: Omzet bersih −Rp 50.000.000" (uang) atau "… Realisasi harga −1,2 poin" (persen). */
export function teksBerubah(d) {
  if (!d) return "";
  const diff = d.diff;
  if (diff === null || diff === undefined) return `Berubah sejak dipotret: ${d.label} (sekarang ${d.field.endsWith("_pct") ? persen(d.current) : formatCurrency(d.current)})`;
  const tanda = diff < 0 ? "−" : "+";
  const nilai = d.field.endsWith("_pct") ? `${formatDecimal(Math.abs(diff), 1, 1)} poin` : formatCurrency(Math.abs(diff));
  return `Berubah sejak dipotret: ${d.label} ${tanda}${nilai}`;
}

/** Alasan tombol tulis mati — ditulis di samping tombol (bukan tooltip). "" = boleh. */
export function alasanLembar({ canWrite, status, canPrepare, canApprove }) {
  if (!canWrite) return "Pilih satu PT dulu.";
  if (status === "draft" && !canPrepare) return "Mengubah lembar butuh akses Siapkan lembar insentif di modul Kinerja & Insentif.";
  if ((status === "submitted" || status === "approving") && !canApprove) return "Menunggu pengesahan oleh pemegang akses Sahkan lembar insentif.";
  if (status === "approved" || status === "paid") return "Lembar sudah disahkan — koreksi dibuat sebagai baris penyesuaian di lembar berikutnya.";
  if (status === "cancelled") return "Lembar sudah dibatalkan.";
  return "";
}

/** Alasan "Ajukan" mati pada lembar draf yang boleh diubah. "" = boleh. */
export function alasanAjukan(sheet, adaPerubahan) {
  const lines = sheet?.lines || [];
  if (!lines.length) return "Tambahkan minimal satu baris sebelum mengajukan.";
  if (adaPerubahan) return "Simpan nominal dulu.";
  if (lines.some((x) => x.amount === null || x.amount === undefined)) return "Isi nominal semua baris sebelum mengajukan.";
  if (lines.some((x) => x.is_adjustment && !String(x.note || "").trim())) return "Beri catatan pada semua baris penyesuaian.";
  return "";
}

/** Pilihan periode dasar untuk jenis periode komponen (`month` · `quarter` · `year`). */
export function pilihanDasar(jenis, cur = "") {
  const bawaan = jenis === "quarter" ? "" : String(todayWib()).slice(0, jenis === "year" ? 4 : 7);
  return pilihanPeriode(jenis || "month", cur || bawaan);
}
/** Riwayat lembar: aksi → kalimat. */
export const AKSI_RIWAYAT = { create: "Dibuat", submit: "Diajukan", approve: "Disahkan", return: "Dikembalikan ke penyiap",
  cancel: "Dibatalkan", refresh: "Angka dasar disegarkan", paid: "Dibayarkan lewat gaji",
  unpaid: "Pembayaran lewat gaji dianulir" };
const JENIS_DASAR = [{ value: "month", label: "Bulan" }, { value: "quarter", label: "Triwulan" }, { value: "year", label: "Tahun" }];
const RINCIAN = [["Target omzet", "target_sales", "uang"], ["Omzet", "omzet", "uang"], ["Retur", "retur", "uang"],
  ["Omzet bersih", "omzet_bersih", "uang"], ["% capaian omzet", "pct_omzet", "pct"], ["Target pencairan", "target_collection", "uang"],
  ["Uang masuk", "uang_masuk", "uang"], ["% capaian pencairan", "pct_pencairan", "pct"], ["Realisasi harga", "realisasi_harga_pct", "pct"],
  ["Di bawah harga acuan", "porsi_bawah_acuan_pct", "pct"], ["Margin", "margin_pct", "pct"]];

// ── Pop-up tambah baris / penyesuaian ───────────────────────────────────────────────────────────────────────────────
function FormBaris({ open, onClose, sheet, penyesuaian, onSaved }) {
  const [opsi, setOpsi] = useState({ sales: [], components: [] });
  const [form, setForm] = useState({});
  const [rujukan, setRujukan] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey(penyesuaian ? "isheet-adj" : "isheet-line");
  useEffect(() => {
    if (!open) return;
    setForm({ sales_id: "", component_id: "", jenis: "month", periode: "", amount: "", note: "", ref: "" });
    setErr(""); setRujukan([]);
    axios.get(`${API}/incentive/sheets/options`).then((r) => setOpsi(r.data || { sales: [], components: [] }))
      .catch((e) => setErr(apiErrorText(e) || "Pilihan sales dan komponen gagal dimuat."));
  }, [open]);
  useEffect(() => {
    if (!open || !penyesuaian || !form.sales_id) { setRujukan([]); return; }
    axios.get(`${API}/incentive/sheets/adjustable-lines`, { params: { sales_id: form.sales_id } })
      .then((r) => setRujukan(r.data?.items || [])).catch((e) => setErr(apiErrorText(e) || "Baris rujukan gagal dimuat."));
  }, [open, penyesuaian, form.sales_id]);
  const komp = (opsi.components || []).find((c) => c.id === form.component_id);
  const jenisTetap = komp && komp.basis_period_type !== "free" ? komp.basis_period_type : "";
  const jenis = jenisTetap || form.jenis || "month";
  const ref = rujukan.find((x) => x.line_id === form.ref);
  const ubah = (p) => setForm((f) => ({ ...f, ...p }));
  const simpan = async () => {
    setErr("");
    let body;
    if (penyesuaian) {
      if (!form.sales_id || !ref) { setErr("Pilih sales dan baris lembar yang disesuaikan."); return; }
      if (!String(form.note || "").trim()) { setErr("Catatan wajib untuk baris penyesuaian."); return; }
      body = { sales_id: ref.sales_id, component_id: ref.component_id, basis_period_type: ref.basis_period_type,
        basis_period: ref.basis_period, is_adjustment: true, adjusts: { sheet_id: ref.sheet_id, line_id: ref.line_id },
        amount: form.amount === "" || form.amount === "-" ? null : Number(form.amount), note: form.note.trim() };
    } else {
      if (!form.sales_id || !form.component_id || !form.periode) { setErr("Isi sales, komponen, dan periode dasar."); return; }
      body = { sales_id: form.sales_id, component_id: form.component_id, basis_period_type: jenis, basis_period: form.periode,
        amount: form.amount === "" ? null : Number(form.amount), note: String(form.note || "").trim() };
    }
    setBusy(true);
    try {
      const r = await intent.send(body, (k) => moneyPost(`${API}/incentive/sheets/${sheet.id}/lines`, body, k));
      onSaved?.(r.data); onClose?.();
    } catch (e) { setErr(apiErrorText(e) || "Baris gagal ditambahkan."); } finally { setBusy(false); }
  };
  const salesOpts = (opsi.sales || []).map((s) => ({ value: s.id, label: s.name }));
  return (
    <FormModal open={open} onClose={onClose} title={penyesuaian ? "Tambah Baris Penyesuaian" : "Tambah Baris"}
      subtitle={`Lembar ${sheet?.number || ""} · angka dasar dipotret saat baris disimpan`} icon={penyesuaian ? Undo2 : Plus}
      testId={penyesuaian ? "isheet-adj-form" : "isheet-line-form"} onSubmit={simpan} busy={busy} error={err}
      submitLabel={penyesuaian ? "Simpan Penyesuaian" : "Simpan Baris"}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div><label className="field-label">Sales <span className="req">*</span></label>
          <KNSelect data-testid="isheet-form-sales" value={form.sales_id || ""} className="field" options={salesOpts} searchable
            placeholder="Pilih sales" onValueChange={(v) => ubah({ sales_id: v, ref: "" })} /></div>
        {penyesuaian ? (
          <div className="sm:col-span-2"><label className="field-label">Baris yang disesuaikan <span className="req">*</span></label>
            <KNSelect data-testid="isheet-form-ref" value={form.ref || ""} className="field" placeholder="Pilih baris lembar yang sudah disahkan"
              emptyText={form.sales_id ? "Sales ini belum punya baris di lembar yang disahkan." : "Pilih sales dulu."}
              options={rujukan.map((x) => ({ value: x.line_id, label: `${x.sheet_number} · ${x.component_name} · ${x.basis_label} · ${formatCurrency(x.amount)}` }))}
              onValueChange={(v) => ubah({ ref: v })} /></div>
        ) : (
          <>
            <div><label className="field-label">Komponen <span className="req">*</span></label>
              <KNSelect data-testid="isheet-form-comp" value={form.component_id || ""} className="field" placeholder="Pilih komponen"
                emptyText="Belum ada komponen aktif. Tambahkan di tab Aturan Insentif."
                options={(opsi.components || []).map((c) => ({ value: c.id, label: `${c.name} (${c.basis_label})` }))}
                onValueChange={(v) => ubah({ component_id: v, periode: "" })} /></div>
            {!jenisTetap && (
              <div><label className="field-label">Jenis periode dasar</label>
                <KNSelect data-testid="isheet-form-type" value={jenis} className="field" options={JENIS_DASAR}
                  onValueChange={(v) => ubah({ jenis: v, periode: "" })} /></div>
            )}
            <div><label className="field-label">Periode dasar <span className="req">*</span></label>
              <KNSelect data-testid="isheet-form-period" value={form.periode || ""} className="field" placeholder="Pilih periode"
                options={pilihanDasar(jenis, form.periode)} onValueChange={(v) => ubah({ periode: v })} /></div>
          </>
        )}
        <div><label className="field-label">Nominal (Rp)</label>
          <input data-testid="isheet-form-amount" className="field text-right tabular-nums" inputMode="numeric"
            value={tampilNominal(form.amount)} onChange={(e) => ubah({ amount: bacaNominal(e.target.value, penyesuaian) })}
            placeholder={penyesuaian ? "Contoh: -500.000" : "Boleh diisi nanti"} aria-label="Nominal" />
          <p className="mt-1 text-fs-12 text-kn-text-2">{penyesuaian ? "Negatif = mengurangi insentif yang sudah disahkan." : "Diketik orang; sistem tidak mengusulkan angka."}</p></div>
        <div className={penyesuaian ? "" : "sm:col-span-2"}><label className="field-label">Catatan {penyesuaian && <span className="req">*</span>}</label>
          <input data-testid="isheet-form-note" className="field" value={form.note || ""} maxLength={500}
            onChange={(e) => ubah({ note: e.target.value })} placeholder={penyesuaian ? "Contoh: retur 25 Okt" : ""} /></div>
      </div>
    </FormModal>
  );
}

// ── Rincian lembar ───────────────────────────────────────────────────────────────────────────────────────────────────
export default function IncentiveSheetDetail({ sheetId, onClose, onChanged }) {
  const { canWrite, entities } = useEntityScope();
  const { openDocument } = useAppNav();
  const canPrepare = canCurrent("incentive", "prepare");
  const canApprove = canCurrent("incentive", "approve");
  const [sheet, setSheet] = useState(null);
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const [edit, setEdit] = useState({});
  const [koreksi, setKoreksi] = useState({});
  const [rinci, setRinci] = useState("");   // id baris yang rincian potretnya terbuka
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [actErr, setActErr] = useState("");
  const [form, setForm] = useState("");
  const [cari, setCari] = useState("");
  const kunciSimpan = useIntentKey("isheet-save");
  const kunciAksi = useIntentKey("isheet-act");

  const load = useCallback(async () => {
    setState("loading");
    try {
      const r = await axios.get(`${API}/incentive/sheets/${sheetId}`);
      setSheet(r.data); setErr(""); setState("ready"); setEdit({}); setKoreksi({});
    } catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, [sheetId]);
  useEffect(() => { if (sheetId) load(); }, [load, sheetId]);

  const terima = (data, pesan = "") => {
    setSheet((s) => ({ ...data, drift: data.drift || (s?.drift || []).filter((d) => (data.lines || []).some((x) => x.id === d.line_id)) }));
    setEdit({}); setKoreksi({}); setMsg(pesan); onChanged?.(data);
  };
  const status = sheet?.status || "draft";
  const pt = entityFullById(entities, sheet?.entity_id, "PT ini");
  const alasan = alasanLembar({ canWrite, status, canPrepare, canApprove });
  const bisaUbah = status === "draft" && !alasan;
  const bisaPutus = status === "submitted" && !alasan;
  const bisaLanjut = status === "approving" && !alasan;   // KM-T4 — pengesahan terhenti di tengah
  const lines = useMemo(() => sheet?.lines || [], [sheet]);
  const drift = useMemo(() => {
    const by = {};
    (sheet?.drift || []).forEach((d) => { (by[d.line_id] = by[d.line_id] || []).push(d); });
    return by;
  }, [sheet]);
  const kotor = Object.keys(edit).filter((id) => {
    const x = lines.find((l) => l.id === id);
    if (!x) return false;
    const e = edit[id];
    const amt = e.amount === undefined ? x.amount : (e.amount === "" || e.amount === "-" ? null : Number(e.amount));
    return amt !== x.amount || (e.note !== undefined && e.note !== (x.note || ""));
  });
  const dikoreksi = Object.keys(koreksi).filter((id) => {
    const x = lines.find((l) => l.id === id);
    const v = koreksi[id]?.amount;
    return x && v !== undefined && v !== "" && v !== "-" && Number(v) !== Number(x.amount);
  });
  const totalKoreksi = lines.reduce((s, x) => s + Number(dikoreksi.includes(x.id) ? koreksi[x.id].amount : (x.amount || 0)), 0);
  const ajukanAlasan = bisaUbah ? alasanAjukan(sheet, kotor.length > 0) : "";
  const tampil = useMemo(() => {
    const qq = cari.trim().toLowerCase();
    return qq ? lines.filter((x) => `${x.sales_name} ${x.component_name} ${x.basis_label}`.toLowerCase().includes(qq)) : lines;
  }, [lines, cari]);

  const jalan = async (nama, fn) => {
    setBusy(nama); setActErr(""); setMsg("");
    try { await fn(); } catch (e) { setActErr(apiErrorText(e) || "Aksi gagal."); } finally { setBusy(""); }
  };
  const simpanNominal = () => jalan("simpan", async () => {
    let data = sheet;
    for (const id of kotor) {
      const x = lines.find((l) => l.id === id);
      const e = edit[id];
      const body = {};
      if (e.amount !== undefined) body.amount = e.amount === "" || e.amount === "-" ? null : Number(e.amount);
      if (e.note !== undefined) body.note = e.note;
      const r = await kunciSimpan.send({ id, ...body }, (k) => moneyPatch(`${API}/incentive/sheets/${sheet.id}/lines/${x.id}`, body, k));
      data = r.data;
    }
    terima(data, `${kotor.length} nominal tersimpan.`);
  });
  const aksi = (nama, path, body, pesan) => jalan(nama, async () => {
    const r = await kunciAksi.send({ nama, path, body }, (k) => moneyPost(`${API}/incentive/sheets/${sheet.id}/${path}`, body, k));
    // segarkan menjawab `{changed, sheet}`: potret kini = angka terbaru, jadi tidak ada lagi yang "berubah sejak dipotret"
    const data = r.data?.sheet ? { ...r.data.sheet, drift: [] } : r.data;
    terima(data, typeof pesan === "function" ? pesan(r.data) : pesan);
  });
  const segarkan = () => aksi("segarkan", "refresh", {}, (d) => {
    const n = (d?.changed || []).length;
    return n ? `${n} baris berubah — potret mengikuti angka terbaru.` : "Tidak ada angka dasar yang berubah.";
  });
  const ajukan = async () => {
    const ok = await askConfirm({ title: `Ajukan lembar ${sheet.number}?`,
      message: `${lines.length} baris · total ${formatCurrency(sheet.totals?.amount || 0)} · ${pt}. Sesudah diajukan, nominal tidak bisa diubah kecuali lembar dikembalikan pemutus.`,
      confirmLabel: "Ajukan" });
    if (ok) aksi("ajukan", "submit", {}, "Lembar diajukan untuk disahkan.");
  };
  const sahkan = async () => {
    const tanpaCatatan = dikoreksi.filter((id) => !String(koreksi[id]?.note || "").trim());
    if (tanpaCatatan.length) { setActErr("Beri catatan untuk setiap nominal yang dikoreksi."); return; }
    const gaji = teksSahkanGaji(sheet.payroll, totalKoreksi, lines.map((x) => (dikoreksi.includes(x.id) ? { ...x, amount: koreksi[x.id].amount } : x)));
    const ok = await askConfirm({ title: `Sahkan lembar ${sheet.number}?`,
      message: `${teksKonfirmasiSahkan(sheet, pt, totalKoreksi)}${gaji ? ` ${gaji}` : ""}`, confirmLabel: "Sahkan" });
    if (!ok) return;
    const corrections = dikoreksi.map((id) => ({ line_id: id, amount: Number(koreksi[id].amount), note: koreksi[id].note.trim() }));
    aksi("sahkan", "approve", { corrections }, "Lembar disahkan.");
  };
  const lanjutkan = () => aksi("lanjut", "approve", {}, "Pengesahan lembar diteruskan.");
  const kembalikan = async () => {
    const reason = await askReason({ title: `Kembalikan lembar ${sheet.number}?`,
      message: "Lembar kembali menjadi draf supaya penyiap bisa memperbaikinya.", confirmLabel: "Kembalikan" });
    if (reason) aksi("kembalikan", "return", { reason }, "Lembar dikembalikan ke penyiap.");
  };
  const batalkan = async () => {
    const reason = await askReason({ title: `Batalkan lembar ${sheet.number}?`,
      message: "Lembar draf dibatalkan dan tidak dipakai lagi. Baris yang sama bisa dibuat di lembar lain.", confirmLabel: "Batalkan lembar",
      danger: true });
    if (reason) aksi("batalkan", "cancel", { reason }, "Lembar dibatalkan.");
  };
  const hapusBaris = async (x) => {
    const ok = await askConfirm({ title: "Hapus baris ini?", message: `${x.sales_name} · ${x.component_name} · ${x.basis_label}`,
      confirmLabel: "Hapus baris", danger: true });
    if (!ok) return;
    jalan("hapus", async () => {
      const r = await kunciAksi.send({ hapus: x.id }, (k) => moneyDelete(`${API}/incentive/sheets/${sheet.id}/lines/${x.id}`, k));
      terima(r.data, "Baris dihapus.");
    });
  };
  const ekspor = () => jalan("ekspor", async () => {
    const r = await axios.get(`${API}/incentive/sheets/${sheet.id}/export`, { responseType: "blob" });
    const m = /filename="([^"]+)"/.exec(String(r.headers?.["content-disposition"] || ""));
    const url = URL.createObjectURL(r.data);
    const a = document.createElement("a");
    a.href = url; a.download = m ? m[1] : `lembar-insentif-${todayWib()}.xlsx`; a.click();
    URL.revokeObjectURL(url);
  });

  const nilaiEdit = (x) => (edit[x.id]?.amount !== undefined ? edit[x.id].amount : (x.amount ?? ""));
  const catatanEdit = (x) => (edit[x.id]?.note !== undefined ? edit[x.id].note : (x.note || ""));
  const ubahEdit = (x, p) => setEdit((e) => ({ ...e, [x.id]: { ...(e[x.id] || {}), ...p } }));
  const ubahKoreksi = (x, p) => setKoreksi((k) => ({ ...k, [x.id]: { ...(k[x.id] || {}), ...p } }));

  const barisRinci = rinci && lines.find((x) => x.id === rinci);
  const kolom = [
    { key: "sales_name", header: "Sales", mobile: "title", lebar: 170, render: (x) => (
      <span className="inline-flex max-w-full items-center gap-1.5">
        <button type="button" className="link-button min-w-0 truncate font-semibold" data-testid={`isheet-toggle-${x.id}`}
          title={`Buka rincian ${x.sales_name}`} onClick={() => setRinci(x.id)}>{x.sales_name}</button>
        {(drift[x.id] || []).length > 0 && <StatusBadge tone="warning" icon="alert" label="Berubah sejak dipotret" testId={`isheet-drift-flag-${x.id}`} />}
      </span>) },
    { key: "component_name", header: "Komponen", mobile: "subtitle", lebar: 170, render: (x) => (
      <span title={x.is_adjustment ? `Penyesuaian atas ${x.adjusts?.sheet_number || "—"}` : x.component_name}>{x.is_adjustment ? "Penyesuaian: " : ""}{x.component_name}</span>) },
    { key: "basis_label", header: "Periode dasar", priority: 5 },
    { key: "omzet", header: "Omzet (Rp)", align: "right", priority: 1, render: (x) => angka(x.snapshot?.omzet_bersih) },
    { key: "pct_omzet", header: "% target", mobileLabel: "Omzet, % target", align: "right", priority: 2, render: (x) => (x.snapshot?.target_sales ? persen(x.snapshot?.pct_omzet) : "—") },
    { key: "cair", header: "Uang masuk (Rp)", align: "right", priority: 3, render: (x) => angka(x.snapshot?.uang_masuk) },
    { key: "pct_cair", header: "% target", mobileLabel: "Uang masuk, % target", align: "right", priority: 4, render: (x) => (x.snapshot?.target_collection ? persen(x.snapshot?.pct_pencairan) : "—") },
    { key: "amount", header: "Insentif (Rp)", mobile: "amount", align: "right", render: (x) => (bisaUbah ? (
      <input className="field w-32 text-right tabular-nums" inputMode="numeric" data-testid={`isheet-amount-${x.id}`}
        aria-label={`Nominal ${x.sales_name} ${x.component_name} ${x.basis_label}`} placeholder="Ketik nominal"
        value={tampilNominal(nilaiEdit(x))} onChange={(e) => ubahEdit(x, { amount: bacaNominal(e.target.value, x.is_adjustment) })} />
    ) : bisaPutus ? (
      <input className="field w-32 text-right tabular-nums" inputMode="numeric" data-testid={`isheet-correct-${x.id}`}
        aria-label={`Koreksi nominal ${x.sales_name} ${x.component_name} ${x.basis_label}`}
        value={tampilNominal(koreksi[x.id]?.amount !== undefined ? koreksi[x.id].amount : x.amount)}
        onChange={(e) => ubahKoreksi(x, { amount: bacaNominal(e.target.value, x.is_adjustment) })} />
    ) : <b data-testid={`isheet-amount-text-${x.id}`}>{angka(x.amount)}</b>) },
    { key: "note", header: "Catatan", lebar: 190, priority: 0, render: (x) => (bisaUbah ? (
      <input className="field w-full min-w-[120px]" data-testid={`isheet-note-${x.id}`} maxLength={500} aria-label={`Catatan ${x.sales_name}`}
        value={catatanEdit(x)} placeholder={x.is_adjustment ? "Wajib" : ""} onChange={(e) => ubahEdit(x, { note: e.target.value })} />
    ) : bisaPutus && dikoreksi.includes(x.id) ? (
      <input className="field w-full min-w-[120px]" data-testid={`isheet-correct-note-${x.id}`} maxLength={500}
        aria-label={`Catatan koreksi ${x.sales_name}`} placeholder="Catatan koreksi (wajib)"
        value={koreksi[x.id]?.note || ""} onChange={(e) => ubahKoreksi(x, { note: e.target.value })} />
    ) : (x.approver_note ? `${x.note ? `${x.note}. ` : ""}Pemutus: ${x.approver_note}` : x.note)) },
    lines.some((x) => x.paid_run_id) && { key: "paid", header: "Dibayar", priority: 6, render: (x) => (x.paid_run_id
      ? <span className="text-kn-success-text" data-testid={`isheet-paid-${x.id}`}>Dibayar lewat {x.paid_run_number || "penggajian"}</span> : null) },
  ].filter(Boolean);
  const mati = !!busy;
  const keterangan = alasan || ajukanAlasan || (bisaPutus ? "Ubah nominal di tabel untuk mengoreksi; catatan wajib." : "");

  return (
    <DetailPopup open onClose={onClose} testId="isheet-modal" maxWidth="max-w-6xl" title={`Lembar insentif ${sheet?.number || ""}`.trim()}
      subtitle={sheet ? [pt, `Periode bayar ${formatPeriod(sheet.pay_period)}`, sheet.title].filter(Boolean).join(", ") : ""}
      badges={sheet && <StatusLembar status={status} testId="isheet-status" />}
      actions={state === "ready" && (
        <>
          {status === "draft" && kotor.length > 0 && (
            <Button jenis="utama" kecil testId="isheet-save" disabled={mati} onClick={simpanNominal}>{busy === "simpan" ? "Menyimpan…" : `Simpan nominal (${kotor.length})`}</Button>)}
          {status === "draft" && (
            <Button jenis={kotor.length ? "biasa" : "utama"} kecil icon={Send} testId="isheet-submit" disabled={!bisaUbah || mati || !!ajukanAlasan} onClick={ajukan}>Ajukan</Button>)}
          {status === "approving" && (
            <Button jenis="utama" kecil icon={CheckCircle2} testId="isheet-resume" disabled={!bisaLanjut || mati} onClick={lanjutkan}>Lanjutkan pengesahan</Button>)}
          {status === "submitted" && (
            <>
              <Button jenis="utama" kecil icon={CheckCircle2} testId="isheet-approve" disabled={!bisaPutus || mati} onClick={sahkan}>Sahkan</Button>
              <Button kecil testId="isheet-return" disabled={!bisaPutus || mati} onClick={kembalikan}>Kembalikan</Button>
            </>)}
          <RowMenu label="Aksi lain lembar ini" testId="isheet-menu" items={[
            status === "draft" && { key: "segarkan", label: "Segarkan angka dasar", icon: RefreshCw, testId: "isheet-refresh", disabled: !bisaUbah || mati || !lines.length, title: alasan || (!lines.length ? "Belum ada baris." : undefined), onClick: segarkan },
            { key: "ekspor", label: "Unduh Excel", icon: Download, testId: "isheet-export", disabled: mati, onClick: ekspor },
            status === "draft" && { key: "batal", label: "Batalkan lembar", icon: Ban, bahaya: true, testId: "isheet-cancel", disabled: !bisaUbah || mati, title: alasan || undefined, onClick: batalkan },
          ]} />
        </>)}>
      <div data-testid="isheet-detail">
        {state === "loading" ? (
          <p className="text-fs-14 text-kn-text-2" role="status" data-testid="isheet-loading">Memuat lembar insentif…</p>
        ) : state === "error" ? (
          <ErrorNotice testId="isheet-error" message={`Lembar insentif gagal dimuat. ${err}`.trim()} onRetry={load} />
        ) : (
          <>
            <div className="mb-3 flex flex-wrap items-baseline gap-x-4 gap-y-1" data-testid="isheet-meta">
              <p className="text-fs-16 font-semibold tabular-nums" data-testid="isheet-total">
                Total {formatCurrency(sheet.totals?.amount || 0)}
                {dikoreksi.length > 0 && <span className="ml-2 text-fs-14 font-normal text-kn-warning-text">setelah koreksi {formatCurrency(totalKoreksi)}</span>}
              </p>
              <span className="text-fs-14 text-kn-text-2">Penyiap {sheet.prepared_by?.name || "—"}{sheet.approved_by?.name ? `, pemutus ${sheet.approved_by.name}` : ""}</span>
              {sheet.payroll_linked && (
                <span className="inline-flex flex-wrap items-center gap-x-2 text-fs-14" data-testid="isheet-journal-row">
                  <JournalStatusBar doc={sheet} testId="isheet-journal" />
                  {sheet.journal_date && <span className="text-kn-text-2">per {formatDate(sheet.journal_date)}</span>}
                  {sheet.gl_status === "posted" && sheet.journal_entry_id && canCurrent("accounting", "view") && (
                    <Button jenis="teks" kecil testId="isheet-journal-link"
                      onClick={() => openDocument({ view: "general-ledger", focus_type: "journal_entry", focus_id: sheet.journal_entry_id })}>Lihat jurnal</Button>)}
                </span>)}
            </div>
            {teksPitaGaji(sheet) && <div className="notice-bar info mb-3" data-testid="isheet-payroll-note"><span>{teksPitaGaji(sheet)}</span></div>}
            {msg && <div className="mb-3"><OkNotice message={msg} testId="isheet-msg" /></div>}
            {actErr && <ErrorNotice testId="isheet-act-error" message={actErr} />}
            <ListToolbar testId="isheet-toolbar" count={<span data-testid="isheet-count">{tampil.length} dari {lines.length} baris</span>}
              actions={status === "draft" && (
                <>
                  <Button kecil icon={Undo2} testId="isheet-add-adj" disabled={!bisaUbah || mati} onClick={() => setForm("penyesuaian")}>Tambah penyesuaian</Button>
                  <Button kecil icon={Plus} testId="isheet-add" disabled={!bisaUbah || mati} onClick={() => setForm("baris")}>Tambah baris</Button>
                </>)}>
              {lines.length > 0 && <SearchInput testId="isheet-search" value={cari} onChange={setCari} placeholder="Cari sales atau komponen" />}
              <HelpTip testId="isheet-help" text="Angka dasar dipotret saat baris dibuat dan tidak berubah sesudah lembar disahkan. Klik nama sales untuk rincian potretnya: target, omzet, retur, uang masuk, dan realisasi harga." />
            </ListToolbar>
            {keterangan && <p className="mb-2 text-fs-14 text-kn-text-2" data-testid={alasan ? "isheet-why" : ajukanAlasan ? "isheet-submit-why" : "isheet-correct-hint"}>{keterangan}</p>}
            <ResponsiveTable testId="isheet-table" rows={tampil} rowTestId={(x) => `isheet-row-${x.id}`} what="baris" filtered={Boolean(cari.trim())} onReset={() => setCari("")}
              activeKey={rinci} onRowClick={bisaUbah || bisaPutus ? undefined : (x) => setRinci(x.id)} columns={kolom} cardFields={3}
              empty={<EmptyState compact testId="isheet-empty" title="Lembar ini belum punya baris."
                text={bisaUbah ? "Tambah baris untuk tiap sales dan komponen yang diputuskan." : undefined} />} />
            {(sheet.history || []).length > 0 && (
              <div className="mt-5" data-testid="isheet-history">
                <p className="text-fs-14 font-semibold text-kn-text">Riwayat</p>
                <ul className="mt-1 space-y-1 text-fs-14 text-kn-text-2">
                  {sheet.history.slice().reverse().slice(0, 12).map((h, i) => (
                    <li key={`${h.at}-${i}`}>{formatDateTime(h.at)}, {h.by_name || "—"}: {AKSI_RIWAYAT[h.action] || labelStatusLembar(h.to_status)}{h.reason ? ` (${h.reason})` : ""}</li>))}
                </ul>
              </div>)}
          </>
        )}
      </div>
      <RincianBaris x={barisRinci} drift={(barisRinci && drift[barisRinci.id]) || []} onClose={() => setRinci("")} bisaHapus={bisaUbah && !mati} onHapus={hapusBaris} />
      <FormBaris open={form === "baris"} onClose={() => setForm("")} sheet={sheet} penyesuaian={false} onSaved={(d) => terima(d, "Baris ditambahkan dan angka dasarnya dipotret.")} />
      <FormBaris open={form === "penyesuaian"} onClose={() => setForm("")} sheet={sheet} penyesuaian onSaved={(d) => terima(d, "Baris penyesuaian ditambahkan.")} />
    </DetailPopup>
  );
}

/** Rincian potret satu baris: angka dasar saat dipotret, catatan data, dan selisihnya dengan angka sekarang. */
function RincianBaris({ x, drift, onClose, bisaHapus, onHapus }) {
  const s = x?.snapshot || {};
  return (
    <DetailPopup open={Boolean(x)} onClose={onClose} testId="isheet-rinci" maxWidth="max-w-2xl" title={x?.sales_name || "Rincian"}
      subtitle={x ? `${x.component_name}, ${x.basis_label}` : ""}
      actions={x && bisaHapus && <Button jenis="bahaya" kecil icon={Trash2} testId={`isheet-del-${x.id}`} onClick={() => { onClose(); onHapus(x); }}>Hapus baris</Button>}>
      {x && (
        <div className="space-y-3">
          <p className="text-fs-14 text-kn-text-2" data-testid={`isheet-taken-${x.id}`}>Dipotret {formatDateTime(s.taken_at)}, definisi versi {s.definition_version ?? "—"}.</p>
          <DaftarFakta rows={[
            x.is_adjustment && { label: "Penyesuaian atas", value: x.adjusts?.sheet_number || "—" },
            ...RINCIAN.filter(([, f]) => f !== "margin_pct" || s.margin_pct !== undefined)
              .map(([label, f, jenis]) => ({ label, value: jenis === "pct" ? persen(s[f]) : formatCurrency(s[f] || 0) })),
            { label: "Insentif", value: <b>{x.amount === null || x.amount === undefined ? "Belum diisi" : formatCurrency(x.amount)}</b> },
            x.amount_prepared !== undefined && x.amount_prepared !== null && x.amount_prepared !== x.amount && { label: "Nominal dari penyiap", value: formatCurrency(x.amount_prepared) },
            { label: "Catatan", value: x.note || "—" },
            x.approver_note && { label: "Catatan pemutus", value: x.approver_note },
          ].filter(Boolean)} />
          {(s.catatan_data || []).length > 0 && <ul className="text-fs-14 text-kn-warning-text">{s.catatan_data.map((c) => <li key={c.code}>{c.text}</li>)}</ul>}
          {drift.map((d) => (
            <div key={d.field} className="notice-bar warning" data-testid={`isheet-drift-${x.id}-${d.field}`}>
              <AlertTriangle size={14} aria-hidden="true" /><span>{teksBerubah(d)}. Potret tidak berubah; koreksinya lewat baris penyesuaian.</span></div>))}
        </div>)}
    </DetailPopup>
  );
}
