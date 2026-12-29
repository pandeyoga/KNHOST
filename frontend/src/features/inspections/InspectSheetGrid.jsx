import { useEffect, useMemo, useRef, useState } from "react";
import { parseDecimal, tampilAngka, teksBaku } from "../../utils/decimalInput";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Bagian } from "../purchasing/daftarBagian";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import DuaHasil, { BelumDiisi } from "./DuaHasil";
import { bacaCacat, tulisCacat, tulisKode, TANPA_KODE } from "./kodeCacat";
import { catatanBaris, fotoTercatat, isiUtuh, kalimatTahanan } from "./isianHasil";
import { apiText, getInspection, hasilLain, inspectLine, sudahTerlihat } from "./inspectionsApi";
import KNSelect from "../../components/KNSelect";
import useGrades, { GradeLoadNote } from "../../hooks/useGrades";
import DecimalInput from "../../components/DecimalInput";   // FIX-8 (UI-49) — galat grade terlihat

/**
 * Lembar Inspect — Trial 22 Okt 2026 (F5, permintaan pemilik): form QC 4-point MENYERUPAI kertas "DATA HASIL INSPECT".
 * Satu lembar banyak roll: baris = roll, kolom = interval (bawaan 15 yard, KF-T7: pengaturan), sel = kode cacat + poin (mis. "CG2 KO1"); kanan:
 * Poin, STDRT (poin × 3600 ÷ (yard × lebar inci)), Grade roll, Grade A / A1 / B (yard), Perbaikan, Keterangan. Disimpan
 * lewat jalur yang SAMA dengan pop-up per roll (`inspectLine`, bagian QC) — tidak ada sumber angka kedua.
 * G3-C: satu baris = satu hasil utuh (`isianHasil.js`). Isian yang tidak punya kolom di sini (gramasi, foto) ditulis di bawah nomor
 * rollnya, cacat yang belum berletak disebut di kolom Poin, dan letak persis dari HP di bawah kotaknya; cetakannya sama.
 * LN-051: tiap baris menyebut barang, kode, warna KN, warna pemasok, dan stoknya (`GET /inspections/{id}/identitas-roll`); pelanggan di kepalanya.
 * Keputusan pemilik (F5): grade roll DIISI PETUGAS dari total poin — sistem tidak mengisi otomatis (kecuali
 * `qc.grade_from_points` dinyalakan); kode cacat bebas, artinya ditafsirkan pengguna; yard per grade = catatan.
 */
const MIN_COLS = 8;            // kertas: 0-15 … 105-120
/** Kotak melebar mengikuti isinya, supaya kode yang panjang terbaca utuh. */
const lebarKotak = (isi) => ((isi || "").length > 4 ? { minWidth: `${Math.min(isi.length + 5, 30)}ch` } : undefined);
const n2 = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? "" : teksBaku(Number(v)));

/** Isi satu kotak → cacatnya dan tulisan yang tidak terbaca. `dikenal` = kode yang boleh berbentuk apa pun (`kodeCacat.js`). */
export const parseCell = (text, dikenal) => {
  const out = []; const bad = [];
  String(text || "").split(/[\s,;]+/).filter(Boolean).forEach((t) => { const d = bacaCacat(t, dikenal); if (d) out.push(d); else bad.push(t); });
  return { defects: out, bad };
};

export const stdrt = (points, yards, widthInch) => {
  const y = parseDecimal(yards); const w = parseDecimal(widthInch);   // FIX-3a (INP-10)
  return y > 0 && w > 0 ? Math.round((Number(points || 0) * 3600 / (y * w)) * 100) / 100 : null;
};

const berletak = (d) => d.interval !== null && d.interval !== undefined;
/** Kode yang dikenal di satu baris: daftar Pengaturan, ditambah kode di hasil yang sudah tersimpan (mungkin kode lama). */
const kodeBaris = (r) => [...(r?.kode || []), ...(r?.asal || []).map((d) => d.code).filter(Boolean)];
const bacaKotak = (r, i) => parseCell(r?.cells?.[i], kodeBaris(r));
/** Isi kotak → daftar cacat. Keterangan dan letak persis yang ditulis di HP ikut dibawa, dan cacat yang letaknya belum ditulis tidak
 *  hilang waktu lembar ini disimpan. */
export function cacatLembar(r) {
  const lama = (r?.asal || []).filter(berletak).flatMap((d) => Array.from({ length: Math.max(1, Number(d.count || 1)) }, () => d));
  const kotak = Object.entries(r?.cells || {}).flatMap(([iv]) => bacaKotak(r, iv).defects.map((d) => {
    const i = lama.findIndex((x) => x.interval === Number(iv) && Number(x.point_value) === d.point_value && tulisKode(x.code) === d.code);
    const [x] = i < 0 ? [] : lama.splice(i, 1);
    const kode = x ? x.code || "" : (r.kode || []).find((k) => tulisKode(k) === d.code) || (d.code === TANPA_KODE ? "" : d.code);
    return { ...d, code: kode, interval: Number(iv), count: 1, note: x?.note || "", ...(x?.at_yard !== null && x?.at_yard !== undefined ? { at_yard: x.at_yard } : {}) };
  }));
  return [...kotak, ...(r?.asal || []).filter((d) => !berletak(d)).map((d) => ({ point_value: d.point_value, count: d.count, code: d.code || "", note: d.note || "" }))];
}
const jumlahPoin = (cacat) => cacat.reduce((s, d) => s + Number(d.point_value) * Number(d.count || 0), 0);
/** "3 cacat, 6 poin belum berletak": selisih antara isi kotak dan total poin; "" bila semuanya berletak. */
const belumBerletak = (r) => {
  const sisa = cacatLembar(r).filter((d) => !berletak(d));
  return sisa.length ? `${sisa.reduce((n, d) => n + Number(d.count || 0), 0)} cacat, ${jumlahPoin(sisa)} poin belum berletak` : "";
};
/** "1 isian belum terbaca": tulisan yang belum dihitung poinnya, supaya total poin di lembar dan cetakan tidak terlihat lengkap. */
const belumTerbaca = (r) => {
  const n = Object.keys(r?.cells || {}).reduce((s, i) => s + bacaKotak(r, i).bad.length, 0);
  return n ? `${n} isian belum terbaca, poinnya belum dihitung` : "";
};
const catatanPoin = (r) => [belumBerletak(r), belumTerbaca(r)].filter(Boolean).join("; ");
/** Letak persis cacat di satu kotak, dari HP. */
const letakPersis = (r, i) => cacatLembar(r).filter((d) => d.interval === i && d.at_yard !== undefined).map((d) => `yard ${formatQty(d.at_yard)}`).join(", ");
const ikut = (r) => [r.gsm != null && r.gsm !== "" && `gramasi ${formatQty(r.gsm)} g/m²`, r.foto?.length > 0 && `${r.foto.length} foto`].filter(Boolean).join(", ");
const aman = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function rowFromLine(ln, kode) {
  const cells = {};
  (ln.defects || []).forEach((d) => {
    if (d.interval == null) return;
    const tok = tulisCacat(d);
    const rep = Math.max(1, Number(d.count || 1));
    cells[d.interval] = [cells[d.interval], ...Array(rep).fill(tok)].filter(Boolean).join(" ");
  });
  const widthInch = ln.width_actual ? n2(Math.round((ln.width_actual / 2.54) * 10) / 10) : "";
  const yd = ln.inspect_form?.inspect_length_yard ?? (String(ln.unit || "").toLowerCase() === "yard" ? ln.quantity : "");
  return {
    cells, kode, asal: ln.defects || [], yards: n2(yd), widthInch, lebarAsal: { inci: widthInch, cm: ln.width_actual ?? null },
    gsm: ln.gsm_actual ?? null, foto: fotoTercatat(ln, "qc"),
    ...Object.fromEntries(Object.entries({ A: 0, A1: 0, B: 0, ...ln.yard_split }).map(([k, v]) => [k, n2(v)])),
    grade: ln.grade_rule?.grade_source === "user" ? (ln.grade_after || "") : "",
    repair: ln.repair_note || "", remark: catatanBaris(ln, "qc"), reject: ln.decision === "tolak", dirty: false,
  };
}

const KODE_GRADE = /^[A-Z][A-Z0-9-]*$/;      // kunci isian yang berarti "yard per grade"
/** Seluruh isian satu baris: yang dikirim dan yang tampil di pembanding. Lebar yang tidak diubah tidak ikut dibulatkan lewat inci. */
const isian = (r) => ({
  // FIX-3a (B3b INP-10) — "120,5" dulu NaN → 0 tersimpan; kini koma desimal diurai.
  defects: cacatLembar(r), inspect_length_yard: r.yards === "" ? null : parseDecimal(r.yards), gsm_actual: r.gsm,
  width_actual: r.widthInch === r.lebarAsal?.inci ? r.lebarAsal.cm : r.widthInch === "" ? null : Math.round(parseDecimal(r.widthInch) * 2.54 * 10) / 10,
  yard_split: Object.fromEntries(Object.keys(r).filter((k) => KODE_GRADE.test(k)).map((k) => [k, parseDecimal(r[k] || 0)])),
  repair_note: r.repair.trim(), remark: r.remark.trim(), decision: r.reject ? "tolak" : "terima", grade: r.grade || "", photos: r.foto,
});

export default function InspectSheetGrid({ doc, meta, editable, onSaved }) {
  const lines = useMemo(() => (doc.lines || []).filter((ln) => ln.roll_id), [doc.lines]);
  const [rows, setRows] = useState({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [lain, setLain] = useState(null);   // { ln, hasil }: orang lain sudah mengisi roll ini, belum dipilih
  const [minta, setMinta] = useState(0);
  const terlihat = useRef({});   // G3-C — hasil tiap roll yang sudah dilihat pengisi lembar ini
  const [kenal, setKenal] = useState({});   // LN-051 — identitas tiap roll; belum termuat = yang tertulis di SPK
  useEffect(() => {
    let on = true;
    axios.get(`${API}/inspections/${doc.id}/identitas-roll`).then((r) => { if (on) setKenal(r.data?.lines || {}); }).catch(() => {});
    return () => { on = false; };
  }, [doc.id, lines.length]);
  const barang = (ln) => kenal[ln.id] || { article: ln.article || "", sku: ln.sku || "", color: ln.color_code || "", supplier_color: "", quantity: ln.quantity, unit: ln.unit || "" };
  const stok = (b) => (b.quantity == null ? "" : `${formatQty(b.quantity)} ${b.unit}`.trim());
  // FIX-8 (B1b UI-49) — 403 grade_master.view dulu = pemilih grade kosong tanpa kabar.
  const { grades, error: gradesError } = useGrades();
  const gradeAuto = Boolean(meta?.grade_auto);
  const codes = useMemo(() => (meta?.defect_codes || []).map((c) => c.code), [meta?.defect_codes]);
  // KF-T7 — jarak titik inspeksi dari Pengaturan (`policy.inspection_points`, sama dengan server); 15 = cadangan.
  const IV = Number(meta?.policy?.inspection_points?.interval_yard) > 0 ? Number(meta.policy.inspection_points.interval_yard) : 15;
  // Petugas lain menyimpan roll lain → SPK dimuat ulang: baris yang sedang diketik di sini tidak ikut terhapus.
  const barisKini = useRef(rows); barisKini.current = rows;
  useEffect(() => {
    const ketik = (ln) => barisKini.current[ln.id]?.dirty;
    terlihat.current = Object.fromEntries(lines.map((ln) => [ln.id, ketik(ln) ? terlihat.current[ln.id] || [] : sudahTerlihat(ln)]));
    setRows(Object.fromEntries(lines.map((ln) => [ln.id, ketik(ln) ? { ...barisKini.current[ln.id], kode: codes } : rowFromLine(ln, codes)])));
  }, [lines, codes]);

  const cols = Math.max(MIN_COLS, ...lines.map((ln) => Math.ceil(parseDecimal(rows[ln.id]?.yards || 0) / IV - 1e-9)));
  const upd = (id, patch) => setRows((r) => ({ ...r, [id]: { ...r[id], ...patch, dirty: true } }));
  const points = (r) => jumlahPoin(cacatLembar(r));
  const legenda = (meta?.defect_codes || []).map((c) => [tulisKode(c.code), c.label].filter(Boolean).join(" ")).join(", ");

  // Isian yang menahan simpan: yang pertama dibawa ke layar berikut pesannya; daftar lengkapnya di atas lembar.
  const dirty = lines.filter((ln) => rows[ln.id]?.dirty);
  const takTerbaca = dirty.flatMap((ln) => Object.keys(rows[ln.id].cells || {}).map((iv) => ({ ln, iv, bad: bacaKotak(rows[ln.id], iv).bad })).filter((x) => x.bad.length));
  const tanpaGrade = gradeAuto ? [] : dirty.filter((ln) => !rows[ln.id].grade);
  const belum = takTerbaca.length ? { di: `${takTerbaca[0].ln.id}-${takTerbaca[0].iv}`, pesan: "Belum terbaca" } : tanpaGrade.length ? { di: tanpaGrade[0].id, pesan: "Pilih grade" } : null;
  async function saveAll() {
    const invalid = takTerbaca.flatMap(({ ln, iv, bad }) => bad.map((b) => `${ln.roll_no} ${iv * IV}-${(Number(iv) + 1) * IV}: "${b}"`));
    if (belum) setMinta((n) => n + 1);
    if (invalid.length) { setErr(`Ada isian yang tidak dikenali. Tulis kode dari daftar di bawah lembar berikut poinnya, misalnya CG2: ${invalid.join("; ")}`); return; }
    if (tanpaGrade.length) { setErr(`Pilih grade roll: ${tanpaGrade.map((ln) => ln.roll_no).join(", ")}.`); return; }
    setBusy(true); setErr("");
    let kini = null;
    try {
      let fresh = null;
      for (const ln of dirty) {
        const r = rows[ln.id]; kini = ln;
        fresh = await inspectLine(doc.id, ln.id, { ...isiUtuh("qc", isian(r)), seen: terlihat.current[ln.id] || [] });
        terlihat.current[ln.id] = sudahTerlihat(fresh?.lines?.find((x) => x.id === ln.id));
        setRows((x) => ({ ...x, [ln.id]: { ...x[ln.id], dirty: false } }));   // roll berikutnya ditolak: yang ini tidak dikirim dua kali
      }
      if (fresh) onSaved?.(fresh);
    } catch (e) {
      const h = hasilLain(e);
      if (h) setLain({ ln: kini, hasil: h }); else setErr(apiText(e, "Lembar pemeriksaan belum tersimpan."));
    }
    finally { setBusy(false); }
  }

  const pakaiSaya = () => { if (belum) { saveAll(); return; } terlihat.current[lain.ln.id] = [...(terlihat.current[lain.ln.id] || []), lain.hasil.at]; setLain(null); saveAll(); };
  async function pakaiTercatat() {
    setBusy(true);
    try {
      const segar = await getInspection(doc.id); const ln = segar.lines.find((x) => x.id === lain.ln.id);
      terlihat.current[ln.id] = sudahTerlihat(ln);
      setRows((x) => ({ ...x, [ln.id]: rowFromLine(ln, codes) })); setLain(null); onSaved?.(segar);
    } catch (e) { setErr(apiText(e, "Hasil yang tercatat belum bisa dimuat. Coba lagi.")); } finally { setBusy(false); }
  }

  // PP-17 — kolom yard mengikuti grade yang aktif di Master Grade (BS tidak dibagi per yard), ditambah yang sudah pernah diisi.
  const yardPer = [...new Set([...(grades.length ? grades.map((g) => g.code) : ["A", "A1", "B"]), ...lines.flatMap((ln) => Object.keys(ln.yard_split || {}).filter((k) => Number(ln.yard_split[k]) > 0))])]
    .filter((k) => k !== "BS");

  function printSheet() {
    const head = Array.from({ length: cols }, (_, i) => `<th>${i * IV}-${(i + 1) * IV}</th>`).join("");
    const body = lines.map((ln) => {
      const r = rows[ln.id] || {}; const p = points(r);
      const b = barang(ln);
      return `<tr><td>${aman(ln.roll_no)}</td><td>${aman(b.article)}</td><td>${aman(b.sku)}</td><td>${aman(b.color)}</td><td>${aman(b.supplier_color)}</td><td>${aman(stok(b))}</td><td>${aman(tampilAngka(r.yards))}</td><td>${r.widthInch ? `${aman(tampilAngka(r.widthInch))}"` : ""}</td>${Array.from({ length: cols }, (_, i) => `<td>${aman(r.cells?.[i])}${letakPersis(r, i) ? `<br><small>${letakPersis(r, i)}</small>` : ""}</td>`).join("")}<td>${p}${catatanPoin(r) ? `<br><small>${catatanPoin(r)}</small>` : ""}</td><td>${stdrt(p, r.yards, r.widthInch) ?? ""}</td><td>${aman(r.grade)}</td>${yardPer.map((k) => `<td>${aman(r[k])}</td>`).join("")}<td>${aman(r.repair)}</td><td>${aman(r.remark)}</td></tr>`;
    }).join("");
    const w = window.open("", "_blank");
    if (!w) return;
    w.document.write(`<!doctype html><html lang="id"><head><meta charset="utf-8"><title>Data Hasil Inspect ${doc.number}</title><style>body{font-family:Arial;font-size:10px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #000;padding:2px 3px;text-align:center}</style></head><body>
<h3>DATA HASIL INSPECT · ${doc.number}</h3><p>Periode: ${doc.spk_date || ""} · Pemasok: ${aman(doc.supplier_name || "-")}${doc.customer_name ? ` · Pelanggan: ${aman(doc.customer_name)}` : ""}</p>
<table><thead><tr><th rowspan="2">No roll</th><th rowspan="2">Barang</th><th rowspan="2">Kode</th><th rowspan="2">Warna KN</th><th rowspan="2">Warna pemasok</th><th rowspan="2">Stok</th><th rowspan="2">Yds</th><th rowspan="2">Lebar</th><th colspan="${cols}">Posisi cacat (yard)</th><th rowspan="2">Poin</th><th rowspan="2">STDRT</th><th rowspan="2">Grade roll</th><th colspan="${yardPer.length}">Yard per grade</th><th rowspan="2">Perbaikan</th><th rowspan="2">Ket.</th></tr><tr>${head}${yardPer.map((k) => `<th>${aman(k)}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table>
<p>Poin: 1 = s.d. 3" · 2 = 3-6" · 3 = 6-9" · 4 = &gt;9"/lubang · Kode: ${aman(legenda)}</p><script>window.onload=function(){window.print();}</script></body></html>`);
    w.document.close();
  }

  const cell = "border border-kn-divider px-1 py-0.5 text-center";
  const inp = "w-full min-w-[44px] bg-transparent text-center text-fs-12 outline-none";
  return (
    <Bagian testId="ins-sheet" judul="Lembar pemeriksaan 4 titik" kanan={(
      <span className="flex gap-2">
        <Button kecil testId="ins-sheet-print" onClick={printSheet}>Cetak lembar</Button>
        {editable && <Button kecil jenis="utama" sibuk={busy} disabled={Boolean(lain)} testId="ins-sheet-save" onClick={saveAll}>Simpan lembar</Button>}
      </span>)}>
      <GradeLoadNote error={gradesError} testId="ins-sheet-grade-load-note" />
      {doc.customer_name && <p className="mb-2 text-fs-13" data-testid="ins-sheet-pelanggan">Pelanggan: <b>{doc.customer_name}</b></p>}
      {lain && (
        <div className="mb-3 max-w-3xl"><DuaHasil saya={isian(rows[lain.ln.id])} tercatat={lain.hasil} jalur={`${API}/inspections/${doc.id}/lines/${lain.ln.id}`} sibuk={busy} testId="ins-sheet"
          tahanan={lain.hasil.ditahan ? kalimatTahanan(meta, doc) : ""} onPakaiSaya={pakaiSaya} onPakaiTercatat={pakaiTercatat}>
          <b>{lain.ln.roll_no}.</b> {lain.hasil.sendiri ? "Anda sudah memeriksa roll ini dari layar lain." : `${lain.hasil.by || "Petugas lain"} sudah memeriksa roll ini sesudah Anda membuka lembar.`} Bandingkan, lalu pilih hasil yang dipakai. Roll sesudahnya di lembar ini belum disimpan.</DuaHasil></div>)}
      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="ins-sheet-error" />}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-fs-12">
          <thead className="kn-kepala-baris">
            <tr>
              <th rowSpan={2} className={cell}>No roll</th><th rowSpan={2} className={cell}>Barang</th><th rowSpan={2} className={cell}>Warna KN</th><th rowSpan={2} className={cell}>Warna pemasok</th><th rowSpan={2} className={cell}>Stok</th><th rowSpan={2} className={cell}>Yard</th><th rowSpan={2} className={cell}>Lebar, inci</th>
              <th colSpan={cols} className={cell}>Letak cacat, yard</th>
              <th rowSpan={2} className={cell}>Poin</th><th rowSpan={2} className={cell}>STDRT</th>
              <th rowSpan={2} className={cell}>Grade roll{gradeAuto ? "" : " *"}</th>
              <th colSpan={yardPer.length} className={cell}>Yard per grade</th>
              <th rowSpan={2} className={cell}>Perbaikan</th><th rowSpan={2} className={cell}>Keterangan</th><th rowSpan={2} className={cell}>Tolak</th>
            </tr>
            <tr>
              {Array.from({ length: cols }, (_, i) => <th key={i} className={cell}>{i * IV}-{(i + 1) * IV}</th>)}
              {yardPer.map((k) => <th key={k} className={cell}>{k}</th>)}
            </tr>
          </thead>
          <tbody>
            {lines.map((ln) => {
              // Audit UI tahap 2 (verifikasi) — render pertama sebelum efek mengisi `rows` dulu memberi nilai undefined
              // (peringatan React "uncontrolled → controlled"); kini langsung memakai baris dari data SPK.
              const r = rows[ln.id] || rowFromLine(ln, codes);
              const p = points(r);
              const st = stdrt(p, r.yards, r.widthInch);
              const ro = !editable;
              return (
                <tr key={ln.id} data-testid={`ins-sheet-row-${ln.id}`} className={r.dirty ? "bg-kn-warning-soft" : ""}>
                  <td className={`${cell} whitespace-nowrap font-semibold`}>{ln.roll_no}{ikut(r) && <span className="block font-normal text-kn-text-2" data-testid={`ins-sheet-ikut-${ln.id}`}>{ikut(r)}</span>}</td>
                  <td className={`${cell} min-w-[140px] !text-left`} data-testid={`ins-sheet-barang-${ln.id}`}>{barang(ln).article}<span className="block text-kn-text-2">{barang(ln).sku}</span></td>
                  <td className={cell} data-testid={`ins-sheet-warna-${ln.id}`}>{barang(ln).color || "—"}</td>
                  <td className={cell} data-testid={`ins-sheet-warna-pemasok-${ln.id}`}>{barang(ln).supplier_color || "—"}</td>
                  <td className={`${cell} whitespace-nowrap tabular-nums`} data-testid={`ins-sheet-stok-${ln.id}`}>{stok(barang(ln))}</td>
                  <td className={cell}><DecimalInput className={inp} readOnly={ro} value={r.yards} onChange={(v) => upd(ln.id, { yards: v })} data-testid={`ins-sheet-yds-${ln.id}`} /></td>
                  <td className={cell}><DecimalInput className={inp} readOnly={ro} value={r.widthInch} onChange={(v) => upd(ln.id, { widthInch: v })} data-testid={`ins-sheet-width-${ln.id}`} /></td>
                  {Array.from({ length: cols }, (_, i) => (
                    <td key={i} className={`${cell} ${bacaKotak(r, i).bad.length ? "bg-kn-danger-soft" : ""}`}>
                      <input className={inp} readOnly={ro} list="ins-defect-codes" value={r.cells?.[i] || ""} style={lebarKotak(r.cells?.[i])} data-testid={`ins-sheet-cell-${ln.id}-${i}`}
                        onChange={(e) => upd(ln.id, { cells: { ...r.cells, [i]: e.target.value } })} />
                      <BelumDiisi belum={belum} ke={minta} di={`${ln.id}-${i}`} testId="ins-sheet-belum-diisi" />
                      {letakPersis(r, i) && <span className="block whitespace-nowrap text-kn-text-2" data-testid={`ins-sheet-letak-${ln.id}-${i}`}>{letakPersis(r, i)}</span>}
                    </td>
                  ))}
                  <td className={`${cell} font-semibold tabular-nums`} data-testid={`ins-sheet-points-${ln.id}`}>{p}{catatanPoin(r) && <span className="mx-auto block min-w-24 max-w-40 whitespace-normal font-normal text-kn-text-2" data-testid={`ins-sheet-tanpa-letak-${ln.id}`}>{catatanPoin(r)}</span>}</td>
                  <td className={`${cell} tabular-nums`} data-testid={`ins-sheet-stdrt-${ln.id}`}>{st ?? "—"}</td>
                  <td className={`${cell} ${!gradeAuto && r.dirty && !r.grade ? "bg-kn-warning-soft" : ""}`}>
                    <KNSelect className={`${inp} min-w-[52px] !h-auto`} disabled={ro} value={r.grade || ""} data-testid={`ins-sheet-grade-${ln.id}`}
                      onValueChange={(v) => upd(ln.id, { grade: v })} aria-label={`Grade ${ln.roll_no || ""}`}
                      options={[{ value: "", label: gradeAuto ? "Menurut poin" : "—" }, ...grades.map((g) => ({ value: g.code, label: g.code }))]} />
                    <BelumDiisi belum={belum} ke={minta} di={ln.id} testId="ins-sheet-belum-diisi" />
                  </td>
                  {yardPer.map((k) => (
                    <td key={k} className={cell}><input className={inp} readOnly={ro} value={r[k] ?? ""} onChange={(e) => upd(ln.id, { [k]: e.target.value })} /></td>
                  ))}
                  <td className={cell}><input className={`${inp} min-w-[90px] text-left`} readOnly={ro} value={r.repair} onChange={(e) => upd(ln.id, { repair: e.target.value })} /></td>
                  <td className={cell}><input className={`${inp} min-w-[90px] text-left`} readOnly={ro} value={r.remark} onChange={(e) => upd(ln.id, { remark: e.target.value })} /></td>
                  <td className={cell}><input type="checkbox" disabled={ro} checked={!!r.reject} onChange={(e) => upd(ln.id, { reject: e.target.checked })} data-testid={`ins-sheet-reject-${ln.id}`} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <datalist id="ins-defect-codes">{codes.flatMap((c) => [1, 2, 3, 4].map((n) => <option key={`${c}${n}`} value={tulisCacat({ code: c, point_value: n })} />))}</datalist>
      </div>
      <div data-testid="ins-sheet-legend" className="mt-2 grid gap-1 text-fs-12 text-kn-text-2">
        <span>Isi tiap kotak dengan kode cacat dan poinnya, misalnya CG2. Poin 1 untuk cacat sampai 3 inci, 2 untuk 3–6, 3 untuk 6–9, 4 untuk lebih dari 9 inci atau lubang.</span>
        <span>Kode cacat: {legenda || "belum ada"}.</span>
        <span data-testid="ins-sheet-grade-rule">{gradeAuto ? "Grade yang dikosongkan mengikuti total poin." : "Grade roll diisi petugas QC dari total poin."} STDRT = poin × 3600 ÷ (yard × lebar inci). Yard per grade hanya catatan.</span>
      </div>
    </Bagian>
  );
}
