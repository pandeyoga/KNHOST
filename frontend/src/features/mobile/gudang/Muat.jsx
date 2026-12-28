/**
 * Muat — barang satu kiriman yang sudah diambil di satu gudang: periksa rollnya, cek saat naik truk, lalu berangkatkan.
 * Satu kali berangkat = satu nomor surat jalan. Syarat berangkatnya (bayar, mutu, label, cek muat) dinilai server.
 */
import { useState } from "react";
import { CheckCircle2, Circle, ScanLine, Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { offlinePost } from "../../../utils/offlineQueue";
import SuratJalanMuatanList from "../../logistics/SuratJalanMuatanList";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import { kirimanTugas, rincianKirim } from "../../wms/SaringanKerja";
import { TandaQcRoll } from "../../../components/QcStatusBadge";
import { TahanKirimNote } from "../../wms/outbound/TahanKirim";   // C5
import RollDitolak, { TandaDitolak } from "../../wms/RollDitolak";
import KotakPindai from "../pindai/KotakPindai";
import { samaKode } from "../pindai/usePindai";
import { tandaPindai } from "../pindai/tanda";
import { Judul, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const jumlah = (t) => (Number(t.picked_qty) || 0) - (Number(t.shipped_qty) || 0);

/** Kalimat hasil cek muat terakhir → `{ baik, teks }`. `susulan` = nomor roll yang diambil sesudah cek atau izinnya. */
export function kalimatCek(h, simulasi = false, susulan = []) {
  if (!h) return null;
  if (["clean", "override", "simulated"].includes(h.result) && susulan.length) {
    return { baik: false, teks: `${susulan.length} roll diambil sesudah cek muat dan izinnya: ${susulan.slice(0, 5).join(", ")}${susulan.length > 5 ? `, dan ${susulan.length - 5} lagi` : ""}. Cek muat lagi, atau minta izin baru.` };
  }
  const n = (k) => h[k]?.length || 0;
  if (h.result === "clean") return { baik: true, teks: `Cek muat cocok: ${h.manifest?.length || h.expected || 0} roll.` };
  if (h.result === "override") return { baik: true, teks: `Boleh berangkat tanpa cek muat, disetujui ${h.by || "atasan"}: ${h.reason || ""}` };
  if (h.result === "simulated" && simulasi && !n("missing") && !n("extra") && !n("untagged_unresolved")) return { baik: true, teks: "Cek muat cocok (mode latihan)." };
  if (h.result === "simulated") return { baik: false, teks: "Cek muat ini hanya latihan, belum bisa dipakai berangkat." };
  if (h.result === "manual_unverified") return { baik: false, teks: "Rollnya baru dicatat dengan tangan. Pindai dengan alat pembaca label, atau minta persetujuan atasan." };
  return { baik: false, teks: [n("missing") && `${n("missing")} roll belum terbaca`, n("extra") && `${n("extra")} roll bukan milik pesanan ini`, n("untagged_unresolved") && `${n("untagged_unresolved")} roll tanpa label RFID`]
    .filter(Boolean).join(", ") || "Cek muat belum cocok." };
}

/** Penolakan berangkat karena cek muat atau label: kalimat server untuk kantor diganti kalimat gudang. Sebab lain (bayar, mutu) apa adanya. */
export function kalimatDitolak(teks, d = {}) {
  if (!/Loading Check|bertag/i.test(teks)) return teks;
  const n = (d.untagged_rolls || []).length;
  if (d.last_result) return `Belum boleh berangkat. ${kalimatCek(d.last_result, d.rfid_simulation, d.roll_susulan).teks}`;
  return n ? `Belum boleh berangkat. ${n} roll belum bertag: cetak labelnya, atau minta Admin Gudang mengecek muatannya.` : "Belum boleh berangkat. Cek dulu roll yang naik ke truk.";
}

export default function Muat({ muatan, user, buka, onTutup, onBerubah }) {
  const t = muatan.tugas[0];
  const gudang = t.warehouse_id;
  const dasar = `/outbound/so/${t.order_id}/loading-check`;
  const lingkup = { warehouse_id: gudang, ...(kirimanTugas(t) ? { rencana_id: kirimanTugas(t) } : {}) };   // satu kiriman, bukan seluruh pesanan
  const cek = useMuat(dasar, { params: lingkup, topik: LIVE_TOPICS_WMS.loadingCheck });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const [hasil, setHasil] = useState(null);
  const [alasan, setAlasan] = useState("");
  const [sj, setSj] = useState(null);   // { shipment_no, shipments, lines } sesudah berangkat
  const d = cek.data || {};
  const sesi = d.open_session;
  const izin = (a) => can(user?.permissions, "wms", a);
  const jalan = async (kunci, fn, kalimat = "Belum berhasil. Coba lagi.") => {
    setSibuk(kunci); setGalat("");
    try { const r = await fn(); await cek.muat({ quiet: true }); return r; } catch (e) { setGalat(kalimatDitolak(apiErrorText(e, kalimat), cek.data || {})); return null; } finally { setSibuk(""); }
  };
  const mulai = () => { setHasil(null); return jalan("cek", () => axios.post(`${API}${dasar}/start`, null, { params: lingkup })); };
  const terbaca = new Set([...(sesi?.scanned_epcs || [])]);
  const beres = new Set(sesi?.untagged_resolved || []);
  const barisCek = !sesi ? [] : [...(sesi.expected || []).map((e) => ({ id: e.epc, roll_no: e.roll_no, epc: e.epc, ada: terbaca.has(e.epc) })),
    ...(sesi.untagged || []).map((u) => ({ id: u.roll_id, roll_no: u.roll_no, tanpa: true, ada: beres.has(u.roll_id) }))];
  const kabar = (jenis, teks, rinci) => { tandaPindai(jenis === "cocok"); setHasil({ jenis, teks, rinci }); };
  const pindaiMuat = async (kode) => {
    const b = barisCek.find((x) => samaKode(x.roll_no, kode) || samaKode(x.epc, kode));
    if (!b) { kabar("gagal", `${kode} bukan milik pesanan ini`, "Turunkan dari truk."); return; }
    if (b.ada) { kabar("ganda", `${b.roll_no} sudah dicek`); return; }
    // Roll berlabel RFID: bukti cek muatnya dari alat pembaca label, bukan dari kamera HP. HP hanya memastikan rollnya benar.
    if (!b.tanpa) { kabar("cocok", `${b.roll_no} milik pesanan ini`, "Tanda ceknya terisi saat dibaca alat pembaca label."); return; }
    if (!izin("untagged_override")) { kabar("gagal", `${b.roll_no} belum bertag`, "Cetak labelnya dulu, atau minta Admin Gudang."); return; }
    let sebab = alasan;
    if (!sebab) {
      sebab = await askReason({ title: "Roll ini belum bertag", message: "Roll boleh dimuat dengan alasan. Alasan ini dipakai untuk roll berikutnya juga.", reasonLabel: "Kenapa dimuat tanpa label RFID?", confirmLabel: "Muat" });
      if (!sebab) return;
      setAlasan(sebab);
    }
    setSibuk("pindai"); setGalat("");
    try {
      await axios.post(`${API}/outbound/loading-check/${sesi.id}/scan-label`, { code: b.roll_no, reason: sebab });
      kabar("cocok", `${b.roll_no} dicek`);
      await cek.muat({ quiet: true });
    } catch (e) { kabar("gagal", apiErrorText(e, "Belum tercatat."), b.roll_no); } finally { setSibuk(""); }
  };
  const selesaiCek = async () => {
    const kurang = barisCek.filter((b) => !b.ada).length;
    if (kurang && !(await askConfirm({ title: `${kurang} roll belum dicek`, message: "Bila diselesaikan sekarang, muatan ini belum boleh berangkat.", confirmLabel: "Selesaikan" }))) return;
    await jalan("selesai", () => axios.post(`${API}/outbound/loading-check/${sesi.id}/complete`)); setHasil(null);
  };
  const batalCek = async () => {
    const reason = await askReason({ title: "Batalkan cek muat?", reasonLabel: "Kenapa dibatalkan?", confirmLabel: "Batalkan cek" });
    if (reason) await jalan("batal", () => axios.post(`${API}/outbound/loading-check/${sesi.id}/cancel`, { reason }));
  };
  const setujui = async () => {
    const roll = d.rolls || [];
    const reason = await askReason({ title: "Berangkat tanpa cek muat?", message: `Persetujuan ini hanya untuk ${roll.length} roll: ${roll.map((r) => r.roll_no).join(", ")}. Roll yang diambil sesudah ini perlu persetujuan baru.`, reasonLabel: "Kenapa?", confirmLabel: "Setujui" });
    if (reason) await jalan("setuju", () => axios.post(`${API}${dasar}/override`, { reason, ...lingkup, roll_ids: roll.map((r) => r.id) }));
  };
  const berangkat = async () => {
    if (!(await askConfirm({ title: "Berangkatkan muatan ini?", message: `${muatan.tugas.map((x) => `${formatQty(jumlah(x))} ${x.unit || ""} ${x.product_name}`).join(", ")}. Surat jalan langsung dibuat.`, confirmLabel: "Berangkatkan" }))) return;
    const r = await jalan("berangkat", () => offlinePost(`${API}/outbound/so/${t.order_id}/dispatch-batch`, null, { params: lingkup, label: `Berangkatkan ${t.order_number || "muatan"}` }));
    if (!r) return;
    if (r.queued) { notifySuccess("Tersimpan di HP", "Surat jalan dibuat begitu sinyal kembali."); onTutup(); return; }
    setSj(r.data); onBerubah?.();
  };

  if (sj) {
    return (
      <Subhalaman judul="Muatan berangkat" onTutup={onTutup} testId="hp-muat-selesai">
        <div className="m-card space-y-2 p-4 text-center"><CheckCircle2 size={40} className="mx-auto text-kn-success-text" aria-hidden="true" />
          <p className="kn-hp-title" data-testid="hp-muat-sj">Surat jalan {sj.shipment_no}</p><p className="kn-hp-support">{formatQty(sj.qty)} {sj.unit} untuk {t.customer_name || t.order_number}</p></div>
        <SuratJalanMuatanList orderId={t.order_id} warehouseId={gudang} currentUser={user} testId="hp-muat-cetak" />
        {can(user?.permissions, "logistics", "manage") && <Button jenis="utama" className="btn-touch btn-primary-cta w-full" icon={Truck} onClick={() => buka("pengiriman", { shipment_id: sj.shipments?.[0]?.id })} testId="hp-muat-pengiriman">Buat pengiriman</Button>}
        <Button className="btn-touch w-full" onClick={onTutup} testId="hp-muat-kembali">Kembali ke daftar</Button>
      </Subhalaman>
    );
  }
  const terakhir = kalimatCek(d.last_result, d.rfid_simulation, d.roll_susulan);
  const belumTag = d.untagged_rolls || [];
  const nAda = barisCek.filter((b) => b.ada).length;
  const ditolak = d.ditolak || [];
  const tertahan = ditolak.filter((x) => !x.izin).length;
  const qcSebab = d.qc?.sebab || "";                       // GQ-1 — QC yang diminta sales belum selesai
  const rollQc = qcSebab ? (d.rolls || []).filter((r) => d.qc.per?.[r.id]) : [];
  return (
    <Subhalaman judul="Muat ke truk" onTutup={onTutup} testId="hp-muat">
      {sesi && <KotakPindai testId="hp-muat-pindai" terus onKode={pindaiMuat} sibuk={sibuk === "pindai"} hasil={hasil} />}
      <div className="m-card space-y-3 p-3">
        <p className="kn-hp-title">{t.customer_name || t.order_number}</p>
        <Rinci isi={[["Pesanan", t.customer_name && t.order_number], ["Gudang", t.warehouse_name], ...rincianKirim(t)]} />
        <div className="space-y-1 border-t border-kn-divider pt-2">
          {muatan.tugas.map((x) => <p key={x.id} className="flex justify-between gap-2 kn-hp-info"><span className="min-w-0 break-words">{x.product_name}</span><b className="shrink-0 tabular-nums">{formatQty(jumlah(x))} {x.unit}</b></p>)}
        </div>
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-muat-galat" />
      <TahanKirimNote task={t} testId="hp-muat-tahan" />
      {qcSebab && (
        <section className="space-y-2" data-testid="hp-muat-qc">
          <p className="notice-bar warning"><span>{qcSebab} Barang bisa dimuat begitu petugas QC mengirim hasilnya.</span></p>
          {rollQc.length > 0 && <div className="m-card px-3">{rollQc.map((r) => (
            <div key={r.id} className="m-list-row min-h-touch"><span className="flex-1 kn-hp-info">{r.roll_no}</span><TandaQcRoll qc={d.qc.per[r.id]} testId={`hp-muat-qc-${r.roll_no}`} /></div>))}</div>}
        </section>)}
      <RollDitolak hp rolls={ditolak} orderId={t.order_id} onBerubah={async () => { await cek.muat({ quiet: true }); onBerubah?.(); }} testId="hp-muat-ditolak" />
      {sesi ? (
        <section className="m-card px-3" data-testid="hp-muat-cek">
          <Judul><span className="block pt-3">{nAda} dari {barisCek.length} roll sudah dicek</span></Judul>
          {barisCek.map((b) => (
            <div key={b.id} className="m-list-row min-h-touch" data-testid={`hp-muat-roll-${b.roll_no}`} data-ada={b.ada}>
              {b.ada ? <CheckCircle2 size={22} className="shrink-0 text-kn-success-text" aria-hidden="true" /> : <Circle size={22} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
              <span className="flex-1 kn-hp-info">{b.roll_no}</span><TandaDitolak ditolak={ditolak.find((x) => x.roll_no === b.roll_no)} testId={`hp-muat-tanda-${b.roll_no}`} />{b.tanpa && <span className="kn-hp-tag">Belum bertag</span>}
            </div>))}
          <div className="flex gap-2 py-3"><Button className="btn-touch flex-1" sibuk={sibuk === "batal"} onClick={batalCek} testId="hp-muat-cek-batal">Batalkan cek</Button></div>
        </section>
      ) : (
        <section className="m-card space-y-3 p-3" data-testid="hp-muat-siap">
          {terakhir && <p className={`notice-bar ${terakhir.baik ? "success" : "warning"}`} data-testid="hp-muat-hasil">{terakhir.teks}</p>}
          {d.gate_out_reason && <p className="notice-bar warning">Alat baca di pintu sedang tidak jalan. Cek muat wajib dipakai.</p>}
          {belumTag.length > 0 && !terakhir?.baik && <p className="kn-hp-info" data-testid="hp-muat-belum-tag">{belumTag.length} roll belum bertag: {belumTag.slice(0, 5).join(", ")}{belumTag.length > 5 ? `, dan ${belumTag.length - 5} lagi` : ""}. Cetak labelnya sebelum berangkat.</p>}
          {belumTag.length > 0 && !terakhir?.baik && <CetakLabelMuatan tugas={muatan.tugas} nomor={belumTag} onSelesai={() => cek.muat({ quiet: true })} />}
          {d.rfid_simulation && belumTag.length > 0 && <Button className="btn-touch w-full" sibuk={sibuk === "tag"} onClick={() => jalan("tag", () => axios.post(`${API}${dasar}/simulate-tags`, { warehouse_id: gudang }))} testId="hp-muat-tag-latihan">Buat label latihan</Button>}
          <Button className="btn-touch w-full" icon={ScanLine} sibuk={sibuk === "cek"} disabled={Boolean(qcSebab && d.qc.tahan_muat)} onClick={mulai} testId="hp-muat-cek-mulai">{terakhir ? "Cek muat lagi" : "Cek roll saat naik truk"}</Button>
          {!terakhir?.baik && izin("approve") && (d.rolls || []).length > 0 && <Button jenis="teks" className="btn-touch w-full" sibuk={sibuk === "setuju"} onClick={setujui} testId="hp-muat-setujui">Setujui tanpa cek muat</Button>}
        </section>
      )}
      <TombolBawah testId="hp-muat-bawah">
        {sesi ? <Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk === "selesai"} disabled={!nAda} onClick={selesaiCek} testId="hp-muat-cek-selesai">Selesai cek {nAda} roll</Button>
          : <Button jenis="utama" className="btn-touch btn-primary-cta" icon={Truck} sibuk={sibuk === "berangkat"} disabled={tertahan > 0 || Boolean(qcSebab) || Boolean(t.tahan_kirim)} onClick={berangkat} testId="hp-muat-berangkat">{t.tahan_kirim ? "Menunggu syarat bayar" : tertahan ? `${tertahan} roll ditolak` : qcSebab ? "Menunggu hasil QC" : "Berangkatkan"}</Button>}
      </TombolBawah>
    </Subhalaman>
  );
}

/** Cetak label RFID untuk roll muatan yang belum bertag (idnya dari daftar ambil tiap barang). */
function CetakLabelMuatan({ tugas, nomor, onSelesai }) {
  const [id, setId] = useState(null);
  const [galat, setGalat] = useState("");
  const siapkan = async () => {
    setGalat("");
    try {
      const daftar = await Promise.all(tugas.map((t) => axios.get(`${API}/outbound/tasks/${t.id}/pick-list`)));
      setId(daftar.flatMap((r) => r.data.rolls || []).filter((r) => nomor.includes(r.roll_no)).map((r) => r.id));
    } catch (e) { setGalat(apiErrorText(e, "Daftar roll belum bisa dimuat.")); }
  };
  if (galat) return <ErrorNotice message={galat} onRetry={siapkan} testId="hp-muat-label-galat" />;
  if (!id) return <Button className="btn-touch w-full" onClick={siapkan} testId="hp-muat-label-siapkan">Siapkan cetak label</Button>;
  return <PrintRfidButton rollIds={id} lastJob={null} label={`Cetak label ${id.length} roll`} title="Cetak label roll muatan" className="secondary-button btn-touch w-full" testId="hp-muat-label" onCreated={onSelesai} />;
}
