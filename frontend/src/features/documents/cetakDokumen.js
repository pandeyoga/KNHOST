/** Permintaan cetak yang dipakai semua layar dokumen: isi pratinjau, unduhan PDF, dan cetak langsung (`GET /pdf/render`, izin dijaga server). */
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
  const { isi, nama } = await isiPdf(doc);
  simpanBlob(isi, nama);
}

async function isiPdf(doc) {
  const r = await axios.get(alamat(doc), { params: { format: "pdf", entity_id: doc.entity_id || undefined, download: true }, responseType: "blob" });
  return { isi: r.data, nama: fileNameFromDisposition(r.headers?.["content-disposition"]) || `Dokumen ${doc.number || ""}`.trim().replace(/\//g, "-") + ".pdf" };
}

/** Kotak cetak peramban langsung terbuka dengan PDF-nya. → "cetak", atau "unduh" bila peramban ini tidak bisa mencetak PDF (umumnya HP):
 *  berkasnya terunduh dan dicetak dari sana. */
export async function cetakPdf(doc) {
  const { isi, nama } = await isiPdf(doc);
  if (!navigator.pdfViewerEnabled) { simpanBlob(isi, nama); return "unduh"; }
  const alamatIsi = URL.createObjectURL(isi);
  document.getElementById("kn-bingkai-cetak")?.remove();
  const bingkai = document.createElement("iframe");
  bingkai.id = "kn-bingkai-cetak";
  bingkai.title = nama;
  bingkai.style.cssText = "position:fixed;width:0;height:0;border:0;right:0;bottom:0";
  await new Promise((selesai) => { bingkai.onload = selesai; bingkai.src = alamatIsi; document.body.appendChild(bingkai); });
  bingkai.contentWindow.focus();
  bingkai.contentWindow.print();
  setTimeout(() => URL.revokeObjectURL(alamatIsi), 60000);
  return "cetak";
}
