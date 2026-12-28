/**
 * CapaianView — KM-T2 · SDM › Kinerja & Insentif › **Capaian** (view `incentive-capaian`).
 *
 * Pemutus insentif memilih periode lalu melihat per sales: target & capaian omzet, target & capaian pencairan, kualitas
 * harga jual. Setiap angka Omzet / Retur / Uang masuk bisa ditelusuri sampai dokumennya (panel telusur
 * `CapaianSourcesPanel`, pop-up rincian baku `DetailModal`); baris yang dicentang dijumlahkan DI LAYAR dari angka yang sedang tampil (tanpa permintaan baru).
 * Layar ini hanya membaca angka. KM-T3 — satu tombol tulis: "Buat lembar insentif dari tampilan ini" (izin
 * `incentive.prepare`, sales dicentang) membuat lembar draf berisi satu baris per sales; nominalnya diketik di lembar.
 *
 * Sumber: GET /api/incentive/achievement (izin `incentive.view`; kolom margin hanya bila server mengirimnya — izin
 * `incentive.view_margin`) · GET …/achievement/sources · GET …/achievement/export (.xlsx). "Semua PT" → satu kalimat
 * (definisi angka berbeda di tiap PT), tanpa memanggil server.
 *
 * G7-L5 — satu bilah pilihan: periode · kelompok · cari, sisanya (pembanding, kolom, kumulatif, simpan tampilan) di balik tombol
 * "Tampilan". Satu baris judul kolom (dulu dua tingkat); jumlah = baris terakhir tabel.
 * Tampilan tersimpan (saringan, pengelompokan, kolom) di peramban per pengguna: `kn.capaian.tampilan.<id pengguna>`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ClipboardList, Download, Save, SlidersHorizontal } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { useEntityScope } from "../../context/EntityScopeContext";
import { useAppNav } from "../../context/AppNavContext";
import { canCurrent } from "../../config/roles";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { NOMINAL_MASK_RP, formatCurrency, formatDate, formatDecimal, isMasked, todayWib } from "../../utils/formatters";
import { pilihanPeriode } from "./IncentiveSetupView";
import CapaianSourcesPanel from "./CapaianSourcesPanel";
import { pilihanDasar } from "./IncentiveSheetDetail";

export const TEKS_SEMUA_PT = "Pilih satu PT untuk melihat Capaian. Definisi angka berbeda di tiap PT.";
export const TEKS_MEMUAT = "Memuat capaian…";
export const TEKS_GALAT = "Capaian gagal dimuat.";
export const TEKS_KOSONG = "Belum ada penjualan atau uang masuk pada periode ini.";
export const JENIS_PERIODE = [{ value: "month", label: "Bulan" }, { value: "quarter", label: "Triwulan" },
  { value: "year", label: "Tahun" }, { value: "range", label: "Rentang tanggal" }];
export const BANDING = [{ value: "none", label: "Tidak" }, { value: "prev", label: "Periode sebelumnya" },
  { value: "yoy", label: "Periode sama tahun lalu" }];
export const KELOMPOK = [{ value: "sales", label: "Sales" }, { value: "customer", label: "Pelanggan" },
  { value: "category", label: "Kategori produk" }, { value: "price_source", label: "Sumber harga" }];
export const PILIHAN_KOLOM = [{ value: "ringkas", label: "Ringkas" }, { value: "omzet", label: "Omzet" },
  { value: "pencairan", label: "Pencairan" }, { value: "harga", label: "Kualitas harga" }, { value: "lain", label: "Lain" },
  { value: "semua", label: "Semua kolom" }];
const NAMA_KELOMPOK = { sales: "sales", customer: "pelanggan", category: "kategori", price_source: "sumber harga" };
const JUDUL_KELOMPOK = { sales: "Sales", customer: "Pelanggan", category: "Kategori produk", price_source: "Sumber harga" };

/** Kolom tabel — kelompok, judul persis spesifikasi, jenis angka. `perSales` = hanya saat dikelompokkan per sales. */
export const KOLOM = [
  { f: "target_sales", g: "omzet", label: "Target omzet", kind: "target", perSales: true },
  { f: "omzet", g: "omzet", label: "Omzet", kind: "money", drill: "omzet", ringkas: true },
  { f: "pct_omzet", g: "omzet", label: "Capaian omzet", kind: "pct", perSales: true, ringkas: true },
  { f: "retur", g: "omzet", label: "Retur", kind: "money", drill: "retur" },
  { f: "omzet_bersih", g: "omzet", label: "Omzet bersih", kind: "money", compare: true, ringkas: true },
  { f: "target_collection", g: "pencairan", label: "Target pencairan", kind: "target", perSales: true },
  { f: "uang_masuk", g: "pencairan", label: "Uang masuk", kind: "money", drill: "uang_masuk", compare: true, ringkas: true },
  { f: "pct_pencairan", g: "pencairan", label: "Capaian pencairan", kind: "pct", perSales: true, ringkas: true },
  { f: "sisa_piutang", g: "pencairan", label: "Sisa piutang", kind: "money", perSales: true, piutang: true },
  { f: "lewat_tempo", g: "pencairan", label: "Lewat tempo", kind: "money", perSales: true, piutang: true },
  { f: "realisasi_harga_pct", g: "harga", label: "Realisasi harga", kind: "pct", ringkas: true },
  { f: "rata_potongan_pct", g: "harga", label: "Rata-rata potongan", kind: "pct" },
  { f: "porsi_bawah_acuan_pct", g: "harga", label: "Di bawah harga acuan", kind: "pct" },
  { f: "margin_pct", g: "harga", label: "Margin", kind: "pct", margin: true },
  { f: "pelanggan_baru", g: "lain", label: "Pelanggan baru", kind: "count", perSales: true },
  { f: "jumlah_pesanan", g: "lain", label: "Pesanan", kind: "count" },
  { f: "catatan_data", g: "lain", label: "Catatan data", kind: "notes" },
];
const METRIK_LABEL = { omzet: "Omzet", retur: "Retur", uang_masuk: "Uang masuk" };

/** Kolom yang tampil untuk pilihan `kolom`; margin hanya bila server mengirimnya (izin `incentive.view_margin`). */
export function kolomTampil(kolom, { perSales, marginVisible }) {
  return KOLOM.filter((c) => (!c.perSales || perSales) && (!c.margin || marginVisible)
    && (kolom === "semua" || (kolom === "ringkas" ? c.ringkas : c.g === kolom)));
}

/** Persen satu desimal dengan koma: 86.2 → "86,2 %"; kosong → "—". */
export const persen = (v) => (v === null || v === undefined ? "—" : `${formatDecimal(v, 1, 1)} %`);
/** Angka uang di sel tabel (tanpa "Rp" — keterangan di atas tabel): 1000000000 → "1.000.000.000"; kosong → "—".
 *  Tinjauan G3 (susulan 2) — nominal tersamar untuk peran pembaca ("••••") → "Rp ••••" (dulu "NaN"). */
export const angka = (v) => (v === null || v === undefined ? "—"
  : isMasked(v) ? NOMINAL_MASK_RP : Math.round(Number(v)).toLocaleString("id-ID"));

/** "Omzet: …; pencairan: …; milik: …; harga acuan: …; berlaku sejak {tanggal} (versi {n})". */
export function barisDefinisi(def) {
  if (!def) return "";
  const lbl = (f) => (def.labels || []).find((x) => x.field === f)?.value_label || "—";
  return `Omzet: ${lbl("dasar_omzet")}; pencairan: ${lbl("isi_pencairan")}; milik: ${lbl("pemilik_angka")}; `
    + `harga acuan: ${lbl("harga_acuan")}; berlaku sejak ${formatDate(def.effective_from)} (versi ${def.version})`;
}

/** PP-09 (PG-730) — nota koreksi dihitung penuh pada tanggalnya di layar ini, di pembukuan sebesar barang yang sudah terkirim; "" bila sama. */
export function teksBedaCapaian(rec) {
  const d = Number(rec?.capaian_diff || 0);
  if (isMasked(rec?.capaian_diff) || Math.abs(d) < 1) return "";
  return `Omzet di layar ini ${formatCurrency(Math.abs(d))} lebih ${d < 0 ? "kecil" : "besar"} dari pembukuan, karena nota koreksi pesanan dihitung penuh pada tanggal notanya.`;
}

/** Peringatan pencocokan bila omzet atau pencairan belum cocok dengan pembukuan; "" bila cocok. */
export function teksPeringatan(rec) {
  if (!rec || (rec.omzet_ok && rec.pencairan_ok)) return "";
  return `Angka belum cocok dengan pembukuan (omzet selisih ${formatCurrency(Math.abs(rec.omzet_diff || 0))}, pencairan `
    + `selisih ${formatCurrency(Math.abs(rec.pencairan_diff || 0))}). Lihat rinciannya di tab Aturan Insentif.`;
}

/** Selisih terhadap pembanding: "+Rp 480.000.000 dari Sep 2026" (dua bagian supaya angka tidak terpotong). */
export function selisihPembanding(cur, prev, label) {
  if (cur === null || cur === undefined || !label) return null;
  if (isMasked(cur) || isMasked(prev)) return { angka: NOMINAL_MASK_RP, dari: `dari ${label}` };   // bukan "+Rp 0"
  const d = Number(cur || 0) - Number(prev || 0);
  return { angka: `${d < 0 ? "−" : "+"}${formatCurrency(Math.abs(d))}`, dari: `dari ${label}` };
}

/** Bilah jumlah pilihan dari angka yang SEDANG TAMPIL (tanpa permintaan ke server). "" = tidak ada pilihan. */
export function teksPilihan(rows, selected) {
  const pilih = (rows || []).filter((r) => selected.has(r.key));
  if (!pilih.length) return "";
  const n = pilih.length;
  const om = pilih.reduce((s, r) => s + Number(r.omzet_bersih || 0), 0);
  let out = `${n} baris dipilih · Omzet bersih: jumlah ${formatCurrency(om)} · rata-rata ${formatCurrency(Math.round(om / n))}`;
  if (pilih.every((r) => r.uang_masuk !== null && r.uang_masuk !== undefined)) {
    const um = pilih.reduce((s, r) => s + Number(r.uang_masuk || 0), 0);
    out += ` · Uang masuk: jumlah ${formatCurrency(um)} · rata-rata ${formatCurrency(Math.round(um / n))}`;
  }
  return out;
}

/** Jam data WIB "HH:MM" dari stempel ISO. */
export function jamData(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Jakarta" }).replace(".", ":");
}

/** KM-T3 — konfirmasi bila pencocokan angka KM-T1 merah sebelum lembar dibuat dari Capaian. */
export const TEKS_REKON_MERAH = "Angka omzet atau pencairan belum cocok dengan pembukuan. Tetap buat lembar?";

/** KM-T3 — alasan "Buat lembar insentif dari tampilan ini" mati (ditulis di samping tombol). "" = boleh. */
export function alasanBuatLembar({ canPrepare, perSales, nPilih }) {
  if (!canPrepare) return "Membuat lembar butuh akses Siapkan lembar insentif di modul Kinerja & Insentif.";
  if (!perSales) return "Kelompokkan menurut Sales untuk membuat lembar.";
  if (!nPilih) return "Centang sales yang akan dibuatkan lembar.";
  return "";
}

export const kunciTampilan = (userId) => `kn.capaian.tampilan.${userId || "anon"}`;
const BAWAAN = { jenis: "month", banding: "none", kumulatif: false, kelompok: "sales", kolom: "ringkas", adaAngka: true, cari: "" };

export function bacaTampilan(userId) {
  try {
    const raw = window.localStorage.getItem(kunciTampilan(userId));
    return raw ? { ...BAWAAN, ...JSON.parse(raw) } : { ...BAWAAN };
  } catch (_) { return { ...BAWAAN }; }
}

function simpanTampilan(userId, v) {
  try { window.localStorage.setItem(kunciTampilan(userId), JSON.stringify(v)); return true; } catch (_) { return false; }
}

function Sel({ c, row, cmp, onDrill, piutang }) {
  const v = row[c.f];
  if (piutang && c.piutang) return <span className="text-kn-text-2">{piutang === "menyusul" ? "Menghitung…" : "Belum termuat"}</span>;
  if (c.kind === "notes") {
    const n = row.catatan_data || [];
    return n.length ? <ul className="space-y-0.5 text-fs-12 text-kn-warning-text">{n.map((x) => <li key={x.code}>{x.text}</li>)}</ul>
      : <span className="text-kn-text-2">—</span>;
  }
  if (c.kind === "pct") return <span className={v === null || v === undefined ? "text-kn-text-2" : ""}>{persen(v)}</span>;
  if (c.kind === "count") return <span className={!v ? "text-kn-text-2" : ""}>{v ?? "—"}</span>;
  if (c.kind === "target") return <span className={!v ? "text-kn-text-2" : ""}>{v ? angka(v) : "—"}</span>;
  const nol = v === null || v === undefined || Number(v) === 0;
  const isi = c.drill && !nol ? (
    <button type="button" className="link-button tabular-nums" data-testid={`cap-drill-${c.drill}-${row.key || "tanpa"}`} onClick={() => onDrill(c.drill, row)}>{angka(v)}</button>
  ) : <span className={nol ? "text-kn-text-2" : ""}>{v === null || v === undefined ? "—" : angka(v)}</span>;
  const sel = c.compare && cmp ? selisihPembanding(v, cmp.by_key?.[row.key]?.[c.f], cmp.label) : null;
  return (<>{isi}{sel && <span className="block text-fs-12 text-kn-text-2" data-testid={`cap-cmp-${c.f}-${row.key || "tanpa"}`}>
    <span className="whitespace-nowrap">{sel.angka}</span> <span className="whitespace-nowrap">{sel.dari}</span></span>}</>);
}

export default function CapaianView({ currentUser }) {
  const { selectedEntity } = useEntityScope();
  const allPt = !selectedEntity || selectedEntity === "all";
  const uid = currentUser?.id || "";
  const [view, setView] = useState(() => bacaTampilan(uid));
  const [periode, setPeriode] = useState("");
  const [dari, setDari] = useState("");
  const [sampai, setSampai] = useState("");
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [piutang, setPiutang] = useState("");   // "menyusul" = kolom sisa piutang & lewat tempo masih dihitung; "gagal"
  const [err, setErr] = useState("");
  const [selected, setSelected] = useState(() => new Set());
  const [panel, setPanel] = useState(null);
  const [msg, setMsg] = useState("");
  const [busyExport, setBusyExport] = useState(false);
  const [exportErr, setExportErr] = useState("");
  const [bukaTampilan, setBukaTampilan] = useState(false);
  const ubah = (patch) => { setView((v) => ({ ...v, ...patch })); setMsg(""); };
  // KM-T3 — buat lembar insentif dari sales yang dicentang.
  const nav = useAppNav();
  const canPrepare = canCurrent("incentive", "prepare");
  const [lembar, setLembar] = useState(null);
  const [komponen, setKomponen] = useState([]);
  const [busyLembar, setBusyLembar] = useState(false);
  const [errLembar, setErrLembar] = useState("");
  const kunciLembar = useIntentKey("isheet-cap");

  // `periode` = pilihan pengguna; kosong = periode berjalan menurut server (tahun buku PT), tanpa memuat dua kali.
  const params = useMemo(() => {
    const p = { period_type: view.jenis, group_by: view.kelompok, compare: view.banding };
    if (view.jenis === "range") { p.date_from = dari; p.date_to = sampai; } else if (periode) p.period = periode;
    if (view.kumulatif && view.jenis === "month") p.cumulative = true;
    return p;
  }, [view.jenis, view.kelompok, view.banding, view.kumulatif, periode, dari, sampai]);
  const rangeBelumLengkap = view.jenis === "range" && (!dari || !sampai);

  // G5-D — per sales: tabel dulu tanpa sisa piutang (hitungan terpanjang), lalu jawaban lengkap menggantikannya di tempat.
  // `giliran` = permintaan terakhir; jawaban saringan lama tidak dipasang.
  const giliran = useRef(0);
  const lengkapi = useCallback(async (my) => {
    setPiutang("menyusul");
    try {
      const r = await axios.get(`${API}/incentive/achievement`, { params });
      if (my === giliran.current) { setData(r.data); setPiutang(""); }
    } catch (e) { if (my === giliran.current) setPiutang("gagal"); }
  }, [params]);
  const load = useCallback(async () => {
    const my = ++giliran.current;
    if (allPt || rangeBelumLengkap) return;
    setState("loading");
    try {
      const r = await axios.get(`${API}/incentive/achievement`, { params: params.group_by === "sales" ? { ...params, ringan: true } : params });
      if (my !== giliran.current) return;
      setData(r.data); setErr(""); setState("ready"); setSelected(new Set());
      if (r.data?.piutang_menyusul) await lengkapi(my); else setPiutang("");
    } catch (e) { if (my === giliran.current) { setErr(apiErrorText(e) || ""); setState("error"); } }
  }, [params, allPt, rangeBelumLengkap, lengkapi]);
  const periodeTampil = periode || (data?.period?.type === view.jenis ? data?.period?.key : "") || "";
  // Telusur & ekspor memakai periode yang SEDANG TAMPIL (bukan "periode berjalan" saat pengguna belum memilih).
  const paramsTampil = useMemo(() => (data?.period?.key && view.jenis !== "range" && data.period.type === view.jenis
    ? { ...params, period: data.period.key } : params), [params, data, view.jenis]);
  useEffect(() => { load(); }, [load, selectedEntity]);

  const perSales = (data?.group_by || view.kelompok) === "sales";
  const cols = kolomTampil(view.kolom, { perSales, marginVisible: !!data?.margin_visible });
  const help = data?.definition?.columns || {};
  const rows = useMemo(() => data?.rows || [], [data]);
  const ber = rows.filter((r) => r.has_numbers);
  const tampil = useMemo(() => {
    const q = (view.cari || "").trim().toLowerCase();
    return rows.filter((r) => (!view.adaAngka || r.has_numbers) && (!q || String(r.name || "").toLowerCase().includes(q)));
  }, [rows, view.cari, view.adaAngka]);
  const pilihan = teksPilihan(tampil, selected);
  const cmp = data?.compare?.label ? data.compare : null;
  const semua = tampil.length > 0 && tampil.every((r) => selected.has(r.key));
  const togel = (k) => setSelected((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const togelSemua = () => setSelected((s) => {
    const n = new Set(s);
    tampil.forEach((r) => (semua ? n.delete(r.key) : n.add(r.key)));
    return n;
  });
  const peringatan = teksPeringatan(data?.reconciliation);
  const bedaBuku = teksBedaCapaian(data?.reconciliation);
  const periodeLabel = data?.period?.label || "";
  const salesDipilih = perSales ? tampil.filter((r) => r.key && selected.has(r.key)).map((r) => r.key) : [];
  const alasanLembar = alasanBuatLembar({ canPrepare, perSales, nPilih: salesDipilih.length });
  const kompLembar = komponen.find((c) => c.id === lembar?.component_id);
  const jenisLembar = kompLembar && kompLembar.basis_period_type !== "free" ? kompLembar.basis_period_type : (lembar?.jenis || "month");
  const bukaLembar = async () => {
    setErrLembar("");
    setLembar({ pay_period: todayWib().slice(0, 7), component_id: "", jenis: "month", periode: "" });
    try {
      const r = await axios.get(`${API}/incentive/sheets/options`);
      setKomponen(r.data?.components || []);
    } catch (e) { setErrLembar(apiErrorText(e) || "Daftar komponen gagal dimuat."); }
  };
  const pilihKomponen = (id) => {
    const c = komponen.find((x) => x.id === id);
    const jenis = c && c.basis_period_type !== "free" ? c.basis_period_type : "month";
    const tampilSama = data?.period?.type === jenis && !data?.period?.cumulative;
    setLembar((l) => ({ ...l, component_id: id, jenis, periode: tampilSama ? data.period.key : "" }));
  };
  const buatLembar = async () => {
    if (!lembar?.pay_period || !lembar?.component_id || !lembar?.periode) { setErrLembar("Isi periode bayar, komponen, dan periode dasar."); return; }
    const rec = data?.reconciliation;
    if (rec && !(rec.omzet_ok && rec.pencairan_ok)) {
      const ok = await askConfirm({ title: "Angka belum cocok dengan pembukuan", message: TEKS_REKON_MERAH, confirmLabel: "Tetap buat lembar" });
      if (!ok) return;
    }
    const body = { pay_period: lembar.pay_period, lines: salesDipilih.map((sid) => ({
      sales_id: sid, component_id: lembar.component_id, basis_period_type: jenisLembar, basis_period: lembar.periode })) };
    setBusyLembar(true); setErrLembar("");
    try {
      const r = await kunciLembar.send(body, (k) => moneyPost(`${API}/incentive/sheets`, body, k));
      setLembar(null);
      nav.go("incentive-sheets", { focus: { type: "incentive_sheet", id: r.data?.id, number: r.data?.number } });
    } catch (e) { setErrLembar(apiErrorText(e) || "Lembar gagal dibuat."); } finally { setBusyLembar(false); }
  };

  const drill = (metric, row) => setPanel({
    metric, metricLabel: METRIK_LABEL[metric], name: row.name, periodLabel: periodeLabel,
    params: { ...paramsTampil, compare: undefined, ...(perSales ? { sales_id: row.key } : { key: row.key }) },
  });
  const simpan = () => setMsg(simpanTampilan(uid, view) ? "Tampilan disimpan di peramban ini." : "Tampilan tidak bisa disimpan di peramban ini.");
  const ekspor = async () => {
    setBusyExport(true); setExportErr("");
    try {
      // Isi berkas = daftar yang sedang dilihat: saringan + cari + "hanya yang ada angkanya" (KN_37 §6).
      const r = await axios.get(`${API}/incentive/achievement/export`, {
        params: { ...paramsTampil, compare: undefined, q: (view.cari || "").trim() || undefined, only_numbers: view.adaAngka || undefined },
        responseType: "blob" });
      const cd = String(r.headers?.["content-disposition"] || "");
      const m = /filename="([^"]+)"/.exec(cd);
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url; a.download = m ? m[1] : `capaian-${todayWib()}.xlsx`; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { setExportErr(apiErrorText(e) || "Ekspor Excel gagal."); } finally { setBusyExport(false); }
  };

  if (allPt) {
    return (
      <div data-testid="incentive-capaian-view">
        <EntityScopeBanner testId="cap-scope" />
        <EmptyState title={TEKS_SEMUA_PT} testId="cap-all-pt" />
      </div>
    );
  }

  const adaTotal = data?.totals && tampil.length === rows.filter((r) => !view.adaAngka || r.has_numbers).length;
  const barisTabel = state === "ready" && ber.length > 0 ? [...tampil, ...(adaTotal ? [{ ...data.totals, key: "__total", name: "Total", total: true }] : [])] : [];
  const cmpTotal = cmp ? { ...cmp, by_key: { __total: cmp.totals } } : null;
  const opsi = (list) => list.map((o) => ({ key: o.value, label: o.label }));
  const jumlahUbahan = ["banding", "kolom", "kumulatif", "adaAngka"].filter((k) => view[k] !== BAWAAN[k]).length;
  const menunggu = !busyExport && (state !== "ready" || rangeBelumLengkap);

  return (
    <div data-testid="incentive-capaian-view">
      <EntityScopeBanner testId="cap-scope" />
      <ListToolbar testId="cap-filters" count={state === "ready" && ber.length > 0 && !rangeBelumLengkap ? (
        <span data-testid="cap-count">{tampil.length} dari {rows.length} {NAMA_KELOMPOK[data?.group_by] || "sales"}
          {view.adaAngka && rows.length > ber.length ? `, ${rows.length - ber.length} tanpa angka disembunyikan` : ""}</span>) : null}
        actions={(
          <>
            <Button icon={Download} testId="cap-export" sibuk={busyExport} disabled={busyExport || menunggu} onClick={ekspor}
              title={menunggu ? "Menunggu capaian termuat." : undefined}>Unduh Excel</Button>
            <Button jenis="utama" icon={ClipboardList} testId="cap-make-sheet" disabled={!!alasanLembar || state !== "ready"} onClick={bukaLembar}>Buat lembar insentif</Button>
          </>
        )}>
        <FilterSelect testId="cap-period-type" ariaLabel="Jenis periode" value={view.jenis} options={opsi(JENIS_PERIODE)} className="!min-w-[110px]"
          onChange={(v) => { ubah({ jenis: v, ...(v !== "month" ? { kumulatif: false } : {}) }); setPeriode(""); }} />
        {view.jenis === "range" ? (
          <>
            <KNDatePicker data-testid="cap-date-from" className="w-[150px]" aria-label="Dari tanggal" placeholder="Dari tanggal" value={dari} onChange={setDari} max={sampai || undefined} />
            <KNDatePicker data-testid="cap-date-to" className="w-[150px]" aria-label="Sampai tanggal" placeholder="Sampai tanggal" value={sampai} onChange={setSampai} min={dari || undefined} />
          </>
        ) : (
          <FilterSelect testId="cap-period" ariaLabel="Periode" value={periodeTampil} options={opsi(pilihanPeriode(view.jenis, periodeTampil))} onChange={setPeriode} />
        )}
        <FilterSelect testId="cap-group" ariaLabel="Kelompokkan menurut" value={view.kelompok} options={KELOMPOK.map((o) => ({ key: o.value, label: `Per ${o.label.toLowerCase()}` }))} onChange={(v) => ubah({ kelompok: v })} />
        <SearchInput className="sm:!max-w-[200px]" testId="cap-search" placeholder="Cari nama" ariaLabel="Cari nama" value={view.cari} onChange={(v) => ubah({ cari: v })} />
        <Button icon={SlidersHorizontal} testId="cap-view-options" aria-expanded={bukaTampilan} onClick={() => setBukaTampilan((v) => !v)}>
          {jumlahUbahan ? `Tampilan (${jumlahUbahan} diubah)` : "Tampilan"}</Button>
      </ListToolbar>
      {bukaTampilan && (
        <div className="kn-toolbar rounded-lg border border-kn-divider p-3 text-fs-13" data-testid="cap-toolbar">
          <label className="flex items-center gap-2">Bandingkan dengan
            <FilterSelect testId="cap-compare" ariaLabel="Bandingkan dengan" value={view.banding} options={opsi(BANDING)} onChange={(v) => ubah({ banding: v })} /></label>
          <label className="flex items-center gap-2">Kolom
            <FilterSelect testId="cap-columns" ariaLabel="Kolom" value={view.kolom} options={opsi(PILIHAN_KOLOM)} onChange={(v) => ubah({ kolom: v })} /></label>
          <label className="flex min-h-[36px] items-center gap-2" title={view.jenis !== "month" ? "Kumulatif hanya untuk periode Bulan." : undefined}>
            <input type="checkbox" data-testid="cap-cumulative" checked={!!view.kumulatif} disabled={view.jenis !== "month"}
              onChange={(e) => ubah({ kumulatif: e.target.checked })} />Dijumlah sejak awal tahun</label>
          {view.jenis !== "month" && <span className="text-fs-12 text-kn-text-2" data-testid="cap-cumulative-why">hanya untuk periode Bulan</span>}
          <label className="flex min-h-[36px] items-center gap-2">
            <input type="checkbox" data-testid="cap-only-numbers" checked={!!view.adaAngka} onChange={(e) => ubah({ adaAngka: e.target.checked })} />Hanya yang ada angkanya</label>
          <Button jenis="teks" icon={Save} testId="cap-save-view" onClick={simpan}>Simpan tampilan ini</Button>
        </div>
      )}
      {alasanLembar && state === "ready" && <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="cap-make-sheet-why">{alasanLembar}</p>}
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="cap-msg" />
      {exportErr && <ErrorNotice testId="cap-export-error" message={exportErr} />}
      {peringatan && state === "ready" && (
        <div className="notice-bar warning mb-3" role="alert" data-testid="cap-warning">
          <AlertTriangle size={16} aria-hidden="true" /><span>{peringatan}</span></div>
      )}
      {state === "ready" && bedaBuku && <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="cap-beda-buku">{bedaBuku}</p>}
      {state === "ready" && (data?.notes || []).map((n) => <p key={n} className="mb-2 text-fs-12 text-kn-text-2" data-testid="cap-note">{n}</p>)}
      {state === "ready" && piutang === "gagal" && <ErrorNotice testId="cap-piutang-error" message="Sisa piutang per sales belum bisa dimuat. Angka lain di tabel sudah benar." onRetry={() => lengkapi(giliran.current)} />}
      {rangeBelumLengkap ? (
        <p className="py-6 text-center text-fs-13 text-kn-text-2" data-testid="cap-range-hint">Pilih tanggal awal dan akhir (paling panjang 366 hari).</p>
      ) : state === "error" ? (
        <ErrorNotice testId="cap-error" message={`${TEKS_GALAT} ${err}`.trim()} onRetry={load} />
      ) : (
        <div className="kn-laporan" data-testid={barisTabel.length ? "cap-table" : undefined}>
          <ResponsiveTable halaman={false} testId="cap" rows={barisTabel} rowKey={(r) => r.key || "tanpa"} loading={state === "loading"} what="capaian"
            rowTestId={(r) => (r.total ? "cap-total" : `cap-row-${r.key || "tanpa"}`)} rowClassName={(r) => (r.total ? "kn-lap-akhir" : "")}
            filtered={ber.length > 0 && Boolean(view.cari)} onReset={() => ubah({ cari: "" })}
            empty={ber.length > 0 ? "Tidak ada nama yang cocok." : TEKS_KOSONG}
            columns={[
              { key: "name", mobile: "title", lebar: 260, header: (
                <label className="inline-flex items-center gap-2" title={help.sales}>
                  <input type="checkbox" aria-label="Pilih semua baris yang tampil" checked={semua} onChange={togelSemua} data-testid="cap-check-all" />
                  {JUDUL_KELOMPOK[data?.group_by] || "Sales"}</label>),
              render: (r) => (r.total ? "Total" : (
                <label className="inline-flex max-w-full items-center gap-2">
                  <input type="checkbox" aria-label={`Pilih ${r.name}`} checked={selected.has(r.key)} onChange={() => togel(r.key)} data-testid={`cap-check-${r.key || "tanpa"}`} />
                  <span className="min-w-0 truncate" title={r.name}>{r.name}</span>
                  {(r.catatan_data || []).length > 0 && !cols.some((c) => c.kind === "notes") && (
                    <span className="inline-flex shrink-0 items-center gap-1 text-fs-12 text-kn-warning-text" title={r.catatan_data.map((x) => x.text).join(" ")}
                      data-testid={`cap-notes-${r.key || "tanpa"}`}><AlertTriangle size={14} aria-hidden="true" />{r.catatan_data.length} catatan</span>)}
                </label>)) },
              ...cols.map((c, i) => ({
                key: c.f, align: c.kind === "notes" ? "left" : "right", wrap: c.kind === "notes", priority: i, mobileLabel: c.label,
                mobile: c.f === "omzet_bersih" ? "amount" : "field",
                header: <span title={help[c.f]} data-testid={`cap-head-${c.f}`}>{c.label}{["money", "target"].includes(c.kind) ? " (Rp)" : ""}</span>,
                render: (r) => (r.total ? (c.kind === "notes" ? " " : <Sel c={{ ...c, drill: undefined }} row={r} cmp={cmpTotal} piutang={piutang} onDrill={() => {}} />)
                  : <Sel c={c} row={r} cmp={cmp} piutang={piutang} onDrill={drill} />),
              })),
            ]} />
        </div>
      )}
      {state === "ready" && data?.definition && (
        <p className="mt-3 text-fs-12 text-kn-text-2">
          <span data-testid="cap-caption">{periodeLabel}{cmp ? `, dibandingkan dengan ${cmp.label}` : ""}. </span>
          <span data-testid="cap-definition">{barisDefinisi(data.definition)}</span>
          {data?.facts_as_of && <>. <span data-testid="cap-asof">Data per pukul {jamData(data.facts_as_of)} WIB</span></>}
        </p>
      )}
      {pilihan && (
        <div className="sticky bottom-3 z-20 notice-bar info shadow-md" role="status" data-testid="cap-selection">
          <span className="text-fs-13">{pilihan}</span>
          <button type="button" className="link-button whitespace-nowrap" data-testid="cap-selection-clear" onClick={() => setSelected(new Set())}>Hapus pilihan</button>
        </div>
      )}
      <CapaianSourcesPanel request={panel} onClose={() => setPanel(null)} />
      <FormModal open={!!lembar} onClose={() => setLembar(null)} title="Buat lembar insentif"
        subtitle={`${salesDipilih.length} sales dipilih, nominal diketik di lembar`} icon={ClipboardList} testId="cap-sheet-form"
        onSubmit={buatLembar} submitLabel="Buat lembar" busy={busyLembar} error={errLembar}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div><label className="field-label">Periode bayar <span className="req">*</span></label>
            <KNSelect data-testid="cap-sheet-pay" value={lembar?.pay_period || ""} className="field"
              options={pilihanPeriode("month", lembar?.pay_period || todayWib().slice(0, 7))}
              onValueChange={(v) => setLembar((l) => ({ ...l, pay_period: v }))} /></div>
          <div><label className="field-label">Komponen <span className="req">*</span></label>
            <KNSelect data-testid="cap-sheet-comp" value={lembar?.component_id || ""} className="field" placeholder="Pilih komponen"
              emptyText="Belum ada komponen aktif. Tambahkan di tab Aturan Insentif."
              options={komponen.map((c) => ({ value: c.id, label: `${c.name} (${c.basis_label})` }))} onValueChange={pilihKomponen} /></div>
          <div><label className="field-label">Periode dasar <span className="req">*</span></label>
            <KNSelect data-testid="cap-sheet-basis" value={lembar?.periode || ""} className="field" placeholder="Pilih periode"
              options={pilihanDasar(jenisLembar, lembar?.periode)} onValueChange={(v) => setLembar((l) => ({ ...l, periode: v }))} /></div>
        </div>
      </FormModal>
    </div>
  );
}
