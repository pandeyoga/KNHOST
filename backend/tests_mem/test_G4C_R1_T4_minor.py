"""G4-C putaran perbaikan 1 — Minor T4 (murah): pertahanan akun jurnal tagihan biaya.

* `_baris_beban_tagihan` menolak baris tagihan biaya tanpa akun beban (`JournalValidationError`), bukan menyeimbangkan
  selisihnya ke akun suspense;
(`akun_hutang_rujukan` menolak rujukan tanpa dokumen: MENYUSUL — pemanggil yang ada memakai rujukan sintetis.)
"""
import pytest


def test_G4C_R1_T4_baris_tanpa_akun_ditolak():
    from services import gl_service as gl
    bill = {"bill_type": "expense", "items": [{"expense_account_code": "6-4100", "line_total": 400000},
                                              {"expense_account_code": "", "line_total": 300000, "description": "x"}]}
    with pytest.raises(gl.JournalValidationError) as e:
        gl._baris_beban_tagihan(bill, "VB-1")
    assert "akun beban" in str(e.value)

