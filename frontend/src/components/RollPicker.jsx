import { useCallback, useEffect, useMemo, useState } from "react";
import { Check } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { apiErrorText } from "../utils/apiError";
import { formatCurrency, formatQty } from "../utils/formatters";
import { canSeeSourcing } from "../utils/sourcingVisibility";
import { FIXED_LENGTH_FACTORS } from "../utils/uom";
import Button from "./Button";
import DrafPerbaikan from "./DrafPerbaikan";
import EmptyState from "./EmptyState";
import FilterSelect from "./FilterSelect";
import { daftarKota } from "./KotaSelect";
import MakloonLockBadge from "./MakloonLockBadge";
import PilihRoll from "./PilihRoll";
import RollCheckChips from "./RollCheckChips";
import { useSites } from "./SiteSelect";
import { useEntityScope } from "../context/EntityScopeContext";
import { DI_BAWAH_BATAS, GRADE_KOSONG } from "../utils/batasMutu";

/** K-7 — umur roll (hari) sejak diterima; null bila tanggal tidak ada. */
const rollAgeDays = (iso) => { if (!iso) return null; const d = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000); return Number.isFinite(d) && d >= 0 ? d : null; };

const PAGE_SIZE = 8;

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

/** Roll di kota jualan dulu; kota lain tetap bisa dipilih (stok satu PT boleh dikirim dari kota lain). */
function PilihKota({ value, onChange }) {
  const kota = daftarKota(useSites());
  if (kota.length < 2) return null;
  return <FilterSelect testId="roll-picker-city" ariaLabel="Kota gudang" value={value} onChange={onChange}
    options={[{ key: "", label: "Semua kota" }, ...kota.map((k) => ({ key: k.key, label: k.name }))]} />;
}

/**
 * RollPicker — "Beli per roll": daftar roll yang tersedia (tertua dulu, berhalaman), pilih banyak, roll utuh.
 * `city` = kota jualan: daftar mulai dari kota itu dan bisa diganti. Memanggil onConfirm(rollLines, snapshot, totalQty).
 */
export default function RollPicker({ productId, entityId, unitPrice = 0, baseUnit = "meter", onConfirm, warehouseId = "", city = "", customerId = "", confirmLabel = "", showOwner, showDual = false }) {
  const ownerVisible = showOwner ?? canSeeSourcing();
  const [page, setPage] = useState(0);
  const [kota, setKota] = useState(city);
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
                  customer_id: customerId || undefined, city: (!warehouseId && kota) || undefined, sort: "fefo", skip: p * PAGE_SIZE, limit: PAGE_SIZE },
      });
      setData(res.data || { items: [], total: 0 });
    } catch (e) {
      setError(apiErrorText(e, "Daftar roll gagal dimuat."));
      setData({ items: [], total: 0 });
    } finally { setLoading(false); }
  }, [productId, entityId, warehouseId, kota, customerId]);   // KN-D23 — ganti gudang WAJIB memuat ulang

  // KN-D23 — gudang berganti: buang pilihan roll gudang lama & kembali ke halaman awal.
  useEffect(() => { setSelected({}); setPage(0); }, [warehouseId]);
  useEffect(() => { load(page); }, [load, page]);
  const gantiKota = (k) => { setKota(k); setPage(0); };   // roll yang sudah dipilih tetap terpilih

  const satuan = unitShort(data.base_unit || baseUnit);
  const totalPages = Math.max(1, Math.ceil((data.total || 0) / PAGE_SIZE));
  const selList = useMemo(() => Object.values(selected), [selected]);
  const totalQty = useMemo(() => selList.reduce((s, r) => s + Number(r.length_remaining || 0), 0), [selList]);
  const subtotal = Math.round(totalQty * unitPrice * 100) / 100;
  const hasCross = selList.some((r) => r.is_cross_entity);

  // Milik PT pesanannya dulu, milik PT lain di kelompoknya sendiri. Nama PT lain hanya bagi yang memutuskan pemenuhan atau yang ditugaskan di PT itu.
  const { entities } = useEntityScope() || {};
  const milik = data.milik;
  const namaPt = (r) => (!r.is_cross_entity ? milik.nama : ownerVisible || (entities || []).some((e) => e.id === r.owner_entity_id) ? r.owner_entity_name : "");
  const jumlahLain = milik ? data.total - milik.roll : 0;
  const kepala = (r, i) => {
    if (!milik) return null;
    const nama = namaPt(r), lalu = data.items[i - 1];
    if (lalu && (lalu.owner_entity_id === r.owner_entity_id || (lalu.is_cross_entity && !nama && !namaPt(lalu)))) return null;
    const n = r.is_cross_entity && !nama ? jumlahLain : milik.jumlah[r.owner_entity_id];
    return { cross: r.is_cross_entity, teks: `Milik ${nama || "PT lain di grup"}, ${formatQty(n)} roll` };
  };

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
    <div data-testid="roll-picker" className="rounded-lg border border-kn-divider bg-kn-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-kn-divider px-3 py-2">
        <div>
          <p className="text-fs-14 font-bold">Pilih roll, yang tertua di atas</p>
          <p className="text-fs-14 tabular-nums text-kn-text-2" data-testid="roll-picker-available">
            {milik ? <>{milik.roll} roll milik {milik.nama}, tersedia {formatQty(milik.tersedia)} {satuan}{jumlahLain > 0 ? `. Milik PT lain ${jumlahLain} roll` : ""}</>
              : <>{data.total} roll ditawarkan{data.available_total != null ? ` · Tersedia ${formatQty(data.available_total)} ${satuan}` : ""}</>}
          </p>
          <PilihRoll data={data.pilih_roll} satuan={satuan} className="text-fs-14" testId="roll-picker-pilih-roll" />
        </div>
        {city && !warehouseId && <PilihKota value={kota} onChange={gantiKota} />}
      </div>
      {!!(data.supplier_refs || []).length && (
        <div data-testid="roll-picker-supplier-refs" className="border-b border-kn-divider px-3 py-1.5 text-fs-14 text-kn-text-2">
          {data.supplier_refs.map((sr, i) => (
            <p key={i}>Nama di supplier {sr.supplier_name}{sr.supplier_code ? ` (${sr.supplier_code})` : ""}: {[sr.supplier_item_name, sr.supplier_sku, sr.supplier_color_code && `warna ${sr.supplier_color_code}`].filter(Boolean).join(" · ")}</p>
          ))}
        </div>
      )}
      {/* FIX-9 (B3a SSOT-4) — cadangan makloon kini DIKUNCI per roll: panjang terkunci sudah tidak ditawarkan (roll
          bertanda "Dicadangkan makloon"). Catatan hanya untuk sisa cadangan yang BELUM terkunci (stok kurang saat
          mengunci) — itu yang masih membatasi jumlah yang boleh dipilih (server menolak bila dilewati). */}
      {Number(data.makloon_unlocked_qty ?? 0) > 0 && (
        <p className="border-b border-kn-divider bg-kn-warning-soft px-3 py-2 text-fs-14 text-kn-warning-text" data-testid="roll-picker-makloon-note">
          {formatQty(data.makloon_unlocked_qty)} {satuan} dicadangkan untuk makloon tetapi belum terkunci di roll. Jangan memilih lebih dari jumlah Tersedia di atas.
        </p>
      )}

      <div className="max-h-[320px] overflow-y-auto">
        {loading ? <EmptyState kind="loading" what="roll" testId="roll-picker-loading" />
          : error ? <EmptyState kind="error" text={error} onRetry={() => load(page)} testId="roll-picker-error" />
            : data.items.length === 0 ? (
              <EmptyState testId="roll-picker-empty" title="Tidak ada roll tersedia" text={kota && city ? "Tidak ada roll barang ini di kota yang dipilih." : "Tidak ada roll barang ini."}
                actionLabel={kota && city ? "Lihat semua kota" : undefined} onAction={kota && city ? () => gantiKota("") : undefined} />
            ) : (
              <ul className="divide-y divide-kn-divider">
                {data.items.map((r, i) => {
                  const grup = kepala(r, i);
                  const on = !!selected[r.id];
                  const umur = rollAgeDays(r.created_at);
                  return (
                    <li key={r.id} data-testid={`roll-row-${r.id}`}>
                      {grup && (
                        <p className="bg-kn-app px-3 py-1.5 text-fs-14 text-kn-text-2" data-testid={`roll-grup-${r.owner_entity_id}`}>
                          <b className="text-kn-text">{grup.teks}</b>{grup.cross && <span className="block">Hanya usulan. Admin Sales yang memutuskan cara pemenuhannya.</span>}
                        </p>
                      )}
                      <button type="button" role="checkbox" aria-checked={on} disabled={!!r.di_bawah_batas || !!r.grade_belum_diisi} onClick={() => toggle(r)} data-testid={`roll-toggle-${r.id}`}
                        className={`flex min-h-touch w-full items-start gap-3 px-3 py-2.5 text-left disabled:cursor-not-allowed disabled:opacity-60 ${on ? "bg-kn-info-soft" : "hover:bg-kn-app"}`}>
                        <span aria-hidden="true" className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded border ${on ? "border-kn-action bg-kn-action text-white" : "border-kn-divider-strong bg-kn-surface"}`}>
                          {on && <Check size={14} />}
                        </span>
                        <span className="min-w-0 flex-1 text-fs-14 text-kn-text-2">
                          <span className="block break-words font-semibold text-kn-text">{r.roll_no || r.id}
                            {/* PP-17 — mutunya berbeda dari kode barangnya: disebut sebelum rollnya dipilih */}
                            {r.beda_mutu && <span data-testid={`roll-grade-${r.id}`} className="ml-1.5 text-kn-warning-text">{r.grade_label || "Mutunya lain dari kodenya"}</span>}</span>
                          <span className="block">
                            Lot {r.lot || "belum ada"}
                            {r.dye_lot && r.dye_lot !== r.lot && <span data-testid={`roll-dye-lot-${r.id}`}> · celup {r.dye_lot}</span>}
                            {umur != null && <span data-testid={`roll-age-${r.id}`} className={umur > 180 ? "font-semibold text-kn-warning-text" : ""}> · {umur} hari</span>}
                          </span>
                          <span className="block">{r.warehouse_name}{ownerVisible && (
                            <span data-testid={`roll-badge-${r.is_cross_entity ? "cross" : "own"}-${r.id}`} className={r.is_cross_entity ? "text-kn-warning-text" : ""}> · {r.owner_entity_name}{r.is_cross_entity ? " · transfer" : ""}</span>)}</span>
                          {(r.di_bawah_batas || r.grade_belum_diisi) && <span data-testid={`roll-batas-${r.id}`} className="block font-semibold text-kn-warning-text">{r.di_bawah_batas ? DI_BAWAH_BATAS : GRADE_KOSONG}</span>}
                          <span className="flex flex-wrap items-center gap-1">
                            <RollCheckChips roll={r} testId={`roll-check-${r.id}`} />
                            <MakloonLockBadge roll={r} unit={satuan} />
                            <DrafPerbaikan roll={r} />
                          </span>
                        </span>
                        <span className="shrink-0 text-right">
                          <span className="block text-fs-14 font-bold tabular-nums" data-testid={`roll-len-${r.id}`}>{formatQty(r.length_remaining)} {satuan}</span>
                          {showDual && <span className="block text-fs-12 text-kn-text-2" data-testid={`roll-dual-${r.id}`}>{dualLen(r.length_remaining, data.base_unit || baseUnit)}</span>}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
      </div>

      {totalPages > 1 && (
        <div className="flex items-center justify-between border-t border-kn-divider px-3 py-2">
          <Button testId="roll-picker-prev" disabled={page <= 0 || loading} onClick={() => setPage((p) => Math.max(0, p - 1))}>Sebelumnya</Button>
          <span className="text-fs-14 tabular-nums text-kn-text-2">Halaman {page + 1} dari {totalPages}</span>
          <Button testId="roll-picker-next" disabled={page >= totalPages - 1 || loading} onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}>Berikutnya</Button>
        </div>
      )}

      <div className="border-t border-kn-divider px-3 py-3">
        {hasCross && (
          <p data-testid="roll-picker-cross-note" className="mb-2 rounded-md bg-kn-warning-soft px-2 py-1.5 text-fs-14 text-kn-warning-text">
            Sebagian roll milik PT lain. Pilihan ini dicatat sebagai usulan; Admin Sales yang memutuskan cara pemenuhannya.
          </p>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 text-fs-14">
          <span className="text-kn-text-2">
            <b data-testid="roll-picker-count" className="text-kn-text">{selList.length}</b> roll dipilih ·{" "}
            <b data-testid="roll-picker-total-qty" className="tabular-nums text-kn-text">{formatQty(Math.round(totalQty * 100) / 100)} {satuan}</b>
          </span>
          <b className="tabular-nums" data-testid="roll-picker-subtotal">{unitPrice ? formatCurrency(subtotal) : showDual ? dualLen(totalQty, data.base_unit || baseUnit) : ""}</b>
        </div>
        <Button jenis="utama" testId="roll-picker-confirm" disabled={!selList.length} onClick={confirm} className="mt-2 w-full">
          {confirmLabel || `Tambah ${selList.length || ""} roll ke keranjang`.replace("  ", " ")}
        </Button>
      </div>
    </div>
  );
}
