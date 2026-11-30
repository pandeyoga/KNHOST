/**
 * statementRange (G4-A, Kartu Bagian 1 — E3) — rentang bawaan rekening koran pelanggan.
 *
 * Pemilik 29 Nov: kartu piutang tidak boleh hanya transaksi aktif — riwayat lama harus ada. Bawaan dulu "bulan ini";
 * kini **12 bulan terakhir** + pilihan cepat. "Sejak awal" = `2000-01-01` (batas teknis; saldo awal tetap dihitung
 * server). Tanggal diubah manual → "Tanggal pilihan". Tampilan, bukan aturan bisnis (08 NL-12).
 */
export const RENTANG_BAWAAN = "12_bulan";
export const RENTANG_PILIHAN = "custom";
export const SEJAK_AWAL = "2000-01-01";
export const RENTANG_OPSI = [
  { value: "bulan_ini", label: "Bulan ini" },
  { value: "3_bulan", label: "3 bulan" },
  { value: "12_bulan", label: "12 bulan" },
  { value: "tahun_ini", label: "Tahun ini" },
  { value: "sejak_awal", label: "Sejak awal" },
];
export const OPSI_TANGGAL_PILIHAN = { value: RENTANG_PILIHAN, label: "Tanggal pilihan" };

/** Tanggal 1 bulan yang `n` bulan sebelum bulan `tgl` ("YYYY-MM-DD"). */
function awalBulanMundur(tgl, n) {
  const [y, m] = String(tgl).split("-").map(Number);
  const idx = y * 12 + (m - 1) - n;
  const yy = Math.floor(idx / 12);
  const mm = (idx % 12) + 1;
  return `${yy}-${String(mm).padStart(2, "0")}-01`;
}

/** `{from, to}` untuk kunci rentang; `to` = hari ini (WIB, dari pemanggil). Kunci tak dikenal → 12 bulan. */
export function rentangRekening(kunci, hariIni) {
  const to = hariIni;
  switch (kunci) {
    case "bulan_ini": return { from: awalBulanMundur(hariIni, 0), to };
    case "3_bulan": return { from: awalBulanMundur(hariIni, 2), to };
    case "tahun_ini": return { from: `${String(hariIni).slice(0, 4)}-01-01`, to };
    case "sejak_awal": return { from: SEJAK_AWAL, to };
    default: return { from: awalBulanMundur(hariIni, 11), to };
  }
}
