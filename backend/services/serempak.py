"""G5-D — beberapa pekerjaan yang tidak saling menunggu dijalankan bersamaan, hasilnya tetap berurutan.

Dipakai saat tiap baris dokumen butuh beberapa bacaan database: 15 barang × beberapa bacaan yang antre satu per satu membuat
orang menunggu, padahal hitungannya sendiri sebentar. Semua pekerjaan DISELESAIKAN dulu baru galat pertama (menurut urutan
daftar, bukan urutan selesai) dilempar: pembersihan pemanggil tidak pernah berjalan selagi pekerjaan lain masih menulis.
"""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Dict, Iterable, List, TypeVar

T = TypeVar("T")
BATAS = 6


async def serempak(isi: Iterable[T], kerja: Callable[[T], Awaitable[Any]], batas: int = BATAS) -> List[Any]:
    """`[await kerja(x) for x in isi]`, paling banyak `batas` sekaligus."""
    isi = list(isi)
    if len(isi) < 2:
        return [await kerja(x) for x in isi]
    pintu = asyncio.Semaphore(batas)

    async def satu(x: T) -> Any:
        async with pintu:
            return await kerja(x)
    hasil = await asyncio.gather(*(satu(x) for x in isi), return_exceptions=True)
    for h in hasil:
        if isinstance(h, BaseException):
            raise h
    return hasil


async def serempak_per(isi: Iterable[T], kunci: Callable[[T], Any], kerja: Callable[[T], Awaitable[Any]],
                       batas: int = BATAS) -> List[Any]:
    """Seperti `serempak`, tetapi yang kuncinya sama dikerjakan bergiliran menurut urutannya (mis. dua baris barang yang sama:
    baris kedua harus melihat roll yang sudah dipegang baris pertama). Hasil menurut urutan `isi`."""
    isi = list(isi)
    grup: Dict[Any, List[int]] = {}
    for i, x in enumerate(isi):
        grup.setdefault(kunci(x), []).append(i)
    hasil: List[Any] = [None] * len(isi)

    async def satu_grup(nomor: List[int]) -> None:
        for i in nomor:
            hasil[i] = await kerja(isi[i])
    await serempak(grup.values(), satu_grup, batas)
    return hasil
