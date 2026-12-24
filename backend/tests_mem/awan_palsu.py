"""G9-A — tiruan Cloudflare R2 di memori, setingkat klien boto3 (jadi penerjemahan galat ikut teruji), plus alat "proses mati
di langkah ke-n". Dipakai `test_GB_G9-A_*.py`."""
from __future__ import annotations

import base64
import hashlib
import io
from typing import Any, Callable, Dict, List, Optional

from botocore.exceptions import ClientError, EndpointConnectionError

AKUN = "0123456789abcdef0123456789abcdef"
RAHASIA = "rahasia-palsu-jangan-bocor-9f8e7d6c5b4a"
ISIAN = {"account_id": AKUN, "bucket": "foto-kn", "access_key_id": "akses-palsu-0001", "secret_access_key": RAHASIA}


class ProsesMati(BaseException):
    """Proses dimatikan paksa: bukan `Exception`, jadi tidak ada `except Exception` yang bisa menangkapnya."""


def galat(kode: str, status: int = 400) -> ClientError:
    return ClientError({"Error": {"Code": kode, "Message": RAHASIA}, "ResponseMetadata": {"HTTPStatusCode": status}}, "uji")


def md5(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


class AwanPalsu:
    def __init__(self) -> None:
        self.ember: Dict[str, Dict[str, bytes]] = {"foto-kn": {}, "foto-baru": {}}
        self.mati = False
        self.tolak_kunci = False
        self.rusak = False                       # isi berubah di perjalanan tanpa ketahuan penerima
        self.panggilan: List[str] = []
        self.langkah: Optional[Callable[[str, Callable[[], Any]], Any]] = None

    # ── alat ──
    def _jalan(self, nama: str, kerja: Callable[[], Any], bucket: str) -> Any:
        self.panggilan.append(nama)

        def isi():
            if self.mati:
                raise EndpointConnectionError(endpoint_url="https://uji.invalid")
            if self.tolak_kunci:
                raise galat("InvalidAccessKeyId", 403)
            if bucket not in self.ember:
                raise galat("404" if nama == "head_object" else "NoSuchBucket", 404)
            return kerja()
        return self.langkah(nama, isi) if self.langkah else isi()

    def isi(self, kunci: str, bucket: str = "foto-kn") -> Optional[bytes]:
        return self.ember[bucket].get(kunci)

    # ── bentuk klien boto3 ──
    def put_object(self, *, Bucket, Key, Body, ContentType, ContentMD5):
        def kerja():
            if base64.b64encode(hashlib.md5(Body, usedforsecurity=False).digest()).decode() != ContentMD5:
                raise galat("BadDigest")
            self.ember[Bucket][Key] = bytes(Body)[:-1] + b"?" if self.rusak else bytes(Body)
            return {"ETag": f'"{ContentMD5 and md5(Body)}"'}
        return self._jalan("put_object", kerja, Bucket)

    def _satu(self, Bucket, Key, kode):
        if Key not in self.ember[Bucket]:
            raise galat(kode, 404)
        return self.ember[Bucket][Key]

    def get_object(self, *, Bucket, Key):
        return self._jalan("get_object", lambda: {"Body": io.BytesIO(self._satu(Bucket, Key, "NoSuchKey"))}, Bucket)

    def head_object(self, *, Bucket, Key):
        def kerja():
            d = self._satu(Bucket, Key, "404")
            return {"ContentLength": len(d), "ETag": f'"{md5(d)}"'}
        return self._jalan("head_object", kerja, Bucket)

    def copy_object(self, *, Bucket, Key, CopySource):
        def kerja():
            self.ember[Bucket][Key] = self._satu(CopySource["Bucket"], CopySource["Key"], "NoSuchKey")
            return {}
        return self._jalan("copy_object", kerja, Bucket)

    def delete_object(self, *, Bucket, Key):
        return self._jalan("delete_object", lambda: self.ember[Bucket].pop(Key, None) and {}, Bucket)

    def list_objects_v2(self, *, Bucket, Prefix="", MaxKeys=2, ContinuationToken=""):
        def kerja():   # halaman sengaja kecil supaya pembacaan banyak halaman ikut teruji
            k = [x for x in sorted(self.ember[Bucket]) if x.startswith(Prefix) and x > ContinuationToken]
            hal = k[:MaxKeys]
            return {"Contents": [{"Key": x, "Size": len(self.ember[Bucket][x]), "ETag": f'"{md5(self.ember[Bucket][x])}"'}
                                 for x in hal], "IsTruncated": len(k) > MaxKeys,
                    "NextContinuationToken": hal[-1] if hal else ""}
        return self._jalan("list_objects_v2", kerja, Bucket)


class MatiDiLangkah:
    """Bungkus setiap langkah yang mengubah sesuatu; matikan proses sebelum atau sesudah langkah ke-`n`."""

    def __init__(self, n: int = -1, sesudah: bool = False) -> None:
        self.n, self.sesudah, self.i = n, sesudah, -1
        self.nama: List[str] = []

    def __call__(self, nama: str, kerja: Callable[[], Any]) -> Any:
        self.i += 1
        self.nama.append(nama)
        if self.i == self.n and not self.sesudah:
            raise ProsesMati(nama)
        ke = self.i
        try:
            return kerja()
        finally:
            if ke == self.n:
                raise ProsesMati(nama)
