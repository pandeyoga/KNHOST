"""G9-A — sambungan ke Cloudflare R2 (penyimpanan foto): pengaturan tersimpan, klien, dan operasi satu berkas.

Hanya berkas ini yang berbicara dengan Cloudflare. Aturan mainnya:
- Mati secara bawaan. Selama belum pernah dihidupkan tidak ada klien yang dibuat dan tidak ada panggilan keluar.
- Kunci rahasia disimpan terbungkus (`secret_box`) dan tidak pernah masuk jawaban, jejak audit, atau log. Log hanya memuat
  kode galat.
- Panggilan berjalan di kumpulan utas sendiri supaya Cloudflare yang lambat tidak menghabiskan utas bawaan aplikasi.
- Sesudah gagal sambung, panggilan berikutnya langsung ditolak selama `JEDA_PUTUS` detik: unggahan langsung disimpan di
  server dan layar tidak ikut menunggu.

Aturan "berkas mana, di mana, kapan boleh dihapus" ada di `services/berkas_awan.py`.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, NamedTuple, Optional

from fastapi import HTTPException

from db import db
from services import secret_box

logger = logging.getLogger("penyimpanan_awan")

SCOPE = "integrations"
FIELD = "cloudflare_r2"
#: Awalan tempat berkas yang dihapus pengguna disimpan dulu (Cloudflare R2 tidak punya "batal hapus").
TERHAPUS = "terhapus/"
UMUR_CACHE = 30.0
JEDA_PUTUS = 30.0
PESAN_PUTUS = "Penyimpanan foto sedang tidak bisa dihubungi. Coba lagi sebentar lagi."

#: Galat yang hanya menyangkut satu berkas; berkas lain tetap bisa dikirim.
_KODE_SATU_BERKAS = {"BadDigest", "InvalidDigest", "EntityTooLarge", "KeyTooLongError", "IncompleteBody"}

_SIMPAN: Dict[str, Any] = {}
_KLIEN: Dict[str, Any] = {}
_PUTUS: Dict[str, float] = {}
_GEMBOK = threading.Lock()
_KOLAM = ThreadPoolExecutor(max_workers=8, thread_name_prefix="awan")


class PenyimpananTakTerhubung(HTTPException):
    """Cloudflare tidak bisa dipakai saat ini. Diteruskan apa adanya ke pengguna sebagai 503, bukan "tidak ditemukan"."""

    def __init__(self, kode: str = ""):
        super().__init__(status_code=503, detail=PESAN_PUTUS)
        self.kode = kode
        self.satu_berkas = kode in _KODE_SATU_BERKAS

    def __str__(self) -> str:
        return PESAN_PUTUS


class TidakAda(Exception):
    """Berkas itu memang tidak ada di bucket (bucket dan kuncinya sah)."""


class Info(NamedTuple):
    ukuran: int
    etag: str


# ═══ pengaturan tersimpan ═══════════════════════════════════════════════════════
async def pengaturan(segar: bool = False) -> Dict[str, Any]:
    """Pengaturan apa adanya (rahasia masih terbungkus). Disimpan singkat di memori; dibuang saat disimpan ulang."""
    umur = time.monotonic() - _SIMPAN.get("pada", -1e9)
    if not segar and umur < UMUR_CACHE:
        return _SIMPAN["nilai"]
    rec = await db.system_settings.find_one({"scope": SCOPE}, {"_id": 0, FIELD: 1}) or {}
    nilai = dict(rec.get(FIELD) or {})
    _SIMPAN.update(nilai=nilai, pada=time.monotonic())
    return nilai


async def pengaturan_aman() -> Dict[str, Any]:
    """Untuk jalur simpan/hapus berkas: gangguan membaca pengaturan tidak boleh menggagalkan unggahan."""
    try:
        return await pengaturan()
    except Exception as exc:  # noqa: BLE001 — pakai nilai terakhir; belum pernah terbaca = perlakukan sebagai mati
        logger.warning("[awan] pengaturan tidak terbaca: %s", type(exc).__name__)
        return _SIMPAN.get("nilai") or {}


async def pernah_dipakai() -> Dict[str, Any]:
    """Pengaturan bila Cloudflare pernah dihidupkan (berkas mungkin ada di sana), selain itu {}. "Belum pernah" dibaca
    ulang bila simpanannya sudah lebih dari 2 detik, karena bisa saja baru dihidupkan dari proses lain."""
    cfg = await pengaturan_aman()
    if not cfg.get("pernah_hidup") and time.monotonic() - _SIMPAN.get("pada", -1e9) > 2:
        try:
            cfg = await pengaturan(segar=True)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[awan] pengaturan tidak terbaca: %s", type(exc).__name__)
    return cfg if cfg.get("pernah_hidup") else {}


def lupakan() -> None:
    """Dipanggil sesudah pengaturan disimpan: baca ulang pengaturan dan coba lagi sambungannya."""
    _SIMPAN.clear()
    _PUTUS.clear()


def lengkap(cfg: Dict[str, Any]) -> bool:
    return all(cfg.get(k) for k in ("account_id", "bucket", "access_key_id", "secret_access_key"))


# ═══ klien ══════════════════════════════════════════════════════════════════════
def alamat(account_id: str) -> str:
    """Alamat dirakit di server dari Account ID. `KN_R2_ENDPOINT` hanya untuk server uji (tidak bisa diisi dari layar)."""
    return os.environ.get("KN_R2_ENDPOINT") or f"https://{account_id}.r2.cloudflarestorage.com"


def _buat_klien(cfg: Dict[str, Any], rahasia: str):
    import boto3   # diimpor saat perlu: tanpa Cloudflare tidak ada yang dimuat
    from botocore.config import Config
    return boto3.session.Session().client(
        "s3", endpoint_url=alamat(cfg["account_id"]), region_name="auto",
        aws_access_key_id=cfg["access_key_id"], aws_secret_access_key=rahasia,
        config=Config(signature_version="s3v4", connect_timeout=3, read_timeout=15, max_pool_connections=10,
                      retries={"mode": "standard", "total_max_attempts": 3}, s3={"addressing_style": "path"},
                      request_checksum_calculation="when_required", response_checksum_validation="when_required"))


def _klien(cfg: Dict[str, Any]):
    if not lengkap(cfg):
        raise PenyimpananTakTerhubung("belum_lengkap")
    try:
        rahasia = secret_box.open(cfg["secret_access_key"])
    except Exception as exc:  # noqa: BLE001 — kunci server berubah/hilang: isi rahasia tidak terbaca
        raise PenyimpananTakTerhubung("rahasia_tidak_terbaca") from exc
    sidik = (alamat(cfg["account_id"]), cfg["access_key_id"], hashlib.sha256(rahasia.encode()).hexdigest())
    with _GEMBOK:
        if _KLIEN.get("sidik") != sidik:
            _KLIEN.update(sidik=sidik, klien=_buat_klien(cfg, rahasia))
        return _KLIEN["klien"]


def _terjemah(exc: Exception) -> Exception:
    """Galat pustaka → `TidakAda` atau `PenyimpananTakTerhubung`. Pesan aslinya tidak diteruskan ke mana pun."""
    if isinstance(exc, (TidakAda, PenyimpananTakTerhubung)):
        return exc
    kode = str(((getattr(exc, "response", None) or {}).get("Error") or {}).get("Code") or "")
    if kode in ("NoSuchKey", "404", "NotFound"):
        return TidakAda()
    if not kode:   # tidak sampai ke Cloudflare (sambungan, waktu habis, sertifikat, isi terpotong)
        kode = type(exc).__name__
        _PUTUS["sampai"] = time.monotonic() + JEDA_PUTUS
    logger.warning("[awan] Cloudflare gagal: %s", kode)
    return PenyimpananTakTerhubung(kode)


async def _jalan(cfg: Dict[str, Any], kerja: Callable[[Any], Any], batas: float = 25.0) -> Any:
    if time.monotonic() < _PUTUS.get("sampai", 0.0):
        raise PenyimpananTakTerhubung("jeda")

    def _di_utas():
        try:
            return kerja(_klien(cfg))
        except Exception as exc:  # noqa: BLE001 — semua galat pustaka diterjemahkan di satu tempat
            raise _terjemah(exc) from None
    try:
        return await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(_KOLAM, _di_utas), batas)
    except asyncio.TimeoutError:
        _PUTUS["sampai"] = time.monotonic() + JEDA_PUTUS
        logger.warning("[awan] Cloudflare gagal: waktu habis")
        raise PenyimpananTakTerhubung("waktu_habis") from None


# ═══ operasi satu berkas ════════════════════════════════════════════════════════
def md5_hex(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def _info(j: Dict[str, Any], kolom_ukuran: str = "ContentLength") -> Info:
    return Info(int(j.get(kolom_ukuran) or 0), str(j.get("ETag") or "").strip('"').lower())


async def taruh(cfg: Dict[str, Any], kunci: str, data: bytes, jenis_isi: str) -> None:
    """Kirim satu berkas; Cloudflare menolak bila isinya berubah di jalan (Content-MD5)."""
    sidik = hashlib.md5(data, usedforsecurity=False)

    def kerja(k):
        j = k.put_object(Bucket=cfg["bucket"], Key=kunci, Body=data, ContentType=jenis_isi or "application/octet-stream",
                         ContentMD5=base64.b64encode(sidik.digest()).decode())
        etag = _info(j).etag
        if re.fullmatch(r"[0-9a-f]{32}", etag) and etag != sidik.hexdigest():
            raise PenyimpananTakTerhubung("BadDigest")
    await _jalan(cfg, kerja, batas=20 + len(data) / 250_000)


async def ambil(cfg: Dict[str, Any], kunci: str) -> bytes:
    """Isi berkas; `TidakAda` bila memang tidak ada (bucket hilang atau kunci ditolak = `PenyimpananTakTerhubung`)."""
    return await _jalan(cfg, lambda k: k.get_object(Bucket=cfg["bucket"], Key=kunci)["Body"].read())


async def kepala(cfg: Dict[str, Any], kunci: str, pasti: bool = False) -> Optional[Info]:
    """Ukuran dan sidik berkas, None bila tidak ada. Jawaban "tidak ada" dari HEAD tidak membedakan berkas hilang dari
    bucket hilang; `pasti=True` memastikannya lewat daftar isi bucket (dipakai bila ketiadaan berakibat penghapusan)."""
    def kerja(k):
        try:
            return _info(k.head_object(Bucket=cfg["bucket"], Key=kunci))
        except Exception as exc:  # noqa: BLE001
            galat = _terjemah(exc)
            if not isinstance(galat, TidakAda):
                raise galat from None
        if pasti:
            j = k.list_objects_v2(Bucket=cfg["bucket"], Prefix=kunci, MaxKeys=1)
            if any(o.get("Key") == kunci for o in j.get("Contents") or []):
                raise PenyimpananTakTerhubung("jawaban_berbeda")
        return None
    return await _jalan(cfg, kerja)


async def sama(cfg: Dict[str, Any], kunci: str, info: Optional[Info], ukuran: int, md5: str) -> bool:
    """Isi di Cloudflare persis sama (ukuran dan MD5). Bila sidiknya bukan MD5, isinya diunduh lalu dihitung."""
    if not info or not md5 or info.ukuran != ukuran:
        return False
    if re.fullmatch(r"[0-9a-f]{32}", info.etag):
        return info.etag == md5
    return md5_hex(await ambil(cfg, kunci)) == md5


async def salin(cfg: Dict[str, Any], dari: str, ke: str) -> Info:
    """Salin di dalam bucket lalu pastikan salinannya utuh. Aslinya tidak disentuh."""
    asal = await kepala(cfg, dari, pasti=True)
    if not asal:
        raise TidakAda()
    b = cfg["bucket"]
    await _jalan(cfg, lambda k: k.copy_object(Bucket=b, Key=ke, CopySource={"Bucket": b, "Key": dari}))
    hasil = await kepala(cfg, ke, pasti=True)
    if not hasil or hasil.ukuran != asal.ukuran or (hasil.etag != asal.etag and md5_hex(await ambil(cfg, ke)) != md5_hex(
            await ambil(cfg, dari))):
        raise PenyimpananTakTerhubung("salinan_tidak_utuh")
    return hasil


async def buang(cfg: Dict[str, Any], kunci: str) -> None:
    await _jalan(cfg, lambda k: k.delete_object(Bucket=cfg["bucket"], Key=kunci))


async def daftar(cfg: Dict[str, Any], awalan: str = "", paling_banyak: int = 0) -> Dict[str, Info]:
    """Isi bucket (path → ukuran dan sidik), semua halaman; `paling_banyak` > 0 = berhenti lebih awal."""
    def kerja(k):
        out: Dict[str, Info] = {}
        lanjut: Dict[str, Any] = {}
        while True:
            j = k.list_objects_v2(Bucket=cfg["bucket"], Prefix=awalan, **lanjut)
            out.update({o["Key"]: _info(o, "Size") for o in j.get("Contents") or []})
            if not j.get("IsTruncated") or (paling_banyak and len(out) >= paling_banyak):
                return out
            lanjut = {"ContinuationToken": j["NextContinuationToken"]}
    return await _jalan(cfg, kerja, batas=180)
