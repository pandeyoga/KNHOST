"""G6-D — pengaturan KUNJUNGAN SALES & PROSPEK.

Kunci di sub-judul "Kunjungan sales & prospek" kelompok "Penjualan & harga". Pembaca: `services/kunjungan_rencana.py` (target),
`services/kunjungan_service.py` (jarak), `services/kunjungan_usulan.py` (usulan toko), `services/crm_omnichannel_service.py`
(prospek diam). Batas "akan jatuh tempo" pada usulan toko memakai kunci lama `ar.collection_horizon_days`.
"""
from config_registry import E

_GE = ("global", "entity")
_IZIN = ("settings", "manage")

E("kunjungan.target_per_minggu", group="penjualan", section="kunjungan", type="int", default=0, min=0, max=200, step=1,
  unit="kunjungan", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Target kunjungan per sales (seminggu)",
  help=("Berapa kunjungan selesai yang diharapkan dari tiap sales dalam satu minggu (Senin sampai Minggu). Pencapaiannya "
        "tampil di layar Kunjungan sales itu dan di papan tim manajer. 0 = tanpa target."),
  impact=("Berlaku untuk semua sales PT ini; PT lain memakai nilainya sendiri. Hanya angka pembanding: tidak mengubah komisi, "
          "KPI, atau gaji. Minggu yang sudah lewat ikut dibandingkan dengan target yang baru."),
  example="15 → sales dengan 12 kunjungan selesai minggu ini tampil 12 dari 15 (80%)",
  consumers=("services/kunjungan_rencana.py:target_minggu",), risk="low")

E("kunjungan.jarak_peringatan_m", group="penjualan", section="kunjungan", type="int", default=300, min=0, max=20000, step=50,
  unit="meter", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Peringatan jarak dari toko (meter)",
  help=("Saat sales masuk atau keluar kunjungan lebih jauh dari toko daripada angka ini, kunjungan ditandai \"jauh dari toko\". "
        "Kunjungan tetap tersimpan. Ketelitian lokasi HP dikurangkan dulu supaya sinyal lemah tidak dianggap jauh. "
        "0 = tanpa peringatan; jaraknya tetap dicatat."),
  impact=("Berlaku untuk toko yang lokasinya sudah tercatat (foto depan toko dan lokasi). Toko tanpa lokasi tidak pernah "
          "ditandai. Kunjungan lama memakai batas saat kunjungan itu dicatat."),
  example="300 → masuk 850 meter dari toko tersimpan dengan tanda \"850 m dari toko\"",
  consumers=("services/kunjungan_service.py:batas_jarak",), risk="low")

E("kunjungan.hari_tanpa_kunjungan", group="penjualan", section="kunjungan", type="int", default=30, min=0, max=365, step=1,
  unit="hari", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Usulkan toko tanpa kunjungan (hari)",
  help=("Toko yang sudah sebanyak hari ini tidak dikunjungi, atau belum pernah dikunjungi, masuk daftar usulan rencana "
        "kunjungan sales pemegangnya. 0 = usulan karena lama tidak dikunjungi dimatikan."),
  impact=("Berlaku untuk toko yang dipegang sales di PT ini. Hanya daftar usulan: tidak membuat rencana sendiri dan tidak "
          "mengubah pemegang toko."),
  example="30 → toko yang terakhir dikunjungi 45 hari lalu muncul di usulan",
  consumers=("services/kunjungan_usulan.py:usulan",), risk="low")

E("kunjungan.turun_beli_persen", group="penjualan", section="kunjungan", type="int", default=30, min=0, max=100, step=5,
  unit="persen", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Usulkan toko yang belanjanya turun (%)",
  help=("Belanja toko dalam jendela pembanding terakhir dibandingkan dengan jendela yang sama sebelumnya. Bila turun sebanyak "
        "persen ini atau lebih, toko masuk daftar usulan kunjungan. 0 = usulan karena belanja turun dimatikan."),
  impact=("Memakai definisi belanja yang sama dengan laporan pergerakan toko (tanpa sample, tanpa pesanan batal). Hanya daftar "
          "usulan."),
  example="30 → toko yang belanjanya turun dari Rp 10 juta ke Rp 6 juta (turun 40%) muncul di usulan",
  consumers=("services/kunjungan_usulan.py:usulan",), risk="low")

E("kunjungan.periode_banding_hari", group="penjualan", section="kunjungan", type="int", default=60, min=7, max=365, step=1,
  unit="hari", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Jendela pembanding belanja toko (hari)",
  help=("Panjang jendela untuk melihat belanja toko turun: sekian hari terakhir dibandingkan dengan sekian hari sebelumnya. "
        "Angka kecil lebih cepat menandai, tetapi toko yang memang belanja dua bulan sekali ikut tertandai."),
  impact="Hanya dipakai untuk usulan kunjungan karena belanja turun di PT ini.",
  example="60 → belanja 60 hari terakhir dibanding 60 hari sebelumnya",
  consumers=("services/kunjungan_usulan.py:usulan",), risk="low")

E("prospek.hari_diam", group="penjualan", section="kunjungan", type="int", default=14, min=0, max=365, step=1,
  unit="hari", scopes=_GE, permission=_IZIN, bertanggal=False,
  label="Tandai prospek diam sesudah (hari)",
  help=("Prospek berjalan yang tidak disentuh sebanyak hari ini (tanpa perubahan, catatan, atau kunjungan) dan tidak punya "
        "tindak lanjut yang menunggu ditandai \"diam\" di daftar sales dan papan tim. 0 = tanpa tanda."),
  impact=("Berlaku untuk prospek PT ini yang belum menang atau kalah. Hanya tanda: prospek tidak ditutup dan pemiliknya tidak "
          "berubah."),
  example="14 → prospek yang terakhir dicatat 20 hari lalu tampil \"diam 20 hari\"",
  consumers=("services/crm_omnichannel_service.py:batas_diam",), risk="low")
