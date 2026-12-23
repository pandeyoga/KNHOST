/**
 * StockCardPanel — ADAPTASI P2 (spec §6.3): Kartu Stok satu produk (+ gudang/lot) per periode — saldo awal, baris
 * mutasi FISIK naik waktu dengan saldo berjalan, saldo akhir, dan pemeriksaan diri (selisih buku). Menggantikan panel
 * "Riwayat Pergerakan" lama (`ProductHistoryPanel`, 200 mutasi terbaru tanpa saldo) di tab Stok, dan dibuka dari
 * baris ringkasan Laporan Mutasi. Des 2026 — isi jendela rincian: layar pemanggil membungkusnya dengan `DetailModal`; dulu panel di
 * samping yang menutupi kolom angka tabelnya. Sumber: `GET /api/inventory/stock-card` (`movement_report_service.kartu_stok`).
 * `balance` (opsional) = baris saldo tab Stok → angka Stok Fisik / Dipesan / Tersedia segmen itu tetap tampil.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, History, X } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatDate, todayWib } from "../../../utils/formatters";
import KNDatePicker from "../../../components/KNDatePicker";
import EmptyState, { listStateKind } from "../../../components/EmptyState";
import QtyDual from "../../../components/QtyDual";
import DocLink from "../../documents/preview/DocLink";
import { formatQty, movTone, teksLot } from "./inventoryConstants";

const awalBulan = () => `${todayWib().slice(0, 8)}01`;
const signed = (v) => `${Number(v) > 0 ? "+" : ""}${formatQty(v)}`;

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
  // Keadaan baku (sama dengan Laporan Mutasi): memuat ≠ kosong ≠ galat ≠ tanpa izin (403 → "forbidden").
  const stateKind = listStateKind({ loading: loading && !card, error, count: rows.length });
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
          <div className="grid grid-cols-3 divide-x divide-kn-divider border-b border-kn-divider text-center">
            {[["Stok fisik", balance.on_hand_qty, ""], ["Dipesan", balance.reserved_qty, "text-kn-warning-text"],
              ["Tersedia", balance.available_qty, "text-kn-success-text"]].map(([label, v, tone]) => (
              <div key={label} className="p-2">
                <p className="text-fs-12 text-kn-text-2">{label}</p>
                <p className={`text-fs-14 font-semibold tabular-nums ${tone}`}>{formatQty(v)}</p>
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 border-b border-kn-divider px-3 py-2">
          <div className="w-[150px]"><KNDatePicker value={dari} onChange={(v) => setDari(v || awalBulan())} max={sampai}
            clearable={false} data-testid={`${testId}-dari`} /></div>
          <span className="text-fs-12 text-kn-text-2">s/d</span>
          <div className="w-[150px]"><KNDatePicker value={sampai} onChange={(v) => setSampai(v || todayWib())} min={dari}
            clearable={false} data-testid={`${testId}-sampai`} /></div>
        </div>

        {(card?.peringatan || []).map((p, i) => (
          <div key={`${p.kode}-${i}`} role="alert" className="notice-bar warning m-2 text-fs-12"
            data-testid={`${testId}-peringatan-${p.kode}`}>
            <AlertTriangle size={14} aria-hidden="true" /> <span>{p.teks}</span>
          </div>
        ))}

        <div className="flex items-center justify-between bg-kn-neutral-soft px-3 py-1.5 text-fs-12">
          <span className="font-semibold text-kn-text">Saldo awal {formatDate(card?.periode?.dari || dari)}</span>
          <span className="font-semibold tabular-nums" data-testid={`${testId}-saldo-awal`}>
            {card ? <QtyDual measure={card.saldo_awal} unit={unit} /> : "—"}
          </span>
        </div>
        <div className="divide-y divide-kn-divider">
          {stateKind && <EmptyState kind={stateKind} what="mutasi fisik di periode ini" error={error} onRetry={load}
            icon={History} compact testId={`${testId}-state`} />}
          {rows.map((m) => {
            const tone = movTone(m.ganti_varian ? "pindah" : m.arah);   // KODE Task 7 — pindah varian grade
            return (
              <div key={m.id} className="px-3 py-2" data-testid={`${testId}-row-${m.id}`}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className={`text-fs-12 font-semibold ${tone.color}`}>{m.label}</p>
                    {m.ganti_varian && <p className="text-fs-12 text-kn-text-2">pindah varian grade — stok gudang tetap</p>}
                    <p className="text-fs-12 text-kn-text-2">
                      {formatDate(m.tanggal)}
                      {m.dokumen && <> · <DocLink docType={m.dokumen_link?.doc_type} docId={m.dokumen_link?.doc_id}
                        number={m.dokumen} link={m.dokumen_link} perms={perms} testId={`${testId}-doc-${m.id}`} /></>}
                      {m.roll_no && ` · ${m.roll_no}`}
                      {m.lot && ` · lot ${teksLot(m.lot, m.lot_label)}`}
                    </p>
                    {(m.dari || m.ke) && (
                      <p className="inline-flex items-center gap-1 text-fs-12 text-kn-text-2">
                        {m.dari || "—"} <ArrowRight size={11} aria-hidden="true" /> {m.ke || "—"}
                        {m.pelaku && ` · ${m.pelaku}`}
                      </p>
                    )}
                  </div>
                  <div className="shrink-0 text-right">
                    <p className={`text-fs-13 font-semibold tabular-nums ${Number(m.efek_saldo) < 0 ? "text-kn-danger-text"
                      : Number(m.efek_saldo) > 0 ? "text-kn-success-text" : "text-kn-text-2"}`}>{signed(m.efek_saldo)}</p>
                    <p className="text-fs-12 tabular-nums text-kn-text-2" data-testid={`${testId}-berjalan-${m.id}`}>
                      saldo {formatQty(m.saldo_berjalan)}
                    </p>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
        <div className="flex items-center justify-between border-t border-kn-divider bg-kn-neutral-soft px-3 py-1.5 text-fs-12">
          <span className="font-semibold text-kn-text">Saldo akhir {formatDate(card?.periode?.sampai || sampai)}</span>
          <span className="font-semibold tabular-nums" data-testid={`${testId}-saldo-akhir`}>
            {card ? <QtyDual measure={card.saldo_akhir} unit={unit} /> : "—"}
          </span>
        </div>
        {card && Number(card.dalam_perjalanan) > 0 && (
          <p className="px-3 pb-2 text-fs-12 text-kn-text-2" data-testid={`${testId}-perjalanan`}>
            Dalam perjalanan (tidak termasuk saldo): {formatQty(card.dalam_perjalanan)} {unit}
          </p>
        )}
      </div>
    </div>
  );
}
