/**
 * Stock opname di HP — satu sesi untuk satu gudang (atau satu rak), semua PT sekaligus. Pindai raknya, lalu rollnya satu per
 * satu; yang selisih naik ke atas. Petugas mengirim hasilnya, Admin Gudang memeriksa dan menyetujui di layar yang sama.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, CloudUpload, MapPin, PackagePlus, Plus, Send } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import EmptyState from "../../../components/EmptyState";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import { usePemilikBarang } from "../../../components/PemilikBarang";
import ProductSelect from "../../../components/ProductSelect";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal, toDecimalText } from "../../../utils/decimalInput";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate, formatQty } from "../../../utils/formatters";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { entityFull } from "../../../utils/entityLabel";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import OpnamePerPt, { CatatanOpname } from "../../inventory/OpnamePerPt";
import { belumDiisi, kabarSetuju, kalimatTemuan, kodeTakDikenal, setujuiOpname, simpanTemuan, tutupBukanRoll } from "../../inventory/temuanOpname";
import { kalimatRiwayat } from "../../inventory/RollReconcileTable";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import KotakPindai from "../pindai/KotakPindai";
import usePindai, { samaKode } from "../pindai/usePindai";
import PilihGudang, { useGudangKerja } from "./PilihGudang";
import { ChipSaring, KartuKerja, Keadaan, Kemajuan, MuatLagi, Subhalaman, TombolBawah, useMuat } from "./bagian";

const HALAMAN = 40;
/** Jenis selisih → kalimat gudang (jenis dari server, `stock_count_roll_service`). */
const SEBAB = { wrong_address: "beda rak", qty_diff: "panjangnya beda", tag_damaged: "labelnya rusak", unreadable: "labelnya tidak terbaca", foreign: "bukan dari rak ini",
  unknown: "kodenya tidak dikenal", delta_in: "baru masuk sesudah hitung dimulai", missing: "belum ketemu", tercatat_keluar: "tercatat sudah keluar" };
const LABEL = [{ key: "ok", label: "Label baik" }, { key: "damaged", label: "Label rusak" }, { key: "unreadable", label: "Label tidak ada atau tidak terbaca" }];
const LUAR = { bin_id: "", code: "", luar: true };   // PP-18 — roll yang belum ditaruh di rak
const TANPA_UBAH_STOK = ["wrong_address", "foreign", "tag_damaged", "unreadable", "moved_after_cutoff"];
export const selisihBaris = (ln) => (ln.kinds || []).filter((k) => k !== "matched" && k !== "delta_in");

export async function putuskanOpname(id, setuju) {
  if (!setuju) {
    const reason = await askReason({ title: "Tolak hasil opname?", message: "Petugas bisa menghitung ulang sesudah sesi dibuka kembali.", reasonLabel: "Apa yang harus dihitung ulang?", confirmLabel: "Tolak", danger: true });
    if (!reason) return false;
    await axios.post(`${API}/cycle-count/sessions/${id}/reject`, { reason }); notifySuccess("Hasil opname ditolak"); return true;
  }
  const sisa = await axios.get(`${API}/cycle-count/sessions/${id}`).then((r) => r.data?.tindak_lanjut?.kalimat || "").catch(() => "");   // yang belum selesai disebut sebelum disetujui
  const reason = await askReason({ title: "Setujui hasil opname?", message: ["Stok disesuaikan dengan hasil hitung.", sisa].filter(Boolean).join(" "), reasonLabel: "Catatan persetujuan", confirmLabel: "Setujui" });
  const data = reason && await setujuiOpname(id, reason);
  if (!data) return false;
  const kabar = kabarSetuju(data);
  notifySuccess(kabar.judul, kabar.teks);
  return true;
}

const pilihanTempat = (zona = []) => [{ value: "", label: "Seluruh gudang" }, ...zona.flatMap((z) => [{ value: z.id, label: `${z.name} (semua rak)` },
  ...(z.racks || []).flatMap((r) => [{ value: r.id, label: r.name }, ...(r.levels || []).map((l) => ({ value: l.id, label: `${r.name}, ${l.name}` }))])])];

function Mulai({ onTutup, onJadi }) {
  const kerja = useGudangKerja();
  const lokasi = useMuat(kerja.id ? `/warehouses/${kerja.id}/locations` : "");
  const [tempat, setTempat] = useState("");
  const [nama, setNama] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const pilihan = useMemo(() => pilihanTempat(lokasi.data?.zones), [lokasi.data]);
  const mulai = async () => {
    setSibuk(true); setGalat("");
    try {
      const label = pilihan.find((p) => p.value === tempat)?.label || "Seluruh gudang";
      const { data: s } = await axios.post(`${API}/cycle-count/sessions`, { warehouse_id: kerja.id, name: nama.trim() || `${label}, ${formatDate(new Date())}`, notes: "" });
      await axios.post(`${API}/cycle-count/sessions/${s.id}/roll-scope`, { node_id: tempat });
      onJadi(s);
    } catch (e) { setGalat(apiErrorText(e, "Opname belum bisa dimulai.")); } finally { setSibuk(false); }
  };
  return (
    <Subhalaman judul="Mulai opname" onTutup={onTutup} testId="hp-opname-baru">
      <div className="m-card space-y-3 p-3">
        <PilihGudang nilai={kerja.id} onPilih={(v) => { kerja.pilih(v); setTempat(""); }} gudang={kerja.gudang} testId="hp-opname-gudang" />
        <label className="block"><span className="field-label">Bagian yang dihitung</span><KNSelect className="kn-input-touch text-left" value={tempat} onValueChange={setTempat} options={pilihan} searchable data-testid="hp-opname-tempat" /></label>
        <label className="block"><span className="field-label">Nama (boleh kosong)</span><input className="kn-input-touch" value={nama} onChange={(e) => setNama(e.target.value)} data-testid="hp-opname-nama" /></label>
        <p className="kn-hp-support">Barang semua PT di bagian ini dihitung sekaligus. Hasilnya dipisah per PT dengan sendirinya.</p>
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-opname-galat" />
      <TombolBawah testId="hp-opname-mulai-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" disabled={!kerja.id} sibuk={sibuk} onClick={mulai} testId="hp-opname-mulai">Mulai hitung</Button></TombolBawah>
    </Subhalaman>
  );
}

/** Satu kode yang tidak dikenal: produk, PT, dan panjangnya diisi supaya menjadi roll baru, atau ditutup sebagai salah pindai. */
function IsiTemuan({ sid, baris, onTutup, onJadi }) {
  const { opsi } = usePemilikBarang();
  const t = baris.temuan?.bukan_roll ? {} : baris.temuan || {};
  const [produk, setProduk] = useState(t.product_id || "");
  const [satuan, setSatuan] = useState(t.unit || "");
  const [pt, setPt] = useState(t.owner_entity_id || (opsi.length === 1 ? opsi[0].id : ""));
  const [panjang, setPanjang] = useState(toDecimalText(t.qty ?? baris.measured_qty ?? ""));
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const jalan = async (kunci, fn, kabar) => {
    setSibuk(kunci); setGalat("");
    try { if (await fn()) { notifySuccess(kabar, `Kode ${baris.code}`); onJadi(); } } catch (e) { setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); } finally { setSibuk(""); }
  };
  const simpan = () => {
    const qty = parseDecimal(panjang);
    if (!produk || !pt) { setGalat("Isi dulu produk dan PT pemilik rollnya."); return undefined; }
    if (!(qty > 0)) { setGalat("Isi jumlah yang diukur, lebih dari 0."); return undefined; }
    return jalan("simpan", () => simpanTemuan(sid, baris.id, { product_id: produk, owner_entity_id: pt, qty }), "Roll temuan tersimpan");
  };
  return (
    <Subhalaman judul="Kode tidak dikenal" onTutup={onTutup} testId="hp-temuan">
      <div className="m-card space-y-3 p-3">
        <p className="kn-hp-title break-all">{baris.code}</p>
        <p className="kn-hp-support">Isi menurut label atau kainnya. Rollnya masuk stok saat opname disetujui.</p>
        <label className="block"><span className="field-label">Produk</span><ProductSelect value={produk} label="Pilih produk" onSelect={(p) => { setProduk(p.id); setSatuan(p.base_unit || p.unit || ""); setGalat(""); }} triggerTestId="hp-temuan-produk" /></label>
        <label className="block"><span className="field-label">PT pemilik</span><KNSelect className="kn-input-touch text-left" value={pt} placeholder="Pilih PT" onValueChange={(v) => { setPt(v || ""); setGalat(""); }} options={opsi.map((e) => ({ value: e.id, label: entityFull(e) }))} data-testid="hp-temuan-pt" /></label>
        <label className="block"><span className="field-label">Jumlah yang diukur{satuan ? ` (${satuan})` : ""}</span><DecimalInput className="kn-input-touch" value={panjang} onChange={(v) => { setPanjang(v); setGalat(""); }} data-testid="hp-temuan-panjang" /></label>
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-temuan-galat" />
      <Button className="btn-touch w-full" disabled={sibuk === "simpan"} sibuk={sibuk === "bukan"} onClick={() => jalan("bukan", () => tutupBukanRoll(sid, baris, parseDecimal(panjang)), "Ditutup sebagai salah pindai")} testId="hp-temuan-bukan-roll">Bukan roll, salah pindai</Button>
      <TombolBawah testId="hp-temuan-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" disabled={sibuk === "bukan"} sibuk={sibuk === "simpan"} onClick={simpan} testId="hp-temuan-simpan">Simpan</Button></TombolBawah>
    </Subhalaman>
  );
}

const JEDA_MUAT = 15000;

function Hitung({ awal, user, onTutup, onBuka, bukaLengkap }) {
  const { entities } = useEntityScope();
  const [besar, setBesar] = useState(false);
  const topik = besar ? null : LIVE_TOPICS_WMS.cycleCount;
  const sesi = useMuat(`/cycle-count/sessions/${awal.id}`, { topik });
  const s = sesi.data || awal;
  const rec = useMuat(`/cycle-count/sessions/${awal.id}/roll-reconcile`, { topik });
  const lokasi = useMuat(s.warehouse_id ? `/warehouses/${s.warehouse_id}/locations` : "");
  const [rak, setRak] = useState(null);
  const [bagian, setBagian] = useState("selisih");
  const [tampil, setTampil] = useState(HALAMAN);
  const [ukur, setUkur] = useState(null);   // { nilai, label } = panjang dan keadaan label untuk pindaian berikutnya
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const [isi, setIsi] = useState(null);   // baris kode tak dikenal yang sedang diisi
  const [kemajuan, setKemajuan] = useState(null);
  const d = rec.data || {};
  // PP-05 (PG-913) — opname besar: angkanya dihitung server atas semua roll, barisnya diminta per kelompok. Memindai hanya menggeser kemajuannya;
  // hasilnya disusun ulang tiap `JEDA_MUAT`, bukan setiap kali siapa pun memindai.
  useEffect(() => { if (rec.data) setBesar(Boolean(rec.data.baris?.has_more)); }, [rec.data]);
  const potongan = useMuat(besar ? `/cycle-count/sessions/${awal.id}/roll-reconcile` : "", { params: { kelompok: bagian }, bertahap: HALAMAN, cara: "halaman" });
  const ulangi = useRef(null);
  ulangi.current = () => { rec.muat({ quiet: true }); potongan.muat({ quiet: true }); };
  useEffect(() => { if (!besar) return undefined; const t = setInterval(() => ulangi.current(), JEDA_MUAT); return () => clearInterval(t); }, [besar]);
  useEffect(() => { setKemajuan(null); }, [rec.data]);
  const sesudahPindai = (r) => { if (!besar) rec.muat({ quiet: true }); else if (Number.isFinite(r?.scanned_rolls)) setKemajuan(r.scanned_rolls); };
  const buka = s.status === "open";
  const bins = useMemo(() => lokasi.data?.bins || [], [lokasi.data]);
  const kodeRak = useMemo(() => new Map(bins.map((b) => [String(b.code).toUpperCase(), b])), [bins]);
  const namaRak = (id) => bins.find((b) => b.bin_id === id)?.code || "";
  const jalur = `/cycle-count/sessions/${awal.id}/roll-scans`;
  const baris = d.lines || []; const hilang = d.missing || [];
  const pindai = usePindai({
    cocokAntre: (it) => (String(it.url).includes(jalur) ? it.data?.code : ""),
    // PP-18 (PG-930, 931) — dipindai lagi dengan ukuran, label, atau rak yang berbeda = hitungan kedua: server memakai yang terakhir dan menyimpan yang pertama
    sudah: (kode, t) => { const x = baris.find((l) => samaKode(l.roll_no, kode) || samaKode(l.code, kode));
      return x && !x.hitung_lagi && !(x.roll_id && (t?.ukur != null || t?.label || (t?.rak && t.rak.bin_id !== (x.bin_id ?? t.rak.bin_id)))) ? `${x.roll_no || x.code} sudah dihitung${x.measured_qty != null ? `, diukur ${formatQty(x.measured_qty)}` : ""}` : ""; },
    kirim: (kode, t) => ({ url: `${API}${jalur}`, data: { code: kode, bin_id: t.rak.bin_id, tag: t.label || "ok", ...(t.ukur != null ? { measured_qty: t.ukur } : {}) }, label: `Hitung ${kode} ${t.rak.luar ? "di luar rak" : `di rak ${t.rak.code}`}` }),
    berhasil: (r, kode) => {
      sesudahPindai(r);
      const nomor = r.scan?.roll_no || kode;
      if (r.duplicate) return { jenis: "ganda", teks: `${nomor} sudah dihitung` };
      if (r.diganti) return { teks: `${nomor} dihitung lagi`, rinci: r.message };
      const beda = selisihBaris(r.scan);
      return beda.length ? { jenis: "ganda", teks: `${nomor} dicatat, ${beda.map((k) => SEBAB[k] || d.labels?.[k] || k).join(", ")}` } : { teks: `${nomor} cocok`, rinci: `${formatQty(r.scan.live_qty)} ${r.scan.unit || ""}` };
    },
  });
  const baca = (kode) => {
    const b = kodeRak.get(kode.trim().toUpperCase());
    if (b) { setRak(b); pindai.kabar("cocok", `Menghitung rak ${b.code}`, "Pindai roll di rak ini satu per satu."); return; }
    if (!rak) { pindai.kabar("gagal", "Pindai raknya dulu", "Sesudah itu baru roll di rak itu."); return; }
    const n = ukur ? parseDecimal(ukur.nilai) : NaN;
    const t = { rak, ukur: Number.isFinite(n) ? n : null, label: ukur?.label && ukur.label !== "ok" ? ukur.label : "" }; setUkur(null);
    pindai.terima(kode, t);
  };
  const jalan = async (kunci, fn) => {
    setSibuk(kunci); setGalat("");
    try { return (await fn()) ?? true; } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); return null; } finally { sesi.muat({ quiet: true }); rec.muat({ quiet: true }); potongan.muat({ quiet: true }); setSibuk(""); }
  };
  const semuaDicari = async () => {   // PG-971 — satu alasan untuk banyak roll
    const alasan = await askReason({ title: `${belumKetemu.length} roll sudah dicari dan tetap tidak ada?`, message: "Semuanya keluar dari stok saat opname disetujui.", reasonLabel: "Apa yang terjadi?", confirmLabel: "Tandai semua", danger: true });
    if (alasan) await jalan("semua", () => axios.post(`${API}/cycle-count/sessions/${awal.id}/roll-missing-recount`, { roll_ids: belumKetemu.map((m) => m.roll_id), note: alasan }));
  };
  const buang = async (l) => { if (await askConfirm({ title: `Buang pindaian ${l.roll_no || l.code}?`, message: "Rollnya kembali belum dihitung.", confirmLabel: "Buang" })) await jalan(`buang-${l.id}`, () => axios.post(`${API}${jalur}/${l.id}/hapus`)); };
  const batalkan = async () => {
    const reason = await askReason({ title: "Batalkan opname ini?", message: "Hitungannya tidak dipakai dan stok tidak berubah.", reasonLabel: "Alasan membatalkan", confirmLabel: "Batalkan opname", danger: true });
    if (reason && await jalan("batal", () => axios.post(`${API}/cycle-count/sessions/${awal.id}/reject`, { reason }))) { notifySuccess("Opname dibatalkan"); onTutup(); }
  };
  const cariLagi = (m) => jalan(`cari-${m.roll_id}`, () => axios.post(`${API}/cycle-count/sessions/${awal.id}/roll-missing-recount`, { roll_id: m.roll_id }));
  const kirim = async () => {
    const k = besar ? (await rec.muat({ quiet: true })) || d : d;   // opname besar: angka terbaru, bukan yang dimuat beberapa detik lalu
    const belum = besar ? k.kelompok?.hilang || 0 : nBagian.hilang; const kode = besar ? k.belum_diisi || 0 : baris.filter(belumDiisi).length; const tutup = k.tindak_lanjut?.bukan_roll || 0;
    const catatan = [belum > 0 && `${belum} roll belum ketemu. Yang belum dicari ulang tidak dihapus dari stok, dan masuk daftar hitung berikutnya.`,
      kode > 0 && `${kode} kode tidak dikenal belum diisi produk dan PT-nya. Bila dikirim sekarang, rollnya belum masuk stok dan kodenya masuk daftar hitung berikutnya.`,
      tutup > 0 && `${tutup} kode ditutup sebagai bukan roll. Penyetuju melihat alasannya.`].filter(Boolean);
    if (!(await askConfirm({ title: "Kirim hasil opname?", message: catatan.join(" ") || `${k.scanned_rolls} roll sudah dihitung.`, confirmLabel: "Kirim" }))) return;
    if (await jalan("kirim", () => axios.post(`${API}/cycle-count/sessions/${awal.id}/submit`))) { notifySuccess("Hasil opname terkirim", "Menunggu disetujui Admin Gudang."); onTutup(); }
  };
  // G7-L3 — arti "Selisih" sama dengan kartu per PT (`opname_per_pt`): stoknya berubah. Roll yang sudah dicari ulang keluar dari stok,
  // jadi ikut di sini, bukan di "Belum ketemu"; salah rak dan label rusak tidak mengubah stok, jadi punya kelompok sendiri.
  const berubah = (l) => selisihBaris(l).some((k) => !TANPA_UBAH_STOK.includes(k));
  const beda = [...baris.filter(berubah).sort((a, b) => belumDiisi(b) - belumDiisi(a)), ...hilang.filter((m) => m.recount || m.adjustment).map((m) => ({ ...m, hilang: true }))];
  const catatan = baris.filter((l) => selisihBaris(l).length && !berubah(l)); const cocok = baris.filter((l) => !selisihBaris(l).length);
  const belumKetemu = hilang.filter((m) => !m.recount && !m.adjustment);
  const antre = pindai.antre;
  const nBagian = besar ? d.kelompok : { selisih: beda.length, cocok: cocok.length, catatan: catatan.length, hilang: belumKetemu.length };
  const daftar = besar ? potongan.baris.map((x) => (x.asal === "missing" && bagian === "selisih" ? { ...x, hilang: true } : x)) : { selisih: beda, cocok, catatan, hilang: belumKetemu }[bagian];
  const pemutus = can(user?.permissions, "inventory", "approve_count");
  const putusan = pemutus && ["submitted", "rejected"].includes(s.status)
    && <Putusan ditolak={s.status === "rejected"} perBarang={Boolean(rec.data) && !d.enabled && !(s.items || []).some((i) => i.adjustment)} sibuk={sibuk} putus={(v) => jalan("putus", () => putuskanOpname(awal.id, v))}
      ulang={() => jalan("ulang", () => axios.post(`${API}/cycle-count/sessions/${awal.id}/reopen`))} />;
  const bisaIsi = buka || (pemutus && s.status === "submitted");
  const keterangan = <><CatatanOpname session={s} onBuka={onBuka} testId="hp-opname-catatan" /><ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-opname-galat" /></>;
  if (rec.data && !d.enabled) {   // opname per barang: isiannya satu, di layar Opname bersama
    return <Subhalaman judul={s.name || "Opname"} onTutup={onTutup} testId="hp-opname-lama">
      <p className="notice-bar">{(s.items || []).length || s.item_count ? "Opname ini dihitung per barang, jadi tidak diketahui roll mana yang hilang atau lebih. " : "Bagian yang dihitung belum dipilih. "}{buka ? "Lanjutkan dengan memindai rollnya satu per satu." : s.status === "submitted" ? "Tekan Hitung ulang, lalu pindai rollnya satu per satu." : ""}</p>
      {keterangan}
      {buka && <Button jenis="utama" className="btn-touch w-full btn-primary-cta" sibuk={sibuk === "roll"} onClick={() => jalan("roll", () => axios.post(`${API}/cycle-count/sessions/${awal.id}/roll-scope`, { node_id: "" }))} testId="hp-opname-per-roll">Hitung per roll</Button>}
      <Button className="btn-touch w-full" onClick={() => bukaLengkap?.("operations", "cycle")} testId="hp-opname-per-barang">{"Lihat hasil hitungnya"}</Button>
      {putusan}</Subhalaman>;
  }
  if (isi) return <IsiTemuan sid={awal.id} baris={isi} onTutup={() => setIsi(null)} onJadi={() => { setIsi(null); sesi.muat({ quiet: true }); rec.muat({ quiet: true }); potongan.muat({ quiet: true }); }} />;
  return (
    <Subhalaman judul={s.name || "Opname"} onTutup={onTutup} testId="hp-opname-hitung">
      {buka && <KotakPindai testId="hp-opname-pindai" terus onKode={baca} sibuk={pindai.sibuk} hasil={pindai.hasil} label={rak ? "Pindai roll atau rak berikutnya" : "Pindai rak"} placeholder={rak ? "Nomor roll" : "Kode rak"} />}
      {buka && (
        <div className="m-card flex items-center gap-3 p-3" data-testid="hp-opname-rak"><MapPin size={22} className={`shrink-0 ${rak ? "text-kn-action" : "text-kn-text-2"}`} aria-hidden="true" />
          <span className="min-w-0 flex-1"><b className="block kn-hp-title">{!rak ? "Pindai raknya dulu" : rak.luar ? "Di luar rak" : `Rak ${rak.code}`}</b>{rak && <span className="kn-hp-support">{rak.luar ? "Alamat rollnya tidak diubah." : "Roll yang dipindai tercatat di rak ini."}</span>}</span>
          {rak && !ukur && <Button className="btn-touch shrink-0" onClick={() => setUkur({ nilai: "", label: "ok" })} testId="hp-opname-ukur">Panjang atau label beda</Button>}
          {!rak && !d.node_id && <Button className="btn-touch shrink-0" onClick={() => setRak(LUAR)} testId="hp-opname-luar-rak">Di luar rak</Button>}</div>
      )}
      {ukur && <div className="m-card space-y-2 p-3" data-testid="hp-opname-beda"><ChipSaring label="Keadaan label" testId="hp-opname-label" pilihan={LABEL} nilai={ukur.label} onPilih={(v) => setUkur((x) => ({ ...x, label: v }))} />
        <div className="flex items-end gap-2"><label className="min-w-0 flex-1"><span className="field-label">Panjang yang diukur, boleh kosong. Lalu pindai rollnya.</span><DecimalInput className="kn-input-touch" value={ukur.nilai} onChange={(v) => setUkur((x) => ({ ...x, nilai: v }))} data-testid="hp-opname-ukuran" /></label>
          <Button className="btn-touch" onClick={() => setUkur(null)}>Batal</Button></div></div>}
      <div className="m-card space-y-2 p-3">
        <div className="flex items-start justify-between gap-2"><p className="kn-hp-support">{s.warehouse_name}{d.node_label ? ` · ${d.node_label}` : ""}</p><StatusBadge status={s.status} domain="cycle_count" /></div>
        <Kemajuan sudah={kemajuan ?? d.scanned_rolls ?? 0} total={d.expected_rolls || 0} satuan="roll dihitung" testId="hp-opname-kemajuan" />
        {antre.length > 0 && <p className="flex items-center gap-2 kn-hp-support text-kn-warning-text" data-testid="hp-opname-antre"><CloudUpload size={16} aria-hidden="true" />{antre.length} roll belum terkirim dari HP ini</p>}
      </div>
      {!buka && <div className="m-card flex items-center gap-2 p-3" data-testid="hp-opname-cetakan"><span className="min-w-0 flex-1 kn-hp-info">Laporan opname</span>
        <DocumentActionsBar docType="cycle_count" sourceId={awal.id} entityId={s.entity_id} number={s.name} label="Laporan Stock Opname" currentUser={user} compact autoCheckSignature={false} hideWhatsapp hideEsign /></div>}
      {keterangan}
      <Keadaan muat={rec} apa="hasil hitung" testId="hp-opname-isi">
        {!buka && <OpnamePerPt rows={d.per_pt} ditutup={d.tindak_lanjut?.ditutup} testId="hp-opname-per-pt" />}
        <ChipSaring testId="hp-opname-bagian" nilai={bagian} onPilih={(k) => { setBagian(k); setTampil(HALAMAN); }} pilihan={[{ key: "selisih", label: "Selisih", n: nBagian.selisih }, { key: "hilang", label: "Belum ketemu", n: nBagian.hilang }, ...(nBagian.catatan ? [{ key: "catatan", label: "Salah rak atau label", n: nBagian.catatan }] : []), { key: "cocok", label: "Cocok", n: nBagian.cocok }]} />
        {besar && potongan.memuat ? <EmptyState kind="loading" what="roll" compact testId="hp-opname-memuat" /> : daftar.length === 0 ? <EmptyState compact title={bagian === "selisih" ? "Tidak ada yang selisih." : bagian === "hilang" ? "Semua roll sudah ketemu." : "Belum ada yang cocok."} testId="hp-opname-kosong" /> : (
          <div className="m-card px-3" data-testid={`hp-opname-daftar-${bagian}`}>
            {(besar ? daftar : (bagian === "cocok" ? [...daftar].reverse() : daftar).slice(0, tampil)).map((l) => (
              <div key={l.id || l.roll_id} className="m-list-row min-h-touch flex-wrap" data-testid={`hp-opname-roll-${l.roll_no || l.code}`}>
                {bagian === "cocok" ? <CheckCircle2 size={22} className="shrink-0 text-kn-success-text" aria-hidden="true" /> : <AlertTriangle size={22} className="shrink-0 text-kn-warning-text" aria-hidden="true" />}
                <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{l.roll_no || l.code}</span>
                  <span className="block kn-hp-support">{bagian === "hilang" || l.hilang ? `seharusnya di rak ${namaRak(l.bin_id) || "tanpa rak"}${l.adjustment?.status === "applied" ? ", keluar dari stok" : l.recount ? ", sudah dicari ulang dan keluar dari stok saat disetujui" : ""}`
                    : [kalimatTemuan(l, entities) || selisihBaris(l).map((k) => SEBAB[k] || d.labels?.[k] || k).join(", "), l.adjustment?.new_roll_no && `menjadi roll ${l.adjustment.new_roll_no}`,
                      namaRak(l.bin_id) && `rak ${namaRak(l.bin_id)}`, (!l.temuan || l.temuan.bukan_roll) && l.measured_qty != null && `diukur ${formatQty(l.measured_qty)}`, ["exception", "dilewati"].includes(l.adjustment?.status) && l.adjustment.message, kalimatRiwayat(l, namaRak)].filter(Boolean).join(" · ")}</span>
                  {l.owner_entity_id && <span className="mt-1 flex"><EntityBadge entityId={l.owner_entity_id} /></span>}</span>
                {l.roll_id && <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(l.qty ?? l.live_qty)} {l.unit}</span>}
                {bisaIsi && kodeTakDikenal(l) && !l.adjustment && <Button jenis={belumDiisi(l) ? undefined : "teks"} className="btn-touch basis-full" icon={PackagePlus} onClick={() => setIsi(l)} testId={`hp-opname-isi-${l.code}`}>{belumDiisi(l) ? "Isi produk dan PT" : "Ubah isian"}</Button>}
                {bagian === "hilang" && buka && !l.recount && !l.adjustment && <Button jenis="teks" className="btn-touch basis-full" sibuk={sibuk === `cari-${l.roll_id}`} onClick={() => cariLagi(l)} testId={`hp-opname-cari-${l.roll_no}`}>Sudah dicari, tetap tidak ada</Button>}
                {buka && !l.hilang && bagian !== "hilang" && l.id && !["applied", "proses"].includes(l.adjustment?.status) && <Button jenis="teks" className="btn-touch basis-full" sibuk={sibuk === `buang-${l.id}`} onClick={() => buang(l)} testId={`hp-opname-buang-${l.roll_no || l.code}`}>Buang pindaian</Button>}
              </div>))}
          </div>)}
        {buka && !besar && bagian === "hilang" && belumKetemu.length > 1 && <Button className="btn-touch w-full" sibuk={sibuk === "semua"} onClick={semuaDicari} testId="hp-opname-cari-semua">{belumKetemu.length} roll ini semuanya sudah dicari</Button>}
        {besar && <MuatLagi muat={potongan} apa="roll" testId="hp-opname-lagi-besar" />}
        {!besar && daftar.length > tampil && <Button className="btn-touch w-full" onClick={() => setTampil((x) => x + HALAMAN)} testId="hp-opname-lagi">Tampilkan {Math.min(HALAMAN, daftar.length - tampil)} lagi</Button>}
        {buka && <OpnamePerPt rows={d.per_pt} ditutup={d.tindak_lanjut?.ditutup} testId="hp-opname-per-pt" />}
      </Keadaan>
      {buka && <Button jenis="teks" className="btn-touch w-full" sibuk={sibuk === "batal"} onClick={batalkan} testId="hp-opname-batal">Batalkan opname ini</Button>}
      {buka && <TombolBawah testId="hp-opname-bawah"><Button className="btn-touch" onClick={onTutup} testId="hp-opname-simpan">Simpan dulu</Button>
        <Button jenis="utama" className="btn-touch btn-primary-cta" icon={Send} disabled={!(baris.length || kemajuan || hilang.some((m) => m.recount)) || antre.length > 0} sibuk={sibuk === "kirim"} onClick={kirim} testId="hp-opname-kirim">Kirim hasil</Button></TombolBawah>}
      {putusan}
    </Subhalaman>
  );
}

/** Tolak · Hitung ulang · Setujui, sama dengan tombolnya di komputer; yang sudah ditolak tinggal bisa dihitung ulang. */
const Putusan = ({ ditolak, perBarang, sibuk, putus, ulang }) => {
  const hitung = <Button jenis={ditolak ? "utama" : undefined} className={`btn-touch ${ditolak ? "btn-primary-cta" : "w-full"}`} disabled={sibuk === "putus"} sibuk={sibuk === "ulang"} onClick={ulang} testId="hp-opname-ulang">Hitung ulang</Button>;
  if (ditolak || perBarang) return <TombolBawah testId="hp-opname-putus">{perBarang && !ditolak && <Button jenis="bahaya" className="btn-touch" disabled={!!sibuk} onClick={() => putus(false)} testId="hp-opname-tolak">Tolak</Button>}{hitung}</TombolBawah>;
  return <>{hitung}
    <TombolBawah testId="hp-opname-putus"><Button jenis="bahaya" className="btn-touch" disabled={!!sibuk} onClick={() => putus(false)} testId="hp-opname-tolak">Tolak</Button>
      <Button jenis="utama" className="btn-touch btn-primary-cta" disabled={sibuk === "ulang"} sibuk={sibuk === "putus"} onClick={() => putus(true)} testId="hp-opname-setujui">Setujui</Button></TombolBawah></>;
};

const kelompok = (s) => (s.status === "open" ? "hitung" : s.status === "submitted" ? "setuju" : "selesai");

export default function Opname({ user, muatan, selesaiMuatan, bukaLengkap }) {
  // PP-05 (PG-354) — yang masih dihitung atau menunggu disetujui dimuat terpisah dari yang selesai, jadi tidak ada yang tersembunyi
  const daftar = useMuat("/cycle-count/sessions", { params: { status: "open,submitted" }, bertahap: 500, topik: LIVE_TOPICS_WMS.cycleCount });
  const tuntas = useMuat("/cycle-count/sessions", { params: { status: "approved,approved_with_exceptions,rejected" }, bertahap: 60, topik: LIVE_TOPICS_WMS.cycleCount });
  const [bagian, setBagian] = useState("");
  const [pilih, setPilih] = useState(null);
  const [baru, setBaru] = useState(false);
  useEffect(() => { if (muatan && daftar.data) { const s = daftar.baris.find((x) => x.id === muatan.ref?.id); if (s) setPilih(s); else if (muatan.ref?.id) setPilih({ ...muatan.ref }); selesaiMuatan?.(); } }, [muatan, daftar.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const n = { hitung: 0, setuju: 0 }; daftar.baris.forEach((s) => { n[kelompok(s)] += 1; });
  if (pilih) return <Hitung key={pilih.id} awal={pilih} user={user} onBuka={setPilih} bukaLengkap={bukaLengkap} onTutup={() => { setPilih(null); daftar.muat({ quiet: true }); tuntas.muat({ quiet: true }); }} />;
  if (baru) return <Mulai onTutup={() => setBaru(false)} onJadi={(s) => { setBaru(false); setPilih(s); }} />;
  const aktif = bagian || (n.hitung || !n.setuju ? "hitung" : "setuju");
  const sumber = aktif === "selesai" ? tuntas : daftar;
  const tampil = sumber.baris.filter((s) => kelompok(s) === aktif);
  return (
    <div className="space-y-3" data-testid="hp-opname">
      <ChipSaring testId="hp-opname-pilah" nilai={aktif} onPilih={setBagian} pilihan={[{ key: "hitung", label: "Sedang dihitung", n: n.hitung }, { key: "setuju", label: "Menunggu disetujui", n: n.setuju }, { key: "selesai", label: "Selesai", n: tuntas.total }]} />
      <Keadaan muat={sumber} apa="stock opname" jumlah={tampil.length} kosong="Tidak ada opname di sini." testId="hp-opname-list">
        <div className="space-y-2">{tampil.map((s) => (
          <KartuKerja key={s.id} testId={`hp-opname-${s.id}`} className={sumber.segar(s.id)} onBuka={() => setPilih(s)} judul={s.name || "Opname"} lencana={<StatusBadge status={s.status} domain="cycle_count" />}
            keterangan={[s.warehouse_name, `${s.created_by || ""}, ${formatDate(s.created_at)}`, s.roll_mode ? `${formatQty(s.scan_count)} roll sudah dihitung` : `${formatQty(s.item_count)} barang`]} />))}</div>
        <MuatLagi muat={sumber} apa="opname" testId="hp-opname-lagi-sesi" />
      </Keadaan>
      {can(user?.permissions, "inventory", "cycle_count") && <TombolBawah testId="hp-opname-baru-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Plus} onClick={() => setBaru(true)} testId="hp-opname-ajukan">Mulai opname</Button></TombolBawah>}
    </div>
  );
}
