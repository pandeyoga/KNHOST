"""G8-A — e-katalog, sisi umum (tanpa akun): membaca potret, foto, dan mencatat jejak dibuka.

Satu-satunya data yang dibaca untuk umum = field `publik` (+ masa berlaku, dan berkas foto lewat kunci artikel). Tidak ada
pembacaan produk, stok, harga, atau pelanggan dari sini. Token tidak dikenal, dicabut, dan lewat masa berlaku = `None`:
pemanggil menjawabnya sama.

Batas laju per pengunjung (satu sambungan internet) dihitung di memori proses: jendela 60 detik, jumlah pengunjung yang
diingat dibatasi. Alamat jaringan tidak pernah disimpan ke database.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import re
import time
from collections import OrderedDict, deque
from typing import Any, Deque, Dict, Iterable, List, Optional, Tuple

from pymongo.errors import DuplicateKeyError

from core_utils import now_iso
from db import db
from services.ekatalog_service import KOLEKSI, KUNJUNGAN, status_katalog

logger = logging.getLogger(__name__)

_TOKEN = re.compile(r"^[A-Za-z0-9_-]{40,64}$")
_PENGUNJUNG = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_KUNCI = re.compile(r"^[bw]\d{1,4}$")
MAKS_BADAN_JEJAK = 16 * 1024
MAKS_PENGUNJUNG = 1000   # pengunjung berbeda yang dirinci per katalog; selebihnya tetap menambah hitungan dibuka
SISI_FOTO, KALI_FOTO = 720, 10
KALI_KATALOG = 20   # batas satu katalog dari semua pengunjung bersama = sekian kali batas satu pengunjung


# ─── batas laju ─────────────────────────────────────────────────────────────────────────────────────────────────────

class Laju:
    """Jendela geser 60 detik per kunci; kunci terlama dibuang bila lebih dari `maks_kunci`."""

    def __init__(self, maks_kunci: int = 5000) -> None:
        self._catatan: "OrderedDict[str, Deque[float]]" = OrderedDict()
        self._maks = maks_kunci

    def kosongkan(self) -> None:
        self._catatan.clear()

    def tunggu(self, kunci: str, batas: int, sekarang: Optional[float] = None) -> int:
        """0 = boleh (dicatat); > 0 = sisa detik sampai boleh lagi."""
        kini = time.monotonic() if sekarang is None else sekarang
        d = self._catatan.setdefault(kunci, deque())
        self._catatan.move_to_end(kunci)
        while len(self._catatan) > self._maks:
            self._catatan.popitem(last=False)
        while d and kini - d[0] >= 60:
            d.popleft()
        if len(d) >= batas:
            return max(1, int(60 - (kini - d[0])) + 1)
        d.append(kini)
        return 0


LAJU = Laju()
_BATAS: Dict[str, float] = {"nilai": 0.0, "sampai": 0.0}


async def batas_laju() -> int:
    """Kali buka per menit per pengunjung (`ekatalog.batas_buka_per_menit`, diingat 30 detik)."""
    from services.nilai_pengaturan import nilai
    if time.monotonic() >= _BATAS["sampai"]:
        _BATAS.update(nilai=float(await nilai("ekatalog.batas_buka_per_menit")), sampai=time.monotonic() + 30)
    return int(_BATAS["nilai"])


async def tunggu(alamat: str, jenis: str = "buka") -> int:
    """Sisa detik yang harus ditunggu pengunjung ini (0 = boleh)."""
    batas = await batas_laju()
    return LAJU.tunggu(f"{jenis}|{alamat}", batas * KALI_FOTO if jenis == "foto" else batas)


async def tunggu_katalog(katalog_id: str) -> int:
    """Batas kedua per katalog, supaya satu tautan yang dibuka bertubi-tubi dari banyak alamat tidak membebani server."""
    return LAJU.tunggu(f"katalog|{katalog_id}", await batas_laju() * KALI_KATALOG)


# ─── membaca potret ─────────────────────────────────────────────────────────────────────────────────────────────────

async def buka(token: str, *, foto: bool = False) -> Optional[Dict[str, Any]]:
    """{id, publik[, foto]} katalog yang masih berlaku, selain itu None."""
    if not _TOKEN.match(token or ""):
        return None
    proyeksi = {"_id": 0, "id": 1, "entity_id": 1, "dicabut_at": 1, "berlaku_sampai": 1, **({"dalam.foto": 1} if foto else {"publik": 1})}
    d = await db[KOLEKSI].find_one({"token": token}, proyeksi)
    return d if d and status_katalog(d) == "aktif" else None


_FOTO: "OrderedDict[str, bytes]" = OrderedDict()
_MAKS_FOTO = 150


def _perkecil(data: bytes) -> bytes:
    """JPEG ≤ `SISI_FOTO` px tanpa keterangan kamera."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((SISI_FOTO, SISI_FOTO))
        bersih = Image.new("RGB", im.size)
        bersih.paste(im)
        out = io.BytesIO()
        bersih.save(out, format="JPEG", quality=78, optimize=True)
    return out.getvalue()


async def foto_kecil(jalan: str) -> Optional[bytes]:
    from services import storage_service
    if jalan in _FOTO:
        _FOTO.move_to_end(jalan)
        return _FOTO[jalan]
    try:
        data, _ = await storage_service.get_object(jalan)
        kecil = await asyncio.to_thread(_perkecil, data)
    except (OSError, ValueError) as exc:
        logger.warning("[ekatalog] foto tidak terbaca: %s", exc)
        return None
    _FOTO[jalan] = kecil
    while len(_FOTO) > _MAKS_FOTO:
        _FOTO.popitem(last=False)
    return kecil


async def foto(token: str, kunci: str) -> Optional[bytes]:
    if not _KUNCI.match(kunci or ""):
        return None
    d = await buka(token, foto=True)
    jalan = ((d or {}).get("dalam") or {}).get("foto", {}).get(kunci)
    return await foto_kecil(jalan) if jalan else None


# ─── jejak dibuka ───────────────────────────────────────────────────────────────────────────────────────────────────

def baca_jejak(badan: bytes) -> Dict[str, Any]:
    """Isi jejak yang sah, selain itu ValueError."""
    try:
        j = json.loads(badan or b"")
    except ValueError as exc:
        raise ValueError("isi bukan JSON") from exc
    if not isinstance(j, dict) or not isinstance(j.get("p"), str) or not _PENGUNJUNG.match(j["p"]):
        raise ValueError("penanda pengunjung tidak sah")
    out: Dict[str, Any] = {"p": j["p"], "buka": j.get("buka") is True, "tanya": j.get("tanya") is True}
    for k in ("dilihat", "dipilih"):
        v = j.get(k) or []
        if not isinstance(v, list) or len(v) > 2000 or not all(isinstance(x, str) for x in v):
            raise ValueError(f"{k} tidak sah")
        out[k] = v
    return out


def _saring(kunci: Iterable[str], ada: Iterable[str]) -> List[str]:
    sah = set(ada)
    return [k for k in dict.fromkeys(kunci) if k in sah]


async def catat_jejak(token: str, j: Dict[str, Any]) -> bool:
    """Catat kunjungan; hanya barang yang memang ada di katalog itu. False bila katalognya tidak berlaku."""
    d = await buka(token)
    if not d:
        return False
    semua = d["publik"].get("barang") or []
    dilihat = _saring(j["dilihat"], (b["kunci"] for b in semua))
    dipilih = _saring(j["dipilih"], (w["kunci"] for b in semua for w in b["warna"]))
    kini, kid = now_iso(), hashlib.sha256(f"{d['id']}|{j['p']}".encode()).hexdigest()[:32]
    ubah: Dict[str, Any] = {"$set": {"terakhir": kini, **({"tanya": True} if j["tanya"] else {})}}
    if j["buka"]:
        ubah["$inc"] = {"kali": 1}
    tambah = {k: {"$each": v} for k, v in (("dilihat", dilihat), ("dipilih", dipilih)) if v}
    if tambah:
        ubah["$addToSet"] = tambah
    baru, awal = 0, {"ekatalog_id": d["id"], "entity_id": d["entity_id"], "pertama": kini}
    r = await db[KUNJUNGAN].update_one({"id": kid}, ubah)
    if not r.matched_count and j["buka"] and \
            await db[KUNJUNGAN].count_documents({"ekatalog_id": d["id"]}) < MAKS_PENGUNJUNG:
        try:
            r = await db[KUNJUNGAN].update_one({"id": kid}, {**ubah, "$setOnInsert": awal},
                                               upsert=True)
            baru = 1 if r.upserted_id else 0
        except DuplicateKeyError:   # dua kiriman pertama bersamaan dari pengunjung yang sama
            await db[KUNJUNGAN].update_one({"id": kid}, ubah)
    if j["buka"]:
        await db[KOLEKSI].update_one({"id": d["id"]}, {"$inc": {"dibuka.kali": 1, "dibuka.pengunjung": baru},
                                                       "$set": {"dibuka.terakhir": kini}})
    return True


def alamat_pengunjung(header: Any, klien: Any) -> str:
    """Pembeda pengunjung untuk batas laju. Di server ada dua server web di depan aplikasi (penerima HTTPS, lalu server web
    aplikasi) dan masing-masing menambahkan alamat yang DILIHATNYA di ujung kanan; jadi alamat pengunjung = kedua dari kanan,
    dan isian yang dikirim pengunjung sendiri (paling kiri) tidak dipercaya."""
    maju = [x.strip() for x in str(header.get("x-forwarded-for") or "").split(",") if x.strip()]
    return maju[-2:][0] if maju else (getattr(klien, "host", "") or "tanpa-alamat")


async def orang_dalam(request: Any) -> bool:
    """Peramban ini sedang masuk ke aplikasi (sales memeriksa tautannya sendiri) → tidak dihitung sebagai pengunjung."""
    from dependencies import extract_token
    t = extract_token(request)
    return bool(t) and bool(await db.sessions.find_one({"token": t}, {"_id": 0, "user_id": 1}))


async def baca_badan(request: Any) -> Tuple[bytes, bool]:
    """(badan, terlalu besar)."""
    if int(request.headers.get("content-length") or 0) > MAKS_BADAN_JEJAK:
        return b"", True
    out = bytearray()
    async for potong in request.stream():
        out += potong
        if len(out) > MAKS_BADAN_JEJAK:
            return b"", True
    return bytes(out), False
