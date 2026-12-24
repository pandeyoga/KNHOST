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


async def jumlah_per_akun_bulan(saring: Dict[str, Any]) -> Dict[str, Dict[str, Dict[str, float]]]:
    """Seperti `jumlah_per_akun`, dipisah per bulan ("YYYY-MM") tanggal jurnal: sekali baca untuk tren setahun."""
    out: Dict[str, Dict[str, Dict[str, float]]] = {}
    async for r in db.journal_entries.aggregate([
            {"$match": saring},
            {"$project": {"_id": 0, "b": {"$substrCP": ["$date", 0, 7]}, "lines.account_code": 1, "lines.debit": 1, "lines.credit": 1}},
            {"$unwind": "$lines"},
            {"$group": {"_id": {"b": "$b", "a": "$lines.account_code"}, "debit": {"$sum": "$lines.debit"},
                        "credit": {"$sum": "$lines.credit"}}}], allowDiskUse=True):
        if r["_id"].get("a"):
            out.setdefault(r["_id"]["b"], {})[r["_id"]["a"]] = {"debit": float(r["debit"] or 0), "credit": float(r["credit"] or 0)}
    return out


async def jumlah_per_akun(saring: Dict[str, Any], akun: Any = None) -> Dict[str, Dict[str, float]]:
    """Σ debit dan kredit per akun dari jurnal yang cocok `saring`, dijumlah di database. `akun` = hanya kode-kode itu."""
    hanya = [{"$match": {"lines.account_code": {"$in": sorted(akun)}}}] if akun is not None else []
    return {r["_id"]: {"debit": float(r["debit"] or 0), "credit": float(r["credit"] or 0)}
            async for r in db.journal_entries.aggregate([
                {"$match": saring}, *hanya,
                {"$project": {"_id": 0, "lines.account_code": 1, "lines.debit": 1, "lines.credit": 1}},
                {"$unwind": "$lines"}, *hanya,
                {"$group": {"_id": "$lines.account_code", "debit": {"$sum": "$lines.debit"}, "credit": {"$sum": "$lines.credit"}}}],
                allowDiskUse=True) if r["_id"]}
