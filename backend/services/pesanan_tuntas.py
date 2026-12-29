"""G6-B putaran 5 — kunci pesanan untuk semua pintu yang membaca HARGA atau JUMLAH pesanan: koreksi yang prosesnya mati di
tengah dituntaskan lebih dulu, baru pintunya bekerja.

Sebabnya: server mati sesudah nota koreksinya terbit tetapi sebelum koreksinya tercatat berlaku. Penyapu baru meneruskan sesudah
10 menit. Bila di sela itu uang returnya diproses, returnya dihitung memakai harga lama dan notanya tetap berlaku: rollnya
dikoreksi sekali lewat nota dan sekali lagi lewat uang retur.

Pakai: impor `kunci_pesanan` dari sini, bukan dari `services.kunci_pesanan`; cara pakainya sama. Yang menuntaskan hanya pemegang
PERTAMA (blok bersarang langsung lanjut), jadi pelanjutnya sendiri boleh memanggil pintu lain. Kunci pesanannya di tangan, jadi
pemilik niat yang menggantung pasti sudah mati: umurnya tidak dilihat (`ambil_yang_mati`).

Pintu yang boleh memakai kunci aslinya (`tests_mem/test_GB_G6-B_menggantung.py::ASLI`): pelanjut koreksinya sendiri, tugas gudang
yang hanya berpindah status, pengisi kekurangan stok, dan kunci yang bukan pesanan.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, Iterable, Union

from fastapi import HTTPException

from db import db
from services import atomic_claim as saga
from services import bawa_transit
from services.kunci_pesanan import dipegang, kunci_pesanan as _kunci

logger = logging.getLogger(__name__)
#: perbuatan yang mengubah nilai pesanan dan meninggalkan niat bila prosesnya mati: (koleksi, isian pesanannya, aksi, sebutannya)
NIAT = (("doc_amendments", "doc_id", "amendment_apply", "Perubahan"),
        ("wms_tasks", "order_id", "outbound_escalation_resolve", "Putusan barang kurang di gudang untuk"),
        ("sales_orders", "id", "order_close_remaining", "Tutup sisa"),   # G7-T2, sejak nota penarikannya terbit nilainya sudah lain
        ("sales_orders", "id", "rencana_ubah", "Rencana kirim"))   # PP-03 — tombol Kirim yang mati selagi menetapkan truknya tidak menahan pembatal


@asynccontextmanager
async def kunci_pesanan(order_ids: Union[str, Iterable[str]], aksi: str, *, kecuali: str = "", terbit: bool = True, **kw: Any):
    """`services.kunci_pesanan.kunci_pesanan`, lalu koreksi yang menggantung pada pesanan-pesanan itu dituntaskan. `kecuali` = niat
    milik pemanggil sendiri (dokumen permintaan atau tugas yang sedang diputus). `terbit` = surat jalan yang penerbitannya terhenti ikut
    dituntaskan; dimatikan hanya oleh `terbit_sj` (mengurusnya sendiri) dan `batal_sj` (menolak selama belum tuntas)."""
    diminta = [order_ids] if isinstance(order_ids, str) else list(order_ids)
    if terbit:      # ALUR-KIRIM — truknya terhenti di tengah: pesanan lain di truk itu ikut dikunci, supaya bisa dituntaskan utuh
        from services import terbit_sj
        diminta = await terbit_sj.satu_truk(diminta)
    baru = sorted({o for o in diminta if o and not dipegang(o)})
    async with _kunci(diminta, aksi, **kw):
        for oid in baru:
            if terbit:
                await _tuntaskan_terbit(oid)
            await bawa_transit.bereskan(oid, kecuali)      # ALUR-KIRIM — barang yang sedang dibawa ke Transit saat servernya mati
            await tuntaskan_menggantung(oid, kecuali=kecuali)
        yield


async def _tuntaskan_terbit(order_id: str) -> None:
    """PP-03 — surat jalan yang servernya mati di tengah: rollnya mungkin sudah keluar. Dituntaskan dulu; yang belum menggerakkan satu
    roll pun dibatalkan. Jadi pembatalan pesanan, pindaian, sisa, atau truknya tidak pernah berjalan di atas roll yang tak bersurat jalan."""
    from services import niat, terbit_sj
    try:
        await terbit_sj.bereskan(order_id)
    except HTTPException as exc:
        logger.warning("[PP-03] surat jalan pesanan %s belum tuntas: %s", order_id, niat._pesan(exc))
        raise _belum_tuntas("Surat jalan pesanan ini", exc)


async def tuntaskan_menggantung(order_id: str, *, kecuali: str = "") -> int:
    """Teruskan koreksi pesanan ini yang prosesnya mati → banyaknya. Dipanggil sambil memegang kunci pesanannya. Yang tidak bisa
    dituntaskan → 409 beserta sebabnya: nilai pesanannya belum pasti, jadi pintunya tidak boleh lanjut."""
    from services import niat
    n = 0
    for koleksi, isian, aksi, sebutan in NIAT:
        for d in await db[koleksi].find({"$and": [{isian: order_id}, {"id": {"$ne": kecuali}}], f"{saga.LOCK}.action": aksi},
                                        {"_id": 0, "id": 1, "doc_number": 1, "order_number": 1, "number": 1}).to_list(50):
            sebab: Any = None
            try:
                await niat.lanjutkan_kunci(koleksi, d["id"])
            except Exception as exc:  # noqa: BLE001 — dinilai dari keadaan sesudahnya: yang belum berlaku boleh kembali menunggu
                sebab = exc
                logger.warning("[G6-B] %s %s pesanan %s belum tuntas: %s", koleksi, d["id"], order_id, niat._pesan(exc))
            if await db[koleksi].find_one({"id": d["id"], f"{saga.LOCK}.action": aksi}, {"_id": 1}):
                raise _belum_tuntas(f"{sebutan} pesanan {d.get('doc_number') or d.get('order_number') or d.get('number') or ''}".strip(), sebab)
            n += 1
    if await db.credit_notes.find_one({"order_id": order_id, "status": "void", "koreksi_susulan": "pending"}, {"_id": 1}):
        from services.koreksi_sesudah_retur import susulkan
        n += await susulkan(order_id)
    return n


def _belum_tuntas(sebutan: str, sebab: Any) -> HTTPException:
    from services.niat import _pesan
    karena = f" ({_pesan(sebab).rstrip('.')})" if sebab is not None else ""
    return HTTPException(status_code=409, detail={"code": "SAGA_IN_PROGRESS", "message": (
        f"{sebutan} terhenti dan belum tuntas{karena}, jadi nilainya belum pasti. Coba lagi sebentar, atau minta Admin menekan "
        "Lanjutkan di Pengaturan › Kunci Saga.")})


async def ambil_yang_mati(koleksi: str, doc: Dict[str, Any], aksi: str, order_id: str) -> Dict[str, Any]:
    """Untuk pelanjut koreksi: ambil alih niatnya. Kunci pesanannya di tangan → pemiliknya pasti sudah mati, umurnya tidak
    dilihat. Kalah (sudah tuntas, atau tanpa pesanan dan belum basi) → 409."""
    milik = await saga.ambil_alih(koleksi, doc["id"], aksi, paksa=bool(order_id) and dipegang(order_id))
    if not milik:
        raise HTTPException(status_code=409, detail="Proses ini masih berjalan atau sudah tuntas. Muat ulang sebentar lagi.")
    return milik
