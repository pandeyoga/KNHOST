"""Titik mati dan dua orang bersamaan untuk aksi gudang, retur, retur beli, kiriman retur, dan pesanan (G7-T2 butir 4 dan 8).
    gudang_roll.py mati [n] [potongan nama uji …]    server mati (SIGKILL) sebelum tiap tulisan, lalu menyala lagi dan ditekan lagi;
                                                     dengan `n` paling banyak n titik per aksi, tersebar rata
    gudang_roll.py balap [n] [potongan nama uji …]   dua proses server menerima perintah yang sama bersamaan, n kali (bawaan 6)
Benih, perintah, dan keadaan yang dibandingkan sama persis dengan `backend/tests_mem/test_GB_<BERKAS>.py`: uji itu dijalankan di sini
terhadap MongoDB asli, hanya mesin titik matinya (`_g7t._tiap_titik`) yang diganti dengan `mati.tiap_titik`."""
import asyncio
import datetime
import importlib
import inspect
import os
import sys
import threading
import uuid

from mati import BACKEND, Server, mdb, pendek, sehat, tiap_titik, tok

sys.path.insert(1, os.path.join(BACKEND, "tests_mem"))
import pytest  # noqa: E402
from motor.motor_asyncio import AsyncIOMotorCollection  # noqa: E402
from pymongo.errors import DuplicateKeyError  # noqa: E402

from db import client, db  # noqa: E402

BERKAS = ("G7-T2_gudang", "G7-T2_pesanan_stok", "G7-T2_retur", "G7-T2_retur_beli", "G7-T2_kiriman_retur", "G7-T2_balik_asal",
          "P2-A_roll_dipegang", "P2-A_tolak_dan_sebagian")
putar = asyncio.new_event_loop()
asyncio.set_event_loop(putar)
os.register_at_fork(after_in_child=lambda: setattr(client, "_io_loop", None))   # proses anak memakai putarannya sendiri
_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_catatan = []


class Jawab:
    def __init__(self, r):
        self.status_code, self.isi = r

    @property
    def text(self):
        return pendek(self.isi, 2000)

    def json(self):
        return self.isi


class Klien:
    """Pengganti klien uji: permintaannya ke server sungguhan."""

    async def request(self, m, jalur, headers=None, json=None, params=None, files=None, data=None):  # noqa: A002
        berkas = {"berkas": {k: v for k, v in files}} if isinstance(files, list) else {"berkas": files} if files else {}
        return Jawab(sehat()(m, jalur.removeprefix("/api"), data if files else json, h2=headers, params=params, **berkas))

    def __getattr__(self, nama):
        return lambda jalur, **kw: self.request(nama.upper(), jalur, **kw)


async def sesi(siapa, *, entitas="ent_ksc"):
    u = siapa if isinstance(siapa, dict) else mdb.users.find_one({"email": siapa})
    t, kini = "tok_uji_" + uuid.uuid4().hex, datetime.datetime.now(datetime.timezone.utc)
    mdb.sessions.insert_one({"token": t, "user_id": u["id"], "created_at": kini, "expires_at": kini + datetime.timedelta(hours=8)})
    return {"Authorization": f"Bearer {t}", "X-Entity-Id": entitas}


async def _catat(_db, _klien, h, _mesin, siapkan, aksi, lihat):
    _catatan.append((h, siapkan, aksi, lihat))
_g7t._tiap_titik = _catat


async def _sisip_sekali(self, dok, _asli=AsyncIOMotorCollection.insert_one, **kw):
    try:
        return await _asli(self, dok, **kw)
    except DuplicateKeyError:   # benih ber-id tetap dari putaran sebelumnya di DB uji yang sama
        return None


async def _isian(mod, nama, sudah):
    if nama not in sudah:
        if nama == "monkeypatch":
            sudah[nama] = pytest.MonkeyPatch()
        else:
            fx = getattr(mod, nama)._get_wrapped_function()
            isi = {p: await _isian(mod, p, sudah) for p in inspect.signature(fx).parameters}
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(AsyncIOMotorCollection, "insert_one", _sisip_sekali)
                hasil = fx(**isi)
                sudah[nama] = await hasil if inspect.isawaitable(hasil) else hasil
    return sudah[nama]


def _tiap_kasus(f):
    kasus = [((), {})]
    for tanda in getattr(f, "pytestmark", []):
        if tanda.name == "parametrize":
            nama = [x.strip() for x in tanda.args[0].split(",")]
            kasus = [((*id_, *(str(v)[:24] for v in nilai)), {**kw, **dict(zip(nama, nilai))}) for id_, kw in kasus
                     for nilai in ((n,) if len(nama) == 1 else n for n in tanda.args[1])]
    return kasus


def aksi_uji(saring):
    """(nama, siap, aksi, keadaan) tiap uji yang memakai mesin titik mati."""
    for berkas in BERKAS:
        mod = importlib.import_module(f"tests_mem.test_GB_{berkas}")
        sudah = {"klien": Klien(), "db": db, "sesi": sesi, "mesin": None, "kepala_admin": putar.run_until_complete(sesi("admin@kainnusantara.id"))}
        if hasattr(mod, "rekening"):   # benih otomatisnya; `_larik` hanya untuk MongoDB tiruan
            putar.run_until_complete(_isian(mod, "rekening", sudah))
        for nama, f in vars(mod).items():
            if not nama.startswith("test_") or "mesin" not in inspect.signature(f).parameters:
                continue
            for tanda, kw in _tiap_kasus(f):
                judul = f"{berkas}: {nama[5:]}{list(tanda) if tanda else ''}"
                if saring and not any(s in judul for s in saring):
                    continue
                _catatan.clear()
                isi = {**sudah, **kw}
                putar.run_until_complete(f(**{p: putar.run_until_complete(_isian(mod, p, isi)) for p in inspect.signature(f).parameters}))
                sudah.update({k: v for k, v in isi.items() if k not in kw and k != "monkeypatch"})
                h, siapkan, aksi, lihat = _catatan[0]

                def perintah(c, aksi=aksi, h=h):
                    jalur, badan, *kunci = aksi(c)
                    metode, _, jalur = jalur.rpartition(" ")
                    return metode or "POST", jalur.removeprefix("/api"), badan, {"h2": h, **({"key": kunci[0]} if kunci else {})}
                yield judul, lambda s=siapkan: putar.run_until_complete(s()), perintah, lambda c, lh=lihat: putar.run_until_complete(lh(c))
                if "monkeypatch" in isi:
                    isi["monkeypatch"].undo()


def balap(judul, siap, perintah, keadaan, n):
    c = siap()
    m, p, b, kw = perintah(c)
    r = sehat()(m, p, b, **kw)
    if r[0] != 200:
        raise SystemExit(f"dasar gagal {r[0]} {pendek(r[1], 400)}")
    utuh, macam, buruk, dua = keadaan(c), {}, 0, [Server(), Server()]
    for _ in range(n):
        c, jawab, pagar = siap(), [None, None], threading.Barrier(2)
        m, p, b, kw = perintah(c)

        def satu(i, jawab=jawab, pagar=pagar, m=m, p=p, b=b, kw=kw):
            pagar.wait()
            jawab[i] = dua[i](m, p, b, **kw)
        ts = [threading.Thread(target=satu, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        z, kode = keadaan(c), tuple(sorted(j[0] for j in jawab))
        macam[kode] = macam.get(kode, 0) + 1
        if z != utuh or 200 not in kode or 500 in kode:
            buruk += 1
            print("BURUK", kode, pendek({k: (z[k], utuh[k]) for k in z if z[k] != utuh[k]}, 900), pendek([j[1] for j in jawab], 400), flush=True)
    [s.tutup() for s in dua]
    print(f"== balap {judul}: {macam} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    cara, *sisa = sys.argv[1:]
    n = int(sisa.pop(0)) if sisa and sisa[0].isdigit() else None
    tok("admin")
    mdb.bank_accounts.delete_many({"name": "BCA G7T"})   # dibuat lewat layarnya oleh benih `toko`; nomornya tidak boleh kembar
    hasil = {}
    for judul, siap, perintah, keadaan in aksi_uji(sisa):
        try:
            hasil[judul] = balap(judul, siap, perintah, keadaan, n or 6) if cara == "balap" else tiap_titik(judul, siap, perintah, keadaan, n)
        except (SystemExit, AssertionError) as galat:   # benihnya ditolak: dicatat, aksi lain tetap jalan
            hasil[judul] = 1
            print(f"== {judul}: TIDAK JALAN {str(galat)[:600]}", flush=True)
    print(f"== {len(hasil)} aksi: {'SEMUA LULUS' if not any(hasil.values()) else pendek({k: v for k, v in hasil.items() if v}, 2000)}")
    sys.exit(bool(any(hasil.values())))
