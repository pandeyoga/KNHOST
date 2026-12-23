"""G1-D (gelombang besar) — SATU penyeragam kota untuk alokasi, stok, dan pelanggan.

Kenapa ada: nama kota ditulis berbeda-beda ("Bandung", "Kota Bandung", "Kab. Bandung"), lalu tiap tempat membandingkannya
sendiri. Akibatnya pelanggan "Kota Bandung" tidak dikenal daftar urutan kota dan gudang Jakarta didahulukan.

Aturan `kunci_kota(nama, kode)`:
  * kode wilayah (mis. "32.73" / "3273") yang dikenal menang atas nama;
  * awalan "Kota", "Kab.", "Kabupaten", "Kota Administrasi", "Kodya", huruf besar, tanda baca, dan spasi diabaikan —
    Kota Bandung dan Kabupaten Bandung satu wilayah kerja (keputusan pemilik: Soreang terhitung Bandung);
  * semua wilayah DKI = "jakarta"; nama sehari-hari disamakan (Solo → surakarta, Jogja → yogyakarta).

Tingkat lokasi (keputusan pemilik Sales 8): KOTA → lokasi (`warehouse_sites`) → gudang. Kota sebuah lokasi/gudang selalu
diturunkan di sini saat dibaca, tidak disimpan — data lama yang hanya menyimpan `site_id` tetap terbaca.

Urutan kota cadangan = pengaturan `allocation.city_fallback_order` (dulu konstanta `WAREHOUSE_PRIORITY`).
"""
import re
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional

from db import db

KUNCI_CADANGAN = "allocation.city_fallback_order"
_AWALAN = re.compile(r"^(?:kota administrasi|kabupaten administrasi|kota adm|kab adm|kabupaten|kotamadya|kodya|kota|kab|"
                     r"administrasi)\s+")
_ALIAS = {"solo": "surakarta", "jogja": "yogyakarta", "yogya": "yogyakarta", "jogjakarta": "yogyakarta",
          "dki": "jakarta", "dki jakarta": "jakarta", "jakarta raya": "jakarta", "jakarta pusat": "jakarta",
          "jakarta barat": "jakarta", "jakarta timur": "jakarta", "jakarta utara": "jakarta",
          "jakarta selatan": "jakarta", "kepulauan seribu": "jakarta", "bdg": "bandung", "sby": "surabaya"}
#: Baris pengaturan "kota lain" (berlaku untuk kota yang tidak punya baris sendiri).
_KOTA_LAIN = {"", "lain", "lainnya", "semua kota lain"}


@lru_cache(maxsize=4096)
def _kunci(nama: str, kode: str) -> str:
    from services import wilayah_service as ws
    angka = re.sub(r"\D", "", kode)
    if len(angka) >= 4:
        r = ws._db()["reg"].get(f"{angka[:2]}.{angka[2:4]}")
        if r:
            nama = r["name"]
    k = ws._key(nama)
    while True:
        baru = _AWALAN.sub("", k)
        if baru == k:
            break
        k = baru
    return _ALIAS.get(k, k)


def kunci_kota(nama: Any, kode: Any = "") -> str:
    """Kunci pembanding satu kota ("Kab. Bandung" → "bandung"); "" bila tidak diisi."""
    return _kunci(str(nama or ""), str(kode or ""))


def nama_kota(nama: Any, kode: Any = "") -> str:
    """Nama kota yang tampil di layar ("Kota Administrasi Jakarta Barat" → "Jakarta")."""
    return kunci_kota(nama, kode).title()


def sama_kota(a: Any, b: Any) -> bool:
    ka = kunci_kota(a)
    return bool(ka) and ka == kunci_kota(b)


def kota_lokasi(site: Optional[Dict[str, Any]]) -> str:
    """Kunci kota satu lokasi: kota/kode wilayahnya; belum diisi → nama lokasinya sendiri."""
    s = site or {}
    return kunci_kota(s.get("city"), s.get("city_code")) or kunci_kota(s.get("name"))


def kota_gudang(w: Optional[Dict[str, Any]], sites: Optional[Dict[str, Dict[str, Any]]] = None) -> str:
    """Kunci kota satu gudang: kota LOKASI-nya dulu (tingkat pemilik), baru kota gudang itu sendiri."""
    w = w or {}
    if w.get("_kota"):
        return w["_kota"]
    s = (sites or {}).get(w.get("site_id") or "")
    return (kota_lokasi(s) if s else "") or kunci_kota(w.get("city"), w.get("city_code"))


# ── kota yang bisa dipilih ───────────────────────────────────────────────────
async def daftar_kota() -> Dict[str, Dict[str, Any]]:
    """{kunci: {key, name, sites: [{id, name}]}} dari lokasi terdaftar (bukan data uji)."""
    out: Dict[str, Dict[str, Any]] = {}
    async for s in db.warehouse_sites.find({"is_test": {"$ne": True}, "active": {"$ne": False}},
                                           {"_id": 0, "id": 1, "name": 1, "city": 1, "city_code": 1}).sort("name", 1):
        k = kota_lokasi(s)
        if k:
            out.setdefault(k, {"key": k, "name": k.title(), "sites": []})["sites"].append(
                {"id": s["id"], "name": s.get("name") or ""})
    return out


async def lokasi_di_kota(kota: Any) -> List[str]:
    """Id semua lokasi di satu kota ([] bila kota tidak punya lokasi)."""
    return [s["id"] for s in ((await daftar_kota()).get(kunci_kota(kota)) or {}).get("sites", [])]


async def kota_dari_lokasi(site_id: str) -> str:
    """Kunci kota satu lokasi tersimpan (`site_id` data lama); "" bila lokasinya tidak ada."""
    s = await db.warehouse_sites.find_one({"id": site_id}, {"_id": 0}) if site_id else None
    return kota_lokasi(s) if s else ""


async def tempat_pesanan(kota: str, site_id: str, *, ambil: bool) -> Dict[str, str]:
    """Kota + lokasi satu pesanan → {"city", "site_id"}. Sales memilih KOTA; lokasi hanya terisi bila sudah pasti (dipilih,
    atau kota itu hanya punya satu lokasi). Ambil sendiri wajib satu lokasi. ValueError bila tidak bisa dipenuhi."""
    semua = await daftar_kota()
    k = kunci_kota(kota)
    if k and k not in semua:
        raise ValueError(f"Belum ada lokasi gudang di {str(kota).strip()}.")
    lokasi = {s["id"]: s["name"] for s in (semua.get(k) or {}).get("sites", [])}
    if k and site_id and site_id not in lokasi:
        raise ValueError(f"Lokasi yang dipilih bukan di {semua[k]['name']}.")
    if not k:
        return {"city": await kota_dari_lokasi(site_id), "site_id": site_id}
    site_id = site_id or (next(iter(lokasi)) if len(lokasi) == 1 else "")
    if ambil and not site_id:
        raise ValueError(f"Pilih tempat ambil di {semua[k]['name']}: {', '.join(lokasi.values())}.")
    return {"city": k, "site_id": site_id}


# ── urutan kota cadangan (pengaturan) ────────────────────────────────────────
async def baris_cadangan(entity_id: str = "") -> List[Dict[str, Any]]:
    from services.config_resolver import value_of
    return list(await value_of(KUNCI_CADANGAN, {"entity_id": entity_id}) or [])


def baris_cadangan_bawaan() -> List[Dict[str, Any]]:
    from config_registry import default_of
    return list(default_of(KUNCI_CADANGAN))


def _pisah(teks: Any) -> List[str]:
    bagian: Iterable[Any] = teks if isinstance(teks, (list, tuple)) else re.split(r"[,;>\n]+", str(teks or ""))
    return [k for k in (kunci_kota(x) for x in bagian) if k]


def urutan_cadangan(kota: Any, baris: Iterable[Dict[str, Any]]) -> List[str]:
    """Urutan kunci kota gudang untuk melayani `kota`: kota itu sendiri, lalu cadangannya menurut pengaturan."""
    k = kunci_kota(kota)
    per = {kunci_kota(b.get("kota")): _pisah(b.get("cadangan")) for b in baris or []}
    lanjut = per[k] if k and k in per else next((per[x] for x in per if x in _KOTA_LAIN), [])
    return list(dict.fromkeys(x for x in [k, *lanjut] if x))
