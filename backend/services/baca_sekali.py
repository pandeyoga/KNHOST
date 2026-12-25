"""G5-D — pengaturan dan data induk dibaca sekali selama satu pekerjaan panjang (checkout, bagi ulang barang pesanan).

Kenapa ada: checkout 15 barang membaca pengaturan yang sama ±550 kali dan daftar gudang ±290 kali, satu per satu. Isinya tidak
berubah selama pesanan itu disimpan, tetapi waktunya sebagian besar habis di sana.

Batasnya:
  * hanya di dalam `selama()` atau fungsi bertanda `@selama_jalan`; di luar itu setiap bacaan tetap segar;
  * hanya koleksi di `INDUK` (pengaturan, gudang, lokasi, PT, termin, konversi satuan). Stok, pesanan, saldo, dan harga TIDAK
    pernah lewat sini;
  * umurnya paling lama `UMUR` detik (pekerjaan yang lebih panjang membaca ulang), hilang begitu pekerjaannya selesai, dan
    dibuang bila pekerjaan itu sendiri mengubah pengaturan (`lupakan`);
  * pemanggil menerima salinan: mengubah hasilnya tidak mengubah yang dibaca pemanggil lain.
"""
from __future__ import annotations

import asyncio
import functools
import pickle
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any, Dict, List, Optional

from db import db

UMUR = 10.0
INDUK = frozenset({"system_settings", "config_values", "warehouses", "warehouse_sites", "business_entities", "payment_terms",
                   "uom_conversion_rules"})
_TUTUP, _VERSI = "\0tutup", "\0versi"
_isi: ContextVar[Optional[Dict[str, Any]]] = ContextVar("baca_sekali", default=None)


@asynccontextmanager
async def selama():
    """Bacaan data induk di dalam blok ini diingat; blok bersarang memakai ingatan blok terluarnya."""
    if _isi.get() is not None:
        yield
        return
    ingat: Dict[str, Any] = {}
    tanda = _isi.set(ingat)
    try:
        yield
    finally:
        _isi.reset(tanda)
        ingat.clear()
        ingat[_TUTUP] = True   # pekerjaan latar yang lahir di dalam blok kembali membaca segar


def selama_jalan(fn):
    """`selama()` untuk seluruh jalannya sebuah fungsi async."""
    @functools.wraps(fn)
    async def bungkus(*a, **k):
        async with selama():
            return await fn(*a, **k)
    return bungkus


def lupakan() -> None:
    """Pengaturan atau data induk diubah di tengah pekerjaan: bacaan berikutnya segar."""
    ingat = _isi.get()
    if ingat is not None and _TUTUP not in ingat:
        ingat.clear()
        ingat[_VERSI] = object()


async def _baca(kunci: str, muat) -> Any:
    ingat = _isi.get()
    if ingat is None or _TUTUP in ingat:
        return await muat()
    async with ingat.setdefault(f"kunci|{kunci}", asyncio.Lock()):   # baris yang dikerjakan bersamaan menunggu satu bacaan
        ada = ingat.get(kunci)
        if ada is None or time.monotonic() - ada[0] > UMUR:
            versi = ingat.get(_VERSI)
            nilai = await muat()
            if _TUTUP in ingat or ingat.get(_VERSI) is not versi:   # selesai atau dilupakan selagi dibaca: jangan disimpan
                return nilai
            ada = ingat[kunci] = (time.monotonic(), pickle.dumps(nilai, pickle.HIGHEST_PROTOCOL))
    return pickle.loads(ada[1])   # noqa: S301 — salinan isi memori sendiri, jauh lebih cepat daripada `deepcopy`


def _periksa(koleksi: str) -> None:
    if koleksi not in INDUK:
        raise ValueError(f"{koleksi} bukan data induk: harus selalu dibaca segar")


async def satu(koleksi: str, saring: Dict[str, Any], kolom: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """`db[koleksi].find_one(saring, kolom)`."""
    _periksa(koleksi)
    kolom = {"_id": 0} if kolom is None else kolom
    return await _baca(f"1|{koleksi}|{saring!r}|{kolom!r}", lambda: db[koleksi].find_one(saring, kolom))


async def semua(koleksi: str, saring: Dict[str, Any], kolom: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Semua baris `db[koleksi].find(saring, kolom)`."""
    _periksa(koleksi)
    kolom = {"_id": 0} if kolom is None else kolom

    async def muat():
        return [r async for r in db[koleksi].find(saring, kolom)]
    return await _baca(f"n|{koleksi}|{saring!r}|{kolom!r}", muat)
