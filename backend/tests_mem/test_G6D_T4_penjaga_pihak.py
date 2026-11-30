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
