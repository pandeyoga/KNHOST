"""G5-D — bacaan yang terpotong selalu bertanda; pembaca yang menjumlah berhenti dengan pesan, bukan angka yang kurang."""
import asyncio

import pytest
from fastapi import HTTPException

import batas_baca


class _Kursor:
    """Tiruan kursor Motor: cukup untuk memeriksa kapan bacaan dianggap terpotong."""
    def __init__(self, n, sisa):
        self.n, self.sisa, self.started, self.kirim = n, sisa, False, None
        self.delegate, self.collection = self, type("K", (), {"name": "barang"})()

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
            f.set_result([{"id": i} for i in range(self.n)])
            return f
    monkeypatch.setattr(inti, "AgnosticBaseCursor", Dasar)
    batas_baca.pasang()

    async def jalan(n, sisa, length):
        k = type("K2", (_Kursor, Dasar), {})(n, sisa)
        catatan = []
        tanda = batas_baca._catatan.set(catatan)
        try:
            await k.to_list(length)
            await asyncio.sleep(0)
        finally:
            batas_baca._catatan.reset(tanda)
        return catatan, k.kirim
    return jalan


async def test_hanya_bacaan_yang_masih_bersisa_yang_ditandai(baca):
    assert await baca(500, True, 500) == (["barang:500"], 501)   # ada baris ke-501
    assert await baca(500, False, 500) == ([], 501)              # tepat 500, sudah habis (atau memang diminta `.limit(500)`)
    assert await baca(40, False, 500) == ([], 501)
    assert await baca(900, False, None) == ([], None)            # tanpa batas = lengkap
    assert await baca(8, True, 8) == ([], None)                  # "8 terbaru" memang bukan semua


async def test_pembaca_yang_menjumlah_berhenti_bila_lewat_batas():
    assert len(await batas_baca.lengkap(_Kursor(3, False), 3, "Buku bank")) == 3
    with pytest.raises(HTTPException) as e:
        await batas_baca.lengkap(_Kursor(1501, True), 1500, "Buku bank")
    assert e.value.status_code == 422 and "Buku bank" in e.value.detail and "1.500" in e.value.detail


async def test_jawaban_diberi_kepala_bila_ada_bacaan_terpotong():
    async def aplikasi(scope, receive, send):
        if scope["path"] == "/potong":
            batas_baca.tersentuh("uji:1", "barang", 500)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})
    for jalur, ada in (("/potong", True), ("/utuh", False)):
        kiriman = []

        async def kirim(p):
            kiriman.append(p)
        await batas_baca.PenandaTerpotong(aplikasi)({"type": "http", "path": jalur}, None, kirim)
        assert ((b"x-data-terpotong", b"1") in kiriman[0]["headers"]) is ada


async def test_daftar_pelapisnya_dibaca_layar(aplikasi):
    import server
    cors = next(m for m in server.app.user_middleware if m.cls.__name__ == "CORSMiddleware")
    assert batas_baca.KEPALA in cors.kwargs["expose_headers"]
    assert any(m.cls is batas_baca.PenandaTerpotong for m in server.app.user_middleware)
