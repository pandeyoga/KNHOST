/**
 * DaftarAmbil (G4-A) — barang beberapa kiriman yang harus diambil, per gudang dan urut rak, beserta siap tidaknya tiap
 * kiriman dibuatkan surat jalan. Dibuka dari papan Rencana kirim (kiriman yang dipilih) dan dari rincian perjalanan.
 */
import { useCallback, useEffect, useState } from "react";
import { Printer } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import LoadingLine from "../../../components/LoadingLine";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { canCurrent } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { ringkasKirim } from "../../wms/SaringanKerja";
import { TandaDitolak } from "../../wms/RollDitolak";
import { renderErrorText } from "../../documents/docTypesAccess";
import { cekSiap, cetakDaftarAmbil, daftarAmbil } from "./rencanaApi";

const KOLOM = [
  { key: "bin", header: "Rak", priority: 1, value: (r) => r.bin || "Belum di rak" },
  { key: "roll_no", header: "Nomor roll", mobile: "title", value: (r) => r.roll_no || "Belum ada roll" },
  { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 190, value: (r) => [r.product_name, r.contoh].filter(Boolean).join(", ") },
  { key: "order_number", header: "Pesanan", priority: 2, lebar: 200, value: (r) => [r.order_number, r.customer_name, r.kiriman_ke ? `kiriman ${r.kiriman_ke}` : ""].filter(Boolean).join(", ") },
  { key: "length", header: "Jumlah", align: "right", priority: 3, render: (r) => `${formatQty(r.length)} ${r.unit || ""}${r.potong ? " (potong)" : ""}` },
  { key: "picked", header: "Keadaan", mobile: "badge", render: (r) => <span className="inline-flex flex-wrap gap-1"><StatusBadge tone={r.picked ? "success" : "neutral"} label={r.picked ? "Sudah diambil" : "Belum diambil"} />
    {r.ditolak && <TandaDitolak ditolak={r.ditolak} testId={`ditolak-${r.roll_id}`} />}
    {r.tagged === false && <StatusBadge tone="warning" icon="tag" label="Tanpa tag" testId={`tanpa-tag-${r.roll_id}`} />}</span> },
];
const barisGudang = (w) => [...w.rolls, ...(w.tanpa_roll || []).map((x) => ({ ...x, roll_id: `tanpa-${x.order_id}-${x.rencana_id || ""}-${x.sku}${x.contoh ? `-${x.contoh}` : ""}`, length: x.qty }))];

/** Kesiapan tiap kiriman beserta sebabnya; dipakai juga rincian perjalanan sebelum menerbitkan surat jalan. */
export function KesiapanKiriman({ rows = [], testId = "kesiapan" }) {
  return (
    <ul className="grid gap-2" data-testid={testId}>
      {rows.map((r) => (
        <li key={`${r.order_id}-${r.rencana_id}-${r.warehouse_id}`} className="flex flex-wrap items-start gap-2 text-fs-13" data-testid={`${testId}-${r.order_id}-${r.warehouse_id}`}>
          <StatusBadge tone={r.ready ? "success" : "warning"} label={r.ready ? "Siap" : "Belum siap"} />
          <span className="min-w-0 flex-1"><span className="block font-medium text-kn-text">{r.customer_name}</span>
            {(r.alamat_tujuan || r.cara) && <span className="block text-kn-text" data-testid={`${testId}-tujuan-${r.rencana_id || r.order_id}`}>{ringkasKirim(r)}</span>}
            <span className="block text-fs-12 text-kn-text-2">{[r.order_number, r.warehouse_name, `${formatQty(r.diambil)} dari ${formatQty(r.butuh)} ${r.unit} sudah diambil`].filter(Boolean).join(" · ")}</span>
            {r.reason && <span className="block text-fs-12 text-kn-warning-text">{r.reason}</span>}</span>
        </li>))}
    </ul>
  );
}

export default function DaftarAmbil({ kiriman, judul = "Daftar ambil", onClose }) {
  const [isi, setIsi] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const muat = useCallback(async () => {
    setGalat("");
    try { const [daftar, cek] = await Promise.all([daftarAmbil(kiriman), cekSiap(kiriman)]); setIsi({ daftar, cek }); }
    catch (e) { setGalat(apiErrorText(e, "Daftar ambil belum bisa dimuat.")); }
  }, [kiriman]);
  useEffect(() => { muat(); }, [muat]);
  const cetak = async () => {
    setSibuk(true); setGalat("");
    try { await cetakDaftarAmbil(kiriman); } catch (e) { setGalat(await renderErrorText(e, "Daftar ambil belum bisa dicetak.")); }
    setSibuk(false);
  };
  const gudang = isi?.daftar.warehouses || [];
  return (
    <DetailPopup open onClose={onClose} title={judul} testId="daftar-ambil" maxWidth="max-w-5xl" subtitle={isi ? `${isi.daftar.orders.length} pesanan, ${gudang.length} gudang` : ""}
      footer={gudang.length > 0 && canCurrent("document", "print") ? <Button jenis="utama" icon={Printer} sibuk={sibuk} onClick={cetak} testId="daftar-ambil-cetak">Cetak daftar ambil</Button> : null}>
      {galat && <ErrorNotice message={galat} onRetry={isi ? undefined : muat} testId="daftar-ambil-galat" />}
      {!isi && !galat && <LoadingLine />}
      {isi && (
        <div className="grid grid-cols-1 gap-5">
          {isi.daftar.lain > 0 && <p className="text-fs-13 text-kn-text-2" data-testid="daftar-ambil-lain">{isi.daftar.lain} pesanan lain barangnya di gudang yang bukan tempat kerja Anda.</p>}
          {isi.cek.rows.length > 0 && <section aria-label="Kesiapan"><h4 className="mb-2 text-fs-14 font-semibold text-kn-text">Siap dibuatkan surat jalan</h4><KesiapanKiriman rows={isi.cek.rows} testId="daftar-ambil-siap" /></section>}
          {gudang.map((w) => (
            <section key={w.warehouse_id} className="grid grid-cols-1 gap-2" aria-label={w.warehouse_name} data-testid={`daftar-ambil-gudang-${w.warehouse_id}`}>
              <h4 className="text-fs-14 font-semibold text-kn-text">{w.warehouse_name} <span className="text-fs-12 font-normal text-kn-text-2">{w.picked_count} dari {w.roll_count} roll sudah diambil</span></h4>
              <ResponsiveTable columns={KOLOM} rows={barisGudang(w)} rowKey="roll_id" testId={`daftar-ambil-roll-${w.warehouse_id}`} />
            </section>))}
          {!gudang.length && <p className="text-fs-13 text-kn-text-2" data-testid="daftar-ambil-kosong">Tidak ada barang yang menunggu diambil untuk kiriman ini.</p>}
        </div>)}
    </DetailPopup>
  );
}
