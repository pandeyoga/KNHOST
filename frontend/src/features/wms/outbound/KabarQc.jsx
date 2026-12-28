/**
 * KabarQc (GQ-1) — QC yang diminta sales, dibaca orang gudang: sudah sampai mana, siapa yang memeriksa, dan apa yang boleh
 * dikerjakan sementara menunggu. Dipakai daftar ambil di komputer dan HP; `qc` dari `GET /outbound/tasks/{id}/pick-list`.
 */
import { kemajuanQc } from "../../../components/QcStatusBadge";

export function kalimatQcGudang(qc) {
  if (!qc) return "";
  if (qc.status === "passed") return "Sudah lulus QC, boleh dimuat.";
  const spk = qc.spk || [];
  const petugas = [...new Set(spk.map((s) => s.assigned_name).filter(Boolean))].join(", ");
  const nomor = spk.map((s) => s.number).filter(Boolean).join(", ");
  return [`Sales minta ${qc.naik ? "semua roll diperiksa" : qc.mode === "sampling" ? "contohnya diperiksa" : "semua roll diperiksa"} dulu${kemajuanQc(qc.ringkas) ? `: ${kemajuanQc(qc.ringkas)}` : ""}.`,
    petugas ? `Diperiksa ${petugas} (${nomor}).` : nomor ? `Belum ada petugas QC yang mengambil ${nomor}.` : "",
    (qc.mode !== "sampling" || qc.naik) && qc.ringkas?.lulus > 0 ? "Roll yang sudah lulus boleh dimuat, sisanya menunggu hasil."
      : "Roll boleh diambil, tetapi belum boleh dimuat."].filter(Boolean).join(" ");
}

/** VP-3 — tugas atas warna yang punya versi lain: versi mana yang diambil, dan apakah tokonya setuju tercampur (kalimat server). */
export function KabarVersi({ versi, testId = "kabar-versi" }) {
  if (!versi?.text) return null;
  return <p className={`notice-bar ${versi.tertahan ? "danger" : "warning"}`} data-testid={testId}><span>{versi.text}</span></p>;
}

export default function KabarQc({ qc, testId = "kabar-qc" }) {
  if (!qc) return null;
  return <p className={`notice-bar ${qc.status === "passed" ? "success" : "warning"}`} data-testid={testId}><span>{kalimatQcGudang(qc)}</span></p>;
}
