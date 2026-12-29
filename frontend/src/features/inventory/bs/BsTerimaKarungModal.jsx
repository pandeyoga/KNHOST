/**
 * BsTerimaKarungModal (BSK-T9, spec §6.1) — terima karung BS kiloan: dari SPK makloon atau sebagai stok BS lama.
 *
 * Pop-up baku (`FormModal`). Isi: asal (SPK makloon PT ini yang belum dibatalkan, atau stok BS lama), gudang, baris
 * karung (berat kg + jenis; boleh tambah/hapus baris). Simpan = satu `POST /api/bs/karung` dengan `kunci` niat
 * (`useIntentKey`) — klik ganda tidak membuat karung dua kali. Sesudah simpan: nomor karung + tombol cetak label.
 */
import { useEffect, useRef, useState } from "react";
import { Plus, Trash2, Package } from "lucide-react";
import FormModal from "../../../components/FormModal";
import FilterChips from "../../../components/FilterChips";
import KNSelect from "../../../components/KNSelect";
import PemilikBarang, { usePemilikBarang } from "../../../components/PemilikBarang";   // G3-A
import RollLabelActions from "../../../components/RollLabelActions";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { daftarGudang, daftarJenis, daftarSpk, terimaKarung } from "./bsApi";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";

export const TEKS_BERAT = "Isi berat setiap karung (kg, lebih dari 0).";
const SUMBER = [{ key: "makloon", label: "Dari SPK makloon" }, { key: "stok_awal", label: "Stok BS lama" }];
const baris = (product_id = "") => ({ berat: "", product_id });
const angka = (v) => (String(v ?? "").trim() === "" ? NaN : parseDecimal(v));

export default function BsTerimaKarungModal({ open, onClose, entityId = "", onDone }) {
  const [sumber, setSumber] = useState("makloon");
  const [spk, setSpk] = useState([]);
  const [jenis, setJenis] = useState([]);
  const [gudang, setGudang] = useState([]);
  const [mko, setMko] = useState("");
  const [wh, setWh] = useState("");
  const [rows, setRows] = useState([baris()]);
  const [catatan, setCatatan] = useState("");
  const [galat, setGalat] = useState("");
  const [muatGalat, setMuatGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [hasil, setHasil] = useState(null);
  const kunci = useIntentKey("bskrg");
  const pemilik = usePemilikBarang();   // stok awal: PT disebut; dari makloon: PT SPK-nya
  const jalan = useRef(false);

  useEffect(() => {
    if (!open) return undefined;
    let batal = false;
    setSumber("makloon"); setMko(""); setWh(""); setCatatan(""); setGalat(""); setHasil(null); setMuatGalat("");
    Promise.all([daftarJenis(), daftarSpk(entityId), daftarGudang()]).then(([j, s, g]) => {
      if (batal) return;
      setJenis(j); setSpk(s); setGudang(g);
      setRows([baris(j[0]?.id || "")]);
    }).catch((e) => { if (!batal) setMuatGalat(apiErrorText(e, "Daftar SPK, jenis, dan gudang belum bisa dimuat.")); });
    return () => { batal = true; };
  }, [open, entityId]);

  const ubah = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, ...patch } : r)));

  async function simpan() {
    if (jalan.current) return;
    if (sumber === "makloon" && !mko) { setGalat("Pilih SPK makloon asal karung."); return; }
    if (sumber !== "makloon" && pemilik.kurang) { setGalat(pemilik.kurang); return; }
    if (!wh) { setGalat("Pilih gudang tempat karung disimpan."); return; }
    const karung = rows.map((r) => ({ berat_kg: angka(r.berat), product_id: r.product_id }));
    if (!karung.length || karung.some((k) => !(k.berat_kg > 0) || !Number.isFinite(k.berat_kg))) { setGalat(TEKS_BERAT); return; }
    if (karung.some((k) => !k.product_id)) { setGalat("Pilih jenis BS untuk setiap karung."); return; }
    const body = { sumber, warehouse_id: wh, karung };
    if (sumber === "makloon") body.mko_id = mko;
    else if (pemilik.tampil) Object.assign(body, pemilik.isian("entity_id"));
    else if (entityId && entityId !== "all") body.entity_id = entityId;
    if (catatan.trim()) body.catatan = catatan.trim();
    jalan.current = true; setSibuk(true); setGalat("");
    try {
      const h = await kunci.send(body, (k) => terimaKarung({ ...body, kunci: k }));
      setHasil(h); onDone?.(h);
    } catch (e) { setGalat(apiErrorText(e, "Karung belum bisa disimpan.")); } finally { jalan.current = false; setSibuk(false); }
  }

  const namaJenis = Object.fromEntries(jenis.map((j) => [j.id, j.name]));
  const labelRolls = (hasil?.karung || []).map((k) => ({
    id: k.id, roll_no: k.nomor, length: k.berat_kg, unit: "kg", grade: "BS", bentuk: "karung",
    product_name: namaJenis[k.product_id] || "", warehouse_id: wh }));

  return (
    <FormModal open={open} onClose={onClose} title="Terima karung BS" icon={Package} testId="bs-karung-modal" size="md"
      subtitle="Catat BS (barang sortir) kiloan: satu baris = satu karung, nanti diberi label."
      onSubmit={hasil ? null : simpan} submitLabel="Simpan karung" busy={sibuk} error={galat || muatGalat}
      footer={hasil ? (
        <button type="button" className="primary-button" onClick={onClose} data-testid="bs-karung-selesai">Selesai</button>) : null}>
      {hasil ? (
        <div className="grid gap-2" data-testid="bs-karung-hasil">
          <p className="text-fs-13">{hasil.jumlah} karung tersimpan · {formatQty(hasil.total_kg)} kg.</p>
          <ul className="grid gap-1" data-testid="bs-karung-nomor">
            {(hasil.karung || []).map((k) => <li key={k.id} className="font-bold">{k.nomor} <span className="font-normal">· {formatQty(k.berat_kg)} kg</span></li>)}
          </ul>
          <RollLabelActions rolls={labelRolls} source="stok_bs" testPrefix="bs-karung-label" />
        </div>
      ) : (
        <div className="grid gap-3">
          <FilterChips testId="bs-karung-sumber" ariaLabel="Asal karung" value={sumber} onChange={setSumber} options={SUMBER} />
          {sumber === "makloon" && (
            <label className="grid gap-1 text-fs-12">SPK makloon
              <KNSelect value={mko} onValueChange={setMko} searchable placeholder="Pilih SPK…" data-testid="bs-karung-spk"
                options={spk.map((s) => ({ value: s.id, label: `${s.mko_number || "SPK tanpa nomor"}${s.makloon_name ? ` · ${s.makloon_name}` : ""}` }))} />
            </label>)}
          {sumber !== "makloon" && <PemilikBarang pemilik={pemilik} testId="bs-karung-pemilik" className="grid gap-1 text-fs-12" labelClassName="" />}
          <label className="grid gap-1 text-fs-12">Gudang
            <KNSelect value={wh} onValueChange={setWh} placeholder="Pilih gudang…" data-testid="bs-karung-gudang"
              options={gudang.map((w) => ({ value: w.id, label: w.name }))} />
          </label>
          <div className="grid gap-2" data-testid="bs-karung-baris">
            {rows.map((r, i) => (
              <div key={i} className="grid grid-cols-[110px_1fr_auto] items-end gap-2">
                <label className="grid gap-1 text-fs-12">Berat (kg)
                  <DecimalInput className="field" value={r.berat} data-testid={`bs-karung-berat-${i}`}
                    onChange={(v) => ubah(i, { berat: v })} />
                </label>
                <label className="grid gap-1 text-fs-12">Jenis BS
                  <KNSelect value={r.product_id} onValueChange={(v) => ubah(i, { product_id: v })} data-testid={`bs-karung-jenis-${i}`}
                    options={jenis.map((j) => ({ value: j.id, label: j.name }))} />
                </label>
                <button type="button" className="icon-button" aria-label={`Hapus karung ${i + 1}`} disabled={rows.length < 2}
                  data-testid={`bs-karung-hapus-${i}`} onClick={() => setRows((rs) => rs.filter((_, k) => k !== i))}>
                  <Trash2 size={14} /></button>
              </div>))}
            <div>
              <button type="button" className="secondary-button btn-sm" data-testid="bs-karung-tambah"
                onClick={() => setRows((rs) => [...rs, baris(rs[rs.length - 1]?.product_id || jenis[0]?.id || "")])}>
                <Plus size={13} aria-hidden="true" /> Tambah karung</button>
            </div>
          </div>
          <label className="grid gap-1 text-fs-12">Catatan (boleh kosong)
            <input className="field" value={catatan} maxLength={500} data-testid="bs-karung-catatan" onChange={(e) => setCatatan(e.target.value)} />
          </label>
        </div>
      )}
    </FormModal>
  );
}
