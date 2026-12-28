/**
 * StockCardPanel — ADAPTASI P2 (spec §6.3): Kartu Stok satu produk (+ gudang/lot) per periode — saldo awal, baris
 * mutasi FISIK naik waktu dengan saldo berjalan, saldo akhir, dan pemeriksaan diri (selisih buku). Menggantikan panel
 * "Riwayat Pergerakan" lama (`ProductHistoryPanel`, 200 mutasi terbaru tanpa saldo) di tab Stok, dan dibuka dari
 * baris ringkasan Laporan Mutasi. Des 2026 — isi jendela rincian: layar pemanggil membungkusnya dengan `DetailModal`; dulu panel di
 * samping yang menutupi kolom angka tabelnya. Sumber: `GET /api/inventory/stock-card` (`movement_report_service.kartu_stok`).
 * `balance` (opsional) = baris saldo tab Stok → angka Stok Fisik / Dipesan / Tersedia segmen itu tetap tampil.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, X } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatDate, todayWib } from "../../../utils/formatters";
import DateRangeFilter from "../../../components/DateRangeFilter";
import ResponsiveTable from "../../../components/ResponsiveTable";
import QtyDual from "../../../components/QtyDual";
import DocLink from "../../documents/preview/DocLink";
import { formatQty, movTone, teksLot } from "./inventoryConstants";
import { lainnya } from "./RincianLainnya";

const awalBulan = () => `${todayWib().slice(0, 8)}01`;
const signed = (v) => `${Number(v) > 0 ? "+" : ""}${formatQty(v)}`;

const Saldo = ({ label, testId, nilai, unit, ada }) => (
  <div className="flex items-center justify-between px-3 py-2 text-fs-13 font-semibold">
    <span>{label}</span><span className="tabular-nums" data-testid={testId}>{ada ? <QtyDual measure={nilai} unit={unit} /> : "Memuat…"}</span>
  </div>
);

export default function StockCardPanel({
  productId, sku = "", productName = "", warehouseId = "", warehouseName = "", lot = "", entityId = "",
  dari: dariAwal = "", sampai: sampaiAwal = "", balance = null, perms = {}, onClose, testId = "stock-card",
}) {
  const [dari, setDari] = useState(dariAwal || awalBulan());
  const [sampai, setSampai] = useState(sampaiAwal || todayWib());
  const [card, setCard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const seq = useRef(0);   // jawaban permintaan lama (periode diganti cepat) diabaikan

  const load = useCallback(async () => {
    const my = ++seq.current;
    setLoading(true);
    setError(null);
    try {
      const params = { product_id: productId, dari, sampai, location_view: 1 };
      if (warehouseId) params.warehouse_id = warehouseId;
      if (lot) params.lot = lot;
      if (entityId && entityId !== "all") params.entity_id = entityId;
      const { data } = await axios.get(`${API}/inventory/stock-card`, { params });
      if (my === seq.current) setCard(data);
    } catch (e) {
      if (my === seq.current) { setError(e); setCard(null); }
    } finally {
      if (my === seq.current) setLoading(false);
    }
  }, [productId, warehouseId, lot, entityId, dari, sampai]);
  useEffect(() => { if (productId) load(); }, [productId, load]);

  const unit = card?.unit || balance?.base_unit || balance?.unit || "";
  const rows = card?.rows || [];
  // uji pakai T1 — lot staf (label/Excel) + kode ERP: "lot LOT 9 (KANDA/LOT-2612-0005)"
  const scope = [warehouseName || balance?.warehouse_name, lot && `lot ${teksLot(lot, card?.lot_label)}`]
    .filter(Boolean).join(" · ");
  return (
    <div className="max-h-[calc(100dvh-2rem)] overflow-y-auto rounded-xl bg-white">
      <div className="kn-modal-head sticky top-0 z-10">
        <div className="min-w-0">
          <h3 className="kn-modal-title" data-testid={`${testId}-title`}>{sku || card?.sku || "Produk tanpa SKU"}</h3>
          <p className="kn-modal-subtitle">
            {["Kartu stok", productName || card?.product_name, scope || "semua gudang"].filter(Boolean).join(" · ")}
          </p>
        </div>
        <button type="button" className="icon-button btn-sm shrink-0" aria-label="Tutup kartu stok" title="Tutup (Esc)"
          data-testid={`${testId}-close`} onClick={onClose}><X size={16} aria-hidden="true" /></button>
      </div>
      <div className="mx-[18px] my-4 overflow-hidden rounded-xl border border-kn-divider bg-white" data-testid={`${testId}-panel`}>

        {balance && (
          <div className="grid auto-cols-fr grid-flow-col divide-x divide-kn-divider border-b border-kn-divider text-center">
            {[["Stok fisik", balance.on_hand_qty, ""], ["Dipesan", balance.reserved_qty, "text-kn-warning-text"],
              ...(lainnya(balance) > 0.005 ? [["Lainnya", lainnya(balance), ""]] : []),
              ["Tersedia", balance.available_qty, Number(balance.available_qty) > 0 ? "text-kn-success-text" : ""]].map(([label, v, tone]) => (
              <div key={label} className="p-2">
                <p className="text-fs-12 text-kn-text-2">{label}</p>
                <p className={`text-fs-14 font-semibold tabular-nums ${tone}`}>{formatQty(v)}</p>
              </div>
            ))}
          </div>
        )}

        <div className="px-3 pt-3">
          <DateRangeFilter start={dari} end={sampai} startTestId={`${testId}-dari`} endTestId={`${testId}-sampai`} clearable={false}
            onChange={({ start, end }) => { setDari(start || awalBulan()); setSampai(end || todayWib()); }} />
        </div>

        {(card?.peringatan || []).map((p, i) => (
          <div key={`${p.kode}-${i}`} role="alert" className="notice-bar warning m-2 text-fs-12"
            data-testid={`${testId}-peringatan-${p.kode}`}>
            <AlertTriangle size={14} aria-hidden="true" /> <span>{p.teks}</span>
          </div>
        ))}

        <Saldo label={`Saldo awal ${formatDate(card?.periode?.dari || dari)}`} testId={`${testId}-saldo-awal`} nilai={card?.saldo_awal} unit={unit} ada={Boolean(card)} />
        {/* Keadaan baku (sama dengan Laporan Mutasi): memuat ≠ kosong ≠ galat ≠ tanpa izin. */}
        <ResponsiveTable testId={testId} rows={rows} rowKey="id" what="mutasi" empty="Tidak ada mutasi di periode ini." loading={loading && !card}
          error={error} onRetry={load} cardFields={3} columns={[
            { key: "tanggal", header: "Tanggal", mobile: "subtitle", render: (m) => formatDate(m.tanggal) },
            { key: "label", header: "Mutasi", mobile: "title", lebar: 190, render: (m) => (
              // KODE Task 7 — ganti grade: saldo barang berpindah, stok gudang tetap.
              <b className={movTone(m.ganti_varian ? "pindah" : m.arah).color} title={m.ganti_varian ? "Ganti grade, stok gudang tetap" : undefined}>{m.label}</b>) },
            { key: "dokumen", header: "Dokumen", render: (m) => (m.dokumen
              ? <DocLink docType={m.dokumen_link?.doc_type} docId={m.dokumen_link?.doc_id} number={m.dokumen} link={m.dokumen_link} perms={perms} testId={`${testId}-doc-${m.id}`} />
              : <span className="text-kn-text-2">Tidak ada</span>) },
            { key: "roll_no", header: "Roll dan lot", lebar: 170, render: (m) => [m.roll_no, m.lot && `lot ${teksLot(m.lot, m.lot_label)}`].filter(Boolean).join(", ") },
            { key: "dari", header: "Dari dan ke", lebar: 170, render: (m) => ((m.dari || m.ke)
              ? <span className="inline-flex items-center gap-1" title={m.pelaku ? `Oleh ${m.pelaku}` : undefined}>{m.dari || "luar"}<ArrowRight size={12} aria-label="ke" />{m.ke || "luar"}</span> : m.pelaku || "") },
            { key: "efek_saldo", header: "Perubahan", align: "right", render: (m) => (
              <b className={Number(m.efek_saldo) < 0 ? "text-kn-danger-text" : Number(m.efek_saldo) > 0 ? "text-kn-success-text" : "text-kn-text-2"}>{signed(m.efek_saldo)}</b>) },
            { key: "saldo_berjalan", header: "Saldo", align: "right", mobile: "amount", render: (m) => <span data-testid={`${testId}-berjalan-${m.id}`}>{formatQty(m.saldo_berjalan)}</span> },
          ]} />
        <Saldo label={`Saldo akhir ${formatDate(card?.periode?.sampai || sampai)}`} testId={`${testId}-saldo-akhir`} nilai={card?.saldo_akhir} unit={unit} ada={Boolean(card)} />
        {card && Number(card.dalam_perjalanan) > 0 && (
          <p className="px-3 pb-2 text-fs-12 text-kn-text-2" data-testid={`${testId}-perjalanan`}>
            Di jalan, belum termasuk saldo: {formatQty(card.dalam_perjalanan)} {unit}
          </p>
        )}
      </div>
    </div>
  );
}
