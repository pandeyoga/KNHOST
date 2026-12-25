/** Pilihan "Gudang ▾" dari baris yang termuat (id → nama), urut nama. Nilai terpilih yang hilang dari daftar tetap
 *  ditawarkan supaya dropdown tidak menampilkan "(tidak ada di daftar)" sesudah saringan lain berubah. */
export function warehouseOptions(rows, selected = "") {
  const names = new Map();
  (rows || []).forEach((r) => {
    if (r.warehouse_id && !names.has(r.warehouse_id)) names.set(r.warehouse_id, r.warehouse_name || "Gudang tanpa nama");
  });
  if (selected && !names.has(selected)) names.set(selected, "Gudang terpilih (tidak ada di daftar ini)");
  const list = [...names].map(([value, label]) => ({ value, label })).sort((a, b) => a.label.localeCompare(b.label, "id"));
  return [{ value: "", label: "Semua gudang" }, ...list];
}
