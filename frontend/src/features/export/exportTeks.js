/** Kalimat galat Pusat Export: `detail` server bisa berupa teks atau `{message, fields}`. */
export function errText(e) {
  const d = e.response?.data?.detail;
  if (d && typeof d === "object") return d.fields?.length ? `${d.message}: ${d.fields.join(", ")}` : d.message;
  return d || e.message;
}

/** Pilihan bawaan dari server ditulis dalam kurung ("(semua tanggal)"); di daftar cukup "Semua tanggal". */
export const pilihanBawaan = (t) => {
  const isi = /^\((.*)\)$/.exec(t || "")?.[1];
  return isi ? isi.replace("tanpa filter", "tanpa saringan").replace(/^./, (h) => h.toUpperCase()) : t;
};
