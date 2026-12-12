"""PLG-T4 — pengaturan DATA PELANGGAN (rancangan `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` §6.7).

Kunci di sub-judul "Data pelanggan" kelompok "Penjualan & harga":
  * `pelanggan.hp_kembar`   — tindakan bila HP pelanggan baru/diubah sama dengan pelanggan lain (semua PT);
  * `pelanggan.npwp_kembar` — tindakan bila NPWP sama dengan pelanggan lain.
Nama toko + kota yang sama selalu peringatan (tanpa pengaturan). Bawaan "Beri peringatan" = keputusan perancang §11 butir 4
(cabang satu usaha bisa berbagi HP/NPWP). Pembaca tunggal: `services/customer_write_service.periksa_kembar`.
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
