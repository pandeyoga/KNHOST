import { useCallback, useEffect, useMemo, useState } from "react";
import axios, { API } from "../services/apiClient";
import { Layers, ChevronLeft, ChevronRight, Check, Loader2, Building2, AlertTriangle } from "lucide-react";
import { formatCurrency, formatQty } from "../utils/formatters";
import { canSeeSourcing } from "../utils/sourcingVisibility";
import { FIXED_LENGTH_FACTORS } from "../utils/uom";
import RollCheckChips from "./RollCheckChips";
import MakloonLockBadge from "./MakloonLockBadge";

/** K-7 — umur roll (hari) sejak diterima; null bila tanggal tidak ada. */
const rollAgeDays = (iso) => { if (!iso) return null; const d = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000); return Number.isFinite(d) && d >= 0 ? d : null; };

const PAGE_SIZE = 8;

/**
 * RollPicker — SALES REVAMP V2 "Beli per Roll".
 * Daftar roll available (FEFO + paginasi), multi-pilih unik (roll utuh),
 * badge entitas (pembeda) + tanda lintas-entitas. Memanggil onConfirm(rollLines, snapshot, totalQty).
 */
/** Dua satuan (aturan sales & gudang): panjang selalu ditampilkan meter ↔ yard. */
export const dualLen = (qty, unit = "meter") => {
  const n = Number(qty) || 0;
  // Cek UI UAT v3 (S10) — roll kg (rajut) dulu tampil "20,37 m ≈ 22,28 yd": berat bukan panjang.
  if (/^kg|kilo/i.test(unit || "")) return `${formatQty(n)} kg`;
  const isYd = /^y(ar)?d/i.test(unit || "");
  const m = isYd ? n * FIXED_LENGTH_FACTORS.yard : n;
  const yd = isYd ? n : n / FIXED_LENGTH_FACTORS.yard;
  return `${formatQty(m)} m ≈ ${formatQty(yd)} yd`;
};

/** Satuan jual dari master (yard/kg) — sales tidak melihat konversi meter. */
export const unitShort = (u) => (/^y(ar)?d/i.test(u || "") ? "yd" : /^kg|kilo/i.test(u || "") ? "kg" : (u || ""));

export default function RollPicker({ productId, entityId, unitPrice = 0, baseUnit = "meter", onConfirm, warehouseId = "", confirmLabel = "", showOwner, showDual = false }) {
  const ownerVisible = showOwner ?? canSeeSourcing();
  const [page, setPage] = useState(0);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState({}); // roll_id -> roll object

  const load = useCallback(async (p) => {
    setLoading(true); setError("");
    const effEntity = entityId && entityId !== "all" ? entityId : "";
    try {
      const res = await axios.get(`${API}/inventory/rolls/available`, {
        params: { product_id: productId, entity_id: effEntity, all_entities: true, warehouse_id: warehouseId || undefined,
                  sort: "fefo", skip: p * PAGE_SIZE, limit: PAGE_SIZE },
      });
      setData(res.data || { items: [], total: 0 });
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat daftar roll.");
      setData({ items: [], total: 0 });
    } finally { setLoading(false); }
  }, [productId, entityId, warehouseId]);   // KN-D23 — ganti gudang WAJIB memuat ulang

  // KN-D23 — gudang berganti: buang pilihan roll gudang lama & kembali ke halaman awal.
  useEffect(() => { setSelected({}); setPage(0); }, [warehouseId]);
  useEffect(() => { load(page); }, [load, page]);

  const totalPages = Math.max(1, Math.ceil((data.total || 0) / PAGE_SIZE));
  const selList = useMemo(() => Object.values(selected), [selected]);
  const totalQty = useMemo(() => selList.reduce((s, r) => s + Number(r.length_remaining || 0), 0), [selList]);
  const subtotal = Math.round(totalQty * unitPrice * 100) / 100;
  const hasCross = selList.some((r) => r.is_cross_entity);

  const toggle = (roll) => {
    setSelected((cur) => {
      const next = { ...cur };
      if (next[roll.id]) delete next[roll.id]; else next[roll.id] = roll;
      return next;
    });
  };

  const confirm = () => {
    if (!selList.length) return;
    const rollLines = selList.map((r) => ({ roll_id: r.id, take_qty: Number(r.length_remaining) }));
    const _unit = data.base_unit || baseUnit;
    const snapshot = selList.map((r) => ({
      roll_id: r.id, roll_no: r.roll_no, length: Number(r.length_remaining), lot: r.lot,
      owner_entity_name: r.owner_entity_name, owner_entity_id: r.owner_entity_id,
      is_cross_entity: !!r.is_cross_entity, warehouse_name: r.warehouse_name,
    }));
    onConfirm?.(rollLines, snapshot, Math.round(totalQty * 100) / 100, { unit: _unit, dual: dualLen(totalQty, _unit) });
  };

  return (
    <div data-testid="roll-picker" className="rounded-md border border-[#E5E5EA] bg-white">
      {!!(data.supplier_refs || []).length && (
        <div data-testid="roll-picker-supplier-refs" className="mb-1.5 flex flex-wrap gap-1">
          {data.supplier_refs.map((sr, i) => (
            <span key={i} className="inline-flex items-center gap-1 rounded-full bg-[#EEF4FF] px-2 py-0.5 text-[9.5px] font-semibold text-[#0058CC]" title="Nama & kode barang versi supplier">
              {sr.supplier_name}{sr.supplier_code ? ` (${sr.supplier_code})` : ""} · {sr.supplier_item_name || "—"} · {sr.supplier_sku}{sr.supplier_color_code ? ` · warna ${sr.supplier_color_code}` : ""}
            </span>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2 border-b border-[#EFF0F2] px-3 py-2">
        <Layers size={14} className="text-[#0058CC]" />
        <span className="text-[11.5px] font-bold text-[#1C1C1E]">Pilih Roll (FEFO — tertua dulu)</span>
        <span className="ml-auto text-[12px] text-[#6B6B73] tabular-nums" data-testid="roll-picker-available"
          title="Tersedia menurut definisi tunggal (dikurangi panjang dipesan potong & cadangan makloon)">
          {data.total} roll ditawarkan{data.available_total != null ? ` · Tersedia ${formatQty(data.available_total)} ${unitShort(data.base_unit || baseUnit)}` : ""}
        </span>
      </div>
      {/* FIX-9 (B3a SSOT-4) — cadangan makloon kini DIKUNCI per roll: panjang terkunci sudah tidak ditawarkan (roll
          bertanda "Dicadangkan makloon"). Catatan hanya untuk sisa cadangan yang BELUM terkunci (stok kurang saat
          mengunci) — itu yang masih membatasi jumlah yang boleh dipilih (server menolak bila dilewati). */}
      {Number(data.makloon_unlocked_qty ?? 0) > 0 && (
        <p className="border-b border-[#EFF0F2] bg-[#FFF4E5] px-3 py-1.5 text-[12px] font-semibold text-[#8C4A00]" data-testid="roll-picker-makloon-note">
          {formatQty(data.makloon_unlocked_qty)} {unitShort(data.base_unit || baseUnit)} dicadangkan untuk makloon tetapi belum terkunci di roll — tidak
          boleh dijual; pilih roll sebanyak-banyaknya senilai Tersedia di atas.
        </p>
      )}

      <div className="max-h-[280px] overflow-y-auto">
        {loading ? (
          <div data-testid="roll-picker-loading" className="flex items-center justify-center gap-2 py-8 text-[12px] text-[#6B6B73]"><Loader2 size={15} className="animate-spin" /> Memuat roll…</div>
        ) : error ? (
          <div data-testid="roll-picker-error" className="px-3 py-6 text-center text-[12px] text-[#C0392B]">{error}</div>
        ) : data.items.length === 0 ? (
          <div data-testid="roll-picker-empty" className="px-3 py-6 text-center text-[12px] text-[#8E8E93]">Tidak ada roll tersedia untuk produk ini.</div>
        ) : (
          <ul className="divide-y divide-[#F2F3F5]">
            {data.items.map((r) => {
              const on = !!selected[r.id];
              return (
                <li key={r.id} data-testid={`roll-row-${r.id}`}>
                  <button type="button" onClick={() => toggle(r)} data-testid={`roll-toggle-${r.id}`}
                    className={`flex w-full items-center gap-2.5 px-3 py-2 text-left transition ${on ? "bg-[#EAF2FF]" : "hover:bg-[#FAFBFC]"}`}>
                    <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${on ? "border-[#0058CC] bg-[#0058CC] text-white" : "border-[#C7C7CC] bg-white"}`}>
                      {on && <Check size={11} />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="text-[12px] font-semibold text-[#1C1C1E]">{r.roll_no || r.id}</span>
                        <span className="text-[10px] text-[#8E8E93]">· Lot {r.lot || "—"}</span>
                        {r.dye_lot && r.dye_lot !== r.lot && (
                          <span data-testid={`roll-dye-lot-${r.id}`} className="inline-flex items-center rounded-full bg-[#F3E8FF] px-1.5 py-0.5 text-[9px] font-bold text-[#6B219A]" title="Dye lot (celupan)">Dye {r.dye_lot}</span>
                        )}
                        {r.dye_lot && r.dye_lot === r.lot && (
                          <span data-testid={`roll-dye-lot-${r.id}`} className="text-[9px] text-[#6B219A]" title="Dye lot sama dengan lot">· dye = lot</span>
                        )}
                        {rollAgeDays(r.created_at) != null && (
                          <span data-testid={`roll-age-${r.id}`} className={`text-[9px] tabular-nums ${rollAgeDays(r.created_at) > 180 ? "font-bold text-[#B45309]" : "text-[#8E8E93]"}`} title="Umur roll sejak diterima">· {rollAgeDays(r.created_at)} hari</span>
                        )}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1">
                        <span className="text-[10.5px] text-[#6B6B73]">{r.warehouse_name}</span>
                        <RollCheckChips roll={r} testId={`roll-check-${r.id}`} />
                        <MakloonLockBadge roll={r} unit={unitShort(data.base_unit || baseUnit)} />
                        {!ownerVisible ? null : r.is_cross_entity ? (
                          <span data-testid={`roll-badge-cross-${r.id}`} className="inline-flex items-center gap-0.5 rounded-full bg-[#FFF3E0] px-1.5 py-0.5 text-[9px] font-bold text-[#9A5B00]">
                            <AlertTriangle size={9} /> {r.owner_entity_name} · transfer
                          </span>
                        ) : (
                          <span data-testid={`roll-badge-own-${r.id}`} className="inline-flex items-center gap-0.5 rounded-full bg-[#EEF1F4] px-1.5 py-0.5 text-[9px] font-semibold text-[#3C3C43]">
                            <Building2 size={9} /> {r.owner_entity_name}
                          </span>
                        )}
                      </div>
                    </div>
                    <span className="shrink-0 text-right">
                      <span className="block text-[12.5px] font-bold tabular-nums text-[#1C1C1E]" data-testid={`roll-len-${r.id}`}>{formatQty(r.length_remaining)} <span className="text-[10px] font-semibold text-[#6B6B73]">{unitShort(data.base_unit || baseUnit)}</span></span>
                      {showDual && <span className="block text-[9px] text-[#8E8E93]" data-testid={`roll-dual-${r.id}`}>{dualLen(r.length_remaining, data.base_unit || baseUnit)}</span>}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Pager */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between border-t border-[#EFF0F2] px-3 py-1.5">
          <button type="button" data-testid="roll-picker-prev" disabled={page <= 0 || loading} onClick={() => setPage((p) => Math.max(0, p - 1))}
            className="icon-button text-[11px] disabled:opacity-40"><ChevronLeft size={14} /> Sebelumnya</button>
          <span className="text-[10.5px] text-[#8E8E93] tabular-nums">Hal {page + 1}/{totalPages}</span>
          <button type="button" data-testid="roll-picker-next" disabled={page >= totalPages - 1 || loading} onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
            className="icon-button text-[11px] disabled:opacity-40">Berikutnya <ChevronRight size={14} /></button>
        </div>
      )}

      {/* Footer summary */}
      <div className="border-t border-[#EFF0F2] bg-[#FAFBFC] px-3 py-2.5">
        {hasCross && ownerVisible && (
          <p data-testid="roll-picker-cross-note" className="mb-1.5 flex items-start gap-1.5 rounded-md bg-[#FFF3E0] px-2 py-1.5 text-[10px] text-[#9A5B00]">
            <AlertTriangle size={11} className="mt-0.5 shrink-0" /> Sebagian roll milik entitas lain — dicatat sebagai usulan; Admin Sales yang memutuskan cara pemenuhannya.
          </p>
        )}
        <div className="flex items-center justify-between">
          <div className="text-[11px] text-[#6B6B73]">
            <span data-testid="roll-picker-count" className="font-semibold text-[#1C1C1E]">{selList.length}</span> roll dipilih ·{" "}
            <span data-testid="roll-picker-total-qty" className="font-semibold tabular-nums text-[#1C1C1E]">{formatQty(Math.round(totalQty * 100) / 100)} {unitShort(data.base_unit || baseUnit)}</span>
          </div>
          <div className="text-right text-[12px] font-bold tabular-nums text-[#0058CC]" data-testid="roll-picker-subtotal">{unitPrice ? formatCurrency(subtotal) : showDual ? dualLen(totalQty, data.base_unit || baseUnit) : ""}</div>
        </div>
        <button type="button" data-testid="roll-picker-confirm" disabled={!selList.length} onClick={confirm}
          className="primary-button mt-2 w-full justify-center py-2 text-[12px] disabled:opacity-50">
          <Check size={14} /> {confirmLabel || `Tambah ${selList.length || ""} Roll ke Keranjang`}
        </button>
      </div>
    </div>
  );
}
