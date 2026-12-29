/**
 * BsTurunkanModal (BSK-T9, spec §7.2) — Turunkan ke BS: roll yang mutunya turun dicatat sebagai BS (barang sortir).
 *
 * Pop-up baku (`FormModal`). Roll dicari lewat nomor (pindai atau ketik; `GET /rfid/lookup`), alasan wajib, hasil:
 * `Tetap roll BS` (grade jadi BS) atau `Jadi karung (kiloan)` (roll habis, diganti karung berat kg + jenis).
 * Ringkasan "Nilai yang dibebankan" hanya untuk pemegang `costing.view` dan hanya bila nilai roll ikut terkirim.
 * Simpan = satu `POST /api/bs/turunkan` ber-`kunci` niat (`useIntentKey`).
 */
import { useEffect, useRef, useState } from "react";
import { ArrowDownWideNarrow, Plus, Trash2, X } from "lucide-react";
import FormModal from "../../../components/FormModal";
import FilterChips from "../../../components/FilterChips";
import KNSelect from "../../../components/KNSelect";
import RollLabelActions from "../../../components/RollLabelActions";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { can } from "../../../config/roles";
import { cariRoll, daftarGudang, daftarJenis, turunkanKeBs } from "./bsApi";
import { TEKS_BERAT } from "./BsTerimaKarungModal";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";

const HASIL = [{ key: "roll", label: "Tetap roll BS" }, { key: "karung", label: "Jadi karung (kiloan)" }];
export const TEKS_ALASAN = "Isi alasan turun ke BS (minimal 5 huruf).";
const angka = (v) => (String(v ?? "").trim() === "" ? NaN : parseDecimal(v));

export default function BsTurunkanModal({ open, onClose, entityId = "", perms = {}, onDone, rollAwal = [] }) {   // G3-B — roll dari kartu roll HP
  const lihatNilai = can(perms, "costing", "view");
  const [kode, setKode] = useState("");
  const [rolls, setRolls] = useState([]);       // {id, roll_no, product_name, length_remaining, unit, grade, unit_cost}
  const [alasan, setAlasan] = useState("");
  const [hasil, setHasil] = useState("roll");
  const [jenis, setJenis] = useState([]);
  const [gudang, setGudang] = useState([]);
  const [wh, setWh] = useState("");
  const [karung, setKarung] = useState([{ berat: "", product_id: "" }]);
  const [galat, setGalat] = useState("");
  const [cariGalat, setCariGalat] = useState("");
  const [muatGalat, setMuatGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [selesai, setSelesai] = useState(null);
  const kunci = useIntentKey("bsturun");
  const jalan = useRef(false);

  useEffect(() => {
    if (!open) return undefined;
    let batal = false;
    setKode(""); setRolls(rollAwal); setAlasan(""); setHasil("roll"); setWh(""); setGalat(""); setCariGalat(""); setMuatGalat(""); setSelesai(null);
    Promise.all([daftarJenis(), daftarGudang()]).then(([j, g]) => {
      if (batal) return;
      setJenis(j); setGudang(g); setKarung([{ berat: "", product_id: j[0]?.id || "" }]);
    }).catch((e) => { if (!batal) setMuatGalat(apiErrorText(e, "Daftar jenis BS dan gudang belum bisa dimuat.")); });
    return () => { batal = true; };
  }, [open, entityId]);   // eslint-disable-line react-hooks/exhaustive-deps

  async function tambah() {
    const k = kode.trim();
    if (!k) return;
    setCariGalat("");
    try {
      const d = await cariRoll(k);
      const r = d.roll || {};
      if (!r.id) { setCariGalat("Nomor roll tidak ditemukan."); return; }
      if (rolls.some((x) => x.id === r.id)) { setCariGalat(`Roll ${r.roll_no} sudah ada di daftar.`); return; }
      setRolls((rs) => [...rs, { ...r, product_name: d.product_name || r.product_name || "" }]);
      setKode("");
    } catch (e) { setCariGalat(apiErrorText(e, "Nomor roll tidak ditemukan.")); }
  }

  async function simpan() {
    if (jalan.current) return;
    if (!rolls.length) { setGalat("Pindai atau ketik nomor roll yang mau diturunkan."); return; }
    if (alasan.trim().length < 5) { setGalat(TEKS_ALASAN); return; }
    const body = { roll_ids: rolls.map((r) => r.id), hasil, alasan: alasan.trim() };
    if (hasil === "karung") {
      body.karung = karung.map((k) => ({ berat_kg: angka(k.berat), product_id: k.product_id }));
      if (!body.karung.length || body.karung.some((k) => !(k.berat_kg > 0) || !Number.isFinite(k.berat_kg))) { setGalat(TEKS_BERAT); return; }
      if (body.karung.some((k) => !k.product_id)) { setGalat("Pilih jenis BS untuk setiap karung."); return; }
      if (wh) body.warehouse_id = wh;
    }
    jalan.current = true; setSibuk(true); setGalat("");
    try {
      const h = await kunci.send(body, (k) => turunkanKeBs({ ...body, kunci: k }));
      setSelesai(h); onDone?.(h);
    } catch (e) { setGalat(apiErrorText(e, "Roll belum bisa diturunkan ke BS.")); } finally { jalan.current = false; setSibuk(false); }
  }

  const adaNilai = lihatNilai && rolls.length > 0 && rolls.every((r) => r.unit_cost !== undefined && r.unit_cost !== null);
  const total = rolls.reduce((s, r) => s + Number(r.length_remaining || 0) * Number(r.unit_cost || 0), 0);
  const ubah = (i, patch) => setKarung((ks) => ks.map((k, x) => (x === i ? { ...k, ...patch } : k)));
  const namaJenis = Object.fromEntries(jenis.map((j) => [j.id, j.name]));
  const labelKarung = (selesai?.karung || []).map((k) => ({
    id: k.id, roll_no: k.nomor, length: k.berat_kg, unit: "kg", grade: "BS", bentuk: "karung",
    product_name: namaJenis[k.product_id] || "" }));

  return (
    <FormModal open={open} onClose={onClose} title="Turunkan ke BS" icon={ArrowDownWideNarrow} testId="bs-turun-modal" size="md"
      subtitle="Roll yang mutunya turun dicatat sebagai BS (barang sortir)."
      onSubmit={selesai ? null : simpan} submitLabel="Turunkan ke BS" busy={sibuk} error={galat || muatGalat} submitDisabled={hasil === "karung" && Boolean(muatGalat)}
      footer={selesai ? <button type="button" className="primary-button" onClick={onClose} data-testid="bs-turun-selesai">Selesai</button> : null}>
      {selesai ? (
        <div className="grid gap-2" data-testid="bs-turun-hasil">
          <p className="text-fs-13">{selesai.rolls.length} roll diturunkan ke BS{selesai.karung.length ? `, menjadi ${selesai.karung.length} karung` : ""}.</p>
          {selesai.karung.length > 0 && (
            <ul className="grid gap-1" data-testid="bs-turun-karung">
              {selesai.karung.map((k) => <li key={k.id} className="font-bold">{k.nomor} <span className="font-normal">· {formatQty(k.berat_kg)} kg</span></li>)}
            </ul>)}
          <RollLabelActions rolls={labelKarung} source="stok_bs" testPrefix="bs-turun-label" />
        </div>
      ) : (
        <div className="grid gap-3">
          {rolls.filter((r) => r.opname).map((r) => <p key={r.id} className="notice-bar warning" data-testid={`bs-turun-opname-${r.id}`}><span>Roll {r.roll_no} sedang dihitung di {r.opname}. Bila diturunkan sekarang, rollnya harus dihitung lagi di opname itu.</span></p>)}
          <div className="grid gap-1">
            <label className="grid gap-1 text-fs-12">Nomor roll (pindai atau ketik)
              <span className="flex gap-2">
                <input className="field flex-1" value={kode} data-testid="bs-turun-kode" onChange={(e) => setKode(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); tambah(); } }} />
                <button type="button" className="secondary-button btn-sm" onClick={tambah} data-testid="bs-turun-tambah">Tambah</button>
              </span>
            </label>
            {cariGalat && <p className="text-fs-12 text-kn-danger-text" data-testid="bs-turun-cari-galat">{cariGalat}</p>}
          </div>
          <ul className="grid gap-1" data-testid="bs-turun-daftar">
            {rolls.length === 0 && <li className="text-fs-12 text-kn-text-2">Belum ada roll dipilih.</li>}
            {rolls.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-2 text-fs-13" data-testid={`bs-turun-roll-${r.id}`}>
                <span><b>{r.roll_no}</b> · {r.product_name || "—"} · {formatQty(r.length_remaining)} {r.unit}{r.grade ? ` · Grade ${r.grade}` : ""}</span>
                <button type="button" className="icon-button" aria-label={`Keluarkan ${r.roll_no}`}
                  onClick={() => setRolls((rs) => rs.filter((x) => x.id !== r.id))}><X size={13} /></button>
              </li>))}
          </ul>
          <label className="grid gap-1 text-fs-12">Alasan (wajib)
            <textarea className="field" rows={2} value={alasan} maxLength={1000} data-testid="bs-turun-alasan"
              onChange={(e) => setAlasan(e.target.value)} />
          </label>
          <FilterChips testId="bs-turun-hasil-pilih" ariaLabel="Hasil penurunan" value={hasil} onChange={setHasil} options={HASIL} />
          {hasil === "karung" && (
            <div className="grid gap-2" data-testid="bs-turun-karung-baris">
              <label className="grid gap-1 text-fs-12">Gudang karung (kosong = gudang roll)
                <KNSelect value={wh} onValueChange={setWh} placeholder="Gudang roll" data-testid="bs-turun-gudang"
                  options={[{ value: "", label: "Gudang roll" }, ...gudang.map((w) => ({ value: w.id, label: w.name }))]} />
              </label>
              {karung.map((k, i) => (
                <div key={i} className="grid grid-cols-[110px_1fr_auto] items-end gap-2">
                  <label className="grid gap-1 text-fs-12">Berat (kg)
                    <DecimalInput className="field" value={k.berat} data-testid={`bs-turun-berat-${i}`}
                      onChange={(v) => ubah(i, { berat: v })} />
                  </label>
                  <label className="grid gap-1 text-fs-12">Jenis BS
                    <KNSelect value={k.product_id} onValueChange={(v) => ubah(i, { product_id: v })} data-testid={`bs-turun-jenis-${i}`}
                      options={jenis.map((j) => ({ value: j.id, label: j.name }))} />
                  </label>
                  <button type="button" className="icon-button" aria-label={`Hapus karung ${i + 1}`} disabled={karung.length < 2}
                    onClick={() => setKarung((ks) => ks.filter((_, x) => x !== i))}><Trash2 size={14} /></button>
                </div>))}
              <div>
                <button type="button" className="secondary-button btn-sm" data-testid="bs-turun-tambah-karung"
                  onClick={() => setKarung((ks) => [...ks, { berat: "", product_id: ks[ks.length - 1]?.product_id || jenis[0]?.id || "" }])}>
                  <Plus size={13} aria-hidden="true" /> Tambah karung</button>
              </div>
            </div>)}
          {adaNilai && (
            <p className="rounded-md bg-kn-neutral-soft px-2.5 py-1.5 text-fs-13" data-testid="bs-turun-nilai">
              {hasil === "karung" ? "Nilai yang dibebankan: " : "Nilai yang dibebankan: paling banyak "}<b>{formatCurrency(total)}</b>
              {hasil === "karung" ? " (seluruh nilai roll pindah menjadi beban)." : " (sesuai pengaturan nilai sisa BS)."}
            </p>)}
        </div>
      )}
    </FormModal>
  );
}
