/**
 * TujuanSopir (G4-A) — satu tujuan: alamat, isi per surat jalan, sudah tiba, lalu serah terima dengan foto dan nama penerima.
 * Tidak bisa diserahkan = gagal kirim beralasan; barangnya dibawa kembali ke gudang.
 */
import { useState } from "react";
import { MessageCircle, Navigation, PackageCheck, Phone } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDateTime, todayWib } from "../../../utils/formatters";
import DeliveryPhoto from "../../logistics/DeliveryPhoto";
import { addPosition, mapsUrl, photoUrl, telUrl, transitionDelivery, uploadPhoto, waUrl } from "../../logistics/logisticsApi";
import TanggalTerima, { sebutTerima } from "../../logistics/TanggalTerima";
import { barangTeks } from "../../logistics/rencana/rencanaApi";
import Obrolan from "../../kerja/Obrolan";
import TombolFoto from "../gudang/TombolFoto";
import { Keadaan, Subhalaman, TombolBawah, useMuat } from "../gudang/bagian";

/** Catatan posisi yang menandai sopir sudah sampai di tujuan. */
export const TIBA = "Tiba di tujuan";

/** Koordinat HP bila diizinkan dan cepat didapat; tidak menahan pekerjaan sopir. */
const koordinat = () => new Promise((selesai) => {
  if (!navigator.geolocation) { selesai({}); return; }
  navigator.geolocation.getCurrentPosition((g) => selesai({ lat: +g.coords.latitude.toFixed(6), lng: +g.coords.longitude.toFixed(6) }), () => selesai({}),
    { enableHighAccuracy: true, timeout: 4000, maximumAge: 60000 });
});

/** Tombol menuju alamat dan menghubungi penerima; dipakai tujuan antar dan jemput. */
export function Hubungi({ alamat, telepon, pesan }) {
  return (
    <div className="flex flex-wrap gap-2 [&>a]:flex-1">
      {alamat && <a className="secondary-button btn-touch justify-center" href={mapsUrl(alamat)} target="_blank" rel="noopener noreferrer" data-testid="sopir-navigasi"><Navigation size={20} aria-hidden="true" /> Arahkan</a>}
      {telepon && <a className="secondary-button btn-touch justify-center" href={telUrl(telepon)} data-testid="sopir-telepon"><Phone size={20} aria-hidden="true" /> Telepon</a>}
      {telepon && <a className="secondary-button btn-touch justify-center" href={waUrl(telepon, pesan)} target="_blank" rel="noopener noreferrer" data-testid="sopir-wa"><MessageCircle size={20} aria-hidden="true" /> WA</a>}
    </div>
  );
}

export default function TujuanSopir({ id, onTutup, onBerubah }) {
  const muat = useMuat(`/logistics/deliveries/${id}`, { topik: ["logistics"] });
  const isi = useMuat(`/logistics/deliveries/${id}/manifest`);
  const [nama, setNama] = useState(null);
  const [tanggal, setTanggal] = useState(null);      // null = hari ini
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const d = muat.data?.id ? muat.data : null;
  const bukti = (d?.photos || []).filter((p) => p.kind === "pod");
  const tiba = (d?.positions || []).find((x) => x.note === TIBA);
  const penerima = nama ?? d?.receiver_name_hint ?? "";
  const jalan = async (kunci, fn, kabar) => {
    setSibuk(kunci); setGalat("");
    try { await fn(); if (kabar) notifySuccess(kabar); await muat.muat({ quiet: true }); await onBerubah?.(); setSibuk(""); return true; }
    catch (e) { setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); setSibuk(""); return false; }
  };
  const sampai = () => jalan("tiba", async () => addPosition(id, { location: d.destination || d.customer_name || "Tujuan", note: TIBA, ...(await koordinat()) }), "Waktu tiba tercatat.");
  const serahkan = () => jalan("serah", () => transitionDelivery(id, { to: "delivered", receiver_name: penerima.trim(), received_at: tanggal || todayWib() }), `Diserahkan ke ${penerima.trim()}.`).then((ok) => { if (ok) onTutup(); });
  const gagal = async () => {
    const reason = await askReason({ title: "Barang tidak bisa diserahkan?", description: "Barangnya dibawa kembali ke gudang. Sales dan logistik langsung diberi tahu.", confirmLabel: "Catat gagal kirim",
      reasonPlaceholder: "Contoh: toko tutup, alamat tidak ketemu", danger: true });
    if (reason && await jalan("gagal", () => transitionDelivery(id, { to: "failed", reason }), "Gagal kirim tercatat. Bawa barangnya ke gudang.")) onTutup();
  };
  const surat = (isi.data?.orders || []).flatMap((o) => o.shipments || []);
  return (
    <Subhalaman judul={d?.customer_name || "Tujuan"} onTutup={onTutup} testId="sopir-tujuan">
      <Keadaan muat={muat} apa="tujuan" testId="sopir-tujuan-isi">
        {d && (<>
          <div className="m-card space-y-2 p-3">
            <div className="flex items-start justify-between gap-2"><p className="kn-hp-title min-w-0 break-words">{d.customer_name}</p><StatusBadge domain="delivery" status={d.status} testId="sopir-tujuan-status" /></div>
            <p className="kn-hp-info">{d.destination || "Alamat belum diisi. Tanya logistik."}</p>
            {(d.receiver_name_hint || d.receiver_phone) && <p className="kn-hp-support">{[d.receiver_name_hint, d.receiver_phone].filter(Boolean).join(", ")}</p>}
            <Hubungi alamat={d.destination} telepon={d.receiver_phone} pesan={`Halo, saya sopir yang membawa kiriman ${[...new Set(d.shipment_nos || [])].join(", ")} untuk ${d.customer_name}. Mohon disiapkan penerimaannya.`} />
          </div>
          <section className="m-card divide-y divide-kn-divider px-3" data-testid="sopir-tujuan-muatan" aria-label="Barang untuk tujuan ini">
            {surat.length === 0 && <p className="py-3 kn-hp-support">Memuat isi surat jalan…</p>}
            {surat.map((s) => (
              <div key={s.shipment_id} className="py-3" data-testid={`sopir-tujuan-sj-${s.shipment_id}`}>
                <p className="kn-hp-info font-semibold">{s.shipment_no}, {s.rolls.length ? `${s.rolls.length} roll` : s.qty_text}</p>
                {(s.products || []).map((b, i) => <p key={i} className="kn-hp-info">{barangTeks([b])}</p>)}
                {s.rolls.length > 0 && <p className="kn-hp-support break-words">Roll {s.rolls.map((r) => r.roll_no).filter(Boolean).join(", ")}</p>}
              </div>))}
          </section>
          <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="sopir-tujuan-galat" />
          {tiba && <p className="kn-hp-support" data-testid="sopir-tiba-pada">Tiba {formatDateTime(tiba.at)}</p>}
          {d.status === "in_transit" && tiba && (
            <section className="m-card space-y-3 p-3" data-testid="sopir-serah">
              <label className="block"><span className="field-label">Nama penerima</span>
                <input className="kn-input-touch" value={penerima} maxLength={80} autoComplete="off" onChange={(e) => setNama(e.target.value)} data-testid="sopir-penerima" /></label>
              <TanggalTerima value={tanggal || todayWib()} onChange={setTanggal} berangkat={d.departed_at} className="kn-input-touch" testId="sopir-tanggal-terima" />
              {bukti.length > 0 && <div className="flex flex-wrap gap-2">{bukti.map((f) => <div key={f.id} className="h-24 w-24 overflow-hidden rounded-lg"><DeliveryPhoto url={photoUrl(id, f.id)} alt="Foto serah terima" /></div>)}</div>}
              <TombolFoto jenis={bukti.length ? "biasa" : "utama"} testId="sopir-foto-serah" onFoto={([f]) => jalan("foto", () => uploadPhoto(id, f, "pod"), "Foto tersimpan.")}>
                {sibuk === "foto" ? "Menyimpan foto…" : bukti.length ? "Tambah foto" : "Foto serah terima"}</TombolFoto>
            </section>)}
          {d.pod && <p className="notice-bar success" data-testid="sopir-diterima">Diterima {d.pod.receiver_name}, {sebutTerima(d.pod)}</p>}
          {d.fail_reason && d.status === "failed" && <p className="notice-bar danger" data-testid="sopir-gagal-sebab">Gagal kirim: {d.fail_reason}. Bawa barangnya kembali ke gudang.</p>}
          <Obrolan tipe="logistics_delivery" id={d.id} judul="Obrolan kiriman ini" />
          {d.status === "in_transit" && (<>
            <Button jenis="teks" className="btn-touch w-full" sibuk={sibuk === "gagal"} onClick={gagal} testId="sopir-gagal">Tidak bisa diserahkan</Button>
            <TombolBawah testId="sopir-tujuan-bawah">
              {!tiba ? <Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk === "tiba"} onClick={sampai} testId="sopir-tiba">Sudah tiba</Button>
                : <Button jenis={bukti.length ? "utama" : "biasa"} className="btn-touch btn-primary-cta" icon={PackageCheck} sibuk={sibuk === "serah"} disabled={!bukti.length || !penerima.trim()} onClick={serahkan} testId="sopir-serahkan">Serahkan barang</Button>}
            </TombolBawah>
          </>)}
        </>)}
      </Keadaan>
    </Subhalaman>
  );
}
