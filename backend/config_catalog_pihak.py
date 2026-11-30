"""G6-D (kartu pihak Bagian 4, E8) — pengaturan ID PIHAK di baris jurnal dan CEK HARIAN buku pembantu
(`docs/superpowers/plans/2026-11-29-g6-d-kartu-bagian-4.md`).

Sub-judul "Buku pembantu & pihak jurnal" kelompok "Pajak, pembukuan & antar-PT":
  * `gl.pihak_wajib_akun_kontrol` — baris jurnal baru di akun piutang/hutang/uang muka/titipan yang pihaknya tidak
    ditemukan: `laporkan` (bawaan = perilaku hari ini: jurnal tetap terbit, barisnya dihitung cek harian) atau `tolak`
    (jurnal gagal → dokumen masuk Posting Gagal sampai pihaknya jelas). Rancangan §6 "Tulis baru", 08-NL-10.
"""
from config_registry import E

_GE = ("global", "entity")

E("gl.pihak_wajib_akun_kontrol", group="pajak-pembukuan", section="buku-pembantu", type="enum", default="laporkan",
  options=({"value": "laporkan", "label": "Tetap catat, laporkan di cek harian"},
           {"value": "tolak", "label": "Tolak jurnalnya sampai pihaknya jelas"}),
  scopes=_GE, permission=("settings", "manage"), bertanggal=False,
  label="Jurnal piutang/hutang tanpa nama pihak",
  help=("Jurnal baru di akun piutang, hutang, uang muka, atau titipan selalu mencatat pelanggan atau pemasoknya dari "
        "dokumen sumber. Bila pihaknya tidak ditemukan: catat tetap dan tampilkan di cek harian buku pembantu, atau tolak "
        "jurnalnya."),
  impact=("Tolak = dokumen yang jurnalnya tidak menemukan pihak masuk daftar jurnal gagal di menu Keuangan dan baru "
          "tercatat sesudah diulang; laporan buku pembantu per pihak selalu lengkap."),
  example="Tolak · kas masuk tanpa kwitansi dicatat ke akun piutang → jurnal gagal, muncul di daftar jurnal gagal",
  consumers=("services/gl_service.py:_cap_pihak",),
  risk="high", requires_reason=True)
