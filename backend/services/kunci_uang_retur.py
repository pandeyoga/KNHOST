"""G6-C — uang satu retur jual dikerjakan di bawah kunci PESANAN asalnya (`kunci_pesanan`).

Dua retur dari satu pesanan memotong sisa tagihan yang sama. Kunci di dokumen retur saja tidak cukup: keduanya membaca sisa
tagihan yang sama, lalu yang kedua memotong lebih banyak dari yang tersisa. Karena itu semua pintu uang retur (proses,
lengkapi, pembalikan, cara baru maupun lama) memakai `uang_retur_terkunci`; retur, sisa tagihan, rencana, nota, refund,
dan saldonya dibaca serta ditulis di dalam satu giliran.

Urutan kunci: pesanan (paling luar) → klaim dokumen retur → saldo pelanggan.
"""
import functools

from db import db
from services.kunci_pesanan import kunci_pesanan

AKSI = "proses uang retur"


def uang_retur_terkunci(fn):
    """`fn(return_id, …)` berjalan sesudah pesanan asal retur itu dipegang. Hanya nomor pesanannya yang dibaca di luar
    kunci (tidak pernah berubah); isi retur dibaca `fn` sendiri di dalamnya."""
    @functools.wraps(fn)
    async def jalan(return_id: str, *args, **kwargs):
        ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "order_id": 1}) or {}
        async with kunci_pesanan(ret.get("order_id") or "", AKSI):
            return await fn(return_id, *args, **kwargs)
    return jalan
