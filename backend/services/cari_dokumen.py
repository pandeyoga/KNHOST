"""Pintu cari daftar dokumen (G5-D): kode dan nama barang di baris dokumen dicari seperti TERLIHAT pelaku.

Daftar barang sudah lewat `katalog_service.lewat_cari`. Dokumen (pesanan, surat jalan, tagihan, PO, retur) menyimpan salinan
kode dan nama barangnya sendiri; modul ini memakai aturan yang sama untuk salinan itu: yang dicocokkan adalah teks sesudah
penyamaran respons (`field_visibility.redact`). Pelaku tanpa atribut tersembunyi mendapat hasil yang sama persis seperti
`pagination.build_search`.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from db import db
from pagination import build_search, merge_query, search_pattern

#: Isian baris dokumen yang memuat kode atau nama barang.
_BARANG = ("sku", "product_sku", "product_name")
#: Satu kata ≥ 4 huruf/angka tidak muat di ruas kode yang disamarkan (paling panjang 3 huruf), jadi hanya ekor nama
#: ("… <mutu>[ LOT <lot>]") yang mungkin membuatnya tidak terlihat.
_SATU_KATA = re.compile(r"[^\W_]{4,}")
_EKOR = r"\S*(\s+\S+)?(\s+LOT\s+\S+)?\s*$"


async def _tersembunyi(actor: Optional[Dict[str, Any]]) -> set:
    from request_context import get_actor
    from services.field_visibility import hidden_for_user
    actor = actor or get_actor()
    return set(await hidden_for_user(actor)) if actor else set()


async def _tersimpan(koleksi: str, dasar: Dict[str, Any], pola: str, awalan: str, jalur: Dict[str, str], tersembunyi: set):
    """Pasangan (tersimpan, terlihat) kode dan nama barang di baris yang isian `jalur`-nya memuat `pola`."""
    from services.field_visibility import ensure_product_grades, redact
    luas = {"$or": [{j: {"$regex": pola, "$options": "i"}} for j in jalur.values()]}
    kunci = {f: f"${awalan}.{f}" if awalan else f"${f}" for f in dict.fromkeys(("product_id", "sku", *jalur))}
    mentah = [r["_id"] async for r in db[koleksi].aggregate([
        {"$match": merge_query(dasar, luas)}, *([{"$unwind": f"${awalan}"}, {"$match": luas}] if awalan else []),
        {"$group": {"_id": kunci}}], allowDiskUse=True)]
    await ensure_product_grades(mentah, tersembunyi)
    return list(zip(mentah, redact(mentah, tersembunyi)))


async def _lewat_barang(koleksi: str, dasar: Dict[str, Any], teks: str, awalan: str, isian: List[str], tersembunyi: set) -> List[Dict[str, Any]]:
    """Kode/nama tersimpan di baris `awalan` ("" = di dokumennya) yang cocok sesudah disamarkan → cabang `$or`."""
    from services.kode_produk_service import pola_cari_luas
    jalur = {f: f"{awalan}.{f}" if awalan else f for f in isian}
    rx = re.compile(search_pattern(teks), re.IGNORECASE)
    if _SATU_KATA.fullmatch(teks):   # kata biasa ("kain"): cukup periksa nama yang ekornya memuat kata itu
        nama = {f: j for f, j in jalur.items() if f == "product_name"}
        ekor = await _tersimpan(koleksi, dasar, search_pattern(teks) + _EKOR, awalan, nama, tersembunyi) if nama else []
        if all(rx.search(str(t.get(f) or "")) for m, t in ekor for f in nama if rx.search(str(m.get(f) or ""))):
            return build_search(teks, jalur.values())["$or"]
    pasangan = await _tersimpan(koleksi, dasar, pola_cari_luas(teks), awalan, jalur, tersembunyi)
    cabang = []
    for f, j in jalur.items():
        nilai = sorted({m[f] for m, t in pasangan if isinstance(m.get(f), str) and rx.search(str(t.get(f) or ""))})
        if nilai:
            cabang.append({j: {"$in": nilai}})
    return cabang


async def klausa_cari(koleksi: str, dasar: Optional[Dict[str, Any]], teks: Any, kolom: Iterable[str],
                      actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Potongan saringan teks untuk `kolom` koleksi ini ({} = tanpa teks). `dasar` = saringan daftar yang sudah berlaku,
    supaya kode dan nama hanya dicari di dokumen yang boleh dilihat. `actor` kosong = pelaku permintaan ini."""
    from services.field_visibility import KATALOG_SAJA, KEYS
    teks, kolom = str(teks or "").strip(), list(kolom)
    if not teks or not kolom:
        return {}
    tersembunyi = await _tersembunyi(actor)
    if not tersembunyi:
        return build_search(teks, kolom)
    rahasia = frozenset().union(*(KEYS[h] for h in tersembunyi - KATALOG_SAJA if h in KEYS))
    ujung = {k: k.rpartition(".")[::2] for k in kolom}   # "items.sku" → ("items", "sku")
    cabang = build_search(teks, [k for k, (_a, f) in ujung.items() if f not in _BARANG and f not in rahasia]).get("$or", [])
    for awalan in dict.fromkeys(a for a, f in ujung.values() if f in _BARANG):
        cabang += await _lewat_barang(koleksi, dasar or {}, teks, awalan, [f for a, f in ujung.values() if a == awalan and f in _BARANG], tersembunyi)
    return {"$or": cabang} if cabang else {"id": {"$in": []}}


async def saring_cari(koleksi: str, dasar: Optional[Dict[str, Any]], teks: Any, kolom: Iterable[str],
                      actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`dasar` + `klausa_cari`: saringan lengkap satu daftar."""
    return merge_query(dasar or {}, await klausa_cari(koleksi, dasar, teks, kolom, actor))


async def kueri_barang(teks: str, dasar: Optional[Dict[str, Any]] = None, actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Saringan `products` dari kotak cari pilihan barang: aturan katalog (`lewat_cari`)."""
    from request_context import get_actor
    from services.katalog_service import lewat_cari
    return await lewat_cari(dasar or {}, teks.strip(), actor or get_actor() or {})


async def id_barang(teks: str, dasar: Optional[Dict[str, Any]] = None, actor: Optional[Dict[str, Any]] = None) -> List[str]:
    return [i for i in await db.products.distinct("id", await kueri_barang(teks, dasar, actor)) if i]


async def baris_cocok(rows: List[Dict[str, Any]], teks: str, actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Baris yang sudah di memori (`product_id`, `sku`, `product_name`) yang kode atau namanya, seperti terlihat pelaku, memuat `teks`."""
    from services.field_visibility import ensure_product_grades, redact
    tersembunyi, tampak = await _tersembunyi(actor), rows
    if tersembunyi:
        tampak = [{f: r.get(f) for f in ("product_id", "sku", "product_name")} for r in rows]
        await ensure_product_grades(tampak, tersembunyi)
        tampak = redact(tampak, tersembunyi)
    kata = teks.strip().lower()
    return [r for r, t in zip(rows, tampak) if kata in f"{t.get('product_name') or ''} {t.get('sku') or ''}".lower()]
