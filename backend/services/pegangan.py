"""G7-T — pegangan: proses yang hidup memperpanjang kuncinya; proses yang sudah kehilangan kuncinya berhenti menulis.

Pelanjut (`services/niat.sapu`) meneruskan proses yang diam lebih dari `BASI_MENIT`. Proses itu bisa saja tidak mati,
hanya beku (mesin virtual dijeda, memori habis, sambungan basis data menggantung), lalu bangun dan melanjutkan tulisannya:
roll terkirim ditarik lagi, PO kedua lahir, kompensasi membatalkan yang sudah tuntas. Dua hal menutupnya, di satu tempat:

* Detak: selama permintaannya berjalan, `started_at` kunci (atau `updated_at` niat) diperbarui tiap `DETAK` detik. Proses
  yang lama tetapi hidup tidak pernah diambil alih.
* Pagar: tiap tulisan ke basis data selama memegang kunci lewat `pasang()` (dipasang `db.py`). Biasanya hanya
  membandingkan jam: detak terakhir kurang dari `BATAS` detik lalu → tidak mungkin sudah diambil alih, tanpa kueri. Lebih
  lama dari itu → tanya dulu; kuncinya bukan milik proses ini lagi → 409 dan semua tulisan sesudahnya, juga kompensasi,
  ikut ditolak.

Tulisan yang mencabut kunci (`atomic_claim.finish_set`) ditambahi syarat token di sini, jadi tulisan akhir proses yang
terlambat tidak pernah mencabut kunci orang lain.

`BATAS` harus jauh di bawah `BASI_MENIT`: selisihnya adalah waktu yang tersedia antara pagar dan tulisan itu sampai di
basis data. Ia juga di bawah saat paling awal `kunci_pesanan` bisa berpindah (umurnya dikurangi jeda perpanjangannya, 45
detik): klaim uang retur boleh diteruskan seketika oleh pemegang baru kunci pesanan. Batas teknis, bukan aturan bisnis.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import time
import weakref
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Dict, Iterator, List, Optional

from fastapi import HTTPException

logger = logging.getLogger(__name__)

DETAK = 30.0
BATAS = 40.0
#: Detak berhenti sesudah ini walau pemiliknya belum selesai: tugas belakang yang lupa melepas kunci tidak menahannya
#: selamanya. Pemilik yang masih menulis memperpanjangnya lewat pagar.
DETAK_PALING_LAMA = 3600.0

LOCK = "saga_lock"
KODE = "PROSES_DITERUSKAN"
TULIS = ("insert_one", "insert_many", "update_one", "update_many", "delete_one", "delete_many", "replace_one",
         "find_one_and_update", "find_one_and_replace", "find_one_and_delete", "bulk_write")


def terputus() -> HTTPException:
    return HTTPException(status_code=409, detail={"code": KODE, "message": (
        "Proses ini sempat terhenti terlalu lama, jadi sudah diteruskan atau dilepas pihak lain. Tidak ada lagi yang "
        "ditulis dari sini. Muat ulang untuk melihat hasilnya.")})


class Pegangan:
    """Satu kunci (`saga_lock` sebuah dokumen) atau satu niat (`niat_transaksi`) yang sedang dipegang proses ini."""

    def __init__(self, koleksi: str, doc_id: str, cocok: Dict[str, Any], bidang: str, tetap: Dict[str, Any], token: str = ""):
        self.koleksi, self.id, self.cocok, self.bidang, self.tetap, self.token = koleksi, doc_id, cocok, bidang, tetap, token
        self.lahir = time.monotonic()
        self._segar(self.lahir, time.time())

    def _segar(self, mono: float, jam: float) -> None:
        self.mono, self.jam = mono, jam

    def diam(self) -> float:
        """Detik sejak detak terakhir. Dua jam dipakai: jam monotonik berhenti saat mesin ditidurkan, jam dinding tidak."""
        return max(time.monotonic() - self.mono, time.time() - self.jam)

    async def detak(self) -> bool:
        """Perpanjang bila masih milik proses ini. → False bila sudah diambil alih, dilepas, atau tuntas."""
        from core_utils import now_iso
        from db import db
        mono, jam = time.monotonic(), time.time()
        res = await _tanpa_pagar["update_one"](db[self.koleksi], {"id": self.id, **self.cocok},
                                               {"$set": {self.bidang: now_iso(), **self.tetap}})
        if res.matched_count:
            self._segar(mono, jam)
        return bool(res.matched_count)


class Lingkup:
    """Semua pegangan satu permintaan (atau satu pekerjaan belakang)."""

    def __init__(self, tugas: Optional["asyncio.Task"] = None):
        self.isi: List[Pegangan] = []
        self.hilang = self.tutup = False
        self.tugas = weakref.ref(tugas) if tugas is not None else None
        self.putaran = asyncio.get_running_loop()

    def hidup(self) -> bool:
        t = self.tugas() if self.tugas else None
        return not self.tutup and (self.tugas is None or (t is not None and not t.done()))

    def lewat(self) -> bool:
        return any(p.diam() > BATAS for p in self.isi)

    def lepas(self, p: Pegangan) -> None:
        if p in self.isi:
            self.isi.remove(p)

    async def pastikan(self) -> None:
        for p in list(self.isi):
            if p.diam() > BATAS and p in self.isi and not self.hilang:
                self.hilang = not await p.detak()
                if self.hilang:
                    logger.error("[pegangan] %s %s sudah diteruskan proses lain; proses ini berhenti menulis",
                                 p.koleksi, p.id)
        if self.hilang:
            raise terputus()

    def dicabut_oleh(self, koleksi: str, nama: str, a: tuple, kw: Dict[str, Any]) -> List[Pegangan]:
        """Pegangan yang kuncinya dicabut (atau dokumennya dihapus) oleh tulisan ini."""
        isi = [p for p in self.isi if p.token and p.koleksi == koleksi]
        if not isi or nama in ("insert_one", "insert_many", "bulk_write"):
            return []
        saring = a[0] if a else kw.get("filter") or {}
        if "delete" not in nama:
            ubah = a[1] if len(a) > 1 else kw.get("update", kw.get("replacement"))
            if not isinstance(ubah, dict) or (LOCK in ubah if "replace" in nama else LOCK not in (ubah.get("$unset") or {})):
                return []
        mau = saring.get("id")
        if isinstance(mau, dict):
            return [p for p in isi if p.id in (mau.get("$in") or [])]
        return [p for p in isi if mau in (None, p.id)]


_lingkup: ContextVar[Optional[Lingkup]] = ContextVar("lingkup_pegangan", default=None)
_semua: "weakref.WeakSet[Lingkup]" = weakref.WeakSet()
_pendetak: "weakref.WeakKeyDictionary[Any, asyncio.Task]" = weakref.WeakKeyDictionary()


def _aktif() -> Lingkup:
    lk = _lingkup.get()
    if lk is None or not lk.hidup() or lk.putaran is not asyncio.get_running_loop():
        lk = Lingkup(asyncio.current_task())
        _lingkup.set(lk)
    return lk


@contextmanager
def lingkup() -> Iterator[Lingkup]:
    """Batas satu pekerjaan: sesudahnya tidak ada lagi yang didetakkan, walau kuncinya tertinggal."""
    lk = Lingkup()
    tanda = _lingkup.set(lk)
    try:
        yield lk
    finally:
        lk.tutup = True
        lk.isi.clear()
        _lingkup.reset(tanda)


class LingkupMiddleware:
    """Satu permintaan = satu lingkup. Dipasang paling dalam (server.py)."""

    def __init__(self, app: Callable[..., Any]):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        with lingkup():
            await self.app(scope, receive, send)


# ── Mendaftarkan dan melepas ─────────────────────────────────────────────────────────────────────────────────────────
def _pegang(p: Pegangan) -> None:
    lk = _aktif()
    lk.isi = [x for x in lk.isi if (x.koleksi, x.id) != (p.koleksi, p.id)] + [p]
    _semua.add(lk)
    t = _pendetak.get(lk.putaran)
    if t is None or t.done():
        _pendetak[lk.putaran] = lk.putaran.create_task(_berdetak(lk.putaran))


def pegang_kunci(koleksi: str, doc: Dict[str, Any]) -> None:
    """Dokumen yang `saga_lock`-nya baru saja dipasang proses ini."""
    k = doc[LOCK]
    # `failed_at` = pihak lain sudah menyatakan proses ini gagal dan menunggu orang (mis. `uang_dobel`): ikut berhenti.
    _pegang(Pegangan(koleksi, doc["id"], {f"{LOCK}.token": k["token"], f"{LOCK}.failed_at": None}, f"{LOCK}.started_at",
                     {f"{LOCK}.sejak": k.get("sejak") or k["started_at"]}, k["token"]))


def pegang_niat(koleksi: str, niat: Dict[str, Any]) -> None:
    _pegang(Pegangan(koleksi, niat["id"], {"percobaan": niat.get("percobaan"), "gl_status": "pending"}, "updated_at", {}))


def lepas(koleksi: str, doc_id: str) -> None:
    lk = _lingkup.get()
    for p in [p for p in (lk.isi if lk else []) if (p.koleksi, p.id) == (koleksi, doc_id)]:
        lk.lepas(p)


@contextmanager
def di_luar_pagar() -> Iterator[None]:
    """Untuk tulisan yang syaratnya sudah token kunci sendiri (lepas, tandai gagal): tidak bisa menyentuh kunci proses lain,
    dan tidak boleh melempar supaya galat aslinya yang sampai ke pengguna."""
    tanda = _lingkup.set(None)
    try:
        yield
    finally:
        _lingkup.reset(tanda)


def selesai(koleksi: str, doc_id: str, kena: bool) -> None:
    """Kuncinya dilepas atau ditandai gagal. Tidak `kena` sesudah lama tidak berdetak = sudah diteruskan proses lain:
    tulisan sesudahnya tetap ditolak."""
    lk = _lingkup.get()
    if lk and not kena:
        lk.hilang = lk.hilang or any(p.diam() > BATAS for p in lk.isi if (p.koleksi, p.id) == (koleksi, doc_id))
    lepas(koleksi, doc_id)


def token(koleksi: str, doc_id: str) -> str:
    """Token kunci yang dipegang permintaan ini atas dokumen itu, atau "". Kunci permintaan lain di proses yang sama tidak
    pernah dikembalikan; tanpa lingkup (skrip) = kunci yang diambil tugas turunannya."""
    lk = _lingkup.get()
    for x in [lk] if lk else [x for x in list(_semua) if x.tugas]:
        for p in x.isi:
            if p.token and (p.koleksi, p.id) == (koleksi, doc_id):
                return p.token
    return ""


async def _berdetak(putaran: Any) -> None:
    _lingkup.set(None)   # tulisannya sendiri tidak berpagar
    while True:
        await asyncio.sleep(DETAK)
        punya = [lk for lk in list(_semua) if lk.putaran is putaran and lk.isi and lk.hidup()]
        if not punya:
            return
        for lk in punya:
            for p in [p for p in lk.isi if time.monotonic() - p.lahir < DETAK_PALING_LAMA]:
                try:
                    await p.detak()   # gagal = biarkan; tulisan berikutnya yang memutuskan lewat `pastikan`
                except Exception as exc:  # noqa: BLE001
                    logger.warning("[pegangan] detak %s %s gagal: %s", p.koleksi, p.id, exc)


# ── Pagar di jalan tulis ─────────────────────────────────────────────────────────────────────────────────────────────
_tanpa_pagar: Dict[str, Callable[..., Any]] = {}


def pasang(kelas: type) -> None:
    """Pasang pagar pada semua cara menulis kelas koleksi ini (sekali per proses)."""
    if not _tanpa_pagar:
        for nama in TULIS:
            _tanpa_pagar[nama] = asli = getattr(kelas, nama)
            setattr(kelas, nama, _berpagar(asli, nama))


def _berpagar(asli: Callable[..., Any], nama: str) -> Callable[..., Any]:
    @functools.wraps(asli)
    def tulis(koleksi, *a, **kw):
        lk = _lingkup.get()
        if lk is None or not (lk.isi or lk.hilang):
            return asli(koleksi, *a, **kw)
        dicabut = lk.dicabut_oleh(koleksi.name, nama, a, kw)
        if not dicabut and not lk.hilang and not lk.lewat():
            return asli(koleksi, *a, **kw)
        return _tulis(lk, dicabut, asli, nama, koleksi, a, kw)
    return tulis


async def _tulis(lk: Lingkup, dicabut: List[Pegangan], asli: Callable[..., Any], nama: str, koleksi: Any, a: tuple,
                 kw: Dict[str, Any]) -> Any:
    await lk.pastikan()
    bertoken = nama in ("update_one", "find_one_and_update") and not kw.get("upsert") and len(dicabut) == 1 \
        and (a[0] if a else kw["filter"]).get("id") == dicabut[0].id
    if bertoken:
        syarat = {f"{LOCK}.token": dicabut[0].token}
        if a:
            a = ({**a[0], **syarat}, *a[1:])
        else:
            kw = {**kw, "filter": {**kw["filter"], **syarat}}
    hasil = await asli(koleksi, *a, **kw)
    if bertoken and not (hasil is not None if nama == "find_one_and_update" else hasil.matched_count):
        if not await dicabut[0].detak():
            lk.hilang = True
            raise terputus()
        return hasil   # masih milik proses ini: syarat lain di tulisannya yang tidak terpenuhi
    for p in dicabut:
        lk.lepas(p)
    return hasil
