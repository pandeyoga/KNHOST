"""G1-B (TAX-S, 14-RB-04) — Katalog pengaturan dokumen Setor pajak (keputusan pemilik O5-3, 29 Nov 2026: "Sekarang").

Kunci di sub-judul "Setor pajak" kelompok "Pajak, pembukuan & antar-PT":
  * `tax.setor_pajak_jenis` — daftar jenis setoran (PPN, PPh 23, PPh 4(2), dan jenis tambahan) beserta kunci Pemetaan
    Akun hutang pajaknya. Akunnya sendiri TIDAK di sini: kunci `pajak.*` di `services/gl_mapping_registry.py` berbawaan
    kosong (titik henti H4) dan diisi Finance per PT di Pemetaan Akun.

Pembaca: `services/tax_remittance_service.py`.
"""
from config_registry import E

#: Kunci Pemetaan Akun yang boleh ditunjuk satu jenis setoran (sama dengan `gl_mapping_registry` modul `pajak`).
AKUN_SETOR_PAJAK = (
    {"value": "pajak.hutang_ppn", "label": "Hutang PPN"},
    {"value": "pajak.hutang_pph23", "label": "Hutang PPh 23"},
    {"value": "pajak.hutang_pph4_2", "label": "Hutang PPh 4(2)"},
    {"value": "pajak.hutang_lain", "label": "Hutang pajak lainnya"},
)

E("tax.setor_pajak_jenis", group="pajak-pembukuan", section="setor-pajak", type="table",
  default=[{"aktif": True, "kode": "ppn", "nama": "PPN", "akun": "pajak.hutang_ppn"},
           {"aktif": True, "kode": "pph23", "nama": "PPh 23", "akun": "pajak.hutang_pph23"},
           {"aktif": True, "kode": "pph4_2", "nama": "PPh 4(2)", "akun": "pajak.hutang_pph4_2"}],
  scopes=("global", "entity"), row_shape="list", value_format="jenis_setor_pajak",
  columns=({"name": "aktif", "label": "Aktif", "type": "bool", "default": True, "width": "60px"},
           {"name": "kode", "label": "Kode", "type": "text", "default": "jenis_baru", "width": "120px"},
           {"name": "nama", "label": "Nama jenis", "type": "text", "default": "Jenis baru"},
           {"name": "akun", "label": "Akun hutang", "type": "enum", "default": "pajak.hutang_lain",
            "options": list(AKUN_SETOR_PAJAK), "width": "200px"}),
  label="Jenis setor pajak",
  help="Jenis pajak yang bisa disetor lewat dokumen Setor pajak, dan akun hutang yang diturunkan tiap jenis. Akunnya "
       "diisi per PT di Pemetaan Akun; jenis tambahan memakai Hutang pajak lainnya.",
  impact="Jenis yang tidak aktif tidak bisa dipilih untuk setoran baru. Setoran lama tetap memakai jenis dan akun saat "
         "dicatat ke buku besar.",
  example="Tambah PPh 25 berakun Hutang pajak lainnya → PPh 25 bisa disetor",
  consumers=("services/tax_remittance_service.py:daftar_jenis",),
  permission=("accounting", "manage"), risk="high", requires_reason=True)
