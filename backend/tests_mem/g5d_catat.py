"""Alat uji G5-D: catat setiap bacaan database (koleksi, saringan, kolom, jumlah dokumen) selama satu blok."""
from contextlib import contextmanager
from types import SimpleNamespace

_ISI = "_AsyncMongoMockCollection__collection"


@contextmanager
def catat(monkeypatch, db):
    semua = []
    kelas = type(db.products)
    asli_find, asli_satu, asli_agg = kelas.find, kelas.find_one, kelas.aggregate

    def _tulis(koleksi, cara, saring, kolom, dokumen):
        semua.append(SimpleNamespace(koleksi=koleksi.name, cara=cara, saring=saring, kolom=kolom, dokumen=dokumen))

    def find(self, *a, **k):
        saring = a[0] if a else k.get("filter") or {}
        _tulis(self, "find", saring, a[1] if len(a) > 1 else k.get("projection"), self.__dict__[_ISI].count_documents(saring or {}))
        return asli_find(self, *a, **k)

    async def find_one(self, *a, **k):
        _tulis(self, "find_one", a[0] if a else k.get("filter") or {}, a[1] if len(a) > 1 else k.get("projection"), 1)
        return await asli_satu(self, *a, **k)

    def aggregate(self, *a, **k):
        _tulis(self, "aggregate", a[0] if a else k.get("pipeline"), None, 0)
        return asli_agg(self, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(kelas, "find", find)
        m.setattr(kelas, "find_one", find_one)
        m.setattr(kelas, "aggregate", aggregate)
        yield SimpleNamespace(semua=semua, baca=lambda nama: [b for b in semua if b.koleksi == nama])
