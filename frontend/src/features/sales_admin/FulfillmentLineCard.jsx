import { useState } from "react";
import DrafPerbaikan from "../../components/DrafPerbaikan";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import DecimalInput from "../../components/DecimalInput";
import { parseDecimal } from "../../utils/decimalInput";
import { kalimatBatasMutu } from "../../utils/batasMutu";

const num = (v) => Math.max(0, parseDecimal(v) || 0);

// UAT 24 Okt (audit UI tahap 2) — G2-07: grid 2 kolom (bukan flex-wrap) → isian qty + "maks" selalu di kanan
// walau petunjuk gudang panjang; satuan tampil di samping isian.
function QtyRow({ label, hint, max, value, onChange, testId, unit = "" }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 py-1">
      <div className="min-w-0">
        <p className="text-fs-12 font-semibold text-kn-text">{label}</p>
        {hint && <p className="text-fs-12 text-kn-text-2">{hint}</p>}
      </div>
      <div className="flex items-center gap-1.5">
        <DecimalInput data-testid={testId} min={0} className="field !h-8 w-[96px] text-right text-fs-12"
          aria-label={`${label}${unit ? ` (${unit})` : ""}`}
          value={value || ""} placeholder="0" disabled={max <= 0} onChange={(v) => onChange(num(v))} />
        {unit && <span className="w-9 text-fs-12 text-kn-text-2" data-testid={`${testId}-unit`}>{unit}</span>}
        <button type="button" data-testid={`${testId}-max`} disabled={max <= 0} onClick={() => onChange(max)}
          className="rounded-full border border-kn-divider px-2 py-0.5 text-fs-12 font-medium text-kn-action disabled:opacity-40">maks</button>
      </div>
    </div>
  );
}

/** Trial 22 Okt (E5, keputusan pemilik) — PILIH ROLL seperti di halaman pesanan (dulu jumlah diketik bebas).
 *  Qty = jumlah panjang roll terpilih (dibatasi sisa kekurangan; roll terakhir dipotong saat dicadangkan). */
function RollPick({ rolls = [], picked = [], onChange, testId, unit }) {
  const [open, setOpen] = useState(picked.length > 0);
  if (!rolls.length) return null;
  const toggle = (id) => onChange(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id]);
  return (
    <div className="-mt-0.5 mb-1">
      <button type="button" data-testid={`${testId}-toggle`} onClick={() => setOpen((o) => !o)}
        className="text-fs-12 font-semibold text-kn-action">{open ? "Sembunyikan roll" : `Pilih roll (${rolls.length} tersedia)`}{picked.length ? ` · ${picked.length} dipilih` : ""}</button>
      {open && (
        <div data-testid={`${testId}-list`} className="mt-1 max-h-[180px] overflow-y-auto rounded-lg border border-kn-divider">
          {rolls.map((r) => {
            // UAT 24 Okt (P10.6) — roll di gudang khusus PT penjual tidak bisa langsung berganti pemilik.
            const blocked = r.usable === false;
            return (
              <label key={r.id} className={`flex items-center gap-2 border-b border-kn-divider px-2 py-1 text-fs-12 last:border-0 ${blocked ? "cursor-not-allowed opacity-60" : "cursor-pointer"}`}>
                <input type="checkbox" data-testid={`${testId}-roll-${r.id}`} disabled={blocked && !picked.includes(r.id)}
                  checked={picked.includes(r.id)} onChange={() => toggle(r.id)} />
                <span className="font-semibold">{r.roll_no}</span>
                <span className="tabular-nums">{formatQty(r.length_remaining)} {r.unit || unit}</span>
                <span className="text-kn-text-2">lot {r.lot || "—"}{r.grade ? ` · grade ${r.grade}` : ""} · {r.site_name && !String(r.warehouse_name || "").startsWith(r.site_name) ? `${r.site_name} · ` : ""}{r.warehouse_name}</span>
                <DrafPerbaikan roll={r} />
                {blocked && <span data-testid={`${testId}-roll-${r.id}-blocked`} className="ml-auto rounded-full bg-kn-warning-soft px-1.5 text-fs-12 font-medium text-kn-warning-text">gudang khusus PT ini, pindahkan dulu</span>}
              </label>
            );
          })}
        </div>
      )}
    </div>
  );
}

function PriceState({ line, o, canSet, onPrice, requested }) {
  const key = `${line.product_id}-${o.entity_id}`;
  if (o.price_ready) {
    return <p data-testid={`fulfill-ic-price-${key}`} className="-mt-0.5 mb-1 text-fs-12 text-kn-success-text">Harga internal {formatCurrency(o.unit_price)} / {line.unit}</p>;
  }
  return (
    <div className="-mt-0.5 mb-1 flex flex-wrap items-center gap-1.5">
      <span data-testid={`fulfill-ic-price-missing-${key}`} className="rounded-full bg-kn-warning-soft px-2 py-0.5 text-fs-12 font-medium text-kn-warning-text">Belum ada harga internal</span>
      {canSet ? (
        <button type="button" data-testid={`fulfill-create-price-${key}`} onClick={() => onPrice("create", o)}
          className="rounded-full border border-kn-action-soft bg-kn-action-soft px-2 py-0.5 text-fs-12 font-medium text-kn-action">Buat harga internal</button>
      ) : (
        <button type="button" data-testid={`fulfill-request-price-${key}`} disabled={requested} onClick={() => onPrice("request", o)}
          className="rounded-full border border-kn-divider px-2 py-0.5 text-fs-12 font-medium text-kn-neutral disabled:opacity-50">{requested ? "Permintaan terkirim" : "Minta harga internal"}</button>
      )}
    </div>
  );
}

/** Satu baris kekurangan: qty dari stok · per PT lain · PO supplier · tunggu barang datang. */
export default function FulfillmentLineCard({ line, value, onChange, canSetPrice, onPrice, requested = {} }) {
  const v = value || { stock: 0, reorder: 0, wait: 0, ic: {}, stockRolls: [], icRolls: {} };
  const sumOf = (rolls, ids) => Math.round(rolls.filter((r) => ids.includes(r.id)).reduce((s, r) => s + Number(r.length_remaining || 0), 0) * 100) / 100;
  const used = v.stock + v.reorder + v.wait + Object.values(v.ic).reduce((s, q) => s + q, 0);
  const left = Math.round((line.backorder_qty - used) * 100) / 100;
  // G1-D — toko "wajib satu lot": stok dari lot lain tidak ditawarkan sebelum toko setuju (`own_lot` dihitung server).
  const lotLain = Number(line.own_lot?.blocked_qty || 0);
  const stokBoleh = lotLain > 0 ? Number(line.own_lot.usable_qty || 0) : line.own_available;
  const room = (cur) => Math.max(0, Math.round((left + cur) * 100) / 100);
  const pid = line.product_id;
  const proposed = new Set((line.proposal || []).map((p) => p.entity_id));
  return (
    <div className="rounded-xl border border-kn-divider bg-white p-3" data-testid={`fulfill-line-${pid}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-kn-divider pb-2">
        <p className="text-fs-13 font-semibold">{line.product_name} <span className="text-fs-12 text-kn-text-2">{line.sku}</span></p>
        <p className="text-fs-12">Kekurangan <b data-testid={`fulfill-short-${pid}`}>{formatQty(line.backorder_qty)} {line.unit}</b>
          {line.planned_qty > 0 && <span className="ml-2 text-kn-warning-text">· sudah direncanakan sebelumnya {formatQty(line.planned_qty)}</span>}</p>
      </div>
      <QtyRow label="Ambil dari stok sendiri" testId={`fulfill-stock-${pid}`} value={v.stock} unit={line.unit}
        max={Math.min(stokBoleh, room(v.stock))} onChange={(q) => onChange({ ...v, stock: q })}
        hint={line.own_by_warehouse.length ? line.own_by_warehouse.map((w) => `${w.warehouse_name} ${formatQty(w.available_qty)}`).join(" · ") : "Tidak ada stok tersedia di entitas penjual."} />
      {lotLain > 0 && (
        <p data-testid={`fulfill-lot-note-${pid}`} className="mb-1 rounded-md bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text">
          Toko ini wajib satu lot. {formatQty(lotLain)} {line.unit} ada di lot lain dan baru bisa dipakai sesudah {line.own_lot.can_record === false
            ? "toko setuju. Minta sales mencatat persetujuan toko." : "persetujuan toko dicatat di detail pesanan."}
        </p>
      )}
      {Number(line.mutu_tahan_qty || 0) + Number(line.belum_diisi_qty || 0) > 0 && (
        <p data-testid={`fulfill-mutu-${pid}`} className="mb-1 rounded-md bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text">
          {kalimatBatasMutu(line.mutu_tahan_qty, line.unit, line.belum_diisi_qty)}{Number(line.mutu_tahan_qty) > 0 && " Bila toko setuju, ubah batasnya di Aturan grade pelanggan dan tulis alasannya."}
        </p>
      )}
      {line.city_note && <p data-testid={`fulfill-city-note-${pid}`} className="mb-1 text-fs-12 text-kn-text-2">{line.city_note}</p>}
      <RollPick rolls={line.own_rolls} picked={v.stockRolls || []} unit={line.unit} testId={`fulfill-stock-pick-${pid}`}
        onChange={(ids) => onChange({ ...v, stockRolls: ids, stock: ids.length ? Math.min(sumOf(line.own_rolls || [], ids), room(v.stock)) : 0 })} />
      {line.other_entities.map((o) => (
        <div key={o.entity_id}>
          <QtyRow label={`Transfer dari ${o.entity_name}`} testId={`fulfill-ic-${pid}-${o.entity_id}`} unit={line.unit}
            value={v.ic[o.entity_id]} max={o.price_ready === false ? 0 : Math.min(o.usable_available ?? o.available, room(v.ic[o.entity_id] || 0))}
            hint={`Bisa diambil ${formatQty(o.usable_available ?? o.available)} (gudang bersama)${o.needs_move > 0 ? ` · ${formatQty(o.needs_move)} di gudang khusus ${o.entity_name}, pindahkan dulu lewat Transfer Gudang` : ""}${proposed.has(o.entity_id) ? " · diusulkan sales (roll pilihan)" : ""}${((v.icRolls || {})[o.entity_id] || []).length ? " · roll pilihan dikirim utuh, kelebihannya jadi stok PT ini" : ""}`}
            onChange={(q) => onChange({ ...v, ic: { ...v.ic, [o.entity_id]: q } })} />
          {Number(o.mutu_tahan_qty || 0) + Number(o.belum_diisi_qty || 0) > 0 && <p data-testid={`fulfill-ic-mutu-${pid}-${o.entity_id}`} className="mb-1 text-fs-12 text-kn-warning-text">{kalimatBatasMutu(o.mutu_tahan_qty, line.unit, o.belum_diisi_qty)}</p>}
          <PriceState line={line} o={o} canSet={canSetPrice} onPrice={(kind, ent) => onPrice?.(kind, line, ent)}
            requested={!!requested[`${pid}-${o.entity_id}`]} />
          {o.price_ready !== false && (
            <RollPick rolls={o.rolls} picked={(v.icRolls || {})[o.entity_id] || []} unit={line.unit} testId={`fulfill-ic-pick-${pid}-${o.entity_id}`}
              onChange={(ids) => onChange({ ...v, icRolls: { ...(v.icRolls || {}), [o.entity_id]: ids },
                ic: { ...v.ic, [o.entity_id]: ids.length ? Math.min(sumOf(o.rolls || [], ids), room(v.ic[o.entity_id] || 0)) : 0 } })} />
          )}
        </div>
      ))}
      <QtyRow label="PO ke supplier (lewat PR)" testId={`fulfill-reorder-${pid}`} value={v.reorder} unit={line.unit}
        max={room(v.reorder)} onChange={(q) => onChange({ ...v, reorder: q })} hint="Membuat Permintaan Pembelian bertaut pesanan ini." />
      <QtyRow label="Tunggu barang datang" testId={`fulfill-wait-${pid}`} value={v.wait} unit={line.unit}
        max={Math.min(line.incoming_total, room(v.wait))} onChange={(q) => onChange({ ...v, wait: q })}
        hint={line.incoming_total > 0 ? `Perkiraan sisa barang masuk untuk SO ini ${formatQty(line.incoming_total)}${line.incoming_claimed_by_older > 0 ? ` (${formatQty(line.incoming_claimed_by_older)} sudah untuk SO lebih lama)` : ""}${line.promise_date ? ` · perkiraan ${formatDate(line.promise_date)}` : ""}, tidak dijamin` : line.incoming_claimed_by_older > 0 ? "Barang masuk terjadwal sudah diperkirakan untuk SO yang lebih lama." : "Tidak ada barang masuk terjadwal."} />
      <p data-testid={`fulfill-left-${pid}`} className={`mt-1 text-right text-fs-12 font-semibold ${left < -0.005 ? "text-kn-danger-text" : left > 0.005 ? "text-kn-warning-text" : "text-kn-success-text"}`}>
        {left < -0.005 ? `Melebihi kekurangan ${formatQty(-left)} ${line.unit}` : left > 0.005 ? `Sisanya tetap Pending: ${formatQty(left)} ${line.unit}` : "Terpenuhi penuh"}
      </p>
    </div>
  );
}
