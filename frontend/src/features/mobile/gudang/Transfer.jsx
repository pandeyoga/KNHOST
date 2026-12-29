/**
 * Transfer gudang — ajukan, setujui, kirim, terima. Mengirim dan menerima dengan memindai roll satu per satu; kartunya menulis
 * dari mana, ke mana, dan berapa roll yang tersisa. PT mengikuti pemilik rollnya: beda PT dipecah sendiri oleh server.
 */
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, CheckCircle2, Circle, CloudUpload, Plus, Trash2, Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import Button, { IconButton } from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import { JUDUL_TRANSFER_DISETUJUI, JUDUL_TRANSFER_DITOLAK, perluAlasanAturan, setujuiTransfer, tolakTransfer } from "../../wms/transfer/transferDecision";
import KotakPindai from "../pindai/KotakPindai";
import usePindai, { samaKode } from "../pindai/usePindai";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPost } from "../../../utils/moneyRequest";
import PilihGudang, { useGudangKerja } from "./PilihGudang";
import { ChipSaring, KartuKerja, Keadaan, Kemajuan, MuatLagi, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const JALAN = ["dispatched", "partially_received"];
const SIAP = ["approved", "picking", "staging"];
/** `boleh(gudang)` = gudang tugas akun ini: yang mengirim hanya gudang asal, yang menerima hanya gudang tujuan; sisanya "lain". */
export const kelompok = (t, boleh = () => true) => (t.status === "waiting_approval" ? "setuju"
  : SIAP.includes(t.status) ? (boleh(t.source_warehouse_id) ? "kirim" : "lain") : JALAN.includes(t.status) ? (boleh(t.dest_warehouse_id) ? "terima" : "lain") : "selesai");
const nRoll = (t) => (t.items || []).reduce((n, i) => n + ((i.roll_ids || []).length || Number(i.qty_rolls) || 0), 0);

export async function putuskanTransfer(id, setuju, user) {
  const { data: t } = await axios.get(`${API}/transfers/${id}`);
  if (!setuju) { const teks = await tolakTransfer(t, user); if (teks) notifySuccess(JUDUL_TRANSFER_DITOLAK, teks); return Boolean(teks); }
  let alasan = "";
  if (perluAlasanAturan(t)) {
    alasan = await askReason({ title: "Barang ini di luar aturan gudang tujuan", message: "Transfer tetap bisa disetujui dengan alasan.", reasonLabel: "Kenapa disetujui?", confirmLabel: "Lanjut" });
    if (!alasan) return false;
  }
  const teks = await setujuiTransfer(t, user, alasan);
  if (teks) notifySuccess(JUDUL_TRANSFER_DISETUJUI, teks);
  return Boolean(teks);
}

function Ajukan({ awal, onTutup, onJadi }) {
  const kerja = useGudangKerja();
  const [asalId, setAsal] = useState(awal?.warehouse_id || "");
  const [tujuan, setTujuan] = useState("");
  const [rolls, setRolls] = useState(awal ? [awal] : []);
  const [catatan, setCatatan] = useState("");
  const [hasil, setHasil] = useState(null);
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const dari = asalId || kerja.id;
  const tambah = async (kode) => {
    if (rolls.some((r) => samaKode(r.roll_no, kode))) { setHasil({ jenis: "ganda", teks: `${kode} sudah ada di daftar` }); return; }
    setSibuk("pindai");
    try {
      const { data } = await axios.get(`${API}/wms/hp/kartu-roll`, { params: { code: kode, record: false } });
      const r = { ...data.roll, product_name: data.product_name };
      const boleh = (data.tindakan || []).find((t) => t.key === "transfer");
      if (rolls.length && r.warehouse_id !== dari) { setHasil({ jenis: "gagal", teks: `${r.roll_no} ada di ${kerja.nama(r.warehouse_id)}`, rinci: `Transfer ini dari ${kerja.nama(dari)}.` }); return; }
      if (boleh && !boleh.boleh) { setHasil({ jenis: "gagal", teks: `${r.roll_no} tidak bisa dipindah`, rinci: boleh.alasan }); return; }
      if (rolls.some((x) => x.id === r.id)) { setHasil({ jenis: "ganda", teks: `${r.roll_no} sudah ada di daftar` }); return; }
      setAsal(r.warehouse_id); setRolls((x) => [r, ...x]); setHasil({ jenis: "cocok", teks: `${r.roll_no} ditambahkan`, rinci: `${rolls.length + 1} roll` });
    } catch (e) { setHasil({ jenis: "gagal", teks: e.response?.status === 404 ? `${kode} tidak dikenal` : apiErrorText(e, "Belum terbaca.") }); } finally { setSibuk(""); }
  };
  const niat = useIntentKey("trf");
  const simpan = async () => {
    setSibuk("simpan"); setGalat("");
    const per = {}; rolls.forEach((r) => { (per[r.product_id] = per[r.product_id] || []).push(r.id); });
    try {
      const isi = { source_warehouse_id: dari, dest_warehouse_id: tujuan, notes: catatan, items: Object.entries(per).map(([product_id, roll_ids]) => ({ product_id, roll_ids, qty: 0 })) };
      const { data } = await niat.send(isi, (k) => moneyPost(`${API}/transfers`, isi, k));   // satu tekanan = satu transfer
      const pecah = data.pecahan?.length > 1 ? data.pecahan.map((x) => x.code).join(", ") : data.code;
      notifySuccess("Transfer diajukan", `${pecah}. Menunggu disetujui.`); onJadi();
    } catch (e) { setGalat(apiErrorText(e, "Transfer belum bisa diajukan.")); } finally { setSibuk(""); }
  };
  return (
    <Subhalaman judul="Ajukan transfer" onTutup={onTutup} testId="hp-transfer-baru">
      <KotakPindai testId="hp-transfer-pindai" terus onKode={tambah} sibuk={sibuk === "pindai"} hasil={hasil} />
      <div className="m-card space-y-3 p-3">
        {rolls.length ? <Rinci isi={[["Dari", kerja.nama(dari)]]} /> : <PilihGudang label="Dari gudang" nilai={dari} onPilih={(v) => setAsal(v)} gudang={kerja.gudang} testId="hp-transfer-asal" />}
        <PilihGudang label="Ke gudang" nilai={tujuan} onPilih={setTujuan} gudang={kerja.semua} kecuali={dari} testId="hp-transfer-tujuan" />
        <label className="block"><span className="field-label">Catatan (boleh kosong)</span><input className="kn-input-touch" value={catatan} onChange={(e) => setCatatan(e.target.value)} data-testid="hp-transfer-catatan" /></label>
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-transfer-galat" />
      {rolls.length > 0 && <div className="m-card px-3" data-testid="hp-transfer-rolls">{rolls.map((r) => (
        <div key={r.id} className="m-list-row min-h-touch"><span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.roll_no}</span><span className="block kn-hp-support">{r.product_name}</span></span>
          <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.length_remaining)} {r.unit}</span>
          <IconButton icon={Trash2} label={`Keluarkan ${r.roll_no}`} className="btn-touch" onClick={() => setRolls((x) => x.filter((y) => y.id !== r.id))} testId={`hp-transfer-hapus-${r.roll_no}`} /></div>))}</div>}
      <TombolBawah testId="hp-transfer-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" disabled={!rolls.length || !tujuan} sibuk={sibuk === "simpan"} onClick={simpan} testId="hp-transfer-simpan">Ajukan {rolls.length} roll</Button></TombolBawah>
    </Subhalaman>
  );
}

function Rincian({ awal, user, onTutup }) {
  const kerja = useGudangKerja();
  const t = useMuat(`/transfers/${awal.id}`, { topik: LIVE_TOPICS_WMS.transfers });
  const doc = t.data || awal;
  const isi = useMuat(`/transfers/${awal.id}/receipt`, { topik: LIVE_TOPICS_WMS.transfers });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const izin = (a) => can(user?.permissions, "transfer", a);
  const tahap = kelompok(doc, kerja.boleh);
  const dijalan = JALAN.includes(doc.status) || tahap === "selesai";
  const rolls = isi.data?.rolls || [];
  const tiba = (r) => String(r.state).startsWith("received");
  const segarkan = () => { t.muat({ quiet: true }); isi.muat({ quiet: true }); };
  const jalurTerima = `/transfers/${awal.id}/receive`;
  const pindai = usePindai({
    cocokAntre: (it) => (String(it.url).includes(jalurTerima) ? it.data?.lines?.[0]?.code : ""),
    sudah: (kode) => { const r = rolls.find((x) => samaKode(x.roll_no, kode)); return r && tiba(r) ? `${r.roll_no} sudah diterima` : ""; },
    kirim: (kode) => ({ url: `${API}${jalurTerima}`, data: { lines: [{ code: kode }] }, label: `Terima roll ${kode} dari ${doc.code}` }),
    berhasil: (d, kode) => {
      const h = d.results?.[0] || {}; segarkan();
      if (["received", "received_hold", "received_damaged"].includes(h.result)) return { teks: `${h.roll_no || kode} diterima`, rinci: h.result === "received_hold" ? "Ditahan karena aturan gudang." : "" };
      if (/already|duplicate/.test(h.result || "")) return { jenis: "ganda", teks: `${h.roll_no || kode} sudah diterima` };
      return { jenis: "gagal", teks: h.message || `${kode} bukan bagian transfer ini` };
    },
  });
  const jalan = async (kunci, fn) => {
    setSibuk(kunci); setGalat("");
    try { const r = await fn(); segarkan(); return r ?? true; } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); return null; } finally { setSibuk(""); }
  };
  // PP-03 — roll yang naik truk tersimpan di server begitu dipindai: dua petugas mengisi daftar yang sama, dan hanya roll itu yang berangkat.
  const ada = new Set(rolls.map((r) => r.roll_id));
  const dimuat = (doc.muat?.rolls || []).map((x) => x.roll_id).filter((x) => ada.has(x));
  const jalurMuat = `/transfers/${awal.id}/muat`;
  const naik = usePindai({
    cocokAntre: (it) => (String(it.url).includes(jalurMuat) ? it.data?.tambah?.[0] : ""),
    sudah: (kode) => { const r = rolls.find((x) => samaKode(x.roll_no, kode)); return r && dimuat.includes(r.roll_id) ? `${r.roll_no} sudah dimuat` : ""; },
    kirim: (kode) => ({ url: `${API}${jalurMuat}`, data: { tambah: [kode], cara: "pindai" }, label: `Muat roll ${kode} ke ${doc.code}` }),
    berhasil: (d) => {
      segarkan();
      const x = d.ditolak?.[0];
      return x ? { jenis: x.ganda ? "ganda" : "gagal", teks: x.sebab } : { teks: `${d.ditambah?.[0] || "Roll"} dimuat`, rinci: `${d.roll_ids.length} dari ${d.total} roll` };
    },
  });
  const turunkan = (r) => jalan(`turun-${r.roll_id}`, () => axios.post(`${API}${jalurMuat}`, { lepas: [r.roll_id] }));
  const kirim = async () => {
    const sisa = rolls.filter((r) => !dimuat.includes(r.roll_id));
    if (sisa.length && !(await askConfirm({ title: `Kirim ${dimuat.length} roll saja?`, message: `${sisa.length} roll belum dimuat: ${sisa.slice(0, 6).map((r) => r.roll_no).join(", ")}${sisa.length > 6 ? `, dan ${sisa.length - 6} lagi` : ""}. Roll itu tetap di ${doc.source_warehouse_name} dan tidak tertulis di surat jalannya.`, confirmLabel: `Kirim ${dimuat.length} roll` }))) return;
    const urut = ["picking", "staging", "dispatched"];
    const ok = await jalan("kirim", async () => { for (const s of urut.slice(urut.indexOf(doc.status) + 1)) await axios.post(`${API}/transfers/${doc.id}/status`, { status: s, updated_by: user?.name || "", ...(s === "dispatched" ? { roll_ids: dimuat, setuju_kurang: sisa.length > 0 } : {}) }); });
    if (ok) notifySuccess("Transfer dikirim", `${dimuat.length} roll menuju ${doc.dest_warehouse_name}.`);
  };
  const tidakTiba = async (r) => {
    const reason = await askReason({ title: `${r.roll_no} tidak tiba?`, message: "Dicatat supaya gudang asal mencarinya.", reasonLabel: "Keterangan", confirmLabel: "Catat tidak tiba" });
    if (reason) await jalan("lapor", () => axios.post(`${API}/transfers/${doc.id}/exceptions`, { kind: "missing", roll_id: r.roll_id, reason }));
  };
  const nTiba = rolls.filter(tiba).length;
  const terima = tahap === "terima" && izin("update");
  const kirimSiap = tahap === "kirim" && izin("update");
  const tanda = (r) => (tahap === "kirim" ? (dimuat.includes(r.roll_id) ? "sudah" : naik.belumTerkirim(r.roll_no) ? "antre" : "belum") : tiba(r) ? "sudah" : pindai.belumTerkirim(r.roll_no) ? "antre" : "belum");
  return (
    <Subhalaman judul="Transfer" onTutup={onTutup} testId="hp-transfer-rincian">
      {terima && <KotakPindai testId="hp-transfer-terima" terus onKode={pindai.terima} sibuk={pindai.sibuk} hasil={pindai.hasil} />}
      {kirimSiap && <KotakPindai testId="hp-transfer-muat" terus onKode={naik.terima} sibuk={naik.sibuk} hasil={naik.hasil} />}
      <div className="m-card space-y-3 p-3">
        <div className="flex items-center justify-between gap-2"><p className="kn-hp-title">{doc.code}</p><StatusBadge status={doc.status} domain="transfer" /></div>
        <Rinci isi={[["Dari", doc.source_warehouse_name], ["Ke", doc.dest_warehouse_name], ["Barang", (doc.items || []).map((i) => i.product_name).filter(Boolean).join(", ")], ["Catatan", doc.notes]]} />
        {rolls.length > 0 && dijalan && <Kemajuan sudah={nTiba} total={rolls.length} satuan="roll diterima" testId="hp-transfer-kemajuan" />}
        {rolls.length > 0 && tahap === "kirim" && <Kemajuan sudah={dimuat.length} total={rolls.length} satuan="roll dimuat" testId="hp-transfer-kemajuan" />}
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-transfer-galat" />
      {(isi.data?.exceptions || []).filter((x) => x.status !== "resolved").map((x) => <p key={x.id} className="notice-bar warning">{x.roll_no || "Roll"} tidak tiba: {x.reason}</p>)}
      <Keadaan muat={isi} apa="roll transfer" jumlah={rolls.length} kosong="Rollnya belum dipilih." testId="hp-transfer-isi">
        <div className="m-card px-3" data-testid="hp-transfer-daftar">
          {[...rolls].sort((a, b) => (tanda(a) === "sudah") - (tanda(b) === "sudah")).map((r) => { const s = tanda(r); return (
            <div key={r.roll_id} className="m-list-row min-h-touch" data-testid={`hp-transfer-roll-${r.roll_no}`} data-tanda={s}>
              {s === "sudah" ? <CheckCircle2 size={22} className="shrink-0 text-kn-success-text" aria-hidden="true" /> : s === "antre" ? <CloudUpload size={22} className="shrink-0 text-kn-warning-text" aria-hidden="true" /> : <Circle size={22} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
              <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.roll_no}</span><span className="block kn-hp-support">{s === "antre" ? "belum terkirim dari HP ini" : r.product_name}</span></span>
              <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.length)} {r.unit}</span>
              {kirimSiap && s === "sudah" && <Button jenis="teks" className="btn-touch shrink-0 !px-2" sibuk={sibuk === `turun-${r.roll_id}`} onClick={() => turunkan(r)} testId={`hp-transfer-turun-${r.roll_no}`}>Turunkan</Button>}
              {terima && s === "belum" && <Button jenis="teks" className="btn-touch shrink-0 !px-2" onClick={() => tidakTiba(r)} testId={`hp-transfer-hilang-${r.roll_no}`}>Tidak tiba</Button>}
            </div>); })}
        </div>
      </Keadaan>
      {tahap === "setuju" && (izin("approve") || izin("reject")) && (
        <TombolBawah testId="hp-transfer-putus">
          {izin("reject") && <Button jenis="bahaya" className="btn-touch" sibuk={sibuk === "tolak"} onClick={() => jalan("tolak", () => putuskanTransfer(doc.id, false, user))} testId="hp-transfer-tolak">Tolak</Button>}
          {izin("approve") && <Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk === "setuju"} onClick={() => jalan("setuju", () => putuskanTransfer(doc.id, true, user))} testId="hp-transfer-setujui">Setujui</Button>}
        </TombolBawah>
      )}
      {tahap === "lain" && <p className="notice-bar" data-testid="hp-transfer-lain">{JALAN.includes(doc.status) ? `Sedang menuju ${doc.dest_warehouse_name}. Petugas di sana yang menerimanya.` : `Menunggu dikirim dari ${doc.source_warehouse_name}.`}</p>}
      {tahap === "setuju" && !izin("approve") && <p className="notice-bar">Menunggu disetujui Admin Gudang.</p>}
      {kirimSiap && rolls.length > 0 && <TombolBawah testId="hp-transfer-kirim-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Truck} sibuk={sibuk === "kirim"} disabled={!dimuat.length} onClick={kirim} testId="hp-transfer-kirim">{dimuat.length ? `Kirim ${dimuat.length} roll` : "Pindai roll yang naik dulu"}</Button></TombolBawah>}
    </Subhalaman>
  );
}

export default function Transfer({ user, muatan, selesaiMuatan }) {
  // PP-05 (PG-354) — yang belum tuntas dimuat terpisah dari yang selesai, jadi transfer lama yang masih berjalan tidak tersembunyi.
  const daftar = useMuat("/transfers", { params: { kelompok: "aktif" }, bertahap: 500, topik: LIVE_TOPICS_WMS.transfers });
  const tuntas = useMuat("/transfers", { params: { kelompok: "selesai" }, bertahap: 60, topik: LIVE_TOPICS_WMS.transfers });
  const { boleh } = useGudangKerja();
  const [bagian, setBagian] = useState("");
  const [pilih, setPilih] = useState(null);
  const [baru, setBaru] = useState(null);   // { roll? }
  useEffect(() => {
    if (!muatan) return;
    if (muatan.tindakan === "terima_transfer" && muatan.ref?.id) setPilih({ id: muatan.ref.id, code: muatan.ref.nomor });
    else if (muatan.ref?.id) setPilih({ id: muatan.ref.id });
    else if (muatan.roll) setBaru({ roll: muatan.roll });
    selesaiMuatan?.();
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  const n = useMemo(() => { const x = { setuju: 0, kirim: 0, terima: 0, lain: 0 }; daftar.baris.forEach((t) => { x[kelompok(t, boleh)] += 1; }); return x; }, [daftar.baris, boleh]);
  const segarkan = () => { daftar.muat({ quiet: true }); tuntas.muat({ quiet: true }); };
  if (pilih) return <Rincian awal={pilih} user={user} onTutup={() => { setPilih(null); segarkan(); }} />;
  if (baru) return <Ajukan awal={baru.roll} onTutup={() => setBaru(null)} onJadi={() => { setBaru(null); setBagian("setuju"); segarkan(); }} />;
  const aktif = bagian || (n.terima ? "terima" : n.kirim ? "kirim" : n.setuju ? "setuju" : "terima");
  const sumber = aktif === "selesai" ? tuntas : daftar;
  const tampil = aktif === "selesai" ? tuntas.baris : daftar.baris.filter((t) => kelompok(t, boleh) === aktif);
  return (
    <div className="space-y-3" data-testid="hp-transfer">
      <ChipSaring testId="hp-transfer-bagian" nilai={aktif} onPilih={setBagian} pilihan={[{ key: "terima", label: "Harus diterima", n: n.terima }, { key: "kirim", label: "Harus dikirim", n: n.kirim },
        { key: "setuju", label: "Menunggu disetujui", n: n.setuju },
        n.lain > 0 && { key: "lain", label: "Dikerjakan gudang lain", n: n.lain }, { key: "selesai", label: "Selesai", n: tuntas.total }]} />
      <Keadaan muat={sumber} apa="transfer" jumlah={tampil.length} kosong="Tidak ada transfer di sini." testId="hp-transfer-list">
        <div className="space-y-2">{tampil.map((t) => (
          <KartuKerja key={t.id} testId={`hp-transfer-${t.id}`} className={sumber.segar(t.id)} onBuka={() => setPilih(t)} judul={t.code} lencana={<StatusBadge status={t.status} domain="transfer" />} pt={t.entity_id}
            keterangan={[<span key="a" className="flex flex-wrap items-center gap-1">{t.source_warehouse_name}<ArrowRight size={14} aria-label="ke" />{t.dest_warehouse_name}</span>,
              (t.items || []).map((i) => i.product_name).filter(Boolean).slice(0, 2).join(", "),
              `${nRoll(t) ? `${nRoll(t)} roll, ` : ""}${(t.items || []).map((i) => `${formatQty(i.qty)} ${i.unit || ""}`.trim()).slice(0, 2).join(" + ")}`]} />))}</div>
        <MuatLagi muat={sumber} apa="transfer" testId="hp-transfer-lagi" />
      </Keadaan>
      {can(user?.permissions, "transfer", "create") && <TombolBawah testId="hp-transfer-baru-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Plus} onClick={() => setBaru({})} testId="hp-transfer-ajukan">Ajukan transfer</Button></TombolBawah>}
    </div>
  );
}
