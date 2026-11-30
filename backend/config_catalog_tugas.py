"""G4-E (N5-1; keputusan O4-3) — pengaturan **TUGAS** manual & berulang (modul Tugas Saya, antrean `tugas_saya`).

  * `tugas.tenggat_bawaan_hari` — tugas baru tanpa tenggat diberi tenggat sekian hari dari hari dibuat (0 = tanpa tenggat,
    perilaku bawaan: tenggat hanya bila diisi pembuat).
  * `tugas.lewat_tenggat_beri_tahu` — tugas yang lewat tenggat diberitahukan ke PEMBERI tugas satu kali (O4-3 usul: ya).
  * `tugas.berulang_hari_kerja` — tugas berulang HARIAN tidak dibuat pada Sabtu-Minggu (bawaan: dibuat setiap hari).

Pembaca: `services/todo_service.py` dan `services/todo_berulang_service.py`. Pengubah = izin `settings.manage`.
"""
from config_registry import E

_GE = ("global", "entity")
_P = {"permission": ("settings", "manage"), "bertanggal": False}

E("tugas.tenggat_bawaan_hari", group="persetujuan", section="meja-kerja", type="duration", default=0, min=0, max=365,
  step=1, unit="hari", scopes=_GE, **_P,
  label="Tugas: tenggat bawaan (hari)",
  help="Tugas yang dibuat tanpa mengisi tenggat otomatis diberi tenggat sekian hari dari hari dibuat. 0 = tanpa tenggat.",
  impact="Tugas manual baru (bukan templat berulang) mendapat tenggat otomatis; tugas lama tidak berubah.",
  example="3 → tugas dibuat 1 Desember tanpa tenggat otomatis bertenggat 4 Desember",
  consumers=("services/todo_service.py:tenggat_bawaan",), risk="low")
E("tugas.lewat_tenggat_beri_tahu", group="persetujuan", section="meja-kerja", type="bool", default=True, scopes=_GE, **_P,
  label="Tugas lewat tenggat diberitahukan ke pemberi tugas",
  help="Tugas yang sudah lewat tenggat dan belum selesai diberitahukan satu kali ke orang yang memberi tugas itu.",
  impact="Pemberi tugas menerima notifikasi untuk tiap tugas bertenggat lewat; mati = tidak ada pemberitahuan.",
  example="Menyala · tugas Rina lewat tenggat 1 Desember → pemberi tugas diberi tahu sekali",
  consumers=("services/todo_berulang_service.py:pindai_lewat_tenggat",), risk="low")
E("tugas.berulang_hari_kerja", group="persetujuan", section="meja-kerja", type="bool", default=False, scopes=_GE, **_P,
  label="Tugas berulang harian: hanya hari kerja",
  help="Bila menyala, templat tugas berulang HARIAN tidak membuat tugas pada hari Sabtu dan Minggu.",
  impact="Templat harian berhenti membuat tugas di akhir pekan; templat mingguan dan bulanan tidak terpengaruh.",
  example="Menyala → templat \"Setor kas sore\" tidak melahirkan tugas pada Sabtu",
  consumers=("services/todo_berulang_service.py:lahirkan_berulang",), risk="low")
