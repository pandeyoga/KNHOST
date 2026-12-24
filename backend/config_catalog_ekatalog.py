"""G8-A — pengaturan E-KATALOG (tautan & PDF yang dibagikan sales ke pelanggan).

Kunci di sub-judul "E-katalog untuk pelanggan" kelompok "Penjualan & harga". Pembaca: `services/ekatalog_service.py` (masa
berlaku, batas jumlah artikel) dan `services/ekatalog_publik.py` (batas laju halaman umum).
"""
from config_registry import E

_GE = ("global", "entity")
_IZIN = ("settings", "manage")

E("ekatalog.berlaku_hari", group="penjualan", section="ekatalog", type="int", default=30, min=1, max=365, step=1,
  unit="hari", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Masa berlaku e-katalog (hari)",
  help=("Tautan e-katalog yang dibagikan sales bisa dibuka pelanggan selama sekian hari sejak dibuat atau diperbarui, sampai "
        "akhir hari terakhirnya (WIB). Sesudah itu tautan menampilkan pesan bahwa katalog sudah tidak berlaku."),
  impact=("Berlaku untuk katalog yang dibuat atau diperbarui sesudah pengaturan disimpan; katalog yang sudah dibagikan tetap "
          "memakai tanggal akhirnya sendiri. PT lain memakai nilainya sendiri."),
  example="30 hari → katalog dibuat 1 Desember bisa dibuka sampai 31 Desember pukul 23.59 WIB",
  consumers=("services/ekatalog_service.py:batas_berlaku",), risk="low")

E("ekatalog.maks_artikel", group="penjualan", section="ekatalog", type="int", default=60, min=1, max=200, step=1,
  unit="artikel", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Jumlah artikel terbanyak per e-katalog",
  help=("Paling banyak sekian artikel (satu artikel dengan semua warnanya dihitung satu) dalam satu e-katalog. Lebih dari itu "
        "sales diminta mengurangi pilihannya, supaya halamannya tetap ringan dibuka di HP pelanggan."),
  impact=("Berlaku saat katalog dibuat atau diperbarui di PT ini. Angka besar membuat halaman dan PDF lebih berat di HP "
          "pelanggan."),
  example="60 → kategori Woven berisi 75 artikel ditolak, sales memilih sebagian artikelnya",
  consumers=("services/ekatalog_service.py:maks_artikel",), risk="low")

E("ekatalog.batas_buka_per_menit", group="penjualan", section="ekatalog", type="int", default=60, min=10, max=1000, step=10,
  unit="kali", scopes=("global",), permission=_IZIN, bertanggal=False,
  label="E-katalog: batas buka per menit",
  help=("Satu pengunjung (satu sambungan internet) paling banyak membuka halaman e-katalog sekian kali dalam satu menit. "
        "Lebih dari itu halaman meminta ia menunggu sebentar. Foto dihitung terpisah dengan batas sepuluh kali lipat."),
  impact=("Berlaku untuk semua PT. Angka kecil bisa menahan pelanggan yang berbagi sambungan internet yang sama (misalnya "
          "satu pasar memakai satu WiFi); angka besar membuat server lebih mudah kewalahan."),
  example="60 → permintaan ke-61 dalam menit yang sama diminta menunggu",
  consumers=("services/ekatalog_publik.py:batas_laju",), risk="low")
