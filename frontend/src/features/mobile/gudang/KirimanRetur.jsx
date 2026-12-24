/**
 * KirimanRetur — satu kendaraan membawa banyak roll retur ke Rancamalang: buat kiriman, pindai roll yang dimuat, cetak daftarnya,
 * berangkatkan; di tujuan pindai lagi roll yang tiba.
 */
import { useEffect, useState } from "react";
import { CheckCircle2, Circle, Printer, Trash2, Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import Button, { IconButton } from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import PemilikBarang, { usePemilikBarang } from "../../../components/PemilikBarang";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { printHTML } from "../../../utils/docPrint";
import { notifySuccess } from "../../../utils/feedback";
import { formatDateTime } from "../../../utils/formatters";
import { MANIFEST_STATUS_LABEL } from "../../sales/returns/qc2Labels";
import KotakPindai from "../pindai/KotakPindai";
import usePindai, { samaKode } from "../pindai/usePindai";
import PilihGudang, { useGudangKerja } from "./PilihGudang";
import { ChipSaring, KartuKerja, Keadaan, Kemajuan, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const DASAR = `${API}/sales-returns-manifests`;
const DI_JALAN = ["dispatched", "partially_arrived"];
const NADA = { draft: "neutral", dispatched: "warning", partially_arrived: "warning", arrived: "success", cancelled: "neutral" };
const Lencana = ({ m }) => <StatusBadge status={m.status} tone={NADA[m.status]} label={MANIFEST_STATUS_LABEL[m.status] || "Kiriman"} testId={`hp-kiriman-status-${m.id}`} />;
const asal = (m) => (m.origin?.kind === "gudang" ? m.origin.warehouse_name || "Gudang" : "Dari toko");
const aman = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/** Kertas pendamping barang: roll apa saja yang ada di kendaraan ini. */
export function cetakDaftarKiriman(m) {
  const baris = (m.rolls || []).map((r) => `<li><b>${aman(r.roll_no)}</b><span>${aman(r.return_number)}</span><span>${aman(r.customer_name)}</span><i></i></li>`).join("");
  printHTML(`Daftar kiriman ${m.number}`, `<h1>Daftar kiriman retur ${aman(m.number)}</h1>
    <p>${aman(asal(m))} ke ${aman(m.destination_warehouse_name)}. ${aman([m.mode_label, m.carrier, m.tracking_no, m.driver, m.vehicle].filter(Boolean).join(", "))}</p>
    <p>${(m.rolls || []).length} roll, dicetak ${aman(formatDateTime(new Date().toISOString()))}</p>
    <p>Centang kotaknya saat rollnya tiba.</p><ol>${baris}</ol>
    <style>ol{padding-left:28px}li{padding:6px 0;border-bottom:1px solid silver}li>b,li>span{display:inline-block;width:28%;vertical-align:middle}li>i{display:inline-block;width:14px;height:14px;border:1px solid black;vertical-align:middle}</style>
    <p style="margin-top:32px">Yang mengirim: ____________________ &nbsp;&nbsp; Yang menerima: ____________________</p>`);
}

function Baru({ onTutup, onJadi }) {
  const kerja = useGudangKerja();
  const pemilik = usePemilikBarang();
  const [f, setF] = useState({ kind: "gudang", mode: "own_fleet", dest: "", carrier: "", tracking_no: "", driver: "", vehicle: "" });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const tujuan = kerja.gudang.filter((g) => (g.roles || []).some((r) => ["inspection", "return"].includes(r)));
  useEffect(() => { if (tujuan.length === 1 && !f.dest) setF((x) => ({ ...x, dest: tujuan[0].id })); }, [tujuan.length]);   // eslint-disable-line react-hooks/exhaustive-deps
  const luar = f.mode === "third_party";
  const isian = (k, label) => <label className="block"><span className="field-label">{label}</span>
    <input className="kn-input-touch" value={f[k]} onChange={(e) => setF((x) => ({ ...x, [k]: e.target.value }))} data-testid={`hp-kiriman-${k}`} /></label>;
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const { data } = await axios.post(DASAR, { ...pemilik.isian(), origin: { kind: f.kind, warehouse_id: f.kind === "gudang" ? kerja.id : "", customer_id: "" },
        destination_warehouse_id: f.dest, mode: f.mode, carrier: f.carrier, tracking_no: f.tracking_no, driver: f.driver, vehicle: f.vehicle, note: "" });
      onJadi(data);
    } catch (e) { setGalat(apiErrorText(e, "Kiriman belum tersimpan.")); } finally { setSibuk(false); }
  };
  return (
    <Subhalaman judul="Kiriman baru" onTutup={onTutup} testId="hp-kiriman-baru">
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-kiriman-galat" />
      <ChipSaring testId="hp-kiriman-asal" nilai={f.kind} onPilih={(kind) => setF((x) => ({ ...x, kind }))} pilihan={[{ key: "gudang", label: "Dari gudang" }, { key: "toko", label: "Dari toko pelanggan" }]} />
      {f.kind === "gudang" && <PilihGudang label="Gudang asal" nilai={kerja.id} onPilih={kerja.pilih} gudang={kerja.gudang} kecuali={f.dest} testId="hp-kiriman-gudang" />}
      <PilihGudang label="Tujuan" nilai={f.dest} onPilih={(dest) => setF((x) => ({ ...x, dest }))} gudang={tujuan.length ? tujuan : kerja.gudang} testId="hp-kiriman-tujuan" />
      <PemilikBarang pemilik={pemilik} testId="hp-kiriman-pemilik" selectClassName="kn-input-touch text-left" />
      <ChipSaring testId="hp-kiriman-cara" nilai={f.mode} onPilih={(mode) => setF((x) => ({ ...x, mode }))} pilihan={[{ key: "own_fleet", label: "Kendaraan sendiri" }, { key: "third_party", label: "Ekspedisi" }]} />
      <div className="grid grid-cols-2 gap-2">{luar ? <>{isian("carrier", "Ekspedisi")}{isian("tracking_no", "Nomor resi")}</> : <>{isian("driver", "Sopir")}{isian("vehicle", "Kendaraan")}</>}</div>
      <TombolBawah><Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk} disabled={!f.dest || (f.kind === "gudang" && (!kerja.id || kerja.id === f.dest)) || Boolean(pemilik.kurang)}
        onClick={simpan} testId="hp-kiriman-simpan">Lanjut memindai roll</Button></TombolBawah>
    </Subhalaman>
  );
}

function Rincian({ id, onTutup }) {
  const d = useMuat(`/sales-returns-manifests/${id}`, { topik: ["sales-returns-manifests"] });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const m = d.data;
  const rolls = m?.rolls || [];
  const draf = m?.status === "draft"; const jalan_ = DI_JALAN.includes(m?.status);
  const pindai = usePindai({
    cocokAntre: (it) => (String(it.url).startsWith(`${DASAR}/${id}/`) ? it.data?.codes?.[0] : ""),
    sudah: (kode) => { const r = rolls.find((x) => samaKode(x.roll_no, kode)); return r && (draf || r.arrived_at) ? `${kode} sudah ${draf ? "dimuat" : "tiba"}` : ""; },
    kirim: (kode) => (draf ? { url: `${DASAR}/${id}/rolls`, data: { codes: [kode] }, label: `Muat ${kode} ke ${m.number}` }
      : { url: `${DASAR}/${id}/receive`, data: { codes: [kode], warehouse_id: m.destination_warehouse_id }, label: `${kode} tiba dari ${m.number}` }),
    berhasil: (_d, kode) => { d.muat({ quiet: true }); return { teks: `${kode} ${draf ? "masuk kiriman" : "sudah tiba"}` }; },
  });
  const jalan = async (nama, fn, kalimat) => {
    setSibuk(nama); setGalat("");
    try { await fn(); if (kalimat) notifySuccess(kalimat); await d.muat({ quiet: true }); } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); } finally { setSibuk(""); }
  };
  const berangkat = async () => {
    if (await askConfirm({ title: `Berangkatkan ${rolls.length} roll?`, message: `Tujuan ${m.destination_warehouse_name}. Sesudah berangkat, roll tidak bisa ditambah lagi.`, confirmLabel: "Berangkatkan" })) {
      jalan("berangkat", () => axios.post(`${DASAR}/${id}/dispatch`, { carrier: m.carrier || "", tracking_no: m.tracking_no || "", driver: m.driver || "", vehicle: m.vehicle || "" }), `${m.number} berangkat`);
    }
  };
  const batal = async () => {
    const reason = await askReason({ title: `Batalkan ${m.number}?`, danger: true, reasonLabel: "Kenapa dibatalkan?", confirmLabel: "Batalkan kiriman" });
    if (reason) jalan("batal", () => axios.post(`${DASAR}/${id}/cancel`, { reason }), "Kiriman dibatalkan");
  };
  const tiba = rolls.filter((r) => r.arrived_at).length;
  return (
    <Subhalaman judul="Kiriman retur" onTutup={onTutup} testId="hp-kiriman-rinci">
      {(draf || jalan_) && <KotakPindai testId="hp-kiriman-pindai" terus onKode={pindai.terima} sibuk={pindai.sibuk} hasil={pindai.hasil} label={draf ? "Pindai roll yang dimuat" : "Pindai roll yang tiba"} />}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-kiriman-rinci-galat" />
      <Keadaan muat={d} apa="kiriman" testId="hp-kiriman-isi">
        {m && (
          <>
            <KartuKerja judul={`${asal(m)} ke ${m.destination_warehouse_name}`} pt={m.entity_id} lencana={<Lencana m={m} />}>
              <Rinci isi={[["Kiriman", m.number], ["Cara", m.mode_label], ["Ekspedisi", [m.carrier, m.tracking_no].filter(Boolean).join(", ")], ["Sopir", [m.driver, m.vehicle].filter(Boolean).join(", ")]]} />
              {!draf && <div className="mt-2"><Kemajuan sudah={tiba} total={rolls.length} satuan="roll tiba" /></div>}
            </KartuKerja>
            <div className="m-card px-3" data-testid="hp-kiriman-rolls">
              {!rolls.length && <p className="py-4 text-center kn-hp-support">Belum ada roll. Pindai roll yang dimuat.</p>}
              {rolls.map((r) => (
                <div key={r.roll_id} className="m-list-row min-h-touch" data-testid={`hp-kiriman-roll-${r.roll_no}`}>
                  {!draf && (r.arrived_at ? <CheckCircle2 size={22} className="shrink-0 text-kn-success-text" aria-label="Sudah tiba" /> : <Circle size={22} className="shrink-0 text-kn-text-2" aria-label="Belum tiba" />)}
                  <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.roll_no}</span><span className="block kn-hp-support">{[r.customer_name, r.return_number].filter(Boolean).join(" · ")}</span></span>
                  {draf && <IconButton icon={Trash2} label={`Turunkan ${r.roll_no}`} onClick={() => jalan("lepas", () => axios.delete(`${DASAR}/${id}/rolls/${r.roll_id}`))} testId={`hp-kiriman-lepas-${r.roll_no}`} />}
                </div>))}
            </div>
            {rolls.length > 0 && <Button className="btn-touch w-full" icon={Printer} onClick={() => cetakDaftarKiriman(m)} testId="hp-kiriman-cetak">Cetak daftar kiriman</Button>}
            {draf && <Button jenis="teks" className="btn-touch w-full" sibuk={sibuk === "batal"} onClick={batal} testId="hp-kiriman-batal">Batalkan kiriman</Button>}
            {draf && rolls.length > 0 && <TombolBawah><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Truck} sibuk={sibuk === "berangkat"} onClick={berangkat} testId="hp-kiriman-berangkat">Berangkatkan {rolls.length} roll</Button></TombolBawah>}
          </>
        )}
      </Keadaan>
    </Subhalaman>
  );
}

export default function KirimanRetur({ muatan, selesaiMuatan }) {
  const daftar = useMuat("/sales-returns-manifests", { topik: ["sales-returns-manifests"] });
  const [bagian, setBagian] = useState("draf");
  const [pilih, setPilih] = useState("");
  const [baru, setBaru] = useState(false);
  useEffect(() => { if (muatan?.ref?.id) { setPilih(muatan.ref.id); selesaiMuatan?.(); } }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (baru) return <Baru onTutup={() => setBaru(false)} onJadi={(m) => { setBaru(false); setPilih(m.id); daftar.muat({ quiet: true }); }} />;
  if (pilih) return <Rincian id={pilih} onTutup={() => { setPilih(""); daftar.muat({ quiet: true }); }} />;
  const isi = { draf: daftar.baris.filter((m) => m.status === "draft"), jalan: daftar.baris.filter((m) => DI_JALAN.includes(m.status)), selesai: daftar.baris.filter((m) => ["arrived", "cancelled"].includes(m.status)) };
  return (
    <div className="space-y-3" data-testid="hp-kiriman-retur">
      <ChipSaring testId="hp-kiriman-bagian" nilai={bagian} onPilih={setBagian} pilihan={[{ key: "draf", label: "Sedang dimuat", n: isi.draf.length },
        { key: "jalan", label: "Di jalan", n: isi.jalan.length }, { key: "selesai", label: "Sudah tiba" }]} />
      <Keadaan muat={daftar} apa="kiriman retur" jumlah={isi[bagian].length} kosong={{ draf: "Tidak ada kiriman yang sedang dimuat.", jalan: "Tidak ada kiriman di jalan.", selesai: "Belum ada kiriman yang tiba." }[bagian]} testId="hp-kiriman">
        <div className="space-y-2" data-testid="hp-kiriman-daftar">
          {isi[bagian].map((m) => <KartuKerja key={m.id} testId={`hp-kiriman-${m.id}`} judul={`${asal(m)} ke ${m.destination_warehouse_name}`} pt={m.entity_id} onBuka={() => setPilih(m.id)}
            lencana={<Lencana m={m} />} keterangan={[`${(m.rolls || []).length} roll · ${m.number}`, [m.driver, m.vehicle, m.carrier, m.tracking_no].filter(Boolean).join(", ")]} />)}
        </div>
      </Keadaan>
      <TombolBawah testId="hp-kiriman-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Truck} onClick={() => setBaru(true)} testId="hp-kiriman-tambah">Kiriman baru</Button></TombolBawah>
    </div>
  );
}
