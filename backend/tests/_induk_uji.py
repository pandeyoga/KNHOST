"""KODE (kode produk baru, 22 Des 2026) — pembantu uji server-hidup: produk biasa lahir dari INDUK ARTIKEL.

Sejak spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.4, `POST /api/products` tanpa `template_id`
ditolak 400 `INDUK_WAJIB` dan kode produk (SKU) dibuat otomatis dari kode artikel induk (`KF-WV26000001-L-ABC-001-A`).
Uji lama yang dulu membuat produk dengan SKU ketikan memakai pembantu ini: buat induk berkode baru (PT pendaftar,
kategori ber-`kode2`, asal, pemasok ber-`kode_singkat`), lalu `POST /api/products` dengan `template_id` TANPA `sku`.

Pemasok uji (satu baris, ditandai `notes`) dibuat sekali lalu DIPAKAI ULANG — kode singkatnya terkunci sesudah dipakai
kode artikel, jadi tidak dihapus. Induk yang dibuat menghabiskan satu nomor urut artikel (seperti nomor dokumen).

    from _induk_uji import induk_uji, produk_dari_induk
    tpl = induk_uji(sess, API, nama="Uji X", stage="finished", fabric_type="woven", gramasi=120, lebar=1.5)
    r = produk_dari_induk(sess, API, tpl, name="Uji X Natural", price=50000)
"""
from __future__ import annotations

from typing import Any, Dict, Optional

#: Penanda pemasok uji (dicari lewat `notes`, bukan nama — nama dirapikan EYD saat disimpan).
PENANDA_PEMASOK = "KODE: pemasok uji server-hidup (dipakai ulang, jangan dihapus)"
#: Calon kode singkat pemasok uji — yang pertama belum dipakai pemasok lain yang dipakai.
CALON_KODE = ("UJK", "UJ1", "UJ2", "UJ3", "UJ4", "UJ5", "UJ6", "UJ7", "UJ8", "UJ9")
#: Kategori bawaan migrasi `kode_produk_master_2026_12_22` (WOVEN → WV).
KATEGORI_UJI = "Woven"
PT_UJI = "ent_ksc"


def _api(base: str) -> str:
    base = base.rstrip("/")
    return base if base.endswith("/api") else base + "/api"


def _baris(body: Any) -> list:
    if isinstance(body, list):
        return body
    return (body or {}).get("items") or (body or {}).get("data") or []


def pemasok_uji(sess, base: str, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Pemasok uji ber-kode singkat (dibuat sekali, dipakai ulang)."""
    api = _api(base)
    r = sess.get(f"{api}/suppliers", headers=headers, timeout=60)
    assert r.status_code == 200, f"GET /suppliers → {r.status_code} {r.text[:200]}"
    for s in _baris(r.json()):
        if s.get("notes") == PENANDA_PEMASOK and s.get("kode_singkat"):
            return s
    galat = []
    for kode in CALON_KODE:
        r = sess.post(f"{api}/suppliers", headers=headers, timeout=60, json={
            "name": "Pemasok Uji Kode Produk", "kode_singkat": kode, "notes": PENANDA_PEMASOK,
            "origin_type": "local", "goods_type": "kain"})
        if r.status_code == 200:
            return r.json()
        galat.append(f"{kode}: {r.status_code} {r.text[:120]}")
        if r.status_code != 409:
            break
    raise AssertionError("pemasok uji tidak bisa dibuat — " + " | ".join(galat))


def isian_induk(sup: Dict[str, Any], *, nama: str, pt: str = PT_UJI, kategori: str = KATEGORI_UJI,
                asal: str = "lokal", **isian: Any) -> Dict[str, Any]:
    """Badan `POST /api/product-templates` induk berkode baru (tanpa `sku_prefix` — dibuat otomatis)."""
    return {"name": nama, "category": kategori, "pt_pendaftar": pt, "asal": asal, "supplier_id": sup["id"],
            "stage": "finished", "fabric_type": "woven", "base_unit": "meter", "axes": [], **isian}


def induk_uji(sess, base: str, *, nama: str, pt: str = PT_UJI, kategori: str = KATEGORI_UJI, asal: str = "lokal",
              headers: Optional[Dict[str, str]] = None, pemasok: Optional[Dict[str, Any]] = None,
              **isian: Any) -> Dict[str, Any]:
    """Buat induk artikel berkode baru; kembalikan dokumen induk (`sku_prefix` = kode artikel).

    `pemasok` = baris pemasok uji yang sudah diambil (untuk pelaku tanpa izin lihat pemasok, mis. peran MD)."""
    api = _api(base)
    sup = pemasok or pemasok_uji(sess, base, headers=headers)
    body = isian_induk(sup, nama=nama, pt=pt, kategori=kategori, asal=asal, **isian)
    r = sess.post(f"{api}/product-templates", headers=headers, json=body, timeout=60)
    assert r.status_code == 200, f"POST /product-templates → {r.status_code} {r.text[:400]}"
    tpl = r.json()
    assert tpl.get("sku_prefix", "").startswith(("ST-", "KF-", "CS-")), tpl.get("sku_prefix")
    return tpl


def produk_dari_induk(sess, base: str, tpl: Dict[str, Any], headers: Optional[Dict[str, str]] = None, **isian: Any):
    """`POST /api/products` di bawah induk berkode baru — TANPA `sku` (dibuat penyusun kode). Kembalikan Response."""
    api = _api(base)
    body = {"template_id": tpl["id"], "name": isian.pop("name", tpl.get("name")), **isian}
    body.pop("sku", None)
    return sess.post(f"{api}/products", headers=headers, json=body, timeout=60)
