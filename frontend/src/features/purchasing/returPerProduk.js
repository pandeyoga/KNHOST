// G1-I (X1-20) — hasil pemilih roll retur beli → baris form. Satu baris retur = satu produk, sedangkan roll PO yang
// grade-nya turun sesudah QC tercatat di varian lain: roll itu menjadi baris sendiri (digabung ke baris varian yang sudah
// ada), bukan dicampur ke baris produk PO.
import { emptyClaim } from "../sales/ReturnRollClaims";

function isi(item, rolls) {
  const costs = rolls.map((r) => Number(r.unit_cost || 0)).filter((c) => c > 0);
  const rata = costs.length ? Math.round((costs.reduce((a, c) => a + c, 0) / costs.length) * 100) / 100 : null;
  const total = rolls.reduce((a, r) => a + Number(r.qty_remaining || 0), 0);
  return {
    ...item,
    roll_ids: rolls.map((r) => r.roll_id),
    rolls: rolls.map((r) => ({ roll_id: r.roll_id, roll_no: r.roll_no, lot: r.lot, qty_remaining: r.qty_remaining,
      unit_cost: r.unit_cost })),
    // Isian per roll yang sudah diketik dipertahankan untuk roll yang tetap dipilih.
    claims: Object.fromEntries(rolls.map((r) => [r.roll_id, (item.claims || {})[r.roll_id]
      || { ...emptyClaim({ remaining: r.qty_remaining }), condition: item.condition === "damaged" ? "damaged" : "ok" }])),
    quantity: rolls.length ? String(Math.round(total * 10000) / 10000) : item.quantity,
    price: rolls.length && rata != null ? String(rata) : item.price,   // tampilan sampai jawaban server datang (`/purchase-returns/price`)
  };
}

export function pakaiRoll(items, index, dipilih) {
  const utama = items[index];
  const milik = (r) => r.product_id || utama.product_id;
  const lain = new Map();
  dipilih.filter((r) => milik(r) !== utama.product_id)
    .forEach((r) => lain.set(milik(r), [...(lain.get(milik(r)) || []), r]));
  const sendiri = dipilih.filter((r) => milik(r) === utama.product_id);
  // Semua roll terpilih dari satu varian lain → baris ini sendiri yang pindah ke varian itu.
  const pindah = !sendiri.length && lain.size === 1 && !items.some((it, i) => i !== index && lain.has(it.product_id))
    ? [...lain.keys()][0] : "";
  if (pindah) return items.map((it, i) => (i === index ? isi({ ...it, product_id: pindah }, lain.get(pindah)) : it));
  const hasil = items.map((it, i) => {
    if (i === index) return isi(it, sendiri);
    const tambah = lain.get(it.product_id);
    if (!tambah) return it;
    lain.delete(it.product_id);
    const ada = new Set(it.roll_ids || []);
    return isi(it, [...(it.rolls || []), ...tambah.filter((r) => !ada.has(r.roll_id))]);
  });
  const baru = [...lain].map(([pid, rolls]) => isi(
    { ...utama, product_id: pid, quantity: "", price: "", claims: {} }, rolls));
  return [...hasil.slice(0, index + 1), ...baru, ...hasil.slice(index + 1)];
}
