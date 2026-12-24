/**
 * FASE G-6b — Tab **RETUR ANTAR-PT**: daftar + aksi siklus.
 *
 * Siklus yang terlihat di layar: Draf → Disetujui (jurnal pembalik terbit di dua
 * buku) → Barang Sudah Kembali (tugas gudang arah balik selesai; roll dinilai ulang
 * ke harga perolehan asli penjual).
 *
 * 23 Okt — "Rincian roll": alasan, kondisi, checklist & foto PER ROLL + Terima/Tolak per roll selama draf (izin
 * `interco.decide_rolls`; PT penjual tidak bisa menolak retur WAJIB TERIMA, R-10). Batal draf memakai ConfirmModal
 * standar (dulu overlay buatan sendiri yang tertutup bila diklik di luar kartu).
 */
import { useState } from "react";
import { CheckCircle2, Truck, Undo2, Ban, Route, ListChecks } from "lucide-react";
import { API } from "../../../services/apiClient";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { fmtDate, RETURN_STATUS_CLASS, RETURN_STATUS_LABEL } from "./intercoApi";
import ReturnChainPanel from "../../sales/ReturnChainPanel";
import ReturnRollsPanel from "../../sales/ReturnRollsPanel";
import ConfirmModal from "../../../components/ConfirmModal";
import ExportMenu from "../../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import EmptyState from "../../../components/EmptyState";   // FIX-8 — memuat ≠ kosong

/** Baris retur antar-PT → bentuk baris panel roll (sama dengan retur pelanggan). */
const toPanelItems = (r) => (r.items || []).map((it) => ({
  ...it, quantity_returned: it.quantity, unit_price_est: it.unit_price, line_total_est: it.line_subtotal,
}));

export default function IntercoReturnsPanel({ rows, canWrite, canDecideRolls, activeEntityId, onApprove, onTask, onCancel, onChanged,
  focusId = "", loading = false }) {
  const [chainFor, setChainFor] = useState("");
  const [rollsFor, setRollsFor] = useState("");
  const [askCancel, setAskCancel] = useState(null);
  const rollsRow = rows.find((x) => x.id === rollsFor);

  return (
    <div className="space-y-3">
      <div className="text-fs-13 text-kn-text-2">
        Retur antar-PT adalah jalan resmi ketika barangnya <b>sudah berpindah</b>
        {" "}(pembatalan dokumen sengaja ditolak saat itu). Setiap retur menerbitkan
        nota retur di PT pembeli dan nota kredit di PT penjual — dokumen kembar,
        jurnalnya berpasangan di dua buku.
      </div>
      <div className="kn-list-toolbar justify-end">
        <ExportMenu dataset="interco_returns" label="retur-antar-pt" testId="interco-returns-export"
          requires={["interco_finance", "view"]} sort={[{ key: "created_at", dir: "desc" }]} />
      </div>

      <div className="rounded-xl border border-kn-divider bg-white overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-fs-13" data-testid="interco-returns-table">
            <thead className="bg-kn-neutral-soft text-kn-neutral whitespace-nowrap">
              <tr>
                <th className="text-left px-4 py-3 font-medium">Nomor</th>
                <th className="text-left px-4 py-3 font-medium">Peran</th>
                <th className="text-left px-4 py-3 font-medium">Atas Transaksi</th>
                <th className="text-left px-4 py-3 font-medium">Barang</th>
                <th className="text-right px-4 py-3 font-medium">Nilai</th>
                <th className="text-left px-4 py-3 font-medium">Status</th>
                <th className="text-left px-4 py-3 font-medium">Barang Fisik</th>
                <th className="text-right px-4 py-3 font-medium">Aksi</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-kn-divider">
              {/* FIX-8 (B1b UI-50) — selama memuat: "Memuat retur antar-PT…", bukan "Belum ada retur antar-PT". */}
              {rows.length === 0 && loading && <EmptyState asRow colSpan={8} kind="loading" what="retur antar-PT" testId="interco-returns-loading" />}
              {rows.length === 0 && !loading && (
                <tr><td colSpan={8} className="px-4 py-10 text-center text-kn-text-2">
                  Belum ada retur antar-PT. Retur dibuat dari menu <b>Akuntansi &amp; Pajak › Antar Entitas (Grup)</b>:
                  tekan tombol <b>Retur</b> pada transaksi yang barangnya sudah berpindah.
                </td></tr>
              )}
              {rows.map((r) => (
                <tr key={r.id} data-testid={`interco-ret-${r.id}`} className={`hover:bg-kn-neutral-soft ${r.id === focusId ? "row-focus" : ""}`}>
                  <td className="px-4 py-3">
                    {/* G1-32 — nomor tidak patah 2 baris. */}
                    <div className="font-medium text-kn-text whitespace-nowrap">{r.number}</div>
                    <div className="text-fs-12 text-kn-text-2 whitespace-nowrap">↔ {r.counterpart_number}</div>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex px-2 py-0.5 rounded text-fs-12 ${
                      r.role === "returner" ? "bg-kn-action-soft text-kn-action"
                                            : "bg-kn-special-soft text-kn-action"}`}>
                      {r.role === "returner" ? "Mengembalikan" : "Menerima kembali"}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="text-kn-text">{r.origin_number}</div>
                    <div className="text-fs-12 text-kn-text-2">{fmtDate(r.doc_date)}</div>
                    {/* E9.6 — sambungan ke retur PELANGGAN yang memicu retur ini. */}
                    {r.source_sales_return_number && (
                      <div data-testid={`interco-ret-source-sr-${r.id}`}
                           className="mt-0.5 text-fs-12 text-kn-warning-text bg-kn-warning-soft border border-kn-divider rounded px-1.5 py-0.5 w-fit">
                        dari retur pelanggan {r.source_sales_return_number}
                      </div>
                    )}
                    <div className="mt-1 flex flex-wrap gap-x-3">
                      <button data-testid={`interco-ret-chain-${r.id}`}
                              onClick={() => { setChainFor(chainFor === r.id ? "" : r.id); setRollsFor(""); }}
                              className="inline-flex items-center gap-1 text-fs-12 text-kn-action hover:underline">
                        <Route size={11} /> {chainFor === r.id ? "Sembunyikan" : "Jejak Retur"}
                      </button>
                      <button data-testid={`interco-ret-rolls-${r.id}`}
                              onClick={() => { setRollsFor(rollsFor === r.id ? "" : r.id); setChainFor(""); }}
                              className="inline-flex items-center gap-1 text-fs-12 text-kn-action hover:underline">
                        <ListChecks size={11} /> {rollsFor === r.id ? "Tutup rincian" : "Rincian roll"}
                      </button>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    {/* G1-32 — nama barang + SKU kecil (dulu hanya kode SKU). */}
                    {(r.items || []).map((it) => (
                      <div key={it.product_id} className="text-fs-12 text-kn-neutral">
                        <span className="font-medium">{it.product_name || it.sku}</span>
                        {it.product_name && it.sku ? <span className="ml-1 text-fs-12 text-kn-text-2">{it.sku}</span> : null}
                        {" "}· {formatQty(it.quantity)} {it.unit}
                      </div>
                    ))}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums font-medium text-kn-text">
                    {formatCurrency(r.grand_total)}
                    {r.tax_apply && (
                      <div className="text-fs-12 text-kn-text-2">incl. PPN {r.tax_rate}%</div>
                    )}
                    {/* FASE E-9 (E9.4) — nilai UANG retur bisa berbeda dari nilai BARANG
                        yang benar-benar berpindah: barang hasil retur pelanggan yang
                        rusak sudah dihapus-bukukan menjadi Rp 0. Finance harus melihat
                        selisih ini, bukan menemukannya belakangan di buku besar. */}
                    {r.status === "completed" && Math.abs(Number(r.goods_value_gap || 0)) > 0.01 && (
                      <div data-testid={`interco-ret-gap-${r.id}`}
                           className="mt-1 text-fs-12 text-left text-kn-warning-text bg-kn-warning-soft border border-kn-divider rounded px-1.5 py-1">
                        Nilai barang yang berpindah {formatCurrency(r.goods_out_value || 0)} —
                        beda {formatCurrency(r.goods_value_gap)} dari nilai retur karena
                        barangnya sudah dihapus-bukukan saat retur pelanggan.
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex px-2 py-0.5 rounded text-fs-12 ${
                      RETURN_STATUS_CLASS[r.status] || ""}`}>
                      {RETURN_STATUS_LABEL[r.status] || r.status}
                    </span>
                    {r.reason && (
                      <div className="text-fs-12 text-kn-text-2 mt-0.5 max-w-[220px]">{r.reason}</div>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {r.warehouse_transfer_code ? (
                      <div className="text-fs-12">
                        <div className="inline-flex items-center gap-1 text-kn-neutral">
                          <Truck size={12} /> {r.warehouse_transfer_code}
                        </div>
                        <div className={r.warehouse_transfer_status === "completed"
                          ? "text-kn-success-text" : "text-kn-warning-text"}>
                          {r.warehouse_transfer_status === "completed"
                            ? "sudah kembali" : "menunggu gudang"}
                        </div>
                      </div>
                    ) : (
                      <span className="text-fs-12 text-kn-text-2">belum dikirim balik</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-1">
                      {canWrite && r.status === "draft" && r.role === "returner" && (
                        <>
                          <button onClick={() => onApprove?.(r)}
                                  data-testid={`interco-ret-approve-${r.id}`}
                                  title="Setujui retur (pembuat ≠ penyetuju)"
                                  className="inline-flex items-center gap-1 px-2.5 py-1 text-fs-12 rounded-md border border-kn-action text-kn-action bg-white hover:bg-kn-action-soft">
                            <CheckCircle2 size={12} /> Setujui
                          </button>
                          <button onClick={() => setAskCancel(r)}
                                  data-testid={`interco-ret-cancel-${r.id}`}
                                  title="Batalkan draf retur"
                                  className="inline-flex items-center gap-1 px-2 py-1 text-fs-12 rounded-md text-kn-danger-text hover:bg-kn-danger-soft">
                            <Ban size={12} />
                          </button>
                        </>
                      )}
                      {canWrite && r.status === "approved" && r.role === "returner"
                        && !r.warehouse_transfer_id && (
                        <button onClick={() => onTask?.(r)}
                                data-testid={`interco-ret-task-${r.id}`}
                                title="Kirim barangnya kembali lewat gudang"
                                className="inline-flex items-center gap-1.5 px-2.5 py-1 text-fs-12 rounded-md border border-kn-action text-kn-action bg-white hover:bg-kn-action-soft">
                          <Truck size={12} /> Tugas Gudang Balik
                        </button>
                      )}
                      {r.status === "approved" && r.warehouse_transfer_id
                        && r.warehouse_transfer_status !== "completed" && (
                        <span className="text-fs-12 text-kn-warning-text"
                              data-testid={`interco-ret-waiting-${r.id}`}>
                          Menunggu gudang menyetujui
                        </span>
                      )}
                      {r.status === "completed" && (
                        <span className="inline-flex items-center gap-1 text-fs-12 text-kn-success-text"
                              data-testid={`interco-ret-done-${r.id}`}>
                          <Undo2 size={12} /> selesai
                        </span>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {chainFor && (
                <tr data-testid={`interco-ret-chain-row-${chainFor}`}>
                  <td colSpan={8} className="px-4 py-3 bg-kn-neutral-soft">
                    <ReturnChainPanel docId={chainFor} />
                  </td>
                </tr>
              )}
              {rollsRow && (
                <tr data-testid={`interco-ret-rolls-row-${rollsRow.id}`}>
                  <td colSpan={8} className="px-4 py-3 bg-kn-neutral-soft">
                    <ReturnRollsPanel ret={rollsRow} items={toPanelItems(rollsRow)} fullView
                      title={`Roll retur ${rollsRow.number}`} testId={`interco-ret-rolls-panel-${rollsRow.id}`}
                      estimatedValue={rollsRow.subtotal}
                      canDecide={rollsRow.status === "draft" && !!canDecideRolls}
                      canReject={!(rollsRow.mandatory_accept && activeEntityId === rollsRow.seller_entity_id)}
                      decideUrl={`${API}/interco/returns/${rollsRow.id}/roll-decisions`}
                      attachmentHref={(a) => `${API}/interco/returns/${rollsRow.id}/attachments/${a.id}/download`}
                      hint="Roll yang ditolak keluar dari kedua dokumen kembar & tetap di gudang PT pembeli. Roll tanpa keputusan ikut disetujui."
                      valueLabel="Nilai retur sebelum PPN (harga internal antar-PT)"
                      onChanged={onChanged} />
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <ConfirmModal
        open={!!askCancel}
        title={`Batalkan draf retur ${askCancel?.number || ""}`}
        message="Hanya draf yang bisa dibatalkan — retur yang sudah disetujui jurnalnya sudah hidup di dua buku."
        confirmLabel="Batalkan Retur"
        danger
        withReason
        reasonMinLength={5}
        reasonLabel="Alasan pembatalan"
        reasonPlaceholder="Alasan pembatalan (minimal 5 huruf)"
        onConfirm={async (reason) => { await onCancel?.(askCancel, (reason || "").trim()); setAskCancel(null); }}
        onCancel={() => setAskCancel(null)}
        testId="interco-ret-cancel-modal"
      />
    </div>
  );
}
