"""Pembaca data untuk koleksi besar — satu tempat (G5-D): barang yang disebut dokumen, dan koleksi per kelompok.

Dulu layanan memuat "semua barang" dengan batas tetap (`find({}).to_list(2000)`) lalu mencari barang dokumennya di situ:
barang ke-2.001 dianggap tidak ada, sehingga tugas ambil terbit tanpa nama dan permintaan beli ditolak. Kini yang dimuat
hanya barang yang disebut dokumennya. Penjaga INV-PERF-01 menolak pola lama.
"""
from __future__ import annotations

from typing import Any, AsyncIterator, Dict, Iterable, List, Optional

from db import db

KELOMPOK = 1000


def _kelompok(ids: List[str]) -> Iterable[List[str]]:
    for i in range(0, len(ids), KELOMPOK):
        yield ids[i:i + KELOMPOK]


async def peta_dokumen(koleksi: str, ids: Iterable[Any], kolom: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Any]]:
    """`{id: dokumen}` untuk id yang diminta saja, dibaca per kelompok lewat indeks `id`. `kolom` kosong = dokumen utuh."""
    unik = sorted({i for i in ids if isinstance(i, str) and i})
    proyeksi: Dict[str, int] = {"_id": 0, **({"id": 1, **{k: 1 for k in kolom}} if kolom else {})}
    out: Dict[str, Dict[str, Any]] = {}
    for bagian in _kelompok(unik):
        async for d in db[koleksi].find({"id": {"$in": bagian}}, proyeksi):
            out[d["id"]] = d
    return out


async def produk_untuk(ids: Iterable[Any], kolom: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Any]]:
    """Barang yang disebut dokumen: `{product_id: barang}`. Id yang tidak ada di master tidak ikut (pemanggil memutuskan)."""
    return await peta_dokumen("products", ids, kolom)


async def per_kelompok(kursor: Any, n: int = KELOMPOK) -> AsyncIterator[List[Dict[str, Any]]]:
    """Isi kursor per `n` dokumen, supaya koleksi besar tidak dimuat utuh ke memori."""
    antre: List[Dict[str, Any]] = []
    async for d in kursor:
        antre.append(d)
        if len(antre) >= n:
            yield antre
            antre = []
    if antre:
        yield antre
