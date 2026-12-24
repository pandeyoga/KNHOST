/** Dua permintaan cetak yang dipakai semua layar dokumen: isi pratinjau dan unduhan PDF (`GET /pdf/render`, izin dijaga server). */
import axios, { API } from "../../services/apiClient";

const alamat = ({ doc_type: jenis, source_id: id }) => `${API}/pdf/render/${jenis}/${id}`;

/** Isi pratinjau (HTML) satu dokumen. */
export async function isiPratinjau(doc) {
  const r = await axios.get(alamat(doc), { params: { format: "html", entity_id: doc.entity_id || undefined }, headers: { Accept: "text/html" } });
  return typeof r.data === "string" ? r.data : "";
}

/** Unduh PDF satu dokumen; nama berkas = jenis + nomor. */
export async function unduhPdf(doc) {
  const r = await axios.get(alamat(doc), { params: { format: "pdf", entity_id: doc.entity_id || undefined, download: true }, responseType: "blob" });
  const url = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${doc.doc_type}-${doc.number || doc.source_id}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
