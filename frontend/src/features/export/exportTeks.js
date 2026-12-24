/** Kalimat galat Pusat Export: `detail` server bisa berupa teks atau `{message, fields}`. */
export function errText(e) {
  const d = e.response?.data?.detail;
  if (d && typeof d === "object") return d.fields?.length ? `${d.message}: ${d.fields.join(", ")}` : d.message;
  return d || e.message;
}
