"""PLG-T4 — pengaturan DATA PELANGGAN (rancangan `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` §6.7).

Kunci di sub-judul "Data pelanggan" kelompok "Penjualan & harga":
  * `pelanggan.hp_kembar`   — tindakan bila HP pelanggan baru/diubah sama dengan pelanggan lain (semua PT);
  * `pelanggan.npwp_kembar` — tindakan bila NPWP sama dengan pelanggan lain.
Nama toko + kota yang sama selalu peringatan (tanpa pengaturan). Bawaan "Beri peringatan" = keputusan perancang §11 butir 4
(cabang satu usaha bisa berbagi HP/NPWP). Pembaca tunggal: `services/customer_write_service.periksa_kembar`.

PLB-T5 — + `pelanggan.hari_tanpa_belanja`, `pelanggan.tindakan_tanpa_belanja`, `pelanggan.hari_pengingat_sebelum`
(toko tanpa belanja; pembaca: `customer_dormancy.batas_hari`, `customer_dormancy_job._satu_pt`).
PLB-T9 — + `pelanggan.wajib_foto_lokasi`, `pelanggan.verifikasi_sebelum_order` (verifikasi toko; pembaca:
`customer_verification.wajib_foto_lokasi`, `customer_verification.wajib_terverifikasi`).
"""
from config_registry import E

_GE = ("global", "entity")
_PILIHAN = ({"value": "biarkan", "label": "Biarkan"},
            {"value": "peringatan", "label": "Beri peringatan"},
            {"value": "tolak", "label": "Tolak"})
_PEMBACA = ("services/customer_write_service.py:periksa_kembar",)

E("pelanggan.hp_kembar", group="penjualan", section="pelanggan", type="enum", default="peringatan", options=_PILIHAN,
  scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Bila HP sama dengan pelanggan lain",
  help=("Saat pelanggan dibuat atau nomor HP-nya diubah, sistem mencari pelanggan lain di semua PT dengan nomor HP yang "
        "sama. Biarkan: tetap disimpan tanpa pertanyaan. Beri peringatan: daftar pelanggan yang mirip tampil beserta PT "
        "dan sales pemegangnya, lalu penyimpan wajib menulis alasan. Tolak: tidak bisa disimpan."),
  impact=("Berlaku untuk PT tempat pelanggan dibuat atau diubah; PT lain memakai nilainya sendiri. Misalnya PT A "
          "memilih Tolak dan PT B Beri peringatan: HP 0812 3456 789 yang sudah dipakai 1 pelanggan ditolak di PT A, "
          "sedangkan di PT B tersimpan sesudah alasan minimal 5 huruf. Alasan tercatat di data pelanggan dan jejak."),
  example=("Beri peringatan → Toko Michi (HP 0812 3456 789) sudah ada di PT lain; toko kedua dengan HP itu baru tersimpan "
           "sesudah alasan minimal 5 huruf ditulis. Tolak → toko kedua tidak tersimpan."),
  consumers=_PEMBACA, risk="medium")

E("pelanggan.npwp_kembar", group="penjualan", section="pelanggan", type="enum", default="peringatan", options=_PILIHAN,
  scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Bila NPWP sama dengan pelanggan lain",
  help=("Saat pelanggan dibuat atau NPWP-nya diubah, sistem mencari pelanggan lain di semua PT dengan NPWP yang sama. "
        "Cabang dari satu usaha biasanya berbagi NPWP, jadi bawaannya hanya peringatan. Biarkan: tetap disimpan tanpa "
        "pertanyaan. Beri peringatan: penyimpan wajib menulis alasan. Tolak: tidak bisa disimpan."),
  impact=("Berlaku untuk PT tempat pelanggan dibuat atau diubah; PT lain memakai nilainya sendiri. Misalnya 3 cabang "
          "satu usaha ber-NPWP sama: dengan Beri peringatan cabang ke-2 dan ke-3 tersimpan sesudah alasan minimal 5 huruf; "
          "dengan Tolak hanya cabang pertama yang bisa disimpan. Alasan tercatat di data pelanggan dan jejak."),
  example=("Beri peringatan → 2 cabang Toko Michi memakai NPWP 01.234.567.8-901.000; cabang kedua tersimpan sesudah alasan "
           "\"cabang Bandung, NPWP pusat\" ditulis."),
  consumers=_PEMBACA, risk="medium")


# ── PLB-T5 — toko tanpa belanja (spec §5.5, §6.5). Hitungan tunggal: `services/customer_dormancy.py`. ─────────────────
_TINDAKAN = ({"value": "laporan", "label": "Hanya laporan"},
             {"value": "antrean", "label": "Masuk antrean keputusan manajer"},
             {"value": "lepas", "label": "Lepas dari sales otomatis"})

E("pelanggan.hari_tanpa_belanja", group="penjualan", section="pelanggan", type="int", default=60,
  min=7, max=365, unit="hari", scopes=_GE, permission=("settings", "manage"), bertanggal=True,
  label="Batas hari toko tanpa belanja",
  help=("Toko dianggap tanpa belanja bila sudah sebanyak hari ini sejak belanja terakhirnya (semua PT), atau sejak "
        "tanggal ia diserahkan ke pemegangnya bila itu lebih baru. Walk-in, toko tanpa pemegang, dan toko nonaktif "
        "tidak dihitung. Tindakannya diatur di \"Tindakan untuk toko tanpa belanja\"."),
  impact=("Berlaku untuk toko yang dikelola PT ini; PT lain memakai nilainya sendiri. Misalnya batas 60: toko dengan "
          "belanja terakhir 12 Okt masuk daftar tanpa belanja pada 11 Des (60 hari), sedangkan toko yang belanja 13 Okt "
          "baru masuk 12 Des."),
  example="60 hari → belanja terakhir 12 Okt 2026, masuk daftar tanpa belanja pada 11 Des 2026.",
  consumers=("services/customer_dormancy.py:batas_hari",), risk="medium")

E("pelanggan.tindakan_tanpa_belanja", group="penjualan", section="pelanggan", type="enum", default="laporan",
  options=_TINDAKAN, scopes=_GE, permission=("settings", "manage"), bertanggal=True,
  label="Tindakan untuk toko tanpa belanja",
  help=("Yang dilakukan sistem setiap pagi (06.30 WIB) pada toko yang melewati batas hari tanpa belanja. Hanya laporan: "
        "toko hanya muncul di laporan pergerakan toko. Masuk antrean keputusan manajer: tiap toko jadi satu kasus "
        "yang diputus Admin Sales (pertahankan, pindah sales/PT, atau lepas). Lepas dari sales otomatis: toko langsung "
        "tanpa pemegang dan tercatat di riwayat pemilik."),
  impact=("Berlaku untuk toko yang dikelola PT ini. Misalnya PT A memilih antrean dan PT B hanya laporan: toko 70 hari "
          "di PT A menjadi kasus bagi manajer, toko 70 hari di PT B hanya tampil di laporan. Lepas otomatis "
          "menghilangkan pemegang toko tanpa menunggu manusia; sales lama diberi tahu."),
  example=("Masuk antrean keputusan manajer → Toko Michi (62 hari tanpa belanja) muncul di meja Admin Sales; manajer "
           "memilih pertahankan 30 hari lagi."),
  consumers=("services/customer_dormancy_job.py:_satu_pt",), risk="medium")

E("pelanggan.hari_pengingat_sebelum", group="penjualan", section="pelanggan", type="int", default=0,
  min=0, max=60, unit="hari", scopes=_GE, permission=("settings", "manage"), bertanggal=True,
  label="Pengingat ke sales sebelum batas (hari)",
  help=("Berapa hari sebelum batas tanpa belanja sales pemegang diingatkan lewat notifikasi. 0 = tidak ada pengingat. "
        "Pengingat terbit sekali untuk satu masa tanpa belanja; sesudah toko belanja lagi, masa baru bisa diingatkan "
        "lagi."),
  impact=("Berlaku untuk toko yang dikelola PT ini. Misalnya batas 60 dan pengingat 7 hari: sales diberi tahu saat toko "
          "mencapai 53 sampai 59 hari tanpa belanja, satu kali saja. Tidak mengubah pemegang dan tidak membuat kasus."),
  example="7 hari dengan batas 60 → Toko Michi (55 hari) memberi sales notifikasi \"dalam 5 hari toko masuk daftar\".",
  consumers=("services/customer_dormancy_job.py:_satu_pt",), risk="low")


# ── PLB-T9 — verifikasi toko (spec §5.7, §6.7). Pembaca tunggal: `services/customer_verification.py`. ─────────────────
E("pelanggan.wajib_foto_lokasi", group="penjualan", section="pelanggan", type="bool", default=False,
  sensitif_baca=False,   # PLB-T10 — form daftar toko (sales tanpa `settings.view`) perlu tahu bila foto + lokasi wajib
  scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Wajib foto toko + lokasi saat daftar",
  help=("Bila menyala, bukti verifikasi toko (foto depan toko dan lokasi HP) tidak bisa dikirim tanpa lokasi, dan form "
        "daftar toko baru menunggu foto + lokasi sebelum tombol simpan aktif. Bila mati, foto dan lokasi boleh dikirim "
        "kapan saja dan lokasi boleh kosong."),
  impact=("Berlaku untuk toko yang dikelola PT ini; PT lain memakai nilainya sendiri. Misalnya PT A menyalakan dan PT B "
          "tidak: sales PT A tidak bisa mengirim bukti tanpa lokasi (ditolak dengan pesan \"Ambil foto depan toko dan "
          "izinkan lokasi HP dulu\"), sales PT B tetap bisa. Tidak mengubah toko yang sudah terdaftar."),
  example="Menyala → Toko Michi baru bisa disimpan sesudah foto depan toko diambil dan lokasi HP diizinkan.",
  consumers=("services/customer_verification.py:wajib_foto_lokasi",), risk="low")

E("pelanggan.verifikasi_sebelum_order", group="penjualan", section="pelanggan", type="bool", default=False,
  scopes=_GE, permission=("settings", "manage"), bertanggal=True,
  label="Toko baru wajib terverifikasi sebelum order",
  help=("Bila menyala, toko yang didaftarkan SESUDAH tanggal berlaku tidak bisa dipesan sebelum Admin Sales menyetujui "
        "foto dan lokasinya. Toko yang sudah terdaftar sebelum tanggal berlaku, pesanan lanjutan (pengganti retur, "
        "konversi pesanan khusus), dan walk-in tidak pernah terkunci."),
  impact=("Dibaca pada tanggal toko didaftarkan, jadi mengubah pengaturan tidak mengunci toko lama. Misalnya menyala "
          "berlaku 15 Des: toko didaftarkan 10 Des tetap bisa dipesan tanpa verifikasi, toko didaftarkan 16 Des ditolak "
          "dengan pesan \"belum terverifikasi\" sampai disetujui. Pesanan yang sedang berjalan tidak terpengaruh."),
  example="Menyala sejak 15 Des 2026 → Toko Michi (didaftarkan 16 Des) belum bisa dipesan sampai verifikasinya disetujui.",
  consumers=("services/customer_verification.py:wajib_terverifikasi",), risk="medium")
