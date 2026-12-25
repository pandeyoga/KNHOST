/** Dua permintaan cetak yang dipakai semua layar dokumen: isi pratinjau dan unduhan PDF (`GET /pdf/render`, izin dijaga server). */
import axios, { API } from "../../services/apiClient";
import { simpanBlob } from "../../hooks/useBlobUrl";
import { fileNameFromDisposition } from "../../utils/exportSpec";

const alamat = ({ doc_type: jenis, source_id: id }) => `${API}/pdf/render/${jenis}/${id}`;

/** Isi pratinjau (HTML) satu dokumen. */
export async function isiPratinjau(doc) {
  const r = await axios.get(alamat(doc), { params: { format: "html", entity_id: doc.entity_id || undefined }, headers: { Accept: "text/html" } });
  return typeof r.data === "string" ? r.data : "";
}

/** Unduh PDF satu dokumen; nama berkasnya dari server ("Surat Jalan KSC-SJ-00048.pdf"), sama dengan lampiran WhatsApp. */
export async function unduhPdf(doc) {
  const r = await axios.get(alamat(doc), { params: { format: "pdf", entity_id: doc.entity_id || undefined, download: true }, responseType: "blob" });
  simpanBlob(r.data, fileNameFromDisposition(r.headers?.["content-disposition"])
    || `Dokumen ${doc.number || ""}`.trim().replace(/\//g, "-") + ".pdf");
}
