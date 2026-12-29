const angka = (v) => Number(v) || 0;
/** Jumlah satu barang di muatan ini: yang sudah diambil, atau bagian truk ini bila barangnya dibagi ke beberapa truk. */
export const jumlahMuat = (t, truk) => {
  const ada = angka(t.picked_qty) - angka(t.shipped_qty); const jatah = angka((t.truk || []).find((x) => x.perjalanan_id === truk?.perjalanan_id)?.jatah);
  return jatah > 0 ? Math.min(jatah, ada) : ada;
};
