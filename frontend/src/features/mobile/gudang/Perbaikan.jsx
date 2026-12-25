/** Perbaikan — roll yang diperbaiki atau dicelup ulang di luar: Kirim saat berangkat, Terima kembali saat pulang. */
import { useEffect, useState } from "react";
import { PackageCheck, Plus, Send } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { gradeAwal, PILIHAN_GRADE_TETAP } from "../../wms/repair/RepairOrderDetail";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import RepairCreateModal from "../../wms/repair/RepairCreateModal";
import KotakPindai from "../pindai/KotakPindai";
import { samaKode } from "../pindai/usePindai";
import { ChipSaring, KartuKerja, Keadaan, Subhalaman, TombolBawah, cocokCari, useMuat } from "./bagian";

const NADA = { draft: "neutral", sent: "warning", returning: "warning", done: "success", cancelled: "neutral" };
const jumlah = (r) => { const l = r.lines || []; return `${l.length} roll, ${formatQty(l.reduce((s, x) => s + Number(x.qty_sent || 0), 0))} ${l[0]?.unit || ""}`; };

/** Hasil per roll: berapa yang kembali dan mutunya. Selisihnya dicatat server sebagai susut. */
function TerimaHasil({ doc, onTutup, onJadi }) {
  const { options } = useDomainEnums();
  const [isi, setIsi] = useState(() => Object.fromEntries(doc.lines.map((l) => [l.roll_id, { qty: String(l.qty_sent).replace(".", ","), grade: gradeAwal(l), lot: "", ada: false }])));
  const [hasil, setHasil] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const ubah = (id, p) => setIsi((x) => ({ ...x, [id]: { ...x[id], ...p } }));
  const baca = (kode) => {
    const l = doc.lines.find((x) => samaKode(x.roll_no, kode));
    if (!l) { setHasil({ jenis: "gagal", teks: `${kode} bukan roll perbaikan ini` }); return; }
    if (isi[l.roll_id].ada) { setHasil({ jenis: "ganda", teks: `${l.roll_no} sudah dipindai` }); return; }
    ubah(l.roll_id, { ada: true }); setHasil({ jenis: "cocok", teks: `${l.roll_no} kembali` });
  };
  const dipindai = doc.lines.filter((l) => isi[l.roll_id].ada).length;
  const simpan = async () => {
    if (dipindai < doc.lines.length && !(await askConfirm({ title: "Belum semua roll dipindai", message: `${doc.lines.length - dipindai} roll belum dipindai. Tetap simpan sebagai sudah kembali?`, confirmLabel: "Tetap simpan" }))) return;
    setSibuk(true); setGalat("");
    try {
      await axios.post(`${API}/repair-orders/${doc.id}/receive`, { lines: doc.lines.map((l) => ({ roll_id: l.roll_id, qty_out: parseDecimal(isi[l.roll_id].qty) || 0, grade: isi[l.roll_id].grade, dye_lot: isi[l.roll_id].lot })) });
      notifySuccess(`${doc.lines.length} roll kembali ke stok`); onJadi();
    } catch (e) { setGalat(apiErrorText(e, "Belum tersimpan.")); } finally { setSibuk(false); }
  };
  return (
    <Subhalaman judul="Terima kembali" onTutup={onTutup} testId="hp-perbaikan-terima">
      <KotakPindai testId="hp-perbaikan-pindai" terus onKode={baca} hasil={hasil} />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-perbaikan-terima-galat" />
      {doc.lines.map((l) => (
        <div key={l.roll_id} className="m-card space-y-2 p-3" data-testid={`hp-perbaikan-roll-${l.roll_no}`}>
          <p className="flex items-center justify-between gap-2"><span className="kn-hp-title">{l.roll_no}</span>{isi[l.roll_id].ada && <StatusBadge tone="success" icon="check" label="Dipindai" />}</p>
          <p className="kn-hp-support">{l.product_name}. Dikirim {formatQty(l.qty_sent)} {l.unit}</p>
          <div className="grid grid-cols-2 gap-2">
            <label><span className="field-label">Kembali ({l.unit})</span><DecimalInput className="kn-input-touch" value={isi[l.roll_id].qty} onChange={(qty) => ubah(l.roll_id, { qty })} data-testid={`hp-perbaikan-qty-${l.roll_no}`} /></label>
            <label><span className="field-label">Grade</span><KNSelect className="kn-input-touch text-left" value={isi[l.roll_id].grade} onValueChange={(grade) => ubah(l.roll_id, { grade })} options={options("grade")} placeholder={PILIHAN_GRADE_TETAP} data-testid={`hp-perbaikan-grade-${l.roll_no}`} /></label>
            {doc.kind === "celup_ulang" && <label className="col-span-2"><span className="field-label">Lot celup baru</span><input className="kn-input-touch" value={isi[l.roll_id].lot} onChange={(e) => ubah(l.roll_id, { lot: e.target.value })} data-testid={`hp-perbaikan-lot-${l.roll_no}`} /></label>}
          </div>
        </div>))}
      <TombolBawah><Button jenis="utama" className="btn-touch btn-primary-cta" icon={PackageCheck} sibuk={sibuk} onClick={simpan} testId="hp-perbaikan-simpan">Terima {doc.lines.length} roll</Button></TombolBawah>
    </Subhalaman>
  );
}

export default function Perbaikan({ user, muatan, selesaiMuatan }) {
  const daftar = useMuat("/repair-orders", { topik: ["repair-orders"] });
  const [bagian, setBagian] = useState("");
  const [q, setQ] = useState("");
  const [terima, setTerima] = useState(null);
  const [buat, setBuat] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const izin = (a) => can(user?.permissions, "repair_order", a);
  useEffect(() => {
    if (!muatan) return;
    const { roll } = muatan;
    if (roll && izin("create")) setBuat({ rolls: [{ ...roll, sku: roll.sku || "", product_name: roll.product_name || "" }] });
    else if (roll) setGalat("Perbaikan baru dibuat Admin Gudang.");
    selesaiMuatan?.();
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (terima) return <TerimaHasil doc={terima} onTutup={() => setTerima(null)} onJadi={() => { setTerima(null); daftar.muat({ quiet: true }); }} />;
  const isi = { kirim: daftar.baris.filter((r) => r.status === "draft"), luar: daftar.baris.filter((r) => ["sent", "returning"].includes(r.status)), selesai: daftar.baris.filter((r) => ["done", "cancelled"].includes(r.status)) };
  const aktif = bagian || (isi.kirim.length ? "kirim" : "luar");
  const tampil = (q.trim() ? daftar.baris : isi[aktif]).filter((r) => cocokCari(q, r.number, r.partner_name, ...(r.lines || []).map((l) => `${l.roll_no} ${l.product_name}`)));
  const jalan = async (r, jalur, kalimat) => {
    setSibuk(r.id); setGalat("");
    try { await axios.post(`${API}/repair-orders/${r.id}/${jalur}`, {}); notifySuccess(kalimat); await daftar.muat({ quiet: true }); } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); } finally { setSibuk(""); }
  };
  const kirim = async (r) => { if (await askConfirm({ title: `Kirim ${jumlah(r)}?`, message: `Ke ${r.partner_name}. Roll keluar dari stok jual sampai kembali.`, confirmLabel: "Kirim" })) jalan(r, "send", `${r.number} dikirim`); };
  const aksi = (r) => {
    if (r.status === "draft" && izin("send")) return <Button jenis="utama" className="btn-touch" icon={Send} sibuk={sibuk === r.id} onClick={() => kirim(r)} testId={`hp-perbaikan-kirim-${r.id}`}>Kirim</Button>;
    if (r.status === "sent" && izin("receive")) return <Button jenis="utama" className="btn-touch" icon={PackageCheck} onClick={() => setTerima(r)} testId={`hp-perbaikan-terima-${r.id}`}>Terima kembali</Button>;
    if (r.status === "returning" && izin("receive")) return <Button jenis="utama" className="btn-touch" icon={PackageCheck} sibuk={sibuk === r.id} onClick={() => jalan(r, "receive-back", "Roll kembali ke stok")} testId={`hp-perbaikan-terima-${r.id}`}>Terima kembali</Button>;
    return null;
  };
  return (
    <div className="space-y-3" data-testid="hp-perbaikan">
      <SearchInput value={q} onChange={setQ} placeholder="Cari tempat perbaikan atau nomor roll" ariaLabel="Cari perbaikan" testId="hp-perbaikan-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-perbaikan-bagian" nilai={q.trim() ? "" : aktif} onPilih={(k) => { setQ(""); setBagian(k); }} pilihan={[
        { key: "kirim", label: "Harus dikirim", n: isi.kirim.length }, { key: "luar", label: "Sedang di luar", n: isi.luar.length }, { key: "selesai", label: "Selesai" }]} />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-perbaikan-galat" />
      <Keadaan muat={daftar} apa="perbaikan" jumlah={tampil.length} saring={Boolean(q.trim())} onReset={() => setQ("")} kosong="Tidak ada perbaikan di bagian ini." testId="hp-perbaikan-daftar">
        <div className="space-y-2">
          {tampil.map((r) => <KartuKerja key={r.id} testId={`hp-perbaikan-${r.id}`} className={daftar.segar(r.id)} judul={r.partner_name || "Tempat perbaikan"} pt={r.entity_id}
            lencana={<StatusBadge status={r.status} tone={NADA[r.status]} label={r.status_label} />} aksi={aksi(r)}
            keterangan={[`${r.kind_label}: ${jumlah(r)}`, (r.lines || []).map((l) => l.roll_no).slice(0, 4).join(", "), r.number]} />)}
        </div>
      </Keadaan>
      {izin("create") && <TombolBawah testId="hp-perbaikan-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Plus} onClick={() => setBuat({})} testId="hp-perbaikan-tambah">Perbaikan baru</Button></TombolBawah>}
      {buat && <RepairCreateModal preset={buat} onClose={() => setBuat(null)} onCreated={(r) => { setBuat(null); notifySuccess(`${r.number} dibuat`); daftar.muat({ quiet: true }); }} />}
    </div>
  );
}
