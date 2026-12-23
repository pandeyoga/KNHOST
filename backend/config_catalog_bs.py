"""BSK (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §11) — pengaturan nilai barang BS.

Sub-judul "Barang BS (sortir)" di kelompok "Stok, alokasi & potong". Kedua kunci bertanggal (dibaca pada tanggal
kejadian lewat `nilai_pada`) dan per PT; pembacanya `services/bs_nilai.py`.
  * `inventory.bs_makloon_nilai_nol` — keputusan pemilik 1 (16 Des 2026): roll BS hasil makloon bernilai 0, biaya makloon
    dibebankan ke kain yang bagus. Mati = cara lama (biaya dibagi rata per panjang ke semua roll hasil).
  * `inventory.bs_nilai_sisa_pct` — keputusan pemilik 8: roll yang sudah punya harga pokok lalu turun ke BS diturunkan
    nilainya ke persen ini; selisihnya beban penurunan mutu. Bawaan 0 (selaras "nilai BS = 0").
"""
from config_registry import E

_GE = ("global", "entity")
_IZIN = ("accounting", "manage")   # izin pengaturan nilai persediaan (pola PK-37); `accounting.configure` tidak ada

E("inventory.bs_makloon_nilai_nol", group="stok", section="bs", type="bool", default=True,
  scopes=_GE, permission=_IZIN, bertanggal=True,
  label="Roll BS hasil makloon dinilai nol",
  help=("Bila ya, saat hasil makloon diterima, roll ber-grade BS dinilai 0 dan seluruh biaya makloon langkah itu "
        "dibebankan ke roll yang bagus. Bila semua roll satu penerimaan BS, roll BS tetap memikul biayanya."),
  impact=("Bila tidak, biaya makloon dibagi rata per panjang ke semua roll hasil, termasuk roll BS. Berlaku untuk "
          "penerimaan sejak tanggal berlaku; roll yang sudah diterima tidak berubah."),
  example="Ya · biaya Rp 45.000.000, roll bagus 4.000 yd dan roll BS 1.000 yd → roll bagus Rp 11.250/yd, roll BS Rp 0",
  consumers=("services/bs_nilai.py:makloon_nilai_nol",), risk="high", requires_reason=True)

E("inventory.bs_nilai_sisa_pct", group="stok", section="bs", type="pct", default=0.0, min=0, max=100, step=1,
  unit="%", scopes=_GE, permission=_IZIN, bertanggal=True,
  label="Nilai roll sesudah turun ke BS (%)",
  help=("Saat roll yang sudah punya harga pokok turun mutu menjadi BS, nilainya diturunkan menjadi persen ini dari "
        "nilai bukunya; selisihnya dicatat di pembukuan sebagai beban penurunan mutu. 0 = seluruh nilai roll "
        "dibebankan saat turun ke BS; karung BS kiloan selalu bernilai 0."),
  impact=("Mengubah nilai roll BS dan besar beban penurunan mutu untuk turun mutu sejak tanggal berlaku; roll yang "
          "sudah diturunkan tidak berubah."),
  example="30 → roll senilai Rp 2.000.000 turun ke BS → nilai roll Rp 600.000, beban penurunan mutu Rp 1.400.000",
  consumers=("services/bs_nilai.py:nilai_sisa_pct",), risk="high", requires_reason=True)

# BSK-T8 (spec §11, keputusan pemilik 2) — Pesanan BS tidak menambah komisi, omzet, dan uang masuk sales. Bukan bagian
# sub-judul "bs": kunci ini milik sub-judul "Komisi sales" kelompok "Penjualan & harga" (sama dengan kunci `insentif.*`;
# izin `incentive.configure`, tab pengaturan Penjualan sudah terbuka bagi sumber daya `incentive`).
E("insentif.hitung_penjualan_bs", group="penjualan", section="komisi", type="bool", default=False,
  scopes=_GE, permission=("incentive", "configure"), bertanggal=False,
  label="Penjualan BS ikut dihitung insentif",
  help=("Bila tidak, Pesanan BS tidak menambah komisi, omzet, maupun uang masuk sales; angka dasar insentif di "
        "pembukuan tetap lengkap. Bila ya, Pesanan BS dihitung seperti pesanan biasa."),
  impact=("Mengubah angka komisi dan Capaian sales PT ini untuk semua bulan yang dihitung ulang; lembar insentif yang "
          "sudah disahkan memakai angka potretnya dan tidak berubah."),
  example="Tidak · Pesanan BS Rp 222.000 dan pesanan biasa Rp 1.000.000 → omzet sales Rp 1.000.000",
  consumers=("services/bs_penjualan.py:hitung_penjualan_bs",), risk="high", requires_reason=True)
