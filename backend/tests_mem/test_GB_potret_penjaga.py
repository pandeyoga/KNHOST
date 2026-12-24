"""Pembungkus penjaga (`_common.DbSnapshot`) tidak menulis ke koleksi yang tidak berubah."""
import sys
from pathlib import Path

JALAN = Path(__file__).resolve().parents[2] / "scripts" / "guardrails"


class _Koleksi:
    def __init__(self, isi):
        self.isi, self.tulis = [dict(d) for d in isi], 0

    def find(self, _q):
        return [dict(d) for d in self.isi]

    def delete_many(self, _q):
        self.tulis += 1
        self.isi = []

    def insert_many(self, docs, ordered=True):
        self.isi = [dict(d) for d in docs]


def test_hanya_koleksi_yang_berubah_yang_dipulihkan(monkeypatch):
    monkeypatch.syspath_prepend(str(JALAN))
    monkeypatch.setenv("DB_NAME", "uji_demo")
    sys.modules.pop("_common", None)
    import _common
    db = {"a": _Koleksi([{"_id": 1, "n": 1}]), "b": _Koleksi([{"_id": 1, "n": 1}]), "c": _Koleksi([])}
    potret = _common.DbSnapshot(db, collections=["a", "b", "c"], verbose=False).take()
    db["b"].isi[0]["n"] = 9        # jumlah dan _id sama, isinya berubah
    db["c"].isi.append({"_id": 7})  # sisa uji
    potret.restore()
    assert (db["a"].tulis, db["b"].isi, db["c"].isi) == (0, [{"_id": 1, "n": 1}], [])
