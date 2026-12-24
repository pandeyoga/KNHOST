/** Keterangan dari server yang berupa kode isian ("supplier_advance") tidak ditulis di layar; kalimat biasa apa adanya. */
export const tanpaKode = (teks) => (/^[a-z0-9]+(_[a-z0-9]+)+$/.test(String(teks || "").trim()) ? "" : teks || "");
