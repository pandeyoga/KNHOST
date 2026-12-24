"""G7-L5 — jumlah anggaran satu dimensi tidak menghitung belanja yang sama dua kali (pagu tahunan + pagu bulanan akun yang sama)."""
from services.budget_service import _tanpa_ganda


def _b(key, month, budget, actual, committed=0, eid="ent_ksc"):
    return {"entity_id": eid, "key": key, "month": month, "budget": budget, "actual": actual, "committed": committed}


def test_pagu_bulanan_sudah_termasuk_pagu_tahunan():
    d = _tanpa_ganda([_b("6-2000", 0, 120, 80, 10), _b("6-2000", 11, 10, 10), _b("6-2000", 12, 10, 10), _b("6-3000", 11, 40, 20)])
    # 6-2000 dihitung dari pagu tahunannya (120, realisasi 80, komitmen 10); 6-3000 hanya punya pagu bulanan → ikut
    assert (d["budget"], d["actual"], d["committed"], d["spent"], d["remaining"]) == (160, 100, 10, 110, 50)
    assert (d["used_pct"], d["spent_pct"], d["rows"], d["bulanan_termasuk"]) == (62.5, 68.8, 2, 2)


def test_pt_lain_dengan_akun_sama_tetap_dihitung():
    d = _tanpa_ganda([_b("6-2000", 0, 100, 50), _b("6-2000", 11, 30, 5, eid="ent_kanda")])
    assert (d["budget"], d["actual"], d["rows"], d["bulanan_termasuk"]) == (130, 55, 2, 0)


def test_tanpa_pagu_persen_kosong():
    assert _tanpa_ganda([])["used_pct"] is None
