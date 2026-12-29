"""G2-D — SATU jawaban untuk "badan permintaan ini dibaca sebagai JSON atau bukan".

Penjaga yang membaca badan sebelum rutenya berjalan (isian tersembunyi, penanda "••••", PT di dalam isian) harus menilai sama
persis dengan yang nanti mengurainya. FastAPI membaca badan sebagai JSON bila kepala `content-type` tidak ada, atau
`application/json`, atau `application/<apa pun>+json`; huruf besar-kecil tidak berpengaruh. Kepala lain ditolak FastAPI (422).

Rute yang mengurai badannya sendiri memakai `baca_json(request)`, bukan `request.json()`, supaya keputusannya sama
(`tests_mem/test_GB_G2-D_pintu.py` memeriksa tidak ada yang memanggil `request.json()` langsung).
"""
from __future__ import annotations

from email.message import Message
from typing import Any, Optional

from fastapi import HTTPException

from angka_sah import urai


def berisi_json(kepala: Optional[str]) -> bool:
    """`kepala` = nilai `content-type` permintaan (`None`/kosong = tidak dikirim)."""
    if not kepala:
        return True
    pesan = Message()
    pesan["content-type"] = kepala
    jenis = pesan.get_content_subtype()
    return pesan.get_content_maintype() == "application" and (jenis == "json" or jenis.endswith("+json"))


async def baca_json(request: Any) -> Any:
    """Isi JSON permintaan; `None` bila badannya kosong. Kepala bukan JSON → 415, bukan JSON sah → 400."""
    mentah = await request.body()
    if not mentah:
        return None
    if not berisi_json(request.headers.get("content-type")):
        raise HTTPException(status_code=415, detail="Isian harus dikirim sebagai JSON.")
    try:
        return urai(mentah)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Isian tidak terbaca. Muat ulang halaman lalu coba lagi.") from exc
