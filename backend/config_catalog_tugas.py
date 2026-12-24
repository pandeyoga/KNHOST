"""G4-E (N5-1; keputusan O4-3) — pengaturan **TUGAS** manual & berulang (modul Tugas Saya, antrean `tugas_saya`).

  * `tugas.tenggat_bawaan_hari` — tugas baru tanpa tenggat diberi tenggat sekian hari dari hari dibuat (0 = tanpa tenggat,
    perilaku bawaan: tenggat hanya bila diisi pembuat).
  * `tugas.lewat_tenggat_beri_tahu` — tugas yang lewat tenggat diberitahukan ke PEMBERI tugas satu kali (O4-3 usul: ya).
  * `tugas.berulang_hari_kerja` — tugas berulang HARIAN tidak dibuat pada Sabtu-Minggu (bawaan: dibuat setiap hari).
  * `tugas.aturan_otomatis` (G8-B) — tugas yang dibuat dari kejadian dokumen: pemicu, tugas, penerima, tenggat, selesai bila.

Pembaca: `services/todo_service.py` dan `services/todo_berulang_service.py`. Pengubah = izin `settings.manage`.
"""
from config_registry import E
from services import tugas_otomatis as _oto
from services.reminder_policy import permission_options as _izin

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
  label="Tugas lewat tenggat: beri tahu pemberinya",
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
E(_oto.KUNCI, group="persetujuan", section="meja-kerja", type="table", row_shape="list", default=[dict(b) for b in _oto.BAWAAN],
  scopes=_GE, **_P,
  label="Tugas otomatis dari dokumen",
  help="Satu baris per pemicu: apa tugasnya, siapa yang menerimanya, berapa hari tenggatnya, dan kapan tugasnya selesai. Teks "
       "tugas boleh memuat {nomor}, {pelanggan}, {gudang}, {tanggal}, dan {alasan}. \"Sales pemilik toko\" dan \"Pemegang "
       "dokumen\" jatuh ke tim pemegang izin bila orangnya tidak ada atau tidak bisa membuka dokumennya. Pemicu yang tidak "
       "ditulis memakai aturan grup, lalu bawaan; matikan lewat kolom Aktif.",
  impact="Tugas muncul di Kotak Kerja penerimanya begitu dokumennya berubah, dan hilang sendiri saat pekerjaannya selesai. "
         "Aturan yang dimatikan membatalkan tugas otomatisnya yang masih terbuka.",
  example="Pesanan disahkan → \"Ambil barang {nomor}\" untuk tim gudang asal, tenggat 1 hari, selesai saat roll terakhir diambil",
  columns=({"name": "pemicu", "label": "Pemicu", "type": "enum", "options": _oto.pilihan_pemicu(), "width": "minmax(0,1.5fr)"},
           {"name": "tugas", "label": "Tugas", "type": "text", "default": "Tindak lanjuti {nomor}", "width": "minmax(0,1.4fr)"},
           {"name": "penerima", "label": "Penerima", "type": "enum", "default": _oto.TIM,
            "options": [{"value": k, "label": v} for k, v in _oto.PENERIMA_LABEL.items()], "width": "minmax(0,1fr)"},
           {"name": "izin", "label": "Izin tim", "type": "enum", "default": "task.create", "options": _izin(), "width": "minmax(0,1fr)"},
           {"name": "tenggat_hari", "label": "Tenggat (hari)", "type": "int", "default": 2, "width": "96px"},
           {"name": "selesai_bila", "label": "Selesai bila", "type": "enum", "default": _oto.OTOMATIS,
            "options": [{"value": k, "label": v} for k, v in _oto.SELESAI_LABEL.items()], "width": "minmax(0,1.2fr)"},
           {"name": "aktif", "label": "Aktif", "type": "bool", "default": True, "width": "48px"}),
  consumers=("services/tugas_otomatis.py:aturan_untuk",), risk="low")
