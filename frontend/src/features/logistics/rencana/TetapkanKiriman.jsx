/**
 * TetapkanKiriman (G4-A) — rincian satu kiriman untuk logistik, dan penetapan finalnya. Berbeda dari rencana sales → alasan
 * wajib diisi dan sales diberi tahu (dikerjakan server). Kirim ↔ ambil sendiri boleh diganti di sini sampai truk berangkat.
 */
import { useCallback, useEffect, useState } from "react";
import { Truck } from "lucide-react";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import StatusBadge from "../../../components/StatusBadge";
import { useSites } from "../../../components/SiteSelect";
import KurirOngkir, { useEkspedisi } from "../../pos/kiriman/KurirOngkir";
import { RingkasKiriman } from "../../orders/kiriman/KirimanPesanan";
import TempatAmbil from "../../pos/TempatAmbil";
import { apiErrorText } from "../../../utils/apiError";
import { formatDateTime, todayWib } from "../../../utils/formatters";
import { notifySuccess } from "../../../utils/feedback";
import { teksAlamat } from "../../../utils/alamatPelanggan";
import { kurangKurir, kurirDiganti } from "../../../utils/rencanaKirim";
import { satuRencana, tetapkanRencana } from "./rencanaApi";

const CARA = [{ value: "kirim", label: "Dikirim" }, { value: "ambil", label: "Ambil sendiri" }];
const sama = (a, b) => JSON.stringify(a ?? "") === JSON.stringify(b ?? "");

export default function TetapkanKiriman({ baris, canManage = false, onClose, onSaved }) {
  const [r, setR] = useState(null);
  const [f, setF] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const ekspedisi = useEkspedisi(canManage);
  const lokasi = useSites().filter((x) => x.is_active !== false).map((x) => ({ id: x.id, name: x.city ? `${x.name}, ${x.city}` : x.name }));
  const muat = useCallback(async () => {
    try {
      const d = await satuRencana(baris);
      setR(d); setGalat("");
      setF({ cara: d.cara, address_id: d.address_id || "", lokasi_ambil: d.lokasi_ambil || "", tanggal: d.tanggal || "", kurir: d.kurir || {}, ongkir: d.ongkir || {}, alasan: "" });
    } catch (e) { setGalat(apiErrorText(e, "Kiriman ini belum bisa dimuat.")); }
  }, [baris]);
  useEffect(() => { muat(); }, [muat]);
  const ubah = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const boleh = Boolean(canManage && r?.bisa_diubah);
  // sama dengan aturan server: yang tadinya kosong lalu diisi bukan perubahan
  const berbeda = f && r && (f.cara !== r.cara || (f.cara === "kirim" && !sama(f.address_id, r.address_id)) || (f.cara === "ambil" && !sama(f.lokasi_ambil, r.lokasi_ambil))
    || (r.tanggal && !sama(f.tanggal, r.tanggal)) || (f.cara === "kirim" && (kurirDiganti(r.kurir, f.kurir) || (f.ongkir?.ditanggung || "kn") !== (r.ongkir?.ditanggung || "kn"))));
  const kurang = !f ? "" : f.cara === "ambil" && (!f.lokasi_ambil || !f.tanggal) ? "Isi tempat dan tanggal ambilnya."
    : f.cara === "kirim" && !f.address_id ? "Pilih alamat kirimnya." : f.cara === "kirim" && kurangKurir(f.kurir, ekspedisi) ? `Kurir: ${kurangKurir(f.kurir, ekspedisi)}` : berbeda && f.alasan.trim().length < 5 ? "Isi alasan perubahannya, supaya sales bisa memberi tahu toko." : "";
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      await tetapkanRencana(baris, { versi: r.versi, cara: f.cara, address_id: f.cara === "kirim" ? f.address_id : null,
        lokasi_ambil: f.cara === "ambil" ? f.lokasi_ambil : null, tanggal: f.tanggal, kurir: f.cara === "kirim" ? f.kurir : null, ongkir: f.ongkir, alasan: f.alasan.trim() });
      notifySuccess(berbeda ? "Pengiriman ditetapkan. Sales sudah diberi tahu." : "Pengiriman ditetapkan.");
      onSaved?.();
    } catch (e) { setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} icon={Truck} title={`${baris.order_number}${baris.dari > 1 ? `, kiriman ${baris.ke} dari ${baris.dari}` : ""}`}
      subtitle={baris.customer_name} testId="tetapkan-kiriman" busy={sibuk} error={r ? galat : ""} onSubmit={boleh ? simpan : null}
      submitLabel="Tetapkan pengiriman" submitDisabled={!f || Boolean(kurang)} cancelLabel={boleh ? "Batal" : "Tutup"}>
      {!r && galat && <ErrorNotice message={galat} onRetry={muat} testId="tetapkan-galat" />}
      {r && f && (
        <div className="grid grid-cols-1 gap-4">
          <div className="grid gap-2 border-b border-kn-divider pb-3">
            <span className="justify-self-start"><StatusBadge domain="kiriman" status={r.keadaan} testId="tetapkan-keadaan" /></span>
            <RingkasKiriman r={r} testId="tetapkan-ringkas" />
            {r.catatan && <p className="text-fs-13 text-kn-text">Catatan sales: {r.catatan}</p>}
            {r.sales_name && <p className="text-fs-12 text-kn-text-2">Sales {r.sales_name}</p>}
          </div>
          {boleh ? (
            <div className="grid grid-cols-1 gap-3">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="block"><span className="field-label">Cara</span>
                  <KNSelect className="field" value={f.cara} options={CARA} onValueChange={ubah("cara")} data-testid="tetapkan-cara" /></label>
                <label className="block"><span className="field-label">{f.cara === "ambil" ? "Tanggal ambil *" : "Tanggal kirim"}</span>
                  <KNDatePicker value={f.tanggal} min={r.tanggal && r.tanggal < todayWib() ? r.tanggal : todayWib()} onChange={(v) => ubah("tanggal")(v || "")} data-testid="tetapkan-tanggal" /></label>
              </div>
              {f.cara === "ambil" ? <TempatAmbil lokasi={lokasi} siteId={f.lokasi_ambil} onChange={ubah("lokasi_ambil")} testId="tetapkan-tempat" /> : (<>
                <label className="block"><span className="field-label">Alamat kirim *</span>
                  <KNSelect className="field" value={f.address_id} placeholder="Pilih alamat" onValueChange={ubah("address_id")} data-testid="tetapkan-alamat"
                    unknownLabel={() => r.alamat_ringkas || "Alamat lama"}
                    options={(r.alamat_pilihan || []).map((a) => ({ value: a.id, label: [a.label, teksAlamat(a)].filter(Boolean).join(", ") }))} /></label>
                <KurirOngkir kurir={f.kurir} ongkir={f.ongkir} onKurir={ubah("kurir")} onOngkir={ubah("ongkir")} ekspedisi={ekspedisi} testId="tetapkan-kurir" />
              </>)}
              {berbeda && (
                <label className="block"><span className="field-label">Alasan perubahan *</span>
                  <textarea className="textarea" rows={2} maxLength={300} value={f.alasan} onChange={(e) => ubah("alasan")(e.target.value)} data-testid="tetapkan-alasan" />
                  <span className="text-fs-12 text-kn-text-2">Berbeda dari rencana sales. Alasan ini dikirim ke sales.</span></label>)}
              {kurang && <p className="text-fs-13 text-kn-warning-text" role="alert" data-testid="tetapkan-kurang">{kurang}</p>}
            </div>
          ) : canManage && <p className="text-fs-13 text-kn-text-2">Barangnya sudah berangkat atau pesanannya batal, jadi pengirimannya tidak bisa diubah lagi.</p>}
          {(r.riwayat || []).length > 0 && (
            <section className="border-t border-kn-divider pt-3" aria-label="Riwayat kiriman">
              <h4 className="text-fs-13 font-semibold text-kn-text">Riwayat</h4>
              <ul className="mt-1.5 grid gap-1.5" data-testid="tetapkan-riwayat">
                {[...r.riwayat].reverse().map((x, i) => (
                  <li key={`${x.pada}-${i}`} className="text-fs-12 text-kn-text-2">
                    <span className="text-kn-text">{x.isi}</span>{x.alasan ? `. Alasan: ${x.alasan}` : ""}<br />{[x.aksi, x.oleh, formatDateTime(x.pada)].filter(Boolean).join(", ")}</li>))}
              </ul>
            </section>)}
        </div>)}
    </FormModal>
  );
}
