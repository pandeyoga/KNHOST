"""G6-D T4 (kartu pihak Bagian 4, E8; rancangan §6 "jurnal tanpa pihak di akun berpihak = galat penjaga") — penjaga
statik INV-PIHAK-01 `scripts/guardrails/verify_party_journal.py`.

Setiap jenis jurnal (`source_type` harfiah / konstanta modul) di pemanggil pintu posting (`_insert_entry`,
`post_paired_entry`, `post_twin`, `_reverse_once[_ex]`, `post_durable`, `preflight_entry`, `reverse_document`) di
`backend/` (bukan uji) wajib terklasifikasi di `party_resolver.KLASIFIKASI` (jenis pembalik `…_reversal`/`…_void` ikut
asalnya); jenis berkelas pelanggan/pemasok/kas/kasus wajib dikenal pemeta jenis pihaknya. Jenis baru tanpa klasifikasi =
merah: jurnal itu bisa menulis akun pihak tanpa ID pihak.

    python -m pytest backend/tests_mem/test_G6D_T4_penjaga_pihak.py -n 0 -q -p no:cacheprovider
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKRIP = REPO / "scripts" / "guardrails" / "verify_party_journal.py"


def _jalan(*arg: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SKRIP), *arg], capture_output=True, text=True, timeout=120)


def test_G6D_T4_U1_penjaga_hijau_di_HEAD():
    out = _jalan()
    assert out.returncode == 0, out.stdout + out.stderr
    assert "INV-PIHAK-01" in out.stdout and "0 pelanggaran" in out.stdout


def test_G6D_T4_U2_jenis_jurnal_baru_tanpa_klasifikasi_merah(tmp_path):
    (tmp_path / "services").mkdir()
    (tmp_path / "services" / "fitur_baru.py").write_text(
        "from services import gl_service as gl\n\n\n"
        "async def posting(doc):\n"
        "    return await gl._insert_entry(lines=[], description='x', date='', source_type='jenis_baru_uji',\n"
        "                                  source_id=doc['id'], entity_id='', created_by='uji')\n", encoding="utf-8")
    out = _jalan("--akar", str(tmp_path))
    assert out.returncode == 1, out.stdout + out.stderr
    assert "jenis_baru_uji" in out.stdout and "fitur_baru.py" in out.stdout


def test_G6D_T4_U3_self_test_bukti_merah():
    out = _jalan("--self-test")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "self-test" in out.stdout.lower()


# ─── Putaran perbaikan 1 (tinjauan T4 I1; probe t4_probe/t4_probe2) ─────────────────────────────────────────────────
def _akar(tmp_path, berkas: dict) -> Path:
    (tmp_path / "services").mkdir(exist_ok=True)
    for nama, isi in berkas.items():
        (tmp_path / "services" / nama).write_text(isi, encoding="utf-8")
    return tmp_path


def test_G6D_T4_U4_pembungkus_yang_meneruskan_source_type_dipindai(tmp_path):
    """Pembungkus (`twin_je(source_type=…)` → `post_paired_entry(source_type=source_type)`, `_post_opening(…, "x", …)`
    posisional) membuat pemanggilnya dipindai; jenis baru di pemanggil = merah."""
    akar = _akar(tmp_path, {
        "uang.py": ("from services import gl_service as gl\n\n\n"
                    "async def twin_je(*, source_type, pair_id, lines):\n"
                    "    await gl.post_paired_entry(source_type=source_type, source_id=pair_id + ':a', lines=lines)\n\n\n"
                    "async def _post_opening(acc, amount, source_type, source_id):\n"
                    "    await gl._insert_entry(lines=[], source_type=source_type, source_id=source_id)\n"),
        "pinjaman.py": ("from services import uang as ims\nfrom services.uang import _post_opening\n\n\n"
                        "async def a():\n"
                        "    await ims.twin_je(source_type='pinjaman_baru_uji', pair_id='p', lines=[])\n"
                        "    await _post_opening({}, 1, 'saldo_awal_baru_uji', 'x')\n"
                        "    await ims.twin_je(source_type='interco_loan', pair_id='p', lines=[])\n")})
    out = _jalan("--akar", str(akar))
    assert out.returncode == 1, out.stdout + out.stderr
    assert "pinjaman_baru_uji" in out.stdout and "saldo_awal_baru_uji" in out.stdout, out.stdout
    assert "`interco_loan`" not in out.stdout                       # terklasifikasi → tidak merah


def test_G6D_T4_U5_posisional_konstanta_atribut_dan_fungsi_pembantu(tmp_path):
    """`reverse_document('x', …)` posisional; `gl.SOURCE_*` (konstanta modul lain); fungsi pembantu yang mengembalikan
    (jenis, id) harfiah — semuanya diselesaikan dan diperiksa."""
    akar = _akar(tmp_path, {
        "gl_service.py": "SOURCE_BARU = 'konstanta_baru_uji'\nSOURCE_LAMA = 'vendor_bill'\n",
        "b.py": ("from services import gl_service as gl\n\n\n"
                 "def sumber(d):\n"
                 "    if d.get('x'):\n        return 'pembantu_baru_uji', d['id']\n"
                 "    return ('subcon_issue', d['id']) if d else ('subcon_receipt', '')\n\n\n"
                 "async def a(d):\n"
                 "    await gl.reverse_document('balik_baru_uji', d['id'], reason='x')\n"
                 "    await gl.preflight_entry(lines=[], entity_id='', source_type=gl.SOURCE_BARU)\n"
                 "    await gl.preflight_entry(lines=[], entity_id='', source_type=gl.SOURCE_LAMA)\n"
                 "    st, sid = sumber(d)\n"
                 "    await gl.post_durable('c', d['id'], None, source_type=st, source_id=sid)\n")})
    out = _jalan("--akar", str(akar))
    assert out.returncode == 1, out.stdout + out.stderr
    for jenis in ("balik_baru_uji", "konstanta_baru_uji", "pembantu_baru_uji"):
        assert f"`{jenis}`" in out.stdout, (jenis, out.stdout)
    for jenis in ("vendor_bill", "subcon_issue", "subcon_receipt"):
        assert f"`{jenis}`" not in out.stdout, (jenis, out.stdout)


def test_G6D_T4_U6_nilai_tak_terselesaikan_merah_bukan_dilewati(tmp_path):
    """`source_type` yang tidak bisa dipastikan statik (bukan parameter yang diteruskan) = merah [4] "perlu ditinjau"."""
    akar = _akar(tmp_path, {"c.py": ("from services import gl_service as gl\nfrom services import registri\n\n\n"
                                     "async def a(doc):\n"
                                     "    st = registri.jenis_untuk(doc)\n"
                                     "    await gl._insert_entry(lines=[], source_type=st, source_id=doc['id'])\n")})
    out = _jalan("--akar", str(akar))
    assert out.returncode == 1, out.stdout + out.stderr
    assert "[4]" in out.stdout and "c.py" in out.stdout and "perlu ditinjau" in out.stdout, out.stdout
