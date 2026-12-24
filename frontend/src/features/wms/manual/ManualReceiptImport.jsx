/**
 * BMM-IMPOR (pemilik 23 Des 2026) — pop-up "Impor Excel" Barang Masuk Manual dari berkas opname pemilik
 * (tiap lembar = satu kelompok; kolom PT · Kode Barang · Kelompok · Import/Lokal · Grade · Nama Barang · LOT · No Design ·
 * Warna · Kemasan · Status · SUPLIER/Keterangan · Total Qty Roll · Total Yard · yard per roll). Kontrak API:
 * `.superpowers/sdd/2026-12-22-kode-produk-baru/bmm-impor-kontrak.md`.
 *
 * Tiga langkah dalam satu `FormModal`:
 *   1. Pilih gudang (pemilih yang sama dengan formulir BMM) + berkas .xlsx → "Periksa berkas"
 *      (`POST …/import/preview`, multipart; server tidak menulis apa pun, menjawab token 30 menit).
 *   2. Pratinjau: kartu ringkasan (baris masuk / dilewati / ditolak, roll, yard, draf BMM — klik = lompat ke bagiannya),
 *      pemasok baru dengan isian kode singkat (usulan server, bisa diubah, 3 huruf/angka, wajib), artikel & varian
 *      (Baru/Sudah ada, kode atau kode perkiraan), peringatan PERKIRAAN lebar/gramasi, baris dilewati (sudah terdaftar —
 *      otomatis, tidak bisa dipilih) dan baris ditolak beserta alasannya. "Buat draf BMM" (`POST …/import/confirm` {token, kode_pemasok})
 *      mati selama ada pemasok baru tanpa kode sah, butuh izin, atau 0 baris masuk — alasannya tertulis.
 *   3. Hasil: draf BMM per PT · pemasok · gudang, masing-masing bisa dibuka (rincian BMM yang sudah ada: Posting →
 *      Cetak label RFID). Saat rincian terbuka pop-up ini disembunyikan (`hidden`) lalu muncul lagi sesudahnya.
 *
 * Galat: 409 `TOKEN_KEDALUWARSA`/`DATA_BERUBAH` → minta periksa ulang (berkas & gudang yang sama dikirim lagi, kode
 * ketikan dipertahankan); `KODE_PEMASOK_WAJIB`/`KODE_PEMASOK_TIDAK_SAH`/`KODE_SUDAH_DIPAKAI` → kalimat server di baris
 * pemasok yang bersangkutan; selebihnya kalimat `apiErrorText`. Layar tidak pernah menampilkan id teknis (`ent_…`).
 */
import { Fragment, useMemo, useState } from "react";
import { Download, FileSpreadsheet, FolderOpen, Loader2, RefreshCw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import StatusBadge from "../../../components/StatusBadge";
import { MetricRow } from "../../../components/ListPageParts";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { asalLabel } from "../../catalog/kodeProduk";
import { statusDokumen } from "./manualShared";

const BASE = `${API}/inventory/manual-receipts/import`;
export const NAMA_TEMPLAT = "Templat_Impor_Barang_Masuk_Manual.xlsx";
export const KODE_SAH = /^[A-Z0-9]{3}$/;
//: 409 yang berarti pratinjau tidak berlaku lagi → periksa ulang berkas.
const GALAT_ULANG = new Set(["TOKEN_KEDALUWARSA", "DATA_BERUBAH"]);
const BATAS_BARIS = 20;   // baris dilewati/ditolak yang tampil sebelum "Tampilkan semua"

const STATUS_MASTER = {
  baru: { label: "Baru", tone: "info", icon: "dot" },
  ada: { label: "Sudah ada", tone: "success", icon: "check" },
};
const STATUS_BARIS = {
  dilewati: { label: "Dilewati", tone: "neutral", icon: "pause" },
  ditolak: { label: "Ditolak", tone: "danger", icon: "x" },
};

// ── pembantu murni (diuji langsung) ────────────────────────────────────────────────────────────────────────────────

/** Ketikan kode singkat → huruf besar, hanya A–Z/0–9, paling banyak 3 (sama dengan isian kode di master pemasok). */
export const rapikanKode = (v) => String(v ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 3);
const samaNama = (a, b) => String(a || "").trim().toUpperCase() === String(b || "").trim().toUpperCase();

/** Pemasok BARU per nama (kunci `kode_pemasok` di konfirmasi): satu isian walau namanya baru di dua PT. */
export function pemasokBaru(pratinjau) {
  const per = new Map();
  (pratinjau?.pemasok || []).forEach((p) => {
    if (p?.status !== "baru" || !p.nama) return;
    const x = per.get(p.nama) || { nama: p.nama, pt: [], kode_usulan: "", butuh_izin: false };
    if (p.pt && !x.pt.includes(p.pt)) x.pt.push(p.pt);
    x.kode_usulan = x.kode_usulan || p.kode_usulan || "";
    x.butuh_izin = x.butuh_izin || Boolean(p.butuh_izin);
    per.set(p.nama, x);
  });
  return [...per.values()];
}

/** Isian awal kode: ketikan sebelumnya (periksa ulang) bila ada, selain itu usulan server. */
export function kodeAwal(baru, lama = {}) {
  return Object.fromEntries(baru.map((p) => [p.nama, rapikanKode(lama[p.nama] ?? p.kode_usulan ?? "")]));
}

/** Kalimat galat isian kode singkat satu pemasok baru ("" = sah). Pemeriksaan server tetap kebenarannya. */
export function periksaKode(nama, kode, { kodeBaru = {}, pemasokAda = [] } = {}) {
  const k = String(kode || "");
  if (!k) return "Wajib diisi: 3 huruf/angka.";
  if (!KODE_SAH.test(k)) return "Harus tepat 3 huruf/angka (A–Z, 0–9).";
  const kembar = Object.entries(kodeBaru).find(([n, v]) => n !== nama && v === k);
  if (kembar) return `Sama dengan kode pemasok baru ${kembar[0]}.`;
  const dipakai = pemasokAda.find((p) => p.kode_singkat === k && !samaNama(p.nama, nama));
  if (dipakai) return `Sudah dipakai pemasok ${dipakai.nama}.`;
  return "";
}

/**
 * Galat kode dari konfirmasi → { nama pemasok: kalimat } supaya tampil di baris yang benar. Urutan pencarian: nama di
 * `detail` (`pemasok`/`pemasok_nama`/`nama`, teks/daftar/peta) → kode di `detail.kode` yang sama dengan ketikan → nama
 * atau kode ketikan yang disebut di kalimat server → `KODE_PEMASOK_WAJIB` = semua yang kosong. Tidak cocok = {}.
 */
export function galatKodePerPemasok(detail, baru, kode = {}) {
  const pesan = typeof detail === "string" ? detail : String(detail?.message || "");
  const d = detail && typeof detail === "object" ? detail : {};
  const nama = new Set(baru.map((p) => p.nama));
  const hasil = {};
  [d.pemasok, d.pemasok_nama, d.nama, d.supplier_name].forEach((v) => {
    if (typeof v === "string" && nama.has(v)) hasil[v] = pesan;
    else if (Array.isArray(v)) v.forEach((n) => { if (nama.has(n)) hasil[n] = pesan; });
    else if (v && typeof v === "object") {
      Object.entries(v).forEach(([n, t]) => { if (nama.has(n)) hasil[n] = typeof t === "string" && t ? t : pesan; });
    }
  });
  if (Object.keys(hasil).length) return hasil;
  const k = rapikanKode(d.kode || d.kode_singkat);
  baru.forEach((p) => { if (k && kode[p.nama] === k) hasil[p.nama] = pesan; });
  if (Object.keys(hasil).length) return hasil;
  const besar = pesan.toUpperCase();
  baru.forEach((p) => {
    const kk = kode[p.nama];
    if (besar.includes(p.nama.toUpperCase()) || (kk && new RegExp(`(^|[^A-Z0-9])${kk}([^A-Z0-9]|$)`).test(besar))) {
      hasil[p.nama] = pesan;
    }
  });
  if (Object.keys(hasil).length) return hasil;
  if (d.code === "KODE_PEMASOK_WAJIB") baru.forEach((p) => { if (!kode[p.nama]) hasil[p.nama] = pesan; });
  return hasil;
}

/** Kode tampil: kode pasti bila sudah ada; selain itu kode perkiraan dengan "???" diganti kode pemasok ketikan yang sah. */
export function tampilKode(kode, perkiraan, kodePemasok = "") {
  if (kode) return { teks: kode, perkiraan: false };
  const t = String(perkiraan || "");
  return { teks: KODE_SAH.test(kodePemasok || "") ? t.replace(/\?\?\?/g, kodePemasok) : t, perkiraan: Boolean(t) };
}

const perluIzin = (pr) => (pr?.pemasok || []).some((p) => p.butuh_izin)
  || (pr?.artikel || []).some((a) => a.butuh_izin || (a.varian || []).some((v) => v.butuh_izin));
/** G1-I (X1-19) — baris yang akan masuk tetapi kolom Kemasannya menyebut satuan lain: "METER: Woven baris 5, 9". */
export function kemasanLain(baris) {
  const per = new Map();
  (baris || []).filter((b) => b.kemasan_lain && b.status === "masuk").forEach((b) => {
    const k = String(b.kemasan_lain).toUpperCase();
    per.set(k, [...(per.get(k) || []), `${b.lembar || "Lembar"} baris ${b.baris}`]);
  });
  return [...per].map(([kemasan, tempat]) => ({ kemasan, jumlah: tempat.length,
    tempat: tempat.slice(0, 5).join(", ") + (tempat.length > 5 ? `, dan ${tempat.length - 5} baris lain` : "") }));
}
const lebarPerkiraan = (a) => Boolean(a?.lebar_perkiraan || a?.gramasi_perkiraan);
const yard = (n) => `${formatQty(Number(n) || 0)} yard`;
/** Kartu ringkasan = lompatan ke bagian rinciannya (pola UI §1.5: kartu angka selalu bisa diklik). */
const lompatKe = (id) => document.getElementById(id)?.scrollIntoView?.({ behavior: "smooth", block: "start" });

async function bacaBlob(b) {
  if (typeof b?.text === "function") return b.text();
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result || ""));
    r.onerror = () => reject(r.error);
    r.readAsText(b);
  });
}

/** Galat unduhan (`responseType: "blob"`) tetap jadi kalimat — bukan "[object Blob]". */
export async function teksGalatUnduh(e, fallback) {
  const data = e?.response?.data;
  const status = e?.response?.status;
  if (data && typeof Blob !== "undefined" && (data instanceof Blob || typeof data.text === "function")) {
    try {
      return apiErrorText({ response: { status, data: JSON.parse(await bacaBlob(data)) } }, fallback);
    } catch { /* bukan JSON — pakai status */ }
    return apiErrorText({ response: { status }, code: e?.code, message: e?.message }, fallback);
  }
  return apiErrorText(e, fallback);
}

/** Unduh templat impor (.xlsx) lewat axios supaya kepala Authorization ikut; nama dari Content-Disposition. */
export async function unduhTemplatBmm() {
  const res = await axios.get(`${BASE}/template`, { responseType: "blob" });
  const cd = res?.headers?.["content-disposition"] || "";
  const m = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  let nama = NAMA_TEMPLAT;
  if (m) { try { nama = decodeURIComponent(m[1].trim()); } catch { nama = m[1].trim(); } }
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url; a.download = nama;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

// ── tampilan ───────────────────────────────────────────────────────────────────────────────────────────────────────

function Bagian({ title, count, testId, children, note }) {
  return (
    <section className="scroll-mt-2 space-y-1.5" id={testId} data-testid={testId}>
      <h4 className="text-fs-13 font-semibold text-kn-text">
        {title}{count !== undefined && <span className="ml-1 font-normal text-kn-text-2">({formatQty(count)})</span>}
      </h4>
      {note && <p className="text-fs-12 text-kn-text-2">{note}</p>}
      {children}
    </section>
  );
}

function TabelBaris({ rows, status, testId }) {
  const [semua, setSemua] = useState(false);
  const lihat = semua ? rows : rows.slice(0, BATAS_BARIS);
  const st = STATUS_BARIS[status];
  return (
    <>
      <div className="overflow-x-auto">
        <table className="data-table head-wrap w-full" data-testid={`${testId}-table`}>
          <thead><tr><th>Lembar · baris</th><th>Barang</th><th>Pemasok</th><th>Lot</th>
            <th className="text-right">Roll</th><th className="text-right">Yard</th><th>Alasan</th></tr></thead>
          <tbody>
            {lihat.map((r, i) => (
              <tr key={`${r.lembar}-${r.baris}-${i}`} data-testid={`${testId}-${i}`}>
                <td className="whitespace-nowrap">{r.lembar || "—"} · {formatQty(r.baris)}</td>
                <td className="min-w-[150px] break-words">{r.artikel || "—"}{r.warna ? ` · ${r.warna}` : ""}
                  {r.pt && <span className="block text-fs-12 text-kn-text-2">PT {r.pt}</span>}</td>
                <td>{r.pemasok || "—"}</td>
                <td className="font-mono">{r.lot || "—"}</td>
                <td className="text-right tabular-nums">{formatQty(r.roll)}</td>
                <td className="whitespace-nowrap text-right tabular-nums">{formatQty(r.yard)}</td>
                <td className="min-w-[180px] break-words">
                  <StatusBadge tone={st.tone} icon={st.icon} label={st.label} testId={`${testId}-${i}-status`} />
                  <span className="block text-fs-12 text-kn-text-2" data-testid={`${testId}-${i}-alasan`}>{r.alasan || "—"}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > BATAS_BARIS && (
        <button type="button" className="link-button" data-testid={`${testId}-more`} onClick={() => setSemua((x) => !x)}>
          {semua ? "Tampilkan lebih sedikit" : `Tampilkan semua ${formatQty(rows.length)} baris`}
        </button>
      )}
    </>
  );
}

export default function ManualReceiptImport({ warehouses = [], hidden = false, onClose, onCreated, onOpenBmm }) {
  const [langkah, setLangkah] = useState("pilih");   // pilih → pratinjau → hasil
  const [gudang, setGudang] = useState(() => (warehouses.length === 1 ? warehouses[0].id : ""));
  const [berkas, setBerkas] = useState(null);
  const [pratinjau, setPratinjau] = useState(null);
  const [kode, setKode] = useState({});
  const [galatKode, setGalatKode] = useState({});    // { nama pemasok: kalimat server }
  const [ulang, setUlang] = useState("");            // 409 token kedaluwarsa / data berubah
  const [hasil, setHasil] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const opsiGudang = useMemo(() => warehouses.map((w) => ({ value: w.id, label: w.name || w.code || "Gudang tanpa nama" })),
    [warehouses]);
  const baru = useMemo(() => pemasokBaru(pratinjau), [pratinjau]);
  const pemasokAda = useMemo(() => (pratinjau?.pemasok || []).filter((p) => p.status === "ada" && p.kode_singkat),
    [pratinjau]);
  const ptKode = useMemo(() => Object.fromEntries((pratinjau?.artikel || []).filter((a) => a.pt && a.pt_kode)
    .map((a) => [a.pt, a.pt_kode])), [pratinjau]);
  const galatIsian = Object.fromEntries(baru.map((p) => [p.nama, periksaKode(p.nama, kode[p.nama], { kodeBaru: kode, pemasokAda })]));
  const kodeBelumSah = baru.filter((p) => galatKode[p.nama] || galatIsian[p.nama]).length;
  const r = pratinjau?.ringkasan || {};
  const barisDilewati = (pratinjau?.baris || []).filter((b) => b.status === "dilewati");
  const barisDitolak = (pratinjau?.baris || []).filter((b) => b.status === "ditolak");
  const artikel = pratinjau?.artikel || [];
  const nPerkiraan = artikel.filter(lebarPerkiraan).length;
  const butuhIzin = perluIzin(pratinjau);
  const kemasan = kemasanLain(pratinjau?.baris);
  const namaGudang = pratinjau?.gudang?.nama || opsiGudang.find((o) => o.value === gudang)?.label || "";
  const namaPt = (id) => ptKode[id] || "";
  // alasan tombol "Buat draf BMM" mati (tertulis di kaki pop-up, bukan hanya tombol abu-abu)
  const alasanMati = langkah !== "pratinjau" ? ""
    : ulang ? "Periksa ulang berkas dulu."
      : !(Number(r.masuk) > 0) ? "Tidak ada baris yang bisa dimasukkan — semua dilewati atau ditolak."
        : butuhIzin ? "Ada pemasok atau barang baru yang butuh izin membuat pemasok/produk. Minta pengguna yang berizin mengimpor berkas ini."
          : kodeBelumSah ? `Isi kode singkat yang sah untuk ${formatQty(kodeBelumSah)} pemasok baru.` : "";

  function pilihBerkas(e) {
    const f = e.target.files && e.target.files[0];
    setBerkas(f || null);
    setErr("");
  }

  async function periksa() {
    if (!gudang) { setErr("Pilih gudang tujuan barang masuk."); return; }
    if (!berkas) { setErr("Pilih berkas Excel (.xlsx) opname."); return; }
    setBusy(true); setErr("");
    try {
      const fd = new FormData();
      fd.append("file", berkas);
      fd.append("warehouse_id", gudang);
      const res = await axios.post(`${BASE}/preview`, fd);
      const data = res.data || {};
      setPratinjau(data);
      setKode((lama) => kodeAwal(pemasokBaru(data), lama));
      setGalatKode({}); setUlang("");
      setLangkah("pratinjau");
    } catch (e) {
      setErr(apiErrorText(e, "Berkas belum bisa diperiksa. Coba lagi."));
    } finally { setBusy(false); }
  }

  async function buat() {
    if (!pratinjau?.token || alasanMati) return;
    setBusy(true); setErr(""); setGalatKode({}); setUlang("");
    try {
      const kodePemasok = Object.fromEntries(baru.map((p) => [p.nama, kode[p.nama]]));
      const res = await axios.post(`${BASE}/confirm`, { token: pratinjau.token, kode_pemasok: kodePemasok });
      setHasil(res.data || {});
      setLangkah("hasil");
      onCreated?.(res.data || {});
    } catch (e) {
      const detail = e?.response?.data?.detail;
      const kodeGalat = detail && typeof detail === "object" ? detail.code : "";
      if (GALAT_ULANG.has(kodeGalat)) {
        setUlang(apiErrorText(e, "Pratinjau sudah tidak berlaku."));
      } else {
        const perPemasok = Number(e?.response?.status) === 403 ? {} : galatKodePerPemasok(detail, baru, kode);
        setGalatKode(perPemasok);
        setErr(Object.keys(perPemasok).length
          ? `${apiErrorText(e, "Kode singkat pemasok belum diterima.")} Betulkan kode yang ditandai lalu tekan Buat draf BMM lagi.`
          : apiErrorText(e, "Draf BMM belum dibuat. Coba lagi."));
      }
    } finally { setBusy(false); }
  }

  const ubahKode = (nama, v) => {
    setKode((x) => ({ ...x, [nama]: rapikanKode(v) }));
    setGalatKode((x) => { if (!x[nama]) return x; const { [nama]: _hapus, ...sisa } = x; return sisa; });
  };

  // ── kaki pop-up per langkah ──
  let footer;
  if (langkah === "pilih") {
    const kurang = !gudang ? "Pilih gudang dulu." : !berkas ? "Pilih berkas Excel dulu." : "";
    footer = (
      <div className="flex flex-wrap items-center justify-end gap-2">
        {kurang && <span className="mr-auto text-fs-12 text-kn-text-2" data-testid="bmm-impor-why">{kurang}</span>}
        <button type="button" className="secondary-button" data-testid="bmm-impor-cancel" disabled={busy} onClick={onClose}>Batal</button>
        <button type="button" className="primary-button" data-testid="bmm-impor-periksa" disabled={busy || Boolean(kurang)}
          onClick={periksa}>{busy && <Loader2 size={13} className="animate-spin" aria-hidden="true" />} Periksa berkas</button>
      </div>
    );
  } else if (langkah === "pratinjau") {
    footer = (
      <div className="space-y-2">
        {ulang && (
          <ErrorNotice testId="bmm-impor-ulang" message={`${ulang} Periksa ulang berkas supaya pratinjau mengikuti data terbaru.`}
            onAction={busy ? undefined : periksa} actionLabel="Periksa ulang berkas" />
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {alasanMati && <span className="mr-auto text-fs-12 text-kn-text-2" data-testid="bmm-impor-why">{alasanMati}</span>}
          <button type="button" className="secondary-button" data-testid="bmm-impor-back" disabled={busy}
            onClick={() => { setLangkah("pilih"); setErr(""); setUlang(""); }}>Kembali</button>
          <button type="button" className="primary-button" data-testid="bmm-impor-confirm" disabled={busy || Boolean(alasanMati)}
            onClick={buat}>{busy && <Loader2 size={13} className="animate-spin" aria-hidden="true" />} Buat draf BMM</button>
        </div>
      </div>
    );
  } else {
    footer = (
      <div className="flex items-center justify-end gap-2">
        <button type="button" className="primary-button" data-testid="bmm-impor-done" onClick={onClose}>Selesai</button>
      </div>
    );
  }

  const subtitle = langkah === "pilih" ? "Langkah 1 dari 3 · pilih gudang & berkas opname"
    : langkah === "pratinjau" ? `Langkah 2 dari 3 · periksa sebelum dibuat${namaGudang ? ` · ${namaGudang}` : ""}`
      : "Langkah 3 dari 3 · draf BMM sudah dibuat";

  return (
    <FormModal open={!hidden} onClose={onClose} size="xl" icon={FileSpreadsheet} testId="bmm-impor"
      title="Impor Excel Barang Masuk Manual" subtitle={subtitle} footer={footer} busy={busy} error={err}>
      {langkah === "pilih" && (
        <div className="grid gap-3" data-testid="bmm-impor-step-pilih">
          <p className="rounded-lg bg-kn-action-soft px-3 py-2 text-fs-12 text-kn-text">
            Berkas opname: satu lembar per kelompok, kolom PT, Kode Barang, Kelompok, Import / Lokal, Grade, Nama Barang, LOT,
            Warna, SUPLIER (atau Keterangan), Total Qty Roll, Total Yard, lalu yard per roll. Hasilnya <b>draf</b> BMM per PT
            dan pemasok — stok baru bertambah sesudah draf diposting dari rinciannya. Baris yang sudah pernah diimpor
            dilewati otomatis.
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            <label><span className="field-label">Gudang <span className="req">*</span></span>
              <KNSelect data-testid="bmm-impor-warehouse" value={gudang} options={opsiGudang} placeholder="Pilih gudang…"
                onValueChange={(v) => { setGudang(v || ""); setErr(""); }} />
            </label>
            <label><span className="field-label">Berkas Excel (.xlsx) <span className="req">*</span></span>
              <input type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                className="field" data-testid="bmm-impor-file" disabled={busy} onChange={pilihBerkas} />
              {berkas && (
                <span className="mt-0.5 block text-fs-12 text-kn-text-2" data-testid="bmm-impor-file-name">
                  Berkas terpilih: {berkas.name}</span>
              )}
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-fs-12 text-kn-text-2">
            <span>Belum punya formatnya?</span>
            <TombolTemplat testId="bmm-impor-template" onError={setErr} />
          </div>
          {busy && (
            <p className="text-fs-13 text-kn-text-2" role="status" data-testid="bmm-impor-loading">
              Membaca {berkas?.name || "berkas"}…</p>
          )}
        </div>
      )}

      {langkah === "pratinjau" && pratinjau && (
        <div className="grid gap-4" data-testid="bmm-impor-step-pratinjau">
          <p className="text-fs-12 text-kn-text-2" data-testid="bmm-impor-berkas">
            <FolderOpen size={13} className="mr-1 inline" aria-hidden="true" />
            {pratinjau.berkas?.nama || berkas?.name || "Berkas"}
            {(pratinjau.berkas?.lembar || []).length > 0 && ` · lembar ${pratinjau.berkas.lembar.join(", ")}`}
            {namaGudang && ` · masuk ke ${namaGudang}`} · pratinjau berlaku 30 menit
          </p>
          <MetricRow testId="bmm-impor-ringkasan" items={[
            { label: "Baris masuk", value: formatQty(r.masuk), hint: `dari ${formatQty(r.baris)} baris`, testId: "bmm-impor-sum-masuk",
              onClick: () => lompatKe("bmm-impor-artikel") },
            { label: "Dilewati", value: formatQty(r.dilewati), hint: "sudah terdaftar", testId: "bmm-impor-sum-dilewati",
              onClick: () => lompatKe("bmm-impor-dilewati") },
            { label: "Ditolak", value: formatQty(r.ditolak), hint: "perlu dibetulkan di Excel", testId: "bmm-impor-sum-ditolak",
              tone: Number(r.ditolak) > 0 ? "var(--kn-danger-text)" : undefined, onClick: () => lompatKe("bmm-impor-ditolak") },
            { label: "Roll", value: formatQty(r.roll), hint: "akan masuk", testId: "bmm-impor-sum-roll",
              onClick: () => lompatKe("bmm-impor-artikel") },
            { label: "Yard", value: formatQty(r.yard), hint: "total panjang", testId: "bmm-impor-sum-yard",
              onClick: () => lompatKe("bmm-impor-artikel") },
            { label: "Draf BMM", value: formatQty(r.dokumen), hint: "per PT · pemasok", testId: "bmm-impor-sum-dokumen",
              onClick: () => lompatKe("bmm-impor-dokumen") },
          ]} />
          {(Number(r.pemasok_baru) > 0 || Number(r.induk_baru) > 0 || Number(r.varian_baru) > 0) && (
            <p className="text-fs-12 text-kn-text-2" data-testid="bmm-impor-master-baru">
              Master baru yang ikut dibuat: {formatQty(r.pemasok_baru)} pemasok · {formatQty(r.induk_baru)} artikel (induk) ·{" "}
              {formatQty(r.varian_baru)} varian.
            </p>
          )}
          {kemasan.length > 0 && (
            <div className="notice-bar warning items-start" role="status" data-testid="bmm-impor-kemasan">
              <span><b>Kemasan bukan yard</b> — angka di berkas selalu dibaca sebagai yard.{" "}
                {kemasan.map((k) => `${k.kemasan}: ${formatQty(k.jumlah)} baris (${k.tempat})`).join("; ")}. Bila angkanya
                memang bukan yard, ubah dulu ke yard di Excel lalu periksa ulang.</span>
            </div>
          )}
          {nPerkiraan > 0 && (
            <div className="notice-bar warning items-start" role="status" data-testid="bmm-impor-perkiraan">
              <span><b>PERKIRAAN</b> — lebar/gramasi {formatQty(nPerkiraan)} artikel tidak ada di berkas, jadi diisi nilai
                perkiraan. Periksa dan betulkan di master produk sesudah impor.</span>
            </div>
          )}
          {butuhIzin && (
            <div className="notice-bar warning items-start" role="status" data-testid="bmm-impor-butuh-izin">
              <span>Berkas ini membuat pemasok atau barang baru, tetapi Anda belum berizin membuatnya (izin membuat pemasok /
                produk). Minta pengguna yang berizin mengimpor berkas ini.</span>
            </div>
          )}

          {baru.length > 0 && (
            <Bagian title="Pemasok baru" count={baru.length} testId="bmm-impor-pemasok"
              note="Kode singkat (3 huruf/angka) menjadi bagian kode produk, mis. KF-WV26000001-L-ABC, dan terkunci sesudah dipakai. Usulan bisa diubah.">
              <div className="overflow-x-auto">
                <table className="data-table head-wrap w-full" data-testid="bmm-impor-pemasok-table">
                  <thead><tr><th>Pemasok</th><th>PT</th><th>Artikel</th><th>Kode singkat <span className="req">*</span></th></tr></thead>
                  <tbody>
                    {baru.map((p, i) => {
                      const salah = galatKode[p.nama] || galatIsian[p.nama];
                      const nArtikel = artikel.filter((a) => a.pemasok_nama === p.nama).length;
                      const ptTeks = p.pt.map(namaPt).filter(Boolean).join(", ");
                      return (
                        <tr key={p.nama} data-testid={`bmm-impor-pemasok-${i}`}>
                          <td className="min-w-[140px] break-words font-semibold">{p.nama}
                            {p.butuh_izin && <span className="ml-1"><StatusBadge tone="warning" icon="lock" label="Butuh izin"
                              testId={`bmm-impor-pemasok-${i}-izin`} /></span>}</td>
                          <td>{ptTeks || "—"}</td>
                          <td className="tabular-nums">{formatQty(nArtikel)}</td>
                          <td className="min-w-[200px]">
                            <input className="field w-24 font-mono uppercase" data-testid={`bmm-impor-kode-${i}`}
                              aria-label={`Kode singkat ${p.nama}`} aria-invalid={salah ? "true" : "false"}
                              value={kode[p.nama] || ""} maxLength={3} placeholder={p.kode_usulan || "ABC"} disabled={busy}
                              onChange={(e) => ubahKode(p.nama, e.target.value)} />
                            {salah ? (
                              <span role="alert" className="mt-0.5 block text-fs-12 text-kn-danger-text"
                                data-testid={`bmm-impor-kode-${i}-error`}>{salah}</span>
                            ) : p.kode_usulan && kode[p.nama] === p.kode_usulan ? (
                              <span className="mt-0.5 block text-fs-12 text-kn-text-2">usulan dari nama</span>
                            ) : null}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Bagian>
          )}

          <Bagian title="Artikel & varian" count={artikel.length} testId="bmm-impor-artikel"
            note="Kode bertanda perkiraan baru pasti saat draf dibuat (nomor urut dipesan server).">
            {artikel.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="data-table head-wrap w-full" data-testid="bmm-impor-artikel-table">
                  <thead><tr><th>PT</th><th>Barang</th><th>Status</th><th>Kode</th>
                    <th className="text-right">Roll</th><th className="text-right">Yard</th></tr></thead>
                  <tbody>
                    {artikel.map((a, i) => {
                      const kp = baru.some((p) => p.nama === a.pemasok_nama) ? kode[a.pemasok_nama] : "";
                      const ka = tampilKode(a.kode, a.kode_perkiraan, kp);
                      const sa = STATUS_MASTER[a.status] || STATUS_MASTER.baru;
                      const varian = a.varian || [];
                      const roll = varian.reduce((s, v) => s + (Number(v.roll) || 0), 0);
                      const yd = varian.reduce((s, v) => s + (Number(v.yard) || 0), 0);
                      return (
                        <Fragment key={`${a.pt}-${a.nama}-${a.pemasok_nama}-${i}`}>
                          <tr className="bg-kn-neutral-soft" data-testid={`bmm-impor-artikel-${i}`}>
                            <td className="font-semibold">{a.pt_kode || "—"}</td>
                            <td className="min-w-[180px] break-words">
                              <span className="font-semibold">{a.nama}</span>
                              <span className="block text-fs-12 text-kn-text-2">
                                {[a.kategori, asalLabel(a.asal), a.pemasok_nama].filter((x) => x && x !== "—").join(" · ")}</span>
                              {lebarPerkiraan(a) && (
                                <StatusBadge tone="warning" icon="alert" label="Lebar/gramasi PERKIRAAN"
                                  testId={`bmm-impor-artikel-${i}-perkiraan`} />
                              )}
                            </td>
                            <td><StatusBadge tone={sa.tone} icon={sa.icon} label={sa.label} testId={`bmm-impor-artikel-${i}-status`} /></td>
                            <td className="font-mono" data-testid={`bmm-impor-artikel-${i}-kode`}>{ka.teks || "—"}
                              {ka.perkiraan && <span className="block font-sans text-fs-12 text-kn-text-2">perkiraan</span>}</td>
                            <td className="text-right tabular-nums">{formatQty(roll)}</td>
                            <td className="whitespace-nowrap text-right tabular-nums">{formatQty(yd)}</td>
                          </tr>
                          {varian.map((v, j) => {
                            const kv = tampilKode(v.kode, v.kode_perkiraan, kp);
                            const sv = STATUS_MASTER[v.status] || STATUS_MASTER.baru;
                            return (
                              <tr key={`${v.warna}-${v.grade}-${j}`} data-testid={`bmm-impor-varian-${i}-${j}`}>
                                <td />
                                <td className="pl-6">{v.warna || "—"}{v.grade ? ` · Grade ${v.grade}` : ""}</td>
                                <td><StatusBadge tone={sv.tone} icon={sv.icon} label={sv.label} testId={`bmm-impor-varian-${i}-${j}-status`} /></td>
                                <td className="font-mono" data-testid={`bmm-impor-varian-${i}-${j}-kode`}>{kv.teks || "—"}
                                  {kv.perkiraan && <span className="block font-sans text-fs-12 text-kn-text-2">perkiraan</span>}</td>
                                <td className="text-right tabular-nums">{formatQty(v.roll)}</td>
                                <td className="whitespace-nowrap text-right tabular-nums">{formatQty(v.yard)}</td>
                              </tr>
                            );
                          })}
                        </Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-fs-13 text-kn-text-2" data-testid="bmm-impor-artikel-empty">
                Belum ada barang yang akan masuk dari berkas ini.</p>
            )}
          </Bagian>

          {(pratinjau.dokumen || []).length > 0 && (
            <Bagian title="Draf BMM yang akan dibuat" count={pratinjau.dokumen.length} testId="bmm-impor-dokumen">
              <ul className="grid gap-1 text-fs-13">
                {pratinjau.dokumen.map((d, i) => (
                  <li key={`${d.pt}-${d.pemasok_nama}-${i}`} className="rounded-lg border border-kn-divider px-2.5 py-1.5"
                    data-testid={`bmm-impor-dokumen-${i}`}>
                    <span className="font-semibold">{[namaPt(d.pt), d.pemasok_nama].filter(Boolean).join(" · ") || "Draf BMM"}</span>
                    <span className="ml-2 tabular-nums text-kn-text-2">{formatQty(d.baris)} baris · {formatQty(d.roll)} roll · {yard(d.yard)}</span>
                  </li>
                ))}
              </ul>
            </Bagian>
          )}

          {barisDilewati.length > 0 && (
            <Bagian title="Baris dilewati" count={barisDilewati.length} testId="bmm-impor-dilewati"
              note="Sudah terdaftar dari impor sebelumnya (varian, lot, dan yard per roll sama) — otomatis tidak dimasukkan lagi.">
              <TabelBaris rows={barisDilewati} status="dilewati" testId="bmm-impor-dilewati-row" />
            </Bagian>
          )}
          {barisDitolak.length > 0 && (
            <Bagian title="Baris ditolak" count={barisDitolak.length} testId="bmm-impor-ditolak"
              note="Tidak ikut dibuat. Betulkan di Excel lalu impor lagi — baris yang sudah masuk akan dilewati otomatis.">
              <TabelBaris rows={barisDitolak} status="ditolak" testId="bmm-impor-ditolak-row" />
            </Bagian>
          )}
        </div>
      )}

      {langkah === "hasil" && hasil && (
        <div className="grid gap-3" data-testid="bmm-impor-step-hasil">
          <div className="notice-bar success" data-testid="bmm-impor-hasil-ringkas">
            <span>
              {formatQty((hasil.bmm || []).length)} draf BMM dibuat
              {hasil.dibuat && ` · master baru: ${formatQty(hasil.dibuat.pemasok)} pemasok, ${formatQty(hasil.dibuat.induk)} artikel, `
                + `${formatQty(hasil.dibuat.varian)} varian`}
              {Number(hasil.dilewati) > 0 && ` · ${formatQty(hasil.dilewati)} baris dilewati`}
            </span>
          </div>
          <p className="rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-13 text-kn-warning-text" data-testid="bmm-impor-hasil-hint">
            Periksa lalu Posting di rincian BMM, kemudian Cetak label RFID.
          </p>
          {(hasil.bmm || []).length > 0 ? (
            <div className="overflow-x-auto">
              <table className="data-table head-wrap w-full" data-testid="bmm-impor-hasil-table">
                <thead><tr><th>Nomor</th><th>Pemasok</th><th>Status</th><th className="text-right">Roll</th>
                  <th className="text-right">Yard</th><th aria-label="Aksi" /></tr></thead>
                <tbody>
                  {hasil.bmm.map((b) => (
                    <tr key={b.id} data-testid={`bmm-impor-hasil-${b.id}`}>
                      <td className="font-mono font-semibold">{b.number}</td>
                      <td>{b.pemasok || "—"}</td>
                      <td>{(() => {
                        const st = statusDokumen(b);
                        return <StatusBadge status={b.status} label={st.label} tone={st.tone} icon={st.icon}
                          testId={`bmm-impor-hasil-${b.id}-status`} />;
                      })()}</td>
                      <td className="text-right tabular-nums">{formatQty(b.roll)}</td>
                      <td className="whitespace-nowrap text-right tabular-nums">{formatQty(b.yard)}</td>
                      <td className="text-right">
                        <button type="button" className="secondary-button btn-sm" data-testid={`bmm-impor-open-${b.id}`}
                          onClick={() => onOpenBmm?.(b.id)}>Buka rincian</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-fs-13 text-kn-text-2" data-testid="bmm-impor-hasil-empty">
              Tidak ada draf baru — semua baris sudah terdaftar sebelumnya.</p>
          )}
        </div>
      )}
    </FormModal>
  );
}

/** Tautan "Unduh templat" (bilah daftar BMM & langkah 1 pop-up). Galat dikirim ke pemanggil lewat `onError`. */
export function TombolTemplat({ testId = "bmm-import-template", onError }) {
  const [busy, setBusy] = useState(false);
  const unduh = async () => {
    setBusy(true); onError?.("");
    try { await unduhTemplatBmm(); } catch (e) {
      onError?.(await teksGalatUnduh(e, "Templat belum bisa diunduh. Coba lagi."));
    } finally { setBusy(false); }
  };
  return (
    <button type="button" className="link-button" data-testid={testId} disabled={busy} onClick={unduh}>
      {busy ? <RefreshCw size={13} className="animate-spin" aria-hidden="true" /> : <Download size={13} aria-hidden="true" />}
      Unduh templat
    </button>
  );
}
