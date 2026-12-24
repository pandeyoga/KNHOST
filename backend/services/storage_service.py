"""Satu pintu penyimpanan berkas: disk server, dan Cloudflare R2 bila pemilik menghidupkannya (G9-A).

FASE 5 — keputusan owner: storage LOKAL. Itu tetap bawaannya: selama Cloudflare belum dihidupkan di Integrasi & Audit,
semua fungsi di bawah hanya memakai disk. Bagian Cloudflare ada di `services/berkas_awan.py`; pemanggil tidak berubah.

Helper upload/download attachment (bukti) yang dipakai ulang oleh banyak modul
(price_approvals, sales_returns, so_approvals). DB tetap source-of-truth referensi
file; penghapusan = soft-delete di DB (file fisik dibiarkan).

Sebelumnya wrapper ini memakai Emergent Object Storage (butuh EMERGENT_LLM_KEY).
Per keputusan owner, kini file disimpan di disk lokal di bawah `LOCAL_STORAGE_DIR`
(default `<backend>/uploads`). Interface (init_storage/put_object/get_object/
validate_upload/build_path/ext_of) DIPERTAHANKAN agar semua pemanggil tetap jalan.

Kontrak nyata: semua akses file lewat backend (tidak ada presigned URL).
"""
import asyncio
import logging
import os
import uuid
from pathlib import Path

logger = logging.getLogger("storage_service")

APP_NAME = "kn7"

# Direktori penyimpanan lokal — bisa di-override via env (TIDAK hardcode rahasia).
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
STORAGE_DIR = Path(os.environ.get("LOCAL_STORAGE_DIR", str(_BACKEND_ROOT / "uploads")))

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_MIME = {
    "image/jpeg", "image/png", "image/webp", "image/gif", "application/pdf",
}
MIME_BY_EXT = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
    "webp": "image/webp", "gif": "image/gif", "pdf": "application/pdf",
}
#: Kepala jawaban untuk foto orang, foto toko, dan bukti uang: peramban dan perantara tidak boleh menyimpannya.
TANPA_SIMPAN = {"Cache-Control": "private, no-store"}


# ─── Path helpers ────────────────────────────────────────────────────────────

def ext_of(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if filename and "." in filename else "bin"


def build_path(scope: str, ext: str) -> str:
    """Path object relatif tanpa leading slash: kn7/{scope}/{uuid}.{ext}."""
    return f"{APP_NAME}/{scope}/{uuid.uuid4().hex}.{ext}"


def _abs_path(path: str) -> Path:
    """Resolve path object relatif → absolut di bawah STORAGE_DIR (anti path-traversal)."""
    rel = (path or "").lstrip("/")
    target = (STORAGE_DIR / rel).resolve()
    base = STORAGE_DIR.resolve()
    if base not in target.parents and target != base:
        raise ValueError("Path file tidak valid.")
    return target


_MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/gif": (b"GIF87a", b"GIF89a"),
          "application/pdf": (b"%PDF-",)}


def _content_matches(ct: str, head: bytes) -> bool:
    """DOC-06 — isi file harus cocok dengan tipenya (file teks berekstensi .jpg/.png ditolak)."""
    if ct == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return any(head.startswith(m) for m in _MAGIC.get(ct, (b"",)))


def validate_upload(filename: str, content_type: str, size: int, head: bytes = None) -> str:
    """Validasi ekstensi/MIME/ukuran (+ tanda-tangan isi bila `head` diberikan). Mengembalikan
    content_type ter-normalisasi atau melempar ValueError dengan pesan ramah."""
    ext = ext_of(filename)
    ct = (content_type or "").lower().split(";")[0].strip()
    if ct not in ALLOWED_MIME:
        ct = MIME_BY_EXT.get(ext, "")
    if ct not in ALLOWED_MIME:
        raise ValueError("Tipe file tidak didukung. Hanya JPG, PNG, WEBP, GIF, atau PDF.")
    if size > MAX_FILE_BYTES:
        raise ValueError("Ukuran file melebihi batas 10 MB.")
    if size <= 0:
        raise ValueError("File kosong.")
    if head is not None and not _content_matches(ct, head):
        raise ValueError("File rusak atau isinya bukan gambar/PDF yang sah — periksa file lalu unggah ulang.")
    return ct


# ─── Sync IO ─────────────────────────────────────────────────────────────────

def _put_sync(path: str, data: bytes, content_type: str) -> dict:
    target = _abs_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Ditulis ke berkas sementara lalu diganti namanya: proses yang mati di tengah tidak meninggalkan berkas terpotong.
    sementara = target.parent / f".{uuid.uuid4().hex}.tmp"
    try:
        sementara.write_bytes(data)
        os.replace(sementara, target)
    finally:
        sementara.unlink(missing_ok=True)
    return {"path": path, "size": len(data), "content_type": content_type}


def _get_sync(path: str):
    target = _abs_path(path)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError("Berkas tidak ditemukan di penyimpanan.")   # tanpa letak berkas: pesan ini bisa sampai ke layar
    data = target.read_bytes()
    ctype = MIME_BY_EXT.get(ext_of(path), "application/octet-stream")
    return data, ctype


# ─── Async API (dipertahankan agar pemanggil tidak berubah) ──────────────────

async def init_storage():
    """Pastikan direktori penyimpanan ada (best-effort)."""
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("[storage_service] local storage siap di %s", STORAGE_DIR)
    return str(STORAGE_DIR)


async def put_object(path: str, data: bytes, content_type: str) -> dict:
    from services import berkas_awan
    if ".." in (path or "").split("/"):   # nama berkas tidak boleh menunjuk folder lain
        raise ValueError("Path file tidak valid.")
    hasil = await berkas_awan.tulis(path, data, content_type)
    return hasil or await asyncio.to_thread(_put_sync, path, data, content_type)


async def get_object(path: str):
    """Disk server dulu, lalu Cloudflare. Cloudflare putus = `PenyimpananTakTerhubung` (503), bukan "tidak ditemukan"."""
    try:
        return await asyncio.to_thread(_get_sync, path)
    except FileNotFoundError:
        from services import berkas_awan
        data = await berkas_awan.baca(path)
        if data is None:
            raise
    return data, MIME_BY_EXT.get(ext_of(path), "application/octet-stream")


def _delete_sync(path: str) -> bool:
    target = _abs_path(path)
    if target.is_file():
        target.unlink()
        return True
    return False


async def delete_object(path: str) -> bool:
    """KN-E30 — hapus berkas fisik (bukan hanya metadata). Yang ada di Cloudflare pindah dulu ke `terhapus/`."""
    from services import berkas_awan
    hasil = await berkas_awan.hapus(path)
    return await asyncio.to_thread(_delete_sync, path) if hasil is None else hasil


_MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/gif": (b"GIF87a", b"GIF89a"),
          "application/pdf": (b"%PDF-",), "image/webp": (b"RIFF",)}


def sniff_matches(content_type: str, data: bytes) -> bool:
    """KN-E30 — isi berkas harus cocok dengan tipe yang diklaim (magic byte)."""
    sigs = _MAGIC.get(content_type)
    if not sigs:
        return True
    ok = any(data.startswith(s) for s in sigs)
    return ok and (content_type != "image/webp" or data[8:12] == b"WEBP")
