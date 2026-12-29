/**
 * KirimanPesanan (G4-A) — semua kiriman satu pesanan beserta keadaannya, untuk rincian pesanan di komputer dan HP sales.
 * C6 — di atasnya barangnya sampai mana (dipesan, terkirim, sisa) dan surat jalannya: `suratJalan` = daftar yang bisa dicetak, untuk yang boleh membuka
 * surat jalan gudang; yang lain membaca daftar ringkasnya.
 * Tombol Ubah membuka pembagian yang sama dengan checkout; yang barangnya sudah disiapkan gudang tidak bisa diubah dari sini.
 */
import { useCallback, useEffect, useState } from "react";
import { Truck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import StatusBadge from "../../../components/StatusBadge";
import { formatDateId } from "../../../components/KNDatePicker";
import { useTempatAmbil } from "../../pos/TempatAmbil";
import PecahKiriman from "../../pos/kiriman/PecahKiriman";
import { useEkspedisi } from "../../pos/kiriman/KurirOngkir";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { dariServer, isianServer, kurangKiriman } from "../../../utils/rencanaKirim";
import { useLive } from "../../../hooks/useLive";
import PosisiPesanan, { bertandaKirim, Kirimannya } from "./PosisiPesanan";

const TOPIK = ["sales-orders", "wms", "deliveries"];

const sebut = (baris) => (baris || []).map((b) => `${b.product_name} ${formatQty(b.qty)} ${b.unit}`).join(", ");

/** Satu baris ringkas: ke mana, kapan, oleh siapa. `rinci` = bagian mana yang sudah sampai dan belum, bila tidak disebut `PosisiPesanan` di atasnya. */
export function RingkasKiriman({ r, rinci = true, testId }) {
  const tujuan = r.cara === "ambil" ? "Diambil sendiri" : r.alamat_ringkas || "Alamat belum diisi";
  const belum = sebut(r.gagal ? r.gagal.lain : r.sisa?.baris);      // yang gagal kirim disebut sendiri, bukan "belum berangkat"
  const [sampai, jalan] = [sebut(r.sampai), sebut(r.jalan)];
  const terbagi = rinci && [sampai, jalan, sebut(r.gagal?.baris), belum].filter(Boolean).length > 1;      // semua bagiannya disebut, jadi jumlahnya = pesanannya
  const gagal = (r.pengiriman || []).filter((k) => k.fail_reason && !k.digantikan);
  const kapan = r.tanggal ? formatDateId(r.tanggal) : "Tanggal belum ditentukan";
  const kurir = r.cara === "ambil" ? "" : [...new Set((r.perjalanan || []).map((p) => p.vehicle_plate || p.courier_name).filter(Boolean))].join(", ") || r.kurir_label;
  return (
    <div className="grid grid-cols-1 gap-0.5 text-fs-13" data-testid={testId}>
      <p className="font-medium text-kn-text">{tujuan}</p>
      <p className="text-fs-12 text-kn-text-2">{[kapan, kurir].filter(Boolean).join(" · ")}</p>
      <p className="text-fs-12 text-kn-text-2">{sebut(r.baris)}</p>
      {rinci && (r.surat_jalan || []).length > 0 && (
        <p className="text-fs-12 text-kn-text">Surat jalan {r.surat_jalan.map((s) => s.shipment_no).join(", ")}</p>)}
      {terbagi && sampai && <p className="text-fs-12 text-kn-text" data-testid={testId ? `${testId}-sampai` : undefined}>Sudah diterima: {sampai}</p>}
      {terbagi && jalan && <p className="text-fs-12 text-kn-text" data-testid={testId ? `${testId}-jalan` : undefined}>Dalam perjalanan: {jalan}</p>}
      {gagal.length > 0 && <p className="text-fs-12 text-kn-danger-text" data-testid={testId ? `${testId}-gagal` : undefined}>
        Gagal kirim ({gagal.map((k) => k.fail_reason).join(", ")}){r.gagal?.baris?.length > 0 && `: ${sebut(r.gagal.baris)}`}</p>}
      {rinci && belum && <p className="text-fs-12 text-kn-warning-text" data-testid={testId ? `${testId}-sisa` : undefined}>Belum berangkat: {belum}</p>}
      {r.final?.semula && (
        <p className="text-fs-12 text-kn-warning-text">Diubah logistik{r.final.oleh ? ` (${r.final.oleh})` : ""}: {r.final.alasan}. Semula {r.final.semula}.</p>)}
    </div>
  );
}

function UbahKiriman({ data, pelanggan, setPelanggan, onClose, onSaved }) {
  const barang = data.barang.map((b) => ({ line_id: b.line_id, nama: b.product_name, unit: b.unit, jumlah: Number(b.quantity || 0), roll: b.purchase_mode === "roll" }));
  const [kiriman, setKiriman] = useState(() => dariServer(data.rencana));
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const tempat = useTempatAmbil(data.kota, data.lokasi_ambil);
  const ekspedisi = useEkspedisi();
  const terkunci = data.rencana.filter((r) => r.gudang_mulai).map((r) => r.id);
  const kurang = kurangKiriman(barang, kiriman, { customer: pelanggan, terkunci });
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const r = await axios.put(`${API}/sales-orders/${data.order_id}/rencana-kirim`, { versi: data.versi, rencana: isianServer(barang, kiriman) });
      onSaved(r.data);
    } catch (e) { setGalat(apiErrorText(e, "Kiriman belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} title={`Kiriman ${data.order_number}`} icon={Truck} testId="ubah-kiriman" size="md" busy={sibuk}
      error={galat} onSubmit={simpan} submitLabel="Simpan kiriman" submitDisabled={kurang.length > 0}>
      <PecahKiriman barang={barang} kiriman={kiriman} setKiriman={setKiriman} customer={pelanggan} onCustomer={setPelanggan} lokasi={tempat.lokasi}
        ekspedisi={ekspedisi} terkunci={terkunci} kurang={kurang} dasar={{ address_id: kiriman[0]?.address_id || "" }} testId="ubah-kiriman-isi" />
    </FormModal>
  );
}

export default function KirimanPesanan({ order, onChanged, bolehUbah = false, suratJalan = null, testId = "kiriman-pesanan" }) {
  const [data, setData] = useState(null);
  const [galat, setGalat] = useState("");
  const [ubah, setUbah] = useState(null);      // null | {pelanggan}
  const muat = useCallback(async () => {
    try { setGalat(""); setData((await axios.get(`${API}/sales-orders/${order.id}/rencana-kirim`)).data); }
    catch (e) { setGalat(apiErrorText(e, "Kiriman pesanan ini belum bisa dimuat.")); }
  }, [order.id]);
  useEffect(() => { muat(); }, [muat, order.updated_at, order.status]);
  useLive(TOPIK, muat, { ids: [order.id] });
  const buka = () => setUbah({ pelanggan: data.pelanggan });
  if (galat) return <ErrorNotice message={galat} onRetry={muat} testId={`${testId}-galat`} />;
  if (!data?.rencana || order.order_type === "sample") return null;
  return (
    <section className="rounded-lg border border-kn-divider bg-white p-3" data-testid={testId} aria-label="Kiriman">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-fs-14 font-semibold text-kn-text"><Truck size={16} aria-hidden="true" />
          {data.dipecah ? `${data.rencana.length} kiriman` : "Kiriman"}</h3>
        {bolehUbah && data.boleh_diubah && <Button kecil testId={`${testId}-ubah`} onClick={buka}>{data.dipecah ? "Ubah kiriman" : "Atur kiriman"}</Button>}
      </div>
      <div className="mt-2.5 grid grid-cols-1 gap-3 empty:hidden">
        <PosisiPesanan posisi={data.posisi} testId={`${testId}-posisi`} />
        {data.posisi?.kiriman?.length > 0 && (suratJalan || <Kirimannya posisi={data.posisi} testId={`${testId}-surat`} />)}
      </div>
      <ol className="mt-3 grid grid-cols-1 gap-2.5 border-t border-kn-divider pt-3">
        {data.rencana.map((r) => (
          <li key={r.id} className="grid grid-cols-1 gap-1 border-t border-kn-divider pt-2.5 first:border-t-0 first:pt-0" data-testid={`${testId}-${r.ke}`}>
            {/* Satu kiriman yang baru sebagian berangkat: keadaannya sudah disebut per roll di atas, satu lencana untuk semuanya menyesatkan. */}
            <div className="flex flex-wrap items-center gap-2 empty:hidden">
              {data.dipecah && <span className="text-fs-13 font-semibold text-kn-text">Kiriman {r.ke}</span>}
              {(data.dipecah || !bertandaKirim(data.posisi)) && <StatusBadge status={r.keadaan} domain="kiriman" testId={`${testId}-${r.ke}-keadaan`} />}
            </div>
            <RingkasKiriman r={r} rinci={data.dipecah} testId={`${testId}-${r.ke}-isi`} />
          </li>))}
      </ol>
      {ubah && <UbahKiriman data={data} pelanggan={ubah.pelanggan} setPelanggan={(p) => setUbah({ pelanggan: p })} onClose={() => setUbah(null)}
        onSaved={(d) => { setUbah(null); setData(d); onChanged?.(); }} />}
    </section>
  );
}

export const bisaAturKiriman = (perms, bisa, order) => bisa(perms, "order", "update") && order.order_type !== "sample"
  && !["cancelled", "expired", "shipped", "completed", "closed"].includes(order.status);
