"""KM-T1 (keputusan K-19, K-20, K-21, K-23) — Katalog konfigurasi **DEFINISI ANGKA INSENTIF** (Meja Insentif).

Empat pilihan per PT yang menentukan arti angka dasar insentif: kapan omzet dihitung, apa yang disebut pencairan, milik
siapa angka penjualan, dan harga pembanding kualitas harga. Nilainya dimiliki Pusat Pengaturan (global → PT); setiap
perubahan nilai PT dicatat sebagai versi baru di `incentive_definitions` oleh
`services/incentive_definitions.py:current_definition`, supaya lembar insentif (KM-T3) bisa memotret versi yang berlaku.
Bawaan = usulan yang disetujui pemilik (`docs/blueprint/01_KEPUTUSAN.md` K-19 … K-23).
"""
from config_registry import E

G = ("global", "entity")
_PEMBACA = ("services/incentive_definitions.py:current_definition",)
_IZIN = ("incentive", "configure")

E("insentif.dasar_omzet", group="harga-diskon", section="komisi", type="enum", default="terkirim",
  options=({"value": "pesanan", "label": "Saat pesanan dibuat"},
           {"value": "terkirim", "label": "Saat barang dikirim"},
           {"value": "lunas", "label": "Saat pesanan lunas"}),
  scopes=G,
  label="Omzet insentif dihitung saat",
  help="Kapan penjualan masuk hitungan omzet sales.",
  impact="Mengubah angka omzet di Capaian sejak versi definisi berikutnya; lembar yang sudah disahkan tidak berubah.",
  example="Pesanan 10 Okt dikirim 3 Nov → Saat barang dikirim: omzet November",
  consumers=_PEMBACA, risk="high", requires_reason=True, permission=_IZIN)

E("insentif.isi_pencairan", group="harga-diskon", section="komisi", type="enum", default="uang_masuk",
  options=({"value": "uang_masuk", "label": "Hanya uang yang masuk"},
           {"value": "semua_baris", "label": "Semua pelunasan"}),
  scopes=G,
  label="Yang dihitung sebagai pencairan",
  help="Hanya uang yang masuk = jenis di \"Uang yang dihitung dibayar pelanggan\" (bawaan tunai, transfer, QRIS, giro, "
       "titipan, titipan bank). Semua pelunasan = semua jenis.",
  impact="Mengubah angka uang masuk sales.",
  example="Hapus sisa Rp 500.000 tidak dihitung pada Hanya uang yang masuk",
  consumers=_PEMBACA, risk="high", requires_reason=True, permission=_IZIN)

E("insentif.pemilik_angka", group="harga-diskon", section="komisi", type="enum", default="sales_pesanan",
  options=({"value": "sales_pesanan", "label": "Sales pada pesanan"},
           {"value": "pemilik_pelanggan", "label": "Sales penanggung jawab pelanggan"}),
  scopes=G,
  label="Angka penjualan milik",
  help="Sales pada pesanan (dengan pembagian tim) atau sales penanggung jawab pelanggan pada tanggal transaksi.",
  impact="Memindahkan angka antar-sales.",
  example="Pelanggan pindah ke Budi: pesanan lama tetap milik Andi pada Sales pada pesanan",
  consumers=_PEMBACA, risk="high", requires_reason=True, permission=_IZIN)

E("insentif.harga_acuan", group="harga-diskon", section="komisi", type="enum", default="daftar_pt",
  options=({"value": "daftar_pt", "label": "Harga daftar PT"},
           {"value": "umum", "label": "Harga umum"},
           {"value": "batas_bawah", "label": "Batas bawah harga"}),
  scopes=G,
  label="Harga pembanding kualitas harga",
  help="Harga yang dipakai menilai apakah sales menjual di bawah harga.",
  impact="Mengubah persen realisasi harga.",
  example="Jual Rp 50.000, harga daftar Rp 58.000 → realisasi 86,2 %",
  consumers=_PEMBACA, risk="high", requires_reason=True, permission=_IZIN)

# G2-B (paket komisi KB-0, 11-D-26; keputusan pemilik M28/O0-3) — SATU daftar jenis uang yang dihitung "dibayar klien":
# dibaca mesin komisi (`sales_force_service._compute_commission_per_sku`), KPI sales (`sales_kpi`), dan Capaian
# (`incentive_achievement._kumpulkan`, isi pencairan "Hanya uang yang masuk"). Bawaan = keputusan pemilik (hanya uang
# yang benar-benar masuk) = arti "Hanya uang yang masuk" Capaian hari ini. Bulan komisi yang sudah final tetap dihitung
# dengan aturan lama (`services/komisi_kb0.py`).
JENIS_UANG = ({"value": "kas", "label": "Tunai & transfer (kwitansi)"},
              {"value": "deposit", "label": "Titipan pelanggan yang dipakai"},
              {"value": "titipan_bank", "label": "Titipan bank"},
              {"value": "saldo_kredit", "label": "Saldo kredit retur"},
              {"value": "nota_kredit", "label": "Nota kredit"},
              {"value": "hapus_sisa", "label": "Hapus sisa tagihan"},
              {"value": "kasus", "label": "Kasus keuangan"})
E("insentif.jenis_uang_dibayar", group="harga-diskon", section="komisi", type="list", items="options",
  options=JENIS_UANG, default=["kas", "deposit", "titipan_bank"], scopes=G,
  label="Uang yang dihitung dibayar pelanggan",
  help="Jenis pelunasan pesanan yang dihitung sebagai uang dari pelanggan untuk komisi, KPI sales, dan uang masuk "
       "Capaian. Jenis yang tidak dicentang tidak menambah komisi.",
  impact="Mengubah komisi dan uang masuk bulan yang belum final; bulan yang sudah final tidak berubah.",
  example="Pesanan Rp 10 jt dibayar Rp 9 jt, sisa Rp 1 jt dihapus → komisi atas Rp 9 jt",
  consumers=("services/komisi_kb0.py:jenis_uang_dibayar",), risk="high", requires_reason=True, permission=_IZIN,
  # G2-B putaran 2 — `bertanggal` (PK-46, pola KA-6): mesin, KPI, dan Capaian membaca nilai pada AKHIR bulan
  # (`resolve(at=…)`). Tanpa ini nilai diproyeksikan ke `system_settings` (tidak bertanggal) dan perubahan Desember
  # ikut terbaca untuk November.
  bertanggal=True)
