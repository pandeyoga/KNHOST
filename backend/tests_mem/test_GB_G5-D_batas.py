"""G5-D, PP-05 — `to_list(n)` tanpa urutan = semua barisnya; daftar yang terpotong selalu bertanda; pembaca yang menjumlah berhenti
dengan pesan, bukan angka yang kurang. Pasangannya di MongoDB asli: `tests/test_bp_PP05_bacaan_mongo.py`."""
import asyncio

import pytest
from fastapi import HTTPException

import batas_baca


class _Kursor:
    """Tiruan kursor Motor: cukup untuk memeriksa kapan bacaan dianggap terpotong."""
    def __init__(self, n, sisa, urut=None, batas=0):
        self.n, self.sisa, self.started, self.kirim = n, sisa, False, None

        async def hitung(saring, **_):
            return 1234
        self.delegate, self.collection = self, type("K", (), {"name": "barang", "count_documents": staticmethod(hitung)})()
        self.__dict__.update({"_Cursor__spec": {}, "_Cursor__ordering": urut, "_Cursor__limit": batas})

    def batch_size(self, n):
        self.kirim = n

    @property
    def alive(self):
        return self.sisa

    def __aiter__(self):
        async def jalan():
            for i in range(self.n):
                yield {"id": i}
        return jalan()


@pytest.fixture()
def baca(monkeypatch):
    import motor.core as inti

    class Dasar:
        def to_list(self, length):
            f = asyncio.get_running_loop().create_future()
            ambil = self.n if length is None else min(length, self.n)
            self.n -= ambil
            f.set_result([{"id": i} for i in range(ambil)])
            self.sisa = self.sisa and self.n > 0
            return f
    monkeypatch.setattr(inti, "AgnosticBaseCursor", Dasar)
    batas_baca.pasang()

    async def jalan(n, length, **sifat):
        k = type("K2", (_Kursor, Dasar), {})(n, True, **sifat)
        catatan = []
        tanda = batas_baca._catatan.set(catatan)
        try:
            isi = await k.to_list(length)
        finally:
            batas_baca._catatan.reset(tanda)
        return len(isi), catatan, k.kirim
    return jalan


URUT = {"urut": [("created_at", -1)]}


async def test_tanpa_urutan_berarti_semua(baca):
    assert await baca(600, 500) == (600, [], 501)      # roll ke-501 sampai ke-600 ikut
    assert await baca(500, 500) == (500, [], 501)
    assert await baca(40, 500) == (40, [], 501)
    assert await baca(900, None) == (900, [], None)
    assert await baca(30, 20) == (30, [], 21)          # 30 tugas dari satu pesanan, bukan 20
    assert await baca(8, 5) == (5, [], None)           # lima calon


async def test_yang_terlalu_banyak_berhenti_dengan_pesan(baca, monkeypatch):
    monkeypatch.setattr(batas_baca, "PAGAR", 1000)
    assert (await baca(1000, 500))[0] == 1000
    with pytest.raises(HTTPException) as e:
        await baca(1001, 500)
    assert e.value.status_code == 422 and "1.000" in e.value.detail


async def test_daftar_berurutan_yang_terpotong_menyebut_n_dari_m(baca):
    assert await baca(501, 500, **URUT) == (500, ["500/1234"], 501)
    assert await baca(500, 500, **URUT) == (500, [], 501)
    assert await baca(900, 40, **URUT) == (40, [], None)                    # "40 terbaru" memang cuplikan
    assert await baca(700, 500, batas=600) == (500, ["1"], 501)             # `.limit()` lebih besar dari yang diambil


async def test_pembaca_yang_menjumlah_berhenti_bila_lewat_batas():
    assert len(await batas_baca.lengkap(_Kursor(3, False), 3, "Buku bank")) == 3
    with pytest.raises(HTTPException) as e:
        await batas_baca.lengkap(_Kursor(1501, True), 1500, "Buku bank")
    assert e.value.status_code == 422 and "Buku bank" in e.value.detail and "1.500" in e.value.detail


async def test_jawaban_diberi_kepala_bila_ada_bacaan_terpotong():
    async def aplikasi(scope, receive, send):
        for jumlah in {"/potong": [1234], "/dua": [1234, 900], "/tak-terhitung": [None]}.get(scope["path"], []):
            batas_baca.tersentuh("uji:1", "barang", 500, jumlah)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})
    for jalur, isi in (("/potong", b"500/1234"), ("/dua", b"1"), ("/tak-terhitung", b"1"), ("/utuh", None)):
        kiriman = []

        async def kirim(p):
            kiriman.append(p)
        await batas_baca.PenandaTerpotong(aplikasi)({"type": "http", "path": jalur}, None, kirim)
        assert kiriman[0]["headers"] == ([(b"x-data-terpotong", isi)] if isi else [])


async def test_daftar_pelapisnya_dibaca_layar(aplikasi):
    import server
    cors = next(m for m in server.app.user_middleware if m.cls.__name__ == "CORSMiddleware")
    assert batas_baca.KEPALA in cors.kwargs["expose_headers"]
    assert any(m.cls is batas_baca.PenandaTerpotong for m in server.app.user_middleware)
