/**
 * HalamanCocok (G7-L6) — halaman Pengaturan yang namanya cocok dengan kata cari, sebagai tautan di atas hasil aturan:
 * yang dicari kadang bukan satu aturan melainkan halamannya ("akun", "mesin absen", "nomor dokumen").
 */
import { useMemo } from "react";
import { useAppNav } from "../../../context/AppNavContext";
import { HUB_TABS } from "../../../config/hubTabs";

/** Kata lain yang dipakai orang untuk satu halaman, selain namanya di menu. */
const KATA_LAIN = {
  "settings-accounts": "pengguna user sandi password login sesi",
  "permission-matrix": "izin hak akses menu wewenang",
  "settings-rnd-team": "divisi anggota desainer",
  "approval-rules": "penyetuju approval jenjang acc r&d",
  "settings-dual-control": "pengaju pemutus dua orang",
  "return-policies": "retur kembali cutloss",
  "amendment-reasons": "amandemen koreksi alasan",
  "settings-receiving-ocr": "surat jalan foto ocr baca otomatis penerimaan",
  "grade-master": "kualitas kelas kain",
  "gl-account-mappings": "akun coa jurnal pemetaan",
  "expense-categories": "beban biaya kategori",
  "bank-recon-rules": "mutasi rekonsiliasi format csv",
  "hr-attendance-setup": "absen lokasi jam kerja geofence radius",
  "settings-attendance-devices": "sidik jari fingerprint absen",
  "hr-holidays": "tanggal merah cuti bersama",
  "pdf-templates": "kop surat logo cetak pdf faktur",
  scheduler: "pengingat jadwal otomatis notifikasi",
  "settings-whatsapp": "wa pesan nomor",
  "settings-doc-numbering": "nomor awalan urut",
  admin: "kunci layanan integrasi catatan audit jejak",
  "settings-devices": "rfid pembaca gerbang handheld",
  "client-dataset-import": "impor excel data awal",
  "settings-config": "riwayat kesehatan kunci proses kebersihan data",
  "settings-pt-profile": "perusahaan badan usaha npwp",
  "entity-masters": "syarat bayar master",
};

/** Tab Pengaturan yang cocok dengan semua kata pada `term`. */
export function cariHalaman(term, canOpen = () => true) {
  const kata = String(term || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!kata.length || String(term).trim().length < 2) return [];
  return Object.keys(HUB_TABS).filter((h) => h.startsWith("settings-")).flatMap((h) => HUB_TABS[h])
    .filter((t) => !t.hidden && canOpen(t.view)
      && kata.every((k) => `${t.label} ${KATA_LAIN[t.view] || ""}`.toLowerCase().includes(k)))
    .slice(0, 8);
}

export default function HalamanCocok({ term }) {
  const { go, canOpen } = useAppNav();
  const rows = useMemo(() => cariHalaman(term, canOpen), [term, canOpen]);
  if (!rows.length) return null;
  return (
    <p className="cfg-halaman-cocok" data-testid="cfg-halaman-cocok">
      <span>Halaman:</span>
      {rows.map((t) => (
        <button key={t.view} type="button" className="cfg-link-btn" onClick={() => go(t.view)}
          data-testid={`cfg-halaman-${t.view}`}>{t.label}</button>
      ))}
    </p>
  );
}
