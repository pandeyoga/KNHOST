/**
 * CekMuat — roll satu surat jalan dicek saat naik truk: nomornya diketik, QR labelnya dipindai, atau tagnya dibaca alat RFID. Ketiganya menghitung.
 * Roll yang bukan isinya ditolak server beserta sebabnya; roll tanpa tag dicatat dengan alasan. Isi suratnya sudah ditentukan saat pengirimannya dibuat, jadi di sini tidak ada roll yang ditambah atau dikurangi.
 */
import { useState } from "react";
import { CheckCircle2, Circle, ScanLine } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { TandaQcRoll } from "../../../components/QcStatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import { kodeGalat } from "../../wms/alur/alurKirim";
import MintaIzin from "../../wms/muat/MintaIzin";
import { batalkanCekMuat, cekRollMuat, izinkanMuat, lingkupMuat } from "../../wms/muat/muatTruk";
import RollDitolak, { TandaDitolak } from "../../wms/RollDitolak";
import KotakPindai from "../pindai/KotakPindai";
import { samaKode } from "../pindai/usePindai";
import { tandaPindai } from "../pindai/tanda";
import { Judul, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const sebut = (daftar, n = 5) => `${daftar.slice(0, n).join(", ")}${daftar.length > n ? `, dan ${daftar.length - n} lagi` : ""}`;

/** Kalimat hasil cek muat terakhir → `{ baik, teks }`. `susulan` = nomor roll yang diambil sesudah cek atau izinnya. */
export function kalimatCek(h, simulasi = false, susulan = []) {
  if (!h) return null;
  if (["clean", "override", "simulated"].includes(h.result) && susulan.length) return { baik: false, teks: `${susulan.length} roll diambil sesudah cek muat dan izinnya: ${sebut(susulan)}. Cek muat lagi, atau minta izin baru.` };
  const n = (k) => h[k]?.length || 0;
  if (h.result === "clean") return { baik: true, teks: `Cek muat cocok: ${h.manifest?.length || h.expected || 0} roll${h.cara?.ketik ? `, ${h.cara.ketik} di antaranya diketik nomornya` : ""}.` };
  if (h.result === "override") return { baik: true, teks: `Boleh berangkat tanpa cek muat, disetujui ${h.by || "atasan"}: ${h.reason || ""}` };
  if (h.result === "simulated" && simulasi && !n("missing") && !n("extra") && !n("untagged_unresolved")) return { baik: true, teks: "Cek muat cocok (mode latihan)." };
  if (h.result === "simulated") return { baik: false, teks: "Cek muat ini hanya latihan, belum bisa dipakai berangkat." };
  if (h.result === "manual_unverified") return { baik: false, teks: "Kode tagnya hanya ditempel, belum dicek per roll. Cek rollnya satu per satu, atau minta persetujuan atasan." };
  return { baik: false, teks: [n("missing") && `${n("missing")} roll belum terbaca`, n("extra") && `${n("extra")} roll bukan milik pesanan ini`, n("untagged_unresolved") && `${n("untagged_unresolved")} roll tanpa label RFID`]
    .filter(Boolean).join(", ") || "Cek muat belum cocok." };
}

export default function CekMuat({ m, p, user, onTutup, onBerubah }) {
  const dasar = `/outbound/so/${m.order_id}/loading-check`;
  const lingkup = lingkupMuat(p.warehouse_id, m.rencana_id, p.id);
  const cek = useMuat(dasar, { params: lingkup, topik: LIVE_TOPICS_WMS.loadingCheck });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const [hasil, setHasil] = useState(null);
  const [alasan, setAlasan] = useState("");
  const d = cek.data || {};
  const sesi = d.open_session;
  const rolls = m.rolls || [];
  const izin = (a) => can(user?.permissions, "wms", a);
  const segar = async () => { await cek.muat({ quiet: true }); await onBerubah?.(); };
  const jalan = async (kunci, fn) => { setSibuk(kunci); setGalat(""); try { await fn(); await segar(); } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); } setSibuk(""); };
  const terbaca = new Set(sesi?.scanned_epcs || []), beres = new Set(sesi?.untagged_resolved || []);
  const baris = !sesi ? [] : [...(sesi.expected || []).map((e) => ({ id: e.epc, roll_no: e.roll_no, epc: e.epc, ada: terbaca.has(e.epc) })), ...(sesi.untagged || []).map((u) => ({ id: u.roll_id, roll_no: u.roll_no, tanpa: true, ada: beres.has(u.roll_id) }))];
  const nAda = baris.filter((b) => b.ada).length;
  const kabar = (jenis, teks, rinci) => { tandaPindai(jenis === "cocok"); setHasil({ jenis, teks, rinci }); };
  const pindai = async (kode, cara) => {
    const b = baris.find((x) => samaKode(x.roll_no, kode) || samaKode(x.epc, kode));
    if (b?.ada) return kabar("ganda", `${b.roll_no} sudah dicek`);
    setSibuk("pindai"); setGalat("");
    try {
      const r = await cekRollMuat(sesi.id, kode, cara);
      kabar(r.sudah ? "ganda" : "cocok", r.sudah ? `${r.roll_no} sudah dicek` : `${r.roll_no} dicek`, `${r.dicek} dari ${r.dari} roll`);
      await segar();
      return setSibuk("");
    } catch (e) {
      setSibuk("");
      if (!b?.tanpa || kodeGalat(e) !== "BELUM_BERTAG") return kabar("gagal", apiErrorText(e, "Belum tercatat. Coba lagi."));
    }
    if (!izin("untagged_override")) return kabar("gagal", `${b.roll_no} belum bertag`, "Cetak labelnya dulu, atau minta Admin Gudang.");
    const sebab = alasan || await askReason({ title: "Roll ini belum bertag", message: "Roll boleh dimuat dengan alasan. Alasan ini dipakai untuk roll berikutnya juga.", reasonLabel: "Kenapa dimuat tanpa label RFID?", confirmLabel: "Muat" });
    if (!sebab) return null;
    setAlasan(sebab); setSibuk("pindai"); setGalat("");
    try { await axios.post(`${API}/outbound/loading-check/${sesi.id}/scan-label`, { code: b.roll_no, reason: sebab }); kabar("cocok", `${b.roll_no} dicek`); await segar(); }
    catch (e) { kabar("gagal", apiErrorText(e, "Belum tercatat."), b.roll_no); }
    return setSibuk("");
  };
  const selesai = async () => {
    const kurang = baris.length - nAda;
    if (kurang && !(await askConfirm({ title: `${kurang} roll belum dicek`, message: "Bila diselesaikan sekarang, surat jalan ini belum boleh berangkat.", confirmLabel: "Selesaikan" }))) return;
    await jalan("selesai", () => axios.post(`${API}/outbound/loading-check/${sesi.id}/complete`)); setHasil(null);
  };
  const batal = async () => { const reason = await askReason({ title: "Batalkan cek muat?", reasonLabel: "Kenapa dibatalkan?", confirmLabel: "Batalkan cek" }); if (reason) await jalan("batal", () => batalkanCekMuat(sesi.id, reason)); };
  const setujui = async () => {
    const roll = d.rolls?.length ? d.rolls : rolls.map((r) => ({ id: r.roll_id, roll_no: r.roll_no }));
    const reason = await askReason({ title: "Berangkat tanpa cek muat?", message: `Persetujuan ini hanya untuk ${roll.length} roll: ${sebut(roll.map((r) => r.roll_no), 20)}.`, reasonLabel: "Kenapa?", confirmLabel: "Setujui" });
    if (reason) await jalan("setuju", () => izinkanMuat(m.order_id, lingkup, roll, reason));
  };
  const terakhir = kalimatCek(d.last_result, d.rfid_simulation, d.roll_susulan);
  const belumTag = d.untagged_rolls || [];
  const idBelumTag = rolls.filter((r) => belumTag.includes(r.roll_no)).map((r) => r.roll_id);
  const ditolak = d.ditolak || [];
  const qc = d.qc?.sebab || "";                       // GQ-1 — QC yang diminta sales belum selesai
  const rollQc = qc ? (d.rolls || []).filter((r) => d.qc.per?.[r.id]) : [];
  const belumBaik = !terakhir?.baik;
  return (
    <Subhalaman judul="Cek muat" onTutup={onTutup} testId="hp-cek">
      {sesi && <KotakPindai testId="hp-muat-pindai" terus sebutCara onKode={pindai} sibuk={sibuk === "pindai"} hasil={hasil} />}
      <div className="m-card space-y-3 p-3"><p className="kn-hp-title">{m.customer_name}</p><Rinci isi={[["Surat jalan", m.surat?.nomor], ["Pesanan", m.order_number], ["Isi", `${rolls.length} roll`]]} /></div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-muat-galat" />
      {qc && <section className="space-y-2" data-testid="hp-muat-qc"><p className="notice-bar warning"><span>{qc} Barang bisa dimuat begitu petugas QC mengirim hasilnya.</span></p>
        {rollQc.length > 0 && <div className="m-card px-3">{rollQc.map((r) => <div key={r.id} className="m-list-row min-h-touch"><span className="flex-1 kn-hp-info">{r.roll_no}</span><TandaQcRoll qc={d.qc.per[r.id]} testId={`hp-muat-qc-${r.roll_no}`} /></div>)}</div>}</section>}
      <RollDitolak hp rolls={ditolak} orderId={m.order_id} onBerubah={segar} testId="hp-muat-ditolak" />
      {sesi ? (
        <section className="m-card px-3" data-testid="hp-muat-cek">
          <Judul><span className="block pt-3">{nAda} dari {baris.length} roll sudah dicek</span></Judul>
          {baris.map((b) => (
            <div key={b.id} className="m-list-row min-h-touch" data-testid={`hp-muat-roll-${b.roll_no}`} data-ada={b.ada}>
              {b.ada ? <CheckCircle2 size={22} className="shrink-0 text-kn-success-text" aria-hidden="true" /> : <Circle size={22} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
              <span className="flex-1 kn-hp-info">{b.roll_no}</span><TandaDitolak ditolak={ditolak.find((x) => x.roll_no === b.roll_no)} testId={`hp-muat-tanda-${b.roll_no}`} />{b.tanpa && <span className="kn-hp-tag">Belum bertag</span>}
            </div>))}
          <div className="flex gap-2 py-3"><Button className="btn-touch flex-1" sibuk={sibuk === "batal"} onClick={batal} testId="hp-muat-cek-batal">Batalkan cek</Button></div>
        </section>
      ) : cek.data && (<>
        <section className="m-card space-y-3 p-3" data-testid="hp-muat-siap">
          {terakhir ? <p className={`notice-bar ${terakhir.baik ? "success" : "warning"}`} data-testid="hp-muat-hasil">{terakhir.teks}</p>
            : <p className="kn-hp-info" data-testid="hp-muat-wajib">{d.kalimat_cek}</p>}
          {belumTag.length > 0 && belumBaik && <p className="kn-hp-info" data-testid="hp-muat-belum-tag">{belumTag.length} roll belum bertag: {sebut(belumTag)}. Cetak labelnya, atau minta izin kirim.</p>}
          {idBelumTag.length > 0 && belumBaik && <PrintRfidButton rollIds={idBelumTag} lastJob={null} label={`Cetak label ${idBelumTag.length} roll`} title="Cetak label roll muatan" className="secondary-button btn-touch w-full" testId="hp-muat-label" onCreated={segar} />}
          {d.rfid_simulation && belumTag.length > 0 && <Button className="btn-touch w-full" sibuk={sibuk === "tag"} onClick={() => jalan("tag", () => axios.post(`${API}${dasar}/simulate-tags`, { warehouse_id: p.warehouse_id }))} testId="hp-muat-tag-latihan">Buat label latihan</Button>}
          {belumBaik && izin("approve") && rolls.length > 0 && <Button jenis="teks" className="btn-touch w-full" sibuk={sibuk === "setuju"} onClick={setujui} testId="hp-muat-setujui">Setujui tanpa cek muat</Button>}
          {belumBaik && !izin("approve") && (d.wajib_cek || belumTag.length > 0 || terakhir) && <MintaIzin hp st={d} orderId={m.order_id} lingkup={lingkup} rolls={d.rolls?.length ? d.rolls : rolls.map((r) => ({ id: r.roll_id, roll_no: r.roll_no }))} onBerubah={segar} testId="hp-muat-minta-izin" />}
        </section>
        <div className="m-card px-3" data-testid="hp-cek-isi">{rolls.map((r) => <div key={r.roll_id} className="m-list-row min-h-touch"><span className="min-w-0 flex-1"><span className="block kn-hp-info">{r.roll_no}</span><span className="block kn-hp-support">{[r.product_name, r.lot && `lot ${r.lot}`].filter(Boolean).join(", ")}</span></span><span className="shrink-0 kn-hp-info tabular-nums">{formatQty(r.panjang)} {r.satuan}</span></div>)}</div>
      </>)}
      <TombolBawah testId="hp-muat-bawah">
        {sesi ? <Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk === "selesai"} disabled={!nAda} onClick={selesai} testId="hp-muat-cek-selesai">Selesai cek {nAda} roll</Button>
          : <Button jenis={belumBaik ? "utama" : "biasa"} className="btn-touch btn-primary-cta" icon={ScanLine} sibuk={sibuk === "cek"} disabled={!cek.data || Boolean(qc && d.qc.tahan_muat)} onClick={() => { setHasil(null); jalan("cek", () => axios.post(`${API}${dasar}/start`, null, { params: lingkup })); }} testId="hp-muat-cek-mulai">{terakhir ? "Cek muat lagi" : "Cek roll saat naik truk"}</Button>}
      </TombolBawah>
    </Subhalaman>
  );
}
