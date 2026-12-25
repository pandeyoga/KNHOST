"""P1-F — membatalkan retur ikut membatalkan kas pengembalian uangnya, lewat pintu batal kas yang sama dengan dokumen lain: kas yang
sudah dicocokkan dengan mutasi bank menahan pembatalannya sebelum ada satu pun tulisan, dan kas yang returnya sedang dibatalkan tidak
bisa dicocokkan. Tiga pintu: retur jual per roll, retur jual gaya lama, dan retur beli.

Mati di tiap titik: `test_GB_G6-C_mati_*` dan `test_GB_G7-T2_retur_beli`; di MongoDB asli `scripts/uji_mati/retur.py` dan
`scripts/uji_mati/gudang_roll.py`."""
from __future__ import annotations

import importlib

import pytest

from pembantu_g6c import pesanan
from pembantu_g6c_mati import _larik, dunia, h_sales, jalankan, lihat, mesin, nyala_lagi  # noqa: F401  — fixture
from pembantu_rqc import buat_qc2, proses_uang, setujui

_beli = importlib.import_module("tests_mem.test_GB_G7-T2_retur_beli")
gaya_lama = importlib.import_module("tests_mem.test_GB_G6-C_mati_gaya_lama").gaya_lama
rekening = _beli.rekening
pytestmark = pytest.mark.anyio
ASAL, PEMBALIK = ("sales_return", "purchase_return"), ("sales_return_reversal", "purchase_return_reversal")


class Pintu:
    def __init__(self, db, siap, kirim, koleksi, lihat_):
        self.db, self.siap, self.kirim, self.koleksi, self.lihat = db, siap, kirim, koleksi, lihat_

    async def kas(self, c):
        d = await self.db[self.koleksi].find_one({"id": c["id"]})
        ids = [c["id"], *(f"{c['id']}:{e['id']}" for e in (d.get("settlements") or []) + (d.get("settlements_reversed") or []))]
        kas = await self.db.cash_transactions.find({"ref_type": {"$in": ASAL}, "ref_id": {"$in": ids}}, {"_id": 0}).to_list(None)
        assert len(kas) == 1, kas
        balik = await self.db.journal_entries.count_documents({"source_id": {"$in": ids}, "source_type": {"$in": PEMBALIK}})
        return kas[0], balik

    async def cocokkan(self, c, lepas=False):
        kas, _ = await self.kas(c)
        await self.db.cash_transactions.update_one({"id": kas["id"]}, {"$set": {
            "reconciled": not lepas, "reconciled_amount": 0.0 if lepas else kas["amount"], "matched_line_ids": [] if lepas else ["stl_lain"],
            "matched_line_id": "" if lepas else "stl_lain"}})


@pytest.fixture(params=["per_roll", "gaya_lama", "retur_beli"])
def pintu(request, klien, kepala_admin, h_sales, db, dunia, gaya_lama):  # noqa: F811
    if request.param == "retur_beli":
        isi = _beli._lalu(db, klien, kepala_admin, lambda: _beli._benih(db, ret={**_beli.RMA, "qty": 70.0}), ("approve", {}),
                          ("ship-to-supplier", {}), ("supplier-accept", {"outcome": "refund", "refund_account_id": _beli.BANK}))

        async def siap():
            c = await isi()
            return {**c, "id": c["ret"]}
        return Pintu(db, siap, lambda c: klien.post(f"/api/purchase-returns/{c['id']}/reverse", headers=kepala_admin, json={"notes": "salah"}),
                     "purchase_returns", lambda c: _beli._lihat(db, c))

    async def siap():  # noqa: F811
        if request.param == "gaya_lama":
            buat, bayar = gaya_lama
            c = await buat()
            r = await bayar(c)
        else:   # lunas: seluruh nilai rollnya kembali sebagai uang
            so = await pesanan(db, dunia, bayar=1.0)
            [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in so["kode"]])
            await setujui(klien, kepala_admin, ret["id"])
            c = {"id": ret["id"], "roll": so["roll"], "so": so["id"]}
            r = await proses_uang(klien, kepala_admin, c["id"], dict(zip(c["roll"], ("refund", "store_credit"))), refund_account_id=dunia["rekening"])
        assert r.status_code == 200, r.text
        return c
    return Pintu(db, siap, lambda c: klien.post(f"/api/sales-returns/{c['id']}/reverse", headers=kepala_admin, json={"notes": "salah"}),
                 "sales_returns", lambda c: lihat(db, c["id"]))


async def _ditolak_utuh(p, c, belum, r):
    assert r.status_code == 409 and "mutasi bank" in r.text, (r.status_code, r.text[:300])
    kas, balik = await p.kas(c)
    assert kas["status"] != "void" and not kas.get("voiding") and balik == 0, (kas["status"], kas.get("voiding"), balik)
    assert await p.lihat(c) == belum
    assert "saga_lock" not in await p.db[p.koleksi].find_one({"id": c["id"]})


async def test_kas_sudah_dicocokkan_returnya_tidak_dibatalkan(pintu, db):
    c = await pintu.siap()
    await pintu.cocokkan(c)
    belum = await pintu.lihat(c)
    await _ditolak_utuh(pintu, c, belum, await pintu.kirim(c))
    await pintu.cocokkan(c, lepas=True)
    r = await pintu.kirim(c)   # pencocokannya dilepas: jalan
    assert r.status_code == 200, r.text
    kas, balik = await pintu.kas(c)
    assert (kas["status"], bool(kas.get("voiding")), balik, kas["void_reason"]) == ("void", False, 1, "salah") and kas["voided_at"]


async def test_kas_dicocokkan_di_sela_pemeriksaan_dan_pembatalan(pintu, db, monkeypatch):
    from services import kas_void_klaim as kvk
    c = await pintu.siap()
    belum, asli = await pintu.lihat(c), kvk.tahan

    async def _di_sela(ids, **k):
        await pintu.cocokkan(c)
        return await asli(ids, **k)
    monkeypatch.setattr(kvk, "tahan", _di_sela)
    await _ditolak_utuh(pintu, c, belum, await pintu.kirim(c))


async def test_jurnal_pembaliknya_ditolak_kasnya_bisa_dicocokkan_lagi(pintu, db, monkeypatch):
    from services import gl_service
    c = await pintu.siap()

    async def _tutup(*_a, **_k):
        raise ValueError("Periode ini sudah ditutup")
    with monkeypatch.context() as m:
        m.setattr(gl_service, "reverse_document", _tutup)
        r = await pintu.kirim(c)
    assert r.status_code != 200 and "ditutup" in r.text, r.text
    kas, balik = await pintu.kas(c)
    assert kas["status"] != "void" and not kas.get("voiding") and balik == 0


async def test_mati_di_tengah_kasnya_tidak_bisa_dicocokkan(pintu, db, mesin):  # noqa: F811
    """Begitu jurnal returnya terbalik, kasnya batal atau sedang ditahan; diteruskan → batal."""
    from services import niat
    await pintu.kirim(await pintu.siap())
    c = await pintu.siap()
    st, teks = await jalankan(mesin, lambda: pintu.kirim(c))
    assert st == 200, teks
    banyak, terbuka = mesin["n"], []
    for k in range(2, banyak, max(1, banyak // 6)):
        c = await pintu.siap()
        await jalankan(mesin, lambda c=c: pintu.kirim(c), k)
        kas, balik = await pintu.kas(c)
        if balik and kas["status"] != "void" and not kas.get("voiding"):
            terbuka.append(k)
        await nyala_lagi(db)
        await _beli._g7t._tuakan(db)
        await niat.sapu()
        await pintu.kirim(c)
        assert (await pintu.kas(c))[0]["status"] == "void", k
    assert not terbuka, f"jurnalnya sudah terbalik, kasnya masih bisa dicocokkan: tulisan ke {terbuka} dari {banyak}"
