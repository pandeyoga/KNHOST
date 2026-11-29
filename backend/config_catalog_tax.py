"""G1-B (TAX-S, 14-RB-04) — Katalog pengaturan dokumen Setor pajak (keputusan pemilik O5-3, 29 Nov 2026: "Sekarang").

Kunci di sub-judul "Setor pajak" kelompok "Pajak, pembukuan & antar-PT":
  * `tax.setor_pajak_jenis` — daftar jenis setoran (PPN, PPh 23, PPh 4(2), dan jenis tambahan) beserta kunci Pemetaan
    Akun hutang pajaknya. Akunnya sendiri TIDAK di sini: kunci `pajak.*` di `services/gl_mapping_registry.py` berbawaan
    kosong (titik henti H4) dan diisi Finance per PT di Pemetaan Akun.

Pembaca: `services/tax_remittance_service.py`.
"""
from config_registry import E

#: Kunci Pemetaan Akun yang boleh ditunjuk satu jenis setoran = SEMUA kebutuhan modul `pajak` di `gl_mapping_registry`
#: (putaran 1, M-12: diturunkan dari registri supaya tidak bisa berbeda).
from services.gl_mapping_registry import ENTRIES as _AKUN   # noqa: E402

AKUN_SETOR_PAJAK = tuple({"value": e["key"], "label": e["label"]} for e in _AKUN if e["module"] == "pajak")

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

# G1-B (14-RB-04) — pagar kas manual: kas KELUAR manual yang kategori/keterangannya memuat salah satu kata ini ditolak dan
# diarahkan ke dokumen Setor pajak (dulu diam-diam dijurnal ke beban 6-4000). Putaran 1 (I-3): bawaan = FRASA setoran,
# bukan kata "ppn"/"pph" lepas — beban sah seperti "Servis AC + PPN 11%" tetap diterima seperti hari ini.
# G1-fix (U-M3) — bawaan hanya frasa setor PPN/PPh: "setor pajak"/"setoran pajak", "ntpn", "kode billing", "e-billing",
# "billing pajak" juga dipakai pembayaran yang sah sebagai BEBAN (PBB-P2, denda/STP pajak) dan tidak punya tempat di Setor
# pajak (akunnya hanya jenis kewajiban). Kata itu tetap bisa ditambah lewat pengaturan ini. Kategori Prive tidak
# diperiksa (U-M1, `tax_remittance_service.kas_manual_setor_pajak`).
E("tax.setor_pajak_kata_kas_manual", group="pajak-pembukuan", section="setor-pajak", type="list", items="text",
  default=["setor ppn", "setoran ppn", "setor pph", "setoran pph", "setor pajak pph", "setor pajak ppn"],
  scopes=("global", "entity"),
  label="Kata setor pajak yang ditolak di kas manual",
  help="Kas keluar manual yang kategori atau keterangannya memuat salah satu frasa ini ditolak dan diarahkan ke dokumen "
       "Setor pajak. Daftar kosong = kas manual tidak diperiksa.",
  impact="Kas keluar manual berkata ini tidak bisa disimpan. Kas masuk, kas berkategori Prive, dan kas dari dokumen "
         "lain tidak diperiksa.",
  example="Keterangan \"Setor PPN Oktober\" → ditolak, pakai Setor pajak",
  consumers=("services/tax_remittance_service.py:kas_manual_setor_pajak", "routers/cash.py:create_cash_transaction"),
  permission=("accounting", "manage"), risk="medium")
